"""Password hashing, password policy, access tokens (JWT) and refresh tokens.

Pure functions, no database access, so they are easy to unit-test.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "fueltrack"
ACCESS_TOKEN_TYPE = "access"  # noqa: S105 - token type label, not a secret

# argon2-cffi defaults are argon2id with RFC 9106 "low memory" parameters (64 MiB, t=3).
_hasher = PasswordHasher()

# Verified against when the user does not exist, so response time does not reveal
# whether an employee number is registered.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

# Rejected regardless of length. Short list on purpose: length is the main control.
_COMMON_PASSWORDS = {
    "123456789012",
    "password1234",
    "passwordpassword",
    "qwertyuiopas",
    "gasco1234567",
    "gascogasco12",
    "fueltrack123",
    "123123123123",
    "111111111111",
    "000000000000",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-work check. A missing hash still costs one argon2 verification."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, *, employee_no: str | None = None) -> list[str]:
    """Return policy violations as stable codes (empty list = acceptable).

    Policy (OWASP ASVS 2.1): length >= configured minimum (default 12), <= 128, not a
    common password, not containing the employee number. Any characters are allowed,
    including Arabic letters and spaces, so passphrases work.
    """
    min_len = get_settings().password_min_length
    problems: list[str] = []
    if len(password) < min_len:
        problems.append("too_short")
    if len(password) > 128:
        problems.append("too_long")
    if password.strip().lower() in _COMMON_PASSWORDS or len(set(password)) < 4:
        problems.append("too_common")
    if employee_no and employee_no.lower() in password.lower():
        problems.append("contains_employee_no")
    return problems


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    role: str
    token_version: int
    device_id: uuid.UUID | None


def create_access_token(
    *, user_id: uuid.UUID, role: str, token_version: int, device_id: uuid.UUID | None
) -> tuple[str, int]:
    """Return (token, lifetime in seconds)."""
    settings = get_settings()
    lifetime = settings.access_token_minutes * 60
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": str(user_id),
        "role": role,
        "ver": token_version,
        "typ": ACCESS_TOKEN_TYPE,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(seconds=lifetime),
        "jti": uuid.uuid4().hex,
    }
    if device_id is not None:
        payload["dev"] = str(device_id)
    token = jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    return token, lifetime


class InvalidTokenError(Exception):
    pass


def decode_access_token(token: str) -> AccessClaims:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[JWT_ALGORITHM],  # pinned: never accept "none" or another alg
            issuer=JWT_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss", "ver", "typ", "role"]},
        )
        if payload["typ"] != ACCESS_TOKEN_TYPE:
            raise InvalidTokenError("wrong token type")
        dev = payload.get("dev")
        return AccessClaims(
            user_id=uuid.UUID(payload["sub"]),
            role=str(payload["role"]),
            token_version=int(payload["ver"]),
            device_id=uuid.UUID(dev) if dev else None,
        )
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


def new_refresh_token() -> str:
    """256 bits of randomness, URL-safe. Only its hash is stored."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
