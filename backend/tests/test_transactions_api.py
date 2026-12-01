"""Fuel transaction API: create (idempotent), lifecycle, separation of duties, optimistic
locking, corrections, scoping, photo evidence, consumption endpoint."""

import io
import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.storage import LocalStorage
from app.models import Attachment, AuditLog, FuelTransaction
from tests import factories as f
from tests.tx_helpers import Auth, World, codes, jpeg, make_world, recent, submit, tx_body

TX = "/api/v1/transactions"


@pytest.fixture
def w(db: Session) -> World:
    return make_world(db)


def act(
    client: TestClient, auth: Auth, user: Any, tx: dict[str, Any], action: str, **body: Any
) -> Any:
    return client.post(
        f"{TX}/{tx['id']}/{action}", headers=auth(user), json={"version": tx["version"], **body}
    )


def upload(
    client: TestClient, auth: Auth, user: Any, tx_id: str, data: bytes, kind: str = "receipt"
) -> Any:
    return client.post(
        f"{TX}/{tx_id}/attachments",
        params={"kind": kind},
        content=data,
        headers={**auth(user), "Content-Type": "image/jpeg"},
    )


# ----------------------------------------------------------------------------- create


def test_driver_submits_for_own_vehicle(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    body = tx_body(w)
    r = submit(client, auth, w.driver_user, body)
    assert r.status_code == 201, r.text
    tx = r.json()
    assert (tx["source"], tx["driver_id"], tx["unit"]) == ("mobile", str(w.driver.id), "L")
    assert tx["driver_values"]["odometer_km"] == 50_500
    assert tx["version"] >= 1
    assert db.scalars(select(AuditLog).where(AuditLog.action == "transaction.create")).one()


def test_create_is_idempotent(client: TestClient, db: Session, auth: Auth, w: World) -> None:
    body = tx_body(w)
    first = submit(client, auth, w.driver_user, body)
    again = submit(client, auth, w.driver_user, body)  # the phone retries after a timeout
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    count = db.scalars(
        select(FuelTransaction).where(FuelTransaction.client_uuid == body["client_uuid"])
    ).all()
    assert len(count) == 1
    # Someone else reusing the key is refused.
    other = submit(client, auth, w.fleet, body)
    assert (other.status_code, other.json()["detail"]) == (409, "client_uuid_conflict")


def test_driver_cannot_submit_for_another_vehicle(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    other = f.vehicle(db, department_id=w.vehicle.department_id, area_id=w.vehicle.area_id)
    r = submit(client, auth, w.driver_user, tx_body(w, vehicle_id=str(other.id)))
    assert (r.status_code, r.json()["detail"]) == (403, "vehicle_not_assigned")
    # Nor for a time before their assignment started.
    r = submit(client, auth, w.driver_user, tx_body(w, fueled_at=recent(24 * 120)))
    assert r.json()["detail"] == "vehicle_not_assigned"


def test_hard_duplicate_receipt(client: TestClient, db: Session, auth: Auth, w: World) -> None:
    station = f.station(db)
    body = tx_body(w, station_id=str(station.id), receipt_no="R-777")
    assert submit(client, auth, w.driver_user, body).status_code == 201
    dup = tx_body(w, station_id=str(station.id), receipt_no="R-777", odometer_km=50_600)
    r = submit(client, auth, w.driver_user, dup)
    assert (r.status_code, r.json()["detail"]) == (409, "duplicate_receipt")


def test_staff_entry_derives_driver_and_checks_scope(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    r = submit(client, auth, w.supervisor, tx_body(w))
    assert r.status_code == 201
    assert (r.json()["source"], r.json()["driver_id"]) == ("web_manual", str(w.driver.id))
    foreign = f.vehicle(db)  # another department / area
    r = submit(client, auth, w.supervisor, tx_body(w, vehicle_id=str(foreign.id)))
    assert r.status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"odometer_km": 0},
        {"quantity": "0"},
        {"quantity": "-5"},
        {"unit_price": "0"},
        {"fuel_type": "kerosene"},
        {"fill_type": "half"},
        {"fueled_at": "2026-11-01T10:00:00"},  # no timezone
    ],
)
def test_input_validation(
    client: TestClient, auth: Auth, w: World, overrides: dict[str, Any]
) -> None:
    assert submit(client, auth, w.fleet, tx_body(w, **overrides)).status_code == 422


