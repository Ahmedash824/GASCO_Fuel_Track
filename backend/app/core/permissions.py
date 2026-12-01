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
    # Organisation units (departments, operational areas)
    ORG_READ = "org:read"
    ORG_MANAGE = "org:manage"
    # Fleet master data: vehicles, drivers, assignments, stations, fuel prices, CSV import (Phase 3)
    FLEET_READ = "fleet:read"
    FLEET_MANAGE = "fleet:manage"


_STAFF_READ = frozenset({Permission.USERS_READ, Permission.ORG_READ, Permission.FLEET_READ})

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    # Driver endpoints (own vehicle, own transactions) arrive with the mobile flows (Phase 5).
    Role.DRIVER: frozenset(),
    Role.SUPERVISOR: _STAFF_READ,
    Role.FLEET_ADMIN: _STAFF_READ
    | {
        Permission.USERS_MANAGE,
        Permission.DEVICES_MANAGE,
        Permission.ORG_MANAGE,
        Permission.FLEET_MANAGE,
    },
    Role.MANAGER: _STAFF_READ,
    Role.AUDITOR: _STAFF_READ,
    # ARCHITECTURE.md §6: system administrators manage users and system settings but do not
    # edit business data by default, so no FLEET_MANAGE.
    Role.SYS_ADMIN: _STAFF_READ
    | {Permission.USERS_MANAGE, Permission.DEVICES_MANAGE, Permission.ORG_MANAGE},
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
