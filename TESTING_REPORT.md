# Testing Report

## Test strategy (proposed in Phase 0)

| Level | Tooling | Scope |
|---|---|---|
| Unit | pytest (backend), Vitest (web), flutter_test (mobile) | Validation rules, consumption engine, anomaly rules, parsers |
| Database | pytest + real PostgreSQL in Docker | Migrations up/down, constraints, exclusion/unique indexes |
| API / integration | pytest + HTTPX | Endpoints, permission matrix (role × endpoint), idempotency |
| End-to-end (web) | Playwright | Key flows: login, verify transaction, export report |
| Mobile device | Manual scripted tests on real low-end Android | Camera, offline queue, sync, throttled network |
| Reconciliation | Spreadsheet comparison | Consumption and KPI figures checked by hand on sample data |
| Security | Dependency scan, ASVS L2 checklist, targeted auth/IDOR/upload tests | Before pilot release (Phase 6) and final (Phase 10) |
| Acceptance | UAT scripts with drivers, supervisors, managers | Phases 6 and 10 |

Coverage target: ≥ 80% on domain logic (validation, consumption, analytics). UI coverage is pragmatic.

Mandatory scenario tests (brief §7): incorrect odometer readings, duplicate receipts, missing data, vehicle reassignment, abnormal consumption.

## Phase 0

No application code, so no automated tests. Verification performed:
- The new repository was confirmed empty except for the brief.
- The prototype's actual contents were checked by inspecting its files and the APK archive, rather than relying on the brief's description. This revealed a discrepancy: the APK is React + Capacitor, not Flutter/Firebase.

## Phase 1 (2026-11-30)

All commands were run on the development machine (Windows 11, Docker Desktop 29.9.3), inside containers.

### Backend: `docker compose run --rm api …`

| Check | Result |
|---|---|
| `ruff check .` | ✅ All checks passed |
| `ruff format --check .` | ✅ (6 files were reformatted once, then clean) |
| `mypy app` (strict) | ✅ No issues in 16 source files |
| `pytest --cov=app --cov=scripts` | ✅ **41 passed**, 0 failed; coverage **97%** |

Uncovered lines:
- `core/db.py`: the production engine/session factory, which tests replace with a test engine.
- `main.py` 44–46: the unhandled-exception branch.
- `seed_dev.py` `main()` success path: exercised manually against the running stack instead.

Test inventory:
- **Health and logging (6):**
  - 200 when the DB is up, 503 when the DB is down;
  - request ID generated, echoed, and oversized values replaced;
  - OpenAPI available;
  - JSON log keeps Arabic text and extra fields.
- **Migrations (2):**
  - upgrade → downgrade to base → upgrade round-trip;
  - **models match migrations** (no schema drift).
- **Constraints (31)**, including the brief §7 scenarios:
  - incorrect readings: zero or negative odometer, quantity and price; bad enum values;
  - **duplicate receipts**: same `client_uuid`; same station + receipt + local day rejected; another day allowed; a rejected record does not block a corrected resubmission;
  - **missing data**: no receipt number or price is accepted (to be flagged in Phase 4); a liquid-fuel vehicle without tank capacity is rejected;
  - **vehicle reassignment**: two drivers at once rejected; handover keeps history; end before start rejected;
  - CNG must be in m³ and liquid fuel in L; bi-fuel rules;
  - Cairo local date correct across DST (summer UTC+3, winter UTC+2);
  - fuel price periods cannot overlap;
  - rejection needs a reason; verification needs a verifier;
  - `audit_log` UPDATE/DELETE blocked; `updated_at` trigger works.
- **Seed (2):** idempotent; refuses production.

### Web: `node:22-alpine` container

| Check | Result |
|---|---|
| `npm install` | ✅ 0 vulnerabilities reported by npm audit |
| `npm run lint` (ESLint) | ✅ no problems |
| `npm run typecheck` | ✅ no errors |
| `npm test` (Vitest) | ✅ **4 passed**: Arabic + RTL default; switch to English/LTR persists; degraded (503) shown; unreachable shown |
| `npm run build` | ✅ 115 kB JS gzipped |