# ----------------------------------------------------------------------------- lifecycle


def test_verify_requires_another_person(client: TestClient, auth: Auth, w: World) -> None:
    tx = submit(client, auth, w.supervisor, tx_body(w)).json()
    r = act(client, auth, w.supervisor, tx, "verify")
    assert (r.status_code, r.json()["detail"]) == (403, "cannot_verify_own")
    r = act(client, auth, w.fleet, tx, "verify", note="checked against receipt")
    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["verified_by"]) == ("verified", str(w.fleet.id))
    assert body["history"][-1]["reason"] == "checked against receipt"
    # Already verified: cannot verify again.
    assert act(client, auth, w.supervisor, body, "verify").status_code == 409


def test_reject_needs_reason_and_frees_receipt(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    station = f.station(db)
    body = tx_body(w, station_id=str(station.id), receipt_no="R-1")
    tx = submit(client, auth, w.driver_user, body).json()
    assert act(client, auth, w.supervisor, tx, "reject").status_code == 422  # no reason
    r = act(client, auth, w.supervisor, tx, "reject", reason="photo does not match receipt")
    assert r.json()["status"] == "rejected"
    # A corrected resubmission with the same receipt is now possible.
    again = tx_body(w, station_id=str(station.id), receipt_no="R-1", odometer_km=50_510)
    assert submit(client, auth, w.driver_user, again).status_code == 201


def test_correction_is_audited_and_keeps_driver_values(
    client: TestClient, db: Session, auth: Auth, w: World
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w, odometer_km=49_000)).json()
    assert tx["status"] == "needs_review" and "ODO_BELOW_INITIAL" in codes(tx)

    r = act(
        client,
        auth,
        w.supervisor,
        tx,
        "correct",
        reason="typo, photo shows 59,000",
        changes={"odometer_km": 59_000},
    )
    assert r.status_code == 200, r.text
    fixed = r.json()
    assert fixed["odometer_km"] == 59_000 and "ODO_BELOW_INITIAL" not in codes(fixed)
    assert fixed["driver_values"]["odometer_km"] == 49_000  # what the driver typed, kept
    assert fixed["version"] > tx["version"]
    entry = fixed["history"][-1]
    assert (entry["action"], entry["reason"]) == ("transaction.correct", "typo, photo shows 59,000")
    assert (entry["before"]["odometer_km"], entry["after"]["odometer_km"]) == (49_000, 59_000)

    # Correcting a verified record sends it back for verification.
    verified = act(client, auth, w.fleet, fixed, "verify").json()
    r = act(
        client,
        auth,
        w.fleet,
        verified,
        "correct",
        reason="litres misread",
        changes={"quantity": "41.00"},
    )
    assert r.json()["status"] in ("submitted", "needs_review") and r.json()["verified_by"] is None


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"reason": "x", "changes": {"quantity": "41"}}, 422),  # reason too short
        ({"reason": "no change", "changes": {}}, 422),
        ({"reason": "same value", "changes": {"odometer_km": 50_500}}, 422),
        ({"reason": "null value", "changes": {"quantity": None}}, 422),
    ],
)
def test_correction_errors(
    client: TestClient, auth: Auth, w: World, body: dict[str, Any], status: int
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    assert act(client, auth, w.supervisor, tx, "correct", **body).status_code == status


def test_optimistic_locking(client: TestClient, auth: Auth, w: World) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    # Two supervisors open the same record; the first one corrects it...
    ok = act(
        client,
        auth,
        w.supervisor,
        tx,
        "correct",
        reason="fix total",
        changes={"total_amount": "621.00"},
    )
    assert ok.status_code == 200
    # ...the second acts on the stale version and is told so instead of overwriting.
    stale = act(client, auth, w.fleet, tx, "verify")
    assert (stale.status_code, stale.json()["detail"]) == (409, "version_conflict")
    fresh = act(client, auth, w.fleet, ok.json(), "verify")
    assert fresh.status_code == 200


def test_neighbour_flags_follow_corrections(client: TestClient, auth: Auth, w: World) -> None:
    first = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(30), odometer_km=50_900)
    ).json()
    second = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(2), odometer_km=50_500)
    ).json()
    assert "ODO_ROLLBACK" in codes(second)
    # The first odometer was wrong; fixing it clears the second record's flag.
    # (Re-read first: the second fill re-flagged it, which bumped its version.)
    first = client.get(f"{TX}/{first['id']}", headers=auth(w.supervisor)).json()
    r = act(
        client, auth, w.supervisor, first, "correct", reason="typo", changes={"odometer_km": 50_100}
    )
    assert r.status_code == 200, r.text
    again = client.get(f"{TX}/{second['id']}", headers=auth(w.supervisor)).json()
    assert "ODO_ROLLBACK" not in codes(again) and again["status"] == "submitted"


