"""Validation rule configuration and computed consumption segments (Phase 4)."""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, enum_check


class Severity(StrEnum):
    """info: shown only; warning: transaction goes to review; error: blocks submission."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ValidationRule(Timestamps, Base):
    """Thresholds live here, not in code, so they can be tuned during the pilot."""

    __tablename__ = "validation_rules"
    __table_args__ = (enum_check("severity", Severity),)

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    severity: Mapped[str] = mapped_column(String(8))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    description: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )


class FuelStream(StrEnum):
    """Consumption is computed separately for liquid fuel and natural gas."""

    LIQUID = "liquid"
    CNG = "cng"


class ConsumptionSegment(UUIDPk, Base):
    """Distance and fuel between two consecutive FULL fills of one vehicle and fuel stream.

    Derived data: deleted and rebuilt for the whole vehicle whenever one of its
    transactions changes (services/consumption.py).
    """

    __tablename__ = "consumption_segments"
    __table_args__ = (
        enum_check("fuel_stream", FuelStream),
        CheckConstraint("tx_count >= 1", name="tx_count_positive"),
        Index("ix_consumption_segments_vehicle_end", "vehicle_id", "end_at"),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    fuel_stream: Mapped[str] = mapped_column(String(8))
    start_tx_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fuel_transactions.id", ondelete="CASCADE")
    )
    end_tx_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fuel_transactions.id", ondelete="CASCADE")
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    start_odometer_km: Mapped[int] = mapped_column(Integer)
    end_odometer_km: Mapped[int] = mapped_column(Integer)
    distance_km: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # fills after start, up to end
    unit: Mapped[str] = mapped_column(String(4))
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # NULL if any amount unknown
    per_100km: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))  # L or m³ per 100 km
    km_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    cost_per_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    tx_count: Mapped[int] = mapped_column(Integer)  # fills counted in quantity
    driver_count: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    fully_verified: Mapped[bool] = mapped_column(Boolean)
    is_valid: Mapped[bool] = mapped_column(Boolean)
    issues: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
