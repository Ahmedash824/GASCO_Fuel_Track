from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Vehicle, VehicleAssignment
from scripts import seed_dev


def test_seed_is_idempotent(db: Session) -> None:
    seed_dev.seed(db)
    first = db.scalar(select(func.count()).select_from(Vehicle))
    seed_dev.seed(db)
    assert db.scalar(select(func.count()).select_from(Vehicle)) == first
    assert db.scalar(select(func.count()).select_from(VehicleAssignment)) == 3


def test_seed_refuses_production(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class Prod:
        environment = "production"

    monkeypatch.setattr(seed_dev, "get_settings", lambda: Prod())
    assert seed_dev.main() == 1