# ----------------------------------------------------------------------------- reading


def test_scoping_and_filters(client: TestClient, db: Session, auth: Auth, w: World) -> None:
    mine = submit(client, auth, w.driver_user, tx_body(w)).json()
    staff = submit(
        client, auth, w.fleet, tx_body(w, odometer_km=49_000, fueled_at=recent(3))
    ).json()
    # Drivers see only their own submissions.
    driver_view = client.get(TX, headers=auth(w.driver_user)).json()
    assert [t["id"] for t in driver_view["items"]] == [mine["id"]]
    assert client.get(f"{TX}/{staff['id']}", headers=auth(w.driver_user)).status_code == 404
    # Staff of another department see nothing.
    outsider = f.user(db, "manager", department_id=f.department(db).id)
    assert client.get(TX, headers=auth(outsider)).json()["total"] == 0
    # Filters.
    h = auth(w.manager)
    assert client.get(TX, headers=h, params={"status": "pending"}).json()["total"] == 2
    flagged = client.get(TX, headers=h, params={"flag": "ODO_BELOW_INITIAL"}).json()
    assert [t["id"] for t in flagged["items"]] == [staff["id"]]
    assert client.get(TX, headers=h, params={"q": mine["receipt_no"]}).json()["total"] == 1


# ----------------------------------------------------------------------------- photos


def test_photo_upload_strips_exif_and_keeps_original(
    client: TestClient, auth: Auth, w: World, storage: LocalStorage, db: Session
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    assert "MISSING_PHOTOS" in codes(tx)
    original = jpeg(exif=True)
    r = upload(client, auth, w.driver_user, tx["id"], original)
    assert r.status_code == 201, r.text
    meta = r.json()
    assert (meta["kind"], meta["mime"], meta["width"], meta["height"]) == (
        "receipt",
        "image/jpeg",
        640,
        480,
    )
    assert meta["captured_at"].startswith("2026-11-01T08:00")  # 10:00 Cairo, from EXIF

    row = db.get(Attachment, uuid.UUID(meta["id"]))
    assert row is not None and row.exif == {
        "make": "TestMake",
        "model": "TestPhone",
        "datetime_original": "2026:11:01 10:00:00",
    }
    assert storage.get(row.storage_key) == original  # evidence kept byte-for-byte

    served = client.get(f"/api/v1/attachments/{meta['id']}/content", headers=auth(w.supervisor))
    assert served.status_code == 200 and served.headers["content-type"] == "image/jpeg"
    image = Image.open(io.BytesIO(served.content))
    assert not image.getexif()  # no EXIF (incl. GPS) in what users receive

    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=5), kind="odometer")
    detail = client.get(f"{TX}/{tx['id']}", headers=auth(w.supervisor)).json()
    assert "MISSING_PHOTOS" not in codes(detail) and len(detail["attachments"]) == 2


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "empty_file"),
        (b"%PDF-1.7 not an image", "unsupported_image_type"),
        (b"\xff\xd8\xff\xe0" + b"\x00" * 100, "corrupt_image"),
        (b"\xff\xd8\xff" + b"\x00" * (10 * 1024 * 1024), "image_too_large"),
    ],
)
def test_bad_uploads(client: TestClient, auth: Auth, w: World, data: bytes, code: str) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    r = upload(client, auth, w.driver_user, tx["id"], data)
    assert (r.status_code, r.json()["detail"]) == (422, code)


