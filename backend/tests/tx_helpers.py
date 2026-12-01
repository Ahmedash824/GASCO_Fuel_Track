"""Shared set-up for Phase 4 tests: a vehicle with a driver, an official price, staff."""

import io
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.models import DriverProfile, FuelPrice, FuelTransaction, User, Vehicle, VehicleAssignment
from tests import factories as f

Auth = Callable[[User], dict[str, str]]
T0 = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)  # 10:00 Cairo; fixed date for engine tests


def recent(hours: float = 1) -> datetime:
    """A fueling time shortly before now (API tests: not late, not in the future)."""
    return datetime.now(UTC) - timedelta(hours=hours)


@dataclass
class World:
    vehicle: Vehicle
    driver_user: User
    driver: DriverProfile
    fleet: User
    supervisor: User
    manager: User


def make_world(db: Session) -> World:
    dept, area = f.department(db), f.area(db)
    vehicle = f.vehicle(
        db,
        department_id=dept.id,
        area_id=area.id,
        fuel_type="diesel",
        tank_capacity_l=Decimal("80"),
        baseline_l_per_100km=Decimal("11.5"),
        initial_odometer_km=50_000,
    )
    driver_user = f.user(db, "driver", department_id=dept.id, area_id=area.id)
    driver = DriverProfile(user_id=driver_user.id)
    db.add(driver)
    db.flush()
    db.add(
        VehicleAssignment(
            vehicle_id=vehicle.id, driver_id=driver.id, assigned_from=T0 - timedelta(days=60)
        )
    )
    db.add(
        FuelPrice(fuel_type="diesel", unit_price=Decimal("15.500"), effective_from=date(2026, 1, 1))
    )
    db.add(FuelPrice(fuel_type="cng", unit_price=Decimal("7.000"), effective_from=date(2026, 1, 1)))
    db.flush()
    return World(
        vehicle=vehicle,
        driver_user=driver_user,
        driver=driver,
        fleet=f.user(db, "fleet_admin", department_id=dept.id, area_id=area.id),
        supervisor=f.user(db, "supervisor", department_id=dept.id, area_id=area.id),
        manager=f.user(db, "manager", department_id=dept.id),
    )


def tx_body(w: World, **kw: Any) -> dict[str, Any]:
    """A clean, plausible fill (no flags except missing photos)."""
    body: dict[str, Any] = {
        "client_uuid": str(uuid.uuid4()),
        "vehicle_id": str(w.vehicle.id),
        "fueled_at": recent().isoformat(),
        "odometer_km": 50_500,
        "quantity": "40.00",
        "unit_price": "15.500",
        "total_amount": "620.00",
        "fuel_type": "diesel",
        "fill_type": "full",
        "receipt_no": f"R-{uuid.uuid4().hex[:6]}",
        "payment_method": "fuel_card",
    }
    body.update({k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in kw.items()})
    return body


def submit(client: TestClient, auth: Auth, user: User, body: dict[str, Any]) -> Any:
    return client.post("/api/v1/transactions", headers=auth(user), json=body)


def codes(tx_json: dict[str, Any]) -> set[str]:
    return {flag["code"] for flag in tx_json["validation_flags"]}


def direct_tx(db: Session, w: World, **kw: Any) -> FuelTransaction:
    """Insert a transaction directly (engine tests that do not need the API)."""
    fields: dict[str, Any] = {
        "client_uuid": uuid.uuid4(),
        "vehicle_id": w.vehicle.id,
        "driver_id": w.driver.id,
        "submitted_by": w.driver_user.id,
        "source": "mobile",
        "fueled_at": T0,
        "odometer_km": 50_000,
        "quantity": Decimal("40.00"),
        "unit": "L",
        "unit_price": Decimal("15.500"),
        "total_amount": None,
        "fuel_type": "diesel",
        "fill_type": "full",
        "payment_method": "fuel_card",
        "status": "verified",
        "verified_by": w.supervisor.id,
        "verified_at": T0,
    }
    fields.update(kw)
    if fields["status"] != "verified":
        fields.setdefault("verified_by", None)
        fields.setdefault("verified_at", None)
    tx = FuelTransaction(**fields)
    db.add(tx)
    db.flush()
    return tx


def jpeg(
    color: tuple[int, int, int] = (200, 30, 30),
    *,
    size: tuple[int, int] = (640, 480),
    exif: bool = False,
    scene: int = 0,
) -> bytes:
    """A JPEG. scene=0: a plain colour. scene>0: a photo-like picture (gradient and
    shapes); different scene numbers give clearly different pictures."""
    img = Image.new("RGB", size, color)
    if scene:
        draw = ImageDraw.Draw(img)
        for x in range(size[0]):
            draw.line([(x, 0), (x, size[1] - 1)], fill=((x * scene) % 256, (x * 3) % 256, 120))
        off = (scene * 37) % 200
        draw.rectangle([60 + off, 80, 260 + off, 230], fill=(240, 240, 240))
        draw.ellipse([300, 150 + off // 2, 520, 370 + off // 2], fill=(20, 20, 20))
    buf = io.BytesIO()
    if exif:
        meta = Image.Exif()
        meta[271] = "TestMake"
        meta[272] = "TestPhone"
        meta.get_ifd(0x8769)[36867] = "2026:11:01 10:00:00"
        meta.get_ifd(0x8825)[2] = (30.0, 2.0, 40.0)  # GPS latitude: must never be kept
        img.save(buf, "JPEG", exif=meta, quality=92)
    else:
        img.save(buf, "JPEG", quality=92)
    return buf.getvalue()
