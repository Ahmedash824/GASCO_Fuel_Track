"""Consumption engine: full-to-full segments (Phase 4 scenarios + hand reconciliation).

The reference vehicle below is also in docs/reconciliation/consumption-sample.xlsx, where
the same figures are computed independently with spreadsheet formulas.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import DriverProfile, VehicleAssignment
from app.services.consumption import recompute_vehicle, summarise
from tests import factories as f
from tests.tx_helpers import T0, World, direct_tx, make_world


@pytest.fixture
def w(db: Session) -> World:
    return make_world(db)


def day(n: int):  # type: ignore[no-untyped-def]
    return T0 + timedelta(days=n)


def D(s: str) -> Decimal:  # noqa: N802
    return Decimal(s)


# Reference vehicle (hand-calculated, diesel 15.50 EGP/L, all verified):
#  #  day  fill     odometer  litres
#  1   0   full      50,000   60.00   start of segment A
#  2   3   partial   50,180   20.00
#  3   6   full      50,420   30.00   A: 420 km, 50.00 L -> 11.90 L/100 km, 775.00 EGP, 1.845 EGP/km
#  4   9   full      50,800   44.00   B: 380 km, 44.00 L -> 11.58,  682.00, 1.795
#  5  13   partial   51,050   25.00
#  6  14   partial   51,100   25.00   REJECTED (duplicate) -> ignored
#  7  17   full      51,500   55.50   C: 700 km, 80.50 L -> 11.50, 1247.75, 1.783 (1.7825 up)
#  8  19   partial   51,600   20.00   after the last full fill: not in a segment yet
# Overall (distance-weighted): 1,500 km, 174.50 L -> 11.63 L/100 km, 2,704.75 EGP, 1.803 EGP/km
REFERENCE = [
    (0, "full", 50_000, "60.00", "verified"),
    (3, "partial", 50_180, "20.00", "verified"),
    (6, "full", 50_420, "30.00", "verified"),
    (9, "full", 50_800, "44.00", "verified"),
    (13, "partial", 51_050, "25.00", "verified"),
    (14, "partial", 51_100, "25.00", "rejected"),
    (17, "full", 51_500, "55.50", "verified"),
    (19, "partial", 51_600, "20.00", "verified"),
]


def load(db: Session, w: World, rows: list[tuple[int, str, int, str, str]]) -> None:
    for d, fill, odo, qty, status in rows:
        extra = {"rejection_reason": "duplicate"} if status == "rejected" else {}
        direct_tx(
            db,
            w,
            fueled_at=day(d),
            fill_type=fill,
            odometer_km=odo,
            quantity=D(qty),
            status=status,
            **extra,
        )


def test_reference_vehicle_matches_hand_calculation(db: Session, w: World) -> None:
    load(db, w, REFERENCE)
    segments = sorted(recompute_vehicle(db, w.vehicle.id), key=lambda s: s.start_at)
    got = [
        (s.distance_km, s.quantity, s.per_100km, s.cost, s.cost_per_km, s.tx_count, s.is_valid)
        for s in segments
    ]
    assert got == [
        (420, D("50.00"), D("11.90"), D("775.00"), D("1.845"), 2, True),
        (380, D("44.00"), D("11.58"), D("682.00"), D("1.795"), 1, True),
        (700, D("80.50"), D("11.50"), D("1247.75"), D("1.783"), 2, True),
    ]
    assert all(s.fully_verified and s.issues == [] for s in segments)
    (summary,) = summarise(w.vehicle, segments)
    assert (summary.distance_km, summary.quantity, summary.per_100km) == (
        1500,
        D("174.50"),
        D("11.63"),
    )
    assert (summary.cost, summary.cost_per_km) == (D("2704.75"), D("1.803"))
    assert summary.baseline_per_100km == D("11.50")


def test_partial_fills_only_count_inside_segments(db: Session, w: World) -> None:
    # Partial before the first full fill, then full, partial, full.
    load(
        db,
        w,
        [
            (0, "partial", 50_000, "15.00", "verified"),
            (1, "full", 50_100, "50.00", "verified"),
            (2, "partial", 50_300, "10.00", "verified"),
            (3, "full", 50_500, "40.00", "verified"),
        ],
    )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert (seg.distance_km, seg.quantity, seg.per_100km) == (400, D("50.00"), D("12.50"))


def test_missing_full_fill_means_no_segment_yet(db: Session, w: World) -> None:
    load(
        db,
        w,
        [(0, "full", 50_000, "50.00", "verified"), (2, "partial", 50_300, "20.00", "verified")],
    )
    assert recompute_vehicle(db, w.vehicle.id) == []


def test_rejected_full_fill_merges_segments(db: Session, w: World) -> None:
    load(
        db,
        w,
        [
            (0, "full", 50_000, "50.00", "verified"),
            (2, "full", 50_400, "45.00", "rejected"),  # e.g. fake receipt
            (4, "full", 50_800, "50.00", "verified"),
        ],
    )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert (seg.distance_km, seg.quantity, seg.tx_count) == (800, D("50.00"), 1)


def test_odometer_going_backwards_invalidates_segment(db: Session, w: World) -> None:
    load(
        db,
        w,
        [
            (0, "full", 50_000, "50.00", "verified"),
            (2, "partial", 49_000, "20.00", "needs_review"),  # typo: lower than the start
            (4, "full", 50_600, "40.00", "verified"),
        ],
    )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert not seg.is_valid and "odometer_inconsistent" in seg.issues
    (summary,) = summarise(w.vehicle, [seg])
    assert summary.valid_segments == 0 and summary.per_100km is None


def test_unverified_segments_do_not_move_the_headline_figure(db: Session, w: World) -> None:
    # Two verified segments at ~11-12 L/100 km, then an unreviewed near-duplicate fill
    # 10 km later (440 L/100 km) that must not distort the vehicle figure.
    load(
        db,
        w,
        [
            (0, "full", 50_000, "50.00", "verified"),
            (3, "full", 50_400, "46.00", "verified"),
            (6, "full", 50_800, "45.00", "verified"),
            (6, "full", 50_810, "44.00", "needs_review"),
        ],
    )
    segments = recompute_vehicle(db, w.vehicle.id)
    assert len(segments) == 3
    (summary,) = summarise(w.vehicle, segments)
    assert (summary.segments, summary.valid_segments) == (3, 2)
    assert (summary.distance_km, summary.per_100km) == (800, D("11.38"))


def test_odometer_correction_recomputes(db: Session, w: World) -> None:
    load(db, w, [(0, "full", 50_000, "50.00", "verified")])
    end = direct_tx(db, w, fueled_at=day(3), odometer_km=50_050, quantity=D("40.00"))
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.per_100km == D("80.00")  # 40 L over 50 km: a typo in the odometer
    end.odometer_km = 50_500  # corrected
    db.flush()
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.per_100km == D("8.00")


def test_reassignment_mid_segment_is_reported(db: Session, w: World) -> None:
    other_user = f.user(db, "driver")
    other = DriverProfile(user_id=other_user.id)
    db.add(other)
    db.flush()
    # The existing assignment ends on day 2; the other driver takes over.
    assignment = db.query(VehicleAssignment).filter_by(vehicle_id=w.vehicle.id).one()
    assignment.assigned_to = day(2)
    db.add(VehicleAssignment(vehicle_id=w.vehicle.id, driver_id=other.id, assigned_from=day(2)))
    db.flush()
    load(
        db, w, [(0, "full", 50_000, "50.00", "verified"), (4, "full", 50_500, "55.00", "verified")]
    )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.driver_count == 2 and "multiple_drivers" in seg.issues
    assert seg.is_valid  # still a correct vehicle figure, but not attributable to one driver


def test_unverified_fills_make_segment_provisional(db: Session, w: World) -> None:
    load(
        db, w, [(0, "full", 50_000, "50.00", "verified"), (3, "full", 50_400, "44.00", "submitted")]
    )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.is_valid and not seg.fully_verified and "unverified" in seg.issues


def test_unknown_price_gives_unknown_cost(db: Session, w: World) -> None:
    direct_tx(db, w, fueled_at=day(0), odometer_km=50_000)
    direct_tx(db, w, fueled_at=day(3), odometer_km=50_400, unit_price=None, total_amount=None)
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.cost is None and seg.cost_per_km is None and seg.per_100km is not None


def test_total_amount_takes_precedence_over_price(db: Session, w: World) -> None:
    direct_tx(db, w, fueled_at=day(0), odometer_km=50_000)
    direct_tx(db, w, fueled_at=day(3), odometer_km=50_400, total_amount=D("600.00"))
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert seg.cost == D("600.00")


def test_cng_and_liquid_are_separate_streams_and_bi_fuel_is_flagged(db: Session, w: World) -> None:
    w.vehicle.secondary_fuel_type = "cng"
    w.vehicle.cng_capacity_m3 = D("15")
    db.flush()
    rows = [
        # (day, fuel, fill, odometer, quantity)
        (0, "diesel", "full", 50_000, "50.00"),
        (1, "cng", "full", 50_100, "12.00"),
        (3, "cng", "full", 50_400, "11.00"),  # CNG segment: 300 km, 11 m3 -> 3.67 m3/100 km
        (6, "diesel", "full", 50_900, "45.00"),  # diesel segment: CNG used inside it -> mixed
    ]
    for d, fuel, fill, odo, qty in rows:
        direct_tx(
            db,
            w,
            fueled_at=day(d),
            fuel_type=fuel,
            fill_type=fill,
            odometer_km=odo,
            quantity=D(qty),
            unit="m3" if fuel == "cng" else "L",
            unit_price=D("7.000") if fuel == "cng" else D("15.500"),
        )
    segments = {s.fuel_stream: s for s in recompute_vehicle(db, w.vehicle.id)}
    cng, liquid = segments["cng"], segments["liquid"]
    assert (cng.unit, cng.distance_km, cng.per_100km) == ("m3", 300, D("3.67"))
    # A bi-fuel vehicle may run on either fuel between fills: per-fuel figures are
    # informational only.
    assert not cng.is_valid and cng.issues[0] == "bi_fuel"
    assert not liquid.is_valid and "bi_fuel" in liquid.issues


def test_single_fuel_cng_vehicle(db: Session, w: World) -> None:
    w.vehicle.fuel_type = "cng"
    w.vehicle.tank_capacity_l = None
    w.vehicle.cng_capacity_m3 = D("15")
    db.flush()
    for d, odo, qty in ((0, 50_000, "12.00"), (2, 50_250, "10.00")):
        direct_tx(
            db,
            w,
            fueled_at=day(d),
            fuel_type="cng",
            unit="m3",
            odometer_km=odo,
            quantity=D(qty),
            unit_price=D("7.000"),
        )
    (seg,) = recompute_vehicle(db, w.vehicle.id)
    assert (seg.fuel_stream, seg.unit, seg.per_100km, seg.cost) == (
        "cng",
        "m3",
        D("4.00"),
        D("70.00"),
    )
    assert seg.is_valid


def test_recompute_is_idempotent(db: Session, w: World) -> None:
    load(db, w, REFERENCE)
    first = [(s.start_tx_id, s.per_100km) for s in recompute_vehicle(db, w.vehicle.id)]
    second = [(s.start_tx_id, s.per_100km) for s in recompute_vehicle(db, w.vehicle.id)]
    assert sorted(first) == sorted(second) and len(second) == 3
