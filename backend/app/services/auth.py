"""Authentication use cases: login, token refresh/rotation, logout, password changes.

Functions raise AuthError with a stable machine-readable code; the API layer maps it to
an HTTP status. Callers commit the session.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    needs_rehash,
    new_refresh_token,
    password_problems,
    verify_password,
)
from app.models import Device, RefreshToken, User
from app.models.identity import Role, UserStatus
from app.services import audit

logger = logging.getLogger("fueltrack.auth")


class AuthError(Exception):
    def __init__(self, code: str, status_code: int = 401, details: list[str] | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.details = details or []


@dataclass(frozen=True)
class DeviceInfo:
    fingerprint: str
    platform: str
    app_version: str | None


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_token_id: uuid.UUID
    refresh_expires_at: datetime
    user: User


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- login


def login(
    db: Session,
    *,
    employee_no: str,
    password: str,
    device: DeviceInfo | None,
    ip: str | None,
) -> TokenPair:
    employee_no = employee_no.strip().upper()
    # Row lock: concurrent wrong guesses must not lose failed_logins increments.
    user = db.scalars(select(User).where(User.employee_no == employee_no).with_for_update()).first()

    if user is None:
        verify_password(password, None)  # same cost as a real check (no user enumeration)
        audit.record(
            db,
            action="auth.login_failed",
            entity="auth",
            entity_id=employee_no[:64],
            reason="unknown_user",
            ip=ip,
        )
        raise AuthError("invalid_credentials")

    now = _now()
    if user.locked_until is not None and user.locked_until > now:
        verify_password(password, None)
        audit.record(
            db,
            action="auth.login_failed",
            entity="user",
            entity_id=user.id,
            reason="temporarily_locked",
            ip=ip,
        )
        raise AuthError("account_locked", 423)

    if not verify_password(password, user.password_hash):
        user.failed_logins += 1
        reason = "wrong_password" if user.password_hash else "no_password_set"
        if user.failed_logins >= get_settings().max_failed_logins:
            user.locked_until = now + timedelta(minutes=get_settings().lockout_minutes)
            user.failed_logins = 0
            audit.record(
                db,
                action="auth.lockout",
                entity="user",
                entity_id=user.id,
                after={"locked_until": user.locked_until.isoformat()},
                ip=ip,
            )
            logger.warning("account temporarily locked", extra={"user_id": str(user.id)})
        audit.record(
            db, action="auth.login_failed", entity="user", entity_id=user.id, reason=reason, ip=ip
        )
        raise AuthError("invalid_credentials")

    # Password is correct from here on, so revealing the account state is safe.
    if user.status == UserStatus.LOCKED:
        audit.record(
            db, action="auth.login_failed", entity="user", entity_id=user.id, reason="locked", ip=ip
        )
        raise AuthError("account_locked", 423)
    if user.status != UserStatus.ACTIVE:
        audit.record(
            db,
            action="auth.login_failed",
            entity="user",
            entity_id=user.id,
            reason="inactive",
            ip=ip,
        )
        raise AuthError("account_inactive", 403)
    if user.role == Role.DRIVER and device is None:
        # Drivers are bound to a registered phone (device binding, ARCHITECTURE §7).
        raise AuthError("device_required", 403)

    device_row = _register_device(db, user, device, ip) if device else None

    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    pair = issue_tokens(db, user, device_row, family_id=uuid.uuid4())
    audit.record(
        db,
        action="auth.login",
        entity="user",
        entity_id=user.id,
        actor=user,
        after={"device_id": str(device_row.id)} if device_row else None,
        ip=ip,
    )
    return pair


def _register_device(db: Session, user: User, info: DeviceInfo, ip: str | None) -> Device:
    device = db.scalars(
        select(Device).where(
            Device.user_id == user.id, Device.device_fingerprint == info.fingerprint
        )
    ).first()
    now = _now()
    if device is None:
        device = Device(
            user_id=user.id,
            device_fingerprint=info.fingerprint,
            platform=info.platform,
            app_version=info.app_version,
            registered_at=now,
        )
        db.add(device)
        db.flush()
        audit.record(
            db,
            action="device.register",
            entity="device",
            entity_id=device.id,
            actor=user,
            after={"user_id": str(user.id), "platform": info.platform},
            ip=ip,
        )
    elif device.revoked_at is not None:
        audit.record(
            db,
            action="auth.login_failed",
            entity="device",
            entity_id=device.id,
            reason="device_revoked",
            ip=ip,
        )
        raise AuthError("device_revoked", 403)
    device.platform = info.platform
    device.app_version = info.app_version
    device.last_seen_at = now
    return device


# --------------------------------------------------------------------------- tokens


def issue_tokens(
    db: Session, user: User, device: Device | None, *, family_id: uuid.UUID
) -> TokenPair:
    settings = get_settings()
    days = settings.refresh_token_days_mobile if device else settings.refresh_token_days_web
    raw = new_refresh_token()
    expires_at = _now() + timedelta(days=days)
    row = RefreshToken(
        user_id=user.id,
        device_id=device.id if device else None,
        family_id=family_id,
        token_hash=hash_refresh_token(raw),
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    access, lifetime = create_access_token(
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
        device_id=device.id if device else None,
    )
    return TokenPair(
        access_token=access,
        expires_in=lifetime,
        refresh_token=raw,
        refresh_token_id=row.id,
        refresh_expires_at=expires_at,
        user=user,
    )


def refresh(db: Session, *, refresh_token: str, ip: str | None) -> TokenPair:
    token = db.scalars(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    ).first()
    if token is None:
        raise AuthError("invalid_refresh_token")

    now = _now()
    if token.revoked_at is not None:
        if token.replaced_by is not None:
            # A rotated token came back: someone holds a copy. Kill the whole session.
            revoked = revoke_family(db, token.family_id)
            audit.record(
                db,
                action="auth.refresh_reuse",
                entity="user",
                entity_id=token.user_id,
                after={"family_id": str(token.family_id), "revoked_tokens": revoked},
                ip=ip,
            )
            logger.warning(
                "refresh token reuse detected; session revoked",
                extra={"user_id": str(token.user_id), "family_id": str(token.family_id)},
            )
        raise AuthError("invalid_refresh_token")
    if token.expires_at <= now:
        raise AuthError("invalid_refresh_token")

    user = db.get(User, token.user_id)
    device = db.get(Device, token.device_id) if token.device_id else None
    if (
        user is None
        or user.status != UserStatus.ACTIVE
        or (user.locked_until is not None and user.locked_until > now)
        or (device is not None and device.revoked_at is not None)
    ):
        revoke_family(db, token.family_id)
        raise AuthError("invalid_refresh_token")

    pair = issue_tokens(db, user, device, family_id=token.family_id)
    token.revoked_at = now
    token.replaced_by = pair.refresh_token_id
    if device is not None:
        device.last_seen_at = now
    return pair


def revoke_family(db: Session, family_id: uuid.UUID) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    return int(getattr(result, "rowcount", 0) or 0)


def revoke_user_sessions(db: Session, user: User) -> None:
    """Sign the user out everywhere: refresh tokens revoked, access tokens invalidated."""
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    user.token_version += 1


def logout(db: Session, *, refresh_token: str, ip: str | None) -> None:
    token = db.scalars(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
    ).first()
    if token is None:
        return  # idempotent: unknown or already-cleared token
    revoke_family(db, token.family_id)
    audit.record(db, action="auth.logout", entity="user", entity_id=token.user_id, ip=ip)


# --------------------------------------------------------------------------- passwords


def check_password_policy(password: str, employee_no: str) -> None:
    problems = password_problems(password, employee_no=employee_no)
    if problems:
        raise AuthError("weak_password", 422, problems)


def change_password(
    db: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
    device_id: uuid.UUID | None,
    ip: str | None,
) -> TokenPair:
    """User changes their own password. All other sessions are signed out."""
    if not verify_password(current_password, user.password_hash):
        audit.record(
            db,
            action="auth.password_change_failed",
            entity="user",
            entity_id=user.id,
            actor=user,
            ip=ip,
        )
        raise AuthError("invalid_current_password", 400)
    if current_password == new_password:
        raise AuthError("password_unchanged", 422)
    check_password_policy(new_password, user.employee_no)

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = _now()
    revoke_user_sessions(db, user)
    audit.record(
        db, action="auth.password_change", entity="user", entity_id=user.id, actor=user, ip=ip
    )
    device = db.get(Device, device_id) if device_id else None
    return issue_tokens(db, user, device, family_id=uuid.uuid4())


def set_temporary_password(
    db: Session, *, target: User, new_password: str, actor: User, ip: str | None
) -> None:
    """Administrator sets a one-time password; the user must change it at next login."""
    check_password_policy(new_password, target.employee_no)
    target.password_hash = hash_password(new_password)
    target.must_change_password = True
    target.password_changed_at = _now()
    target.failed_logins = 0
    target.locked_until = None
    revoke_user_sessions(db, target)
    audit.record(
        db, action="user.password_reset", entity="user", entity_id=target.id, actor=actor, ip=ip
    )
