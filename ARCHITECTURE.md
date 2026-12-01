# GASCO FuelTrack — Architecture

Status: **Proposed (Phase 0). Not yet approved.** Items marked **[DECISION]** need user sign-off before Phase 1.

---

## 1. Architectural drivers

| Driver | Consequence for the design |
|---|---|
| Internal data of a state-owned energy company (driver identities, vehicle movements, spend) | Self-hosted by default; no third-party data processors without approval |
| Egypt Personal Data Protection Law No. 151/2020 (cross-border transfer of personal data needs a licence/permit) | Keep personal data (driver names, employee IDs, photos) on infrastructure in Egypt |
| Pilot: 20 vehicles, 1 area, 12 weeks (~700–1,000 transactions, ~2,000 photos) | Small, simple deployment; no microservices, no Kubernetes |
| Drivers refuel at stations with weak mobile coverage | Mobile app must work offline and sync later, idempotently |
| Fraud/loss detection is a core goal | Immutable originals, full audit trail, explainable rules over black-box ML |
| Future ERP, GPS, AD and fuel-card integration | Clean API boundary, modular backend, standard protocols (REST/OpenAPI, OIDC) |
| Small team, Windows dev machine | Few languages and components; everything runs in Docker Compose |

## 2. Recommended architecture: modular monolith, self-hosted

```
                      GASCO network / VPN (TLS everywhere)
 ┌──────────────────┐        ┌───────────────────────────────────────────────────────┐
 │ Driver Android   │ HTTPS  │  GASCO Linux VM (Docker Compose)                       │
 │ app (Flutter)    ├───────►│                                                        │
 │ - camera capture │        │  ┌──────────┐   ┌──────────────────────────────────┐   │
 │ - offline queue  │        │  │ Reverse  │   │ API service (FastAPI)            │   │
 │   (SQLite)       │        │  │ proxy    ├──►│  modules:                        │   │
 └──────────────────┘        │  │ (nginx)  │   │   auth · users · fleet ·         │   │
                             │  │  TLS     │   │   transactions · validation ·    │   │
 ┌──────────────────┐ HTTPS  │  │          │   │   consumption · attachments ·    │   │
 │ Web app (React)  ├───────►│  │ serves   │   │   ocr · analytics · reports ·    │   │
 │ - admin/desktop  │        │  │ web SPA  │   │   alerts · audit                 │   │
 │ - verification   │        │  └──────────┘   └──────┬──────────────┬────────────┘   │
 │ - mgmt dashboard │        │                        │              │                │
 └──────────────────┘        │               ┌────────▼───────┐ ┌───▼─────────────┐  │
                             │               │ PostgreSQL     │ │ Worker process  │  │
                             │               │ - data         │◄┤ (same codebase) │  │
                             │               │ - job queue    │ │ - OCR           │  │
                             │               │ - audit log    │ │ - anomaly scans │  │
                             │               └────────────────┘ │ - report export │  │
                             │               ┌────────────────┐ │ - email digests │  │
                             │               │ File storage   │◄┘                 │  │
                             │               │ (photos, PDFs) │ └─────────────────┘  │
                             │               └────────────────┘                      │
                             │   nightly backup ──► GASCO backup target               │
                             └───────────────────────────────────────────────────────┘
```

