import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordStatus, Timestamps, UUIDPk, enum_check


class Role(StrEnum):
    DRIVER = "driver"
    SUPERVISOR = "supervisor"
    FLEET_ADMIN = "fleet_admin"
    MANAGER = "manager"
    AUDITOR = "auditor"
    SYS_ADMIN = "sys_admin"


class UserStatus(StrEnum):
    ACTIVE = "active"
    LOCKED = "locked"
    INACTIVE = "inactive"


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        enum_check("role", Role),
        enum_check("status", UserStatus),
        CheckConstraint("failed_logins >= 0", name="failed_logins_non_negative"),
        CheckConstraint("token_version >= 0", name="token_version_non_negative"),
    )

    employee_no: Mapped[str] = mapped_column(String(32), unique=True)
    full_name_ar: Mapped[str] = mapped_column(String(200))
    full_name_en: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    # NULL = no password set yet (account cannot log in until one is set). Phase 2.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32))
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT")
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("operational_areas.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(16), server_default=UserStatus.ACTIVE.value)
    failed_logins: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Temporary lockout after too many failed logins (status stays "active").
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Embedded in access tokens; bumping it invalidates every token issued before.
    token_version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    external_ref: Mapped[str | None] = mapped_column(String(100))


class DriverProfile(UUIDPk, Timestamps, Base):
    __tablename__ = "driver_profiles"
    __table_args__ = (enum_check("status", RecordStatus),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), unique=True
    )
    license_no: Mapped[str | None] = mapped_column(String(64), unique=True)
    license_expiry: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), server_default=RecordStatus.ACTIVE.value)


class Device(UUIDPk, Timestamps, Base):
    __tablename__ = "devices"
    __table_args__ = (UniqueConstraint("user_id", "device_fingerprint"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    device_fingerprint: Mapped[str] = mapped_column(String(128))
    platform: Mapped[str] = mapped_column(String(32))
    app_version: Mapped[str | None] = mapped_column(String(32))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshToken(UUIDPk, Timestamps, Base):
    """Opaque refresh token, stored only as a SHA-256 hash.

    Tokens from one login share a family_id. Rotation revokes the used token and links it
    to its successor (replaced_by). Presenting an already-rotated token means it was copied:
    the whole family is revoked.
    """

    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_family_id", "family_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("refresh_tokens.id", ondelete="SET NULL")
    )
