"""Alembic migration environment configured for DeadlineX direct Postgres URL."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool

import app.models  # noqa: F401 - register all SQLAlchemy models on Base.metadata
from app.core.config import get_settings
from app.core.db import Base, create_db_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_direct_url() -> str:
    """Resolve direct database URL from settings (overrideable via -x db_url=...)."""
    x_args = context.get_x_argument(as_dictionary=True)
    if "db_url" in x_args and x_args["db_url"]:
        return str(x_args["db_url"])
    return get_settings().database_direct_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without opening a DB connection."""
    url = get_direct_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using the direct Postgres connection."""
    settings = get_settings().model_copy(update={"database_direct_url": get_direct_url()})
    connectable = create_db_engine(settings, direct=True)
    # NullPool ensures migration sessions never linger in a connection pool.
    connectable = connectable.execution_options(isolation_level="READ COMMITTED")
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


# Keep pool reference imported for Alembic template compatibility.
_ = pool

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