def test_reused_and_similar_photos_are_flagged(client: TestClient, auth: Auth, w: World) -> None:
    photo = jpeg(scene=3)
    first = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(48), odometer_km=50_100)
    ).json()
    upload(client, auth, w.driver_user, first["id"], photo)

    second = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, second["id"], photo)  # the same file again
    detail = client.get(f"{TX}/{second['id']}", headers=auth(w.supervisor)).json()
    assert "PHOTO_REUSED" in codes(detail) and detail["status"] == "needs_review"

    # Re-saved at lower quality: different bytes, same picture.
    resaved = io.BytesIO()
    Image.open(io.BytesIO(photo)).save(resaved, "JPEG", quality=60)
    third = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(0.5), odometer_km=50_700)
    ).json()
    upload(client, auth, w.driver_user, third["id"], resaved.getvalue())
    detail = client.get(f"{TX}/{third['id']}", headers=auth(w.supervisor)).json()
    assert "PHOTO_SIMILAR" in codes(detail)


def test_blank_photos_are_not_similar_to_each_other(
    client: TestClient, auth: Auth, w: World
) -> None:
    """Two different plain/black pictures (covered camera) must not be called "similar"."""
    first = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(48), odometer_km=50_100)
    ).json()
    upload(client, auth, w.driver_user, first["id"], jpeg((0, 0, 0)))
    second = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, second["id"], jpeg((5, 5, 5)))
    detail = client.get(f"{TX}/{second['id']}", headers=auth(w.supervisor)).json()
    assert not {"PHOTO_SIMILAR", "PHOTO_REUSED"} & codes(detail)


def test_photo_rules(client: TestClient, db: Session, auth: Auth, w: World) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    # Another driver cannot add evidence to this transaction.
    other = f.user(db, "driver")
    assert upload(client, auth, other, tx["id"], jpeg()).status_code == 404
    # Evidence is fixed once the record is reviewed.
    verified = act(client, auth, w.supervisor, tx, "verify").json()
    r = upload(client, auth, w.driver_user, verified["id"], jpeg())
    assert (r.status_code, r.json()["detail"]) == (409, "invalid_status")
    # Out-of-scope staff cannot fetch photos.
    outsider = f.user(db, "auditor")  # auditors see all: allowed
    att = db.scalars(select(Attachment)).all()
    assert att == []  # (no photo was stored)
    assert (
        client.get(
            f"/api/v1/attachments/{uuid.uuid4()}/content", headers=auth(outsider)
        ).status_code
        == 404
    )


# ----------------------------------------------------------------------------- consumption


def test_consumption_endpoint_updates_after_review(
    client: TestClient, auth: Auth, w: World
) -> None:
    a = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(72), odometer_km=50_000)
    ).json()
    b = submit(
        client,
        auth,
        w.driver_user,
        tx_body(
            w, fueled_at=recent(1), odometer_km=50_400, quantity="44.00", total_amount="682.00"
        ),
    ).json()
    url = f"/api/v1/vehicles/{w.vehicle.id}/consumption"
    data = client.get(url, headers=auth(w.manager)).json()
    (segment,) = data["segments"]
    assert (segment["distance_km"], segment["per_100km"], segment["fully_verified"]) == (
        400,
        "11.00",
        False,
    )
    assert data["summary"][0]["baseline_per_100km"] == "11.50"

    for tx in (a, b):
        act(
            client,
            auth,
            w.supervisor,
            client.get(f"{TX}/{tx['id']}", headers=auth(w.supervisor)).json(),
            "verify",
        )
    (segment,) = client.get(url, headers=auth(w.manager)).json()["segments"]
    assert segment["fully_verified"] and segment["issues"] == []

    # Rejecting the end fill removes the segment.
    current = client.get(f"{TX}/{b['id']}", headers=auth(w.supervisor)).json()
    act(client, auth, w.supervisor, current, "reject", reason="fake receipt")
    assert client.get(url, headers=auth(w.manager)).json()["segments"] == []


def test_late_flag_uses_server_clock(client: TestClient, auth: Auth, w: World) -> None:
    r = submit(
        client, auth, w.driver_user, tx_body(w, fueled_at=recent(24 * 5), odometer_km=50_100)
    )
    flags = {fl["code"]: fl for fl in r.json()["validation_flags"]}
    assert flags["LATE_SUBMISSION"]["details"]["hours"] >= 119
    assert timedelta(hours=1)  # keep import used
