import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, enum_check
from app.models.fleet import FuelType


class TransactionSource(StrEnum):
    MOBILE = "mobile"
    WEB_MANUAL = "web_manual"
    IMPORT = "import"


class TransactionStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    NEEDS_REVIEW = "needs_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


class FillType(StrEnum):
    FULL = "full"
    PARTIAL = "partial"


class QuantityUnit(StrEnum):
    LITRE = "L"
    CUBIC_METRE = "m3"


class PaymentMethod(StrEnum):
    FUEL_CARD = "fuel_card"
    CASH = "cash"
    COUPON = "coupon"
    OTHER = "other"


class FuelTransaction(UUIDPk, Timestamps, Base):
    __tablename__ = "fuel_transactions"
    __table_args__ = (
        enum_check("source", TransactionSource),
        enum_check("status", TransactionStatus),
        enum_check("fill_type", FillType),
        enum_check("fuel_type", FuelType),
        enum_check("unit", QuantityUnit),
        enum_check("payment_method", PaymentMethod),
        CheckConstraint(
            "(fuel_type = 'cng' AND unit = 'm3') OR (fuel_type <> 'cng' AND unit = 'L')",
            name="unit_matches_fuel_type",
        ),
        CheckConstraint("odometer_km > 0", name="odometer_positive"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price IS NULL OR unit_price > 0", name="unit_price_positive"),
        CheckConstraint("total_amount IS NULL OR total_amount >= 0", name="total_non_negative"),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL",
            name="rejection_requires_reason",
        ),
        CheckConstraint(
            "status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="verification_requires_verifier",
        ),
        Index("ix_fuel_transactions_vehicle_fueled_at", "vehicle_id", "fueled_at"),
        Index("ix_fuel_transactions_vehicle_odometer", "vehicle_id", "odometer_km"),
        # Hard duplicate guard: same receipt number at the same known station on the same
        # local day. Rejected records do not block a corrected resubmission.
        Index(
            "uq_fuel_transactions_station_receipt_day",
            "station_id",
            "receipt_no",
            "fueled_local_date",
            unique=True,
            postgresql_where=text(
                "station_id IS NOT NULL AND receipt_no IS NOT NULL AND status <> 'rejected'"
            ),
        ),
    )

    # Idempotency key generated on the phone; resubmitting returns the existing record.
    client_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("driver_profiles.id", ondelete="RESTRICT"), index=True
    )
    submitted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    source: Mapped[str] = mapped_column(String(16))

    fueled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Local (Africa/Cairo) calendar day of the fueling; used for duplicate checks and reports.
    fueled_local_date: Mapped[date] = mapped_column(
        Date, Computed("((fueled_at AT TIME ZONE 'Africa/Cairo')::date)", persisted=True)
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # device clock
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )  # server clock

    odometer_km: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    unit: Mapped[str] = mapped_column(String(4))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    fuel_type: Mapped[str] = mapped_column(String(16))
    fill_type: Mapped[str] = mapped_column(String(8))
    station_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT")
    )
    station_name_raw: Mapped[str | None] = mapped_column(String(200))
    receipt_no: Mapped[str | None] = mapped_column(String(64))
    payment_method: Mapped[str] = mapped_column(String(16))

    status: Mapped[str] = mapped_column(
        String(16), server_default=TransactionStatus.SUBMITTED.value
    )
    driver_values: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    ocr_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validation_flags: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}


class AttachmentKind(StrEnum):
    RECEIPT = "receipt"
    ODOMETER = "odometer"
    PUMP = "pump"
    OTHER = "other"


class AttachmentSource(StrEnum):
    CAMERA = "camera"
    IMPORT = "import"


class Attachment(UUIDPk, Timestamps, Base):
    __tablename__ = "attachments"
    __table_args__ = (
        enum_check("kind", AttachmentKind),
        enum_check("source", AttachmentSource),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fuel_transactions.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    mime: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    phash: Mapped[str | None] = mapped_column(String(32), index=True)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT")
    )
    source: Mapped[str] = mapped_column(String(16), server_default=AttachmentSource.CAMERA.value)
    exif: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class AuditLog(Base):
    """Append-only. UPDATE/DELETE/TRUNCATE are blocked by a trigger (migration 0001)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_entity", "entity", "entity_id"),
        Index("ix_audit_log_at", "at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_role: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(45))
