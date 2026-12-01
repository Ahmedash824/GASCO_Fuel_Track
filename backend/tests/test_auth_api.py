"""Authentication API: login, lockout, refresh rotation and reuse detection, logout,
forced and voluntary password changes, device binding, audit trail."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, Device, RefreshToken, User
from tests import factories as f
from tests.factories import PASSWORD

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
CHANGE = "/api/v1/auth/change-password"

DEVICE = {"fingerprint": "install-0123456789abcdef", "platform": "android", "app_version": "0.1.0"}

Auth = Callable[[User], dict[str, str]]


def _login(client: TestClient, user: User, password: str = PASSWORD, **extra: Any) -> Any:
    return client.post(LOGIN, json={"employee_no": user.employee_no, "password": password, **extra})


def _audit(db: Session, action: str) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


# ------------------------------------------------------------------------------ login


def test_web_login_sets_httponly_cookie_and_hides_refresh_token(
    client: TestClient, db: Session
) -> None:
    user = f.user(db, "supervisor", password=PASSWORD, area_id=f.area(db).id)
    r = _login(client, user)
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["refresh_token"] is None
    assert body["user"]["employee_no"] == user.employee_no
    assert "users:read" in body["user"]["permissions"]
    cookie = r.headers["set-cookie"]
    assert "ft_refresh=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert r.headers["cache-control"] == "no-store"
    db.refresh(user)
    assert user.last_login_at is not None
    assert _audit(db, "auth.login")


def test_employee_no_is_case_and_space_insensitive(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    r = client.post(
        LOGIN, json={"employee_no": f"  {user.employee_no.lower()} ", "password": PASSWORD}
    )
    assert r.status_code == 200


def test_mobile_login_returns_refresh_token_and_registers_device(
    client: TestClient, db: Session
) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    r = _login(client, user, device=DEVICE)
    assert r.status_code == 200
    assert r.json()["refresh_token"]
    assert "set-cookie" not in r.headers
    device = db.scalars(select(Device).where(Device.user_id == user.id)).one()
    assert device.device_fingerprint == DEVICE["fingerprint"]
    assert device.platform == "android"
    # Same phone again: no duplicate device row.
    assert _login(client, user, device=DEVICE).status_code == 200
    assert len(db.scalars(select(Device).where(Device.user_id == user.id)).all()) == 1


def test_driver_must_use_registered_device(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    r = _login(client, user)
    assert r.status_code == 403
    assert r.json()["detail"] == "device_required"


def test_wrong_password_and_unknown_user_look_identical(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    wrong = _login(client, user, password="Wrong-Password-99")
    unknown = client.post(LOGIN, json={"employee_no": "NOBODY-1", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid_credentials"}
    reasons = {a.reason for a in _audit(db, "auth.login_failed")}
    assert {"wrong_password", "unknown_user"} <= reasons


def test_account_without_password_cannot_log_in(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor")  # password_hash NULL
    r = _login(client, user, password="")
    assert r.status_code == 422  # empty password fails validation
    r = _login(client, user, password="anything-at-all")
    assert r.status_code == 401


def test_brute_force_lockout(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    max_fails = get_settings().max_failed_logins
    for _ in range(max_fails):
        assert _login(client, user, password="Wrong-Password-99").status_code == 401
    # Locked now: even the correct password is refused.
    r = _login(client, user)
    assert r.status_code == 423
    assert r.json()["detail"] == "account_locked"
    db.refresh(user)
    assert user.locked_until is not None and user.locked_until > datetime.now(UTC)
    assert len(_audit(db, "auth.lockout")) == 1

    # Lock expires -> correct password works and counters reset.
    user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    db.flush()
    assert _login(client, user).status_code == 200
    db.refresh(user)
    assert user.failed_logins == 0 and user.locked_until is None


def test_successful_login_resets_failed_counter(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    for _ in range(get_settings().max_failed_logins - 1):
        _login(client, user, password="Wrong-Password-99")
    assert _login(client, user).status_code == 200
    db.refresh(user)
    assert user.failed_logins == 0


@pytest.mark.parametrize(
    ("status", "code", "detail"),
    [("locked", 423, "account_locked"), ("inactive", 403, "account_inactive")],
)
def test_locked_or_inactive_user_rejected(
    client: TestClient, db: Session, status: str, code: int, detail: str
) -> None:
    user = f.user(db, "auditor", password=PASSWORD, status=status)
    r = _login(client, user)
    assert (r.status_code, r.json()["detail"]) == (code, detail)


def test_revoked_device_cannot_log_in(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    assert _login(client, user, device=DEVICE).status_code == 200
    device = db.scalars(select(Device).where(Device.user_id == user.id)).one()
    device.revoked_at = datetime.now(UTC)
    db.flush()
    r = _login(client, user, device=DEVICE)
    assert (r.status_code, r.json()["detail"]) == (403, "device_revoked")


@pytest.mark.parametrize(
    "body",
    [
        {
            "employee_no": "X",
            "password": "p",
            "device": {"fingerprint": "short", "platform": "android"},
        },
        {
            "employee_no": "X",
            "password": "p",
            "device": {"fingerprint": "a" * 20, "platform": "windows"},
        },
        {"employee_no": "X" * 33, "password": "p"},
        {"password": "p"},
    ],
)
def test_login_input_validation(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post(LOGIN, json=body).status_code == 422


# ------------------------------------------------------------------------------ tokens


def test_access_token_grants_me(client: TestClient, db: Session) -> None:
    user = f.user(db, "manager", password=PASSWORD, department_id=f.department(db).id)
    token = _login(client, user).json()["access_token"]
    r = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["role"] == "manager"


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer not.a.jwt", "Basic dXNlcjpwYXNz"])
def test_me_rejects_missing_or_bad_token(client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    assert client.get(ME, headers=headers).status_code == 401


def test_mobile_refresh_rotates_token(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    first = _login(client, user, device=DEVICE).json()["refresh_token"]
    r = client.post(REFRESH, json={"refresh_token": first})
    assert r.status_code == 200
    second = r.json()["refresh_token"]
    assert second and second != first
    # The old token is now spent.
    old = db.scalars(select(RefreshToken).where(RefreshToken.replaced_by.is_not(None))).one()
    assert old.revoked_at is not None
    # The new access token is still bound to the device.
    me = client.get(ME, headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200


def test_refresh_token_reuse_revokes_whole_session(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    stolen = _login(client, user, device=DEVICE).json()["refresh_token"]
    legit = client.post(REFRESH, json={"refresh_token": stolen}).json()["refresh_token"]

    # Attacker replays the already-rotated token.
    r = client.post(REFRESH, json={"refresh_token": stolen})
    assert (r.status_code, r.json()["detail"]) == (401, "invalid_refresh_token")
    # The legitimate holder's newer token was revoked too: the session is dead.
    assert client.post(REFRESH, json={"refresh_token": legit}).status_code == 401
    assert all(t.revoked_at for t in db.scalars(select(RefreshToken)))
    assert len(_audit(db, "auth.refresh_reuse")) == 1


def test_other_sessions_survive_reuse_detection(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    a = _login(client, user, device=DEVICE).json()["refresh_token"]
    other_phone = {**DEVICE, "fingerprint": "install-ffffffffffffffff"}
    b = _login(client, user, device=other_phone).json()["refresh_token"]
    client.post(REFRESH, json={"refresh_token": a})
    client.post(REFRESH, json={"refresh_token": a})  # reuse -> kills family A only
    assert client.post(REFRESH, json={"refresh_token": b}).status_code == 200


def test_web_refresh_uses_cookie(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    _login(client, user)
    r = client.post(REFRESH)
    assert r.status_code == 200
    assert r.json()["refresh_token"] is None
    assert "ft_refresh=" in r.headers["set-cookie"]


def test_web_refresh_failure_clears_cookie(client: TestClient) -> None:
    client.cookies.set("ft_refresh", "garbage", path="/api/v1/auth")
    r = client.post(REFRESH)
    assert r.status_code == 401
    assert 'ft_refresh=""' in r.headers["set-cookie"] or "Max-Age=0" in r.headers["set-cookie"]


def test_expired_refresh_token_rejected(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    token = _login(client, user, device=DEVICE).json()["refresh_token"]
    for row in db.scalars(select(RefreshToken)):
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.flush()
    assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401


def test_refresh_fails_once_user_locked(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    token = _login(client, user, device=DEVICE).json()["refresh_token"]
    user.status = "locked"
    db.flush()
    assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401


def test_logout_revokes_refresh_token(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    token = _login(client, user, device=DEVICE).json()["refresh_token"]
    assert client.post(LOGOUT, json={"refresh_token": token}).status_code == 204
    assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401
    # Idempotent.
    assert client.post(LOGOUT, json={"refresh_token": token}).status_code == 204
    assert client.post(LOGOUT).status_code == 204


def test_lock_takes_effect_on_live_access_token(client: TestClient, db: Session) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    headers = {"Authorization": f"Bearer {_login(client, user).json()['access_token']}"}
    user.status = "locked"
    db.flush()
    assert client.get(ME, headers=headers).status_code == 401


def test_revoked_device_kills_live_access_token(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    token = _login(client, user, device=DEVICE).json()["access_token"]
    device = db.scalars(select(Device).where(Device.user_id == user.id)).one()
    device.revoked_at = datetime.now(UTC)
    db.flush()
    r = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert (r.status_code, r.json()["detail"]) == (401, "device_revoked")


# ------------------------------------------------------------------------------ passwords


def test_forced_password_change_flow(client: TestClient, db: Session) -> None:
    user = f.user(
        db, "supervisor", password=PASSWORD, must_change_password=True, area_id=f.area(db).id
    )
    login = _login(client, user).json()
    assert login["user"]["must_change_password"] is True
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    # Profile is readable, everything else is blocked until the password is changed.
    assert client.get(ME, headers=headers).status_code == 200
    r = client.get("/api/v1/users", headers=headers)
    assert (r.status_code, r.json()["detail"]) == (403, "password_change_required")

    r = client.post(
        CHANGE,
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "Brand-New-Secret-7"},
    )
    assert r.status_code == 200
    new_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert r.json()["user"]["must_change_password"] is False
    assert client.get("/api/v1/users", headers=new_headers).status_code == 200
    # The pre-change token no longer works (token_version bumped).
    assert client.get(ME, headers=headers).status_code == 401
    # Old password no longer logs in, new one does.
    assert _login(client, user).status_code == 401
    assert _login(client, user, password="Brand-New-Secret-7").status_code == 200


def test_change_password_signs_out_other_sessions(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    phone_a = _login(client, user, device=DEVICE).json()
    phone_b = _login(client, user, device={**DEVICE, "fingerprint": "install-bbbbbbbbbbbbbbbb"})
    r = client.post(
        CHANGE,
        headers={"Authorization": f"Bearer {phone_a['access_token']}"},
        json={"current_password": PASSWORD, "new_password": "Brand-New-Secret-7"},
    )
    assert r.status_code == 200
    assert r.json()["refresh_token"]  # mobile session continues with a fresh pair
    stale = phone_b.json()["refresh_token"]
    assert client.post(REFRESH, json={"refresh_token": stale}).status_code == 401
    assert (
        client.post(REFRESH, json={"refresh_token": r.json()["refresh_token"]}).status_code == 200
    )


@pytest.mark.parametrize(
    ("current", "new", "status", "detail"),
    [
        ("Wrong-Password-99", "Brand-New-Secret-7", 400, "invalid_current_password"),
        (PASSWORD, PASSWORD, 422, "password_unchanged"),
        (PASSWORD, "short", 422, {"code": "weak_password", "problems": ["too_short"]}),
    ],
)
def test_change_password_errors(
    client: TestClient, db: Session, auth: Auth, current: str, new: str, status: int, detail: Any
) -> None:
    user = f.user(db, "auditor", password=PASSWORD)
    r = client.post(
        CHANGE, headers=auth(user), json={"current_password": current, "new_password": new}
    )
    assert (r.status_code, r.json()["detail"]) == (status, detail)


def test_audit_log_never_contains_secrets(client: TestClient, db: Session) -> None:
    user = f.user(db, "driver", password=PASSWORD)
    tokens = _login(client, user, device=DEVICE).json()
    client.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})
    _login(client, user, password="Wrong-Password-99", device=DEVICE)
    dump = " ".join(
        f"{a.before} {a.after} {a.reason} {a.entity_id}" for a in db.scalars(select(AuditLog))
    )
    assert PASSWORD not in dump
    assert "Wrong-Password-99" not in dump
    assert tokens["refresh_token"] not in dump
    assert tokens["access_token"] not in dump
    assert "$argon2" not in dump
