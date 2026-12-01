# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added — Phase 6 (2026-12-01)
- Production stack `docker-compose.prod.yml` with HTTPS-only nginx (TLS 1.2+, HSTS, CSP, security headers, `no-store` on the API, login and API rate limits), non-root read-only API container, log rotation, memory limits.
- Least-privilege database role for the API (`deploy/db/10-app-role.sh`, `scripts/grant_app_role.py`).
- Encrypted backup and restore scripts with checksum verification, nightly systemd timer.
- Post-deployment security check (29 checks) and load smoke test.
- Docs: `RUNBOOK.md`, `SECURITY_REVIEW.md` (ASVS L2), `UAT_SCRIPTS.md`, `TRAINING.md`.

### Changed — Phase 6
- Production hides the API docs/OpenAPI schema and the uvicorn server header.
- Base image pip upgraded (≥ 26.2) and pytest to 9.x (dependency scan findings).
- Empty `FUELTRACK_*` environment variables are treated as unset (hardening; production already refused a short JWT secret).

### Fixed — Phase 6
- nginx appended a client-supplied `X-Forwarded-For`, so a client could forge the IP written to the audit log; nginx now overwrites it.

### Added — Phase 5 (2026-12-01)
- Driver app: sign-in (also offline after a first sign-in), assigned vehicles, fuel capture with in-app camera (framing guide, no gallery), instant hints, offline outbox with automatic sync and retry, "My fills" history with review status and rejection reasons, phone-clock warning, update-required screen, Arabic/English.
- Retry safety: a fill is never recorded twice (idempotent create and photo upload); a shared phone never sends one driver's fills under another account.
- API: `GET /me/driver-context`, public `GET /app/mobile-version`; repeated photo uploads return the existing attachment.
- Release signing (key outside Git; release builds refuse the debug key), installation guide, Arabic driver guide, real-device test script.

### Changed — Phase 5
- Android: microphone and storage permissions removed (camera only); Gradle memory capped for the build machine.

### Added — Phase 4 (2026-12-01)
- Fuel transactions: submission (idempotent), verification queue, verify / correct (with reason, original values kept) / reject (with reason), separation of duties, optimistic locking, full history.
- 17 configurable validation rules (odometer, tank capacity, official price, total, fuel type, duplicates, late entry, assignment, photos), editable on a Validation rules page.
- Photo evidence: upload with type/size checks, exact and near-identical reuse detection, EXIF/GPS-free served copies, originals kept.
- Consumption engine (full-to-full, liquid and CNG streams) with per-vehicle figures against the baseline; reconciliation workbook.
- Manual entry of paper receipts on the web.
- Migration `0004`: `validation_rules`, `consumption_segments`.

### Added — Phase 3 (2026-12-01)
- Vehicles: create, edit, search (any plate spelling), filters; plate normalisation for Arabic plates; bi-fuel and CNG rules.
- Driver assignments with handover, end, and full history; overlap protection.
- Drivers page with licence number, expiry warnings and current vehicle.
- Reference data: departments and operational areas (create, rename, deactivate when unused), stations, official fuel prices by effective date.
- CSV import of vehicles, drivers and assignments with dry-run check, per-line errors and all-or-nothing import; templates and fake examples in `docs/templates/`; guide in `docs/IMPORT_GUIDE.md`.
- Migration `0003_fleet_master_data`: unique station names and licence numbers, canonical plates.

### Changed — Phase 3
- New permissions `org:manage`, `fleet:read`, `fleet:manage` (see `docs/PERMISSIONS.md`). System administrators manage organisation units but not fleet data.

### Added — Phase 1 (2026-11-30)
- Backend (FastAPI, Python 3.12): settings, JSON logging with request IDs, `/api/v1/health`, OpenAPI at `/api/docs`.
- Database migration `0001_initial_schema` (PostgreSQL 16): departments, operational areas, users, driver profiles, devices, refresh tokens, vehicles, vehicle assignments, stations, fuel prices, fuel transactions, attachments, audit log. Integrity rules are enforced in the database.
- Dev seed script with fake demo data.
- Web app shell (React + TypeScript + Mantine): Arabic/RTL by default with English switch, system status card; served by nginx, which also proxies the API.
- Flutter driver-app scaffold (Arabic-first, RTL), with the Android platform generated (`com.gasco.fueltrack_driver`, label "GASCO FuelTrack").
- Docker Compose dev stack, CI workflow (backend, web and mobile jobs), pre-commit config, `docs/SETUP.md`.
- 41 backend tests, 4 web tests and 2 mobile widget tests.

### Changed — Phase 1
- Schema: `quantity` + `unit` (L/m³) replaces `liters`; vehicles gain `secondary_fuel_type` and `cng_capacity_m3` (CNG support).
- Background worker deferred from Phase 1 to Phase 7.

### Added — Phase 0 (2026-11-30)
- `CLAUDE.md`: standing session rules (brief §4 Phase Execution Rules, §7 Quality Standards, §10 Context).
- `PROJECT_PLAN.md`: assessment, functional and non-functional requirements, 11-phase roadmap, risks, open decisions.
- `ARCHITECTURE.md`: proposed self-hosted modular-monolith architecture, technology stack, hosting trade-offs, security baseline.
- `DATABASE_SCHEMA.md`: proposed PostgreSQL schema.
- `DEVELOPMENT_LOG.md`, `TESTING_REPORT.md`, `CHANGELOG.md`.
