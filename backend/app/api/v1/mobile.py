"""Endpoints for the driver mobile app (Phase 5).

GET /me/driver-context: everything the app caches to work offline at the pump: the
driver's vehicles with their last known odometer (for instant hints), stations, current
official prices, and the server time (to warn about a wrong phone clock).

GET /app/mobile-version: public; lets an outdated app tell the driver to update before
it submits data in an old format.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.core.config import get_settings
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import (
    DriverProfile,
    FuelPrice,
    FuelTransaction,
    Station,
    User,
    Vehicle,
    VehicleAssignment,
)
from app.models.base import RecordStatus
from app.models.identity import Role
from app.models.transactions import TransactionStatus

router = APIRouter(tags=["mobile"])


class DriverVehicle(BaseModel):
    id: uuid.UUID
    plate_no: str
    fleet_no: str | None
    make: str
    model: str
    fuel_type: str
    secondary_fuel_type: str | None
    tank_capacity_l: Decimal | None
    cng_capacity_m3: Decimal | None
    status: str
    assigned_from: datetime
    last_odometer_km: int | None
    last_fueled_at: datetime | None


class DriverStation(BaseModel):
    id: uuid.UUID
    name: str
    brand: str | None


class CurrentPrice(BaseModel):
    fuel_type: str
    unit_price: Decimal
    effective_from: date


class DriverContext(BaseModel):
    server_time: datetime
    vehicles: list[DriverVehicle]
    stations: list[DriverStation]
    prices: list[CurrentPrice]


class MobileVersion(BaseModel):
    min_version: str
    latest_version: str


@router.get("/me/driver-context", response_model=DriverContext)
def driver_context(
    actor: User = Depends(require(Permission.TX_SUBMIT)), db: Session = Depends(get_db)
) -> DriverContext:
    if actor.role != Role.DRIVER:
        raise HTTPException(403, detail="drivers_only")
    profile = db.scalars(select(DriverProfile).where(DriverProfile.user_id == actor.id)).first()
    if profile is None:
        raise HTTPException(403, detail="driver_profile_missing")
    now = datetime.now(UTC)

    last = (
        select(
            FuelTransaction.vehicle_id,
            func.max(FuelTransaction.odometer_km).label("odo"),
            func.max(FuelTransaction.fueled_at).label("at"),
        )
        .where(FuelTransaction.status != TransactionStatus.REJECTED)
        .group_by(FuelTransaction.vehicle_id)
        .subquery()
    )
    rows = db.execute(
        select(Vehicle, VehicleAssignment.assigned_from, last.c.odo, last.c.at)
        .join(VehicleAssignment, VehicleAssignment.vehicle_id == Vehicle.id)
        .outerjoin(last, last.c.vehicle_id == Vehicle.id)
        .where(
            VehicleAssignment.driver_id == profile.id,
            VehicleAssignment.assigned_from <= now,
            (VehicleAssignment.assigned_to.is_(None)) | (VehicleAssignment.assigned_to > now),
        )
        .order_by(Vehicle.plate_no)
    ).all()
    vehicles = [
        DriverVehicle(
            id=v.id,
            plate_no=v.plate_no,
            fleet_no=v.fleet_no,
            make=v.make,
            model=v.model,
            fuel_type=v.fuel_type,
            secondary_fuel_type=v.secondary_fuel_type,
            tank_capacity_l=v.tank_capacity_l,
            cng_capacity_m3=v.cng_capacity_m3,
            status=v.status,
            assigned_from=assigned_from,
            # Fall back to the vehicle's starting odometer before its first fill.
            last_odometer_km=odo if odo is not None else v.initial_odometer_km,
            last_fueled_at=at,
        )
        for v, assigned_from, odo, at in rows
    ]
    stations = db.scalars(
        select(Station).where(Station.status == RecordStatus.ACTIVE).order_by(Station.name)
    ).all()
    today = now.date()
    prices = db.scalars(
        select(FuelPrice)
        .where(
            FuelPrice.effective_from <= today,
            (FuelPrice.effective_to.is_(None)) | (FuelPrice.effective_to > today),
        )
        .order_by(FuelPrice.fuel_type)
    ).all()
    return DriverContext(
        server_time=now,
        vehicles=vehicles,
        stations=[DriverStation(id=s.id, name=s.name, brand=s.brand) for s in stations],
        prices=[
            CurrentPrice(
                fuel_type=p.fuel_type, unit_price=p.unit_price, effective_from=p.effective_from
            )
            for p in prices
        ],
    )


@router.get("/app/mobile-version", response_model=MobileVersion)
def mobile_version() -> MobileVersion:
    settings = get_settings()
    return MobileVersion(
        min_version=settings.mobile_min_version, latest_version=settings.mobile_latest_version
    )
