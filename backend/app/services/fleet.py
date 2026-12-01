"""Vehicles, drivers and vehicle assignments.

Scoping (who sees which vehicles and drivers) follows the user rules in services/users.py:
  sys_admin, auditor   -> all
  fleet_admin, manager -> own department
  supervisor           -> own operational area
Writes need FLEET_MANAGE (fleet administrators) and stay inside the actor's department.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, false, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Department,
    DriverProfile,
    OperationalArea,
    User,
    Vehicle,
    VehicleAssignment,
)
from app.models.base import RecordStatus
from app.models.fleet import VehicleStatus
from app.models.identity import Role, UserStatus
from app.schemas.fleet import check_fuel_rules
from app.services import audit
from app.services.users import visible_users_clause

VEHICLE_AUDIT_FIELDS = (
    "plate_no",
    "fleet_no",
    "make",
    "model",
    "model_year",
    "fuel_type",
    "secondary_fuel_type",
    "tank_capacity_l",
    "cng_capacity_m3",
    "baseline_l_per_100km",
    "department_id",
    "area_id",
    "initial_odometer_km",
    "status",
    "external_ref",
)

# Clock skew allowance: an assignment "starting now" from a slightly fast PC is accepted.
_FUTURE_TOLERANCE = timedelta(minutes=5)


class FleetRuleError(Exception):
    def __init__(self, code: str, status_code: int = 422):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(UTC)


# ----------------------------------------------------------------------------- scoping


def visible_vehicles_clause(actor: User) -> ColumnElement[bool]:
    role = Role(actor.role)
    if role in (Role.SYS_ADMIN, Role.AUDITOR):
        return true()
    if role in (Role.FLEET_ADMIN, Role.MANAGER):
        if actor.department_id is None:
            return false()
        return Vehicle.department_id == actor.department_id
    if role == Role.SUPERVISOR:
        if actor.area_id is None:
            return false()
        return Vehicle.area_id == actor.area_id
    return false()


def get_visible_vehicle(db: Session, actor: User, vehicle_id: uuid.UUID) -> Vehicle:
    vehicle = db.scalars(
        select(Vehicle).where(Vehicle.id == vehicle_id, visible_vehicles_clause(actor))
    ).first()
    if vehicle is None:
        raise FleetRuleError("vehicle_not_found", 404)
    return vehicle


def _require_department(actor: User, department_id: uuid.UUID | None) -> None:
    """Fleet administrators write only inside their own department."""
    if actor.department_id is None or department_id != actor.department_id:
        raise FleetRuleError("forbidden", 403)


def _check_org(db: Session, department_id: uuid.UUID, area_id: uuid.UUID) -> None:
    dept = db.get(Department, department_id)
    if dept is None or dept.status != RecordStatus.ACTIVE:
        raise FleetRuleError("unknown_department")
    area = db.get(OperationalArea, area_id)
    if area is None or area.status != RecordStatus.ACTIVE:
        raise FleetRuleError("unknown_area")


def _check_vehicle_unique(
    db: Session, plate_no: str | None, fleet_no: str | None, exclude: uuid.UUID | None
) -> None:
    for column, value, code in (
        (Vehicle.plate_no, plate_no, "plate_taken"),
        (Vehicle.fleet_no, fleet_no, "fleet_no_taken"),
    ):
        if value is None:
            continue
        q = select(Vehicle.id).where(column == value)
        if exclude:
            q = q.where(Vehicle.id != exclude)
        if db.scalars(q).first():
            raise FleetRuleError(code, 409)


# ----------------------------------------------------------------------------- vehicles


def create_vehicle(db: Session, *, actor: User, data: dict[str, Any], ip: str | None) -> Vehicle:
    _require_department(actor, data["department_id"])
    _check_org(db, data["department_id"], data["area_id"])
    _check_vehicle_unique(db, data["plate_no"], data.get("fleet_no"), None)
    vehicle = Vehicle(**data)
    db.add(vehicle)
    flush_or_raise(db, "invalid_vehicle")
    db.refresh(vehicle)
    audit.record(
        db,
        action="vehicle.create",
        entity="vehicle",
        entity_id=vehicle.id,
        actor=actor,
        after=audit.snapshot(vehicle, VEHICLE_AUDIT_FIELDS),
        ip=ip,
    )
    return vehicle


def update_vehicle(
    db: Session, *, actor: User, vehicle: Vehicle, changes: dict[str, Any], ip: str | None
) -> Vehicle:
    changes = {k: v for k, v in changes.items() if getattr(vehicle, k) != v}
    if not changes:
        return vehicle
    before = audit.snapshot(vehicle, VEHICLE_AUDIT_FIELDS)
    _require_department(actor, vehicle.department_id)
    new_dept = changes.get("department_id", vehicle.department_id)
    _require_department(actor, new_dept)
    _check_org(db, new_dept, changes.get("area_id", vehicle.area_id))
    _check_vehicle_unique(db, changes.get("plate_no"), changes.get("fleet_no"), vehicle.id)
    try:
        check_fuel_rules(
            changes.get("fuel_type", vehicle.fuel_type),
            changes.get("secondary_fuel_type", vehicle.secondary_fuel_type),
            changes.get("tank_capacity_l", vehicle.tank_capacity_l),
        )
    except ValueError:
        raise FleetRuleError("invalid_fuel_configuration") from None

    current = current_assignment(db, vehicle.id)
    moving = "department_id" in changes
    retiring = changes.get("status") == VehicleStatus.INACTIVE
    if current is not None and (moving or retiring):
        # The responsible driver must be released explicitly first (handover record).
        raise FleetRuleError("end_assignment_first")

    for key, value in changes.items():
        setattr(vehicle, key, value)
    flush_or_raise(db, "invalid_vehicle")
    audit.record(
        db,
        action="vehicle.update",
        entity="vehicle",
        entity_id=vehicle.id,
        actor=actor,
        before=before,
        after=audit.snapshot(vehicle, VEHICLE_AUDIT_FIELDS),
        ip=ip,
    )
    return vehicle


def flush_or_raise(db: Session, code: str) -> None:
    """Flush inside a savepoint so a constraint violation becomes a clean 422/409."""
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        message = str(exc.orig)
        if "ex_vehicle_assignments_no_overlap" in message:
            raise FleetRuleError("assignment_overlap", 409) from None
        if "unique" in message.lower() or "duplicate" in message.lower():
            raise FleetRuleError(f"{code}_duplicate", 409) from None
        raise FleetRuleError(code) from None


# ----------------------------------------------------------------------------- assignments


def current_assignment(db: Session, vehicle_id: uuid.UUID) -> VehicleAssignment | None:
    return db.scalars(
        select(VehicleAssignment)
        .where(VehicleAssignment.vehicle_id == vehicle_id, VehicleAssignment.assigned_to.is_(None))
        .with_for_update()
    ).first()


def assign_driver(
    db: Session,
    *,
    actor: User,
    vehicle: Vehicle,
    driver: DriverProfile,
    assigned_from: datetime | None,
    note: str | None,
    ip: str | None,
) -> VehicleAssignment:
    """Make `driver` responsible for `vehicle` from `assigned_from` (default now).

    If someone else currently holds the vehicle, their period ends at the same instant
    (handover). History is never rewritten: earlier periods stay as they were, and a
    back-dated start that overlaps them is rejected by the database.
    """
    _require_department(actor, vehicle.department_id)
    start = assigned_from or _now()
    if start > _now() + _FUTURE_TOLERANCE:
        raise FleetRuleError("assignment_in_future")
    if vehicle.status != VehicleStatus.ACTIVE:
        raise FleetRuleError("vehicle_not_active")
    user = db.get(User, driver.user_id)
    if user is None or user.role != Role.DRIVER or user.status != UserStatus.ACTIVE:
        raise FleetRuleError("driver_not_active")
    if user.department_id != vehicle.department_id:
        raise FleetRuleError("driver_other_department")

    current = current_assignment(db, vehicle.id)
    if current is not None:
        if current.driver_id == driver.id:
            raise FleetRuleError("already_assigned", 409)
        if start <= current.assigned_from:
            raise FleetRuleError("before_current_assignment")
        current.assigned_to = start
        audit.record(
            db,
            action="assignment.end",
            entity="vehicle_assignment",
            entity_id=current.id,
            actor=actor,
            after={"assigned_to": start.isoformat(), "reason": "handover"},
            ip=ip,
        )

    assignment = VehicleAssignment(
        vehicle_id=vehicle.id,
        driver_id=driver.id,
        assigned_from=start,
        assigned_by=actor.id,
        note=note,
    )
    db.add(assignment)
    flush_or_raise(db, "invalid_assignment")
    audit.record(
        db,
        action="assignment.create",
        entity="vehicle_assignment",
        entity_id=assignment.id,
        actor=actor,
        after={
            "vehicle_id": str(vehicle.id),
            "driver_id": str(driver.id),
            "assigned_from": start.isoformat(),
        },
        ip=ip,
    )
    return assignment


def end_assignment(
    db: Session,
    *,
    actor: User,
    assignment: VehicleAssignment,
    assigned_to: datetime | None,
    note: str | None,
    ip: str | None,
) -> VehicleAssignment:
    vehicle = db.get(Vehicle, assignment.vehicle_id)
    if vehicle is None:  # cannot happen (foreign key), but never act on a missing row
        raise FleetRuleError("vehicle_not_found", 404)
    _require_department(actor, vehicle.department_id)
    if assignment.assigned_to is not None:
        raise FleetRuleError("assignment_already_ended", 409)
    end = assigned_to or _now()
    if end > _now() + _FUTURE_TOLERANCE:
        raise FleetRuleError("assignment_in_future")
    if end <= assignment.assigned_from:
        raise FleetRuleError("end_before_start")
    assignment.assigned_to = end
    if note:
        assignment.note = f"{assignment.note}\n{note}" if assignment.note else note
    flush_or_raise(db, "invalid_assignment")
    audit.record(
        db,
        action="assignment.end",
        entity="vehicle_assignment",
        entity_id=assignment.id,
        actor=actor,
        after={"assigned_to": end.isoformat()},
        reason=note,
        ip=ip,
    )
    return assignment


def assignment_rows(db: Session, *where: ColumnElement[bool]) -> list[dict[str, Any]]:
    """Assignments joined with plate and driver names, newest first."""
    rows = db.execute(
        select(
            VehicleAssignment,
            Vehicle.plate_no,
            User.id,
            User.employee_no,
            User.full_name_ar,
            User.full_name_en,
        )
        .join(Vehicle, Vehicle.id == VehicleAssignment.vehicle_id)
        .join(DriverProfile, DriverProfile.id == VehicleAssignment.driver_id)
        .join(User, User.id == DriverProfile.user_id)
        .where(*where)
        .order_by(VehicleAssignment.assigned_from.desc())
    ).all()
    return [
        {
            "id": a.id,
            "user_id": user_id,
            "vehicle_id": a.vehicle_id,
            "plate_no": plate,
            "driver_id": a.driver_id,
            "employee_no": emp,
            "full_name_ar": name_ar,
            "full_name_en": name_en,
            "assigned_from": a.assigned_from,
            "assigned_to": a.assigned_to,
            "note": a.note,
        }
        for a, plate, user_id, emp, name_ar, name_en in rows
    ]


def current_drivers(db: Session, vehicle_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    if not vehicle_ids:
        return {}
    rows = assignment_rows(
        db,
        and_(
            VehicleAssignment.vehicle_id.in_(vehicle_ids),
            VehicleAssignment.assigned_to.is_(None),
        ),
    )
    return {
        r["vehicle_id"]: {
            "driver_id": r["driver_id"],
            "user_id": r["user_id"],
            "employee_no": r["employee_no"],
            "full_name_ar": r["full_name_ar"],
            "full_name_en": r["full_name_en"],
            "assigned_from": r["assigned_from"],
        }
        for r in rows
    }


# ----------------------------------------------------------------------------- drivers


def visible_drivers_query(actor: User):  # type: ignore[no-untyped-def]
    """(DriverProfile, User) pairs the actor may see."""
    return (
        select(DriverProfile, User)
        .join(User, User.id == DriverProfile.user_id)
        .where(User.role == Role.DRIVER, visible_users_clause(actor))
    )


def get_visible_driver(
    db: Session, actor: User, driver_id: uuid.UUID
) -> tuple[DriverProfile, User]:
    row = db.execute(visible_drivers_query(actor).where(DriverProfile.id == driver_id)).first()
    if row is None:
        raise FleetRuleError("driver_not_found", 404)
    return row[0], row[1]


def update_driver(
    db: Session,
    *,
    actor: User,
    profile: DriverProfile,
    user: User,
    changes: dict[str, Any],
    ip: str | None,
) -> DriverProfile:
    _require_department(actor, user.department_id)
    before = audit.snapshot(profile, ("license_no", "license_expiry"))
    if changes.get("license_no"):
        taken = db.scalars(
            select(DriverProfile.id).where(
                DriverProfile.license_no == changes["license_no"], DriverProfile.id != profile.id
            )
        ).first()
        if taken:
            raise FleetRuleError("license_taken", 409)
    for key, value in changes.items():
        setattr(profile, key, value)
    flush_or_raise(db, "invalid_driver")
    after = audit.snapshot(profile, ("license_no", "license_expiry"))
    if after != before:
        audit.record(
            db,
            action="driver.update",
            entity="driver",
            entity_id=profile.id,
            actor=actor,
            before=before,
            after=after,
            ip=ip,
        )
    return profile
