"""CSV import of the pilot fleet (Phase 3 Definition of Done: 20 vehicles, drivers,
department and area loaded via CSV, including files with bad rows)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, DriverProfile, User, Vehicle, VehicleAssignment
from tests import factories as f

Auth = Callable[[User], dict[str, str]]
LETTERS = ["ا ب", "ب ج", "ج د", "د ر", "ر س", "س ص", "ص ط", "ط ع", "ع ف", "ف ق"]

VEHICLE_HEADER = (
    "plate_no,make,model,fuel_type,department_code,area_code,fleet_no,model_year,"
    "tank_capacity_l,baseline_l_per_100km,initial_odometer_km"
)


@pytest.fixture
def pilot(db: Session) -> dict[str, Any]:
    dept = f.department(db, code="PILOT")
    other = f.department(db, code="OTHER")
    area = f.area(db, code="CAIRO-E")
    return {
        "dept": dept,
        "other": other,
        "area": area,
        "fleet": f.user(db, "fleet_admin", department_id=dept.id),
    }


def vehicle_rows(n: int = 20) -> list[list[str]]:
    rows = []
    for i in range(n):
        rows.append(
            [
                f"{LETTERS[i % 10]} {1000 + i}",
                "Toyota" if i % 2 else "Mitsubishi",
                "Hilux" if i % 2 else "L200",
                "diesel" if i % 3 else "سولار",
                "pilot",
                "cairo-e",
                f"P-{i + 1:03d}",
                str(2018 + i % 6),
                "80",
                "11.5",
                str(40_000 + i * 1000),
            ]
        )
    return rows


def to_csv(header: str, rows: list[list[str]], sep: str = ",") -> str:
    return "\n".join([header.replace(",", sep)] + [sep.join(r) for r in rows]) + "\n"


def post(client: TestClient, auth: Auth, user: User, kind: str, data: bytes, dry_run: bool) -> Any:
    return client.post(
        f"/api/v1/imports/{kind}",
        params={"dry_run": dry_run},
        content=data,
        headers={**auth(user), "Content-Type": "text/csv"},
    )


def count(db: Session, model: type) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


# ----------------------------------------------------------------------------- vehicles


def test_dry_run_then_import_20_vehicles(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    data = ("﻿" + to_csv(VEHICLE_HEADER, vehicle_rows())).encode()  # Excel BOM
    before = count(db, Vehicle)

    dry = post(client, auth, pilot["fleet"], "vehicles", data, dry_run=True)
    assert dry.status_code == 200, dry.text
    assert dry.json() | {"errors": []} == {
        "kind": "vehicles",
        "dry_run": True,
        "rows": 20,
        "valid_rows": 20,
        "imported": 0,
        "errors": [],
        "encoding": "utf-8-sig",
        "delimiter": ",",
    }
    assert count(db, Vehicle) == before  # a dry run writes nothing

    real = post(client, auth, pilot["fleet"], "vehicles", data, dry_run=False)
    assert real.json()["imported"] == 20
    assert count(db, Vehicle) == before + 20
    plate = db.scalars(select(Vehicle.plate_no).where(Vehicle.fleet_no == "P-001")).one()
    assert plate == "ا ب 1000"
    assert db.scalars(select(AuditLog).where(AuditLog.action == "import.commit")).one()
    assert count(db, AuditLog) >= 21  # one row per vehicle + the import summary


def test_bad_rows_are_reported_and_nothing_is_imported(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    rows = vehicle_rows()
    rows[1][0] = "ا ب ج د ر 1"  # line 3: invalid plate (5 letters)
    rows[5][4] = "NOPE"  # line 7: unknown department
    rows[9][3] = "diesel"
    rows[9][8] = ""  # line 11: diesel without tank capacity
    rows[13][0] = "أ-ب ١٠٠٠"  # line 15: same plate as line 2, typed differently
    rows[16][4] = "OTHER"  # line 18: department this fleet admin does not manage
    rows[17][8] = "eighty"  # line 19: not a number
    data = to_csv(VEHICLE_HEADER, rows).encode()
    before = count(db, Vehicle)

    for dry_run in (True, False):
        r = post(client, auth, pilot["fleet"], "vehicles", data, dry_run=dry_run)
        assert r.status_code == 200
        body = r.json()
        assert body["rows"] == 20 and body["valid_rows"] == 14 and body["imported"] == 0
        issues = {(e["row"], e["column"], e["code"]) for e in body["errors"]}
        assert {(e[0]) for e in issues} == {3, 7, 11, 15, 18, 19}
        assert (7, "department_code", "unknown_department") in issues
        assert (3, "plate_no", "plate_too_many_letters") in issues
        assert (15, "plate_no", "plate_taken") in issues
        assert (18, "department_code", "forbidden") in issues
        assert (19, "tank_capacity_l", "invalid_number") in issues
    assert count(db, Vehicle) == before  # all-or-nothing


def test_arabic_excel_file_cp1256_with_semicolons(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    """Arabic-locale Excel "CSV": Windows-1256 bytes, semicolons, decimal comma,
    Arabic fuel names. (Windows-1256 has no Arabic-Indic digits, so digits are ASCII.)"""
    rows = [
        ["ط ع 4567", "نيسان", "صني", "بنزين 92", "PILOT", "CAIRO-E", "", "2020", "41,5", "", ""],
        ["ف ق 77", "Hyundai", "Elantra", "92", "PILOT", "CAIRO-E", "", "", "50", "", ""],
    ]
    data = to_csv(VEHICLE_HEADER, rows, sep=";").encode("cp1256")
    r = post(client, auth, pilot["fleet"], "vehicles", data, dry_run=False)
    assert r.json()["errors"] == [], r.json()
    assert (r.json()["encoding"], r.json()["delimiter"]) == ("cp1256", ";")
    v = db.scalars(select(Vehicle).where(Vehicle.plate_no == "ط ع 4567")).one()
    assert (v.make, v.fuel_type, str(v.tank_capacity_l), v.model_year) == (
        "نيسان",
        "gasoline_92",
        "41.50",
        2020,
    )


def test_arabic_indic_digits_and_excel_unicode_text(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    """UTF-8 with Arabic-Indic digits, and Excel's "Unicode Text" (UTF-16, tabs)."""
    row = ["ص ط ٣٣٣", "Kia", "Rio", "بنزين 92", "PILOT", "CAIRO-E", "", "٢٠٢٢", "٤٥٫٥", "", "١٢٠٠٠"]
    utf8 = to_csv(VEHICLE_HEADER, [row]).encode()
    assert (
        post(client, auth, pilot["fleet"], "vehicles", utf8, dry_run=False).json()["imported"] == 1
    )
    v = db.scalars(select(Vehicle).where(Vehicle.plate_no == "ص ط 333")).one()
    assert (str(v.tank_capacity_l), v.initial_odometer_km, v.model_year) == ("45.50", 12000, 2022)

    row2 = ["ع ف 444", "Kia", "Rio", "diesel", "PILOT", "CAIRO-E", "", "", "45", "", ""]
    utf16 = to_csv(VEHICLE_HEADER, [row2], sep="\t").encode("utf-16")
    r = post(client, auth, pilot["fleet"], "vehicles", utf16, dry_run=False)
    assert (r.json()["imported"], r.json()["encoding"], r.json()["delimiter"]) == (
        1,
        "utf-16",
        "tab",
    )


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "empty_file"),
        (b"plate_no,make\n", "missing_columns"),
        ((VEHICLE_HEADER + ",colour\n").encode(), "unknown_columns"),
        ((VEHICLE_HEADER + "\n").encode(), "no_rows"),
        (b"PK\x03\x04\x14\x00\x00\x00 xlsx renamed to csv", "unknown_encoding"),
        (b"x" * (2 * 1024 * 1024 + 1), "file_too_large"),
    ],
)
def test_unusable_files(
    client: TestClient, auth: Auth, pilot: dict[str, Any], content: bytes, code: str
) -> None:
    r = post(client, auth, pilot["fleet"], "vehicles", content, dry_run=True)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert (detail if isinstance(detail, str) else detail["code"]) == code


