"""Pytest fixtures for real PostgreSQL 16 integration testing."""

from collections.abc import Generator

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Return Settings pointing at the configured local/CI PostgreSQL & Redis services."""
    return get_settings()


@pytest.fixture(scope="session")
def db_engine(test_settings: Settings) -> Generator[Engine, None, None]:
    """Provide a session-scoped Engine connected to PostgreSQL 16."""
    engine = create_db_engine(test_settings, direct=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide an isolated transactional Session that rolls back after each test."""
    connection = db_engine.connect()
    outer_tx = connection.begin()
    SessionLocal = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        if outer_tx.is_active:
            outer_tx.rollback()
        connection.close()
