"""Table-driven tests: one scenario per validation rule (Phase 4), plus rule configuration."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import DriverProfile
from tests import factories as f
from tests.tx_helpers import Auth, World, codes, make_world, recent, submit, tx_body


@pytest.fixture
def w(db: Session) -> World:
    return make_world(db)


def _previous(client: TestClient, auth: Auth, w: World, **kw: Any) -> None:
    """An earlier fill of the same vehicle (submitted by the driver)."""
    body = tx_body(w, receipt_no=None, **kw)
    r = submit(client, auth, w.driver_user, body)
    assert r.status_code == 201, r.text


Setup = Callable[[TestClient, Auth, Session, World], dict[str, Any]]


def none(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    return {}


def prev_higher(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    _previous(
        c, a, w, fueled_at=recent(30), odometer_km=50_800, quantity="30.00", total_amount="465.00"
    )
    return {"odometer_km": 50_500}


def prev_far(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    _previous(
        c, a, w, fueled_at=recent(24), odometer_km=50_000, quantity="30.00", total_amount="465.00"
    )
    return {"odometer_km": 53_000}  # 3,000 km in one day


def prev_close(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    _previous(c, a, w, fueled_at=recent(2), odometer_km=50_490)
    return {"quantity": "41.00", "total_amount": "635.50"}  # same vehicle, 1 h later, ~same litres


def in_maintenance(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    w.vehicle.status = "maintenance"
    db.flush()
    return {}


def other_driver(c: TestClient, a: Auth, db: Session, w: World) -> dict[str, Any]:
    user = f.user(db, "driver", department_id=w.vehicle.department_id)
    profile = DriverProfile(user_id=user.id)
    db.add(profile)
    db.flush()
    return {"driver_id": str(profile.id)}


CASES: list[tuple[str, Setup, dict[str, Any], str | None]] = [
    # name, setup, body overrides, expected flag (None = clean)
    ("clean", none, {}, None),
    ("odometer below vehicle start", none, {"odometer_km": 49_000}, "ODO_BELOW_INITIAL"),
    ("odometer lower than earlier fill", prev_higher, {}, "ODO_ROLLBACK"),
    ("odometer jump", prev_far, {}, "ODO_JUMP"),
    ("over tank capacity", none, {"quantity": "90.00", "total_amount": "1395.00"}, "OVER_TANK"),
    (
        "price differs from official",
        none,
        {"unit_price": "17.000", "total_amount": "680.00"},
        "PRICE_MISMATCH",
    ),
    ("total not quantity x price", none, {"total_amount": "700.00"}, "TOTAL_MISMATCH"),
    ("wrong fuel for vehicle", none, {"fuel_type": "gasoline_92"}, "FUEL_TYPE_MISMATCH"),
    ("no official price", none, {"fuel_type": "gasoline_95"}, "NO_OFFICIAL_PRICE"),
    ("possible duplicate", prev_close, {}, "POSSIBLE_DUPLICATE"),
    ("late submission", none, {"fueled_at": recent(24 * 4)}, "LATE_SUBMISSION"),
    ("missing receipt number", none, {"receipt_no": None}, "MISSING_RECEIPT_DATA"),
    ("missing price", none, {"unit_price": None}, "MISSING_RECEIPT_DATA"),
    ("vehicle in maintenance", in_maintenance, {}, "VEHICLE_NOT_ACTIVE"),
    ("driver not assigned", other_driver, {}, "DRIVER_NOT_ASSIGNED"),
]


@pytest.mark.parametrize(
    ("name", "setup", "overrides", "expected"), CASES, ids=[c[0] for c in CASES]
)
def test_rule(
    client: TestClient,
    db: Session,
    auth: Auth,
    w: World,
    name: str,
    setup: Setup,
    overrides: dict[str, Any],
    expected: str | None,
) -> None:
    extra = setup(client, auth, db, w)
    # Staff entry, so the driver_id override (and any vehicle) is allowed.
    r = submit(client, auth, w.fleet, tx_body(w, **{**overrides, **extra}))
    assert r.status_code == 201, r.text
    body = r.json()
    found = codes(body) - {"MISSING_PHOTOS"}  # no photos in these API-only tests
    if expected is None:
        assert found == set() and body["status"] == "submitted"
        return
    assert expected in found, found
    # Status follows the worst flag present (warning -> review, info -> no review).
    any_warning = any(fl["severity"] == "warning" for fl in body["validation_flags"])
    assert body["status"] == ("needs_review" if any_warning else "submitted")


def test_boundaries(client: TestClient, auth: Auth, w: World) -> None:
    """Within tolerance is not flagged: 83 L in an 80 L tank (+5 %), price +1.9 %,
    total off by 0.50 EGP."""
    body = tx_body(w, quantity="83.00", unit_price="15.790", total_amount="1311.07")
    r = submit(client, auth, w.fleet, body)
    assert codes(r.json()) - {"MISSING_PHOTOS"} == set(), r.json()["validation_flags"]


def test_future_date_is_refused(client: TestClient, auth: Auth, w: World) -> None:
    future = datetime.now(UTC) + timedelta(hours=2)
    r = submit(client, auth, w.fleet, tx_body(w, fueled_at=future))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "validation_failed"
    assert r.json()["detail"]["problems"] == ["FUTURE_DATE"]
    # Small clock skew is tolerated.
    skew = datetime.now(UTC) + timedelta(minutes=5)
    assert submit(client, auth, w.fleet, tx_body(w, fueled_at=skew)).status_code == 201


def test_rules_are_configurable(client: TestClient, auth: Auth, w: World) -> None:
    h = auth(w.fleet)
    over = {"quantity": "90.00", "total_amount": "1395.00"}

    # Loosen the tolerance: 90 L in an 80 L tank is now accepted (+12.5 % < 20 %).
    r = client.patch(
        "/api/v1/validation-rules/OVER_TANK", headers=h, json={"params": {"tolerance_pct": 20}}
    )
    assert r.status_code == 200 and r.json()["params"] == {"tolerance_pct": 20}
    assert "OVER_TANK" not in codes(submit(client, auth, w.fleet, tx_body(w, **over)).json())

    # Make it blocking.
    client.patch(
        "/api/v1/validation-rules/OVER_TANK",
        headers=h,
        json={"params": {"tolerance_pct": 5}, "severity": "error"},
    )
    r = submit(client, auth, w.fleet, tx_body(w, **over))
    assert r.status_code == 422 and r.json()["detail"]["problems"] == ["OVER_TANK"]

    # Disable it.
    client.patch("/api/v1/validation-rules/OVER_TANK", headers=h, json={"enabled": False})
    assert submit(client, auth, w.fleet, tx_body(w, **over)).status_code == 201


@pytest.mark.parametrize(
    "params",
    [{"tolerance_pct": -1}, {"tolerance_pct": "5"}, {"unknown": 1}, {"tolerance_pct": True}],
)
def test_rule_params_are_validated(
    client: TestClient, auth: Auth, w: World, params: dict[str, Any]
) -> None:
    r = client.patch(
        "/api/v1/validation-rules/OVER_TANK", headers=auth(w.fleet), json={"params": params}
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_params"


def test_rules_list_and_permissions(client: TestClient, auth: Auth, w: World) -> None:
    rules = client.get("/api/v1/validation-rules", headers=auth(w.manager)).json()
    assert {r["code"] for r in rules} >= {"ODO_ROLLBACK", "OVER_TANK", "PHOTO_REUSED"}
    assert len(rules) == 18  # 17 + OCR_MISMATCH (Phase 7)
    r = client.patch(
        "/api/v1/validation-rules/OVER_TANK", headers=auth(w.supervisor), json={"enabled": False}
    )
    assert r.status_code == 403