### Integration (running stack)

| Check | Result |
|---|---|
| `docker compose up -d --build` | ✅ db and api healthy, migrate exited 0, web running |
| `GET :8080/api/v1/health` through nginx | ✅ 200 `{"status":"ok","database":"ok"}` with `X-Request-ID` |
| SPA index, deep-link fallback (`/vehicles/1`), `/api/docs` | ✅ 200 / 200 / 200; `<html lang="ar" dir="rtl">` |
| Security headers on `/`, `/assets/*`, `/api/*` | ❌ then ✅: first run found them missing on SPA routes (nginx `add_header` inheritance); fixed and re-verified on all routes |
| Postgres not reachable from the host on 5432 | ✅ |
| Seed loaded twice into the live DB | ✅ same counts both times (5 vehicles, 3 assignments, 5 users) |
| API logs are JSON with request ID, method, path, status, duration | ✅ |
| **Fresh-clone test**: only git-visible files copied to an empty folder; `Copy-Item .env.example .env`; `docker compose up -d --build` on port 8090 | ✅ all services healthy, health 200. Torn down afterwards (`down -v`) |

### Mobile: `ghcr.io/cirruslabs/flutter:stable` container (verified 2026-12-01)

Flutter 3.44.0, Dart 3.12.0.

| Check | Result |
|---|---|
| `flutter create --platforms=android --org com.gasco .` | ✅ Android platform generated. Existing `lib/`, `test/`, `pubspec.yaml` and `analysis_options.yaml` were not overwritten. Template leftovers removed: `test/widget_test.dart` (a counter test referencing a `MyApp` that does not exist), `.idea/`, `*.iml`; the template README was replaced |
| `dart format --set-exit-if-changed lib test` | ❌ then ✅: `lib/app.dart` had one line not in formatter style; formatted (no behavior change) |
| `flutter analyze` | ✅ No issues found |
| `flutter test` | ✅ **2 passed**: starts in Arabic with RTL; English renders LTR |
| `flutter build apk --debug` | ✅ `app-debug.apk` built (Gradle ~12 min on first run, mostly downloads) |
| APK metadata (`aapt2 dump badging`) | ✅ package `com.gasco.fueltrack_driver`, label "GASCO FuelTrack", version 0.1.0 (1), target SDK 36 |
| Git hygiene | ✅ `build/`, `.dart_tool/`, generated `app_localizations*.dart`, `local.properties` are ignored; `pubspec.lock` is tracked (app, not library) |

Backend checks re-run on 2026-12-01: still ✅ (41 passed, 97%, lint/format/mypy clean).

### Not verified

| Item | Reason | Next step |
|---|---|---|
| App run on a real Android device or emulator | No device or emulator attached to this machine | Phase 5 (scripted tests on low-end Android) |
| GitHub Actions CI (now including a `mobile` job) | The repo has no remote, so the workflow has never run | Runs on the first push to a remote |
| pre-commit hooks | Not installed on the host | Optional |

### Known warnings
- `StarletteDeprecationWarning` from FastAPI's TestClient import (third-party, not our code). Revisit when upgrading FastAPI.

## Phase 2 (2026-12-01): Authentication, Authorization & Users

All checks run on the development machine inside containers (same images as Phase 1).

### Summary

| Suite | Result |
|---|---|
| Backend: `ruff check`, `ruff format --check`, `mypy app scripts` (strict) | ✅ clean |
| Backend: `pytest --cov=app --cov=scripts` | ✅ **226 passed**, 0 failed; coverage **95%** (Phase 1: 41 tests) |
| Web: ESLint, `tsc`, Vitest | ✅ **25 passed** (Phase 1: 4) |
| Web: production build | ✅ JS 678 kB / **208 kB gzipped** (Phase 1: 115 kB gzipped; see Known issues) |
| Mobile: `dart format`, `flutter analyze`, `flutter test` | ✅ no issues; **18 passed** (Phase 1: 2) |
| Mobile: `flutter build apk --debug` | ✅ built |

### Backend tests added

