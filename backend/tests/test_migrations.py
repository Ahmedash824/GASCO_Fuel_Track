"""Migrations must apply cleanly, reverse cleanly, and match the ORM models."""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.models import Base
from tests.conftest import alembic_config, drop_database, recreate_database

MIGRATION_DB = "fueltrack_migration_test"


def test_upgrade_downgrade_upgrade_roundtrip() -> None:
    url = recreate_database(MIGRATION_DB)
    cfg = alembic_config(url)
    engine = create_engine(url)
    try:
        command.upgrade(cfg, "head")
        tables = set(inspect(engine).get_table_names())
        assert {"fuel_transactions", "vehicles", "audit_log", "users"} <= tables

        command.downgrade(cfg, "base")
        engine.dispose()
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

        command.upgrade(cfg, "head")
        engine.dispose()
        assert {"fuel_transactions", "vehicles"} <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
        drop_database(MIGRATION_DB)


def test_models_match_migrations(engine) -> None:  # type: ignore[no-untyped-def]
    """Fails if someone edits a model without writing a migration (or vice versa)."""
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_server_default": True})
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], f"Schema drift between models and migrations: {diff}"