def test_templates_round_trip(client: TestClient, auth: Auth, pilot: dict[str, Any]) -> None:
    for kind in ("vehicles", "drivers", "assignments"):
        r = client.get(f"/api/v1/imports/{kind}/template", headers=auth(pilot["fleet"]))
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/csv")
        assert r.content.startswith("﻿".encode())
        assert "attachment" in r.headers["content-disposition"]


# ----------------------------------------------------------------------------- drivers, assignments


DRIVER_HEADER = "employee_no,full_name_ar,department_code,phone,area_code,license_no,license_expiry"


def driver_rows(n: int = 20) -> list[list[str]]:
    return [
        [
            f"D{5000 + i}",
            f"سائق رقم {i + 1}",
            "PILOT",
            f"0100{i:07d}",
            "CAIRO-E",
            f"LIC-{i}",
            "2027-06-30" if i % 2 else "٣١/١٢/٢٠٢٧",
        ]
        for i in range(n)
    ]


def test_drivers_import_creates_accounts_without_passwords(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    data = to_csv(DRIVER_HEADER, driver_rows()).encode()
    r = post(client, auth, pilot["fleet"], "drivers", data, dry_run=False)
    assert r.json()["imported"] == 20, r.json()

    user = db.scalars(select(User).where(User.employee_no == "D5000")).one()
    profile = db.scalars(select(DriverProfile).where(DriverProfile.user_id == user.id)).one()
    assert (user.role, user.password_hash, user.must_change_password) == ("driver", None, True)
    assert str(profile.license_expiry) == "2027-12-31"  # DD/MM/YYYY with Arabic digits
    # Cannot sign in until an administrator issues a one-time password.
    login = client.post(
        "/api/v1/auth/login",
        json={
            "employee_no": "D5000",
            "password": "anything-at-all",
            "device": {"fingerprint": "f" * 32, "platform": "android"},
        },
    )
    assert login.status_code == 401
    # No password, temporary or otherwise, appears anywhere in the response.
    assert "password" not in r.text


def test_driver_rows_with_problems(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    rows = driver_rows(5)
    rows[1][0] = rows[0][0]  # line 3: duplicate employee number within the file
    rows[2][6] = "2027/13/45"  # line 4: impossible date
    rows[3][5] = rows[0][5]  # line 5: licence already used by line 2
    rows[4][1] = ""  # line 6: missing Arabic name
    r = post(client, auth, pilot["fleet"], "drivers", to_csv(DRIVER_HEADER, rows).encode(), True)
    issues = {(e["row"], e["code"]) for e in r.json()["errors"]}
    assert issues == {
        (3, "employee_no_taken"),
        (4, "invalid_date"),
        (5, "license_taken"),
        (6, "invalid_value"),
    }


def test_full_pilot_load_vehicles_drivers_assignments(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    fleet = pilot["fleet"]
    assert (
        post(
            client, auth, fleet, "vehicles", to_csv(VEHICLE_HEADER, vehicle_rows()).encode(), False
        ).json()["imported"]
        == 20
    )
    assert (
        post(
            client, auth, fleet, "drivers", to_csv(DRIVER_HEADER, driver_rows()).encode(), False
        ).json()["imported"]
        == 20
    )

    rows = [
        [f"{LETTERS[i % 10]} {1000 + i}", f"d{5000 + i}", "2026-11-01", "initial"]
        for i in range(20)
    ]
    # Same vehicle handed to another driver later in the file -> handover, history kept.
    rows.append([f"{LETTERS[0]} 1000", "D5019", "15/11/2026 07:30", "swap"])
    data = to_csv("plate_no,employee_no,assigned_from,note", rows).encode()
    r = post(client, auth, fleet, "assignments", data, dry_run=False)
    assert r.json()["errors"] == [] and r.json()["imported"] == 21, r.json()

    open_count = db.scalar(
        select(func.count())
        .select_from(VehicleAssignment)
        .where(VehicleAssignment.assigned_to.is_(None))
    )
    assert open_count == 20
    first = db.scalars(
        select(VehicleAssignment)
        .join(Vehicle)
        .where(Vehicle.plate_no == "ا ب 1000")
        .order_by(VehicleAssignment.assigned_from)
    ).all()
    assert len(first) == 2 and first[0].assigned_to == first[1].assigned_from
    # Local Cairo time: 07:30 on 15 Nov 2026 (UTC+2 in winter) is 05:30 UTC.
    assert first[1].assigned_from.isoformat().startswith("2026-11-15T05:30")

    # The pilot fleet is editable afterwards.
    vid = db.scalars(select(Vehicle.id).where(Vehicle.plate_no == "ب ج 1001")).one()
    r = client.patch(f"/api/v1/vehicles/{vid}", headers=auth(fleet), json={"tank_capacity_l": "76"})
    assert r.status_code == 200


def test_assignment_rows_out_of_order(
    client: TestClient, db: Session, auth: Auth, pilot: dict[str, Any]
) -> None:
    fleet = pilot["fleet"]
    post(client, auth, fleet, "vehicles", to_csv(VEHICLE_HEADER, vehicle_rows(1)).encode(), False)
    post(client, auth, fleet, "drivers", to_csv(DRIVER_HEADER, driver_rows(2)).encode(), False)
    rows = [
        ["ا ب 1000", "D5000", "2026-11-10", ""],
        ["ا ب 1000", "D5001", "2026-11-05", ""],  # earlier than the current holder
        ["ا ب 9999", "D5000", "2026-11-10", ""],  # no such vehicle
        ["ا ب 1000", "NOBODY", "2026-11-10", ""],
    ]
    data = to_csv("plate_no,employee_no,assigned_from,note", rows).encode()
    issues = {
        (e["row"], e["code"])
        for e in post(client, auth, fleet, "assignments", data, True).json()["errors"]
    }
    assert issues == {
        (3, "before_current_assignment"),
        (4, "unknown_vehicle"),
        (5, "unknown_driver"),
    }
