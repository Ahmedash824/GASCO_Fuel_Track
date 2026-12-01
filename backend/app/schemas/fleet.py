"""Request/response models for fleet master data (Phase 3).

Validation here mirrors the database CHECK constraints so that bad input gets a clear
422 instead of a database error. The database remains the final guard.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.plates import PlateError, normalise_plate

FuelTypeLiteral = Literal["gasoline_80", "gasoline_92", "gasoline_95", "diesel", "cng"]
VehicleStatusLiteral = Literal["active", "maintenance", "inactive"]
RecordStatusLiteral = Literal["active", "inactive"]


def _strip(v: object) -> object:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


# ----------------------------------------------------------------------------- organisation


class OrgUnitCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    name_ar: str = Field(min_length=2, max_length=200)
    name_en: str = Field(min_length=2, max_length=200)

    @field_validator("code")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("name_ar", "name_en", mode="before")
    @classmethod
    def _names(cls, v: object) -> object:
        return _strip(v)


class OrgUnitUpdate(BaseModel):
    name_ar: str | None = Field(default=None, min_length=2, max_length=200)
    name_en: str | None = Field(default=None, min_length=2, max_length=200)
    status: RecordStatusLiteral | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> Self:
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class DepartmentCreate(OrgUnitCreate):
    cost_center: str | None = Field(default=None, max_length=64)


class DepartmentUpdate(OrgUnitUpdate):
    cost_center: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _no_nulls(self) -> Self:  # cost_center may be cleared
        for name in self.model_fields_set - {"cost_center"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class OrgUnitDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name_ar: str
    name_en: str
    status: str


class DepartmentDetail(OrgUnitDetail):
    cost_center: str | None


# ----------------------------------------------------------------------------- vehicles


class _VehicleFields(BaseModel):
    fleet_no: str | None = Field(default=None, max_length=32)
    make: str | None = Field(default=None, min_length=1, max_length=64)
    model: str | None = Field(default=None, min_length=1, max_length=64)
    model_year: int | None = Field(default=None, ge=1980, le=2100)
    fuel_type: FuelTypeLiteral | None = None
    secondary_fuel_type: FuelTypeLiteral | None = None
    tank_capacity_l: Decimal | None = Field(default=None, gt=0, le=2000, decimal_places=2)
    cng_capacity_m3: Decimal | None = Field(default=None, gt=0, le=99999, decimal_places=2)
    baseline_l_per_100km: Decimal | None = Field(default=None, gt=0, lt=200, decimal_places=2)
    department_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    initial_odometer_km: int | None = Field(default=None, ge=0, le=5_000_000)
    external_ref: str | None = Field(default=None, max_length=100)

    @field_validator("fleet_no", "make", "model", "external_ref", mode="before")
    @classmethod
    def _text(cls, v: object) -> object:
        return _strip(v)


def check_fuel_rules(fuel: str | None, secondary: str | None, tank: Decimal | None) -> None:
    """Same rules as the vehicles CHECK constraints."""
    if secondary is not None and secondary == fuel:
        raise ValueError("secondary_fuel_type must differ from fuel_type")
    liquid = fuel != "cng" or secondary is not None
    if liquid and tank is None:
        raise ValueError("tank_capacity_l is required for liquid-fuel vehicles")


class VehicleCreate(_VehicleFields):
    plate_no: str = Field(min_length=1, max_length=64)
    make: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=64)
    fuel_type: FuelTypeLiteral
    department_id: uuid.UUID
    area_id: uuid.UUID
    initial_odometer_km: int = Field(default=0, ge=0, le=5_000_000)

    @field_validator("plate_no")
    @classmethod
    def _plate(cls, v: str) -> str:
        try:
            return normalise_plate(v)
        except PlateError as exc:
            raise ValueError(f"invalid plate: {exc.code}") from exc

    @model_validator(mode="after")
    def _fuel(self) -> Self:
        check_fuel_rules(self.fuel_type, self.secondary_fuel_type, self.tank_capacity_l)
        return self


class VehicleUpdate(_VehicleFields):
    """Partial update. A plate correction (typo, or the vehicle was re-plated) keeps the
    vehicle's history because transactions reference the vehicle id; it is audited."""

    plate_no: str | None = Field(default=None, min_length=1, max_length=64)
    status: VehicleStatusLiteral | None = None

    @field_validator("plate_no")
    @classmethod
    def _plate(cls, v: str | None) -> str | None:
        if v is None:
            return None
        try:
            return normalise_plate(v)
        except PlateError as exc:
            raise ValueError(f"invalid plate: {exc.code}") from exc

    @model_validator(mode="after")
    def _no_null_required(self) -> Self:
        required = {
            "plate_no",
            "make",
            "model",
            "fuel_type",
            "department_id",
            "area_id",
            "initial_odometer_km",
            "status",
        }
        for name in self.model_fields_set & required:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class CurrentDriver(BaseModel):
    driver_id: uuid.UUID
    user_id: uuid.UUID
    employee_no: str
    full_name_ar: str
    full_name_en: str | None
    assigned_from: datetime


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    plate_no: str
    fleet_no: str | None
    make: str
    model: str
    model_year: int | None
    fuel_type: str
    secondary_fuel_type: str | None
    tank_capacity_l: Decimal | None
    cng_capacity_m3: Decimal | None
    baseline_l_per_100km: Decimal | None
    department_id: uuid.UUID
    area_id: uuid.UUID
    initial_odometer_km: int
    status: str
    external_ref: str | None
    current_driver: CurrentDriver | None = None


