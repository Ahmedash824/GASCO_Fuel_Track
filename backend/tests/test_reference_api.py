"""Departments, areas, stations and fuel prices (Phase 3)."""

from collections.abc import Callable
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FuelPrice, User
from tests import factories as f

Auth = Callable[[User], dict[str, str]]


@pytest.fixture
def fleet(db: Session) -> User:
    return f.user(db, "fleet_admin", department_id=f.department(db).id)


def test_department_create_update_and_codes(client: TestClient, db: Session, auth: Auth) -> None:
    admin = f.user(db, "sys_admin")
    h = auth(admin)
    body = {"code": "ops-north", "name_ar": "عمليات الشمال", "name_en": "Ops North"}
    r = client.post("/api/v1/departments", headers=h, json=body)
    assert r.status_code == 201 and r.json()["code"] == "OPS-NORTH"
    assert client.post("/api/v1/departments", headers=h, json=body).json()["detail"] == "code_taken"
    dept_id = r.json()["id"]
    r = client.patch(
        f"/api/v1/departments/{dept_id}", headers=h, json={"name_en": "Operations North"}
    )
    assert r.json()["name_en"] == "Operations North"
    bad = {"code": "has space", "name_ar": "x x", "name_en": "y y"}
    assert client.post("/api/v1/departments", headers=h, json=bad).status_code == 422


def test_unit_in_use_cannot_be_deactivated(client: TestClient, db: Session, auth: Auth) -> None:
    h = auth(f.user(db, "sys_admin"))
    dept, area = f.department(db), f.area(db)
    f.user(db, "driver", department_id=dept.id)
    r = client.patch(f"/api/v1/departments/{dept.id}", headers=h, json={"status": "inactive"})
    assert (r.status_code, r.json()["detail"]) == (409, "org_unit_in_use")
    f.vehicle(db, area_id=area.id)
    r = client.patch(f"/api/v1/areas/{area.id}", headers=h, json={"status": "inactive"})
    assert r.json()["detail"] == "org_unit_in_use"
    empty = f.area(db)
    r = client.patch(f"/api/v1/areas/{empty.id}", headers=h, json={"status": "inactive"})
    assert r.status_code == 200
    listed = {a["id"] for a in client.get("/api/v1/areas", headers=h).json()}
    assert str(empty.id) not in listed
    listed = client.get("/api/v1/areas", headers=h, params={"include_inactive": True}).json()
    assert str(empty.id) in {a["id"] for a in listed}


def test_stations(client: TestClient, db: Session, auth: Auth, fleet: User) -> None:
    h = auth(fleet)
    area = f.area(db)
    r = client.post(
        "/api/v1/stations",
        headers=h,
        json={"name": "  Wataniya   Nasr City ", "brand": "Wataniya", "area_id": str(area.id)},
    )
    assert r.status_code == 201 and r.json()["name"] == "Wataniya Nasr City"
    dup = client.post("/api/v1/stations", headers=h, json={"name": "wataniya nasr city"})
    assert (dup.status_code, dup.json()["detail"]) == (409, "station_name_taken")
    sid = r.json()["id"]
    r = client.patch(f"/api/v1/stations/{sid}", headers=h, json={"status": "inactive"})
    assert r.json()["status"] == "inactive"
    assert sid not in {s["id"] for s in client.get("/api/v1/stations", headers=h).json()}


def test_new_fuel_price_closes_the_current_one(
    client: TestClient, db: Session, auth: Auth, fleet: User
) -> None:
    h = auth(fleet)
    url = "/api/v1/fuel-prices"
    first = {"fuel_type": "diesel", "unit_price": "15.250", "effective_from": "2026-01-01"}
    assert client.post(url, headers=h, json=first).status_code == 201
    second = {
        "fuel_type": "diesel",
        "unit_price": "17.000",
        "effective_from": "2026-10-17",
        "source_note": "decree example",
    }
    assert client.post(url, headers=h, json=second).status_code == 201

    prices = client.get(url, headers=h, params={"fuel_type": "diesel"}).json()
    assert [(p["unit_price"], p["effective_from"], p["effective_to"]) for p in prices] == [
        ("17.000", "2026-10-17", None),
        ("15.250", "2026-01-01", "2026-10-17"),
    ]
    # Other fuels are untouched.
    other = {"fuel_type": "cng", "unit_price": "7", "effective_from": "2026-01-01"}
    assert client.post(url, headers=h, json=other).status_code == 201


def test_price_cannot_rewrite_the_past(
    client: TestClient, db: Session, auth: Auth, fleet: User
) -> None:
    h = auth(fleet)
    url = "/api/v1/fuel-prices"
    client.post(
        url,
        headers=h,
        json={"fuel_type": "diesel", "unit_price": "15", "effective_from": "2026-06-01"},
    )
    r = client.post(
        url,
        headers=h,
        json={"fuel_type": "diesel", "unit_price": "14", "effective_from": "2026-06-01"},
    )
    assert r.json()["detail"] == "price_not_after_current"
    # A back-dated price that would overlap a closed period: rejected by the database.
    db.add(
        FuelPrice(
            fuel_type="gasoline_92",
            unit_price=17,
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 3, 1),
        )
    )
    db.add(FuelPrice(fuel_type="gasoline_92", unit_price=18, effective_from=date(2026, 3, 1)))
    db.flush()
    current = db.scalars(
        select(FuelPrice).where(
            FuelPrice.fuel_type == "gasoline_92", FuelPrice.effective_to.is_(None)
        )
    ).one()
    assert current.unit_price == 18
    for bad in ({"unit_price": "0"}, {"unit_price": "-1"}, {"fuel_type": "kerosene"}):
        body = {"fuel_type": "diesel", "unit_price": "16", "effective_from": "2026-12-01", **bad}
        assert client.post(url, headers=h, json=body).status_code == 422
