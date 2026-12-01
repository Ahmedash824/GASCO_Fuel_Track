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
