"""Test fixtures.

Tests run against a real PostgreSQL (the compose `db` service) in throw-away databases,
because most integrity rules live in the database (CHECK, EXCLUDE, triggers).
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.main import create_app

TEST_DB = "fueltrack_test"


def _admin_engine() -> Engine:
    url = make_url(str(get_settings().database_url)).set(database="postgres")
    return create_engine(url, isolation_level="AUTOCOMMIT")


def recreate_database(name: str) -> str:
    """Drop and create a database; return its URL."""
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    return (
        make_url(str(get_settings().database_url))
        .set(database=name)
        .render_as_string(hide_password=False)
    )


def drop_database(name: str) -> None:
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def alembic_config(url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = recreate_database(TEST_DB)
    command.upgrade(alembic_config(url), "head")
    eng = create_engine(url, connect_args={"options": "-c timezone=UTC"})
    yield eng
    eng.dispose()
    drop_database(TEST_DB)


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back after each test.

    Statements that fail inside the test only roll back to a savepoint, so a test can
    assert an IntegrityError and keep using the session.
    """
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
