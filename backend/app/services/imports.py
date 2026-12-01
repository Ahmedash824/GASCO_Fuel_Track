"""CSV import of the pilot fleet: vehicles, drivers, assignments.

How it works
- The file is decoded as UTF-8 (with or without the BOM Excel adds), UTF-16 with a BOM
  (Excel "Unicode Text") or, failing those, Windows-1256 (Arabic Excel "CSV").
  Delimiter: comma, semicolon or tab, detected from the header line (Arabic-locale Excel
  uses semicolons).
- Every row is executed through the same service functions as the API, each in its own
  SAVEPOINT, so one bad row is reported without stopping the others.
- The whole file runs inside an outer SAVEPOINT. A dry run always rolls it back; a real
  import rolls it back if ANY row failed (all-or-nothing). A dry run therefore reports
  exactly what the real import would do, including database constraint violations.
- Drivers are created WITHOUT a password: an administrator issues a one-time password
  per driver (Users -> Reset password), so no password list ever exists.
"""

import codecs
import csv
import io
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.plates import PlateError, normalise_digits, normalise_plate
from app.models import Department, DriverProfile, OperationalArea, User, Vehicle
from app.models.identity import Role
from app.schemas.fleet import ImportIssue, ImportResult, VehicleCreate
from app.schemas.users import UserCreate
from app.services import audit
from app.services.fleet import FleetRuleError, assign_driver, create_vehicle
from app.services.users import UserRuleError, create_user

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 2000


class ImportFileError(Exception):
    """The file as a whole is unusable (encoding, header, size)."""

    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail


class RowError(Exception):
    def __init__(self, code: str, column: str | None = None, detail: str | None = None):
        super().__init__(code)
        self.code = code
        self.column = column
        self.detail = detail


# ----------------------------------------------------------------------------- columns

COLUMNS: dict[str, tuple[list[str], list[str]]] = {
    # kind: (required, optional)
    "vehicles": (
        ["plate_no", "make", "model", "fuel_type", "department_code", "area_code"],
        [
            "fleet_no",
            "model_year",
            "secondary_fuel_type",
            "tank_capacity_l",
            "cng_capacity_m3",
            "baseline_l_per_100km",
            "initial_odometer_km",
            "external_ref",
        ],
    ),
    "drivers": (
        ["employee_no", "full_name_ar", "department_code"],
        ["full_name_en", "phone", "email", "area_code", "license_no", "license_expiry"],
    ),
    "assignments": (["plate_no", "employee_no", "assigned_from"], ["note"]),
}

EXAMPLES: dict[str, list[str]] = {
    "vehicles": [
        "ا ب ج 1234",
        "Toyota",
        "Hilux",
        "diesel",
        "OPS",
        "AREA1",
        "F-001",
        "2021",
        "",
        "80",
        "",
        "11.5",
        "45210",
        "",
    ],
    "drivers": [
        "12345",
        "محمد أحمد علي",
        "OPS",
        "Mohamed Ahmed Ali",
        "01001234567",
        "",
        "AREA1",
        "L-998877",
        "2027-06-30",
    ],
    "assignments": ["ا ب ج 1234", "12345", "2026-12-01 08:00", "initial assignment"],
}


def template_csv(kind: str) -> str:
    required, optional = COLUMNS[kind]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(required + optional)
    writer.writerow(EXAMPLES[kind])
    return "﻿" + out.getvalue()  # BOM: Excel then opens Arabic text correctly


# ----------------------------------------------------------------------------- parsing

# Values accepted for fuel_type, besides the codes themselves.
FUEL_ALIASES = {
    "سولار": "diesel",
    "ديزل": "diesel",
    "بنزين 80": "gasoline_80",
    "بنزين 92": "gasoline_92",
    "بنزين 95": "gasoline_95",
    "80": "gasoline_80",
    "92": "gasoline_92",
    "95": "gasoline_95",
    "غاز": "cng",
    "غاز طبيعي": "cng",
    "cng": "cng",
}


def decode(data: bytes) -> tuple[str, str]:
    if len(data) > MAX_BYTES:
        raise ImportFileError("file_too_large")
    if not data.strip():
        raise ImportFileError("empty_file")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        # Excel "Unicode Text" export: UTF-16 with a BOM, tab-separated.
        try:
            return data.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            raise ImportFileError("unknown_encoding") from None
    if b"\x00" in data:
        # Binary file (e.g. .xlsx renamed to .csv) or UTF-16 without a BOM. cp1256 would
        # "decode" it into garbage, so refuse clearly instead.
        raise ImportFileError("unknown_encoding")
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ImportFileError("unknown_encoding")