class VehiclePage(BaseModel):
    items: list[VehicleOut]
    total: int


# ----------------------------------------------------------------------------- assignments


class AssignmentCreate(BaseModel):
    driver_id: uuid.UUID
    # Default: now. Back-dating is allowed (initial load, late paperwork) but may not
    # overlap an existing period.
    assigned_from: datetime | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("assigned_from")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("assigned_from must include a timezone")
        return v


class AssignmentEnd(BaseModel):
    assigned_to: datetime | None = None  # default: now
    note: str | None = Field(default=None, max_length=500)

    @field_validator("assigned_to")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("assigned_to must include a timezone")
        return v


class AssignmentOut(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    plate_no: str
    driver_id: uuid.UUID
    employee_no: str
    full_name_ar: str
    full_name_en: str | None
    assigned_from: datetime
    assigned_to: datetime | None
    note: str | None


# ----------------------------------------------------------------------------- drivers


class DriverUpdate(BaseModel):
    license_no: str | None = Field(default=None, max_length=64)
    license_expiry: date | None = None

    @field_validator("license_no", mode="before")
    @classmethod
    def _lic(cls, v: object) -> object:
        v = _strip(v)
        return v.upper() if isinstance(v, str) else v


class DriverOut(BaseModel):
    id: uuid.UUID  # driver profile id (used by assignments)
    user_id: uuid.UUID
    employee_no: str
    full_name_ar: str
    full_name_en: str | None
    phone: str | None
    department_id: uuid.UUID | None
    area_id: uuid.UUID | None
    user_status: str
    license_no: str | None
    license_expiry: date | None
    current_vehicle_id: uuid.UUID | None
    current_plate_no: str | None


class DriverPage(BaseModel):
    items: list[DriverOut]
    total: int


# ----------------------------------------------------------------------------- stations


class StationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    brand: str | None = Field(default=None, max_length=100)
    area_id: uuid.UUID | None = None
    address: str | None = Field(default=None, max_length=500)

    @field_validator("name", "brand", "address", mode="before")
    @classmethod
    def _text(cls, v: object) -> object:
        v = _strip(v)
        return " ".join(v.split()) if isinstance(v, str) else v


class StationUpdate(StationCreate):
    name: str | None = Field(default=None, min_length=2, max_length=200)  # type: ignore[assignment]
    status: RecordStatusLiteral | None = None

    @model_validator(mode="after")
    def _no_null_required(self) -> Self:
        for name in self.model_fields_set & {"name", "status"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class StationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    brand: str | None
    area_id: uuid.UUID | None
    address: str | None
    status: str


# ----------------------------------------------------------------------------- fuel prices


class FuelPriceCreate(BaseModel):
    fuel_type: FuelTypeLiteral
    unit_price: Decimal = Field(gt=0, lt=1000, decimal_places=3)
    effective_from: date
    source_note: str | None = Field(default=None, max_length=500)


class FuelPriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fuel_type: str
    unit_price: Decimal
    effective_from: date
    effective_to: date | None
    source_note: str | None


# ----------------------------------------------------------------------------- imports


class ImportIssue(BaseModel):
    row: int  # line number in the file as shown by Excel (the header is line 1)
    column: str | None
    code: str
    detail: str | None = None


class ImportResult(BaseModel):
    kind: Literal["vehicles", "drivers", "assignments"]
    dry_run: bool
    rows: int
    valid_rows: int
    imported: int
    errors: list[ImportIssue]
    encoding: str
    delimiter: str
