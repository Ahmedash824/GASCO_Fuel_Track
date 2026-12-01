"""Full-to-full consumption segments.

Method (the standard "tank-to-tank" method):
- Fills of one vehicle are taken in time order, excluding rejected ones, separately for
  liquid fuel and natural gas (CNG is sold in m³, so the two cannot be added).
- A segment starts at a FULL fill and ends at the next FULL fill. Its quantity is
  everything filled AFTER the start, up to and including the end (partial fills in
  between are included). The start fill's own quantity belongs to the previous segment.
- consumption = quantity / distance × 100 (L or m³ per 100 km).
- Fills before the first full fill, and after the last one, are not in any segment yet.

A segment is marked invalid (kept, shown, but excluded from figures) when:
- distance <= 0, or the odometer goes backwards inside it ("odometer_inconsistent");
- the vehicle is bi-fuel, e.g. petrol + CNG ("bi_fuel"): it can run on either fuel
  between any two fills, so the distance driven on each fuel is unknown and a per-fuel
  L/100 km cannot be measured from fills alone. Such segments are shown for information
  only; cost per km over all fuels is still meaningful (reports, Phase 8).
Informational issues: "multiple_drivers" (reassignment during the segment) and
"unverified" (some fills are not verified yet; figures are provisional).

Segments are derived data: recompute_vehicle() deletes and rebuilds them for a vehicle
every time one of its transactions changes.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import ConsumptionSegment, FuelTransaction, Vehicle, VehicleAssignment
from app.models.analytics import FuelStream
from app.models.transactions import TransactionStatus

TWO = Decimal("0.01")
THREE = Decimal("0.001")


def stream_of(fuel_type: str) -> str:
    return FuelStream.CNG if fuel_type == "cng" else FuelStream.LIQUID


def _drivers_during(db: Session, vehicle_id: uuid.UUID, start: datetime, end: datetime) -> int:
    rows = db.scalars(
        select(VehicleAssignment.driver_id).where(
            VehicleAssignment.vehicle_id == vehicle_id,
            VehicleAssignment.assigned_from < end,
            (VehicleAssignment.assigned_to.is_(None)) | (VehicleAssignment.assigned_to > start),
        )
    ).all()
    return len(set(rows))


def _cost(fills: list[FuelTransaction]) -> Decimal | None:
    total = Decimal(0)
    for f in fills:
        if f.total_amount is not None:
            total += f.total_amount
        elif f.unit_price is not None:
            total += (f.quantity * f.unit_price).quantize(TWO, ROUND_HALF_UP)
        else:
            return None  # cost unknown rather than understated
    return total


def build_segments(
    db: Session, vehicle: Vehicle, fills: list[FuelTransaction]
) -> list[ConsumptionSegment]:
    """Pure-ish computation (reads assignments only); does not write."""
    segments: list[ConsumptionSegment] = []
    bi_fuel = vehicle.secondary_fuel_type is not None and (
        stream_of(vehicle.fuel_type) != stream_of(vehicle.secondary_fuel_type)
    )
    for stream in (FuelStream.LIQUID, FuelStream.CNG):
        own = [f for f in fills if stream_of(f.fuel_type) == stream]
        start: FuelTransaction | None = None
        pending: list[FuelTransaction] = []
        for fill in own:
            if start is None:
                if fill.fill_type == "full":
                    start = fill
                continue
            pending.append(fill)
            if fill.fill_type != "full":
                continue

            end = fill
            distance = end.odometer_km - start.odometer_km
            quantity = sum((f.quantity for f in pending), Decimal(0))
            cost = _cost(pending)
            issues: list[str] = []
            odometers = [start.odometer_km] + [f.odometer_km for f in pending]
            if distance <= 0 or any(b < a for a, b in zip(odometers, odometers[1:], strict=False)):
                issues.append("odometer_inconsistent")
            if bi_fuel:
                issues.append("bi_fuel")
            drivers = _drivers_during(db, vehicle.id, start.fueled_at, end.fueled_at)
            if drivers > 1:
                issues.append("multiple_drivers")
            verified = all(f.status == TransactionStatus.VERIFIED for f in [start, *pending])
            if not verified:
                issues.append("unverified")
            valid = not {"odometer_inconsistent", "bi_fuel"} & set(issues)

            per_100 = km_per = cost_km = None
            if distance > 0:
                per_100 = (quantity / distance * 100).quantize(TWO, ROUND_HALF_UP)
                km_per = (Decimal(distance) / quantity).quantize(TWO, ROUND_HALF_UP)
                if cost is not None:
                    cost_km = (cost / distance).quantize(THREE, ROUND_HALF_UP)
            segments.append(
                ConsumptionSegment(
                    vehicle_id=vehicle.id,
                    fuel_stream=stream,
                    start_tx_id=start.id,
                    end_tx_id=end.id,
                    start_at=start.fueled_at,
                    end_at=end.fueled_at,
                    start_odometer_km=start.odometer_km,
                    end_odometer_km=end.odometer_km,
                    distance_km=distance,
                    quantity=quantity,
                    unit="m3" if stream == FuelStream.CNG else "L",
                    cost=cost,
                    per_100km=per_100,
                    km_per_unit=km_per,
                    cost_per_km=cost_km,
                    tx_count=len(pending),
                    driver_count=max(drivers, 1),
                    fully_verified=verified,
                    is_valid=valid,
                    issues=issues,
                    computed_at=datetime.now(UTC),
                )
            )
            start, pending = end, []
    return segments


def recompute_vehicle(db: Session, vehicle_id: uuid.UUID) -> list[ConsumptionSegment]:
    vehicle = db.get(Vehicle, vehicle_id)
    if vehicle is None:
        return []
    db.execute(delete(ConsumptionSegment).where(ConsumptionSegment.vehicle_id == vehicle_id))
    fills = list(
        db.scalars(
            select(FuelTransaction)
            .where(
                FuelTransaction.vehicle_id == vehicle_id,
                FuelTransaction.status != TransactionStatus.REJECTED,
            )
            .order_by(FuelTransaction.fueled_at, FuelTransaction.odometer_km)
        )
    )
    segments = build_segments(db, vehicle, fills)
    db.add_all(segments)
    db.flush()
    return segments


@dataclass
class Summary:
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


def summarise(vehicle: Vehicle, segments: list[ConsumptionSegment]) -> list[Summary]:
    """Headline figures for a vehicle.

    - Only VALID and FULLY VERIFIED segments count: one unreviewed suspicious fill (e.g.
      a duplicate entered 10 km after the previous one) must not move a figure that
      management relies on. Unverified segments stay visible in the segment list.
    - Distance-weighted (sum of fuel / sum of distance); averaging per-segment ratios
      would overweight short segments."""
    out = []
    for stream in (FuelStream.LIQUID, FuelStream.CNG):
        mine = [s for s in segments if s.fuel_stream == stream]
        if not mine:
            continue
        valid = [s for s in mine if s.is_valid and s.fully_verified]
        distance = sum(s.distance_km for s in valid)
        quantity = sum((s.quantity for s in valid), Decimal(0))
        known = [s.cost for s in valid if s.cost is not None]
        # Total cost only when every valid segment has a known cost (never understated).
        cost = sum(known, Decimal(0)) if valid and len(known) == len(valid) else None
        out.append(
            Summary(
                fuel_stream=stream,
                unit=mine[0].unit,
                segments=len(mine),
                valid_segments=len(valid),
                distance_km=distance,
                quantity=quantity,
                per_100km=(quantity / distance * 100).quantize(TWO, ROUND_HALF_UP)
                if distance
                else None,
                cost=cost,
                cost_per_km=(cost / distance).quantize(THREE, ROUND_HALF_UP)
                if cost is not None and distance
                else None,
                baseline_per_100km=vehicle.baseline_l_per_100km
                if stream == FuelStream.LIQUID
                else None,
            )
        )
    return out
