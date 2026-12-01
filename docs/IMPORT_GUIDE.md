# Loading the Pilot Fleet from CSV

For fleet administrators. Web app: **Import** (استيراد). Only data of your own department
can be imported.

## 1. Order

1. Create the department and operational area once in **Reference data** (their **codes**
   are used in the files).
2. Import **vehicles**, then **drivers**, then **assignments**.
3. Give each driver a one-time password: **Users → ⋯ → Reset password**, when handing over the phone.
   Imported drivers have **no password** until then, so no password list is ever created.

## 2. How a file is processed

- **Check file** runs every row through the real rules and shows problems per line
  (line numbers as in Excel; the header is line 1). Nothing is saved.
- **Import** is offered only when every row is valid, and is all-or-nothing.
- Accepted files: Excel "CSV UTF-8", Arabic Excel "CSV" (Windows-1256), Excel "Unicode Text";
  comma, semicolon or tab separated; max 2 MB / 2000 rows.
- Arabic-Indic digits (٠١٢٣) and the Arabic decimal separator (٫) are accepted, as is a decimal comma (`41,5`).
- Dates: `YYYY-MM-DD` or `DD/MM/YYYY`. Times (assignments): `YYYY-MM-DD HH:MM`, **Cairo time**.

## 3. Columns

Templates: `docs/templates/fueltrack-*-template.csv` (also downloadable in the app).
Fake worked examples for the demo department: `docs/templates/examples/`.
Required columns are in **bold**.

### Vehicles
| Column | Notes |
|---|---|
| **plate_no** | Arabic letters + digits in any spelling (`أ ب ج ١٢٣٤`, `ا-ب-ج 1234`); stored as `ا ب ج 1234`. Two spellings of the same plate are reported as a duplicate |
| **make**, **model** | |
| **fuel_type** | `gasoline_80`, `gasoline_92`, `gasoline_95`, `diesel`, `cng`, or Arabic: `بنزين 92`, `سولار`, `غاز طبيعي` |
| **department_code**, **area_code** | Codes from Reference data |
| fleet_no | Internal fleet number (unique) |
| model_year | 1980–2100 |
| secondary_fuel_type | Bi-fuel vehicles; must differ from fuel_type |
| tank_capacity_l | **Required for liquid fuel** (confirmed value, used to catch over-tank fills) |
| cng_capacity_m3, baseline_l_per_100km, initial_odometer_km, external_ref | Optional |

### Drivers
| Column | Notes |
|---|---|
| **employee_no** | Sign-in identifier (letters, digits, `-`) |
| **full_name_ar** | |
| **department_code** | |
| full_name_en, phone, email, area_code | Optional |
| license_no | Unique |
| license_expiry | Date; expired / expiring-in-30-days licences are flagged on the Drivers page |

### Assignments
| Column | Notes |
|---|---|
| **plate_no** | Any spelling |
| **employee_no** | A driver of the same department |
| **assigned_from** | Date or date + time (Cairo). Rows for the same vehicle must be in date order: a later row hands the vehicle over and closes the previous period |
| note | Optional |

## 4. Common problems

| Message | Fix |
|---|---|
| Unknown columns / required columns missing | Start from the template; do not rename headers |
| Not a CSV text file | In Excel use *Save As → CSV UTF-8* (not .xlsx) |
| Plate has more than 4 letters / no digits | Check the plate; one vehicle per row |
| A vehicle with this plate already exists | Already imported, or the same plate twice in the file |
| Department of another administrator | You can only import into your own department |
| The start is before the current holder's start | Sort assignment rows by date |
