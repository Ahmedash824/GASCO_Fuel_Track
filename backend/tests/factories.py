"""Minimal builders for valid records. Each returns a flushed ORM object."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Department,
    DriverProfile,
    FuelTransaction,
    OperationalArea,
    Station,
    User,
    Vehicle,
)


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


_HASHES: dict[str, str] = {}


def _hash(password: str) -> str:
    # argon2 is deliberately slow; cache per password to keep the suite fast.
    if password not in _HASHES:
        _HASHES[password] = hash_password(password)
    return _HASHES[password]


def department(db: Session, **kw: Any) -> Department:
    fields: dict[str, Any] = {
        "code": f"D-{_suffix()}".upper(),
        "name_ar": "إدارة",
        "name_en": "Dept",
    }
    obj = Department(**(fields | kw))
    db.add(obj)
    db.flush()
    return obj


def area(db: Session, **kw: Any) -> OperationalArea:
    fields: dict[str, Any] = {
        "code": f"A-{_suffix()}".upper(),
        "name_ar": "منطقة",
        "name_en": "Area",
    }
    obj = OperationalArea(**(fields | kw))
    db.add(obj)
    db.flush()
    return obj


PASSWORD = "Correct-Horse-42"  # satisfies the password policy


def user(db: Session, role: str = "driver", *, password: str | None = None, **kw: Any) -> User:
    fields: dict[str, Any] = {"must_change_password": False}
    if password is not None:
        fields["password_hash"] = _hash(password)
    fields.update(kw)
    obj = User(
        employee_no=f"E-{_suffix()}".upper(), full_name_ar="موظف تجريبي", role=role, **fields
    )
    db.add(obj)
    db.flush()
    return obj


def driver(db: Session) -> DriverProfile:
    obj = DriverProfile(user_id=user(db).id)
    db.add(obj)
    db.flush()
    return obj


def vehicle(db: Session, **kw: Any) -> Vehicle:
    fields: dict[str, Any] = {
        "plate_no": f"TEST-{_suffix()}",
        "make": "Toyota",
        "model": "Hilux",
        "fuel_type": "diesel",
        "tank_capacity_l": Decimal("80"),
        "department_id": department(db).id,
        "area_id": area(db).id,
    }
    fields.update(kw)
    obj = Vehicle(**fields)
    db.add(obj)
    db.flush()
    return obj


def station(db: Session) -> Station:
    obj = Station(name=f"Station {_suffix()}")
    db.add(obj)
    db.flush()
    return obj


def transaction(db: Session, veh: Vehicle | None = None, **kw: Any) -> FuelTransaction:
    veh = veh or vehicle(db)
    fields: dict[str, Any] = {
        "client_uuid": uuid.uuid4(),
        "vehicle_id": veh.id,
        "submitted_by": user(db).id,
        "source": "mobile",
        "fueled_at": datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
        "odometer_km": 10_000,
        "quantity": Decimal("40.00"),
        "unit": "L",
        "unit_price": Decimal("15.250"),
        "total_amount": Decimal("610.00"),
        "fuel_type": veh.fuel_type,
        "fill_type": "full",
        "payment_method": "fuel_card",
    }
    fields.update(kw)
    obj = FuelTransaction(**fields)
    db.add(obj)
    db.flush()
    return obj
