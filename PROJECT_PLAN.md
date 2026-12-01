# GASCO FuelTrack — Project Plan

Status: **Phase 5 complete (device and usability tests pending with the user); awaiting approval to start Phase 6.** Last updated: 2026-12-01.
Related: `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`.

## Phase status

| # | Phase | Status |
|---|---|---|
| 0 | Discovery, Requirements & Architecture | ✅ Complete, approved 2026-11-30 |
| 1 | Foundation, Environment & Database | ✅ Complete 2026-12-01, committed `c29166b` |
| 2 | Authentication, Authorization & Users | ✅ Complete 2026-12-01, committed `3203265` |
| 3 | Fleet Master Data | ✅ Complete 2026-12-01, committed `b13fac9` |
| 4 | Fuel Transactions, Validation & Consumption Engine | ✅ Complete 2026-12-01, committed `44845b4` |
| 5 | Driver Mobile App & Receipt Capture | ✅ Complete 2026-12-01, committed `6deda41` (real-device + usability tests pending, see docs/MOBILE_DEVICE_TEST.md) |
| 6 | Pilot Release 1: Security Baseline, Deployment & Go-Live | 🟡 Engineering complete 2026-12-01 (production stack, security review, backup/restore drill rehearsed locally); **go-live blocked on GASCO IT inputs and UAT** (see docs/SECURITY_REVIEW.md open items) |
| 7 | OCR-Assisted Extraction | ⏸ |
| 8 | Management Dashboard & Reports | ⏸ |
| 9 | Anomaly Detection, Alerts & Notifications | ⏸ |
| 10 | Hardening, Pilot Evaluation & Final Acceptance | ⏸ |

---

## 1. Project assessment

**Starting point:** empty repository (only `FUELTRACK_BRIEF.md`). Built from scratch.

**Reference prototype** (`C:\Users\Ahmed Ashraf\Desktop\Fleet Managment`, read-only):
- Contains **no source code**, only `releases/GASCO-Driver-debug.apk` (4.5 MB) and an editor settings file. Its Git repo has no commits.
- The APK is a **React + Capacitor** web app (`appId: com.fleetfuel.tracker`, name "Fleet Fuel"), **not** the Flutter/Riverpod/Firebase app the brief describes. No Firebase code is present.
- It calls a self-hosted API at `http://192.168.1.10` over **cleartext HTTP** (`cleartext: true`).
- Features visible from its UI strings: sign-in, "garage" of personal vehicles, manual fueling entry, receipt and odometer photos, "Review OCR draft" with per-field review, full vs partial fill, monthly cost/distance chart, average consumption.

**What to reuse:** UX ideas only:
- Two-photo capture (receipt and odometer).
- OCR draft review with per-field confirmation.
- Explicit full/partial fill choice.
- A "I verified these values" confirmation.

**What not to reuse:**
- Single-user "garage" model (FuelTrack needs a fleet/organization model with roles).
- Cleartext HTTP.
- The unknown backend.

**Possible gap:** if the Flutter/Firebase source exists somewhere else, please point me to it. It could be useful UX reference.

## 2. Functional requirements (pilot)

### FR-A Driver mobile app
- A1 Driver login (employee no. + password/PIN), device registration.
- A2 Show vehicles currently assigned to the driver; select one, or scan/enter a plate if allowed.
- A3 Capture receipt photo and odometer photo through the in-app camera (gallery disabled for evidence).
- A4 Enter or confirm: date/time, odometer, liters, price/L, total, fuel type, full/partial, station, receipt no., payment method.
- A5 OCR pre-fill with per-field confidence; the driver confirms or edits (Phase 7).
- A6 Instant validation feedback (e.g. "odometer lower than last fill").
- A7 Offline capture and automatic sync with retry; clear sync status for each entry.
- A8 Transaction history and status (submitted / needs review / verified / rejected with reason).
- A9 Arabic UI (RTL) with English option.

### FR-B Administration (web)
- B1 CRUD for departments, operational areas, vehicles, drivers, stations, fuel prices.
- B2 Vehicle–driver assignment with history.
- B3 CSV import of vehicles and drivers.
- B4 Transaction list with filters (vehicle, driver, status, date, flags).
- B5 Verification screen: photos next to values (OCR, driver, current), approve, correct with a reason, or reject.
- B6 Manual entry of transactions (e.g. from paper records), marked as such.
- B7 User and role management, password reset, account lock/unlock, device revocation.
- B8 Audit log viewer.

