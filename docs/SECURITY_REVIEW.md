# FuelTrack — Security Review (OWASP ASVS 4.0.3, Level 2, pilot scope)

Reviewed 2026-12-01 against the Phase 6 production configuration (`docker-compose.prod.yml`).

**Status values:**

- **Met**: implemented and tested.
- **Partial**: implemented, with a stated gap.
- **IT**: depends on GASCO infrastructure.
- **N/A**: the feature does not exist.

**Evidence types:**

- Automated tests, under `backend/tests/` (606 tests, 96 % coverage).
- The deployed-system check `deploy/checks/security_smoke.py` (29 checks).
- Manual verification recorded in `TESTING_REPORT.md`.

## Summary

| Area | Status | Gaps / actions |
|---|---|---|
| V1 Architecture | Met | Threat boundaries documented in `ARCHITECTURE.md` |
| V2 Authentication | Met / Partial | No MFA (L2 recommends it for admins; see A-1) |
| V3 Session management | Met | — |
| V4 Access control | Met | Permission matrix test covers every route × 6 roles |
| V5 Validation, sanitisation, encoding | Met | — |
| V6 Cryptography at rest | Partial | Backups encrypted; DB volume relies on VM disk encryption **[IT]** (A-2) |
| V7 Errors and logging | Met | Off-VM log shipping is optional **[IT]** |
| V8 Data protection | Met / Partial | Photo retention period to be set by GASCO (A-3) |
| V9 Communications | Met / IT | TLS ≥ 1.2 enforced; certificate from GASCO **[IT]** |
| V10 Malicious code | Met | Dependency scans clean (below) |
| V11 Business logic | Met | 17 validation rules, separation of duties, optimistic locking |
| V12 Files and resources | Met | Upload content sniffing, size limits, EXIF stripped |
| V13 API | Met | — |
| V14 Configuration | Met | Docs hidden in production, non-root, read-only API container |

## Detail

### V1 Architecture

- **Met.** A single trust boundary: nginx (TLS) → API → PostgreSQL.
- The API and database are not published on host ports; only nginx is.
- Components:
  - The API runs as a non-root user with a read-only root filesystem; only the uploads volume
    and `/tmp` are writable.
  - The database role the API uses cannot run DDL, cannot TRUNCATE, cannot UPDATE or DELETE the
    audit log, and cannot read `alembic_version`. Verified by running each statement as that role.

### V2 Authentication

- **Met.**
  - Passwords are hashed with Argon2id.
  - Minimum 12 characters; common passwords and passwords that contain the employee number are
    refused.
  - No composition rules (ASVS 2.1.9).
  - The account locks for 15 min after 5 failures.
  - nginx limits logins per IP (30/min, burst 20).
  - Users must change temporary passwords at sign-in.
  - Error messages do not reveal whether an account exists.
- **A-1 (Partial).** No multi-factor authentication. ASVS L2 asks for MFA on administrative
  access. For the pilot:
  - admin access is limited to the internal network or VPN **[IT]**;
  - there are only a handful of admin accounts;
  - `sys_admin` cannot edit business data.
  - **Recommendation:** add TOTP for `sys_admin` and `fleet_admin` before any wider rollout.

### V3 Session management

- **Met.**
  - Access tokens last 15 min.
  - Refresh tokens rotate on every use and expire after 7 days (web) or 30 days (mobile).
  - Reuse of a refresh token revokes its whole family.
  - `token_version` lets a password reset, role change or lock sign the user out everywhere at
    once.
  - On the web, the refresh token is held in an `httpOnly; Secure; SameSite=Strict` cookie
    (verified in the browser); the access token is kept in memory only.
  - On mobile, tokens live in Android secure storage and are bound to the device; a revoked
    device is signed out.

### V4 Access control

- **Met.**
  - Access is deny by default: every route declares a permission.
  - The permission matrix test checks all routes × 6 roles and pins the role table.
  - Records are scoped by department and area; anything out of scope returns 404 (no IDOR
    oracle). Verified on the deployed system.
  - Separation of duties: nobody can verify their own fill.

### V5 Validation, sanitisation, encoding

- **Met.**
  - All input goes through typed pydantic schemas with length and range limits.
  - CSV imports are size-limited (2 MB), encoding-detected and validated row by row with a dry
    run.
  - Database access uses SQLAlchemy throughout (parameterised); no string-built SQL with user
    input.
  - React escapes all output, and the CSP forbids inline scripts.

### V6 Stored cryptography

- **Met.**
  - Argon2id is used for passwords and SHA-256 for refresh tokens and photo integrity.
  - Backups are AES-256 (PBKDF2, 200k iterations) with a key kept outside the backup set.
  - The JWT secret is mandatory and at least 32 characters in production; the app refuses to
    start without it.
  - Empty environment values are treated as unset (hardening this phase).
- **A-2 (IT).** The live database and photo volumes are encrypted at rest only if the VM disk
  is. Ask GASCO IT to provision the VM on an encrypted datastore.

