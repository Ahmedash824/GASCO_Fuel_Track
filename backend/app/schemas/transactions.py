"""Request/response models for fuel transactions, validation rules and consumption."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.fleet import FuelTypeLiteral
from app.schemas.ocr import OcrInfo

FillLiteral = Literal["full", "partial"]
PaymentLiteral = Literal["fuel_card", "cash", "coupon", "other"]
StatusLiteral = Literal["submitted", "needs_review", "verified", "rejected"]
SeverityLiteral = Literal["info", "warning", "error"]


def _aware(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        raise ValueError("must include a timezone")
    return v


def _text(v: object) -> object:
    if isinstance(v, str):
        v = " ".join(v.split())
        return v or None
    return v


class _TxValues(BaseModel):
    fueled_at: datetime | None = None
    odometer_km: int | None = Field(default=None, gt=0, le=5_000_000)
    quantity: Decimal | None = Field(default=None, gt=0, le=5000, decimal_places=2)
    unit_price: Decimal | None = Field(default=None, gt=0, lt=1000, decimal_places=3)
    total_amount: Decimal | None = Field(default=None, ge=0, lt=10_000_000, decimal_places=2)
    fuel_type: FuelTypeLiteral | None = None
    fill_type: FillLiteral | None = None
    station_id: uuid.UUID | None = None
    station_name_raw: str | None = Field(default=None, max_length=200)
    receipt_no: str | None = Field(default=None, max_length=64)
    payment_method: PaymentLiteral | None = None

    @field_validator("fueled_at")
    @classmethod
    def _fueled_aware(cls, v: datetime | None) -> datetime | None:
        return _aware(v)

    @field_validator("station_name_raw", "receipt_no", mode="before")
    @classmethod
    def _clean(cls, v: object) -> object:
        return _text(v)


class TxCreate(_TxValues):
    client_uuid: uuid.UUID  # idempotency key: resending the same submission is harmless
    vehicle_id: uuid.UUID
    # Staff entering a paper receipt may name the driver; otherwise the driver assigned
    # to the vehicle at the fueling time is used. Ignored for drivers (always themselves).
    driver_id: uuid.UUID | None = None
    fueled_at: datetime
    odometer_km: int = Field(gt=0, le=5_000_000)
    quantity: Decimal = Field(gt=0, le=5000, decimal_places=2)
    fuel_type: FuelTypeLiteral
    fill_type: FillLiteral
    payment_method: PaymentLiteral = "fuel_card"
    submitted_at: datetime | None = None  # device clock, compared with the server clock

    @field_validator("submitted_at")
    @classmethod
    def _submitted_aware(cls, v: datetime | None) -> datetime | None:
        return _aware(v)


class TxCorrection(_TxValues):
    vehicle_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _no_null_required(self) -> Self:
        required = {
            "fueled_at",
            "odometer_km",
            "quantity",
            "fuel_type",
            "fill_type",
            "payment_method",
            "vehicle_id",
        }
        for name in self.model_fields_set & required:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        if not self.model_fields_set:
            raise ValueError("no changes")
        return self


class VersionIn(BaseModel):
    version: int = Field(ge=1)  # optimistic locking: the version the user was looking at


class VerifyIn(VersionIn):
    note: str | None = Field(default=None, max_length=500)


class RejectIn(VersionIn):
    reason: str = Field(min_length=3, max_length=500)


class CorrectIn(VersionIn):
    reason: str = Field(min_length=3, max_length=500)
    changes: TxCorrection


class FlagOut(BaseModel):
    code: str
    severity: SeverityLiteral
    details: dict[str, Any] = {}


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    mime: str
    size_bytes: int
    width: int | None
    height: int | None
    captured_at: datetime | None
    created_at: datetime


class TxOut(BaseModel):
    id: uuid.UUID
    client_uuid: uuid.UUID
    vehicle_id: uuid.UUID
    plate_no: str
    driver_id: uuid.UUID | None
    driver_name_ar: str | None
    submitted_by: uuid.UUID
    submitted_by_name_ar: str
    source: str
    fueled_at: datetime
    received_at: datetime
    odometer_km: int
    quantity: Decimal
    unit: str
    unit_price: Decimal | None
    total_amount: Decimal | None
    fuel_type: str
    fill_type: str
    station_id: uuid.UUID | None
    station_name_raw: str | None
    receipt_no: str | None
    payment_method: str
    status: StatusLiteral
    validation_flags: list[FlagOut]
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    rejection_reason: str | None
    version: int
    attachment_count: int = 0


class HistoryEntry(BaseModel):
    at: datetime
    action: str
    actor_id: uuid.UUID | None
    actor_name_ar: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    reason: str | None


class TxDetail(TxOut):
    driver_values: dict[str, Any]
    ocr_values: dict[str, Any] | None
    ocr: OcrInfo | None = None  # Phase 7: state of the receipt's OCR, None if never queued
    attachments: list[AttachmentOut]
    history: list[HistoryEntry]


class TxPage(BaseModel):
    items: list[TxOut]
    total: int


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    enabled: bool
    severity: SeverityLiteral
    params: dict[str, Any]
    description: str
    updated_at: datetime


class RuleUpdate(BaseModel):
    enabled: bool | None = None
    severity: SeverityLiteral | None = None
    params: dict[str, Any] | None = None


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fuel_stream: str
    start_tx_id: uuid.UUID
    end_tx_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    start_odometer_km: int
    end_odometer_km: int
    distance_km: int
    quantity: Decimal
    unit: str
    cost: Decimal | None
    per_100km: Decimal | None
    km_per_unit: Decimal | None
    cost_per_km: Decimal | None
    tx_count: int
    driver_count: int
    fully_verified: bool
    is_valid: bool
    issues: list[str]


class SummaryOut(BaseModel):
    fuel_stream: str
    unit: str
    segments: int
    valid_segments: int
    distance_km: int
    quantity: Decimal
    per_100km: Decimal | None
    cost: Decimal | None
    cost_per_km: Decimal | None
    baseline_per_100km: Decimal | None


class ConsumptionOut(BaseModel):
    vehicle_id: uuid.UUID
    summary: list[SummaryOut]
    segments: list[SegmentOut]