### FR-C Management dashboard and reports
- C1 KPIs: total liters, total spend, distance, average L/100 km, cost/km, number of transactions, % verified.
- C2 Per-vehicle consumption and cost/km against the vehicle's own baseline and its model group.
- C3 Department comparisons.
- C4 Monthly trends (pilot is 12 weeks, so weekly granularity too); the annual view is supported structurally.
- C5 Open alerts summary.
- C6 Export to Excel and PDF (Arabic-capable).

### FR-D Analytics and anomaly detection
Each feature must have a measurable value.

| Rule / feature | Business purpose | Measure |
|---|---|---|
| D1 Odometer rollback or implausible jump | Catches data errors and odometer tampering | Count of data corrections |
| D2 Liters > tank capacity (+ tolerance) | Fuel not going into the assigned vehicle | Confirmed cases |
| D3 Refuel too soon (distance or time since last fill below threshold) | Splitting purchases, siphoning | Confirmed cases |
| D4 Duplicate / near-duplicate receipt (same receipt no., same image hash, same amount + station + date) | Double reimbursement | Amount prevented (EGP) |
| D5 Price/L deviation from official price on that date | Inflated receipts | EGP difference |
| D6 Fuel type mismatch with vehicle | Wrong-fuel or diverted fuel | Confirmed cases |
| D7 Consumption outlier vs vehicle's own baseline (robust z-score on L/100 km over full-to-full segments) | Fuel loss, mechanical problems, driving behaviour | Precision (confirmed ÷ reviewed alerts) |
| D8 Consumption outlier vs peer vehicles of the same model | Underperforming vehicles | Same |
| D9 Late / backdated submissions | Process compliance | % on time |
| D10 Generated insights: weekly plain-language summary of top deviations, built from templates and the numbers above | Saves managers' analysis time | Manager feedback |

Predictive analytics and ML models (e.g. Isolation Forest) are **deferred until data volume justifies them** (realistically after more than 6 months or a larger fleet). Generated text using an LLM is **not included** without separate approval, because of data-residency concerns.

### FR-E Alerts and workflow
- E1 Alert cases with status, assignee, evidence and resolution notes.
- E2 In-app notification list; daily email digest to supervisors.
- E3 Driver reminders (e.g. sync pending for more than 24 h).
- E4 Never automatic sanctions; every case requires human resolution.

## 3. Non-functional requirements

| Area | Requirement |
|---|---|
| Security | TLS only; argon2id; RBAC server-side; OWASP ASVS L2 target; audit log for all writes |
| Privacy / residency | Personal data stays on GASCO-controlled infrastructure; no third-party processors without approval (Law 151/2020) |
| Availability | Business hours 99% for the pilot; mobile capture keeps working offline |
| Performance | API p95 < 500 ms; dashboard < 3 s at pilot volume; photo upload < 10 s on 3G with compression |
| Data integrity | DB constraints, optimistic locking, idempotent sync, immutable originals |
| Backup / recovery | Nightly DB + photo backup, encrypted; RPO 24 h, RTO 4 h; restore tested before go-live |
| Usability | Driver submission in < 90 s; Arabic-first mobile UI; large touch targets; works on Android 8+ low-end phones |
| Localization | Arabic and English; RTL layouts; Arabic-capable PDF export; Africa/Cairo time zone with DST |
| Maintainability | Modular code; lint and type checks in CI; ≥ 80% test coverage of domain logic (validation, consumption, rules) |
| Observability | Structured logs with request IDs; health endpoints; error tracking (self-hosted) |
| Portability | Docker Compose; no cloud-proprietary services |
| Scalability | Pilot load is small; design (indexes, pagination, async jobs) supports 1,000+ vehicles without redesign |

## 4. Roadmap

### Why the brief's suggested phases were changed

1. **Pilot release moved earlier (new Phase 6).** Anomaly detection and OCR need *real* data: real receipts and real consumption baselines. Going live with capture, validation and verification right after the mobile app (Phase 5) starts data collection weeks earlier. Phases 7–9 are then built and tuned on real data. A security baseline is therefore needed before go-live, not at the end.
2. **OCR after go-live (Phase 7).** OCR engines must be evaluated on actual GASCO-area receipts (thermal, Arabic, possibly handwritten). Choosing an engine before seeing receipts is guesswork. Until Phase 7, manual entry with photos is fully usable.
3. **Notifications merged into anomaly detection (Phase 9).** For the pilot, almost all notifications are alerts; separating them gives a phase with no standalone value.
4. **Final hardening, performance and acceptance combined (Phase 10)** with the pilot evaluation report.

