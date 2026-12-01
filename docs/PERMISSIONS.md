# Permission Matrix

Source of truth: `backend/app/core/permissions.py` (role → permissions) and
`backend/app/services/users.py` (data scoping and "who may manage whom").
`backend/tests/test_permission_matrix.py` checks **every role against every endpoint** and
fails the build if an endpoint is added without being listed there.

Status: Phase 2 (2026-12-01). Later phases add rows (vehicles, transactions, reports, ...).

## 1. Roles

| Role | Code | Purpose (ARCHITECTURE.md §6) |
|---|---|---|
| Driver | `driver` | Submits own fuel transactions from the mobile app only |
| Fleet supervisor | `supervisor` | Verifies transactions in their operational area |
| Fleet administrator | `fleet_admin` | Manages fleet master data and driver accounts in their department |
| Manager | `manager` | Read-only dashboards and reports for their department |
| Auditor | `auditor` | Read-only access to everything, including the audit log |
| System administrator | `sys_admin` | Users, roles, system settings |

## 2. Permissions per role

| Permission | driver | supervisor | fleet_admin | manager | auditor | sys_admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `users:read` | | ✅ | ✅ | ✅ | ✅ | ✅ |
| `users:manage` | | | ✅ ¹ | | | ✅ |
| `devices:manage` | | | ✅ ¹ | | | ✅ |
| `org:read` (department/area lists) | | ✅ | ✅ | ✅ | ✅ | ✅ |

¹ Fleet administrators may manage **driver accounts in their own department only**. They cannot
create, edit or promote any other role, or move a driver to another department.

## 3. Data scoping (which users each role can see)

| Role | Sees |
|---|---|
| sys_admin, auditor | All users |
| fleet_admin, manager | Users whose `department_id` equals their own |
| supervisor | Users whose `area_id` equals their own |
| driver | Nobody (only themselves via `/auth/me`) |

- Staff without the required department/area see **nobody** (fail closed), not everybody.
- A user outside the caller's scope is answered with **404**, not 403, so its existence is not revealed.

## 4. Endpoint matrix

✅ allowed · ❌ 403 Forbidden · all endpoints return 401 without a valid access token unless marked *public*.

| Endpoint | driver | supervisor | fleet_admin | manager | auditor | sys_admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `GET /health` (*public*) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /auth/login` (*public*) | ✅ ² | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /auth/refresh` (*public*, needs refresh token) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /auth/logout` (*public*, needs refresh token) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /auth/me` ³ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /auth/change-password` ³ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /users` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /users/{id}` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /users/{id}/devices` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /users` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `PATCH /users/{id}` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `POST /users/{id}/reset-password` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `POST /users/{id}/lock` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `POST /users/{id}/unlock` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `POST /devices/{id}/revoke` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `GET /departments`, `GET /areas` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |

² Drivers must send a `device` (mobile app). Web sign-in by a driver is refused with `device_required`.
³ Also allowed while a forced password change is pending. Every other endpoint answers
`403 password_change_required` until the password has been changed.

## 5. Safety rails (enforced in the service layer)

| Rule | Error code |
|---|---|
| You cannot lock, deactivate or change the role of your own account | `cannot_modify_self` |
| The last active system administrator cannot be locked, deactivated or demoted | `last_admin` |
| Administrators reset other users' passwords; your own goes through change-password | `use_change_password` |
| Locking requires a reason (kept in the audit log) | 422 |
| Role, department or area changes, deactivation, lock and password reset sign the user out everywhere | — |

## 6. Changing this matrix

1. Edit `ROLE_PERMISSIONS` in `app/core/permissions.py` (and the service rule if scoping changes).
2. Update `MATRIX` and `test_role_permission_table_is_pinned` in `tests/test_permission_matrix.py`.
3. Update this document. Major changes need approval (CLAUDE.md, Rule 3).
