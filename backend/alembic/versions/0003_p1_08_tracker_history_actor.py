"""Add actor_user_id to application_status_history and sorting indexes on applications.

Revision ID: 0003_p1_08_tracker
Revises: 0002_p1_07_matching
Create Date: 2026-12-06 14:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_p1_08_tracker"
down_revision: str | None = "0002_p1_07_matching"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "application_status_history",
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_application_status_history_actor_user_id_users"),
        "application_status_history",
        "users",
        ["actor_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_application_status_history_actor_user_id",
        "application_status_history",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_applications_user_updated",
        "applications",
        ["user_id", sa.literal_column("updated_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_applications_user_applied",
        "applications",
        ["user_id", sa.literal_column("applied_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_applications_user_applied", table_name="applications")
    op.drop_index("ix_applications_user_updated", table_name="applications")
    op.drop_index(
        "ix_application_status_history_actor_user_id",
        table_name="application_status_history",
    )
    op.drop_constraint(
        op.f("fk_application_status_history_actor_user_id_users"),
        "application_status_history",
        type_="foreignkey",
    )
    op.drop_column("application_status_history", "actor_user_id")