### Phase details

---

#### Phase 1: Foundation, Environment & Database
1. **Objective:** a runnable, tested skeleton that every later phase builds on.
2. **Business requirements:** none visible to users; reduces delivery risk.
3. **Technical requirements:** monorepo layout (`backend/`, `web/`, `mobile/`, `infra/`, `docs/`); Docker Compose (Postgres, API, worker, nginx); config through env files; structured logging; health endpoint; Alembic set up; CI (lint, type-check, tests); pre-commit hooks.
4. **Features:** `/api/v1/health`; OpenAPI docs; seed script with fake (non-GASCO) data.
5. **Database changes:** initial migration covering organisation, identity, fleet, transactions, attachments and audit tables (per `DATABASE_SCHEMA.md`); enums; constraints.
6. **UI/UX:** web app scaffold (layout shell, RTL/LTR switch, theme); mobile scaffold (empty app with localization).
7. **Dependencies:** Phase 0 approval and the decisions in §6.
8. **Testing:** migration up/down tests; constraint tests (e.g. negative liters rejected); CI green; `docker compose up` works from a clean clone on Windows.
9. **Deliverables:** repo skeleton, compose stack, migrations, CI pipeline, developer setup guide (PowerShell 5).
10. **Definition of Done:** fresh clone → one documented command → all services healthy; all tests pass in CI.
11. **Risks:** Docker/WSL2 problems on the Windows machine → document fallback (native Postgres install); schema churn → migrations from day one.

**Complexity:** M.

---

#### Phase 2: Authentication, Authorization & User Management
1. **Objective:** secure access with role-based permissions.
2. **Business:** only authorised staff see or change data; drivers see only their own data.
3. **Technical:** argon2id; JWT access (≈15 min) + rotating refresh tokens; lockout; RBAC dependency on every route; data scoping by department/area; device registration; audit of auth events.
4. **Features:** login/logout/refresh, change/reset password (admin-initiated), user CRUD, role assignment, lock/unlock, device revocation.
5. **DB:** `users`, `devices`, `refresh_tokens` finalised; first sys-admin bootstrap command.
6. **UI/UX:** web login, user management screens; mobile login screen.
7. **Dependencies:** Phase 1.
8. **Testing:** unit tests for token logic; permission matrix tests (each role × each endpoint); brute-force lockout test; refresh-token reuse detection test.
9. **Deliverables:** auth module, user admin UI, permission matrix document.
10. **DoD:** permission matrix tests pass 100%; no endpoint reachable without auth except health/login.
11. **Risks:** later AD integration → keep identity behind an interface (OIDC-ready); shared driver phones → device binding plus PIN.

**Complexity:** M.

---

#### Phase 3: Fleet Master Data
1. **Objective:** manage the organisation, vehicles, drivers and assignments.
2. **Business:** correct master data is the basis for every calculation.
3. **Technical:** CRUD APIs with validation; plate normalisation (Arabic/Latin letters and digits); assignment periods with no-overlap constraint; CSV import with a dry-run preview and an error report.
4. **Features:** departments, areas, vehicles (tank capacity, fuel type, baseline consumption), drivers, assignments, stations, fuel prices.
5. **DB:** fleet tables, `fuel_prices`, `stations`, exclusion constraint.
6. **UI/UX:** list/detail/edit screens with search and filter; assignment timeline per vehicle; import wizard.
7. **Dependencies:** Phase 2.
8. **Testing:** API tests; overlapping-assignment rejection; reassignment preserves history; CSV import of 20 sample vehicles including bad rows.
9. **Deliverables:** master data module and screens; CSV templates.
10. **DoD:** pilot fleet (20 vehicles, drivers, department, area) can be loaded via CSV and edited; all tests pass.
11. **Risks:** inconsistent plate formats → normalisation plus a unique index; unknown tank capacities → required field with an admin-confirmed value.

**Complexity:** M.

---

