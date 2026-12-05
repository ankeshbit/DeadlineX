"""SQLAlchemy 2.0 database engine, declarative base, and session management."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from sqlalchemy import DateTime, MetaData, create_engine, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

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


def create_db_engine(
    settings: Settings | None = None,
    *,
    direct: bool = False,
    use_null_pool: bool = False,
) -> Engine:
    """Build a SQLAlchemy 2.0 sync engine configured for psycopg 3 and Neon PgBouncer."""
    cfg = settings or get_settings()
    url = cfg.database_direct_url if direct else cfg.database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("postgresql+psycopg://"):
        # PgBouncer transaction pooling requires disabling server-side prepared statements.
        connect_args["prepare_threshold"] = None
        connect_args["connect_timeout"] = cfg.db_connect_timeout

    if use_null_pool:
        return create_engine(
            url,
            echo=cfg.db_echo,
            poolclass=NullPool,
            connect_args=connect_args,
        )

    return create_engine(
        url,
        echo=cfg.db_echo,
        pool_pre_ping=True,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_recycle=cfg.db_pool_recycle,
        connect_args=connect_args,
    )


def _new_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_engine(settings: Settings | None = None) -> Engine:
    """Return the lazily initialized singleton runtime Engine for CLI/worker callers."""
    global _engine
    if _engine is None:
        _engine = create_db_engine(settings)
    return _engine


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    """Return the lazily initialized singleton sessionmaker for CLI/worker callers."""
    global _session_factory
    if _session_factory is None:
        _session_factory = _new_session_factory(get_engine(settings))
    return _session_factory


def dispose_engine() -> None:
    """Dispose the shared singleton engine and clear its cached session factory."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def init_app_db_state(app: FastAPI) -> None:
    """Initialize lazy database placeholders on FastAPI app.state."""
    app.state.db_engine = None
    app.state.db_engine_url = None
    app.state.db_session_factory = None


def dispose_app_db_state(app: FastAPI) -> None:
    """Dispose an app-scoped SQLAlchemy engine during FastAPI shutdown."""
    engine: Engine | None = getattr(app.state, "db_engine", None)
    if engine is not None:
        engine.dispose()
    app.state.db_engine = None
    app.state.db_engine_url = None
    app.state.db_session_factory = None


def get_app_db_engine(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Engine:
    """Return the lazy app-scoped SQLAlchemy Engine matching the app's resolved Settings."""
    state = request.app.state
    existing_engine: Engine | None = getattr(state, "db_engine", None)
    existing_url: str | None = getattr(state, "db_engine_url", None)

    if existing_engine is not None and existing_url == settings.database_url:
        return existing_engine

    if existing_engine is not None:
        existing_engine.dispose()

    engine = create_db_engine(settings)
    state.db_engine = engine
    state.db_engine_url = settings.database_url
    state.db_session_factory = _new_session_factory(engine)
    return engine


def get_db(
    request: Request,
    engine: Annotated[Engine, Depends(get_app_db_engine)],
) -> Generator[Session, None, None]:
    """FastAPI dependency providing a request-scoped SQLAlchemy session."""
    factory: sessionmaker[Session] | None = getattr(request.app.state, "db_session_factory", None)
    if factory is None or factory.kw.get("bind") is not engine:
        factory = _new_session_factory(engine)
        request.app.state.db_session_factory = factory

    session = factory()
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
    owned_engine: Engine | None = None
    if settings is not None:
        owned_engine = create_db_engine(settings)
        factory = _new_session_factory(owned_engine)
    else:
        factory = get_session_factory()

    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        try:
            session.close()
        finally:
            if owned_engine is not None:
                owned_engine.dispose()
