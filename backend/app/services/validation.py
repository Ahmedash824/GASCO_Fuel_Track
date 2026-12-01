"""Synchronous validation of fuel transactions.

Each rule looks at one transaction in the context of its vehicle (neighbouring fills,
official price, tank size, assignment, photos) and returns a flag. Severity and
thresholds come from the `validation_rules` table, so they can be tuned during the pilot
without a code change:

  info     shown to the verifier only
  warning  the transaction goes to `needs_review`
  error    the submission is refused (422)

Flags never change the submitted values. They are stored on the transaction
(`validation_flags`) and recomputed whenever the transaction or a neighbour changes.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Attachment,
    FuelPrice,
    FuelTransaction,
    ValidationRule,
    Vehicle,
    VehicleAssignment,
)
from app.models.analytics import Severity
from app.models.fleet import VehicleStatus
from app.models.transactions import TransactionStatus

CAIRO = ZoneInfo("Africa/Cairo")

# code: (default severity, default params, description). Migration 0004 seeds the same
# values; after that the database is authoritative.
RULE_DEFAULTS: dict[str, tuple[str, dict[str, Any], str]] = {
    "FUTURE_DATE": (
        "error",
        {"tolerance_minutes": 10},
        "Fueling time is in the future (device clock wrong or typing error).",
    ),
    "ODO_BELOW_INITIAL": (
        "warning",
        {},
        "Odometer is below the vehicle's recorded starting odometer.",
    ),
    "ODO_ROLLBACK": (
        "warning",
        {},
        "Odometer is lower than an earlier fill, or higher than a later fill.",
    ),
    "ODO_JUMP": (
        "warning",
        {"max_km_per_day": 800, "min_km": 1500},
        "Distance since the previous fill is implausibly large for the time elapsed.",
    ),
    "OVER_TANK": (
        "warning",
        {"tolerance_pct": 5},
        "Quantity exceeds the tank (or CNG) capacity.",
    ),
    "PRICE_MISMATCH": (
        "warning",
        {"tolerance_pct": 2},
        "Unit price differs from the official price on the fueling date.",
    ),
    "NO_OFFICIAL_PRICE": (
        "info",
        {},
        "No official price is recorded for this fuel on the fueling date.",
    ),
    "TOTAL_MISMATCH": (
        "warning",
        {"tolerance_pct": 1, "tolerance_abs": 1.0},
        "Total amount is not quantity × unit price.",
    ),
    "FUEL_TYPE_MISMATCH": (
        "warning",
        {},
        "Fuel type is not one the vehicle uses.",
    ),
    "POSSIBLE_DUPLICATE": (
        "warning",
        {"window_hours": 3, "quantity_tolerance_pct": 5},
        "Another fill of the same vehicle with a similar quantity shortly before or after.",
    ),
    "LATE_SUBMISSION": (
        "info",
        {"max_hours": 72},
        "Submitted long after the fueling time.",
    ),
    "MISSING_RECEIPT_DATA": (
        "info",
        {},
        "Receipt number, unit price or total is missing.",
    ),
    "DRIVER_NOT_ASSIGNED": (
        "warning",
        {},
        "The driver was not assigned to this vehicle at the fueling time.",
    ),
    "VEHICLE_NOT_ACTIVE": ("warning", {}, "The vehicle is in maintenance or retired."),
    "MISSING_PHOTOS": (
        "info",
        {"required": ["receipt", "odometer"]},
        "Receipt or odometer photo is missing.",
    ),
    "PHOTO_REUSED": (
        "warning",
        {},
        "An identical photo is attached to another transaction.",
    ),
    "PHOTO_SIMILAR": (
        "warning",
        {"max_distance": 4},
        "A near-identical photo is attached to another transaction.",
    ),
    # Phase 7. Seeded as "info" until OCR accuracy is measured on real receipts.
    "OCR_MISMATCH": (
        "info",
        {
            "min_confidence": 0.85,
            "tolerance_pct": 2,
            "fields": ["quantity", "unit_price", "total_amount", "receipt_no", "fueled_date"],
        },
        "A value differs from what OCR read on the receipt photo "
        "(only confident OCR readings are compared).",
    ),
}


@dataclass
class Flag:
    code: str
    severity: str
    details: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity, "details": self.details}


@dataclass
class Rules:
    rows: dict[str, ValidationRule]

    def active(self, code: str) -> ValidationRule | None:
        rule = self.rows.get(code)
        return rule if rule is not None and rule.enabled else None

    def param(self, code: str, name: str) -> Any:
        rule = self.rows.get(code)
        if rule is not None and name in rule.params:
            return rule.params[name]
        return RULE_DEFAULTS[code][1][name]


def load_rules(db: Session) -> Rules:
    return Rules({r.code: r for r in db.scalars(select(ValidationRule))})


def _pct_diff(a: Decimal, b: Decimal) -> Decimal:
    return abs(a - b) / b * 100 if b else Decimal(0)


def _neighbours(
    db: Session, tx: FuelTransaction
) -> tuple[FuelTransaction | None, FuelTransaction | None]:
    """Previous and next non-rejected fills of the same vehicle, by fueling time."""
    base = select(FuelTransaction).where(
        FuelTransaction.vehicle_id == tx.vehicle_id,
        FuelTransaction.id != tx.id,
        FuelTransaction.status != TransactionStatus.REJECTED,
    )
    prev = db.scalars(
        base.where(FuelTransaction.fueled_at <= tx.fueled_at)
        .order_by(FuelTransaction.fueled_at.desc(), FuelTransaction.odometer_km.desc())
        .limit(1)
    ).first()
    nxt = db.scalars(
        base.where(FuelTransaction.fueled_at > tx.fueled_at)
        .order_by(FuelTransaction.fueled_at, FuelTransaction.odometer_km)
        .limit(1)
    ).first()
    return prev, nxt


def evaluate(db: Session, tx: FuelTransaction, rules: Rules | None = None) -> list[Flag]:
    """All flags for `tx` as it is now (values already applied, not yet committed)."""
    rules = rules or load_rules(db)
    vehicle = db.get(Vehicle, tx.vehicle_id)
    if vehicle is None:
        return []
    flags: list[Flag] = []

    def add(code: str, **details: Any) -> None:
        rule = rules.active(code)
        if rule is not None:
            flags.append(Flag(code, rule.severity, {k: _jsonable(v) for k, v in details.items()}))

    now = datetime.now(UTC)
    fueled_at = tx.fueled_at
    received = tx.received_at or now

    # --- time
    if fueled_at > now + timedelta(minutes=rules.param("FUTURE_DATE", "tolerance_minutes")):
        add("FUTURE_DATE", fueled_at=fueled_at)
    late_hours = (received - fueled_at).total_seconds() / 3600
    if late_hours > rules.param("LATE_SUBMISSION", "max_hours"):
        add("LATE_SUBMISSION", hours=round(late_hours))

    # --- vehicle
    if vehicle.status != VehicleStatus.ACTIVE:
        add("VEHICLE_NOT_ACTIVE", status=vehicle.status)
    if tx.fuel_type not in {vehicle.fuel_type, vehicle.secondary_fuel_type}:
        add("FUEL_TYPE_MISMATCH", fuel_type=tx.fuel_type, vehicle_fuel=vehicle.fuel_type)
    capacity = vehicle.cng_capacity_m3 if tx.fuel_type == "cng" else vehicle.tank_capacity_l
    if capacity is not None:
        limit = capacity * (1 + Decimal(str(rules.param("OVER_TANK", "tolerance_pct"))) / 100)
        if tx.quantity > limit:
            add("OVER_TANK", quantity=tx.quantity, capacity=capacity)

    # --- odometer
    if tx.odometer_km < vehicle.initial_odometer_km:
        add("ODO_BELOW_INITIAL", odometer=tx.odometer_km, initial=vehicle.initial_odometer_km)
    prev, nxt = _neighbours(db, tx)
    if prev is not None and tx.odometer_km < prev.odometer_km:
        add("ODO_ROLLBACK", odometer=tx.odometer_km, previous=prev.odometer_km, other_tx=prev.id)
    elif nxt is not None and tx.odometer_km > nxt.odometer_km:
        add("ODO_ROLLBACK", odometer=tx.odometer_km, next=nxt.odometer_km, other_tx=nxt.id)
    if prev is not None and tx.odometer_km > prev.odometer_km:
        distance = tx.odometer_km - prev.odometer_km
        days = max((fueled_at - prev.fueled_at).total_seconds() / 86400, 0)
        allowed = max(
            rules.param("ODO_JUMP", "min_km"), days * rules.param("ODO_JUMP", "max_km_per_day")
        )
        if distance > allowed:
            add("ODO_JUMP", distance_km=distance, days=round(days, 1), other_tx=prev.id)

    # --- duplicates (soft): hard duplicates are blocked by a unique index
    window = timedelta(hours=rules.param("POSSIBLE_DUPLICATE", "window_hours"))
    tol = Decimal(str(rules.param("POSSIBLE_DUPLICATE", "quantity_tolerance_pct")))
    near = db.scalars(
        select(FuelTransaction).where(
            FuelTransaction.vehicle_id == tx.vehicle_id,
            FuelTransaction.id != tx.id,
            FuelTransaction.status != TransactionStatus.REJECTED,
            FuelTransaction.fueled_at.between(fueled_at - window, fueled_at + window),
        )
    ).all()
    for other in near:
        if _pct_diff(tx.quantity, other.quantity) <= tol:
            add("POSSIBLE_DUPLICATE", other_tx=other.id, other_quantity=other.quantity)
            break

    # --- money (official price on the Cairo calendar day of the fueling)
    local_day = fueled_at.astimezone(CAIRO).date()
    if tx.receipt_no is None or tx.unit_price is None or tx.total_amount is None:
        add("MISSING_RECEIPT_DATA")
    official = db.scalars(
        select(FuelPrice).where(
            FuelPrice.fuel_type == tx.fuel_type,
            FuelPrice.effective_from <= local_day,
            (FuelPrice.effective_to.is_(None)) | (FuelPrice.effective_to > local_day),
        )
    ).first()
    if official is None:
        add("NO_OFFICIAL_PRICE", fuel_type=tx.fuel_type)
    elif tx.unit_price is not None and _pct_diff(tx.unit_price, official.unit_price) > Decimal(
        str(rules.param("PRICE_MISMATCH", "tolerance_pct"))
    ):
        add("PRICE_MISMATCH", unit_price=tx.unit_price, official=official.unit_price)
    if tx.unit_price is not None and tx.total_amount is not None:
        expected = (tx.quantity * tx.unit_price).quantize(Decimal("0.01"))
        diff = abs(expected - tx.total_amount)
        abs_tol = Decimal(str(rules.param("TOTAL_MISMATCH", "tolerance_abs")))
        pct_tol = Decimal(str(rules.param("TOTAL_MISMATCH", "tolerance_pct")))
        if diff > max(abs_tol, expected * pct_tol / 100):
            add("TOTAL_MISMATCH", total=tx.total_amount, expected=expected)

    # --- OCR (Phase 7): what the receipt photo says vs what was entered
    if tx.ocr_values and rules.active("OCR_MISMATCH") is not None:
        differences = ocr_mismatches(
            tx,
            tx.ocr_values,
            min_confidence=float(rules.param("OCR_MISMATCH", "min_confidence")),
            tolerance_pct=Decimal(str(rules.param("OCR_MISMATCH", "tolerance_pct"))),
            fields=list(rules.param("OCR_MISMATCH", "fields")),
        )
        if differences:
            add("OCR_MISMATCH", fields=differences)

    # --- responsibility
    if tx.driver_id is not None:
        assigned = db.scalars(
            select(VehicleAssignment.id).where(
                VehicleAssignment.vehicle_id == tx.vehicle_id,
                VehicleAssignment.driver_id == tx.driver_id,
                VehicleAssignment.assigned_from <= fueled_at,
                (VehicleAssignment.assigned_to.is_(None))
                | (VehicleAssignment.assigned_to > fueled_at),
            )
        ).first()
        if assigned is None:
            add("DRIVER_NOT_ASSIGNED", driver_id=tx.driver_id)

    # --- photo evidence
    if tx.id is not None:
        photos = db.scalars(select(Attachment).where(Attachment.transaction_id == tx.id)).all()
        kinds = {p.kind for p in photos}
        missing = [k for k in rules.param("MISSING_PHOTOS", "required") if k not in kinds]
        if missing:
            add("MISSING_PHOTOS", missing=missing)
        for photo in photos:
            reused = db.scalars(
                select(Attachment.transaction_id).where(
                    Attachment.sha256 == photo.sha256, Attachment.transaction_id != tx.id
                )
            ).first()
            if reused is not None:
                add("PHOTO_REUSED", kind=photo.kind, other_tx=reused)
                continue
            similar = _similar_photo(db, photo, tx.id, rules.param("PHOTO_SIMILAR", "max_distance"))
            if similar is not None:
                add("PHOTO_SIMILAR", kind=photo.kind, other_tx=similar)

    return flags


def _receipt_key(value: str) -> str:
    """Receipt numbers compare without separators, case, or zero padding of each number
    ("A-0045" = "A45"; "1005" stays "1005")."""
    compact = "".join(ch for ch in value.upper() if ch.isalnum())
    return re.sub(r"\d+", lambda m: m.group().lstrip("0") or "0", compact)


def ocr_mismatches(
    tx: FuelTransaction,
    ocr_values: dict[str, Any],
    *,
    min_confidence: float,
    tolerance_pct: Decimal,
    fields: list[str],
) -> list[dict[str, Any]]:
    """Fields where a confident OCR reading differs from the transaction's value. Values
    OCR derived (computed, not read) and low-confidence readings are never compared, and
    a field the transaction leaves empty is not a mismatch (MISSING_RECEIPT_DATA covers it).
    """
    out: list[dict[str, Any]] = []
    for name in fields:
        proposal = ocr_values.get(name)
        if not isinstance(proposal, dict) or proposal.get("source") != "ocr":
            continue
        if float(proposal.get("confidence", 0)) < min_confidence:
            continue
        ocr_value = str(proposal.get("value", ""))
        if name == "fueled_date":
            entered: Any = tx.fueled_at.astimezone(CAIRO).date().isoformat()
            differs = entered != ocr_value
        elif name == "receipt_no":
            entered = tx.receipt_no
            differs = entered is not None and _receipt_key(entered) != _receipt_key(ocr_value)
        else:
            entered = getattr(tx, name, None)
            try:
                read = Decimal(ocr_value)
            except (ArithmeticError, ValueError):
                continue
            differs = entered is not None and _pct_diff(Decimal(entered), read) > tolerance_pct
        if differs:
            out.append({"field": name, "entered": _jsonable(entered), "ocr": ocr_value})
    return out


def _similar_photo(
    db: Session, photo: Attachment, tx_id: uuid.UUID, max_distance: int
) -> uuid.UUID | None:
    if not photo.phash or low_detail(photo.phash):
        return None
    mine = int(photo.phash, 16)
    # Pilot volume (thousands of photos) allows a scan; an index structure can come later.
    for other_hash, other_tx in db.execute(
        select(Attachment.phash, Attachment.transaction_id).where(
            Attachment.transaction_id != tx_id,
            Attachment.phash.is_not(None),
            Attachment.kind == photo.kind,
        )
    ):
        if (
            other_hash
            and not low_detail(other_hash)
            and (mine ^ int(other_hash, 16)).bit_count() <= max_distance
        ):
            return other_tx  # type: ignore[no-any-return]
    return None


def low_detail(phash: str) -> bool:
    """Blank, dark or uniform images (covered camera) all hash to nearly 0 or nearly all
    ones; comparing them would flag every blank photo as similar to every other one.
    Exact copies are still caught by SHA-256 (PHOTO_REUSED)."""
    bits = int(phash, 16).bit_count()
    return bits < 8 or bits > 56


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal | uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def worst(flags: list[Flag]) -> str | None:
    order = [Severity.INFO, Severity.WARNING, Severity.ERROR]
    return max((f.severity for f in flags), key=lambda s: order.index(Severity(s)), default=None)
