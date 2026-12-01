# Driver App: Real-Device Test Script (Phase 5 Definition of Done)

These checks need a real Android phone and cannot be run on the build machine. Use a
**low-end** phone similar to the ones drivers will get, the dev stack, and demo data.

## Preparation

1. On the PC: `docker compose up -d`, then `docker compose run --rm api python -m scripts.seed_dev`.
2. Find the PC's Wi-Fi IP (`ipconfig`), e.g. `192.168.1.20`. Phone and PC on the same Wi-Fi.
   (Windows firewall: allow inbound TCP 8080, and in `.env` the web port is bound to
   127.0.0.1 by default: for this test bind it to the LAN IP, then revert.)
3. Build the debug APK with that address (docs/MOBILE_RELEASE.md §3) and install it.
4. Sign in as `DEMO-D01` / `Demo-Password-2026`.

Record each result (pass/fail + notes) in TESTING_REPORT.md, Phase 5.

| # | Test | Steps | Expected |
|---|---|---|---|
| 1 | Camera only | Record fuel → tap the receipt tile | Full-screen camera with a white frame and guidance; no gallery option |
| 2 | Online fill | Take both photos, enter odometer/quantity, Save | Back on home; cloud icon shows 1 then ✓; web app shows the record with both photos |
| 3 | Instant hints | Type an odometer lower than the last one; type 90 L | Yellow hints appear before saving |
| 4 | Airplane mode | Turn on airplane mode; record 2 fills | "No connection" banner; cloud badge shows 2; fills survive closing and reopening the app |
| 5 | Back online | Turn airplane mode off; open the app | Badge goes to 0 within a minute; 2 records on the web, each once |
| 6 | Duplicate on retry | Save a fill and immediately turn on airplane mode while it uploads; turn it off after 1 minute | Exactly one record on the web (no duplicate) |
| 7 | Slow network | Developer options → network speed, or a weak-signal spot; record a fill | Fill is sent eventually; no duplicates; app stays usable |
| 8 | Refused fill | Record a fill with the same receipt number and station as an earlier one | Red "needs attention" banner; reason shown in My fills; can be removed |
| 9 | Session end | In the web app, lock DEMO-D01 or revoke the phone; open the app | Asked to sign in again; unsent fills are kept |
| 10 | Wrong phone clock | Set the phone time 30 min ahead; open the form | Clock warning shown |
| 11 | Arabic / RTL | Use the phone in Arabic | All screens right-to-left, Arabic text correct |

## Usability test (2–3 drivers)

For each driver, without help after a 2-minute introduction:

1. Time from tapping **Record fuel** to the "Saved" message, for 3 fills each.
2. Note where they hesitate or ask questions.
3. Ask: what was unclear? Would you use it at every fill?

Target (plan DoD): **median under 90 seconds**. Record times and feedback in
TESTING_REPORT.md; feed improvements back before go-live (Phase 6).
