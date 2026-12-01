"""Permission matrix: every role x every endpoint (Phase 2 Definition of Done, extended
in Phase 3).

1. Every route registered in the app is listed in MATRIX (adding an endpoint without
   deciding its permissions fails the build).
2. No route is reachable without a token, except the PUBLIC allowlist.
3. Each role gets exactly the access documented in docs/PERMISSIONS.md.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_PERMISSIONS
from app.core.storage import LocalStorage
from app.main import create_app
from app.models import (
    Attachment,
    Device,
    DriverProfile,
    FuelTransaction,
    OcrResult,
    User,
    VehicleAssignment,
)
from tests import factories as f

ROLES = ["driver", "supervisor", "fleet_admin", "manager", "auditor", "sys_admin"]
ALL = frozenset(ROLES)
STAFF = ALL - {"driver"}
USER_ADMINS = frozenset({"sys_admin", "fleet_admin"})  # users:manage, devices:manage, org:manage
FLEET_ADMINS = frozenset({"fleet_admin"})  # fleet:manage, rules:manage
SUBMITTERS = frozenset({"driver", "supervisor", "fleet_admin"})  # tx:submit
VERIFIERS = frozenset({"supervisor", "fleet_admin"})  # tx:verify

# Reachable without an access token (they authenticate by other means or are public).
PUBLIC = {
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/app/mobile-version"),  # the app checks it before signing in
}


@dataclass(frozen=True)
class Case:
    method: str
    path: str  # OpenAPI path; {placeholders} are filled from the world fixture
    allowed: frozenset[str]
    body: dict[str, Any] | None = None
    # placeholder -> world key, when the placeholder name alone is ambiguous
    alias: dict[str, str] = field(default_factory=dict)


MATRIX: list[Case] = [
    # --- auth / users (Phase 2)
    Case("GET", "/api/v1/auth/me", ALL),
    Case(
        "POST",
        "/api/v1/auth/change-password",
        ALL,
        # Wrong current password: authorised but rejected with 400, nothing changes.
        {"current_password": "not-the-password", "new_password": "Another-Secret-9"},
    ),
    Case("GET", "/api/v1/users", STAFF),
    Case(
        "POST",
        "/api/v1/users",
        USER_ADMINS,
        {
            "employee_no": "MATRIX-1",
            "full_name_ar": "مصفوفة",
            "role": "driver",
            "department_id": "{department_id}",
            "initial_password": "Matrix-Secret-77",
        },
    ),
    Case("GET", "/api/v1/users/{user_id}", STAFF),
    Case("PATCH", "/api/v1/users/{user_id}", USER_ADMINS, {"full_name_en": "Matrix"}),
    Case(
        "POST",
        "/api/v1/users/{user_id}/reset-password",
        USER_ADMINS,
        {"new_password": "Matrix-Secret-77"},
    ),
    Case("POST", "/api/v1/users/{user_id}/lock", USER_ADMINS, {"reason": "matrix"}),
    Case("POST", "/api/v1/users/{user_id}/unlock", USER_ADMINS),
    Case("GET", "/api/v1/users/{user_id}/devices", STAFF),
    Case("POST", "/api/v1/devices/{device_id}/revoke", USER_ADMINS, {"reason": "matrix"}),
    # --- organisation (Phase 2 read, Phase 3 manage)
    Case("GET", "/api/v1/departments", STAFF),
    Case(
        "POST",
        "/api/v1/departments",
        USER_ADMINS,
        {"code": "MX-D", "name_ar": "إدارة مصفوفة", "name_en": "Matrix dept"},
    ),
    Case(
        "PATCH",
        "/api/v1/departments/{unit_id}",
        USER_ADMINS,
        {"name_en": "Matrix"},
        {"unit_id": "department_id"},
    ),
    Case("GET", "/api/v1/areas", STAFF),
    Case(
        "POST",
        "/api/v1/areas",
        USER_ADMINS,
        {"code": "MX-A", "name_ar": "منطقة مصفوفة", "name_en": "Matrix area"},
    ),
    Case(
        "PATCH",
        "/api/v1/areas/{unit_id}",
        USER_ADMINS,
        {"name_en": "Matrix"},
        {"unit_id": "area_id"},
    ),
    # --- fleet master data (Phase 3)
    Case("GET", "/api/v1/stations", STAFF),
    Case("POST", "/api/v1/stations", FLEET_ADMINS, {"name": "Matrix station"}),
    Case("PATCH", "/api/v1/stations/{station_id}", FLEET_ADMINS, {"brand": "Matrix"}),
    Case("GET", "/api/v1/fuel-prices", STAFF),
    Case(
        "POST",
        "/api/v1/fuel-prices",
        FLEET_ADMINS,
        {"fuel_type": "diesel", "unit_price": "15.5", "effective_from": "2026-12-01"},
    ),
    Case("GET", "/api/v1/vehicles", STAFF),
    Case(
        "POST",
        "/api/v1/vehicles",
        FLEET_ADMINS,
        {
            "plate_no": "م ت 999",
            "make": "Matrix",
            "model": "M",
            "fuel_type": "diesel",
            "tank_capacity_l": "80",
            "department_id": "{department_id}",
            "area_id": "{area_id}",
        },
    ),
    Case("GET", "/api/v1/vehicles/{vehicle_id}", STAFF),
    Case("PATCH", "/api/v1/vehicles/{vehicle_id}", FLEET_ADMINS, {"make": "Matrix"}),
    Case("GET", "/api/v1/vehicles/{vehicle_id}/assignments", STAFF),
    Case(
        "POST",
        "/api/v1/vehicles/{vehicle_id}/assignments",
        FLEET_ADMINS,
        {"driver_id": "{other_driver_id}"},  # handover to a second driver
    ),
    Case("POST", "/api/v1/assignments/{assignment_id}/end", FLEET_ADMINS, {}),
    Case("GET", "/api/v1/drivers", STAFF),
    Case("GET", "/api/v1/drivers/{driver_id}", STAFF),
    Case("PATCH", "/api/v1/drivers/{driver_id}", FLEET_ADMINS, {"license_no": "MX-1"}),
    Case("GET", "/api/v1/drivers/{driver_id}/assignments", STAFF),
    Case("GET", "/api/v1/imports/{kind}/template", FLEET_ADMINS),
    Case("POST", "/api/v1/imports/{kind}", FLEET_ADMINS),  # empty body -> 422 when allowed
    # --- fuel transactions (Phase 4)
    Case(
        "POST",
        "/api/v1/transactions",
        SUBMITTERS,
        {
            "client_uuid": "{new_uuid}",
            "vehicle_id": "{vehicle_id}",
            "fueled_at": "{recent}",
            "odometer_km": 60_000,
            "quantity": "30",
            "fuel_type": "diesel",
            "fill_type": "full",
        },
    ),
    Case("GET", "/api/v1/transactions", ALL),  # drivers: own submissions only
    Case("GET", "/api/v1/transactions/{tx_id}", ALL),  # the matrix driver submitted it
    Case("POST", "/api/v1/transactions/{tx_id}/verify", VERIFIERS, {"version": "{tx_version}"}),
    Case(
        "POST",
        "/api/v1/transactions/{tx_id}/reject",
        VERIFIERS,
        {"version": "{tx_version}", "reason": "matrix"},
    ),
    Case(
        "POST",
        "/api/v1/transactions/{tx_id}/correct",
        VERIFIERS,
        {"version": "{tx_version}", "reason": "matrix", "changes": {"quantity": "31"}},
    ),
    Case("POST", "/api/v1/transactions/{tx_id}/attachments", SUBMITTERS),  # empty -> 422
    Case("GET", "/api/v1/attachments/{attachment_id}/content", ALL),
    Case("GET", "/api/v1/vehicles/{vehicle_id}/consumption", STAFF),
    Case("GET", "/api/v1/validation-rules", STAFF),
    # --- driver app (Phase 5): drivers only (staff hold tx:submit but get 403 drivers_only)
    Case("GET", "/api/v1/me/driver-context", frozenset({"driver"})),
    # --- OCR pre-fill (Phase 7). OCR is off in tests, so an allowed POST gets 503.
    # A scan is visible to the user who sent it only: each role polls its own scan.
    Case("POST", "/api/v1/ocr/scans", SUBMITTERS),
    Case("GET", "/api/v1/ocr/scans/{scan_id}", SUBMITTERS, alias={"scan_id": "own_scan_id"}),
    Case(
        "PATCH",
        "/api/v1/validation-rules/{code}",
        FLEET_ADMINS,
        {"params": {"tolerance_pct": 6}},
    ),
]


def _routes() -> set[tuple[str, str]]:
    # Read from the OpenAPI spec (public API) rather than walking app.routes, whose
    # structure is a FastAPI internal (routers are nested lazily since 0.16x).
    paths = create_app().openapi()["paths"]
    found = {(method.upper(), path) for path, ops in paths.items() for method in ops}
    assert len(found) >= len(PUBLIC), "route discovery returned too few routes"
    return found


def test_every_route_is_in_the_matrix() -> None:
    documented = {(c.method, c.path) for c in MATRIX} | PUBLIC
    assert _routes() == documented, "update MATRIX and docs/PERMISSIONS.md"


def _dummy_path(path: str) -> str:
    path = path.replace("{kind}", "vehicles").replace("{code}", "OVER_TANK")
    return re.sub(r"\{[a-z_]+\}", "00000000-0000-0000-0000-000000000001", path)


@pytest.mark.parametrize(("method", "path"), sorted(_routes() - PUBLIC))
def test_no_route_reachable_without_token(client: TestClient, method: str, path: str) -> None:
    r = client.request(method, _dummy_path(path), json={})
    assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a token"


@pytest.fixture
def world(db: Session, storage: LocalStorage) -> dict[str, Any]:
    """One department + area; one actor per role inside it; a driver target with a
    device; a vehicle assigned to that driver; a second, unassigned driver; a station."""
    dept, area = f.department(db), f.area(db)
    actors = {
        role: f.user(
            db, role, password="Matrix-Actor-Pass-1", department_id=dept.id, area_id=area.id
        )
        for role in ROLES
    }
    target = f.user(db, "driver", department_id=dept.id, area_id=area.id)
    profile = DriverProfile(user_id=target.id)
    other = f.user(db, "driver", department_id=dept.id, area_id=area.id)
    other_profile = DriverProfile(user_id=other.id)
    db.add_all([profile, other_profile])
    device = Device(
        user_id=target.id,
        device_fingerprint="matrix-device-000000",
        platform="android",
        registered_at=target.created_at,
    )
    db.add(device)
    vehicle = f.vehicle(db, department_id=dept.id, area_id=area.id)
    # The matrix driver drives the vehicle and has submitted one transaction with a photo.
    actor_profile = DriverProfile(user_id=actors["driver"].id)
    db.add(actor_profile)
    db.flush()
    assignment = VehicleAssignment(
        vehicle_id=vehicle.id,
        driver_id=actor_profile.id,
        assigned_from=datetime.now(UTC) - timedelta(days=30),
    )
    db.add(assignment)
    station = f.station(db)
    tx = FuelTransaction(
        client_uuid=uuid.uuid4(),
        vehicle_id=vehicle.id,
        driver_id=actor_profile.id,
        submitted_by=actors["driver"].id,
        source="mobile",
        fueled_at=datetime.now(UTC) - timedelta(hours=5),
        odometer_km=55_000,
        quantity=Decimal("40"),
        unit="L",
        fuel_type="diesel",
        fill_type="full",
        payment_method="fuel_card",
        status="submitted",
    )
    db.add(tx)
    db.flush()
    attachment = Attachment(
        transaction_id=tx.id,
        kind="receipt",
        storage_key=f"originals/{tx.id}/a.jpg",
        mime="image/jpeg",
        size_bytes=4,
        sha256="0" * 64,
    )
    db.add(attachment)
    db.flush()
    storage.put(f"served/{tx.id}/{attachment.id}.jpg", b"\xff\xd8\xff\xd9")
    scans = {}
    for role, actor in actors.items():
        scan = OcrResult(purpose="prefill", requested_by=actor.id, sha256="1" * 64)
        db.add(scan)
        db.flush()
        scans[f"scan_id:{role}"] = scan.id
    ids = {
        "user_id": target.id,
        "device_id": device.id,
        "department_id": dept.id,
        "area_id": area.id,
        "vehicle_id": vehicle.id,
        "driver_id": profile.id,
        "other_driver_id": other_profile.id,
        "assignment_id": assignment.id,
        "station_id": station.id,
        "kind": "vehicles",
        "code": "OVER_TANK",
        "tx_id": tx.id,
        "attachment_id": attachment.id,
        "new_uuid": uuid.uuid4(),
        "recent": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        **scans,
    }
    return {
        "actors": actors,
        "ids": {k: str(v) for k, v in ids.items()},
        "tx_version": tx.version,
    }


def _fill(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, str):
        for key, real in ids.items():
            value = value.replace("{" + key + "}", real)
        return value
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value


def _versions(value: Any, version: int) -> Any:
    """Replace the "{tx_version}" placeholder with the integer version."""
    if value == "{tx_version}":
        return version
    if isinstance(value, dict):
        return {k: _versions(v, version) for k, v in value.items()}
    return value


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("case", MATRIX, ids=lambda c: f"{c.method} {c.path}")
def test_role_access(
    client: TestClient,
    world: dict[str, Any],
    auth: Callable[[User], dict[str, str]],
    role: str,
    case: Case,
) -> None:
    actor: User = world["actors"][role]
    ids = dict(world["ids"])
    ids["own_scan_id"] = ids[f"scan_id:{role}"]
    for placeholder, key in case.alias.items():
        ids[placeholder] = ids[key]
    r = client.request(
        case.method,
        _fill(case.path, ids),
        headers=auth(actor),
        json=_versions(_fill(case.body, ids), world["tx_version"]),
    )
    if role in case.allowed:
        assert r.status_code not in (401, 403, 404), f"{role} denied: {r.status_code} {r.text}"
    else:
        assert r.status_code == 403, f"{role} should be denied, got {r.status_code} {r.text}"


def test_role_permission_table_is_pinned() -> None:
    """Endpoints are also guarded in the service layer, so an accidental grant in
    ROLE_PERMISSIONS might not show up in the HTTP matrix above. Pin the table itself."""
    read = {"users:read", "org:read", "fleet:read", "tx:read"}
    user_admin = {"users:manage", "devices:manage", "org:manage"}
    verifier = {"tx:submit", "tx:verify"}
    expected = {
        "driver": {"tx:read", "tx:submit"},
        "supervisor": read | verifier,
        "fleet_admin": read | user_admin | verifier | {"fleet:manage", "rules:manage"},
        "manager": read,
        "auditor": read,
        "sys_admin": read | user_admin,
    }
    actual = {role.value: {p.value for p in perms} for role, perms in ROLE_PERMISSIONS.items()}
    assert actual == expected, "update this test and docs/PERMISSIONS.md together"
