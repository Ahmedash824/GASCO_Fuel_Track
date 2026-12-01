"""OCR jobs: queue, process, apply (Phase 7). See app/models/ocr.py for the lifecycle.

API side (no OCR engine needed):
- `create_prefill`: a driver's receipt photo before submitting; the phone polls `get_prefill`.
- `enqueue_attachment`: a receipt attached to a transaction. If the same photo was already
  read for pre-fill by the same driver, that result is reused instead of reading it again.

Worker side:
- `claim` (FOR UPDATE SKIP LOCKED; pre-fill first, since a driver is waiting),
  `process`, `expire_prefill`.
- `apply_to_transaction`: stores the reading as the transaction's `ocr_values` (once;
  immutable afterwards) and re-runs the validation rules, so OCR_MISMATCH can appear.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.storage import Storage
from app.models import Attachment, FuelTransaction, OcrResult, User
from app.models.ocr import OcrPurpose, OcrStatus
from app.ocr.engines import Engine
from app.ocr.receipt import extract_odometer, extract_receipt
from app.services import audit, photos
from app.services.validation import RULE_DEFAULTS, load_rules

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
STALE_RUNNING = timedelta(minutes=5)  # a worker that died mid-job


class OcrError(Exception):
    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def _now() -> datetime:
    return datetime.now(UTC)


def check_threshold(db: Session) -> float:
    """Fields below this confidence are shown as "check this" (same knob as OCR_MISMATCH)."""
    rules = load_rules(db)
    if rules.active("OCR_MISMATCH") is None:
        return float(RULE_DEFAULTS["OCR_MISMATCH"][1]["min_confidence"])
    return float(rules.param("OCR_MISMATCH", "min_confidence"))


# ----------------------------------------------------------------------------- API side


def create_prefill(db: Session, *, actor: User, data: bytes, storage: Storage) -> OcrResult:
    settings = get_settings()
    if not settings.ocr_enabled:
        raise OcrError("ocr_unavailable", 503)
    recent = db.scalar(
        select(func.count(OcrResult.id)).where(
            OcrResult.requested_by == actor.id,
            OcrResult.purpose == OcrPurpose.PREFILL,
            OcrResult.created_at > _now() - timedelta(minutes=10),
        )
    )
    if (recent or 0) >= settings.ocr_prefill_per_10min:
        raise OcrError("too_many_requests", 429)
    try:
        photo = photos.process(data)
    except photos.PhotoError as exc:
        raise OcrError(exc.code) from None
    result_id = uuid.uuid4()
    key = f"ocr-prefill/{result_id}.{photo.extension}"
    storage.put(key, photo.original)
    row = OcrResult(
        id=result_id,
        purpose=OcrPurpose.PREFILL,
        kind="receipt",
        requested_by=actor.id,
        image_key=key,
        sha256=photo.sha256,
        status=OcrStatus.QUEUED,
    )
    db.add(row)
    db.flush()
    return row


def get_prefill(db: Session, *, actor: User, result_id: uuid.UUID) -> OcrResult:
    row = db.get(OcrResult, result_id)
    # Only the driver who sent the photo may see what was read from it.
    if row is None or row.purpose != OcrPurpose.PREFILL or row.requested_by != actor.id:
        raise OcrError("not_found", 404)
    return row


def enqueue_attachment(db: Session, attachment: Attachment, submitted_by: uuid.UUID) -> None:
    """Queue OCR for a receipt photo (no-op for other photos or with OCR off)."""
    if not get_settings().ocr_enabled or attachment.kind != "receipt":
        return
    reusable = db.scalars(
        select(OcrResult)
        .where(
            OcrResult.purpose == OcrPurpose.PREFILL,
            OcrResult.status == OcrStatus.DONE,
            OcrResult.sha256 == attachment.sha256,
            OcrResult.requested_by == submitted_by,
        )
        .order_by(OcrResult.finished_at.desc())
    ).first()
    if reusable is not None:
        row = OcrResult(
            purpose=OcrPurpose.ATTACHMENT,
            kind="receipt",
            attachment_id=attachment.id,
            requested_by=submitted_by,
            sha256=attachment.sha256,
            status=OcrStatus.DONE,
            engine=reusable.engine,
            engine_version=reusable.engine_version,
            raw_text=reusable.raw_text,
            lines=reusable.lines,
            fields=reusable.fields,
            duration_ms=0,
            finished_at=_now(),
        )
        db.add(row)
        db.flush()
        apply_to_transaction(db, row)
        return
    db.add(
        OcrResult(
            purpose=OcrPurpose.ATTACHMENT,
            kind="receipt",
            attachment_id=attachment.id,
            requested_by=submitted_by,
            sha256=attachment.sha256,
            status=OcrStatus.QUEUED,
        )
    )
    db.flush()


def latest_for_attachments(
    db: Session, attachment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, OcrResult]:
    out: dict[uuid.UUID, OcrResult] = {}
    if not attachment_ids:
        return out
    rows = db.scalars(
        select(OcrResult)
        .where(OcrResult.attachment_id.in_(attachment_ids))
        .order_by(OcrResult.created_at)
    )
    for row in rows:
        if row.attachment_id is not None:
            out[row.attachment_id] = row  # the latest wins
    return out


# ----------------------------------------------------------------------------- worker side


def claim(db: Session) -> OcrResult | None:
    """Take the next job (the caller commits). Pre-fill first: a driver is waiting."""
    row = db.scalars(
        select(OcrResult)
        .where(
            or_(
                OcrResult.status == OcrStatus.QUEUED,
                (OcrResult.status == OcrStatus.RUNNING)
                & (OcrResult.started_at < _now() - STALE_RUNNING),
            ),
            OcrResult.attempts < MAX_ATTEMPTS,
        )
        .order_by((OcrResult.purpose == OcrPurpose.PREFILL).desc(), OcrResult.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if row is None:
        return None
    row.status = OcrStatus.RUNNING
    row.attempts += 1
    row.started_at = _now()
    db.flush()
    return row


def _image(db: Session, row: OcrResult, storage: Storage) -> bytes:
    if row.purpose == OcrPurpose.PREFILL:
        if row.image_key is None:
            raise OcrError("image_gone")
        return storage.get(row.image_key)
    attachment = db.get(Attachment, row.attachment_id)
    if attachment is None:
        raise OcrError("image_gone")
    return storage.get(attachment.storage_key)  # the original: best quality


def _drop_prefill_image(row: OcrResult, storage: Storage) -> None:
    if row.purpose == OcrPurpose.PREFILL and row.image_key:
        storage.delete(row.image_key)
        row.image_key = None


def process(db: Session, row: OcrResult, engine: Engine, storage: Storage) -> None:
    """Read one claimed job and store the outcome (the caller commits)."""
    if row.purpose == OcrPurpose.PREFILL and row.created_at < _now() - timedelta(
        seconds=get_settings().ocr_prefill_ttl_seconds
    ):
        _finish_failed(row, "expired", storage)
        return
    try:
        read = engine.read(_image(db, row, storage))
    except OcrError as exc:
        _finish_failed(row, exc.code, storage)
        return
    except Exception as exc:  # engine crash, unreadable image: retried, then failed
        log.warning("ocr job %s attempt %s failed: %s", row.id, row.attempts, exc)
        if row.attempts >= MAX_ATTEMPTS:
            _finish_failed(row, f"engine_error:{type(exc).__name__}", storage)
        else:
            row.status = OcrStatus.QUEUED
        return
    extraction = (
        extract_odometer(read.lines) if row.kind == "odometer" else extract_receipt(read.lines)
    )
    row.engine = read.engine
    row.engine_version = read.engine_version
    row.raw_text = read.text
    row.lines = read.lines_json()
    row.fields = extraction.as_json()
    row.duration_ms = read.duration_ms
    row.status = OcrStatus.DONE
    row.finished_at = _now()
    row.error = None
    _drop_prefill_image(row, storage)
    db.flush()
    if row.purpose == OcrPurpose.ATTACHMENT:
        apply_to_transaction(db, row)


def _finish_failed(row: OcrResult, error: str, storage: Storage) -> None:
    row.status = OcrStatus.FAILED
    row.error = error[:200]
    row.finished_at = _now()
    _drop_prefill_image(row, storage)


def expire_prefill(db: Session, storage: Storage) -> int:
    """Housekeeping: pre-fill jobs nobody waits for any more, and images left behind by a
    crash. Returns the number of rows touched."""
    cutoff = _now() - timedelta(seconds=get_settings().ocr_prefill_ttl_seconds)
    rows = db.scalars(
        select(OcrResult)
        .where(
            OcrResult.purpose == OcrPurpose.PREFILL,
            OcrResult.created_at < cutoff,
            or_(
                OcrResult.status == OcrStatus.QUEUED,
                OcrResult.image_key.is_not(None),
                (OcrResult.status == OcrStatus.RUNNING) & (OcrResult.attempts >= MAX_ATTEMPTS),
            ),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for row in rows:
        if row.status in (OcrStatus.QUEUED, OcrStatus.RUNNING):
            _finish_failed(row, "expired", storage)
        else:
            _drop_prefill_image(row, storage)
    db.flush()
    return len(rows)


def apply_to_transaction(db: Session, row: OcrResult) -> None:
    """First reading of a transaction's receipt becomes its `ocr_values` (immutable), then
    the rules run again. Imported here to avoid an import cycle with transactions."""
    from app.services import transactions

    attachment = db.get(Attachment, row.attachment_id)
    if attachment is None or not row.fields:
        return
    tx = db.get(FuelTransaction, attachment.transaction_id)
    if tx is None or tx.ocr_values is not None:
        return
    values: dict[str, Any] = dict(row.fields)
    tx.ocr_values = values
    transactions.refresh_flags(db, tx, set_status=True)
    db.flush()
    audit.record(
        db,
        action="transaction.ocr",
        entity="fuel_transaction",
        entity_id=tx.id,
        after={"ocr_values": values, "engine": row.engine, "ocr_result_id": str(row.id)},
    )
