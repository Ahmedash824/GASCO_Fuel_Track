"""User administration API: CRUD, data scoping, management rules, audit."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Device, DriverProfile, RefreshToken, User
from app.services.users import UserRuleError, lock_user, update_user
from tests import factories as f
from tests.factories import PASSWORD

Auth = Callable[[User], dict[str, str]]
USERS = "/api/v1/users"
NEW_PASSWORD = "Initial-Secret-55"


def _new_user(**kw: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "employee_no": "n-1001",
        "full_name_ar": "سائق جديد",
        "role": "driver",
        "initial_password": NEW_PASSWORD,
    }
    body.update(kw)
    return body


@pytest.fixture
def org(db: Session) -> dict[str, Any]:
    """Two departments and two areas, with an admin of each kind."""
    d1, d2 = f.department(db), f.department(db)
    a1, a2 = f.area(db), f.area(db)
    return {
        "d1": d1,
        "d2": d2,
        "a1": a1,
        "a2": a2,
        "admin": f.user(db, "sys_admin", password=PASSWORD),
        "fleet": f.user(db, "fleet_admin", department_id=d1.id),
    }


# ------------------------------------------------------------------------------ create


def test_sys_admin_creates_driver(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    r = client.post(
        USERS,
        headers=auth(org["admin"]),
        json=_new_user(department_id=str(org["d1"].id), email=" Driver@Example.COM "),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["employee_no"] == "N-1001"  # normalised
    assert body["email"] == "driver@example.com"
    assert body["must_change_password"] is True
    assert not {"password_hash", "initial_password"} & body.keys()
    assert NEW_PASSWORD not in r.text and "$argon2" not in r.text
    user = db.get(User, body["id"])
    assert user is not None
    assert db.scalars(select(DriverProfile).where(DriverProfile.user_id == user.id)).first()
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "user.create")).one()
    assert entry.actor_id == org["admin"].id
    assert entry.after is not None and entry.after["role"] == "driver"


def test_created_user_must_change_password_at_first_login(
    client: TestClient, auth: Auth, org: dict[str, Any]
) -> None:
    client.post(
        USERS,
        headers=auth(org["admin"]),
        json=_new_user(role="auditor", employee_no="AUD-9"),
    )
    r = client.post("/api/v1/auth/login", json={"employee_no": "AUD-9", "password": NEW_PASSWORD})
    assert r.status_code == 200
    assert r.json()["user"]["must_change_password"] is True


@pytest.mark.parametrize(
    ("overrides", "status", "detail"),
    [
        ({"initial_password": "short"}, 422, "weak_password"),
        ({"initial_password": "x-N-1001-password"}, 422, "weak_password"),
        ({"department_id": None}, 422, "department_required"),
        ({"role": "supervisor"}, 422, "area_required"),
        ({"department_id": "00000000-0000-0000-0000-000000000000"}, 422, "unknown_department"),
    ],
)
def test_create_rule_violations(
    client: TestClient,
    auth: Auth,
    org: dict[str, Any],
    overrides: dict[str, Any],
    status: int,
    detail: str,
) -> None:
    body = _new_user(department_id=str(org["d1"].id))
    body.update(overrides)
    r = client.post(USERS, headers=auth(org["admin"]), json=body)
    assert (r.status_code, r.json()["detail"]) == (status, detail)


@pytest.mark.parametrize(
    "overrides",
    [
        {"employee_no": "has space"},
        {"employee_no": "ع-123"},
        {"email": "not-an-email"},
        {"phone": "call me"},
        {"role": "superuser"},
        {"full_name_ar": " "},
    ],
)
def test_create_input_validation(
    client: TestClient, auth: Auth, org: dict[str, Any], overrides: dict[str, Any]
) -> None:
    body = _new_user(department_id=str(org["d1"].id))
    body.update(overrides)
    assert client.post(USERS, headers=auth(org["admin"]), json=body).status_code == 422


def test_duplicates_rejected(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    existing = f.user(db, "auditor", email="taken@example.com")
    dup_no = _new_user(role="auditor", employee_no=existing.employee_no)
    r = client.post(USERS, headers=auth(org["admin"]), json=dup_no)
    assert (r.status_code, r.json()["detail"]) == (409, "employee_no_taken")
    dup_mail = _new_user(role="auditor", email="TAKEN@example.com")
    r = client.post(USERS, headers=auth(org["admin"]), json=dup_mail)
    assert (r.status_code, r.json()["detail"]) == (409, "email_taken")


# ------------------------------------------------------------------------------ fleet admin


def test_fleet_admin_manages_drivers_in_own_department_only(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    h = auth(org["fleet"])
    ok = client.post(USERS, headers=h, json=_new_user(department_id=str(org["d1"].id)))
    assert ok.status_code == 201

    other_dept = _new_user(employee_no="N-2", department_id=str(org["d2"].id))
    assert client.post(USERS, headers=h, json=other_dept).status_code == 403
    supervisor = _new_user(
        employee_no="N-3",
        role="supervisor",
        department_id=str(org["d1"].id),
        area_id=str(org["a1"].id),
    )
    assert client.post(USERS, headers=h, json=supervisor).status_code == 403

    # Cannot promote a driver, cannot move them to another department.
    driver_id = ok.json()["id"]
    r = client.patch(f"{USERS}/{driver_id}", headers=h, json={"role": "fleet_admin"})
    assert r.status_code == 403
    r = client.patch(f"{USERS}/{driver_id}", headers=h, json={"department_id": str(org["d2"].id)})
    assert r.status_code == 403
    # Cannot touch a non-driver colleague in the same department.
    colleague = f.user(db, "manager", department_id=org["d1"].id)
    r = client.post(f"{USERS}/{colleague.id}/lock", headers=h, json={"reason": "test"})
    assert r.status_code == 403
    # A driver in another department is invisible (404, not 403).
    stranger = f.user(db, "driver", department_id=org["d2"].id)
    assert client.get(f"{USERS}/{stranger.id}", headers=h).status_code == 404


# ------------------------------------------------------------------------------ scoping


def test_list_is_scoped_per_role(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    d1, d2, a1, a2 = org["d1"], org["d2"], org["a1"], org["a2"]
    in_d1_a1 = f.user(db, "driver", department_id=d1.id, area_id=a1.id)
    in_d1_a2 = f.user(db, "driver", department_id=d1.id, area_id=a2.id)
    in_d2_a1 = f.user(db, "driver", department_id=d2.id, area_id=a1.id)

    def visible(actor: User) -> set[Any]:
        r = client.get(USERS, headers=auth(actor), params={"role": "driver"})
        assert r.status_code == 200
        return {u["id"] for u in r.json()["items"]}

    ids = {u: str(u.id) for u in (in_d1_a1, in_d1_a2, in_d2_a1)}
    manager = f.user(db, "manager", department_id=d1.id)
    supervisor = f.user(db, "supervisor", department_id=d1.id, area_id=a1.id)
    auditor = f.user(db, "auditor")

    assert visible(manager) == {ids[in_d1_a1], ids[in_d1_a2]}
    assert visible(org["fleet"]) == {ids[in_d1_a1], ids[in_d1_a2]}
    assert visible(supervisor) == {ids[in_d1_a1], ids[in_d2_a1]}
    assert visible(auditor) >= set(ids.values())
    assert visible(org["admin"]) >= set(ids.values())

    # Out-of-scope detail is a 404, so existence is not revealed.
    assert client.get(f"{USERS}/{in_d2_a1.id}", headers=auth(manager)).status_code == 404
    # Unscoped staff (no department) see nobody rather than everybody.
    orphan = f.user(db, "manager")
    assert visible(orphan) == set()


def test_search_filters_and_pagination(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    for i in range(3):
        f.user(db, "driver", full_name_en=f"Searchable Person {i}", department_id=org["d1"].id)
    h = auth(org["admin"])
    r = client.get(USERS, headers=h, params={"q": "searchable", "limit": 2})
    assert r.json()["total"] == 3 and len(r.json()["items"]) == 2
    r = client.get(USERS, headers=h, params={"q": "searchable", "limit": 2, "offset": 2})
    assert len(r.json()["items"]) == 1
    r = client.get(USERS, headers=h, params={"status": "locked", "q": "searchable"})
    assert r.json()["total"] == 0
    assert client.get(USERS, headers=h, params={"limit": 0}).status_code == 422
    assert client.get(USERS, headers=h, params={"role": "king"}).status_code == 422


# ------------------------------------------------------------------------------ update


def test_update_records_before_and_after(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    target = f.user(db, "auditor", full_name_en="Old Name")
    r = client.patch(
        f"{USERS}/{target.id}", headers=auth(org["admin"]), json={"full_name_en": "New Name"}
    )
    assert r.status_code == 200 and r.json()["full_name_en"] == "New Name"
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "user.update")).one()
    assert entry.before is not None and entry.after is not None
    assert (entry.before["full_name_en"], entry.after["full_name_en"]) == ("Old Name", "New Name")


@pytest.mark.parametrize("body", [{"full_name_ar": None}, {"role": None}, {"status": "locked"}])
def test_update_rejects_invalid_values(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any], body: dict[str, Any]
) -> None:
    target = f.user(db, "auditor")
    r = client.patch(f"{USERS}/{target.id}", headers=auth(org["admin"]), json=body)
    assert r.status_code == 422


def test_role_change_invalidates_existing_tokens(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    target = f.user(db, "auditor")
    old_headers = auth(target)
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200
    r = client.patch(
        f"{USERS}/{target.id}",
        headers=auth(org["admin"]),
        json={"role": "manager", "department_id": str(org["d1"].id)},
    )
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401


def test_unchanged_scope_fields_do_not_sign_user_out(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    """The web form re-sends role/department/area on every edit; a name fix must not
    sign the driver out of their phone."""
    target = f.user(db, "driver", department_id=org["d1"].id, area_id=org["a1"].id)
    old_headers = auth(target)
    body = {
        "full_name_en": "Typo Fixed",
        "role": "driver",
        "department_id": str(org["d1"].id),
        "area_id": str(org["a1"].id),
    }
    r = client.patch(f"{USERS}/{target.id}", headers=auth(org["fleet"]), json=body)
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200


def test_deactivate_signs_user_out(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    target = f.user(db, "auditor")
    old_headers = auth(target)
    r = client.patch(
        f"{USERS}/{target.id}", headers=auth(org["admin"]), json={"status": "inactive"}
    )
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401


# ------------------------------------------------------------------------------ safety rails


def test_admin_cannot_lock_out_themselves(
    client: TestClient, auth: Auth, org: dict[str, Any]
) -> None:
    me = org["admin"]
    h = auth(me)
    r = client.post(f"{USERS}/{me.id}/lock", headers=h, json={"reason": "oops"})
    assert r.json()["detail"] == "cannot_modify_self"
    r = client.patch(f"{USERS}/{me.id}", headers=h, json={"status": "inactive"})
    assert r.json()["detail"] == "cannot_modify_self"
    r = client.patch(f"{USERS}/{me.id}", headers=h, json={"role": "auditor"})
    assert r.json()["detail"] == "cannot_modify_self"
    r = client.post(
        f"{USERS}/{me.id}/reset-password", headers=h, json={"new_password": "Another-Secret-1"}
    )
    assert r.json()["detail"] == "use_change_password"


def test_last_active_admin_is_protected(db: Session, org: dict[str, Any]) -> None:
    only = org["admin"]  # the only ACTIVE system administrator
    # An inactive admin does not count (and could not call the API; the service is used
    # directly to prove the rule holds whoever the actor is).
    actor = f.user(db, "sys_admin", status="inactive")
    for change in ({"role": "auditor"}, {"status": "inactive"}):
        with pytest.raises(UserRuleError, match="last_admin"):
            update_user(db, actor=actor, target=only, changes=change, ip=None)
    with pytest.raises(UserRuleError, match="last_admin"):
        lock_user(db, actor=actor, target=only, reason="rotation", ip=None)

    # With a second active admin, the same action is allowed.
    f.user(db, "sys_admin")
    lock_user(db, actor=actor, target=only, reason="rotation", ip=None)
    assert only.status == "locked"


# ------------------------------------------------------------------------------ lock / reset


def test_lock_and_unlock(client: TestClient, db: Session, auth: Auth, org: dict[str, Any]) -> None:
    target = f.user(db, "driver", password=PASSWORD, department_id=org["d1"].id)
    target_headers = auth(target)
    h = auth(org["fleet"])
    r = client.post(f"{USERS}/{target.id}/lock", headers=h, json={"reason": "lost phone"})
    assert r.status_code == 200 and r.json()["status"] == "locked"
    assert client.get("/api/v1/auth/me", headers=target_headers).status_code == 401
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "user.lock")).one()
    assert entry.reason == "lost phone"
    # Reason is mandatory.
    assert client.post(f"{USERS}/{target.id}/lock", headers=h, json={}).status_code == 422

    target.failed_logins = 3
    target.locked_until = datetime.now(UTC)
    db.flush()
    r = client.post(f"{USERS}/{target.id}/unlock", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "active"
    db.refresh(target)
    assert target.failed_logins == 0 and target.locked_until is None


def test_admin_password_reset_forces_change_and_ends_sessions(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    target = f.user(db, "driver", password=PASSWORD, department_id=org["d1"].id)
    old_headers = auth(target)
    r = client.post(
        f"{USERS}/{target.id}/reset-password",
        headers=auth(org["fleet"]),
        json={"new_password": "Temporary-Secret-3"},
    )
    assert r.status_code == 204
    db.refresh(target)
    assert target.must_change_password is True
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "user.password_reset")).one()
    assert "Temporary-Secret-3" not in str(entry.after) + str(entry.before)


# ------------------------------------------------------------------------------ devices


def test_device_list_and_revoke(
    client: TestClient, db: Session, auth: Auth, org: dict[str, Any]
) -> None:
    driver = f.user(db, "driver", password=PASSWORD, department_id=org["d1"].id)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "employee_no": driver.employee_no,
            "password": PASSWORD,
            "device": {"fingerprint": "install-1234567890abcdef", "platform": "android"},
        },
    ).json()
    h = auth(org["fleet"])
    devices = client.get(f"{USERS}/{driver.id}/devices", headers=h).json()
    assert len(devices) == 1 and "device_fingerprint" not in devices[0]
    device_id = devices[0]["id"]

    r = client.post(f"/api/v1/devices/{device_id}/revoke", headers=h, json={"reason": "stolen"})
    assert r.status_code == 200 and r.json()["revoked_at"]
    device = db.get(Device, device_id)
    assert device is not None and device.revoked_at is not None
    tokens = db.scalars(select(RefreshToken).where(RefreshToken.device_id == device.id)).all()
    assert tokens and all(t.revoked_at for t in tokens)
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert r.status_code == 401

    # Fleet admin of another department cannot even see it.
    other = f.user(db, "fleet_admin", department_id=org["d2"].id)
    r = client.post(
        f"/api/v1/devices/{device_id}/revoke", headers=auth(other), json={"reason": "x y"}
    )
    assert r.status_code == 404