def parse(kind: str, data: bytes) -> tuple[list[tuple[int, dict[str, str]]], str, str]:
    """Return ([(line number, row)], encoding, delimiter)."""
    text, encoding = decode(data)
    header_line = text.splitlines()[0]
    delimiter = max(",;\t", key=header_line.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        raise ImportFileError("empty_file") from None
    columns = [re.sub(r"\s+", "_", h.strip().lower()) for h in header]

    required, optional = COLUMNS[kind]
    unknown = [c for c in columns if c and c not in required + optional]
    if unknown:
        raise ImportFileError("unknown_columns", ", ".join(unknown))
    missing = [c for c in required if c not in columns]
    if missing:
        raise ImportFileError("missing_columns", ", ".join(missing))
    if len(set(columns)) != len(columns):
        raise ImportFileError("duplicate_columns")

    rows: list[tuple[int, dict[str, str]]] = []
    for line_no, values in enumerate(reader, start=2):  # header is line 1
        if not any(v.strip() for v in values):
            continue
        if len(values) > len(columns):
            raise ImportFileError("too_many_values", f"line {line_no}")
        rows.append((line_no, {c: v.strip() for c, v in zip(columns, values, strict=False)}))
        if len(rows) > MAX_ROWS:
            raise ImportFileError("too_many_rows", str(MAX_ROWS))
    if not rows:
        raise ImportFileError("no_rows")
    return rows, encoding, delimiter


def _opt(row: dict[str, str], key: str) -> str | None:
    value = row.get(key, "").strip()
    return value or None


def _number(row: dict[str, str], key: str) -> str | None:
    """Arabic-Indic digits, Arabic decimal separator and a lone decimal comma accepted."""
    value = _opt(row, key)
    if value is None:
        return None
    value = normalise_digits(value).replace("٫", ".").replace("٬", "").replace(" ", "")
    if "," in value and "." not in value:
        value = value.replace(",", ".")
    try:
        Decimal(value)
    except InvalidOperation:
        raise RowError("invalid_number", key) from None
    return value


def _date(value: str, column: str) -> date:
    value = normalise_digits(value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise RowError("invalid_date", column, "use YYYY-MM-DD or DD/MM/YYYY")


def _datetime(value: str, column: str) -> datetime:
    """Local Cairo time when no timezone is given (what an administrator means)."""
    value = normalise_digits(value).strip()
    tz = ZoneInfo(get_settings().display_timezone)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return datetime.combine(_date(value, column), datetime.min.time(), tzinfo=tz)


def _fuel(value: str | None) -> str | None:
    if value is None:
        return None
    key = " ".join(normalise_digits(value).lower().split())
    return FUEL_ALIASES.get(key, key)


class _Lookup:
    """Per-import caches for code -> id lookups."""

    def __init__(self, db: Session):
        self.db = db
        self._departments: dict[str, uuid.UUID | None] = {}
        self._areas: dict[str, uuid.UUID | None] = {}

    def department(self, code: str | None, column: str = "department_code") -> uuid.UUID:
        if not code:
            raise RowError("required", column)
        code = code.upper()
        if code not in self._departments:
            self._departments[code] = self.db.scalars(
                select(Department.id).where(Department.code == code)
            ).first()
        found = self._departments[code]
        if found is None:
            raise RowError("unknown_department", column, code)
        return found

    def area(self, code: str | None, column: str = "area_code") -> uuid.UUID | None:
        if not code:
            return None
        code = code.upper()
        if code not in self._areas:
            self._areas[code] = self.db.scalars(
                select(OperationalArea.id).where(OperationalArea.code == code)
            ).first()
        found = self._areas[code]
        if found is None:
            raise RowError("unknown_area", column, code)
        return found


# ----------------------------------------------------------------------------- row handlers


def _vehicle_row(
    db: Session, actor: User, row: dict[str, str], lk: _Lookup, ip: str | None
) -> None:
    area_id = lk.area(_opt(row, "area_code"))
    if area_id is None:
        raise RowError("required", "area_code")
    payload = {
        "plate_no": row.get("plate_no", ""),
        "fleet_no": _opt(row, "fleet_no"),
        "make": _opt(row, "make"),
        "model": _opt(row, "model"),
        "model_year": _number(row, "model_year"),
        "fuel_type": _fuel(_opt(row, "fuel_type")),
        "secondary_fuel_type": _fuel(_opt(row, "secondary_fuel_type")),
        "tank_capacity_l": _number(row, "tank_capacity_l"),
        "cng_capacity_m3": _number(row, "cng_capacity_m3"),
        "baseline_l_per_100km": _number(row, "baseline_l_per_100km"),
        "department_id": lk.department(_opt(row, "department_code")),
        "area_id": area_id,
        "initial_odometer_km": _number(row, "initial_odometer_km") or 0,
        "external_ref": _opt(row, "external_ref"),
    }
    data = VehicleCreate.model_validate(payload).model_dump()
    create_vehicle(db, actor=actor, data=data, ip=ip)


def _driver_row(db: Session, actor: User, row: dict[str, str], lk: _Lookup, ip: str | None) -> None:
    payload = {
        "employee_no": normalise_digits(row.get("employee_no", "")),
        "full_name_ar": _opt(row, "full_name_ar"),
        "full_name_en": _opt(row, "full_name_en"),
        "phone": normalise_digits(_opt(row, "phone") or "") or None,
        "email": _opt(row, "email"),
        "role": "driver",
        "department_id": lk.department(_opt(row, "department_code")),
        "area_id": lk.area(_opt(row, "area_code")),
        "initial_password": "-",  # placeholder for validation only; never stored
    }
    data = UserCreate.model_validate(payload).model_dump(exclude={"initial_password"})
    license_no = _opt(row, "license_no")
    expiry_raw = _opt(row, "license_expiry")
    expiry = _date(expiry_raw, "license_expiry") if expiry_raw else None
    if license_no:
        license_no = license_no.upper()
        if db.scalars(
            select(DriverProfile.id).where(DriverProfile.license_no == license_no)
        ).first():
            raise RowError("license_taken", "license_no", license_no)

    user = create_user(db, actor=actor, data=data, initial_password=None, ip=ip)
    profile = db.scalars(select(DriverProfile).where(DriverProfile.user_id == user.id)).one()
    profile.license_no = license_no
    profile.license_expiry = expiry
    db.flush()


def _assignment_row(
    db: Session, actor: User, row: dict[str, str], lk: _Lookup, ip: str | None
) -> None:
    try:
        plate = normalise_plate(row.get("plate_no", ""))
    except PlateError as exc:
        raise RowError(f"plate_{exc.code}", "plate_no") from None
    vehicle = db.scalars(select(Vehicle).where(Vehicle.plate_no == plate)).first()
    if vehicle is None:
        raise RowError("unknown_vehicle", "plate_no", plate)
    employee_no = normalise_digits(row.get("employee_no", "")).strip().upper()
    found = db.execute(
        select(DriverProfile)
        .join(User, User.id == DriverProfile.user_id)
        .where(User.employee_no == employee_no, User.role == Role.DRIVER)
    ).scalar_one_or_none()
    if found is None:
        raise RowError("unknown_driver", "employee_no", employee_no)
    start = _datetime(row.get("assigned_from", ""), "assigned_from")
    assign_driver(
        db,
        actor=actor,
        vehicle=vehicle,
        driver=found,
        assigned_from=start,
        note=_opt(row, "note"),
        ip=ip,
    )


HANDLERS: dict[str, Callable[[Session, User, dict[str, str], _Lookup, str | None], None]] = {
    "vehicles": _vehicle_row,
    "drivers": _driver_row,
    "assignments": _assignment_row,
}


# ----------------------------------------------------------------------------- run


# Business-rule codes -> the CSV column the user has to fix.
RULE_COLUMNS = {
    "plate_taken": "plate_no",
    "fleet_no_taken": "fleet_no",
    "employee_no_taken": "employee_no",
    "email_taken": "email",
    "license_taken": "license_no",
    "forbidden": "department_code",  # the row belongs to another department
    "unknown_department": "department_code",
    "unknown_area": "area_code",
    "area_required": "area_code",
    "department_required": "department_code",
    "invalid_fuel_configuration": "tank_capacity_l",
}

_PLATE_ERROR = re.compile(r"invalid plate: (\w+)")


def _issues_from_validation(line_no: int, exc: ValidationError) -> list[ImportIssue]:
    issues = []
    for err in exc.errors():
        loc = err.get("loc") or ()
        column = str(loc[0]) if loc else None
        column = {"department_id": "department_code", "area_id": "area_code"}.get(
            column or "", column
        )
        message = err["msg"].removeprefix("Value error, ")
        plate = _PLATE_ERROR.search(message)
        if plate:  # translated by the UI: imports.issues.plate_<code>
            issues.append(
                ImportIssue(row=line_no, column="plate_no", code=f"plate_{plate.group(1)}")
            )
            continue
        issues.append(ImportIssue(row=line_no, column=column, code="invalid_value", detail=message))
    return issues


def run_import(
    db: Session, *, kind: str, data: bytes, actor: User, dry_run: bool, ip: str | None
) -> ImportResult:
    rows, encoding, delimiter = parse(kind, data)
    handler = HANDLERS[kind]
    lookup = _Lookup(db)
    errors: list[ImportIssue] = []
    ok = 0

    outer = db.begin_nested()
    for line_no, row in rows:
        try:
            with db.begin_nested():
                handler(db, actor, row, lookup, ip)
            ok += 1
        except RowError as exc:
            errors.append(
                ImportIssue(row=line_no, column=exc.column, code=exc.code, detail=exc.detail)
            )
        except ValidationError as exc:
            errors.extend(_issues_from_validation(line_no, exc))
        except (FleetRuleError, UserRuleError) as exc:
            errors.append(
                ImportIssue(row=line_no, column=RULE_COLUMNS.get(exc.code), code=exc.code)
            )

    imported = 0
    if dry_run or errors:
        outer.rollback()
    else:
        outer.commit()
        imported = ok
        audit.record(
            db,
            action="import.commit",
            entity="import",
            entity_id=kind,
            actor=actor,
            after={"kind": kind, "rows": len(rows), "encoding": encoding},
            ip=ip,
        )
    return ImportResult(
        kind=kind,
        dry_run=dry_run,
        rows=len(rows),
        valid_rows=ok,
        imported=imported,
        errors=errors,
        encoding=encoding,
        delimiter={"\t": "tab"}.get(delimiter, delimiter),
    )
