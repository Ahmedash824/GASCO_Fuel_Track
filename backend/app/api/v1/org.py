"""Reference data: departments, operational areas, stations, official fuel prices."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import Department, FuelPrice, OperationalArea, Station, User
from app.models.base import RecordStatus
from app.schemas.fleet import (
    DepartmentCreate,
    DepartmentDetail,
    DepartmentUpdate,
    FuelPriceCreate,
    FuelPriceOut,
    OrgUnitCreate,
    OrgUnitDetail,
    OrgUnitUpdate,
    StationCreate,
    StationOut,
    StationUpdate,
)
from app.services import reference
from app.services.fleet import FleetRuleError

router = APIRouter(tags=["reference data"])


def _http(exc: FleetRuleError) -> HTTPException:
    return HTTPException(exc.status_code, detail=exc.code)


def _get(db: Session, model: type, item_id: uuid.UUID, code: str):  # type: ignore[no-untyped-def]
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(404, detail=code)
    return item


# ----------------------------------------------------------------------------- departments


@router.get("/departments", response_model=list[DepartmentDetail])
def list_departments(
    include_inactive: bool = False,
    _: User = Depends(require(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> list[DepartmentDetail]:
    q = select(Department).order_by(Department.code)
    if not include_inactive:
        q = q.where(Department.status == RecordStatus.ACTIVE)
    return [DepartmentDetail.model_validate(r) for r in db.scalars(q)]


@router.post("/departments", response_model=DepartmentDetail, status_code=status.HTTP_201_CREATED)
def create_department(
    body: DepartmentCreate,
    request: Request,
    actor: User = Depends(require(Permission.ORG_MANAGE)),
    db: Session = Depends(get_db),
) -> DepartmentDetail:
    try:
        unit = reference.create_org_unit(
            db, Department, actor=actor, data=body.model_dump(), ip=client_ip(request)
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return DepartmentDetail.model_validate(unit)


@router.patch("/departments/{unit_id}", response_model=DepartmentDetail)
def update_department(
    unit_id: uuid.UUID,
    body: DepartmentUpdate,
    request: Request,
    actor: User = Depends(require(Permission.ORG_MANAGE)),
    db: Session = Depends(get_db),
) -> DepartmentDetail:
    unit = _get(db, Department, unit_id, "department_not_found")
    try:
        reference.update_org_unit(
            db,
            unit,
            actor=actor,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return DepartmentDetail.model_validate(unit)


# ----------------------------------------------------------------------------- areas


@router.get("/areas", response_model=list[OrgUnitDetail])
def list_areas(
    include_inactive: bool = False,
    _: User = Depends(require(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> list[OrgUnitDetail]:
    q = select(OperationalArea).order_by(OperationalArea.code)
    if not include_inactive:
        q = q.where(OperationalArea.status == RecordStatus.ACTIVE)
    return [OrgUnitDetail.model_validate(r) for r in db.scalars(q)]


@router.post("/areas", response_model=OrgUnitDetail, status_code=status.HTTP_201_CREATED)
def create_area(
    body: OrgUnitCreate,
    request: Request,
    actor: User = Depends(require(Permission.ORG_MANAGE)),
    db: Session = Depends(get_db),
) -> OrgUnitDetail:
    try:
        unit = reference.create_org_unit(
            db, OperationalArea, actor=actor, data=body.model_dump(), ip=client_ip(request)
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return OrgUnitDetail.model_validate(unit)


@router.patch("/areas/{unit_id}", response_model=OrgUnitDetail)
def update_area(
    unit_id: uuid.UUID,
    body: OrgUnitUpdate,
    request: Request,
    actor: User = Depends(require(Permission.ORG_MANAGE)),
    db: Session = Depends(get_db),
) -> OrgUnitDetail:
    unit = _get(db, OperationalArea, unit_id, "area_not_found")
    try:
        reference.update_org_unit(
            db,
            unit,
            actor=actor,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return OrgUnitDetail.model_validate(unit)


# ----------------------------------------------------------------------------- stations


@router.get("/stations", response_model=list[StationOut])
def list_stations(
    include_inactive: bool = False,
    area_id: uuid.UUID | None = None,
    _: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> list[StationOut]:
    q = select(Station).order_by(Station.name)
    if not include_inactive:
        q = q.where(Station.status == RecordStatus.ACTIVE)
    if area_id:
        q = q.where(Station.area_id == area_id)
    return [StationOut.model_validate(r) for r in db.scalars(q)]


@router.post("/stations", response_model=StationOut, status_code=status.HTTP_201_CREATED)
def create_station(
    body: StationCreate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> StationOut:
    try:
        station = reference.create_station(
            db, actor=actor, data=body.model_dump(), ip=client_ip(request)
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return StationOut.model_validate(station)


@router.patch("/stations/{station_id}", response_model=StationOut)
def update_station(
    station_id: uuid.UUID,
    body: StationUpdate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> StationOut:
    station = _get(db, Station, station_id, "station_not_found")
    try:
        reference.update_station(
            db,
            station,
            actor=actor,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return StationOut.model_validate(station)


# ----------------------------------------------------------------------------- fuel prices


@router.get("/fuel-prices", response_model=list[FuelPriceOut])
def list_fuel_prices(
    fuel_type: Literal["gasoline_80", "gasoline_92", "gasoline_95", "diesel", "cng"] | None = None,
    _: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> list[FuelPriceOut]:
    q = select(FuelPrice).order_by(FuelPrice.fuel_type, FuelPrice.effective_from.desc())
    if fuel_type:
        q = q.where(FuelPrice.fuel_type == fuel_type)
    return [FuelPriceOut.model_validate(r) for r in db.scalars(q)]


@router.post("/fuel-prices", response_model=FuelPriceOut, status_code=status.HTTP_201_CREATED)
def add_fuel_price(
    body: FuelPriceCreate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> FuelPriceOut:
    try:
        price = reference.add_fuel_price(
            db,
            actor=actor,
            fuel_type=body.fuel_type,
            unit_price=body.unit_price,
            effective_from=body.effective_from,
            source_note=body.source_note,
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return FuelPriceOut.model_validate(price)
