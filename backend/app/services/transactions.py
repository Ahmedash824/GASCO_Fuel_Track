"""Fuel transaction lifecycle.

    create ──> submitted ──verify──> verified
         └──> needs_review ─┘   (warning flags)
    submitted / needs_review / verified ──reject (reason)──> rejected
    submitted / needs_review / verified ──correct (reason)──> submitted | needs_review

- Create is idempotent on `client_uuid` (the phone may resend after a lost response).
- `driver_values` keeps what the driver submitted, unchanged forever; corrections change
  the working values and are audited with before/after and a mandatory reason.
- Separation of duties: nobody verifies a transaction they submitted themselves.
- Optimistic locking: actions carry the `version` the user saw; a stale version is 409.
- After every change the flags of the transaction and its time-neighbours are recomputed
  (an odometer correction can clear or raise a neighbour's ODO flag) and the vehicle's
  consumption segments are rebuilt.
"""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.storage import Storage
from app.models import (
    Attachment,
    DriverProfile,
    FuelTransaction,
    User,
    Vehicle,
    VehicleAssignment,
)
from app.models.analytics import Severity
from app.models.identity import Role
from app.models.transactions import TransactionSource, TransactionStatus
from app.services import audit, consumption, ocr, photos
from app.services.fleet import visible_vehicles_clause
from app.services.validation import Flag, evaluate, load_rules, worst

EDITABLE = (
    "vehicle_id",
    "fueled_at",
    "odometer_km",
    "quantity",
    "unit_price",
    "total_amount",
    "fuel_type",
    "fill_type",
    "station_id",
    "station_name_raw",
    "receipt_no",
    "payment_method",
)
MAX_ATTACHMENTS = 6


