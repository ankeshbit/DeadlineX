"""SQLAlchemy 2.0 database engine, declarative base, and session management."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, MetaData, create_engine, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import Settings, get_settings

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for all DeadlineX ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    """Reusable UUID primary key generated server-side via gen_random_uuid()."""

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )


class CreatedAtMixin:
    """Mixin for append-only tables carrying only created_at."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class TimestampMixin(CreatedAtMixin):
    """Mixin for mutable tables carrying created_at and updated_at."""

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def create_db_engine(settings: Settings | None = None, *, direct: bool = False) -> Engine:
    """Build a SQLAlchemy 2.0 sync engine configured for psycopg 3 and Neon PgBouncer."""
    cfg = settings or get_settings()
    url = cfg.database_direct_url if direct else cfg.database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("postgresql+psycopg://"):
        # PgBouncer transaction pooling requires disabling server-side prepared statements.
        connect_args["prepare_threshold"] = None

    return create_engine(
        url,
        echo=cfg.db_echo,
        pool_pre_ping=True,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_recycle=cfg.db_pool_recycle,
        connect_args=connect_args,
    )


def get_engine(settings: Settings | None = None) -> Engine:
    """Return the lazily initialized singleton runtime Engine."""
    global _engine
    if _engine is None:
        _engine = create_db_engine(settings)
    return _engine


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    """Return the lazily initialized singleton sessionmaker."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(settings),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


def configure_db(settings: Settings) -> None:
    """Reset and configure the database engine/sessionmaker for an application instance."""
    dispose_engine()
    global _engine, _session_factory
    _engine = create_db_engine(settings)
    _session_factory = sessionmaker(
        bind=_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def dispose_engine() -> None:
    """Dispose the singleton engine and clear cached session factory on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a request-scoped SQLAlchemy session."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def session_scope(settings: Settings | None = None) -> Generator[Session, None, None]:
    """Transactional context manager for CLI scripts, seeds, and background workers."""
    factory = (
        sessionmaker(
            bind=create_db_engine(settings),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        if settings is not None
        else get_session_factory()
    )
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
