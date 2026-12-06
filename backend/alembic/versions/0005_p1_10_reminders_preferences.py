"""Extend user_profiles and reminders for P1-10 calendar, deadlines, and reminder tracking.

Revision ID: 0005_p1_10_reminders_preferences
Revises: 0004_p1_09_ingestion
Create Date: 2026-12-06 16:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_p1_10_reminders_preferences"
down_revision: str | None = "0004_p1_09_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. user_profiles reminder preference toggles
    op.add_column(
        "user_profiles",
        sa.Column(
            "reminders_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "remind_saved_opportunities",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "remind_tracked_applications",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )

    # 2. reminders auditability, source provenance, and active-only default uniqueness
    op.add_column(
        "reminders",
        sa.Column("source_type", sa.Text(), server_default=sa.text("'auto'"), nullable=False),
    )
    op.add_column(
        "reminders",
        sa.Column("schedule_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "reminders",
        sa.Column("cancel_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "reminders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "reminders",
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_reminders_source_type_valid"),
        "reminders",
        "source_type IN ('auto', 'saved', 'application', 'custom')",
    )
    op.drop_index(
        "uq_reminders_default_user_opp_offset",
        table_name="reminders",
        postgresql_where=sa.text("kind = 'default' AND offset_minutes IS NOT NULL"),
    )
    op.create_index(
        "uq_reminders_active_default_user_opp_offset",
        "reminders",
        ["user_id", "opportunity_id", "kind", "offset_minutes"],
        unique=True,
        postgresql_where=sa.text(
            "kind = 'default' AND offset_minutes IS NOT NULL AND status = 'scheduled'"
        ),
    )
    op.create_index("ix_reminders_user_fire_at", "reminders", ["user_id", "fire_at"], unique=False)
    op.create_index(
        "ix_reminders_opportunity_status", "reminders", ["opportunity_id", "status"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_reminders_opportunity_status", table_name="reminders")
    op.drop_index("ix_reminders_user_fire_at", table_name="reminders")
    op.drop_index(
        "uq_reminders_active_default_user_opp_offset",
        table_name="reminders",
        postgresql_where=sa.text(
            "kind = 'default' AND offset_minutes IS NOT NULL AND status = 'scheduled'"
        ),
    )
    op.create_index(
        "uq_reminders_default_user_opp_offset",
        "reminders",
        ["user_id", "opportunity_id", "kind", "offset_minutes"],
        unique=True,
        postgresql_where=sa.text("kind = 'default' AND offset_minutes IS NOT NULL"),
    )
    op.drop_constraint(op.f("ck_reminders_source_type_valid"), "reminders", type_="check")
    op.drop_column("reminders", "fired_at")
    op.drop_column("reminders", "cancelled_at")
    op.drop_column("reminders", "cancel_reason")
    op.drop_column("reminders", "schedule_reason")
    op.drop_column("reminders", "source_type")

    op.drop_column("user_profiles", "remind_tracked_applications")
    op.drop_column("user_profiles", "remind_saved_opportunities")
    op.drop_column("user_profiles", "reminders_enabled")
