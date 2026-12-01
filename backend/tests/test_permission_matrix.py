"""Permission matrix: every role x every endpoint (Phase 2 Definition of Done).

1. Every route registered in the app is listed in MATRIX (adding an endpoint without
   deciding its permissions fails the build).
2. No route is reachable without a token, except the PUBLIC allowlist.
3. Each role gets exactly the access documented in docs/PERMISSIONS.md.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_PERMISSIONS
from app.main import create_app
from app.models import Device, User
from tests import factories as f

ROLES = ["driver", "supervisor", "fleet_admin", "manager", "auditor", "sys_admin"]
ALL = set(ROLES)
STAFF = ALL - {"driver"}
MANAGERS = {"sys_admin", "fleet_admin"}

# Reachable without an access token (they authenticate by other means or are public).
PUBLIC = {
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
}


@dataclass(frozen=True)
class Case:
    method: str
    path: str  # may contain {user_id} / {device_id}
    allowed: frozenset[str]
    body: dict[str, Any] | None = None


MATRIX: list[Case] = [
    Case("GET", "/api/v1/auth/me", frozenset(ALL)),
    Case(
        "POST",
        "/api/v1/auth/change-password",
        frozenset(ALL),
        # Wrong current password: authorised but rejected with 400, nothing changes.
        {"current_password": "not-the-password", "new_password": "Another-Secret-9"},
    ),
    Case("GET", "/api/v1/users", frozenset(STAFF)),
    Case(
        "POST",
        "/api/v1/users",
        frozenset(MANAGERS),
        {
            "employee_no": "MATRIX-1",
            "full_name_ar": "مصفوفة",
            "role": "driver",
            "department_id": "{department_id}",
            "initial_password": "Matrix-Secret-77",
        },
    ),
    Case("GET", "/api/v1/users/{user_id}", frozenset(STAFF)),
    Case("PATCH", "/api/v1/users/{user_id}", frozenset(MANAGERS), {"full_name_en": "Matrix"}),
    Case(
        "POST",
        "/api/v1/users/{user_id}/reset-password",
        frozenset(MANAGERS),
        {"new_password": "Matrix-Secret-77"},
    ),
    Case("POST", "/api/v1/users/{user_id}/lock", frozenset(MANAGERS), {"reason": "matrix"}),
    Case("POST", "/api/v1/users/{user_id}/unlock", frozenset(MANAGERS)),
    Case("GET", "/api/v1/users/{user_id}/devices", frozenset(STAFF)),
    Case("POST", "/api/v1/devices/{device_id}/revoke", frozenset(MANAGERS), {"reason": "matrix"}),
    Case("GET", "/api/v1/departments", frozenset(STAFF)),
    Case("GET", "/api/v1/areas", frozenset(STAFF)),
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


@pytest.mark.parametrize(("method", "path"), sorted(_routes() - PUBLIC))
def test_no_route_reachable_without_token(client: TestClient, method: str, path: str) -> None:
    url = path.replace("{user_id}", "00000000-0000-0000-0000-000000000001").replace(
        "{device_id}", "00000000-0000-0000-0000-000000000002"
    )
    r = client.request(method, url, json={})
    assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a token"


@pytest.fixture
def world(db: Session) -> dict[str, Any]:
    """One department + area; one actor per role inside it; a driver target with a device."""
    dept, area = f.department(db), f.area(db)
    actors = {
        role: f.user(
            db,
            role,
            password="Matrix-Actor-Pass-1",
            department_id=dept.id,
            area_id=area.id,
        )
        for role in ROLES
    }
    target = f.user(db, "driver", department_id=dept.id, area_id=area.id)
    device = Device(
        user_id=target.id,
        device_fingerprint="matrix-device-000000",
        platform="android",
        registered_at=target.created_at,
    )
    db.add(device)
    db.flush()
    return {"dept": dept, "actors": actors, "target": target, "device": device}


def _fill(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, str):
        for key, real in ids.items():
            value = value.replace("{" + key + "}", real)
        return value
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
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
    ids = {
        "user_id": str(world["target"].id),
        "device_id": str(world["device"].id),
        "department_id": str(world["dept"].id),
    }
    r = client.request(
        case.method, _fill(case.path, ids), headers=auth(actor), json=_fill(case.body, ids)
    )
    if role in case.allowed:
        assert r.status_code not in (401, 403, 404), f"{role} denied: {r.status_code} {r.text}"
    else:
        assert r.status_code == 403, f"{role} should be denied, got {r.status_code} {r.text}"


def test_role_permission_table_is_pinned() -> None:
    """Endpoints are also guarded in the service layer, so an accidental grant in
    ROLE_PERMISSIONS might not show up in the HTTP matrix above. Pin the table itself."""
    read = {"users:read", "org:read"}
    manage = read | {"users:manage", "devices:manage"}
    expected = {
        "driver": set(),
        "supervisor": read,
        "fleet_admin": manage,
        "manager": read,
        "auditor": read,
        "sys_admin": manage,
    }
    actual = {role.value: {p.value for p in perms} for role, perms in ROLE_PERMISSIONS.items()}
    assert actual == expected, "update this test and docs/PERMISSIONS.md together"
