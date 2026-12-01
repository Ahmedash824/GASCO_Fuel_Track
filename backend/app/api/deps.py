"""Shared FastAPI dependencies: authentication and authorization.

Every route except /health and the /auth login/refresh/logout endpoints must depend on
`current_user` (directly or through `require`). tests/test_permission_matrix.py enforces
this by calling every registered route without a token.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Permission, has_permission
from app.core.security import InvalidTokenError, decode_access_token
from app.models import Device, User
from app.models.identity import UserStatus

_bearer = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    device_id: uuid.UUID | None


def _unauthorized(code: str = "not_authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=code,
        headers={"WWW-Authenticate": "Bearer"},
    )


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def authenticated(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AuthContext:
    """Valid token for an active user. Allows users who must still change their password."""
    if credentials is None:
        raise _unauthorized()
    try:
        claims = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _unauthorized("invalid_token") from None

    # The database is checked on every request so that locking a user, resetting their
    # password or changing their role takes effect immediately, not when the token expires.
    user = db.get(User, claims.user_id)
    if user is None or user.token_version != claims.token_version:
        raise _unauthorized("invalid_token")
    if user.status != UserStatus.ACTIVE or (
        user.locked_until is not None and user.locked_until > datetime.now(UTC)
    ):
        raise _unauthorized("account_unavailable")
    if claims.device_id is not None:
        device = db.get(Device, claims.device_id)
        if device is None or device.revoked_at is not None or device.user_id != user.id:
            raise _unauthorized("device_revoked")
    return AuthContext(user=user, device_id=claims.device_id)


def current_context(ctx: AuthContext = Depends(authenticated)) -> AuthContext:
    """Like `authenticated`, but blocks users with a pending forced password change."""
    if ctx.user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="password_change_required")
    return ctx


def current_user(ctx: AuthContext = Depends(current_context)) -> User:
    return ctx.user


def require(permission: Permission) -> Callable[..., User]:
    """Dependency factory: the current user must hold `permission`."""

    def checker(user: User = Depends(current_user)) -> User:
        if not has_permission(user.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="forbidden")
        return user

    checker.__name__ = f"require_{permission.name.lower()}"
    return checker


def require_ctx(permission: Permission) -> Callable[..., AuthContext]:
    """Like `require`, but returns the full context (user + device), e.g. for uploads."""

    def checker(ctx: AuthContext = Depends(current_context)) -> AuthContext:
        if not has_permission(ctx.user.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="forbidden")
        return ctx

    checker.__name__ = f"require_ctx_{permission.name.lower()}"
    return checker
