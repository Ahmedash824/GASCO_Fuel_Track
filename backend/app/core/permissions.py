"""Role-based access control: which role holds which permission.

This table is the single source of truth. docs/PERMISSIONS.md documents it and
tests/test_permission_matrix.py checks every role against every protected endpoint.
Later phases add permissions here (vehicles, transactions, reports, ...).
"""

from enum import StrEnum

from app.models.identity import Role


class Permission(StrEnum):
    # Users and devices (Phase 2)
    USERS_READ = "users:read"
    USERS_MANAGE = "users:manage"
    DEVICES_MANAGE = "devices:manage"
    # Reference lists used by forms (departments, areas). Full CRUD arrives in Phase 3.
    ORG_READ = "org:read"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.DRIVER: frozenset(),
    Role.SUPERVISOR: frozenset({Permission.USERS_READ, Permission.ORG_READ}),
    Role.FLEET_ADMIN: frozenset(
        {
            Permission.USERS_READ,
            Permission.USERS_MANAGE,
            Permission.DEVICES_MANAGE,
            Permission.ORG_READ,
        }
    ),
    Role.MANAGER: frozenset({Permission.USERS_READ, Permission.ORG_READ}),
    Role.AUDITOR: frozenset({Permission.USERS_READ, Permission.ORG_READ}),
    Role.SYS_ADMIN: frozenset(
        {
            Permission.USERS_READ,
            Permission.USERS_MANAGE,
            Permission.DEVICES_MANAGE,
            Permission.ORG_READ,
        }
    ),
}

# Roles a fleet admin may create or edit. Everything else needs a system administrator.
FLEET_ADMIN_MANAGEABLE_ROLES = frozenset({Role.DRIVER})


def has_permission(role: str, permission: Permission) -> bool:
    try:
        return permission in ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return False


def permissions_for(role: str) -> list[str]:
    try:
        return sorted(p.value for p in ROLE_PERMISSIONS[Role(role)])
    except ValueError:
        return []
