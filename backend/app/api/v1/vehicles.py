"""Vehicles and their driver assignments."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require
from app.core.db import get_db
from app.core.permissions import Permission
from app.core.plates import PlateError, normalise_plate
from app.models import User, Vehicle, VehicleAssignment
from app.schemas.fleet import (
    AssignmentCreate,
    AssignmentEnd,
    AssignmentOut,
    CurrentDriver,
    VehicleCreate,
    VehicleOut,
    VehiclePage,
    VehicleUpdate,
)
from app.services import fleet as fleet_service
from app.services.fleet import FleetRuleError

router = APIRouter(tags=["vehicles"])


def _http(exc: FleetRuleError) -> HTTPException:
    return HTTPException(exc.status_code, detail=exc.code)


def _out(db: Session, vehicles: list[Vehicle]) -> list[VehicleOut]:
    drivers = fleet_service.current_drivers(db, [v.id for v in vehicles])
    result = []
    for v in vehicles:
        out = VehicleOut.model_validate(v)
        if v.id in drivers:
            out.current_driver = CurrentDriver(**drivers[v.id])
        result.append(out)
    return result


def _visible(db: Session, actor: User, vehicle_id: uuid.UUID) -> Vehicle:
    try:
        return fleet_service.get_visible_vehicle(db, actor, vehicle_id)
    except FleetRuleError as exc:
        raise _http(exc) from None


@router.get("/vehicles", response_model=VehiclePage)
def list_vehicles(
    q: str | None = Query(default=None, max_length=100),
    status_: Literal["active", "maintenance", "inactive"] | None = Query(
        default=None, alias="status"
    ),
    fuel_type: Literal["gasoline_80", "gasoline_92", "gasoline_95", "diesel", "cng"] | None = None,
    department_id: uuid.UUID | None = None,
    area_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> VehiclePage:
    where = [fleet_service.visible_vehicles_clause(actor)]
    if q and q.strip():
        like = f"%{q.strip()}%"
        terms = [Vehicle.fleet_no.ilike(like), Vehicle.make.ilike(like), Vehicle.model.ilike(like)]
        try:  # a typed plate in any form matches its canonical spelling
            terms.append(Vehicle.plate_no.ilike(f"%{normalise_plate(q)}%"))
        except PlateError:
            terms.append(Vehicle.plate_no.ilike(f"%{q.strip()}%"))
        where.append(or_(*terms))
    if status_:
        where.append(Vehicle.status == status_)
    if fuel_type:
        where.append(Vehicle.fuel_type == fuel_type)
    if department_id:
        where.append(Vehicle.department_id == department_id)
    if area_id:
        where.append(Vehicle.area_id == area_id)
    total = db.scalar(select(func.count()).select_from(Vehicle).where(*where)) or 0
    rows = db.scalars(
        select(Vehicle).where(*where).order_by(Vehicle.plate_no).limit(limit).offset(offset)
    ).all()
    return VehiclePage(items=_out(db, list(rows)), total=total)


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    body: VehicleCreate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> VehicleOut:
    try:
        vehicle = fleet_service.create_vehicle(
            db, actor=actor, data=body.model_dump(), ip=client_ip(request)
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return _out(db, [vehicle])[0]


@router.get("/vehicles/{vehicle_id}", response_model=VehicleOut)
def get_vehicle(
    vehicle_id: uuid.UUID,
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> VehicleOut:
    return _out(db, [_visible(db, actor, vehicle_id)])[0]


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
def update_vehicle(
    vehicle_id: uuid.UUID,
    body: VehicleUpdate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> VehicleOut:
    vehicle = _visible(db, actor, vehicle_id)
    try:
        fleet_service.update_vehicle(
            db,
            actor=actor,
            vehicle=vehicle,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    return _out(db, [vehicle])[0]


@router.get("/vehicles/{vehicle_id}/assignments", response_model=list[AssignmentOut])
def vehicle_assignments(
    vehicle_id: uuid.UUID,
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> list[AssignmentOut]:
    vehicle = _visible(db, actor, vehicle_id)
    rows = fleet_service.assignment_rows(db, VehicleAssignment.vehicle_id == vehicle.id)
    return [AssignmentOut(**r) for r in rows]


@router.post(
    "/vehicles/{vehicle_id}/assignments",
    response_model=AssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def assign(
    vehicle_id: uuid.UUID,
    body: AssignmentCreate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> AssignmentOut:
    vehicle = _visible(db, actor, vehicle_id)
    try:
        profile, _ = fleet_service.get_visible_driver(db, actor, body.driver_id)
        assignment = fleet_service.assign_driver(
            db,
            actor=actor,
            vehicle=vehicle,
            driver=profile,
            assigned_from=body.assigned_from,
            note=body.note,
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    row = fleet_service.assignment_rows(db, VehicleAssignment.id == assignment.id)[0]
    return AssignmentOut(**row)


@router.post("/assignments/{assignment_id}/end", response_model=AssignmentOut)
def end_assignment(
    assignment_id: uuid.UUID,
    body: AssignmentEnd,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> AssignmentOut:
    assignment = db.get(VehicleAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(404, detail="assignment_not_found")
    _visible(db, actor, assignment.vehicle_id)  # 404 if out of scope
    try:
        fleet_service.end_assignment(
            db,
            actor=actor,
            assignment=assignment,
            assigned_to=body.assigned_to,
            note=body.note,
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise _http(exc) from None
    db.commit()
    row = fleet_service.assignment_rows(db, VehicleAssignment.id == assignment.id)[0]
    return AssignmentOut(**row)