#### Phase 4: Fuel Transactions, Validation & Consumption Engine
1. **Objective:** the core of the system: record, validate, verify and compute consumption.
2. **Business:** trustworthy fuel records and efficiency figures.
3. **Technical:** transaction lifecycle state machine; idempotent create (`client_uuid`); synchronous validation rules (odometer monotonic/jump, tank capacity, price vs official, total = liters × price, fuel type, future dates, hard duplicates); attachment upload with hashing and a storage abstraction; full-to-full consumption segments recomputed on change; immutable driver/OCR snapshots; audited corrections.
4. **Features:** transaction API; web manual entry; verification screen (photos + values, approve/correct/reject); per-vehicle consumption view.
5. **DB:** `fuel_transactions`, `attachments`, `consumption_segments`; indexes; duplicate partial unique index.
6. **UI/UX:** transaction list with flag badges; side-by-side verification view; correction requires a reason.
7. **Dependencies:** Phase 3.
8. **Testing:** table-driven tests for every validation rule; consumption engine tests covering partial fills, missing full fill, odometer correction, reassignment mid-segment and a rejected transaction inside a segment; idempotency test; concurrency (optimistic locking) test.
9. **Deliverables:** transactions, validation and consumption modules; verification UI.
10. **DoD:** all scenario tests in brief §7 pass; consumption numbers hand-checked against a spreadsheet for a sample vehicle.
11. **Risks:** wrong consumption logic damages trust → spreadsheet reconciliation; rule thresholds too strict → thresholds stored as configuration, not code.

**Complexity:** L (the most domain-critical phase).

---

#### Phase 5: Driver Mobile App & Receipt Capture
1. **Objective:** drivers submit fuelings from the pump in under 90 seconds, even offline.
2. **Business:** timely, evidence-backed data at the source.
3. **Technical:** Flutter Android app; secure token storage; in-app camera with compression and resolution limits; local SQLite queue; background sync with retry and backoff; idempotency key; app version check.
4. **Features:** login, assigned vehicle selection, receipt and odometer capture, form with instant validation hints, offline queue, history and status, Arabic/English.
5. **DB:** none new (uses Phase 4 API); `devices` used.
6. **UI/UX:** Arabic-first, large controls, guidance overlay for photos ("fit the whole receipt in the frame"), clear sync indicator.
7. **Dependencies:** Phase 4.
8. **Testing:** widget and unit tests; offline → online sync on a real low-end Android device; airplane-mode test; duplicate submit test; upload over a throttled connection; usability test with 2–3 drivers.
9. **Deliverables:** signed release APK, installation guide, driver quick guide (Arabic).
10. **DoD:** a driver can complete the full flow on a real device offline and online; no duplicates on retry; median submission < 90 s in the usability test.
11. **Risks:** driver phones vary or are personal → confirm the device policy; low adoption → simple flow, training, supervisor follow-up.

**Complexity:** L.

---

#### Phase 6: Pilot Release 1: Security Baseline, Deployment & Go-Live
1. **Objective:** run the capture → validation → verification flow live with the 20 pilot vehicles.
2. **Business:** start collecting real data; first measurable value.
3. **Technical:** deploy to a GASCO VM; TLS certificates; network path for phones (VPN/DMZ, agreed with IT); nightly encrypted backups with a tested restore; security review against the ASVS L2 checklist; dependency vulnerability scan; log rotation; runbook.
4. **Features:** no new features; production readiness.
5. **DB:** production database and migrations; real master data import.
6. **UI/UX:** fixes from UAT.
7. **Dependencies:** Phases 1–5; GASCO IT provides the VM and network access.
8. **Testing:** UAT scripts with supervisors and drivers; restore drill; basic penetration checks (auth, IDOR, upload); load smoke test.
9. **Deliverables:** live pilot system, runbook, backup/restore procedure, training sessions, UAT sign-off.
10. **DoD:** UAT signed off; restore proven; drivers in the pilot actively submitting.
11. **Risks:** IT approval delays (the biggest schedule risk) → start the IT request during Phase 1; network access for phones → decide early.

**Complexity:** M (more organisational than technical).

---

