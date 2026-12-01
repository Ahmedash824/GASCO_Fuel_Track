# FuelTrack — User Acceptance Test Scripts (pilot)

## How to run these tests

- Run on the **pilot server**, after `RUNBOOK.md` §2. Use the release APK on real pilot phones.
- Each script is run by a person in that role, watched by the project lead.
- For each step, write **P** (pass) or **F** (fail, with a note) in the result column.
- Any F is fixed and re-tested before sign-off.

**Test data:**

- One test vehicle `UAT 1` (diesel, 80 L tank) assigned to test driver `UAT-D1`.
- A second driver `UAT-D2` who is **not** assigned to it.
- Accounts for one supervisor, one fleet admin and one manager in the same area.
- Delete nothing afterwards: reject the UAT fills, then mark the UAT accounts and vehicle
  inactive.

---

## UAT-1 Driver: sign-in and first fill (phone, online)

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Open the app, sign in as `UAT-D1` with the temporary password | Asked to set a new password | |
| 2 | Set a new password of 12+ characters | Home screen shows `UAT 1`, in Arabic, right-to-left | |
| 3 | Tap **New fill**. Photograph the pump receipt, then the odometer | Both photos appear, with framing guides | |
| 4 | Enter odometer, litres and amount from the receipt; choose **Full** and submit | "Saved"; the fill appears in history as *sending* and then *sent* | |
| 5 | Supervisor opens the web queue | The fill is there, with both photos readable | |

## UAT-2 Driver: no network

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Turn on airplane mode, then record a fill with photos | Saved on the phone; history shows *waiting* | |
| 2 | Close the app completely and reopen it | The fill is still there; signing in works offline | |
| 3 | Turn airplane mode off | Within about a minute the fill shows *sent*; it appears exactly **once** on the web | |

## UAT-3 Driver: mistakes the system must catch

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Submit an odometer **lower** than the previous fill | Accepted, but flagged *odometer went backwards*, status *needs review* | |
| 2 | Submit 120 L for the 80 L tank | Flagged *over tank capacity* | |
| 3 | Submit the **same receipt photo** again on a new fill | Flagged *photo already used* | |
| 4 | Sign in as `UAT-D2` | `UAT 1` is **not** offered | |

## UAT-4 Supervisor: verification

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Open **Transactions**, filter *needs review* | The UAT-3 fills are listed, each with the reason | |
| 2 | Open one; zoom both photos and compare them to the entered values | Photos are readable; the flags are explained | |
| 3 | Correct the odometer with a reason and verify | Saved; history shows old value → new value, who changed it and why | |
| 4 | Reject a fill with a reason | Status *rejected*; the driver sees it in their history | |
| 5 | Try to verify without a reason after changing a value | Refused, with a message asking for the reason | |
| 6 | Two supervisors edit the same fill at once | The second save is refused with "changed by someone else" | |

## UAT-5 Fleet admin: master data

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Import the real vehicle CSV with a **dry run** | Errors listed per row; nothing saved | |
| 2 | Fix the errors and import | Counts match the file; plates appear in the standard format | |
| 3 | Reassign `UAT 1` to `UAT-D2` | `UAT-D2`'s phone shows it after a refresh; `UAT-D1`'s phone no longer does | |
| 4 | Revoke `UAT-D1`'s phone (Users → Devices) | That phone returns to sign-in at its next action | |
| 5 | Reset `UAT-D1`'s password | Old sessions end; sign-in asks for a new password | |

## UAT-6 Manager: consumption

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Open `UAT 1` → consumption after two verified **full** fills | L/100 km shown; it matches a hand calculation: litres of the 2nd fill ÷ km between the two × 100 | |
| 2 | Try to edit a fill or a rule | Not possible: the manager role is read-only | |

## UAT-7 Administration and recovery (IT)

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Run `security_smoke.py` (`RUNBOOK.md` §8) | `29/29 checks passed` | |
| 2 | Run a manual backup; restore it onto the drill stack (`RUNBOOK.md` §5.3) | Record counts and photos match | |
| 3 | Stop the API container | Phones keep queueing fills; the web shows a connection error; nothing is lost after restart | |
| 4 | `systemctl list-timers` | `fueltrack-backup.timer` is scheduled for the next 02:00 | |

---

## Sign-off

| Role | Name | Result (all P / open items) | Signature | Date |
|---|---|---|---|---|
| Fleet manager (business owner) | | | | |
| Supervisor | | | | |
| Driver representative | | | | |
| GASCO IT | | | | |
| Project lead | | | | |

Go-live is approved when every script has passed, or each open item has an agreed workaround
and date.