class TxError(Exception):
    def __init__(self, code: str, status_code: int = 422, flags: list[Flag] | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.flags = flags or []


def _now() -> datetime:
    return datetime.now(UTC)


def snapshot(tx: FuelTransaction) -> dict[str, Any]:
    return audit.snapshot(tx, EDITABLE)


# ----------------------------------------------------------------------------- scoping


def visible_clause(actor: User) -> ColumnElement[bool]:
    """Drivers see what they submitted; staff see transactions of vehicles in scope.
    Use with a query joined to Vehicle."""
    if actor.role == Role.DRIVER:
        return FuelTransaction.submitted_by == actor.id
    return visible_vehicles_clause(actor)


def base_query() -> Select[tuple[FuelTransaction]]:
    return select(FuelTransaction).join(Vehicle, Vehicle.id == FuelTransaction.vehicle_id)


def get_visible(db: Session, actor: User, tx_id: uuid.UUID) -> FuelTransaction:
    query = base_query().where(FuelTransaction.id == tx_id, visible_clause(actor))
    tx: FuelTransaction | None = db.scalars(query).first()
    if tx is None:
        raise TxError("transaction_not_found", 404)
    return tx


def _check_version(tx: FuelTransaction, version: int) -> None:
    if tx.version != version:
        raise TxError("version_conflict", 409)


# ----------------------------------------------------------------------------- helpers


def _driver_profile(db: Session, user: User) -> DriverProfile | None:
    return db.scalars(select(DriverProfile).where(DriverProfile.user_id == user.id)).first()


def _assigned_driver(db: Session, vehicle_id: uuid.UUID, at: datetime) -> uuid.UUID | None:
    return db.scalars(
        select(VehicleAssignment.driver_id).where(
            VehicleAssignment.vehicle_id == vehicle_id,
            VehicleAssignment.assigned_from <= at,
            (VehicleAssignment.assigned_to.is_(None)) | (VehicleAssignment.assigned_to > at),
        )
    ).first()


def _visible_vehicle(db: Session, actor: User, vehicle_id: uuid.UUID) -> Vehicle:
    vehicle = db.scalars(
        select(Vehicle).where(Vehicle.id == vehicle_id, visible_vehicles_clause(actor))
    ).first()
    if vehicle is None:
        raise TxError("vehicle_not_found", 404)
    return vehicle


def _flush(db: Session) -> None:
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        message = str(exc.orig)
        if "uq_fuel_transactions_station_receipt_day" in message:
            raise TxError("duplicate_receipt", 409) from None
        if "client_uuid" in message:
            raise TxError("client_uuid_conflict", 409) from None
        raise TxError("invalid_transaction") from None


def refresh_flags(db: Session, tx: FuelTransaction, *, set_status: bool) -> list[Flag]:
    flags = evaluate(db, tx, load_rules(db))
    tx.validation_flags = [f.as_json() for f in flags]
    if set_status and tx.status in (TransactionStatus.SUBMITTED, TransactionStatus.NEEDS_REVIEW):
        tx.status = (
            TransactionStatus.NEEDS_REVIEW
            if worst(flags) in (Severity.WARNING, Severity.ERROR)
            else TransactionStatus.SUBMITTED
        )
    return flags


def _refresh_vehicle(db: Session, vehicle_id: uuid.UUID, changed: FuelTransaction) -> None:
    """Re-flag the other pending transactions of the vehicle (odometer and duplicate
    checks depend on neighbours), then rebuild consumption."""
    others = db.scalars(
        select(FuelTransaction).where(
            FuelTransaction.vehicle_id == vehicle_id,
            FuelTransaction.id != changed.id,
            FuelTransaction.status != TransactionStatus.REJECTED,
        )
    ).all()
    for other in others:
        # Verified records keep their status; their flags still show the current picture.
        refresh_flags(db, other, set_status=True)
    db.flush()
    consumption.recompute_vehicle(db, vehicle_id)


# ----------------------------------------------------------------------------- create


def create(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None
) -> tuple[FuelTransaction, bool]:
    """Return (transaction, created). A repeated client_uuid returns the original."""
    existing = db.scalars(
        select(FuelTransaction).where(FuelTransaction.client_uuid == data["client_uuid"])
    ).first()
    if existing is not None:
        if existing.submitted_by != actor.id:
            raise TxError("client_uuid_conflict", 409)
        return existing, False

    if actor.role == Role.DRIVER:
        profile = _driver_profile(db, actor)
        if profile is None:
            raise TxError("driver_profile_missing", 403)
        vehicle = db.get(Vehicle, data["vehicle_id"])
        # A driver may only submit for a vehicle they were responsible for at that time.
        if vehicle is None or _assigned_driver(db, vehicle.id, data["fueled_at"]) != profile.id:
            raise TxError("vehicle_not_assigned", 403)
        driver_id: uuid.UUID | None = profile.id
        source = TransactionSource.MOBILE
    else:
        vehicle = _visible_vehicle(db, actor, data["vehicle_id"])
        driver_id = data.get("driver_id") or _assigned_driver(db, vehicle.id, data["fueled_at"])
        if data.get("driver_id") and db.get(DriverProfile, data["driver_id"]) is None:
            raise TxError("driver_not_found", 404)
        source = TransactionSource.WEB_MANUAL

    values = {k: data.get(k) for k in EDITABLE if k != "vehicle_id"}
    tx = FuelTransaction(
        client_uuid=data["client_uuid"],
        vehicle_id=vehicle.id,
        driver_id=driver_id,
        submitted_by=actor.id,
        source=source,
        submitted_at=data.get("submitted_at"),
        received_at=_now(),
        unit="m3" if data["fuel_type"] == "cng" else "L",
        status=TransactionStatus.SUBMITTED,
        # What the driver (or clerk) entered, kept unchanged forever.
        driver_values={k: audit.snapshot_value(v) for k, v in values.items()},
        validation_flags=[],
        **values,
    )
    db.add(tx)
    _flush(db)
    flags = refresh_flags(db, tx, set_status=True)
    if worst(flags) == Severity.ERROR:
        raise TxError("validation_failed", 422, [f for f in flags if f.severity == "error"])
    _flush(db)
    audit.record(
        db,
        action="transaction.create",
        entity="fuel_transaction",
        entity_id=tx.id,
        actor=actor,
        after={**snapshot(tx), "status": tx.status, "source": source},
        ip=ip,
    )
    _refresh_vehicle(db, vehicle.id, tx)
    return tx, True


# ----------------------------------------------------------------------------- review actions


def verify(
    db: Session, *, actor: User, tx: FuelTransaction, version: int, note: str | None, ip: str | None
) -> FuelTransaction:
    _check_version(tx, version)
    if tx.status not in (TransactionStatus.SUBMITTED, TransactionStatus.NEEDS_REVIEW):
        raise TxError("invalid_status", 409)
    if tx.submitted_by == actor.id:
        raise TxError("cannot_verify_own", 403)  # separation of duties
    if any(f.get("severity") == "error" for f in tx.validation_flags):
        raise TxError("has_errors")
    tx.status = TransactionStatus.VERIFIED
    tx.verified_by = actor.id
    tx.verified_at = _now()
    _flush(db)
    audit.record(
        db,
        action="transaction.verify",
        entity="fuel_transaction",
        entity_id=tx.id,
        actor=actor,
        after={"status": tx.status, "flags": [f["code"] for f in tx.validation_flags]},
        reason=note,
        ip=ip,
    )
    consumption.recompute_vehicle(db, tx.vehicle_id)
    return tx


def reject(
    db: Session, *, actor: User, tx: FuelTransaction, version: int, reason: str, ip: str | None
) -> FuelTransaction:
    _check_version(tx, version)
    if tx.status == TransactionStatus.REJECTED:
        raise TxError("invalid_status", 409)
    before = tx.status
    tx.status = TransactionStatus.REJECTED
    tx.rejection_reason = reason
    _flush(db)
    audit.record(
        db,
        action="transaction.reject",
        entity="fuel_transaction",
        entity_id=tx.id,
        actor=actor,
        before={"status": before},
        after={"status": tx.status},
        reason=reason,
        ip=ip,
    )
    _refresh_vehicle(db, tx.vehicle_id, tx)
    return tx


def correct(
    db: Session,
    *,
    actor: User,
    tx: FuelTransaction,
    version: int,
    changes: dict[str, Any],
    reason: str,
    ip: str | None,
) -> FuelTransaction:
    _check_version(tx, version)
    if tx.status == TransactionStatus.REJECTED:
        raise TxError("invalid_status", 409)
    changes = {k: v for k, v in changes.items() if getattr(tx, k) != v}
    if not changes:
        raise TxError("no_changes")
    old_vehicle = tx.vehicle_id
    if "vehicle_id" in changes:
        _visible_vehicle(db, actor, changes["vehicle_id"])
    before = {**snapshot(tx), "status": tx.status}

    for key, value in changes.items():
        setattr(tx, key, value)
    if "fuel_type" in changes:
        tx.unit = "m3" if tx.fuel_type == "cng" else "L"
    if {"vehicle_id", "fueled_at"} & changes.keys() and tx.source != TransactionSource.MOBILE:
        tx.driver_id = _assigned_driver(db, tx.vehicle_id, tx.fueled_at)
    if tx.status == TransactionStatus.VERIFIED:
        # Changed values must be verified again.
        tx.status = TransactionStatus.SUBMITTED
        tx.verified_by = None
        tx.verified_at = None
    _flush(db)
    flags = refresh_flags(db, tx, set_status=True)
    if worst(flags) == Severity.ERROR:
        raise TxError("validation_failed", 422, [f for f in flags if f.severity == "error"])
    _flush(db)
    audit.record(
        db,
        action="transaction.correct",
        entity="fuel_transaction",
        entity_id=tx.id,
        actor=actor,
        before=before,
        after={**snapshot(tx), "status": tx.status},
        reason=reason,
        ip=ip,
    )
    _refresh_vehicle(db, tx.vehicle_id, tx)
    if old_vehicle != tx.vehicle_id:
        _refresh_vehicle(db, old_vehicle, tx)
    return tx


# ----------------------------------------------------------------------------- photos


def attach_photo(
    db: Session,
    *,
    actor: User,
    tx: FuelTransaction,
    kind: str,
    data: bytes,
    storage: Storage,
    device_id: uuid.UUID | None,
    ip: str | None,
) -> tuple[Attachment, bool]:
    """Return (attachment, created). Uploading the same file to the same transaction again
    (a phone retrying after a lost response) returns the existing attachment, whatever the
    record's status is by now, so the retry is harmless."""
    if actor.role == Role.DRIVER and tx.submitted_by != actor.id:
        raise TxError("transaction_not_found", 404)
    existing = db.scalars(
        select(Attachment).where(
            Attachment.transaction_id == tx.id,
            Attachment.sha256 == hashlib.sha256(data).hexdigest(),
        )
    ).first()
    if existing is not None:
        return existing, False
    if tx.status in (TransactionStatus.VERIFIED, TransactionStatus.REJECTED):
        raise TxError("invalid_status", 409)  # evidence is fixed once reviewed
    count = len(db.scalars(select(Attachment.id).where(Attachment.transaction_id == tx.id)).all())
    if count >= MAX_ATTACHMENTS:
        raise TxError("too_many_attachments")
    try:
        photo = photos.process(data)
    except photos.PhotoError as exc:
        raise TxError(exc.code) from None

    attachment_id = uuid.uuid4()
    original_key, served_key = photos.storage_keys(tx.id, attachment_id, photo.extension)
    storage.put(original_key, photo.original)
    storage.put(served_key, photo.served)
    attachment = Attachment(
        id=attachment_id,
        transaction_id=tx.id,
        kind=kind,
        storage_key=original_key,
        mime=photo.mime,
        size_bytes=len(photo.original),
        sha256=photo.sha256,
        phash=photo.dhash,
        width=photo.width,
        height=photo.height,
        captured_at=photo.captured_at,
        device_id=device_id,
        source="camera",
        exif=photo.exif or None,
    )
    db.add(attachment)
    _flush(db)
    refresh_flags(db, tx, set_status=True)
    _flush(db)
    audit.record(
        db,
        action="attachment.add",
        entity="fuel_transaction",
        entity_id=tx.id,
        actor=actor,
        after={"attachment_id": str(attachment_id), "kind": kind, "sha256": photo.sha256},
        ip=ip,
    )
    ocr.enqueue_attachment(db, attachment, tx.submitted_by)  # receipts only; no-op if OCR off
    return attachment, True


def served_key(attachment: Attachment) -> str:
    return photos.storage_keys(
        attachment.transaction_id, attachment.id, attachment.storage_key.rsplit(".", 1)[-1]
    )[1]


def counts(db: Session, tx_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    out: dict[uuid.UUID, int] = {}
    query = select(Attachment.transaction_id).where(Attachment.transaction_id.in_(tx_ids))
    for tid in db.scalars(query):
        out[tid] = out.get(tid, 0) + 1
    return out
