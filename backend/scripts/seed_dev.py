"""Load FAKE demo data for local development.

    docker compose run --rm api python -m scripts.seed_dev

- Every value is invented. No real GASCO plates, people or prices.
- Idempotent: records are matched on their codes/plates and skipped if present.
- Refuses to run when FUELTRACK_ENVIRONMENT=production.
- Every demo account (employee numbers DEMO-*) gets the password DEMO_PASSWORD below.
"""

import sys
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.plates import normalise_plate
from app.core.security import hash_password
from app.models import (
    Department,
    DriverProfile,
    FuelPrice,
    OperationalArea,
    Station,
    User,
    Vehicle,
    VehicleAssignment,
)

DEMO_VEHICLES = [
    # plate, make, model, year, fuel, secondary, tank L, baseline L/100km
    ("DEMO-1001", "Toyota", "Hilux", 2021, "diesel", None, "80", "11.5"),
    ("DEMO-1002", "Toyota", "Hilux", 2022, "diesel", None, "80", "11.5"),
    ("DEMO-1003", "Hyundai", "Elantra", 2020, "gasoline_92", "cng", "50", "8.0"),
    ("DEMO-1004", "Mitsubishi", "L200", 2019, "diesel", None, "75", "12.0"),
    ("DEMO-1005", "Nissan", "Sunny", 2023, "gasoline_92", None, "41", "7.5"),
]

# Development only. Never used outside FUELTRACK_ENVIRONMENT=development/test.
DEMO_PASSWORD = "Demo-Password-2026"  # noqa: S105

# employee_no, role, name_ar, name_en, scoped to area?
DEMO_STAFF = [
    ("DEMO-ADMIN", "sys_admin", "مدير النظام (تجريبي)", "System Admin (demo)", False),
    ("DEMO-SUP", "supervisor", "مشرف الأسطول (تجريبي)", "Fleet Supervisor (demo)", True),
    ("DEMO-FADMIN", "fleet_admin", "مسؤول الأسطول (تجريبي)", "Fleet Admin (demo)", False),
    ("DEMO-MGR", "manager", "مدير الإدارة (تجريبي)", "Manager (demo)", False),
    ("DEMO-AUD", "auditor", "المراجع (تجريبي)", "Auditor (demo)", False),
]

DEMO_DRIVERS = [
    ("DEMO-D01", "أحمد محمد (تجريبي)", "Ahmed Mohamed (demo)"),
    ("DEMO-D02", "محمود علي (تجريبي)", "Mahmoud Ali (demo)"),
    ("DEMO-D03", "خالد حسن (تجريبي)", "Khaled Hassan (demo)"),
]


def get_or_create[T](
    db: Session, cls: type[T], lookup: dict[str, object], /, **fields: object
) -> T:
    # Positional-only params: field names like "model" (Vehicle.model) must not clash.
    obj = db.scalars(select(cls).filter_by(**lookup)).first()
    if obj is None:
        obj = cls(**lookup, **fields)
        db.add(obj)
        db.flush()
    return obj


def seed(db: Session) -> None:
    dept = get_or_create(
        db,
        Department,
        {"code": "DEMO-OPS"},
        name_ar="إدارة العمليات (تجريبي)",
        name_en="Operations (demo)",
    )
    area = get_or_create(
        db,
        OperationalArea,
        {"code": "DEMO-AREA"},
        name_ar="منطقة تجريبية",
        name_en="Demo Area",
    )
    get_or_create(db, Station, {"name": "محطة تجريبية 1 / Demo Station 1"}, area_id=area.id)
    get_or_create(db, Station, {"name": "محطة تجريبية 2 / Demo Station 2"}, area_id=area.id)

    # Illustrative prices only — real official prices are entered by a fleet admin.
    for fuel, price in [("gasoline_92", "17.250"), ("diesel", "15.500"), ("cng", "7.000")]:
        get_or_create(
            db,
            FuelPrice,
            {"fuel_type": fuel, "effective_from": date(2026, 1, 1)},
            unit_price=Decimal(price),
            source_note="DEMO VALUE — not an official price",
        )

    for emp_no, role, name_ar, name_en, in_area in DEMO_STAFF:
        get_or_create(
            db,
            User,
            {"employee_no": emp_no},
            full_name_ar=name_ar,
            full_name_en=name_en,
            role=role,
            department_id=dept.id,
            area_id=area.id if in_area else None,
        )

    drivers = []
    for emp_no, name_ar, name_en in DEMO_DRIVERS:
        user = get_or_create(
            db,
            User,
            {"employee_no": emp_no},
            full_name_ar=name_ar,
            full_name_en=name_en,
            role="driver",
            department_id=dept.id,
            area_id=area.id,
        )
        drivers.append(get_or_create(db, DriverProfile, {"user_id": user.id}))

    vehicles = []
    for plate, make, model, year, fuel, fuel2, tank, baseline in DEMO_VEHICLES:
        vehicles.append(
            get_or_create(
                db,
                Vehicle,
                {"plate_no": normalise_plate(plate)},
                make=make,
                model=model,
                model_year=year,
                fuel_type=fuel,
                secondary_fuel_type=fuel2,
                tank_capacity_l=Decimal(tank),
                baseline_l_per_100km=Decimal(baseline),
                department_id=dept.id,
                area_id=area.id,
                initial_odometer_km=50_000,
            )
        )

    # Demo accounts get a known password so the dev stack can be signed into.
    demo_hash = hash_password(DEMO_PASSWORD)
    for user in db.scalars(select(User).where(User.employee_no.like("DEMO-%"))):
        if user.password_hash is None:
            user.password_hash = demo_hash
            user.must_change_password = False

    start = datetime(2026, 1, 1, tzinfo=UTC)
    for veh, drv in zip(vehicles, drivers, strict=False):
        get_or_create(
            db,
            VehicleAssignment,
            {"vehicle_id": veh.id, "driver_id": drv.id},
            assigned_from=start,
            note="demo assignment",
        )


def main() -> int:
    settings = get_settings()
    if settings.environment == "production":
        print("Refusing to load demo data into a production environment.", file=sys.stderr)
        return 1
    with get_sessionmaker()() as db, db.begin():
        seed(db)
    print("Demo data loaded (all values are fake).")
    print("Demo accounts: DEMO-ADMIN, DEMO-FADMIN, DEMO-SUP, DEMO-MGR, DEMO-AUD, DEMO-D01..03")
    print(f"Demo password: {DEMO_PASSWORD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
