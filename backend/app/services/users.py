"""User management rules: data scoping, who may manage whom, and safe state changes.

Scoping (who can see which users):
  sys_admin, auditor        -> everyone
  fleet_admin, manager      -> users in their own department
  supervisor                -> users in their own operational area
  driver                    -> nobody (drivers only see themselves via /auth/me)

Managing (create / edit / reset password / lock / revoke devices):
  sys_admin   -> any user (with self-protection and last-admin protection)
  fleet_admin -> driver accounts in their own department only
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, false, func, select, true, update
from sqlalchemy.orm import Session

from app.core.permissions import FLEET_ADMIN_MANAGEABLE_ROLES
from app.core.security import hash_password
from app.models import Department, Device, DriverProfile, OperationalArea, RefreshToken, User
from app.models.base import RecordStatus
from app.models.identity import Role, UserStatus
from app.services import audit
from app.services.auth import (
    AuthError,
    check_password_policy,
    revoke_user_sessions,
    set_temporary_password,
)


class UserRuleError(Exception):
    def __init__(self, code: str, status_code: int = 422):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


# Roles whose accounts need an organisational unit for scoping to work.
_DEPARTMENT_REQUIRED = {Role.DRIVER, Role.FLEET_ADMIN, Role.MANAGER}
_AREA_REQUIRED = {Role.SUPERVISOR}


def visible_users_clause(actor: User) -> ColumnElement[bool]:
    role = Role(actor.role)
    if role in (Role.SYS_ADMIN, Role.AUDITOR):
        return true()
    if role in (Role.FLEET_ADMIN, Role.MANAGER):
        if actor.department_id is None:
            return false()
        return User.department_id == actor.department_id
    if role == Role.SUPERVISOR:
        if actor.area_id is None:
            return false()
        return User.area_id == actor.area_id
    return false()


def get_visible_user(db: Session, actor: User, user_id: uuid.UUID) -> User:
    """Fetch a user the actor may see. Out-of-scope users look like missing ones (404)."""
    user = db.scalars(select(User).where(User.id == user_id, visible_users_clause(actor))).first()
    if user is None:
        raise UserRuleError("user_not_found", 404)
    return user


def can_manage(actor: User, role: str, department_id: uuid.UUID | None) -> bool:
    if actor.role == Role.SYS_ADMIN:
        return True
    if actor.role == Role.FLEET_ADMIN:
        return (
            Role(role) in FLEET_ADMIN_MANAGEABLE_ROLES
            and actor.department_id is not None
            and department_id == actor.department_id
        )
    return False


def _require_manage(actor: User, role: str, department_id: uuid.UUID | None) -> None:
    if not can_manage(actor, role, department_id):
        raise UserRuleError("forbidden", 403)


def _validate_org(
    db: Session, role: str, department_id: uuid.UUID | None, area_id: uuid.UUID | None
) -> None:
    if Role(role) in _DEPARTMENT_REQUIRED and department_id is None:
        raise UserRuleError("department_required")
    if Role(role) in _AREA_REQUIRED and area_id is None:
        raise UserRuleError("area_required")
    if department_id is not None:
        dept = db.get(Department, department_id)
        if dept is None or dept.status != RecordStatus.ACTIVE:
            raise UserRuleError("unknown_department")
    if area_id is not None:
        area = db.get(OperationalArea, area_id)
        if area is None or area.status != RecordStatus.ACTIVE:
            raise UserRuleError("unknown_area")


def _check_unique(
    db: Session, *, employee_no: str | None, email: str | None, exclude: uuid.UUID | None
) -> None:
    if employee_no is not None:
        q = select(User.id).where(User.employee_no == employee_no)
        if exclude:
            q = q.where(User.id != exclude)
        if db.scalars(q).first():
            raise UserRuleError("employee_no_taken", 409)
    if email is not None:
        q = select(User.id).where(func.lower(User.email) == email.lower())
        if exclude:
            q = q.where(User.id != exclude)
        if db.scalars(q).first():
            raise UserRuleError("email_taken", 409)


def _other_active_admins(db: Session, user: User) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == Role.SYS_ADMIN,
                User.status == UserStatus.ACTIVE,
                User.id != user.id,
            )
        )
        or 0
    )


def _guard_admin_loss(db: Session, actor: User, target: User, *, losing_access: bool) -> None:
    """No self-lockout, and never remove the last active system administrator."""
    if not losing_access:
        return
    if target.id == actor.id:
        raise UserRuleError("cannot_modify_self")
    if target.role == Role.SYS_ADMIN and _other_active_admins(db, target) == 0:
        raise UserRuleError("last_admin")


# --------------------------------------------------------------------------- use cases


def create_user(
    db: Session,
    *,
    actor: User,
    data: dict[str, Any],
    initial_password: str | None,
    ip: str | None,
) -> User:
    """Create an account. Without `initial_password` (CSV import) the account cannot sign
    in until an administrator issues a one-time password with reset-password, so no
    password list is ever produced."""
    _require_manage(actor, data["role"], data.get("department_id"))
    _validate_org(db, data["role"], data.get("department_id"), data.get("area_id"))
    _check_unique(db, employee_no=data["employee_no"], email=data.get("email"), exclude=None)
    if initial_password is not None:
        try:
            check_password_policy(initial_password, data["employee_no"])
        except AuthError as exc:
            raise UserRuleError(exc.code) from exc

    user = User(
        **data,
        status=UserStatus.ACTIVE,
        must_change_password=True,  # the initial password is a one-time password
        password_hash=hash_password(initial_password) if initial_password else None,
        password_changed_at=datetime.now(UTC) if initial_password else None,
    )
    db.add(user)
    db.flush()
    if user.role == Role.DRIVER:
        db.add(DriverProfile(user_id=user.id))
    db.flush()
    db.refresh(user)
    audit.record(
        db,
        action="user.create",
        entity="user",
        entity_id=user.id,
        actor=actor,
        after=audit.user_snapshot(user),
        ip=ip,
    )
    return user


def update_user(
    db: Session, *, actor: User, target: User, changes: dict[str, Any], ip: str | None
) -> User:
    before = audit.user_snapshot(target)
    # Clients may send unchanged values (a form posts every field): keep only real changes.
    changes = {k: v for k, v in changes.items() if getattr(target, k) != v}
    new_role = changes.get("role", target.role)
    new_dept = changes.get("department_id", target.department_id)
    new_area = changes.get("area_id", target.area_id)
    new_status = changes.get("status", target.status)

    # Must be allowed to manage the account both as it is now and as it will become.
    _require_manage(actor, target.role, target.department_id)
    _require_manage(actor, new_role, new_dept)
    if target.id == actor.id and new_role != target.role:
        raise UserRuleError("cannot_modify_self")
    _guard_admin_loss(
        db,
        actor,
        target,
        losing_access=(new_status != UserStatus.ACTIVE)
        or (target.role == Role.SYS_ADMIN and new_role != Role.SYS_ADMIN),
    )
    if new_status == UserStatus.LOCKED and target.status != UserStatus.LOCKED:
        raise UserRuleError("use_lock_endpoint")
    _validate_org(db, new_role, new_dept, new_area)
    _check_unique(db, employee_no=None, email=changes.get("email"), exclude=target.id)

    for key, value in changes.items():
        setattr(target, key, value)

    # Role or scope changes alter what the user's existing tokens grant; deactivation ends them.
    if new_status != UserStatus.ACTIVE or {"role", "department_id", "area_id"} & changes.keys():
        revoke_user_sessions(db, target)
    if (
        new_role == Role.DRIVER
        and db.scalars(select(DriverProfile.id).where(DriverProfile.user_id == target.id)).first()
        is None
    ):
        db.add(DriverProfile(user_id=target.id))
    db.flush()

    after = audit.user_snapshot(target)
    if after != before:
        audit.record(
            db,
            action="user.update",
            entity="user",
            entity_id=target.id,
            actor=actor,
            before=before,
            after=after,
            ip=ip,
        )
    return target


def reset_password(
    db: Session, *, actor: User, target: User, new_password: str, ip: str | None
) -> None:
    _require_manage(actor, target.role, target.department_id)
    if target.id == actor.id:
        raise UserRuleError("use_change_password")
    try:
        set_temporary_password(db, target=target, new_password=new_password, actor=actor, ip=ip)
    except AuthError as exc:
        raise UserRuleError(exc.code) from exc


def lock_user(db: Session, *, actor: User, target: User, reason: str, ip: str | None) -> None:
    _require_manage(actor, target.role, target.department_id)
    _guard_admin_loss(db, actor, target, losing_access=True)
    if target.status == UserStatus.INACTIVE:
        raise UserRuleError("user_inactive")
    target.status = UserStatus.LOCKED
    revoke_user_sessions(db, target)
    audit.record(
        db,
        action="user.lock",
        entity="user",
        entity_id=target.id,
        actor=actor,
        reason=reason,
        ip=ip,
    )


def unlock_user(db: Session, *, actor: User, target: User, ip: str | None) -> None:
    """Clears an admin lock and any temporary lockout from failed logins."""
    _require_manage(actor, target.role, target.department_id)
    if target.status == UserStatus.INACTIVE:
        raise UserRuleError("user_inactive")
    target.status = UserStatus.ACTIVE
    target.failed_logins = 0
    target.locked_until = None
    audit.record(db, action="user.unlock", entity="user", entity_id=target.id, actor=actor, ip=ip)


def revoke_device(
    db: Session, *, actor: User, device_id: uuid.UUID, reason: str, ip: str | None
) -> Device:
    device = db.get(Device, device_id)
    owner = db.get(User, device.user_id) if device else None
    if device is None or owner is None:
        raise UserRuleError("device_not_found", 404)
    # Visibility first (404), then management right (403).
    get_visible_user(db, actor, owner.id)
    _require_manage(actor, owner.role, owner.department_id)
    if device.revoked_at is None:
        device.revoked_at = datetime.now(UTC)
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.device_id == device.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=device.revoked_at)
        )
        audit.record(
            db,
            action="device.revoke",
            entity="device",
            entity_id=device.id,
            actor=actor,
            reason=reason,
            ip=ip,
        )
    return device
