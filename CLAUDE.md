# CLAUDE.md — GASCO FuelTrack

Standing instructions for every Claude Code session in this repository.
Full brief: `FUELTRACK_BRIEF.md`. Roadmap and current phase: `PROJECT_PLAN.md`.

## Current status

- Phase 0: complete and approved (2026-11-30).
- Phase 1 (Foundation): complete, committed `c29166b` (2026-12-01).
- Phase 2 (Auth & Users): complete, committed `3203265`.
- Phase 3 (Fleet Master Data): complete, committed `b13fac9`.
- Phase 4 (Transactions, Validation, Consumption): complete, committed `44845b4`.
- Phase 5 (Driver mobile app): complete, committed `6deda41`; real-device and usability tests are the user's (docs/MOBILE_DEVICE_TEST.md).
- Phase 6 (Pilot release): engineering complete, committed `ad1085d`. Go-live needs GASCO IT (VM, certificate, phone network path, off-VM backups) and UAT sign-off.
- **Phase 7 (OCR): IN PROGRESS, committed as work-in-progress 2026-12-01.** Done and tested: OCR module (`backend/app/ocr/`, PaddleOCR + Tesseract), worker (`app/worker.py`, compose profile `ocr`), pre-fill API `/ocr/scans`, `ocr_results` table (migration 0005), OCR_MISMATCH rule (info), mobile pre-fill, web OCR column. Tests: backend 674 passed, web 55, mobile 47; synthetic benchmark (paddle: litres 97%, price/total/receipt no. 100%, date 83%, 0 confident-wrong) via `python -m scripts.ocr_benchmark tests/fixtures/ocr/synthetic`. Production worker rehearsed (read-only FS, app DB role). **Remaining:** re-verify prod worker warm-up log "ocr engine ready"; write `docs/OCR_EVALUATION.md`; update the six RULE 6 docs + PERMISSIONS/RUNBOOK/VALIDATION docs for Phase 7; benchmark on 50-100 REAL anonymised GASCO receipts (never committed) before agreeing the accuracy target; phase completion report.
- Dev OCR: set `FUELTRACK_OCR_ENABLED=true` in `.env`, then `docker compose --profile ocr up -d --build` (first build downloads ~2 GB; pip wheels cached via BuildKit). Restart `web` after the API container is recreated (nginx caches its IP). In the prod compose, the API image is built by the `migrate` service: use `up -d --build`, not `build api`.
- Production: `docker-compose.prod.yml` + `.env.prod` (git-ignored), runbook `docs/RUNBOOK.md`, security review `docs/SECURITY_REVIEW.md`. Local rehearsal uses `COMPOSE_PROJECT_NAME=fueltrack_prodtest` (ports 8081/8443). Run `deploy/checks/security_smoke.py` after any change to nginx or deployment config.
- Android builds: run ALONE with `docker run --memory=5g`; Gradle heap is capped in `mobile/android/gradle.properties`. After killing a build, check `docker ps` for a leftover container. Release key files are git-ignored and must never be committed.
- Rules and consumption method: `docs/VALIDATION_AND_CONSUMPTION.md`. Thresholds live in the `validation_rules` table, not in code.
- CSV import guide: `docs/IMPORT_GUIDE.md`. Plates are always stored via `app/core/plates.normalise_plate`.
- Permission matrix: `docs/PERMISSIONS.md`. Every new endpoint must be added to `backend/tests/test_permission_matrix.py`.
- Docker Desktop is a per-user install: `%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe`. Flutter image: `ghcr.io/cirruslabs/flutter:stable` (already pulled). Run `flutter pub get` before `dart format` in a fresh container.
- Toolchain: Python, Node and Flutter run inside Docker (see `docs/SETUP.md`). Network here is slow: long downloads go in background tasks.
- No phase after Phase 0 may start without explicit user approval.
- Check `PROJECT_PLAN.md` ("Phase status" table) and `DEVELOPMENT_LOG.md` at the start of each session.

## Phase Execution Rules (brief §4) — MOST IMPORTANT

**RULE 1 – One phase at a time.** Never execute multiple development phases simultaneously unless the user explicitly authorizes it.

**RULE 2 – Approval before execution.** Present the roadmap and wait for approval before Phase 1. After completing each phase, stop and present the results. Do not start the next phase until the user explicitly approves it.

**RULE 3 – No unauthorized scope changes.** Do not introduce major features, technologies, frameworks, or architectural changes without explaining their impact and receiving approval.

**RULE 4 – Test before completion.** Every phase must include appropriate tests, bug fixing, validation, and verification. Never report a feature as completed merely because its code was generated.

**RULE 5 – Preserve existing work.** Before modifying an existing project: inspect the complete project structure; understand existing code and dependencies; identify existing functionality; avoid overwriting working components; create appropriate backups or Git commits; maintain backward compatibility wherever possible.

**RULE 6 – Documentation.** Maintain and update after every phase:
`PROJECT_PLAN.md`, `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `DEVELOPMENT_LOG.md`, `TESTING_REPORT.md`, `CHANGELOG.md`.

**RULE 7 – Transparent execution.** Explain what you are doing, which files you are modifying, why, and how to test the results. Do not hide errors or assume successful execution.

### Phase completion report (brief §8)

At the end of every phase report: (1) what was planned, (2) what was implemented, (3) files created/modified, (4) database changes, (5) tests performed and results, (6) known issues and limitations, (7) screenshots/demonstrations where applicable, (8) remaining tasks, (9) phase completion status, (10) recommended next phase.

Then STOP and ask exactly:
> "Phase [X] has been completed. Would you like me to proceed to Phase [X+1]?"

## Quality Standards (brief §7)

All development must follow professional software engineering practices:

- Clean and maintainable code.
- Modular architecture.
- Proper error handling.
- Input validation.
- Secure authentication and authorization.
- Database integrity.
- Responsive UI.
- Reusable components.
- Automated testing where appropriate.
- Proper logging.
- Version control.
- Clear technical documentation.

Consider realistic fleet management scenarios, including incorrect odometer readings, duplicate receipts, missing data, vehicle reassignment, and abnormal fuel consumption.

AI features must have a clear business purpose and measurable value — never for marketing purposes (brief §2D).

## Project Context (brief §10)

- New project, built from scratch (no inherited codebase).
- An older prototype exists at `C:\Users\Ahmed Ashraf\Desktop\Fleet Managment`. **Read-only reference. Never modify it.**
  - Phase 0 finding: it contains no source code, only `releases/GASCO-Driver-debug.apk`, which is a React + Capacitor app (`com.fleetfuel.tracker`), not Flutter/Firebase as originally described.
- First target is a **PILOT**, not the full platform: **20 vehicles, one operational area, 12 weeks.**
- Pilot scope: driver mobile app, receipt photo + odometer capture, OCR-assisted extraction, validation, backend, management dashboard, consumption analytics, anomaly detection, exportable reports.
- **Excluded unless separately approved:** GPS, ERP integration, automatic disciplinary decisions, predictive maintenance.
- Internal GASCO system: weigh cloud services (e.g. Firebase) against on-premise/self-hosted for company data (see `ARCHITECTURE.md` §Hosting).
- Development machine: **Windows, PowerShell 5.1 (no `&&`, no `||`).** Give user-facing commands in PowerShell 5 syntax, chaining with `;` or `if ($?) { ... }`.

## Repository conventions

- Commit only when the user asks; commit messages describe the phase and change.
- Do not commit secrets (`.env`, credentials, real receipt images, real driver data).
- Real GASCO data (receipts, driver names, plates) must never be sent to external services without explicit approval.