- **`test_security.py` (22, unit):**
  - argon2id hash format and salt;
  - garbage or missing hash;
  - password policy (too short, too long, common, contains employee number; passphrases and Arabic accepted);
  - JWT round trip;
  - JWT rejection: expired, tampered, foreign secret, `alg=none`, wrong type, issuer or subject, missing claims;
  - refresh tokens random and stored hashed;
  - production refuses the dev JWT secret.
- **`test_auth_api.py` (36):**
  - Web login: httpOnly, SameSite=Strict, path-scoped cookie; no refresh token in body; `no-store`.
  - Mobile login: refresh token in body; device registered once.
  - Drivers without a device rejected.
  - Unknown user and wrong password give identical responses.
  - **Brute-force lockout:** 5 failures → 423 even with the correct password; works again after expiry; counter reset.
  - Admin-locked and inactive accounts rejected.
  - Revoked device cannot sign in, and its live token dies.
  - Refresh rotation.
  - **Refresh-token reuse:** replaying a rotated token revokes the whole session, while other phones' sessions survive.
  - Cookie refresh; failed refresh clears the cookie.
  - Expired token rejected; refresh fails after a lock.
  - Logout revokes and is idempotent.
  - Locking takes effect on a live access token.
  - **Forced password change** blocks every other endpoint; afterwards old tokens and the old password stop working.
  - Changing the password signs out other phones.
  - Change-password error cases.
  - **Audit log never contains passwords, tokens or hashes.**
- **`test_users_api.py` (29):**
  - Create: normalisation, audit, driver profile, no secrets in the response.
  - Created user is forced to change password.
  - Rule violations: weak password, missing department or area, unknown department.
  - Input validation; duplicate employee number and email (case-insensitive).
  - **Fleet admin limited to drivers in own department:** cannot create or promote other roles, move a driver to another department, or touch colleagues; drivers in other departments are invisible.
  - **Scoping per role,** with unscoped staff failing closed.
  - Search, filters, pagination.
  - Before/after audit on edit.
  - Role change and deactivation invalidate tokens; **unchanged fields do not**.
  - Self-protection; **last-admin protection**.
  - Lock (reason required) and unlock.
  - Admin reset forces a change and ends sessions.
  - Device list and revoke (refresh tokens die; other department → 404).
- **`test_permission_matrix.py` (93):**
  - Every route is in the matrix.
  - **Every non-public route returns 401 without a token** (13 routes).
  - **6 roles × 13 endpoints = 78 access checks.**
  - The role-permission table is pinned.
- **`test_create_admin.py` (4):** first admin created and can sign in; refused if an admin exists, if the password is weak, or if the employee number is taken.
- **`test_migrations.py`:** **new check that constraint names in the database match the models.**

### Proving the tests catch regressions (mutation checks)

Each protection was broken on purpose in a throw-away copy of the code (host files untouched) and the suites were run:

| Deliberate break | Result |
|---|---|
| Supervisors granted `users:manage` | ❌ then ✅: **not caught at first.** The service layer still blocked it (defence in depth), so HTTP behaviour was unchanged. Added `test_role_permission_table_is_pinned`; now 1 failure |
| Refresh-token reuse detection removed | 1 failure (caught) |
| Lockout removed | 1 failure (caught) |
| `token_version` check removed | 3 failures (caught) |
| `/departments` route left without authentication | 4 failures (caught) |
| Migration constraint named with the convention prefix twice | 2 failures (caught by the new constraint-name test) |

### Integration (running stack, through nginx on :8080)

| Check | Result |
|---|---|
| `alembic upgrade head` on the dev DB | ✅ 0001 → 0002 |
| Anonymous `GET /api/v1/users` | ✅ 401 |
| Web login `DEMO-ADMIN` | ✅ 200; cookie `HttpOnly; Max-Age=604800; Path=/api/v1/auth; SameSite=strict`; `refresh_token: null` in body; `Cache-Control: no-store`; security headers present |
| Admin lists users / supervisor lists users | ✅ 8 users / only the 4 in the supervisor's area |
| Supervisor `POST /users` | ✅ 403 |
| Driver web login / mobile login | ✅ 403 `device_required` / 200 |
| Cookie refresh, logout, refresh after logout | ✅ 200, 204, 401 |
| Audit rows carry client IP and request ID | ✅ (`--proxy-headers` added to the dev API) |
| `scripts.create_admin` on a throw-away database | ✅ weak password refused (exit 1); admin created with argon2id hash + audit row; second run refused |
| Screenshots with headless Chromium | ✅ 8 screenshots in `docs/screenshots/phase2/` (demo data only) |

