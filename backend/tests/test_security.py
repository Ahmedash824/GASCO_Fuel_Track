"""Unit tests: password hashing, password policy, access tokens, refresh tokens."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import DEV_JWT_SECRET, Settings, get_settings
from app.core.security import (
    JWT_ALGORITHM,
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    password_problems,
    verify_password,
)


def test_password_hash_is_argon2id_and_salted() -> None:
    h1, h2 = hash_password("Correct-Horse-42"), hash_password("Correct-Horse-42")
    assert h1.startswith("$argon2id$")
    assert h1 != h2  # random salt
    assert verify_password("Correct-Horse-42", h1)
    assert not verify_password("correct-horse-42", h1)


def test_verify_handles_missing_or_garbage_hash() -> None:
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-hash")


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("short", "too_short"),
        ("x" * 129, "too_long"),
        ("password1234", "too_common"),
        ("aaaaaaaaaaaaaaa", "too_common"),
        ("my-E-1234-password", "contains_employee_no"),
    ],
)
def test_password_policy_rejects(password: str, problem: str) -> None:
    assert problem in password_problems(password, employee_no="E-1234")


@pytest.mark.parametrize(
    "password",
    ["Correct-Horse-42", "a long passphrase with spaces", "كلمة مرور عربية طويلة"],
)
def test_password_policy_accepts_passphrases_and_arabic(password: str) -> None:
    assert password_problems(password, employee_no="E-1234") == []


def _payload(**overrides: object) -> dict[str, object]:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "role": "driver",
        "ver": 0,
        "typ": "access",
        "iss": "fueltrack",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(overrides)
    return payload


def _token(**overrides: object) -> str:
    return jwt.encode(_payload(**overrides), get_settings().jwt_secret, algorithm=JWT_ALGORITHM)


def test_access_token_round_trip() -> None:
    uid, dev = uuid.uuid4(), uuid.uuid4()
    token, lifetime = create_access_token(
        user_id=uid, role="supervisor", token_version=3, device_id=dev
    )
    claims = decode_access_token(token)
    assert (claims.user_id, claims.role, claims.token_version, claims.device_id) == (
        uid,
        "supervisor",
        3,
        dev,
    )
    assert lifetime == get_settings().access_token_minutes * 60


def test_expired_token_rejected() -> None:
    past = datetime.now(UTC) - timedelta(minutes=1)
    with pytest.raises(InvalidTokenError):
        decode_access_token(_token(exp=past, iat=past - timedelta(minutes=15)))


def test_tampered_token_rejected() -> None:
    token = _token()
    header, payload, sig = token.split(".")
    with pytest.raises(InvalidTokenError):
        decode_access_token(f"{header}.{payload}.{sig[::-1]}")


def test_token_signed_with_other_secret_rejected() -> None:
    forged = jwt.encode(
        _payload(role="sys_admin"), "attacker-secret-attacker-secret-0000", algorithm="HS256"
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_alg_none_rejected() -> None:
    unsigned = jwt.encode(_payload(role="sys_admin"), key=None, algorithm="none")
    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned)


@pytest.mark.parametrize(
    "payload",
    [
        _payload(typ="refresh"),
        _payload(iss="someone-else"),
        _payload(sub="not-a-uuid"),
        {k: v for k, v in _payload().items() if k != "ver"},
        {k: v for k, v in _payload().items() if k != "role"},
    ],
    ids=["wrong-type", "wrong-issuer", "bad-subject", "missing-version", "missing-role"],
)
def test_malformed_claims_rejected(payload: dict[str, object]) -> None:
    token = jwt.encode(payload, get_settings().jwt_secret, algorithm=JWT_ALGORITHM)
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_refresh_tokens_are_random_and_only_hash_stored() -> None:
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b and len(a) >= 43  # 256 bits, base64url
    assert hash_refresh_token(a) == hash_refresh_token(a)
    assert hash_refresh_token(a) != a and len(hash_refresh_token(a)) == 64


def test_empty_env_var_does_not_blank_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FUELTRACK_JWT_SECRET", "")
    assert Settings().jwt_secret == DEV_JWT_SECRET


def test_production_requires_real_jwt_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret=DEV_JWT_SECRET)
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret="too-short")
    ok = Settings(environment="production", jwt_secret="r" * 48)
    assert ok.secure_cookies is True
