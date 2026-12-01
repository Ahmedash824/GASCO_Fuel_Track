"""Database integrity rules, including the realistic fleet scenarios from the brief (§7):
incorrect odometer values, duplicate receipts, missing data, vehicle reassignment.
"""

import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import FuelPrice, User, VehicleAssignment
from tests import factories as f

T0 = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)


def assert_rejected(db: Session, constraint: str, fn: Callable[[], object]) -> None:
    """Run fn inside a savepoint and assert the database rejects it with `constraint`.

    Only the savepoint is rolled back, so rows created earlier in the test survive.
    """
    with pytest.raises(IntegrityError) as exc, db.begin_nested():
        fn()
    assert constraint in str(exc.value), str(exc.value)


# --- Vehicles --------------------------------------------------------------------------


def test_liquid_fuel_vehicle_requires_tank_capacity(db: Session) -> None:
    assert_rejected(
        db,
        "tank_capacity_required_for_liquid_fuel",
        lambda: f.vehicle(db, fuel_type="gasoline_92", tank_capacity_l=None),
    )


def test_cng_only_vehicle_may_omit_tank_capacity(db: Session) -> None:
    v = f.vehicle(db, fuel_type="cng", tank_capacity_l=None)
    assert v.id is not None


def test_bifuel_vehicle_with_cng_still_requires_liquid_tank(db: Session) -> None:
    assert_rejected(
        db,
        "tank_capacity_required_for_liquid_fuel",
        lambda: f.vehicle(
            db, fuel_type="cng", secondary_fuel_type="gasoline_92", tank_capacity_l=None
        ),
    )


def test_secondary_fuel_must_differ_from_primary(db: Session) -> None:
    assert_rejected(
        db,
        "secondary_fuel_type_valid",
        lambda: f.vehicle(db, fuel_type="diesel", secondary_fuel_type="diesel"),
    )


def test_unknown_fuel_type_rejected(db: Session) -> None:
    assert_rejected(db, "fuel_type_valid", lambda: f.vehicle(db, fuel_type="petrol"))


def test_duplicate_plate_rejected(db: Session) -> None:
    f.vehicle(db, plate_no="ABC-123")
    assert_rejected(db, "uq_vehicles_plate_no", lambda: f.vehicle(db, plate_no="ABC-123"))


# --- Transactions: bad readings and missing data ------------------------------------


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("odometer_km", 0, "odometer_positive"),
        ("odometer_km", -5, "odometer_positive"),
        ("quantity", Decimal("0"), "quantity_positive"),
        ("quantity", Decimal("-10"), "quantity_positive"),
        ("unit_price", Decimal("0"), "unit_price_positive"),
        ("total_amount", Decimal("-1"), "total_non_negative"),
        ("fill_type", "half", "fill_type_valid"),
        ("payment_method", "barter", "payment_method_valid"),
    ],
)
def test_invalid_transaction_values_rejected(
    db: Session, field: str, value: object, constraint: str
) -> None:
    assert_rejected(db, constraint, lambda: f.transaction(db, **{field: value}))


def test_missing_receipt_number_and_price_allowed(db: Session) -> None:
    """Some receipts have no number or price; the record is kept (flagged later)."""
    tx = f.transaction(db, receipt_no=None, unit_price=None, total_amount=None)
    assert tx.id is not None


def test_cng_must_be_in_cubic_metres(db: Session) -> None:
    v = f.vehicle(db, fuel_type="cng", tank_capacity_l=None)
    assert_rejected(
        db, "unit_matches_fuel_type", lambda: f.transaction(db, v, fuel_type="cng", unit="L")
    )
    assert f.transaction(db, v, fuel_type="cng", unit="m3").id is not None


def test_liquid_fuel_cannot_be_in_cubic_metres(db: Session) -> None:
    assert_rejected(db, "unit_matches_fuel_type", lambda: f.transaction(db, unit="m3"))


def test_rejection_requires_reason(db: Session) -> None:
    assert_rejected(db, "rejection_requires_reason", lambda: f.transaction(db, status="rejected"))
    assert f.transaction(db, status="rejected", rejection_reason="Blurred receipt").id


def test_verification_requires_verifier(db: Session) -> None:
    assert_rejected(
        db, "verification_requires_verifier", lambda: f.transaction(db, status="verified")
    )


# --- Duplicates -------------------------------------------------------------------------


def test_same_client_uuid_cannot_be_inserted_twice(db: Session) -> None:
    """Offline resubmission of the same phone record must not create a second row."""
    key = uuid.uuid4()
    f.transaction(db, client_uuid=key)
    assert_rejected(
        db, "uq_fuel_transactions_client_uuid", lambda: f.transaction(db, client_uuid=key)
    )


def test_same_receipt_same_station_same_day_rejected(db: Session) -> None:
    st = f.station(db)
    f.transaction(db, station_id=st.id, receipt_no="R-1001", fueled_at=T0)
    assert_rejected(
        db,
        "uq_fuel_transactions_station_receipt_day",
        # different vehicle, a few hours later, same receipt
        lambda: f.transaction(
            db, station_id=st.id, receipt_no="R-1001", fueled_at=T0 + timedelta(hours=3)
        ),
    )


def test_same_receipt_number_on_another_day_allowed(db: Session) -> None:
    st = f.station(db)
    f.transaction(db, station_id=st.id, receipt_no="R-1001", fueled_at=T0)
    tx = f.transaction(db, station_id=st.id, receipt_no="R-1001", fueled_at=T0 + timedelta(days=1))
    assert tx.id is not None