### V7 Errors and logging

- **Met.**
  - Logs are structured JSON, one line per request, and contain no passwords, tokens or photo
    data.
  - The audit log records every change with actor, IP, before/after values and reason. It is
    append-only, enforced by a database trigger and by grants; a restore keeps the trigger
    (verified).
  - The client IP is taken from nginx, which **overwrites** `X-Forwarded-For`.
    - A forged header from a client was shown to be ignored.
    - This was a real finding this phase: the development config appended the header instead.
      Fixed in both configs.
  - Error responses are generic codes with no stack traces.
  - Logs rotate at 5 × 10 MB per container.

### V8 Data protection

- **Met.**
  - API responses carry `Cache-Control: no-store` (added this phase, tested).
  - Photos are served only to authorised users, with EXIF (location, device) stripped from the
    served copies; originals are kept as evidence.
  - Nothing is sent to external services: no CDN, analytics or cloud OCR. The CSP is
    `default-src 'self'`.
- **A-3 (Partial).** GASCO must set how long fill photos and driver data are kept after the
  pilot. Nothing is deleted automatically today.

### V9 Communications

- **Met.**
  - HTTPS only: port 80 only redirects.
  - TLS 1.2 and 1.3; TLS 1.1 is refused (tested).
  - HSTS with a 1-year max-age.
  - Session tickets are off.
  - Release APKs refuse cleartext HTTP; debug builds only allow it.
- **IT.** The certificate and the phones' network path (VPN, DMZ or APN) come from GASCO IT. An
  internal CA must be bundled into the APK (`RUNBOOK.md` §2).

### V10 Malicious code / dependencies

- **Met.** Scans run on 2026-12-01:

| Component | Tool | Result |
|---|---|---|
| Backend (production image) | pip-audit | 0 known vulnerabilities, after upgrading pip (11 advisories in the base image's pip 25.0.1) |
| Backend (dev/test) | pip-audit | pytest 8.4.2 advisory → upgraded to 9.x |
| Web | npm audit | 0 vulnerabilities |
| Mobile | osv-scanner (`pubspec.lock`, 89 packages) | 0 issues |

- Dependencies are pinned through lock files (`package-lock.json`, `pubspec.lock`) and version
  ranges (`pyproject.toml`).
- **Recommendation:** re-run the scans monthly during the pilot (commands are in
  `TESTING_REPORT.md`).

### V11 Business logic

- **Met.**
  - 17 configurable validation rules cover odometer regression and jumps, tank capacity,
    duplicate receipts and photo reuse, time limits and price sanity.
  - Corrections require a reason and are audited.
  - Optimistic locking returns 409 on concurrent edits.
  - Submissions are idempotent (`client_uuid`), so mobile retries cannot duplicate fills.
  - No automatic disciplinary decisions: flags are for human review (pilot exclusion).

### V12 Files and resources

- **Met.**
  - Uploads are decoded and checked by content (Pillow), not by declared type. An SVG or HTML
    file sent as an image is refused (tested on the deployed system).
  - Limits: 10 MB per photo in the API, 15 MB per request at nginx (tested: 413).
  - Files are stored under server-generated names, never user-supplied paths.
  - Photos are served with `nosniff`.

### V13 API

- **Met.**
  - JSON-only REST, with a bearer token on every request.
  - No CORS: same origin only, foreign origins get no CORS headers (tested).
  - CSRF: the only cookie is the refresh cookie, which is `SameSite=Strict`, scoped to the auth path and only
    read by the refresh and sign-out endpoints.
  - Rate limits: 20 requests/s per IP (burst 40) on the API.

### V14 Configuration

- **Met.**
  - In production the OpenAPI schema and docs are not published (404, tested).
  - Server version headers are removed (nginx `server_tokens off`, uvicorn
    `--no-server-header`).
  - Security headers on every response: CSP, HSTS, `X-Frame-Options DENY`, `nosniff`,
    `Referrer-Policy`, `Permissions-Policy`.
  - Secrets are only in `.env.prod` (chmod 600, git-ignored); `.env.prod.example` holds no
    values.
  - Containers have memory limits and restart policies.

## Open items for GASCO

| # | Item | Owner | Needed before |
|---|---|---|---|
| A-1 | MFA for admin roles | Development (future phase) | Rollout beyond the pilot |
| A-2 | VM on an encrypted datastore | GASCO IT | Go-live |
| A-3 | Retention period for photos and driver data | GASCO data owner / legal | End of pilot |
| IT-1 | TLS certificate (public CA, or internal CA bundled in the APK) | GASCO IT | Go-live |
| IT-2 | Phone network path (VPN, DMZ or APN) | GASCO IT | Go-live |
| IT-3 | Off-VM copy of `/var/backups/fueltrack` | GASCO IT | Go-live |
| IT-4 | Independent penetration test | GASCO security | Recommended before rollout |
