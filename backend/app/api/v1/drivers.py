"""Drivers: driver accounts (role=driver) with their licence data and current vehicle.

Accounts themselves (name, phone, status, password) are managed under /users.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import DriverProfile, User, Vehicle, VehicleAssignment
from app.schemas.fleet import AssignmentOut, DriverOut, DriverPage, DriverUpdate
from app.services import fleet as fleet_service
from app.services.fleet import FleetRuleError

router = APIRouter(tags=["drivers"])


def _out(db: Session, pairs: list[tuple[DriverProfile, User]]) -> list[DriverOut]:
    ids = [p.id for p, _ in pairs]
    current: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
    if ids:
        rows = db.execute(
            select(VehicleAssignment.driver_id, Vehicle.id, Vehicle.plate_no)
            .join(Vehicle, Vehicle.id == VehicleAssignment.vehicle_id)
            .where(VehicleAssignment.driver_id.in_(ids), VehicleAssignment.assigned_to.is_(None))
            .order_by(VehicleAssignment.assigned_from)
        ).all()
        current = {d: (vid, plate) for d, vid, plate in rows}
    out = []
    for profile, user in pairs:
        vehicle = current.get(profile.id)
        out.append(
            DriverOut(
                id=profile.id,
                user_id=user.id,
                employee_no=user.employee_no,
                full_name_ar=user.full_name_ar,
                full_name_en=user.full_name_en,
                phone=user.phone,
                department_id=user.department_id,
                area_id=user.area_id,
                user_status=user.status,
                license_no=profile.license_no,
                license_expiry=profile.license_expiry,
                current_vehicle_id=vehicle[0] if vehicle else None,
                current_plate_no=vehicle[1] if vehicle else None,
            )
        )
    return out


def _visible(db: Session, actor: User, driver_id: uuid.UUID) -> tuple[DriverProfile, User]:
    try:
        return fleet_service.get_visible_driver(db, actor, driver_id)
    except FleetRuleError as exc:
        raise HTTPException(exc.status_code, detail=exc.code) from None


@router.get("/drivers", response_model=DriverPage)
def list_drivers(
    q: str | None = Query(default=None, max_length=100),
    unassigned: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> DriverPage:
    query = fleet_service.visible_drivers_query(actor)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(
            or_(
                User.employee_no.ilike(like),
                User.full_name_ar.ilike(like),
                User.full_name_en.ilike(like),
                DriverProfile.license_no.ilike(like),
            )
        )
    if unassigned:
        query = query.where(
            ~select(VehicleAssignment.id)
            .where(
                VehicleAssignment.driver_id == DriverProfile.id,
                VehicleAssignment.assigned_to.is_(None),
            )
            .exists()
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows: list[Any] = list(
        db.execute(query.order_by(User.employee_no).limit(limit).offset(offset)).all()
    )
    return DriverPage(items=_out(db, [(r[0], r[1]) for r in rows]), total=total)


@router.get("/drivers/{driver_id}", response_model=DriverOut)
def get_driver(
    driver_id: uuid.UUID,
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> DriverOut:
    return _out(db, [_visible(db, actor, driver_id)])[0]


@router.patch("/drivers/{driver_id}", response_model=DriverOut)
def update_driver(
    driver_id: uuid.UUID,
    body: DriverUpdate,
    request: Request,
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> DriverOut:
    profile, user = _visible(db, actor, driver_id)
    try:
        fleet_service.update_driver(
            db,
            actor=actor,
            profile=profile,
            user=user,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except FleetRuleError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail=exc.code) from None
    db.commit()
    return _out(db, [(profile, user)])[0]


@router.get("/drivers/{driver_id}/assignments", response_model=list[AssignmentOut])
def driver_assignments(
    driver_id: uuid.UUID,
    actor: User = Depends(require(Permission.FLEET_READ)),
    db: Session = Depends(get_db),
) -> list[AssignmentOut]:
    profile, _ = _visible(db, actor, driver_id)
    rows = fleet_service.assignment_rows(db, VehicleAssignment.driver_id == profile.id)
    return [AssignmentOut(**r) for r in rows]
