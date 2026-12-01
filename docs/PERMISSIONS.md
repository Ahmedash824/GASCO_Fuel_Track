# Permission Matrix

Source of truth: `backend/app/core/permissions.py` (role → permissions),
`backend/app/services/users.py` and `backend/app/services/fleet.py` (data scoping and
"who may change what"). `backend/tests/test_permission_matrix.py` checks **every role
against every endpoint** and fails the build if an endpoint is added without being listed.

Status: Phase 5 (2026-12-01). Later phases add rows (reports, alerts, ...).

## 1. Roles

| Role | Code | Purpose (ARCHITECTURE.md §6) |
|---|---|---|
| Driver | `driver` | Submits own fuel transactions from the mobile app only |
| Fleet supervisor | `supervisor` | Verifies transactions in their operational area |
| Fleet administrator | `fleet_admin` | Manages fleet master data and driver accounts in their department |
| Manager | `manager` | Read-only dashboards and reports for their department |
| Auditor | `auditor` | Read-only access to everything, including the audit log |
| System administrator | `sys_admin` | Users, roles, organisation structure, system settings. **No fleet data edits** (§6: "no business data edits by default") |

## 2. Permissions per role

| Permission | driver | supervisor | fleet_admin | manager | auditor | sys_admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `users:read` | | ✅ | ✅ | ✅ | ✅ | ✅ |
| `users:manage` | | | ✅ ¹ | | | ✅ |
| `devices:manage` | | | ✅ ¹ | | | ✅ |
| `org:read` (departments, areas) | | ✅ | ✅ | ✅ | ✅ | ✅ |
| `org:manage` (departments, areas) | | | ✅ | | | ✅ |
| `fleet:read` (vehicles, drivers, assignments, stations, prices) | | ✅ | ✅ | ✅ | ✅ | ✅ |
| `fleet:manage` (same + CSV import) | | | ✅ ² | | | |
| `tx:read` (fuel transactions, photos) | ✅ ³ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `tx:submit` (record a fill, add photos) | ✅ ⁴ | ✅ | ✅ | | | |
| `tx:verify` (verify / correct / reject) | | ✅ ⁵ | ✅ ⁵ | | | |
| `rules:manage` (validation thresholds) | | | ✅ | | | |

¹ Driver accounts in their own department only.
² Vehicles, drivers and assignments in their own department only; stations and fuel prices are global.

³ Drivers see only the transactions they submitted.
⁴ Drivers only for a vehicle they were assigned to at the fueling time.
⁵ Never a record they submitted themselves (separation of duties).
System administrators read transactions but neither submit nor verify them (no business data edits).

## 3. Data scoping

| Role | Users and drivers | Vehicles |
|---|---|---|
| sys_admin, auditor | All | All |
| fleet_admin, manager | Own department | Own department |
| supervisor | Own operational area | Own operational area |
| driver | Nobody (only `/auth/me`) | — (Phase 5) |

Transactions follow the vehicle scope for staff; drivers see their own submissions.

- Staff without the required department/area see **nobody / nothing** (fail closed).
- Out-of-scope records are answered with **404**, not 403, so their existence is not revealed.

## 4. Endpoint matrix

✅ allowed · ❌ 403 · all endpoints return 401 without a valid access token unless marked *public*.

| Endpoint | driver | supervisor | fleet_admin | manager | auditor | sys_admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `GET /health` (*public*) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /auth/login`, `/auth/refresh`, `/auth/logout` (*public*) | ✅ ³ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /auth/me`, `POST /auth/change-password` ⁴ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `GET /users`, `/users/{id}`, `/users/{id}/devices` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /users`, `PATCH /users/{id}`, `POST /users/{id}/reset-password`, `/lock`, `/unlock` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `POST /devices/{id}/revoke` | ❌ | ❌ | ✅ ¹ | ❌ | ❌ | ✅ |
| `GET /departments`, `GET /areas` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /departments`, `PATCH /departments/{id}`, `POST /areas`, `PATCH /areas/{id}` | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ |
| `GET /vehicles`, `/vehicles/{id}`, `/vehicles/{id}/assignments` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /vehicles`, `PATCH /vehicles/{id}` | ❌ | ❌ | ✅ ² | ❌ | ❌ | ❌ |
| `POST /vehicles/{id}/assignments`, `POST /assignments/{id}/end` | ❌ | ❌ | ✅ ² | ❌ | ❌ | ❌ |
| `GET /drivers`, `/drivers/{id}`, `/drivers/{id}/assignments` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `PATCH /drivers/{id}` (licence) | ❌ | ❌ | ✅ ² | ❌ | ❌ | ❌ |
| `GET /stations`, `GET /fuel-prices` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /stations`, `PATCH /stations/{id}`, `POST /fuel-prices` | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| `GET /imports/{kind}/template`, `POST /imports/{kind}` | ❌ | ❌ | ✅ ² | ❌ | ❌ | ❌ |
| `GET /transactions`, `GET /transactions/{id}`, `GET /attachments/{id}/content` | ✅ ³ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `POST /transactions`, `POST /transactions/{id}/attachments` | ✅ ⁴ | ✅ | ✅ | ❌ | ❌ | ❌ |
| `POST /transactions/{id}/verify`, `/correct`, `/reject` | ❌ | ✅ ⁵ | ✅ ⁵ | ❌ | ❌ | ❌ |
| `GET /vehicles/{id}/consumption`, `GET /validation-rules` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `PATCH /validation-rules/{code}` | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| `GET /me/driver-context` (driver app) | ✅ | ❌ ⁶ | ❌ ⁶ | ❌ | ❌ | ❌ |
| `GET /app/mobile-version` (*public*) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

⁶ Staff hold `tx:submit` but get `403 drivers_only`: the context is for the driver app.

³ Drivers must send a `device` (mobile app); web sign-in by a driver is refused with `device_required`.
⁴ Also allowed while a forced password change is pending; every other endpoint answers
`403 password_change_required` until then.

## 5. Safety rails (service layer)

| Rule | Error code |
|---|---|
| No locking, deactivating or changing the role of your own account | `cannot_modify_self` |
| The last active system administrator cannot be locked, deactivated or demoted | `last_admin` |
| Your own password goes through change-password | `use_change_password` |
| Locking requires a reason (audit log) | 422 |
| Role/department/area change, deactivation, lock, password reset sign the user out everywhere | — |
| A vehicle with a responsible driver cannot be retired or moved to another department | `end_assignment_first` |
| An organisation unit with active people or vehicles cannot be deactivated | `org_unit_in_use` |
| A new fuel price must start after the current one (past periods are never rewritten) | `price_not_after_current` |
| Nobody verifies a transaction they submitted | `cannot_verify_own` |
| Actions carry the version the user saw; a stale version is refused | `version_conflict` (409) |
| Corrections and rejections require a reason; the driver's original values are kept | 422 |
| Photos cannot be added once a record is verified or rejected | `invalid_status` |

## 6. Changing this matrix

1. Edit `ROLE_PERMISSIONS` in `app/core/permissions.py` (and the service rule if scoping changes).
2. Update `MATRIX` and `test_role_permission_table_is_pinned` in `tests/test_permission_matrix.py`,
   and `PERMS` in `web/src/test-utils.tsx`.
3. Update this document. Major changes need approval (CLAUDE.md, Rule 3).
