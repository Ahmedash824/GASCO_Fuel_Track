# GASCO FuelTrack — Database Schema

Status: **Phase 1: migration `0001_initial_schema` implemented and tested** (tables marked *(Phase N)* below are still proposals). PostgreSQL 16.

Source of truth: `backend/app/models/` + `backend/migrations/versions/`. The test `test_models_match_migrations` fails if they drift apart.

## Conventions

- Primary keys: `uuid` (generated server-side; mobile-created transactions carry a separate `client_uuid`).
- All tables have `created_at`, `updated_at` (`timestamptz`, UTC). `updated_at` is set by a DB trigger (`set_updated_at`). Editable transactional rows have `version int` for optimistic locking.
- Enumerations are `text` + `CHECK (... IN (...))`, not native PG enums (easier to change in migrations).
- Every constraint has a deterministic name (`ck_<table>_<rule>`, `uq_…`, `fk_…`, `ex_…`), so API errors can map to messages.
- Money: `numeric(12,2)` EGP. Quantity: `numeric(8,2)` in **L** (liquid fuels) or **m³** (CNG). Unit price: `numeric(8,3)` EGP per unit. Odometer: `integer` km.
- Soft-delete only for master data (`status = 'inactive'`); transactions are never deleted (reject instead).
- `external_ref text` on master tables for future ERP/HR mapping.
- Every write is mirrored to `audit_log`.

## Entity overview

```
departments ─┬─< users >── roles (enum)
             │      │
             │      └─1:1─ driver_profiles
             └─< vehicles ─< vehicle_assignments >─ driver_profiles
operational_areas ─< vehicles
vehicles ─< fuel_transactions >─ driver_profiles
fuel_transactions ─< attachments ─1:n─ ocr_results
fuel_transactions ─< consumption_segments (computed, full-to-full)
fuel_transactions ─< alerts >─ anomaly_rules
fuel_prices (by fuel_type, effective dates)
stations
audit_log, refresh_tokens, devices, jobs (queue)
```

## Tables

### Organisation

**departments**: `id`, `code` (unique), `name_ar`, `name_en`, `parent_id` → departments (nullable), `cost_center`, `status`, `external_ref`.

**operational_areas**: `id`, `code` (unique), `name_ar`, `name_en`, `status`.

### Identity

**users**: `id`, `employee_no` (unique), `full_name_ar`, `full_name_en`, `email` (unique, nullable), `phone`, `password_hash` (nullable = no password set yet; cannot log in), `role` (enum: driver, supervisor, fleet_admin, manager, auditor, sys_admin), `department_id`, `area_id` (nullable; scope for supervisors), `status` (active/locked/inactive; `locked` = administrator lock), `failed_logins`, `locked_until` (temporary lockout after repeated failures), `token_version` (embedded in access tokens; incremented to invalidate them), `password_changed_at`, `last_login_at`, `must_change_password`, `external_ref`. *(Phase 2: `locked_until`, `token_version`, `password_changed_at`.)*

**driver_profiles**: `id`, `user_id` (unique) → users, `license_no` (unique, Phase 3), `license_expiry`, `status`.

**devices**: `id`, `user_id`, `device_fingerprint` (random per-install ID from the app, not a hardware ID; unique per user), `platform`, `app_version`, `registered_at`, `last_seen_at`, `revoked_at`. *(Phase 2: `last_seen_at`, unique (`user_id`, `device_fingerprint`).)*

**refresh_tokens**: `id`, `user_id`, `device_id` (null = web session), `family_id` (one per login; re-use of a rotated token revokes the family), `token_hash` (SHA-256; the token itself is never stored), `expires_at`, `revoked_at`, `replaced_by`. *(Phase 2: `family_id`.)*

Migrations: `0001_initial_schema` (Phase 1), `0002_auth` (Phase 2), `0003_fleet_master_data` (Phase 3: unique `stations.name`, unique `driver_profiles.license_no`, canonical plates), `0004` (Phase 4: `validation_rules` with 17 seeded rules, `consumption_segments`).

### Fleet