### Bugs found and fixed during Phase 2 verification

1. **Every user edit signed the user out everywhere.** The web form re-sends role, department and area, and the service treated "key present" as "changed". Now only real value changes count. Regression test added.
2. **Forced password change landed on the wrong page.** After saving, the guard still saw the old user state, and the redirect chain ended on the in-shell password page instead of home. Fixed in the router; covered by a web test.
3. **Migration 0002 created `ck_users_ck_users_token_version_non_negative`.** Alembic applied the naming convention to a name that already had the prefix. Autogenerate does not compare constraint names, so the drift test passed. Fixed the migration, re-migrated the dev DB, and added a constraint-name test.
4. **The Android release build had no `INTERNET` permission.** The Flutter template only adds it to the debug/profile manifests, so a release APK could not reach the API. Added to the main manifest.
5. Test harness: a `db.rollback()` inside the app (after a rejected request) also erased fixture data. Fixed in `conftest.py`, which now commits fixtures into the outer, always-rolled-back transaction before each request.
6. Route discovery in the matrix test returned nothing on FastAPI 0.165 (included routers are nested lazily). It now reads the OpenAPI spec, with an assertion that discovery found routes.

### Not verified

| Item | Reason | Next step |
|---|---|---|
| Mobile app on a real phone/emulator against the live API | No device or emulator on this machine. Mobile flows are covered by widget tests with a scripted backend | Phase 5 device tests |
| `flutter_secure_storage` on a real device | Plugin needs Android; unit tests use an in-memory store | Phase 5 |
| GitHub Actions CI | Repository still has no remote | First push |
| Cross-tab web refresh race | Two browser tabs refreshing at the same moment could trigger reuse detection and sign both out. Within one tab, refreshes are de-duplicated (tested) | Monitor in pilot; add a short grace window if seen |

## Phase 3 (2026-12-01): Fleet Master Data

### Summary

| Suite | Result |
|---|---|
| Backend: ruff, ruff format, mypy (strict) | ✅ clean |
| Backend: pytest | ✅ **446 passed** (Phase 2: 226); coverage **95%** |
| Permission matrix | ✅ **37 endpoints × 6 roles** + 33 anonymous-access checks + completeness + pinned table |
| Web: ESLint, tsc, Vitest | ✅ **43 passed** (Phase 2: 25) |
| Web: build | ✅ |
| Mobile | No changes in Phase 3 (last verified Phase 2) |

### Backend tests added
- `test_plates.py` (19): Arabic digit forms, letter variants, RTL digit-first typing, bidi marks, tatweel, presentation forms, Latin/digit-only plates, invalid plates.
- `test_fleet_api.py` (27): plate normalisation + audit; **same plate typed differently = duplicate**; vehicle validation (tank for liquid fuel, bi-fuel, ranges); CNG-only; fleet-admin department limits; scoping by role; search by any plate spelling; fuel-rule updates and audit; **assignment handover preserves history**; **overlapping back-dated assignment rejected** (DB exclusion constraint); assignment rules (inactive vehicle, locked driver, other department, future, same driver); end assignment, retire only after release; timezone-less times rejected; driver list with licence and current vehicle; licence uniqueness.
- `test_reference_api.py` (5): department codes; units in use cannot be deactivated; stations (name uniqueness ignoring case/spaces); **new fuel price closes the current one**; past periods cannot be rewritten.
- `test_imports.py` (15): **dry run + import of 20 vehicles**; **20 rows with 6 bad rows → each reported with line and column, nothing imported**; Arabic Excel (Windows-1256, semicolons, decimal comma, Arabic fuel names); Arabic-Indic digits; Excel "Unicode Text" (UTF-16, tabs); unusable files (empty, missing/unknown columns, no rows, renamed .xlsx, too large); templates; **20 drivers created without passwords** (cannot sign in); driver row problems; **full pilot load (vehicles → drivers → assignments incl. a handover in Cairo time) then edit**; out-of-order assignment rows.
- `test_permission_matrix.py`: extended to all Phase 3 endpoints.

