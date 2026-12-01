"""Vehicles, assignments and drivers (Phase 3)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, DriverProfile, User, VehicleAssignment
from tests import factories as f

Auth = Callable[[User], dict[str, str]]
V = "/api/v1/vehicles"


@pytest.fixture
def org(db: Session) -> dict[str, Any]:
    d1, d2, a1, a2 = f.department(db), f.department(db), f.area(db), f.area(db)
    return {
        "d1": d1,
        "d2": d2,
        "a1": a1,
        "a2": a2,
        "fleet": f.user(db, "fleet_admin", department_id=d1.id),
        "admin": f.user(db, "sys_admin"),
    }


def _vehicle_body(org: dict[str, Any], **kw: Any) -> dict[str, Any]:
    body = {
        "plate_no": "أ ب ج ١٢٣٤",
        "make": "Toyota",
        "model": "Hilux",
        "fuel_type": "diesel",
        "tank_capacity_l": "80",
        "department_id": str(org["d1"].id),
        "area_id": str(org["a1"].id),
    }
    body.update(kw)
    return body


def _driver(db: Session, dept: Any, area: Any = None, **kw: Any) -> DriverProfile:
    user = f.user(db, "driver", department_id=dept.id, area_id=area.id if area else None, **kw)
    profile = DriverProfile(user_id=user.id)
    db.add(profile)
    db.flush()
    return profile


def _ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


# ----------------------------------------------------------------------------- vehicles


def test_create_vehicle_normalises_plate_and_audits(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    r = client.post(V, headers=auth(org["fleet"]), json=_vehicle_body(org))
    assert r.status_code == 201, r.text
    assert r.json()["plate_no"] == "ا ب ج 1234"
    assert r.json()["current_driver"] is None
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "vehicle.create")).one()
    assert entry.after is not None and entry.after["plate_no"] == "ا ب ج 1234"


@pytest.mark.parametrize("variant", ["ا-ب-ج 1234", "1234 أ ب ج", "إ ب ج ۱۲۳۴"])
def test_same_plate_typed_differently_is_a_duplicate(
    client: TestClient, auth: Auth, org: dict[str, Any], variant: str
) -> None:
    h = auth(org["fleet"])
    assert client.post(V, headers=h, json=_vehicle_body(org)).status_code == 201
    r = client.post(V, headers=h, json=_vehicle_body(org, plate_no=variant))
    assert (r.status_code, r.json()["detail"]) == (409, "plate_taken")


@pytest.mark.parametrize(
    "overrides",
    [
        {"plate_no": "ا ب ج"},  # no digits
        {"fuel_type": "diesel", "tank_capacity_l": None},  # liquid fuel needs a tank
        {"fuel_type": "diesel", "secondary_fuel_type": "diesel"},
        {"tank_capacity_l": "2500"},
        {"model_year": 1970},
        {"initial_odometer_km": -5},
        {"fuel_type": "jet_a1"},
    ],
)
def test_vehicle_validation(
    client: TestClient, auth: Auth, org: dict[str, Any], overrides: dict[str, Any]
) -> None:
    r = client.post(V, headers=auth(org["fleet"]), json=_vehicle_body(org, **overrides))
    assert r.status_code == 422, r.text


def test_cng_only_vehicle_needs_no_tank(
    client: TestClient, auth: Auth, org: dict[str, Any]
) -> None:
    body = _vehicle_body(org, fuel_type="cng", tank_capacity_l=None, cng_capacity_m3="15")
    assert client.post(V, headers=auth(org["fleet"]), json=body).status_code == 201


def test_fleet_admin_limited_to_own_department(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    other = _vehicle_body(org, department_id=str(org["d2"].id))
    assert client.post(V, headers=h, json=other).status_code == 403
    mine = client.post(V, headers=h, json=_vehicle_body(org)).json()
    r = client.patch(f"{V}/{mine['id']}", headers=h, json={"department_id": str(org["d2"].id)})
    assert r.status_code == 403
    foreign = f.vehicle(db, department_id=org["d2"].id, area_id=org["a1"].id)
    assert client.get(f"{V}/{foreign.id}", headers=h).status_code == 404


def test_vehicle_scoping_by_role(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    v11 = f.vehicle(db, department_id=org["d1"].id, area_id=org["a1"].id)
    v12 = f.vehicle(db, department_id=org["d1"].id, area_id=org["a2"].id)
    v21 = f.vehicle(db, department_id=org["d2"].id, area_id=org["a1"].id)

    def ids(user: User) -> set[str]:
        return {v["id"] for v in client.get(V, headers=auth(user)).json()["items"]}

    manager = f.user(db, "manager", department_id=org["d1"].id)
    supervisor = f.user(db, "supervisor", department_id=org["d1"].id, area_id=org["a1"].id)
    assert ids(manager) == {str(v11.id), str(v12.id)}
    assert ids(supervisor) == {str(v11.id), str(v21.id)}
    assert {str(v11.id), str(v12.id), str(v21.id)} <= ids(f.user(db, "auditor"))


def test_search_matches_any_plate_spelling(
    client: TestClient, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    client.post(V, headers=h, json=_vehicle_body(org))
    for q in ("ب ج ١٢٣", "1234", "Hilux"):
        assert client.get(V, headers=h, params={"q": q}).json()["total"] == 1, q
    assert client.get(V, headers=h, params={"q": "9999"}).json()["total"] == 0


def test_update_fuel_rules_and_audit(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    r = client.patch(f"{V}/{vid}", headers=h, json={"secondary_fuel_type": "diesel"})
    assert (r.status_code, r.json()["detail"]) == (422, "invalid_fuel_configuration")
    r = client.patch(f"{V}/{vid}", headers=h, json={"secondary_fuel_type": "cng"})
    assert r.status_code == 200 and r.json()["secondary_fuel_type"] == "cng"
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "vehicle.update")).one()
    assert entry.before is not None and entry.before["secondary_fuel_type"] is None
    # Plate correction keeps the same vehicle id (history follows the vehicle).
    r = client.patch(f"{V}/{vid}", headers=h, json={"plate_no": "ا ب ج 1235"})
    assert r.json()["id"] == vid and r.json()["plate_no"] == "ا ب ج 1235"


# ----------------------------------------------------------------------------- assignments


def test_assign_and_handover_preserve_history(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    first, second = _driver(db, org["d1"]), _driver(db, org["d1"])

    r = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(first.id), "assigned_from": _ago(10)},
    )
    assert r.status_code == 201, r.text
    assert client.get(f"{V}/{vid}", headers=h).json()["current_driver"]["driver_id"] == str(
        first.id
    )

    # Handover: the first period ends exactly when the second starts.
    handover = _ago(2)
    r = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(second.id), "assigned_from": handover},
    )
    assert r.status_code == 201
    history = client.get(f"{V}/{vid}/assignments", headers=h).json()
    assert [a["driver_id"] for a in history] == [str(second.id), str(first.id)]
    assert history[1]["assigned_to"] == history[0]["assigned_from"]
    assert history[0]["assigned_to"] is None
    # The driver view shows the same history.
    mine = client.get(f"/api/v1/drivers/{first.id}/assignments", headers=h).json()
    assert len(mine) == 1 and mine[0]["assigned_to"] is not None


def test_overlapping_backdated_assignment_rejected(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    a, b, c = (_driver(db, org["d1"]) for _ in range(3))
    client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(a.id), "assigned_from": _ago(30)},
    )
    client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(b.id), "assigned_from": _ago(10)},
    )
    # Ending b, then trying to slot c into a's closed period: the DB exclusion constraint.
    aid = client.get(f"{V}/{vid}/assignments", headers=h).json()[0]["id"]
    client.post(f"/api/v1/assignments/{aid}/end", headers=h, json={"assigned_to": _ago(5)})
    r = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(c.id), "assigned_from": _ago(20)},
    )
    assert (r.status_code, r.json()["detail"]) == (409, "assignment_overlap")
    # Before the current holder's start: refused explicitly.
    client.post(
        f"{V}/{vid}/assignments", headers=h, json={"driver_id": str(c.id), "assigned_from": _ago(4)}
    )
    r = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(a.id), "assigned_from": _ago(4.5)},
    )
    assert r.json()["detail"] == "before_current_assignment"


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        ("vehicle_inactive", "vehicle_not_active"),
        ("driver_locked", "driver_not_active"),
        ("driver_other_dept", "driver_other_department"),
        ("future", "assignment_in_future"),
        ("same_driver", "already_assigned"),
    ],
)
def test_assignment_rules(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any], setup: str, code: str
) -> None:
    h = auth(org["fleet"])
    status = "inactive" if setup == "vehicle_inactive" else "active"
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    if status == "inactive":
        client.patch(f"{V}/{vid}", headers=h, json={"status": "inactive"})
    driver = _driver(db, org["d1"], status="locked" if setup == "driver_locked" else "active")
    if setup == "driver_other_dept":
        driver = _driver(db, org["d2"])
    body: dict[str, Any] = {"driver_id": str(driver.id)}
    if setup == "future":
        body["assigned_from"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    if setup == "same_driver":
        client.post(f"{V}/{vid}/assignments", headers=h, json=body)
    r = client.post(f"{V}/{vid}/assignments", headers=h, json=body)
    if setup == "driver_other_dept":
        # Out-of-scope drivers are invisible to this fleet admin.
        assert r.status_code == 404
    else:
        assert r.json()["detail"] == code, r.text


def test_end_assignment_and_vehicle_retirement(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    driver = _driver(db, org["d1"])
    aid = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(driver.id), "assigned_from": _ago(3)},
    ).json()["id"]

    # Cannot retire or move a vehicle that still has a responsible driver.
    r = client.patch(f"{V}/{vid}", headers=h, json={"status": "inactive"})
    assert r.json()["detail"] == "end_assignment_first"

    r = client.post(f"/api/v1/assignments/{aid}/end", headers=h, json={"assigned_to": _ago(4)})
    assert r.json()["detail"] == "end_before_start"
    r = client.post(f"/api/v1/assignments/{aid}/end", headers=h, json={"note": "vehicle returned"})
    assert r.status_code == 200 and r.json()["assigned_to"] is not None
    assert "vehicle returned" in r.json()["note"]
    r = client.post(f"/api/v1/assignments/{aid}/end", headers=h, json={})
    assert r.json()["detail"] == "assignment_already_ended"
    assert client.patch(f"{V}/{vid}", headers=h, json={"status": "inactive"}).status_code == 200
    assert db.get(VehicleAssignment, aid) is not None  # history kept


def test_naive_datetimes_rejected(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    driver = _driver(db, org["d1"])
    r = client.post(
        f"{V}/{vid}/assignments",
        headers=h,
        json={"driver_id": str(driver.id), "assigned_from": "2026-11-01T08:00:00"},
    )
    assert r.status_code == 422


# ----------------------------------------------------------------------------- drivers


def test_driver_list_shows_licence_and_current_vehicle(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    vid = client.post(V, headers=h, json=_vehicle_body(org)).json()["id"]
    assigned, idle = _driver(db, org["d1"]), _driver(db, org["d1"])
    client.post(f"{V}/{vid}/assignments", headers=h, json={"driver_id": str(assigned.id)})

    rows = {d["id"]: d for d in client.get("/api/v1/drivers", headers=h).json()["items"]}
    assert rows[str(assigned.id)]["current_plate_no"] == "ا ب ج 1234"
    assert rows[str(idle.id)]["current_vehicle_id"] is None
    unassigned = client.get("/api/v1/drivers", headers=h, params={"unassigned": True}).json()
    assert str(idle.id) in {d["id"] for d in unassigned["items"]}
    assert str(assigned.id) not in {d["id"] for d in unassigned["items"]}


def test_update_licence(client: TestClient, db: Session, auth: Auth, org: dict[str, Any]) -> None:
    h = auth(org["fleet"])
    a, b = _driver(db, org["d1"]), _driver(db, org["d1"])
    r = client.patch(
        f"/api/v1/drivers/{a.id}",
        headers=h,
        json={"license_no": " l-123 ", "license_expiry": "2027-01-31"},
    )
    assert r.status_code == 200
    assert (r.json()["license_no"], r.json()["license_expiry"]) == ("L-123", "2027-01-31")
    r = client.patch(f"/api/v1/drivers/{b.id}", headers=h, json={"license_no": "L-123"})
    assert (r.status_code, r.json()["detail"]) == (409, "license_taken")
    assert db.scalars(select(AuditLog).where(AuditLog.action == "driver.update")).first()
