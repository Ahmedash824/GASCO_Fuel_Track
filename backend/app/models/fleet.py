import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordStatus, Timestamps, UUIDPk, enum_check


class FuelType(StrEnum):
    GASOLINE_80 = "gasoline_80"
    GASOLINE_92 = "gasoline_92"
    GASOLINE_95 = "gasoline_95"
    DIESEL = "diesel"
    CNG = "cng"  # compressed natural gas — sold in cubic metres, not litres


class VehicleStatus(StrEnum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    INACTIVE = "inactive"


class Vehicle(UUIDPk, Timestamps, Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        enum_check("fuel_type", FuelType),
        CheckConstraint(
            "secondary_fuel_type IS NULL OR (secondary_fuel_type IN "
            "('gasoline_80','gasoline_92','gasoline_95','diesel','cng') "
            "AND secondary_fuel_type <> fuel_type)",
            name="secondary_fuel_type_valid",
        ),
        enum_check("status", VehicleStatus),
        # Liquid-fuel vehicles must have a known tank capacity (needed for the
        # "litres exceed tank" check). A CNG-only vehicle may omit it.
        CheckConstraint(
            "tank_capacity_l IS NOT NULL OR (fuel_type = 'cng' AND secondary_fuel_type IS NULL)",
            name="tank_capacity_required_for_liquid_fuel",
        ),
        CheckConstraint(
            "tank_capacity_l IS NULL OR (tank_capacity_l > 0 AND tank_capacity_l <= 2000)",
            name="tank_capacity_range",
        ),
        CheckConstraint(
            "cng_capacity_m3 IS NULL OR cng_capacity_m3 > 0", name="cng_capacity_positive"
        ),
        CheckConstraint(
            "baseline_l_per_100km IS NULL OR "
            "(baseline_l_per_100km > 0 AND baseline_l_per_100km < 200)",
            name="baseline_range",
        ),
        CheckConstraint("initial_odometer_km >= 0", name="initial_odometer_non_negative"),
        CheckConstraint(
            "model_year IS NULL OR model_year BETWEEN 1980 AND 2100", name="model_year_range"
        ),
    )

    # Canonical form from app.core.plates.normalise_plate (Phase 3), so variants collide.
    plate_no: Mapped[str] = mapped_column(String(32), unique=True)
    fleet_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    make: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    model_year: Mapped[int | None] = mapped_column(Integer)
    fuel_type: Mapped[str] = mapped_column(String(16))
    secondary_fuel_type: Mapped[str | None] = mapped_column(String(16))  # bi-fuel vehicles
    tank_capacity_l: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    cng_capacity_m3: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    baseline_l_per_100km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    area_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("operational_areas.id", ondelete="RESTRICT"), index=True
    )
    initial_odometer_km: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(16), server_default=VehicleStatus.ACTIVE.value)
    external_ref: Mapped[str | None] = mapped_column(String(100))


class VehicleAssignment(UUIDPk, Timestamps, Base):
    """Which driver is responsible for a vehicle over a period. History is never rewritten."""

    __tablename__ = "vehicle_assignments"
    __table_args__ = (
        CheckConstraint("assigned_to IS NULL OR assigned_to > assigned_from", name="period_valid"),
        # One responsible driver per vehicle at any instant (requires btree_gist).
        ExcludeConstraint(
            ("vehicle_id", "="),
            (
                func.tstzrange(
                    text("assigned_from"),
                    func.coalesce(text("assigned_to"), text("'infinity'::timestamptz")),
                    "[)",
                ),
                "&&",
            ),
            name="ex_vehicle_assignments_no_overlap",
            using="gist",
        ),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True
    )
    driver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("driver_profiles.id", ondelete="RESTRICT"), index=True
    )
    assigned_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assigned_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(Text)


class Station(UUIDPk, Timestamps, Base):
    __tablename__ = "stations"
    __table_args__ = (enum_check("status", RecordStatus),)

    name: Mapped[str] = mapped_column(String(200), unique=True)
    brand: Mapped[str | None] = mapped_column(String(100))
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("operational_areas.id", ondelete="RESTRICT")
    )
    address: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default=RecordStatus.ACTIVE.value)


class FuelPrice(UUIDPk, Timestamps, Base):
    """Official price per unit (EGP per litre, or per m³ for CNG), effective-dated."""

    __tablename__ = "fuel_prices"
    __table_args__ = (
        enum_check("fuel_type", FuelType),
        CheckConstraint("unit_price > 0", name="unit_price_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="period_valid"
        ),
        ExcludeConstraint(
            ("fuel_type", "="),
            (func.daterange(text("effective_from"), text("effective_to"), "[)"), "&&"),
            name="ex_fuel_prices_no_overlap",
            using="gist",
        ),
    )

    fuel_type: Mapped[str] = mapped_column(String(16))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)  # exclusive; NULL = current
    source_note: Mapped[str | None] = mapped_column(Text)