### Mutation checks (deliberate breaks in a throw-away copy)

| Break | Caught |
|---|---|
| Fleet-admin department check removed | ✅ 2 failures |
| Handover does not close the previous period | ✅ 2 failures |
| Dry run commits | ✅ 1 failure |
| Import commits despite row errors | ✅ 1 failure |
| Plates not normalised | ✅ 9 failures |
| New fuel price does not close the current one | ✅ 1 failure |

### Integration (running stack, through nginx)

| Check | Result |
|---|---|
| Migration 0003 on the dev DB | ✅ demo plates rewritten to canonical (`DEMO 1001`); seed re-run creates no duplicates |
| Example files (`docs/templates/examples`, fake) as `DEMO-FADMIN`: vehicles, drivers, assignments | ✅ each: dry run 20 valid / 0 written, then 20 imported |
| Re-import of the same vehicles | ✅ 20 × `plate_taken`, nothing written |
| System administrator import | ✅ 403 |
| Search `ع ط ٧١٠٠`, `ع-ط 7100`, `7100` | ✅ all find `ع ط 7100` with its imported driver |
| Template download | ✅ `text/csv`, attachment, UTF-8 BOM |
| Audit | ✅ 20 `vehicle.create`, 20 `user.create`, 20 `assignment.create`, 3 `import.commit` |
| Screenshots | ✅ 7 in `docs/screenshots/phase3/` (demo data) |

### Bugs found and fixed during Phase 3
1. Migration 0003 named unique constraints like check constraints; Alembic uses explicit unique-constraint names verbatim. Caught immediately by the Phase 2 constraint-name test.
2. Vehicle search ignored the model ("Hilux" found nothing).
3. Update path raised a plain `ValueError` for invalid fuel combinations (would have been a 500); now `invalid_fuel_configuration` (422).
4. Windows-1256 decodes any bytes, so a renamed .xlsx or a UTF-16 file was reported as "unknown columns". Now UTF-16 (BOM) is supported and binary files get `unknown_encoding`.
5. Import errors showed raw validator text in English inside the Arabic UI and no column for rule errors (e.g. duplicate plate). Now plate problems have their own translated codes and rule errors name the column.
6. Web test harness permissions were still Phase 2 (`test-utils.tsx`); aligned with the backend table.

### Not verified
| Item | Reason |
|---|---|
| A real GASCO vehicle/driver list | Not provided (and must not be used without approval); fake 20-vehicle files used |
| Excel on Windows producing the files | Encodings reproduced byte-for-byte in tests (cp1256, UTF-8 BOM, UTF-16); not opened in real Excel here |
| GitHub Actions CI | No remote yet |

## Phase 4 (2026-12-01): Fuel Transactions, Validation & Consumption Engine

### Summary

| Suite | Result |
|---|---|
| Backend: ruff, format, mypy (strict) | ✅ clean |
| Backend: pytest | ✅ **592 passed** (Phase 3: 446); coverage **95%** |
| Permission matrix | ✅ **49 endpoints × 6 roles** + anonymous checks + completeness + pinned table |
| Web: ESLint, tsc, Vitest | ✅ **53 passed** (Phase 3: 43); build ✅ |
| Mobile | No changes in Phase 4 |

### Plan scenarios (Definition of Done)