**vehicles**: `id`, `plate_no` (unique; canonical form from `app/core/plates.py`, e.g. `ا ب ج 1234`, so variant spellings collide), `fleet_no` (unique), `make`, `model`, `model_year`, `fuel_type` (enum: gasoline_80, gasoline_92, gasoline_95, diesel, cng), `secondary_fuel_type` (nullable; bi-fuel vehicles, must differ from `fuel_type`), `tank_capacity_l` (0–2000; **required unless the vehicle is CNG-only**), `cng_capacity_m3` (nullable), `baseline_l_per_100km` (nullable; manufacturer/fleet expectation), `department_id`, `area_id`, `initial_odometer_km`, `status` (active/maintenance/inactive), `external_ref`.

**vehicle_assignments**: `id`, `vehicle_id`, `driver_id`, `assigned_from`, `assigned_to` (nullable = current), `assigned_by`, `note`.
- `ex_vehicle_assignments_no_overlap`: **one responsible driver per vehicle at any instant** (`btree_gist`, `vehicle_id =` + `tstzrange(from, coalesce(to,'infinity'), '[)') &&`). A new period may start exactly when the previous one ends.
- `assigned_to > assigned_from` when set.
- Transactions keep the driver *at the time*, so reassignment never rewrites history.

**stations**: `id`, `name` (unique, Phase 3), `brand`, `area_id` (nullable), `address`, `status`. Drivers can submit free-text station names; admins can map them to a station.

**fuel_prices**: `id`, `fuel_type`, `unit_price` (EGP per L, or per m³ for CNG), `effective_from`, `effective_to` (nullable, exclusive), `source_note`. `ex_fuel_prices_no_overlap` prevents overlapping periods per fuel type. Egyptian official prices change on government decision, so the price on the fueling date is used for validation.

### Transactions

**fuel_transactions**
| Column | Notes |
|---|---|
| `id` | uuid |
| `client_uuid` | unique; idempotency key from the mobile app |
| `vehicle_id`, `driver_id`, `submitted_by` | FK |
| `source` | mobile / web_manual / import |
| `fueled_at` | timestamptz (from receipt or driver) |
| `submitted_at`, `received_at` | device time vs server time (detects late or backdated entries) |
| `odometer_km` | int, > 0 |
| `fueled_local_date` | **generated**: `(fueled_at AT TIME ZONE 'Africa/Cairo')::date` (DST-correct) |
| `quantity`, `unit` | quantity > 0; unit `L` for liquid fuels, `m3` for CNG (`ck_…_unit_matches_fuel_type`) |
| `unit_price`, `total_amount` | nullable (receipt may lack them); `total_amount ≈ quantity × unit_price` checked in validation (Phase 4) |
| `fuel_type` | enum |
| `fill_type` | full / partial |
| `station_id` (nullable), `station_name_raw` | |
| `receipt_no` | nullable (some receipts have none) |
| `payment_method` | fuel_card / cash / coupon / other |
| `status` | draft / submitted / needs_review / verified / rejected |
| `driver_values` | jsonb snapshot of what the driver submitted (immutable) |
| `ocr_values` | jsonb snapshot of OCR-proposed values (immutable) |
| `verified_by`, `verified_at`, `rejection_reason` | |
| `validation_flags` | jsonb list of check results at submission |
| `version` | optimistic locking |

Indexes and constraints:
- Index on `(vehicle_id, fueled_at)` and `(vehicle_id, odometer_km)`.
- `uq_fuel_transactions_station_receipt_day`: partial unique index on `(station_id, receipt_no, fueled_local_date)` where station and receipt no. are known and status ≠ rejected: hard duplicate guard (a rejected record does not block a corrected resubmission).
- Checks: rejected ⇒ `rejection_reason` required; verified ⇒ `verified_by` + `verified_at` required. Soft duplicates are handled as alerts.

**attachments**: `id`, `transaction_id`, `kind` (receipt / odometer / pump / other), `storage_key`, `mime`, `size_bytes`, `sha256` (indexed), `phash` (indexed), `width`, `height`, `captured_at`, `device_id`, `source` (camera / import), `exif` (jsonb, private).

