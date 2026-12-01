import re
import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.identity import Role

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^\+?[0-9][0-9 -]{5,19}$")
_EMPLOYEE_NO = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,31}$")

RoleLiteral = Literal["driver", "supervisor", "fleet_admin", "manager", "auditor", "sys_admin"]


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class _UserFields(BaseModel):
    full_name_ar: str | None = Field(default=None, min_length=2, max_length=200)
    full_name_en: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    role: RoleLiteral | None = None
    department_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None

    @field_validator("full_name_ar", "full_name_en", mode="before")
    @classmethod
    def _strip_names(cls, v: str | None) -> str | None:
        return _clean_optional(v)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        v = _clean_optional(v)
        if v is None:
            return None
        if not _EMAIL.match(v):
            raise ValueError("invalid email")
        return v.lower()

    @field_validator("phone", mode="before")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        v = _clean_optional(v)
        if v is not None and not _PHONE.match(v):
            raise ValueError("invalid phone number")
        return v


class UserCreate(_UserFields):
    employee_no: str = Field(min_length=2, max_length=32)
    full_name_ar: str = Field(min_length=2, max_length=200)
    role: RoleLiteral
    initial_password: str = Field(min_length=1, max_length=256)

    @field_validator("employee_no", mode="before")
    @classmethod
    def _employee_no(cls, v: str) -> str:
        v = str(v).strip().upper()
        if not _EMPLOYEE_NO.match(v):
            raise ValueError("letters, digits and '-' only")
        return v


class UserUpdate(_UserFields):
    """Partial update: only fields present in the request are changed."""

    status: Literal["active", "inactive"] | None = None

    @model_validator(mode="after")
    def _no_null_required(self) -> Self:
        for name in ("full_name_ar", "role", "status"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=1, max_length=256)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_no: str
    full_name_ar: str
    full_name_en: str | None
    email: str | None
    phone: str | None
    role: Role
    department_id: uuid.UUID | None
    area_id: uuid.UUID | None
    status: str
    locked_until: datetime | None
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime


class UserPage(BaseModel):
    items: list[UserOut]
    total: int


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    platform: str
    app_version: str | None
    registered_at: datetime
    last_seen_at: datetime | None
    revoked_at: datetime | None


class OrgUnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name_ar: str
    name_en: str