| Scenario | Test | Result |
|---|---|---|
| Every validation rule (table-driven) | `test_validation_rules.py` (15 rule cases + boundaries + future-date + configuration) | ✅ |
| Partial fills | `test_partial_fills_only_count_inside_segments` | ✅ |
| Missing full fill | `test_missing_full_fill_means_no_segment_yet` | ✅ |
| Odometer correction | `test_odometer_correction_recomputes`, `test_neighbour_flags_follow_corrections` | ✅ |
| Reassignment mid-segment | `test_reassignment_mid_segment_is_reported` | ✅ |
| Rejected transaction inside a segment | `test_rejected_full_fill_merges_segments`, reference vehicle | ✅ |
| Idempotency | `test_create_is_idempotent` | ✅ |
| Concurrency (optimistic locking) | `test_optimistic_locking` | ✅ |
| Brief §7: incorrect odometer, duplicate receipts, missing data, reassignment, abnormal consumption | rules ODO_*, hard + soft duplicates, MISSING_*, DRIVER_NOT_ASSIGNED, consumption figures | ✅ |
| **Spreadsheet reconciliation** | `docs/reconciliation/consumption-sample.xlsx`, formulas evaluated independently with `pycel`: 420 km / 50 L / 11.90 · 380 / 44 / 11.58 · 700 / 80.5 / 11.50 · overall 1,500 km / 174.5 L / **11.63 L/100 km**, 2,704.75 EGP, **1.803 EGP/km**, identical to the engine (`test_reference_vehicle_matches_hand_calculation`) and to the live demo vehicle | ✅ |

### Mutation checks

| Break | Caught |
|---|---|
| Verifying own record allowed | ✅ |
| Version check removed | ✅ |
| Rejected fills counted in consumption | ✅ (2) |
| Partial fills not counted | ✅ (2) |
| Idempotency removed | ✅ |
| EXIF kept in served photo | ✅ |
| Blank photos compared for similarity | ✅ |
| Driver may submit for any vehicle | ✅ |

### Integration (running stack, through nginx)

| Check | Result |
|---|---|
| Migration 0004, 17 rules seeded; seed creates 9 fills for `DEMO 1001` via the real service | ✅ 6 verified, 2 needs review, 1 submitted; segments 11.90 / 11.58 / 11.50 as in the spreadsheet |
| Driver (phone login) submits; same `client_uuid` again | ✅ 201, then 200 with the same id |
| Photo with EXIF + GPS uploaded; served copy | ✅ served JPEG has 0 EXIF tags; original stored byte-for-byte; 401 without login |
| Supervisor verifies; stale version | ✅ verified; 409 `version_conflict` |
| Second fill with the same photo | ✅ `needs_review`, `PHOTO_REUSED` + `POSSIBLE_DUPLICATE` |
| Vehicle headline figure | ✅ 11.63 L/100 km over 1,500 km (only verified periods) |
| Screenshots | ✅ 8 in `docs/screenshots/phase4/` |

### Bugs found and fixed during Phase 4
1. **Unreviewed suspicious fills distorted the vehicle figure**: a near-duplicate 10 km after the previous fill (440 L/100 km) pushed the headline from 11.63 to 15.22. Headline figures now use verified segments only.
2. **Blank photos were "near-identical" to each other**: uniform images all hash to 0. Low-detail hashes are excluded from similarity checks (exact copies still caught by SHA-256).
3. **Manual entry crashed over plain HTTP**: `crypto.randomUUID()` is only available on HTTPS/localhost. Replaced by `newUuid()` with a `getRandomValues` fallback (tested by removing `randomUUID`).
4. **Bi-fuel rule was unsound**: "other fuel filled during the segment" does not detect driving on the other fuel. Bi-fuel segments are now always informational (decision to confirm).
5. Validation referenced a non-existent local-date attribute (caught by mypy before running).
6. Pillow deprecation (`getdata`) in the photo hash; replaced.

### Not verified
| Item | Reason |
|---|---|
| Real receipt/odometer photos from drivers' phones | Synthetic images only; real photos come with the mobile app (Phase 5) |
| Threshold values on real data | Defaults are judgement; tune during the pilot (rules page) |
| Excel opening the reconciliation workbook | Formulas evaluated with `pycel` instead |

## Phase 5 (2026-12-01): Driver Mobile App & Receipt Capture

### Summary