**Why a modular monolith:** one deployable API + one worker, sharing one codebase and one database. At pilot scale, microservices would only add operational cost. Modules talk through explicit service interfaces (not each other's tables), so a module such as OCR or analytics can later be split out without a rewrite.

### Module boundaries (backend)

| Module | Responsibility |
|---|---|
| `auth` | Login, tokens, password policy, device registration; OIDC-ready |
| `users` | Users, roles, permissions |
| `fleet` | Departments, operational areas, vehicles, drivers, vehicle–driver assignments |
| `transactions` | Fuel transactions lifecycle (draft → submitted → verified/rejected), corrections |
| `validation` | Synchronous checks at submission (odometer, tank capacity, price, duplicates) |
| `consumption` | Full-to-full consumption segments, cost/km, efficiency |
| `attachments` | Photo upload, hashing, storage abstraction |
| `ocr` | OCR provider interface, extraction, confidences |
| `analytics` | Anomaly rules, statistical baselines, insights |
| `alerts` | Alert cases, review workflow, notifications |
| `reports` | Aggregations, Excel/PDF export |
| `audit` | Append-only change log for every write |

### Key design decisions

1. **Originals are never overwritten.** For each transaction the system keeps three layers: what OCR read, what the driver submitted, and what the verifier approved. Corrections create audit entries with before/after values and a mandatory reason.
2. **Idempotent offline sync.** The mobile app generates a UUID per transaction on the phone. Resubmitting the same UUID returns the existing record instead of creating a duplicate.
3. **In-app camera only for evidence photos.** Picking from the gallery is disabled for receipt and odometer photos, to reduce photo reuse. Each image gets a SHA-256 hash and a perceptual hash so re-submitted or near-identical photos can be detected. Capture time and device ID are recorded.
4. **Consumption uses the full-to-full method.** Efficiency is only computed between two full-tank fills. Partial fills add their liters to the open segment. Per-fill "consumption" figures are misleading, so the system does not produce them.
5. **Rules first, statistics second, ML only with data.** Pilot data (~1,000 fills) is too small for reliable ML models. Anomaly detection uses explainable rules plus per-vehicle robust statistics (median/MAD). Every alert states which rule fired and why.
6. **Humans decide.** Alerts are review cases, never automatic sanctions (automatic disciplinary decisions are excluded).
7. **Time handling.** Store `timestamptz` in UTC and display in `Africa/Cairo`. Egypt observes daylight-saving time again, so fixed UTC+2 offsets must not be used.
8. **Money and quantities as decimals.** Use `NUMERIC`, never floating point. Odometer readings are whole kilometres.
9. **Storage behind an interface.** The pilot uses a filesystem volume; an S3-compatible backend (e.g. MinIO) can be swapped in without code changes elsewhere.
10. **Postgres-backed job queue.** OCR, scans and exports run in a worker using a Postgres-based queue, so the pilot needs no Redis or message broker.

## 3. Hosting: cloud vs self-hosted

| Criterion | Firebase / public SaaS | Public cloud IaaS in-region | **Self-hosted on GASCO VM (recommended)** |
|---|---|---|---|
| Data residency (Law 151/2020, internal policy) | Data stored outside Egypt; transfer licence likely needed | Depends on provider having an approved region; verify | Data stays in GASCO |
| Government/energy-sector IT approval | Hard; third-party processor | Medium | Easiest |
| Speed to start | Fastest | Medium | Medium (needs a VM + network access for phones) |
| Data model fit | NoSQL (Firestore) is weak for relational integrity, reporting and constraints | Any | PostgreSQL |
| Vendor lock-in | High (Auth, Firestore, Functions APIs) | Low–medium | None |
| Ops burden | Lowest | Medium | GASCO IT does backups and patching |
| Cost (pilot) | Low | Low–medium | Near zero if VM exists |
| Mobile reachability | Internet by default | Internet by default | **Needs a route for phones**: VPN, APN, or a controlled DMZ endpoint |

**Recommendation:** self-host on a GASCO Linux VM using Docker Compose. Because the stack is containerized and uses only standard components, it can move to a private or in-country cloud later without a rewrite.

**Main constraint:** drivers' phones must be able to reach the API from outside the office. Options, in order of preference:
1. Company mobile VPN or MDM-managed per-app VPN.
2. A reverse proxy in the GASCO DMZ with TLS, rate limiting and an allow-list.
3. A private APN from the mobile operator.

This must be agreed with GASCO IT before Phase 6 (pilot release). **[DECISION]**

## 4. Recommended technology stack

| Layer | Choice | Why | Alternative considered |
|---|---|---|---|
| Backend language/framework | **Python 3.12 + FastAPI** | Analytics, OCR and data tooling are native to Python, so the API and analytics share one language. OpenAPI docs are generated automatically. Typed with Pydantic. | .NET 8 + SQL Server fits a Microsoft-standard IT estate well but has weaker OCR and analytics libraries. **[DECISION]** if GASCO mandates .NET. |
| ORM / migrations | SQLAlchemy 2 + Alembic | Mature; versioned schema migrations | — |
| Database | **PostgreSQL 16** | Strong integrity features (check and exclusion constraints, partial unique indexes), JSONB, window functions for analytics; free | SQL Server / Oracle if mandated by GASCO |
| Background jobs | Postgres-backed queue (e.g. Procrastinate) | No extra infrastructure | Celery + Redis (more parts) |
| Web app (admin "desktop" + dashboard) | **React + TypeScript + Vite**, Mantine UI (RTL support), TanStack Query, Apache ECharts | Fits data-heavy tables and charts; runs in any browser with nothing to install; Arabic RTL supported | Installed desktop app (Electron/WPF): see §5 |
| Mobile driver app | **Flutter (Android first)**, Riverpod, go_router, drift (SQLite), `camera` plugin | Native camera control, reliable offline storage, good performance on low-end Android, matches the team's existing Riverpod/go_router experience | React + Capacitor (what the old APK used; one language with the web app but weaker offline/camera). **[DECISION]** |
| OCR | **Self-hosted engine selected by evaluation in Phase 7**: PaddleOCR (Arabic + English) and Tesseract (`ara+eng`) are the candidates | Data stays in-house; selection is based on measured accuracy on real GASCO receipts | Cloud OCR (Azure/Google): likely more accurate, but sends receipts outside; only for an anonymized benchmark, with approval |
| Reports | openpyxl (Excel), WeasyPrint (PDF, Arabic shaping) | Server-side, consistent output | — |
| Auth | Local accounts with argon2id hashing, short-lived JWT access tokens, rotating refresh tokens, RBAC | Self-contained for the pilot | OIDC to Active Directory / Entra ID later (designed for, not built) |
| Reverse proxy | nginx with TLS | Standard and well understood by IT teams | Caddy |
| Deployment | Docker Compose on Ubuntu LTS VM | Simple, reproducible, portable | Kubernetes: unjustified at this scale |
| CI | GitHub Actions (lint, type-check, tests) | Already on Git | GitLab CI if GASCO hosts Git |
| Logging | Structured JSON logs with request IDs, plus an audit table | Debugging and traceability | — |

**Development environment (Windows):** Docker Desktop (WSL2 backend), Python 3.12, Node LTS, Flutter SDK + Android Studio. Commands in this repo's docs use PowerShell 5.1 syntax.

## 5. Interpretation of "Desktop Application" **[DECISION]**

The brief lists a *Desktop Application* (administration) and a *Management Dashboard*. The recommendation is to build both as **one browser-based web app with role-based views**, not an installed desktop program:
- Nothing to install or update on office PCs; one codebase.
- Admin, verification and dashboard screens share login, data and components.
- If an installed app is required later, the same web app can be wrapped (e.g. Tauri/Electron) with little effort.

## 6. Roles and access (pilot)

| Role | Capabilities |
|---|---|
| Driver | Submit own fuel transactions for assigned vehicles; view own history |
| Fleet Supervisor | Verify, correct and reject transactions in their area; review alerts; view area dashboard |
| Fleet Administrator | Manage vehicles, drivers, departments, assignments, fuel prices, rule thresholds |
| Manager (read-only) | Dashboards and reports across permitted departments |
| Auditor (read-only) | All data, including audit log; cannot edit |
| System Administrator | Users, roles, system settings; no business data edits by default |

## 7. Security baseline

- TLS for every connection; HSTS; no cleartext HTTP (the old prototype allowed cleartext).
- argon2id passwords, lockout after repeated failures, password policy; optional driver PIN plus device binding.
- RBAC checked server-side on every endpoint, with data scoped to department/area.
- Input validation at the API boundary (Pydantic) and in the database (constraints).
- Image uploads: type and size checks, re-encoding, EXIF stripped from served copies (originals kept privately), files never served from a public path.
- Append-only audit log for all writes.
- Secrets stored in environment files outside Git.
- Target: OWASP ASVS Level 2 for the pilot release.
- Nightly encrypted backups of the database and photo volume; restore tested before go-live.

## 8. Integration readiness (not built in the pilot)

- REST API with a versioned OpenAPI spec (`/api/v1`), so ERP, GPS or other GASCO systems can integrate.
- Every master record has a stable `external_ref` column to map ERP/HR codes.
- CSV import/export for vehicles, drivers and fuel-card statements as the first, lowest-risk integration path.
- OIDC hook points for Active Directory single sign-on.

## 9. Implementation notes (as built)

### Phase 1 (2026-11-30)

| Topic | As built | Differs from Phase 0 proposal? |
|---|---|---|
| Repo layout | `backend/` (FastAPI, Alembic, tests, `scripts/`), `web/` (React + nginx config), `mobile/` (Flutter), `docs/`, `.github/workflows/` | `infra/` not needed yet: the nginx config lives in `web/nginx/` because the web image bundles nginx and the built SPA |
| Compose services | `db` (Postgres 16), `migrate` (one-shot `alembic upgrade head`), `api` (FastAPI dev server with reload), `web` (nginx + built SPA, proxies `/api`) | **Worker deferred to Phase 7**: nothing needs background jobs yet, so it isn't added as an idle placeholder |
| Ports | Only `web` is published, on `127.0.0.1:8080`. Postgres is not exposed to the host | — |
| Fuel units | `quantity` + `unit` (`L` / `m3`) and `secondary_fuel_type` on vehicles | **Yes**: added because GASCO vehicles may run on CNG (sold per m³) or be bi-fuel |
| Toolchain | Python, Node and Flutter run in Docker containers; the host needs only Docker Desktop | Dev-only convenience; no product impact |
| Python | 3.12 in containers (`requires-python >=3.12,<3.13`). The host's Python 3.14 is not used | — |

### Phase 2 (2026-12-01): Authentication & authorization

| Topic | As built |
|---|---|
| Passwords | argon2id (argon2-cffi defaults: 64 MiB, t=3). Policy: min 12 chars (configurable `FUELTRACK_PASSWORD_MIN_LENGTH`), max 128, not common, must not contain the employee number. Any characters allowed (Arabic, passphrases). Hashes are upgraded on login if parameters change |
| Sign-in identifier | `employee_no` (case- and space-insensitive). Unknown user and wrong password return the same `invalid_credentials`, with the same argon2 cost |
| Lockout | 5 consecutive failures → `locked_until = now + 15 min` (configurable). Separate from the administrator lock (`status = locked`). Failed counters use a row lock so parallel guesses are all counted |
| Access token | JWT HS256, 15 min, claims `sub, role, ver, dev, typ, iss, iat, exp, jti`. Algorithm pinned on decode. Secret from `FUELTRACK_JWT_SECRET`; the app refuses to start in production with the dev secret or a secret under 32 chars |
| Immediate revocation | Each request reloads the user: status, lock, `token_version` and (for mobile) device are checked, so lock / password reset / role change / device revocation take effect at once, not after 15 min |
| Refresh token | 256-bit random, only SHA-256 stored. Rotated on every use; tokens from one login share a `family_id`. Re-use of a rotated token revokes the whole family (theft detection) and is audited. Lifetime 7 days (web) / 30 days (mobile), sliding |
| Web token storage | Access token in memory only. Refresh token in an `HttpOnly; SameSite=Strict; Path=/api/v1/auth` cookie (`Secure` in production). The SPA shares one in-flight refresh between parallel requests to avoid false re-use detection |
| Mobile token storage | Refresh token in `flutter_secure_storage` (Android Keystore). Access token in memory |
| Device binding | Drivers can sign in only with a `device` (mobile app). The app sends a random per-install ID (no IMEI/serial/Android ID). Revoked devices cannot sign in and their live sessions end |
| Forced password change | `must_change_password` (new accounts and admin resets) limits the user to `/auth/me` and `/auth/change-password` |
| RBAC | `require(Permission)` dependency on every route, plus service-layer scoping and management rules. See `docs/PERMISSIONS.md` |
| Audit | `auth.login`, `auth.login_failed` (with reason), `auth.lockout`, `auth.logout`, `auth.refresh_reuse`, `auth.password_change[_failed]`, `device.register`, `device.revoke`, `user.create/update/lock/unlock/password_reset`, `user.bootstrap_admin`. Client IP via nginx `X-Forwarded-For` (uvicorn `--proxy-headers`; the API is reachable only through nginx). No secrets in audit rows (tested) |
| First admin | `python -m scripts.create_admin` (interactive or `--password-stdin`); refuses if any sys_admin exists |
| OIDC readiness | Identity is behind `services/auth.py`; an OIDC login can later issue the same internal tokens. Not built (approved scope) |
| New dependencies | Backend: `argon2-cffi`, `pyjwt`. Web: `react-router`, `@mantine/form`, `@mantine/notifications`. Mobile: `http`, `flutter_secure_storage` |
| Android | `INTERNET` permission added to the main manifest (the template grants it only in debug). Cleartext HTTP allowed **only in debug builds** (dev stack at `http://10.0.2.2:8080`) |

### Phase 3 (2026-12-01): Fleet master data

| Topic | As built |
|---|---|
| Modules | `services/fleet.py` (vehicles, assignments, drivers, scoping), `services/reference.py` (departments, areas, stations, fuel prices), `services/imports.py` (CSV); routers `vehicles`, `drivers`, `org`, `imports` |
| Who edits what | Fleet administrators: vehicles, drivers, assignments (own department), stations and fuel prices (global). Departments/areas: fleet and system administrators. System administrators do **not** edit fleet data (§6). New permissions `org:manage`, `fleet:read`, `fleet:manage` |
| Plates | `core/plates.py`: NFKC, Arabic-Indic/Persian digits → ASCII, alef/yeh/teh-marbuta variants unified, separators and bidi marks removed, letters-then-digits canonical form (`ا ب ج 1234`). Stored canonical in `vehicles.plate_no` (unique), so differently typed duplicates collide. Search normalises the query the same way |
| Assignments | Assigning a vehicle that already has a driver closes the current period at the new start (handover); history is never rewritten. Back-dated starts are allowed but cannot overlap (DB exclusion constraint → `assignment_overlap`). Driver must be active and in the vehicle's department; vehicle must be active; no future starts. A vehicle with a current driver cannot be retired or moved |
| Fuel prices | Adding a price closes the open one on the same date; a new price must start after the current one (past periods are never rewritten, because they drive validation of past transactions in Phase 4) |
| CSV import | Raw request body (`text/csv`), no multipart dependency. UTF-8 (± BOM), UTF-16 with BOM, Windows-1256; `,` `;` or tab. Each row runs through the same service functions in its own SAVEPOINT; the file runs in an outer SAVEPOINT that is rolled back for a dry run or on any error (all-or-nothing, dry run = real run). Drivers are created **without a password**. Limits: 2 MB, 2000 rows. See `docs/IMPORT_GUIDE.md` |
| Web | Vehicles (list, form, detail drawer with assignment timeline and handover), Drivers (licence state, history), Reference data (tabs), Import wizard. Times entered in Cairo time regardless of the PC timezone (`cairoLocalToIso`, DST-tested) |

### Phase 4 (2026-12-01): Fuel transactions, validation, consumption

| Topic | As built |
|---|---|
| Modules | `services/transactions.py` (lifecycle), `services/validation.py` (17 rules), `services/consumption.py` (segments), `services/photos.py` + `core/storage.py` (evidence); router `transactions` |
| Lifecycle | submitted / needs_review → verified / rejected; corrections with reason return a record to review. Separation of duties: no verifying own records. Optimistic locking on `version` (409 `version_conflict`). Idempotent create on `client_uuid` |
| Validation | Rules in `validation_rules` (severity info/warning/error, JSON thresholds), editable by fleet admins, audited. Flags stored on the record and recomputed for every pending record of the vehicle after any change (neighbour-dependent rules) |
| Photos | Raw-body upload; type by magic bytes; 10 MB / 40 MP limits; SHA-256 (exact reuse) and 64-bit dHash (near-identical, low-detail images excluded). Original kept privately; served copy re-encoded JPEG without EXIF; GPS never stored. Storage behind a small interface (local Docker volume `uploads` now; S3-compatible later) |
| Consumption | Full-to-full per fuel stream (liquid / CNG), rebuilt per vehicle on every change. Vehicle figures = Σfuel ÷ Σdistance over valid **and fully verified** segments. Bi-fuel segments excluded (distance per fuel unknown) |
| Decision taken (open question) | Bi-fuel vehicles: per-fuel consumption is informational only; to be confirmed by the user |
| New dependency | `pillow` (backend) |

### Phase 5 (2026-12-01): Driver mobile app

| Topic | As built |
|---|---|
| Structure | `lib/api` (HTTP), `lib/auth` (session, secure token store), `lib/data` (models, SQLite outbox), `lib/sync` (sync service, photo files), `lib/capture` (camera, hints), `lib/screens` |
| Offline | Captured fills go to a local SQLite outbox with their photos in the app's private folder; driver context (vehicles, last odometer, stations, prices, server time) cached for offline use. A driver who signed in before can open the app offline (profile cached in secure storage) |
| Sync | Oldest first: `POST /transactions` (idempotent `client_uuid`), then each photo (idempotent per file), then local copies deleted. Network/5xx/408/429: exponential backoff 30 s → 30 min. Other 4xx: `failed` with the reason, shown to the driver, removable. Triggers: start-up, every minute while open, connectivity change, app resume, after each capture, pull-to-refresh |
| Shared phones | Each queued fill carries its owner; only that driver's session sends it |
| Sessions | Access token in memory; single-flight refresh (parallel refreshes would trip reuse detection); revoked session → sign-in again, outbox kept |
| Evidence | `camera` plugin, full-screen preview with framing guide, no gallery; `ResolutionPreset.high` (receipts readable at a few hundred KB) |
| Hints | On-device checks mirroring the server rules (odometer vs last, jump, tank, official price, total, future time, phone clock skew vs server time) |
| Versioning | Public `GET /app/mobile-version`; apps below `FUELTRACK_MOBILE_MIN_VERSION` show "update required" (outbox kept) |
| Release | Signed with a release key from git-ignored `android/key.properties`; release builds refuse to fall back to the debug key; HTTPS-only (cleartext allowed in debug builds only) |
| Build | Gradle heap capped at 2 GB (template default exhausted the 8 GB Docker VM) |
| New dependencies | Mobile: `camera`, `sqflite`, `path`, `path_provider`, `connectivity_plus` (dev: `sqflite_common_ffi`). Dart SDK floor raised to 3.6 |

### Phase 6 (2026-12-01): Production deployment and security baseline

| Topic | As built |
|---|---|
| Production stack | `docker-compose.prod.yml`: db, migrate (one-shot), api (prod image, 2 workers, non-root, read-only root FS, `/tmp` tmpfs), web (nginx `prod.conf`). Only nginx publishes ports; restart policies, memory limits, json-file log rotation 5 × 10 MB |
| TLS | nginx terminates TLS 1.2/1.3 with the certificate mounted from `deploy/tls/`; port 80 only redirects; HSTS 1 year; session tickets off |
| Headers | `security-headers-prod.conf` on every location: CSP `default-src 'self'` (styles allow inline for Mantine; images allow `blob:`/`data:`), HSTS, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy; `Cache-Control: no-store` on `/api` |
| Rate limits | nginx per IP: login 30/min burst 20 (sized for phones sharing one VPN/NAT address), API 20/s burst 40; plus the per-account lockout in the API |
| Client IP | nginx **sets** `X-Forwarded-For` to `$remote_addr` (dev and prod), so a client cannot forge the IP recorded in the audit log; uvicorn trusts the header because only nginx can reach it |
| Database roles | Owner role (`POSTGRES_USER`) used only by `migrate`; the API uses `fueltrack_app` (created at volume init by `deploy/db/10-app-role.sh`, grants re-applied after every migration by `scripts/grant_app_role.py`): DML only, audit_log SELECT/INSERT only, no access to `alembic_version`, no CREATE on the schema |
| API surface | OpenAPI/docs disabled when `FUELTRACK_ENVIRONMENT=production`; `--no-server-header` |
| Backups | `deploy/backup.sh`: `pg_dump` (custom format) + uploads tar, each streamed through AES-256 (OpenSSL, PBKDF2 200k) to disk, SHA-256 manifest, partial files removed on failure, 30-day retention; nightly systemd timer (`deploy/systemd/`). `deploy/restore.sh` verifies checksums, stops web, restores in one transaction, re-applies grants |
| Checks | `deploy/checks/security_smoke.py` (29 checks against a deployed system), `deploy/checks/load_smoke.py` (20 concurrent drivers) |
| Mobile | Release APK takes the server URL at build time. If GASCO uses an internal CA, its certificate must be bundled via `network_security_config` (Android 7+ ignores user CAs); not built until the CA is known |
