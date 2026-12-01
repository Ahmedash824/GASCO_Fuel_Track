"""Driver app support endpoints and retry-safe photo upload (Phase 5)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Attachment, VehicleAssignment
from tests import factories as f
from tests.tx_helpers import Auth, World, jpeg, make_world, recent, submit, tx_body


@pytest.fixture
def w(db: Session) -> World:
    return make_world(db)


def test_driver_context(client: TestClient, db: Session, auth: Auth, w: World) -> None:
    r = client.get("/api/v1/me/driver-context", headers=auth(w.driver_user))
    assert r.status_code == 200
    ctx = r.json()
    (vehicle,) = ctx["vehicles"]
    assert vehicle["id"] == str(w.vehicle.id)
    assert vehicle["tank_capacity_l"] == "80.00"
    # No fills yet: the vehicle's starting odometer is the reference for hints.
    assert (vehicle["last_odometer_km"], vehicle["last_fueled_at"]) == (50_000, None)
    assert {p["fuel_type"]: p["unit_price"] for p in ctx["prices"]} == {
        "cng": "7.000",
        "diesel": "15.500",
    }
    server = datetime.fromisoformat(ctx["server_time"])
    assert abs(server - datetime.now(UTC)) < timedelta(minutes=1)

    submit(client, auth, w.driver_user, tx_body(w, odometer_km=50_700))
    vehicle = client.get("/api/v1/me/driver-context", headers=auth(w.driver_user)).json()[
        "vehicles"
    ][0]
    assert vehicle["last_odometer_km"] == 50_700 and vehicle["last_fueled_at"] is not None


def test_driver_context_lists_only_current_assignments(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    station = f.station(db)
    old = f.vehicle(db, department_id=w.vehicle.department_id, area_id=w.vehicle.area_id)
    db.add(
        VehicleAssignment(
            vehicle_id=old.id,
            driver_id=w.driver.id,
            assigned_from=datetime.now(UTC) - timedelta(days=90),
            assigned_to=datetime.now(UTC) - timedelta(days=70),
        )
    )
    db.flush()
    ctx = client.get("/api/v1/me/driver-context", headers=auth(w.driver_user)).json()
    assert [v["id"] for v in ctx["vehicles"]] == [str(w.vehicle.id)]
    assert str(station.id) in {s["id"] for s in ctx["stations"]}


def test_driver_context_is_for_drivers(client: TestClient, auth: Auth, w: World) -> None:
    r = client.get("/api/v1/me/driver-context", headers=auth(w.supervisor))
    assert (r.status_code, r.json()["detail"]) == (403, "drivers_only")


def test_mobile_version_is_public(client: TestClient) -> None:
    r = client.get("/api/v1/app/mobile-version")
    assert r.status_code == 200
    assert set(r.json()) == {"min_version", "latest_version"}


def test_photo_upload_retry_is_harmless(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    photo = jpeg(scene=4)
    url = f"/api/v1/transactions/{tx['id']}/attachments"
    headers = {**auth(w.driver_user), "Content-Type": "image/jpeg"}
    first = client.post(url, params={"kind": "receipt"}, content=photo, headers=headers)
    again = client.post(url, params={"kind": "receipt"}, content=photo, headers=headers)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    rows = db.scalars(select(Attachment).where(Attachment.transaction_id == tx["id"])).all()
    assert len(rows) == 1

    # Even after the record was verified, a late retry of the same photo is answered
    # with the existing attachment instead of an error the phone would keep retrying.
    current = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    client.post(
        f"/api/v1/transactions/{tx['id']}/verify",
        headers=auth(w.supervisor),
        json={"version": current["version"]},
    )
    late = client.post(url, params={"kind": "receipt"}, content=photo, headers=headers)
    assert late.status_code == 200 and late.json()["id"] == first.json()["id"]
    # A different photo after verification is still refused.
    other = client.post(url, params={"kind": "odometer"}, content=jpeg(scene=6), headers=headers)
    assert (other.status_code, other.json()["detail"]) == (409, "invalid_status")
    assert recent()  # helper import used