| Suite | Result |
|---|---|
| Backend: ruff, format, mypy (strict) | ✅ clean |
| Backend: pytest | ✅ **604 passed** (Phase 4: 592); coverage **95%**; matrix now 51 endpoints × 6 roles |
| Mobile: `dart format --set-exit-if-changed`, `flutter analyze` | ✅ no issues |
| Mobile: `flutter test` | ✅ **39 passed**, 1 skipped (live test, run separately below) (Phase 2: 18) |
| Mobile: debug APK | ✅ built (camera, SQLite, connectivity plugins compile) |
| Mobile: signed release APK (arm64) | ✅ 20.3 MB, signed with the release key (`CN=GASCO FuelTrack`, SHA-256 `404f89cd…53d3`), permissions INTERNET, CAMERA, ACCESS_NETWORK_STATE only, no cleartext |
| Web | No changes in Phase 5 |

### Mobile tests added
- `sync_test.dart` (9):
  - captured offline, then sent when the signal returns (photos kept, then deleted);
  - **a lost response never creates a duplicate**;
  - a permanent refusal is shown and can be removed;
  - validation reason kept;
  - server errors retried without blocking other fills;
  - expired token refreshed once;
  - **a shared phone never sends another driver's fills**;
  - driver context cached offline, clock skew detected;
  - backoff schedule.
- `queue_store_test.dart` (2): the real SQLite outbox (sqflite_common_ffi).
- `hints_test.dart` (9): each instant hint, tank boundary, future time, clock.
- `session_test.dart` (+3): offline sign-in from the cached profile; revoked session clears the cache; parallel calls share one refresh.
- `app_test.dart` (7): login, vehicle list, **fill form** (hints, auto total, photos required, saved to the outbox), update-required screen, offline start-up.

### Backend tests added
- `test_mobile_api.py` (5): driver context (vehicles, last odometer with fallback, ended assignments excluded, prices, server time); drivers only; public version; **retry-safe photo upload** (same file returns the existing attachment, even after verification; a different file after verification is refused).

### End-to-end against the running stack
`test/live_api_test.dart`, run in a container on the compose network (`FUELTRACK_LIVE_API=http://web`), using the app's real sync code:
1. `DEMO-D01` signs in (new device registered); the driver context is loaded.
2. "Airplane mode": a fill with two photos is captured; sync fails; the item stays queued.
3. Back online: sync sends it.
4. Server check: one record, 2 photos, correct odometer.
5. A late resend returns the same id.

✅ Passed. Database check: 1 `mobile` record, 2 attachments, 1 row for the `client_uuid`, the device registered and active.

### Mutation checks (mobile)
| Break | Caught |
|---|---|
| Sync sends other drivers' items | ✅ |
| New idempotency key on each resend | ✅ |
| Parallel token refreshes | ✅ |

### Bugs and problems found and fixed
1. **The camera plugin added microphone and storage permissions.** Storage read would allow gallery access on older Android versions, against the camera-only evidence rule. Removed in the manifest (verified in the release APK).
2. **The Gradle template default (8 GB heap + 4 GB metaspace) exhausted the 8 GB Docker VM.** It crashed the Docker engine during the release build, and a killed build's container kept running and consuming memory. Fixed by capping Gradle to 2 GB and Kotlin to 1 GB, running builds alone with `--memory=5g`, and building the release for arm64.
3. Dart SDK floor raised to 3.6 (digit separators in tests).
4. Test harness: lazily built form widgets and the app bar overlapping the photo tiles. The tests now scroll explicitly (not an app bug).

### Not verified (needs a real phone: the user's part)
Real-device and usability checks are scripted in `docs/MOBILE_DEVICE_TEST.md`:
- camera and framing guide;
- airplane mode;
- duplicate on retry;
- throttled network;
- session end;
- wrong clock;
- RTL;
- **median submission time < 90 s with 2–3 drivers**.

Not possible here: no Android device or emulator on this machine. The release APK targets 64-bit ARM only (see `docs/MOBILE_RELEASE.md`).

## Phase 6 (2026-12-01): Pilot Release 1 (Security Baseline, Deployment & Go-Live)

All production checks ran against a **local rehearsal of the production stack**: `docker-compose.prod.yml`, prod images, a self-signed certificate and the least-privilege DB role.

