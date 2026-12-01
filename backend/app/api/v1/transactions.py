"""Fuel transactions, photo evidence, validation rules and consumption."""

import contextlib
import uuid
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.api.deps import AuthContext, client_ip, require, require_ctx
from app.core.db import get_db
from app.core.permissions import Permission
from app.core.plates import PlateError, normalise_plate
from app.core.storage import Storage, get_storage
from app.models import (
    Attachment,
    AuditLog,
    ConsumptionSegment,
    DriverProfile,
    FuelTransaction,
    User,
    ValidationRule,
    Vehicle,
)
from app.schemas.ocr import OcrInfo
from app.schemas.transactions import (
    AttachmentOut,
    ConsumptionOut,
    CorrectIn,
    HistoryEntry,
    RejectIn,
    RuleOut,
    RuleUpdate,
    SegmentOut,
    SummaryOut,
    TxCreate,
    TxDetail,
    TxOut,
    TxPage,
    VerifyIn,
)
from app.services import audit, consumption, ocr
from app.services import transactions as tx_service
from app.services.fleet import FleetRuleError, get_visible_vehicle
from app.services.transactions import TxError
from app.services.validation import RULE_DEFAULTS

router = APIRouter(tags=["transactions"])
CAIRO = ZoneInfo("Africa/Cairo")


def _http(exc: TxError) -> HTTPException:
    if exc.flags:
        return HTTPException(
            exc.status_code,
            detail={
                "code": exc.code,
                "problems": [f.code for f in exc.flags],
                "flags": [f.as_json() for f in exc.flags],
            },
        )
    return HTTPException(exc.status_code, detail=exc.code)


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    rows = db.execute(select(User.id, User.full_name_ar).where(User.id.in_(user_ids))).all()
    return {uid: name for uid, name in rows}


# TxOut fields copied straight from the ORM row; the rest are looked up.
_TX_COLUMNS = [
    k
    for k in TxOut.model_fields
    if k not in {"plate_no", "driver_name_ar", "submitted_by_name_ar", "attachment_count"}
]


def _out(db: Session, txs: list[FuelTransaction]) -> list[TxOut]:
    vehicle_ids = {t.vehicle_id for t in txs}
    plates: dict[uuid.UUID, str] = {
        vid: plate
        for vid, plate in db.execute(
            select(Vehicle.id, Vehicle.plate_no).where(Vehicle.id.in_(vehicle_ids))
        ).all()
    }
    driver_ids = {t.driver_id for t in txs if t.driver_id}
    driver_users: dict[uuid.UUID, str] = {
        did: name
        for did, name in db.execute(
            select(DriverProfile.id, User.full_name_ar)
            .join(User, User.id == DriverProfile.user_id)
            .where(DriverProfile.id.in_(driver_ids))
        ).all()
    }
    submitters = _names(db, {t.submitted_by for t in txs})
    counts = tx_service.counts(db, [t.id for t in txs])
    return [
        TxOut(
            **{k: getattr(t, k) for k in _TX_COLUMNS},
            plate_no=plates.get(t.vehicle_id, "?"),
            driver_name_ar=driver_users.get(t.driver_id) if t.driver_id else None,
            submitted_by_name_ar=submitters.get(t.submitted_by, "?"),
            attachment_count=counts.get(t.id, 0),
        )
        for t in txs
    ]


def _detail(db: Session, tx: FuelTransaction) -> TxDetail:
    base = _out(db, [tx])[0]
    attachments = db.scalars(
        select(Attachment).where(Attachment.transaction_id == tx.id).order_by(Attachment.created_at)
    ).all()
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.entity == "fuel_transaction", AuditLog.entity_id == str(tx.id))
        .order_by(AuditLog.at, AuditLog.id)
    ).all()
    actors = _names(db, {r.actor_id for r in rows if r.actor_id})
    receipts = [a.id for a in attachments if a.kind == "receipt"]
    latest = ocr.latest_for_attachments(db, receipts)
    job = latest.get(receipts[-1]) if receipts else None
    ocr_info = (
        OcrInfo(
            status=job.status,
            engine=job.engine,
            error=job.error,
            check_below=ocr.check_threshold(db),
        )
        if job is not None
        else None
    )
    return TxDetail(
        **base.model_dump(),
        driver_values=tx.driver_values,
        ocr_values=tx.ocr_values,
        ocr=ocr_info,
        attachments=[AttachmentOut.model_validate(a) for a in attachments],
        history=[
            HistoryEntry(
                at=r.at,
                action=r.action,
                actor_id=r.actor_id,
                actor_name_ar=actors.get(r.actor_id) if r.actor_id else None,
                before=r.before,
                after=r.after,
                reason=r.reason,
            )
            for r in rows
        ],
    )


