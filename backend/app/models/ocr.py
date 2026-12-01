"""OCR results, which double as the OCR work queue (Phase 7).

A row is created `queued`; the worker claims it with FOR UPDATE SKIP LOCKED, runs the engine
and stores `done` (lines, fields) or `failed` (error). Two purposes:

- `prefill`: a driver's phone sent a receipt photo before submitting, and waits for the
  values. The image is kept only until it is read (`image_key` is cleared when deleted).
- `attachment`: a receipt attached to a transaction, read for the supervisor and for the
  OCR_MISMATCH rule. The image is the evidence photo itself (not copied).

Rows are kept after processing: comparing OCR with verified values measures accuracy.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPk, enum_check


class OcrPurpose(StrEnum):
    PREFILL = "prefill"
    ATTACHMENT = "attachment"


class OcrStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class OcrResult(UUIDPk, Base):
    __tablename__ = "ocr_results"
    __table_args__ = (
        enum_check("purpose", OcrPurpose),
        enum_check("status", OcrStatus),
        CheckConstraint(
            "purpose <> 'attachment' OR attachment_id IS NOT NULL", name="attachment_required"
        ),
        CheckConstraint("kind IN ('receipt', 'odometer')", name="kind_valid"),
        # The worker's claim query: oldest queued first, pre-fill (a driver waiting) first.
        Index("ix_ocr_results_queue", "status", "purpose", "created_at"),
        Index("ix_ocr_results_attachment_id", "attachment_id"),
        Index("ix_ocr_results_requested_by_created_at", "requested_by", "created_at"),
    )

    purpose: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16), server_default=text("'receipt'"))
    attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE")
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    image_key: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default=OcrStatus.QUEUED.value)
    engine: Mapped[str | None] = mapped_column(String(32))
    engine_version: Mapped[str | None] = mapped_column(String(64))
    raw_text: Mapped[str | None] = mapped_column(Text)
    lines: Mapped[list[Any] | None] = mapped_column(JSONB)
    fields: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(200))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
