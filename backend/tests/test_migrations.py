"""Integration tests verifying Alembic migrations on a clean PostgreSQL 16 database."""

from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.core.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _make_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    return cfg


def test_clean_database_upgrade_check_downgrade_roundtrip(test_settings: Settings) -> None:
    temp_db = f"deadlinex_mig_{uuid4().hex[:8]}"
    admin_url = test_settings.database_direct_url.rsplit("/", 1)[0] + "/postgres"
    temp_url = test_settings.database_direct_url.rsplit("/", 1)[0] + f"/{temp_db}"

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{temp_db}"'))

        alembic_cfg = _make_alembic_config(temp_url)

        # Clean DB -> upgrade head
        command.upgrade(alembic_cfg, "head")

        # Verify SQLAlchemy metadata matches migrated database with zero pending diffs
        command.check(alembic_cfg)

        temp_engine = create_engine(temp_url)
        try:
            tables = set(inspect(temp_engine).get_table_names())
            assert "users" in tables
            assert "opportunities" in tables
            assert "user_opportunity_matches" in tables
            assert "alembic_version" in tables
        finally:
            temp_engine.dispose()

        # Verify downgrade cleanly tears down schema and re-upgrade restores it
        command.downgrade(alembic_cfg, "base")
        temp_engine = create_engine(temp_url)
        try:
            tables_after_down = set(inspect(temp_engine).get_table_names())
            assert "users" not in tables_after_down
            assert "opportunities" not in tables_after_down
        finally:
            temp_engine.dispose()

        command.upgrade(alembic_cfg, "head")
        command.check(alembic_cfg)
    finally:
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": temp_db},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
        admin_engine.dispose()
