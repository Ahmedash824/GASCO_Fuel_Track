"""Reference data: departments, operational areas, stations, official fuel prices."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Department,
    FuelPrice,
    OperationalArea,
    Station,
    User,
    Vehicle,
)
from app.models.base import RecordStatus
from app.models.identity import UserStatus
from app.services import audit
from app.services.fleet import FleetRuleError, flush_or_raise

OrgModel = type[Department] | type[OperationalArea]


# ----------------------------------------------------------------------------- org units


def create_org_unit(
    db: Session, model: OrgModel, *, actor: User, data: dict[str, Any], ip: str | None
) -> Department | OperationalArea:
    if db.scalars(select(model.id).where(model.code == data["code"])).first():
        raise FleetRuleError("code_taken", 409)
    unit = model(**data)
    db.add(unit)
    flush_or_raise(db, "invalid_org_unit")
    db.refresh(unit)
    audit.record(
        db,
        action=f"{model.__tablename__[:-1]}.create"[:32],
        entity=model.__tablename__,
        entity_id=unit.id,
        actor=actor,
        after=audit.snapshot(unit, tuple(data)),
        ip=ip,
    )
    return unit


def update_org_unit(
    db: Session,
    unit: Department | OperationalArea,
    *,
    actor: User,
    changes: dict[str, Any],
    ip: str | None,
) -> Department | OperationalArea:
    changes = {k: v for k, v in changes.items() if getattr(unit, k) != v}
    if not changes:
        return unit
    if changes.get("status") == RecordStatus.INACTIVE:
        _ensure_unused(db, unit)
    before = audit.snapshot(unit, tuple(changes))
    for key, value in changes.items():
        setattr(unit, key, value)
    flush_or_raise(db, "invalid_org_unit")
    audit.record(
        db,
        action=f"{unit.__tablename__[:-1]}.update"[:32],
        entity=unit.__tablename__,
        entity_id=unit.id,
        actor=actor,
        before=before,
        after=audit.snapshot(unit, tuple(changes)),
        ip=ip,
    )
    return unit


def _ensure_unused(db: Session, unit: Department | OperationalArea) -> None:
    """An organisation unit with active people or vehicles cannot be deactivated."""
    if isinstance(unit, Department):
        user_col, vehicle_col = User.department_id, Vehicle.department_id
    else:
        user_col, vehicle_col = User.area_id, Vehicle.area_id
    users = db.scalar(
        select(func.count())
        .select_from(User)
        .where(user_col == unit.id, User.status != UserStatus.INACTIVE)
    )
    vehicles = db.scalar(
        select(func.count())
        .select_from(Vehicle)
        .where(vehicle_col == unit.id, Vehicle.status != "inactive")
    )
    if users or vehicles:
        raise FleetRuleError("org_unit_in_use", 409)


# ----------------------------------------------------------------------------- stations

STATION_FIELDS = ("name", "brand", "area_id", "address", "status")


def _station_name_free(db: Session, name: str, exclude: uuid.UUID | None) -> None:
    q = select(Station.id).where(func.lower(Station.name) == name.lower())
    if exclude:
        q = q.where(Station.id != exclude)
    if db.scalars(q).first():
        raise FleetRuleError("station_name_taken", 409)


def _check_area(db: Session, area_id: uuid.UUID | None) -> None:
    if area_id is None:
        return
    area = db.get(OperationalArea, area_id)
    if area is None or area.status != RecordStatus.ACTIVE:
        raise FleetRuleError("unknown_area")


def create_station(db: Session, *, actor: User, data: dict[str, Any], ip: str | None) -> Station:
    _station_name_free(db, data["name"], None)
    _check_area(db, data.get("area_id"))
    station = Station(**data)
    db.add(station)
    flush_or_raise(db, "invalid_station")
    db.refresh(station)
    audit.record(
        db,
        action="station.create",
        entity="station",
        entity_id=station.id,
        actor=actor,
        after=audit.snapshot(station, STATION_FIELDS),
        ip=ip,
    )
    return station


def update_station(
    db: Session, station: Station, *, actor: User, changes: dict[str, Any], ip: str | None
) -> Station:
    changes = {k: v for k, v in changes.items() if getattr(station, k) != v}
    if not changes:
        return station
    if "name" in changes:
        _station_name_free(db, changes["name"], station.id)
    if "area_id" in changes:
        _check_area(db, changes["area_id"])
    before = audit.snapshot(station, STATION_FIELDS)
    for key, value in changes.items():
        setattr(station, key, value)
    flush_or_raise(db, "invalid_station")
    audit.record(
        db,
        action="station.update",
        entity="station",
        entity_id=station.id,
        actor=actor,
        before=before,
        after=audit.snapshot(station, STATION_FIELDS),
        ip=ip,
    )
    return station


# ----------------------------------------------------------------------------- fuel prices


def add_fuel_price(
    db: Session,
    *,
    actor: User,
    fuel_type: str,
    unit_price: Any,
    effective_from: date,
    source_note: str | None,
    ip: str | None,
) -> FuelPrice:
    """Record a new official price. The open-ended current price for the same fuel ends
    the day the new one starts, so there is never a gap or an overlap.

    A new price may not start on or before the current price's start: corrections of
    past periods would silently change the validation of past transactions, so they are
    refused here and must be handled deliberately (Phase 4 adds re-validation).
    """
    current = db.scalars(
        select(FuelPrice)
        .where(FuelPrice.fuel_type == fuel_type, FuelPrice.effective_to.is_(None))
        .with_for_update()
    ).first()
    if current is not None:
        if effective_from <= current.effective_from:
            raise FleetRuleError("price_not_after_current")
        current.effective_to = effective_from
    price = FuelPrice(
        fuel_type=fuel_type,
        unit_price=unit_price,
        effective_from=effective_from,
        source_note=source_note,
    )
    db.add(price)
    try:
        flush_or_raise(db, "invalid_price")
    except FleetRuleError:
        # Overlap with a closed historical period (exclusion constraint).
        raise FleetRuleError("price_overlap", 409) from None
    audit.record(
        db,
        action="fuel_price.create",
        entity="fuel_price",
        entity_id=price.id,
        actor=actor,
        after={
            "fuel_type": fuel_type,
            "unit_price": str(unit_price),
            "effective_from": effective_from.isoformat(),
            "closed_previous": str(current.id) if current else None,
        },
        reason=source_note,
        ip=ip,
    )
    return price