def _visible(db: Session, actor: User, tx_id: uuid.UUID) -> FuelTransaction:
    try:
        return tx_service.get_visible(db, actor, tx_id)
    except TxError as exc:
        raise _http(exc) from None


def _commit(db: Session) -> None:
    try:
        db.commit()
    except StaleDataError:  # someone else saved this transaction in the meantime
        db.rollback()
        raise HTTPException(409, detail="version_conflict") from None


# ----------------------------------------------------------------------------- transactions


@router.post("/transactions", response_model=TxDetail, status_code=status.HTTP_201_CREATED)
def create_transaction(
    body: TxCreate,
    request: Request,
    response: Response,
    actor: User = Depends(require(Permission.TX_SUBMIT)),
    db: Session = Depends(get_db),
) -> TxDetail:
    try:
        tx, created = tx_service.create(
            db, actor=actor, data=body.model_dump(), ip=client_ip(request)
        )
    except TxError as exc:
        db.rollback()
        raise _http(exc) from None
    _commit(db)
    if not created:
        response.status_code = status.HTTP_200_OK  # idempotent replay
    return _detail(db, tx)


@router.get("/transactions", response_model=TxPage)
def list_transactions(
    status_: Literal["submitted", "needs_review", "verified", "rejected", "pending"] | None = Query(
        default=None, alias="status"
    ),
    vehicle_id: uuid.UUID | None = None,
    flag: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, max_length=64),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(require(Permission.TX_READ)),
    db: Session = Depends(get_db),
) -> TxPage:
    where = [tx_service.visible_clause(actor)]
    if status_ == "pending":  # the verification queue
        where.append(FuelTransaction.status.in_(["submitted", "needs_review"]))
    elif status_:
        where.append(FuelTransaction.status == status_)
    if vehicle_id:
        where.append(FuelTransaction.vehicle_id == vehicle_id)
    if flag:
        where.append(FuelTransaction.validation_flags.contains([{"code": flag.upper()}]))
    if q and q.strip():
        terms = [FuelTransaction.receipt_no.ilike(f"%{q.strip()}%")]
        with contextlib.suppress(PlateError):  # not a plate: receipt numbers only
            terms.append(Vehicle.plate_no.ilike(f"%{normalise_plate(q)}%"))
        where.append(or_(*terms))
    if date_from:
        where.append(FuelTransaction.fueled_at >= datetime.combine(date_from, time.min, CAIRO))
    if date_to:
        end = datetime.combine(date_to + timedelta(days=1), time.min, CAIRO)
        where.append(FuelTransaction.fueled_at < end)
    query = tx_service.base_query().where(*where)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(FuelTransaction.fueled_at.desc()).limit(limit).offset(offset)
    ).all()
    return TxPage(items=_out(db, list(rows)), total=total)


@router.get("/transactions/{tx_id}", response_model=TxDetail)
def get_transaction(
    tx_id: uuid.UUID,
    actor: User = Depends(require(Permission.TX_READ)),
    db: Session = Depends(get_db),
) -> TxDetail:
    return _detail(db, _visible(db, actor, tx_id))


@router.post("/transactions/{tx_id}/verify", response_model=TxDetail)
def verify_transaction(
    tx_id: uuid.UUID,
    body: VerifyIn,
    request: Request,
    actor: User = Depends(require(Permission.TX_VERIFY)),
    db: Session = Depends(get_db),
) -> TxDetail:
    tx = _visible(db, actor, tx_id)
    try:
        tx_service.verify(
            db, actor=actor, tx=tx, version=body.version, note=body.note, ip=client_ip(request)
        )
    except TxError as exc:
        db.rollback()
        raise _http(exc) from None
    _commit(db)
    return _detail(db, tx)


@router.post("/transactions/{tx_id}/reject", response_model=TxDetail)
def reject_transaction(
    tx_id: uuid.UUID,
    body: RejectIn,
    request: Request,
    actor: User = Depends(require(Permission.TX_VERIFY)),
    db: Session = Depends(get_db),
) -> TxDetail:
    tx = _visible(db, actor, tx_id)
    try:
        tx_service.reject(
            db, actor=actor, tx=tx, version=body.version, reason=body.reason, ip=client_ip(request)
        )
    except TxError as exc:
        db.rollback()
        raise _http(exc) from None
    _commit(db)
    return _detail(db, tx)


@router.post("/transactions/{tx_id}/correct", response_model=TxDetail)
def correct_transaction(
    tx_id: uuid.UUID,
    body: CorrectIn,
    request: Request,
    actor: User = Depends(require(Permission.TX_VERIFY)),
    db: Session = Depends(get_db),
) -> TxDetail:
    tx = _visible(db, actor, tx_id)
    try:
        tx_service.correct(
            db,
            actor=actor,
            tx=tx,
            version=body.version,
            changes=body.changes.model_dump(exclude_unset=True),
            reason=body.reason,
            ip=client_ip(request),
        )
    except TxError as exc:
        db.rollback()
        raise _http(exc) from None
    _commit(db)
    return _detail(db, tx)