#### Phase 7: OCR-Assisted Extraction
1. **Objective:** reduce typing and typing errors by pre-filling values from receipt and odometer photos.
2. **Business:** faster submissions, fewer errors, OCR-vs-driver mismatch as a signal.
3. **Technical:** OCR provider interface; benchmark PaddleOCR vs Tesseract (and optionally an anonymized cloud benchmark, with approval) on 50–100 real collected receipts; field parsers for liters, price, total, date, receipt no., station; Arabic-Indic digit normalisation; confidence thresholds; asynchronous processing in the worker; odometer digit reading evaluated separately (may prove unreliable, in which case it stays manual).
4. **Features:** OCR pre-fill in mobile (when online) and in the verification screen; low-confidence fields highlighted; OCR vs driver mismatch flag.
5. **DB:** `ocr_results`; `ocr_values` snapshot populated.
6. **UI/UX:** review screen highlighting fields to check (as in the prototype's "Review OCR draft").
7. **Dependencies:** Phase 6 (real receipts collected).
8. **Testing:** field-level accuracy report per engine on a labelled test set; regression test set kept in the repo (anonymized); processing time per image.
9. **Deliverables:** OCR module, evaluation report with measured accuracy, engine recommendation.
10. **DoD:** chosen engine meets an agreed per-field accuracy target (proposed ≥ 85% exact match for liters/total/date), **or** results are reported honestly and OCR scope is reduced with approval.
11. **Risks:** faded thermal or handwritten receipts → OCR stays *assistive*, the driver always confirms; CPU load → asynchronous queue and image downscaling.

**Complexity:** L (high uncertainty).

---

#### Phase 8: Management Dashboard & Reports
1. **Objective:** give management clear visibility of consumption and cost.
2. **Business:** dashboard items in brief §2C.
3. **Technical:** aggregation queries/views over verified data (with an option to include unverified data); caching if needed; Excel/PDF export through the worker; role-scoped data.
4. **Features:** KPI cards, trends (weekly/monthly), per-vehicle ranking, department comparison, cost/km, efficiency vs baseline, drill-down from KPI to transactions, downloadable reports.
5. **DB:** reporting views / materialised views; indexes as needed.
6. **UI/UX:** responsive dashboard; Arabic/English; print-friendly PDF.
7. **Dependencies:** Phase 4 (data model); Phase 6 (real data to validate against).
8. **Testing:** report totals reconciled against raw SQL and a spreadsheet; export file checks (Arabic rendering); performance at 10× pilot volume using generated data.
9. **Deliverables:** dashboard, report catalogue, export templates.
10. **DoD:** every KPI reconciles; managers review and accept the layout.
11. **Risks:** KPIs misread because data is unverified → show verification coverage on every view.

**Complexity:** M.

---

#### Phase 9: Anomaly Detection, Alerts & Notifications
1. **Objective:** detect possible fuel loss and data problems, and route them to people for review.
2. **Business:** FR-D and FR-E; measurable value via the confirmed-case rate.
3. **Technical:** rule engine with thresholds in `anomaly_rules`; scheduled and on-submit scans; per-vehicle robust baselines (median/MAD) after at least N valid segments; peer-group comparison; alert case workflow; in-app notifications; email digest (via the GASCO SMTP relay); templated weekly insight summary.
4. **Features:** D1–D10 and E1–E4.
5. **DB:** `anomaly_rules`, `alerts`; notification table.
6. **UI/UX:** alert queue, alert detail with evidence and photos, resolution form; alert widgets on the dashboard.
7. **Dependencies:** Phases 4 and 8; several weeks of real pilot data.
8. **Testing:** unit tests per rule on synthetic scenarios; replay against real pilot data; review of the first alert batch with supervisors to measure precision and tune thresholds.
9. **Deliverables:** analytics module, alert workflow, rule documentation (plain language: what each rule means and does not mean).
10. **DoD:** all rules tested; precision measured on real alerts and reported; no rule can trigger any action automatically.
11. **Risks:** alert fatigue from false positives → severity levels, tuning, and a "dismissed as false positive" status that feeds into tuning; employee-relations concerns → wording such as "needs review", not "fraud".

**Complexity:** L.

---

#### Phase 10: Hardening, Pilot Evaluation & Final Acceptance
1. **Objective:** close the pilot with evidence and a production-ready baseline.
2. **Business:** go/no-go decision for a wider rollout.
3. **Technical:** performance tuning; second security review; dependency updates; final backup drill; admin and operations documentation.
4. **Features:** fixes and minor improvements from pilot feedback (scope approved separately).
5. **DB:** index tuning; data retention settings.
6. **UI/UX:** polish from feedback.
7. **Dependencies:** all previous phases; pilot period finished.
8. **Testing:** full regression; acceptance test checklist against this plan; restore drill.
9. **Deliverables:** pilot evaluation report (adoption, data quality, OCR accuracy, alert precision, cost/consumption findings), final documentation set, rollout recommendations (with cost estimate for GPS, ERP and AD integration as options).
10. **DoD:** acceptance sign-off by the user / GASCO stakeholders.
11. **Risks:** too little data for firm conclusions → report confidence levels honestly.

**Complexity:** M.

## 5. Complexity and dependencies

```
P0 ─► P1 ─► P2 ─► P3 ─► P4 ─► P5 ─► P6 (go-live) ─┬─► P7 OCR ───────────┐
                                                   ├─► P8 Dashboard ─► P9 Anomaly ─► P10
                                                   └── (live data accumulates) ──────┘
```

| Phase | Complexity | Main dependency outside the codebase |
|---|---|---|
| 1 | M | Docker on dev machine |
| 2 | M | — |
| 3 | M | Real fleet list (plates, tank capacity, fuel types) |
| 4 | L | Agreed validation thresholds |
| 5 | L | Test Android devices; device policy |
| 6 | M | **GASCO IT: VM, TLS, network path for phones, SMTP** |
| 7 | L | 50–100 real receipts |
| 8 | M | Manager input on KPIs |
| 9 | L | Several weeks of pilot data |
| 10 | M | Stakeholder availability |

Phases 7 and 8 are independent of each other after Phase 6. They stay sequential under Rule 1 unless you authorise otherwise.

## 6. Decisions

**Resolved 2026-11-30:** the user approved Phase 1 ("ok") after the Phase 0 report asked them to confirm the recommendations. Decisions 1–6 were therefore taken as **accepted as recommended**: self-hosted, FastAPI + PostgreSQL, Flutter, web admin app, Arabic-first, company phones. Decisions 7–9 remain **open** and are needed by Phases 3–7.

**Open question (Phase 1), provisional answer in Phase 4:** are any pilot vehicles CNG or bi-fuel (petrol + CNG)? Single-fuel CNG vehicles are fully supported (m³/100 km). For bi-fuel vehicles the distance driven on each fuel is unknown, so per-fuel consumption is shown for information only and excluded from figures; cost per km over all fuels remains valid. **Needs user confirmation.**

Original list:

| # | Question | Recommendation |
|---|---|---|
| 1 | Hosting: is a GASCO Linux VM available, or is cloud acceptable? | Self-hosted GASCO VM |
| 2 | Backend stack: does GASCO IT mandate a stack (e.g. .NET / SQL Server / Oracle)? | Python FastAPI + PostgreSQL if no mandate |
| 3 | Mobile stack: Flutter, or React + Capacitor like the old APK? | Flutter |
| 4 | "Desktop application" built as a browser-based web app? | Yes, one web app |
| 5 | Driver app language | Arabic-first, English optional |
| 6 | Driver devices: company-issued Android phones or personal phones? | Company-issued (or MDM) |
| 7 | How is fuel paid today (fuel card / cash reimbursement / coupons)? | Needed to design receipts and reconciliation |
| 8 | Is "12 weeks" the pilot operating period or the development time? | Needed for scheduling |
| 9 | Can we obtain 30–50 sample (anonymized) receipts from pilot-area stations early? | Yes, as early as possible |

## 7. Main risks

| # | Risk | Type | Likelihood / Impact | Mitigation |
|---|---|---|---|---|
| R1 | IT/security approval for hosting and mobile network access is delayed | Operational | High / High | Raise the request during Phase 1; containerized stack fits any VM |
| R2 | Arabic thermal/handwritten receipts give poor OCR accuracy | Technical | High / Medium | OCR is assistive only; measured evaluation; manual entry always works |
| R3 | Low driver adoption or late submissions | Operational | Medium / High | < 90 s flow, Arabic UI, offline mode, training, supervisor follow-up, reminders |
| R4 | Photo reuse or manipulated odometer readings | Fraud | Medium / Medium | In-app camera only, hashing, capture metadata, consumption cross-checks |
| R5 | Too little data for statistical anomaly detection | Technical | High / Medium | Rule-based first; statistical rules only after N segments; no ML in the pilot |
| R6 | Alerts seen as accusations | Organisational | Medium / High | Neutral wording, human review, no automatic decisions, clear rule documentation |
| R7 | Data-protection non-compliance | Legal | Low (if self-hosted) / High | Self-hosting, access control, audit log, retention policy, no external processors |
| R8 | Wrong master data (tank capacity, fuel type, baseline) | Data | Medium / High | Admin-confirmed fields; import validation; early data review with fleet staff |
| R9 | Official fuel price changes mid-pilot | Data | Medium / Low | Effective-dated price table |
| R10 | Single developer / knowledge concentration | Project | Medium / Medium | Documentation required by Rule 6; tests; simple stack |
| R11 | Scope creep (GPS, ERP, maintenance) | Project | Medium / Medium | Rule 3: excluded unless approved |
| R12 | Windows dev environment friction (Docker/WSL2, Flutter toolchain) | Technical | Medium / Low | Setup guide in Phase 1; verified on this machine |
