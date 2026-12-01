# Validation Rules and Consumption Method

For fleet administrators and supervisors. Source code: `backend/app/services/validation.py`
and `backend/app/services/consumption.py`.

## 1. Lifecycle of a fuel record

```
driver / clerk submits ──> submitted ──────────────┐
                     └──> needs_review (warnings) ─┴─ verify ──> verified
              submitted / needs_review / verified ── reject (reason) ──> rejected
              submitted / needs_review / verified ── correct (reason) ──> submitted | needs_review
```

- The values the driver typed are kept unchanged (`driver_values`); corrections change the
  working values and are recorded with before/after and a reason.
- A corrected verified record must be verified again.
- Nobody verifies a record they entered themselves.
- If two people review the same record, the second is told it changed ("reload") instead
  of overwriting the first person's work.
- Re-sending the same submission (same `client_uuid`, e.g. after a lost connection) returns
  the existing record, so nothing is recorded twice.

## 2. Rules

Each rule has a **severity**: *information* (shown only), *review* (the record goes to
`needs_review`) or *block* (refused). Severity, thresholds and on/off are changed on
**Validation rules** in the web app (fleet administrators); every change is audited.

| Rule | Default | Threshold | Catches |
|---|---|---|---|
| Time in the future | Block | 10 min tolerance | Wrong phone clock, typing errors |
| Odometer below vehicle start | Review | — | Typos, wrong vehicle |
| Odometer out of order | Review | — | Lower than an earlier fill or higher than a later one |
| Odometer jump | Review | > max(1,500 km, 800 km × days) | Missing digits, extra digits |
| More than the tank holds | Review | +5 % | Filling another vehicle or jerrycans |
| Price differs from official | Review | ±2 % | Wrong price, inflated receipts |
| No official price | Information | — | Prices not yet entered |
| Total ≠ quantity × price | Review | max(1 EGP, 1 %) | Receipt reading errors, altered totals |
| Wrong fuel for vehicle | Review | — | Wrong selection, misuse |
| Possible duplicate | Review | ±3 h and ±5 % quantity | Same fill entered twice |
| Submitted late | Information | > 72 h | Backdated entries |
| Receipt data missing | Information | — | Receipt number, price or total missing |
| Driver not assigned | Review | — | Fills by someone not responsible for the vehicle |
| Vehicle not in service | Review | — | Fills for retired / maintenance vehicles |
| Photo missing | Information | receipt + odometer | Incomplete evidence |
| Photo used before | Review | identical file (SHA-256) | Re-using an old receipt photo |
| Near-identical photo | Review | ≤ 4 of 64 bits different | Re-saved or cropped copy of an old photo |

Hard duplicates (same receipt number, same station, same day) are refused outright by a
database rule; a rejected record does not block a corrected resubmission.

Photos: only JPEG/PNG/WebP (checked by content), max 10 MB. The original file is kept
unchanged as evidence; users see a copy without metadata. Only capture time and phone
make/model are stored from the metadata; location (GPS) is never stored.

## 3. Consumption (full-to-full method)

- A **period** runs from one *full-tank* fill to the next full-tank fill of the same vehicle.
- Fuel used in the period = everything filled **after** the start, up to and including the
  end (partial fills in between count). Distance = odometer at the end − at the start.
- **L/100 km = fuel ÷ distance × 100** (m³/100 km for natural gas).
- Rejected records are ignored; fills before the first or after the last full fill wait
  for the next full fill.
- The vehicle figure is **total fuel ÷ total distance** over periods that are valid **and
  fully verified**. Unverified periods are listed (marked) but do not move the figure.

A period is listed but excluded when:

| Note | Meaning |
|---|---|
| Odometer error | The odometer goes backwards or does not advance inside the period |
| Bi-fuel | The vehicle runs on two fuels (e.g. petrol + CNG); the distance per fuel is unknown, so per-fuel consumption cannot be measured from fills. Cost per km over all fuels remains valid (reports, Phase 8) |

Informational notes: *driver change* (reassignment during the period) and *not yet verified*.

## 4. Reconciliation

`docs/reconciliation/consumption-sample.xlsx` contains a reference vehicle (fake data:
8 fills, one rejected, partial fills) with every figure computed by spreadsheet formulas.
The same vehicle is a backend test (`tests/test_consumption.py`); both give
11.90 / 11.58 / 11.50 L/100 km per period and **11.63 L/100 km, 2,704.75 EGP,
1.803 EGP/km** overall. The dev seed loads the same history for vehicle `DEMO 1001`.