### Summary

| Check | Result |
|---|---|
| Backend: ruff, format, mypy (strict, app + scripts) | ✅ clean |
| Backend: pytest | ✅ **609 passed** (Phase 5: 604), coverage **96%** |
| Web / mobile | No source changes in Phase 6 (53 web, 39 mobile tests unchanged) |
| Security smoke on the deployed stack | ✅ **29/29** |
| Browser under the production CSP | ✅ no console errors; login, transactions, vehicles, rules pages; the verification photo decoded and displayed (blob URL); refresh cookie `Secure; HttpOnly; SameSite=Strict` |
| DB role privileges (as `fueltrack_app`) | ✅ SELECT/INSERT allowed; UPDATE/DELETE on audit_log, DROP, CREATE, ALTER, TRUNCATE, reading alembic_version all **refused** |
| Backup encrypted | ✅ no `PGDMP`/`JFIF` signatures in the output files; SHA-256 manifest |
| Backup failure handling | ✅ a failing run removed its partial files and reported `backup FAILED` |
| **Restore drill** | ✅ stack and volumes **destroyed**, empty stack started, restored. Fingerprints (row counts + MD5 of key columns for users, vehicles, transactions, attachments, segments and audit_log, plus SHA-256 over all photo files) **identical** before and after. Security smoke 28/28 on the restored system (before the no-store check was added); audit_log append-only trigger still active |
| Load smoke (20 drivers × 5 fills with photos + 3 supervisors polling, concurrently) | ✅ 0 errors, 25 s. p95: submit 1.19 s, photo 0.76 s, history 1.38 s, queue 0.68 s |
| Dependency scans | ✅ pip-audit (prod image) 0 after the pip upgrade; npm audit 0; osv-scanner (pubspec.lock, 89 packages) 0 |
| Runbook commands | ✅ `create_admin` in the prod image (correctly refuses a second sys admin); checks image builds and runs |

### Security smoke checks (`deploy/checks/security_smoke.py`)
- **Transport:** HTTP → HTTPS redirect; TLS 1.1 refused.
- **Headers:** HSTS, CSP, nosniff, X-Frame-Options, Permissions-Policy, no version in `Server`, `no-store` on the API.
- **Surface:**
  - docs and OpenAPI return 404;
  - anonymous requests to 5 protected endpoints return 401;
  - no CORS for a foreign origin;
  - path traversal is not served.
- **Access control:**
  - drivers cannot list users or read rules;
  - an unknown transaction returns 404.
- **Uploads (penetration):**
  - SVG disguised as JPEG → 422;
  - HTML disguised as PNG → 422;
  - 16 MB → 413 at the proxy.
- **Auth:**
  - refresh without a token → 401;
  - login rate limit → 429 (19 of 40 attempts);
  - a forged `X-Forwarded-For` does not appear in the audit log.

### Tests added
- `test_grant_app_role.py` (3):
  - a missing role is skipped;
  - least privilege on every table;
  - re-applying the grants removes drift.
  - **Mutation:** making audit_log fully writable → 2 failures.
- `test_health.py`: production publishes no docs or OpenAPI.
- `test_security.py`: an empty environment variable does not blank the JWT secret.

### Commands (repeat monthly during the pilot)
```bash
docker run --rm --user root fueltrack-api:<tag> sh -c 'pip install -q pip-audit; pip-audit'
docker run --rm -v "$PWD/web:/web" -w /web node:22-alpine npm audit
docker run --rm -v "$PWD/mobile:/src:ro" ghcr.io/google/osv-scanner:latest scan source --lockfile=/src/pubspec.lock
```

### Not verified here (needs GASCO)
- Deployment on the GASCO VM, the real certificate, and phones reaching the server over the agreed network path.
- The restore drill on the real server, and the off-VM backup copy.
- UAT (`docs/UAT_SCRIPTS.md`) and training (`docs/TRAINING.md`) with real users.
- Real master-data import: needs the real files and approval to handle them.
- An independent penetration test (recommended, `SECURITY_REVIEW.md` IT-4).