# ----------------------------------------------------------------------------- photos


@router.post(
    "/transactions/{tx_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    tx_id: uuid.UUID,
    request: Request,
    response: Response,
    kind: Literal["receipt", "odometer", "pump", "other"] = Query(),
    ctx: AuthContext = Depends(require_ctx(Permission.TX_SUBMIT)),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
) -> AttachmentOut:
    """The image is the raw request body (image/jpeg, image/png or image/webp)."""
    data = await request.body()
    tx = _visible(db, ctx.user, tx_id)
    try:
        attachment, created = tx_service.attach_photo(
            db,
            actor=ctx.user,
            tx=tx,
            kind=kind,
            data=data,
            storage=storage,
            device_id=ctx.device_id,
            ip=client_ip(request),
        )
    except TxError as exc:
        db.rollback()
        raise _http(exc) from None
    _commit(db)
    if not created:
        response.status_code = status.HTTP_200_OK  # same photo re-sent: nothing new stored
    return AttachmentOut.model_validate(attachment)


@router.get("/attachments/{attachment_id}/content", response_class=Response)
def attachment_content(
    attachment_id: uuid.UUID,
    actor: User = Depends(require(Permission.TX_READ)),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
) -> Response:
    """EXIF-free copy of the photo. The original stays private (evidence)."""
    attachment = db.get(Attachment, attachment_id)
    if attachment is None:
        raise HTTPException(404, detail="attachment_not_found")
    _visible(db, actor, attachment.transaction_id)  # 404 when out of scope
    return Response(
        content=storage.get(tx_service.served_key(attachment)),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


# ----------------------------------------------------------------------------- consumption


@router.get("/vehicles/{vehicle_id}/consumption", response_model=ConsumptionOut)
def vehicle_consumption(
    vehicle_id: uuid.UUID,
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> ConsumptionOut:
    try:
        vehicle = get_visible_vehicle(db, actor, vehicle_id)
    except FleetRuleError as exc:
        raise HTTPException(exc.status_code, detail=exc.code) from None
    segments = list(
        db.scalars(
            select(ConsumptionSegment)
            .where(ConsumptionSegment.vehicle_id == vehicle.id)
            .order_by(ConsumptionSegment.end_at.desc())
        )
    )
    return ConsumptionOut(
        vehicle_id=vehicle.id,
        summary=[SummaryOut(**s.__dict__) for s in consumption.summarise(vehicle, segments)],
        segments=[SegmentOut.model_validate(s) for s in segments],
    )


# ----------------------------------------------------------------------------- rules


def _param_ok(default: object, value: object) -> bool:
    """Same kind as the default; numbers must be non-negative (bool is not a number)."""
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(default, bool) and isinstance(value, bool)
    if isinstance(default, int | float):
        return isinstance(value, int | float) and value >= 0
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(i, str) for i in value)
    return isinstance(value, type(default))


@router.get("/validation-rules", response_model=list[RuleOut])
def list_rules(
    _: User = Depends(require(Permission.FLEET_READ)), db: Session = Depends(get_db)
) -> list[RuleOut]:
    rules = db.scalars(select(ValidationRule).order_by(ValidationRule.code))
    return [RuleOut.model_validate(r) for r in rules]


@router.patch("/validation-rules/{code}", response_model=RuleOut)
def update_rule(
    code: str,
    body: RuleUpdate,
    request: Request,
    actor: User = Depends(require(Permission.RULES_MANAGE)),
    db: Session = Depends(get_db),
) -> RuleOut:
    rule = db.get(ValidationRule, code)
    if rule is None:
        raise HTTPException(404, detail="rule_not_found")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "params" in changes:
        # Only known parameters, with the same type as the default (no free-form config).
        defaults = RULE_DEFAULTS[code][1]
        problems = sorted(
            k
            for k, v in changes["params"].items()
            if k not in defaults or not _param_ok(defaults[k], v)
        )
        if problems:
            raise HTTPException(422, detail={"code": "invalid_params", "problems": problems})
        changes["params"] = {**rule.params, **changes["params"]}
    before = audit.snapshot(rule, ("enabled", "severity", "params"))
    for key, value in changes.items():
        setattr(rule, key, value)
    rule.updated_by = actor.id
    db.flush()
    audit.record(
        db,
        action="rule.update",
        entity="validation_rule",
        entity_id=code,
        actor=actor,
        before=before,
        after=audit.snapshot(rule, ("enabled", "severity", "params")),
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(rule)
    return RuleOut.model_validate(rule)