def test_rejected_record_does_not_block_corrected_resubmission(db: Session) -> None:
    st = f.station(db)
    f.transaction(
        db,
        station_id=st.id,
        receipt_no="R-2002",
        status="rejected",
        rejection_reason="Wrong vehicle selected",
    )
    assert f.transaction(db, station_id=st.id, receipt_no="R-2002").id is not None


def test_local_date_uses_cairo_time_including_dst(db: Session) -> None:
    # 22:30 UTC on 30 June = 01:30 on 1 July in Cairo (summer time, UTC+3).
    summer = f.transaction(db, fueled_at=datetime(2026, 6, 30, 22, 30, tzinfo=UTC))
    # 22:30 UTC on 15 Dec = 00:30 on 16 Dec in Cairo (winter, UTC+2).
    winter = f.transaction(db, fueled_at=datetime(2026, 12, 15, 22, 30, tzinfo=UTC))
    # 21:30 UTC on 15 Dec = 23:30 the same day in Cairo.
    same_day = f.transaction(db, fueled_at=datetime(2026, 12, 15, 21, 30, tzinfo=UTC))
    db.expire_all()
    assert summer.fueled_local_date == date(2026, 7, 1)
    assert winter.fueled_local_date == date(2026, 12, 16)
    assert same_day.fueled_local_date == date(2026, 12, 15)


# --- Vehicle reassignment ---------------------------------------------------------------


def test_vehicle_cannot_have_two_drivers_at_once(db: Session) -> None:
    v, d1, d2 = f.vehicle(db), f.driver(db), f.driver(db)
    db.add(VehicleAssignment(vehicle_id=v.id, driver_id=d1.id, assigned_from=T0))
    db.flush()

    def overlap() -> None:
        db.add(
            VehicleAssignment(
                vehicle_id=v.id, driver_id=d2.id, assigned_from=T0 + timedelta(days=10)
            )
        )
        db.flush()

    assert_rejected(db, "ex_vehicle_assignments_no_overlap", overlap)


def test_reassignment_keeps_history(db: Session) -> None:
    v, d1, d2 = f.vehicle(db), f.driver(db), f.driver(db)
    handover = T0 + timedelta(days=30)
    db.add_all(
        [
            VehicleAssignment(
                vehicle_id=v.id, driver_id=d1.id, assigned_from=T0, assigned_to=handover
            ),
            # starts exactly when the previous one ends: allowed ([) ranges)
            VehicleAssignment(vehicle_id=v.id, driver_id=d2.id, assigned_from=handover),
        ]
    )
    db.flush()
    rows = db.scalars(
        select(VehicleAssignment)
        .where(VehicleAssignment.vehicle_id == v.id)
        .order_by(VehicleAssignment.assigned_from)
    ).all()
    assert [r.driver_id for r in rows] == [d1.id, d2.id]


def test_assignment_end_must_follow_start(db: Session) -> None:
    v, d = f.vehicle(db), f.driver(db)

    def backwards() -> None:
        db.add(
            VehicleAssignment(
                vehicle_id=v.id, driver_id=d.id, assigned_from=T0, assigned_to=T0 - timedelta(1)
            )
        )
        db.flush()

    assert_rejected(db, "period_valid", backwards)


# --- Fuel prices ------------------------------------------------------------------------


def test_fuel_price_periods_cannot_overlap(db: Session) -> None:
    db.add(
        FuelPrice(
            fuel_type="diesel",
            unit_price=Decimal("15.5"),
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 4, 1),
        )
    )
    db.flush()
    # The next period may start on the exclusive end date…
    db.add(FuelPrice(fuel_type="diesel", unit_price=Decimal("17"), effective_from=date(2026, 4, 1)))
    db.flush()

    # …but an overlapping one is rejected.
    def overlap() -> None:
        db.add(
            FuelPrice(
                fuel_type="diesel", unit_price=Decimal("16"), effective_from=date(2026, 3, 15)
            )
        )
        db.flush()

    assert_rejected(db, "ex_fuel_prices_no_overlap", overlap)


# --- Platform ---------------------------------------------------------------------------


def test_unknown_role_rejected(db: Session) -> None:
    assert_rejected(db, "role_valid", lambda: f.user(db, role="superuser"))


def test_audit_log_is_append_only(db: Session) -> None:
    db.execute(
        text(
            "INSERT INTO audit_log (action, entity, entity_id, after) "
            "VALUES ('create', 'vehicle', 'x', '{}'::jsonb)"
        )
    )
    for stmt in ("UPDATE audit_log SET action = 'tampered'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError) as exc, db.begin_nested():
            db.execute(text(stmt))
        assert "audit_log is append-only" in str(exc.value)


def test_updated_at_maintained_by_database(db: Session) -> None:
    u = f.user(db)
    created = db.scalar(select(User.updated_at).where(User.id == u.id))
    time.sleep(0.01)
    # The test runs in one transaction, where now() never changes; the trigger uses
    # clock_timestamp() so it still advances (see migration 0001).
    db.execute(text("UPDATE users SET phone = '0100' WHERE id = :id"), {"id": u.id})
    updated = db.scalar(select(User.updated_at).where(User.id == u.id))
    assert updated is not None and created is not None
    assert updated > created