**ocr_results** *(Phase 7)*: `id`, `attachment_id`, `engine`, `engine_version`, `status` (queued/done/failed), `raw_text`, `fields` (jsonb: value + confidence per field), `duration_ms`, `error`, `created_at`. Kept for OCR accuracy measurement.

### Analytics

**consumption_segments** *(Phase 4, as built)* (rebuilt for the vehicle whenever any of its transactions changes): `id`, `vehicle_id` (cascade), `fuel_stream` (liquid / cng), `start_tx_id`, `end_tx_id` (full → full), `start_at`, `end_at`, `start_odometer_km`, `end_odometer_km`, `distance_km`, `quantity` (sum of fills after start up to and including end), `unit` (L / m3), `cost` (NULL if any amount unknown), `per_100km`, `km_per_unit`, `cost_per_km`, `tx_count`, `driver_count`, `fully_verified`, `is_valid` (false for odometer inconsistency or bi-fuel), `issues` (jsonb codes), `computed_at`. Rejected transactions are never part of a segment.

**validation_rules** *(Phase 4)*: `code` (PK), `enabled`, `severity` (info / warning / error), `params` (jsonb thresholds), `description`, `updated_by`, timestamps. Seeded by migration 0004; see `docs/VALIDATION_AND_CONSUMPTION.md`.

**anomaly_rules** *(Phase 9)*: `code` (PK, e.g. `ODO_ROLLBACK`), `name`, `description`, `severity` (info/low/medium/high), `params` (jsonb thresholds), `enabled`, `updated_by`.

**alerts** *(Phase 9)*: `id`, `rule_code`, `vehicle_id`, `transaction_id` (nullable), `driver_id` (nullable), `severity`, `score`, `evidence` (jsonb: the numbers that triggered the alert), `status` (open / under_review / confirmed_issue / dismissed_false_positive / resolved), `assigned_to`, `resolution_note`, `resolved_by`, `resolved_at`. The `dismissed_false_positive` status is how alert precision is measured.

### Platform

**audit_log** (append-only: triggers `trg_audit_log_no_update_delete` and `trg_audit_log_no_truncate` reject UPDATE/DELETE/TRUNCATE for every role; in production the API's role `fueltrack_app` also has only SELECT/INSERT on it, see below): `id bigserial`, `at`, `actor_id`, `actor_role`, `action`, `entity`, `entity_id`, `before` jsonb, `after` jsonb, `reason`, `request_id`, `ip`.

**jobs** *(Phase 7)*: managed by the queue library.

## Data-quality scenarios handled by the schema

| Scenario | Handling |
|---|---|
| Odometer typo or rollback | Validation flag at submission; segment marked `is_valid=false`; supervisor correction is audited |
| Duplicate receipt | Idempotency key; partial unique index; SHA-256/perceptual hash match alert |
| Missing receipt number or photo | Allowed but flagged `needs_review` |
| Vehicle reassigned mid-period | `vehicle_assignments` history; transaction stores driver at the time |
| Quantity exceeds tank capacity | Validation flag (high severity) |
| Price changes | `fuel_prices` effective-dated |
| Late or backdated submission | `fueled_at` vs `received_at` gap flagged |

## Database roles (production, Phase 6)

No schema change in Phase 6 (no new migration).

| Role | Used by | Privileges |
|---|---|---|
| `POSTGRES_USER` (owner) | `migrate` service, backups, restore | Owns all objects; runs Alembic |
| `fueltrack_app` | API | CONNECT, schema USAGE (no CREATE); SELECT/INSERT/UPDATE/DELETE on all tables except: `audit_log` SELECT/INSERT only, `alembic_version` none; sequences USAGE/SELECT. No TRUNCATE, no DDL |

The role is created once when the data volume is initialised (`deploy/db/10-app-role.sh`). `scripts/grant_app_role.py` revokes and re-grants on every table after each migration, so new tables are covered and drift is removed (tested in `tests/test_grant_app_role.py`). Development and tests keep using the owner role.
