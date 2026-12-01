"""Write entries to the append-only audit_log.

Never pass secrets (passwords, tokens, hashes) in before/after.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.models import AuditLog, User

# Fields copied into before/after snapshots of a user. password_hash is deliberately absent.
USER_AUDIT_FIELDS = (
    "employee_no",
    "full_name_ar",
    "full_name_en",
    "email",
    "phone",
    "role",
    "department_id",
    "area_id",
    "status",
    "must_change_password",
)


def snapshot_value(value: Any) -> Any:
    """JSON-safe value: None/bool/int/str unchanged; datetimes ISO; UUID, Decimal -> str."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


def snapshot(obj: object, fields: tuple[str, ...]) -> dict[str, Any]:
    """JSON-safe copy of selected attributes."""
    return {field: snapshot_value(getattr(obj, field)) for field in fields}


def user_snapshot(user: User) -> dict[str, Any]:
    snap: dict[str, Any] = {}
    for field in USER_AUDIT_FIELDS:
        value = getattr(user, field)
        snap[field] = str(value) if isinstance(value, uuid.UUID) else value
    return snap


def record(
    db: Session,
    *,
    action: str,
    entity: str,
    entity_id: str | uuid.UUID,
    actor: User | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str | None = None,
    ip: str | None = None,
) -> None:
    """Add an audit row to the current transaction (the caller commits)."""
    rid = request_id_var.get()
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            actor_role=actor.role if actor else None,
            action=action[:32],
            entity=entity[:64],
            entity_id=str(entity_id)[:64],
            before=before,
            after=after,
            reason=reason,
            request_id=rid if rid and rid != "-" else None,
            ip=ip[:45] if ip else None,
        )
    )
