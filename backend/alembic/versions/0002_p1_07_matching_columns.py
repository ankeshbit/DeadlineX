"""Add score breakdown, missing info, algorithm version, and indexes to user_opportunity_matches.

Revision ID: 0002_p1_07_matching
Revises: 0001_initial
Create Date: 2026-12-06 00:16:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_p1_07_matching"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_opportunity_matches",
        sa.Column(
            "score_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "user_opportunity_matches",
        sa.Column(
            "missing_info",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "user_opportunity_matches",
        sa.Column(
            "algorithm_version",
            sa.Text(),
            server_default=sa.text("'1.0.0'"),
            nullable=False,
        ),
    )
    op.add_column(
        "user_opportunity_matches",
        sa.Column(
            "opportunity_version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_user_opportunity_matches_user_score",
        "user_opportunity_matches",
        ["user_id", sa.literal_column("score DESC")],
        unique=False,
    )
    op.create_index(
        "ix_user_opportunity_matches_opportunity_id",
        "user_opportunity_matches",
        ["opportunity_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_opportunity_matches_opportunity_id",
        table_name="user_opportunity_matches",
    )
    op.drop_index(
        "ix_user_opportunity_matches_user_score",
        table_name="user_opportunity_matches",
    )
    op.drop_column("user_opportunity_matches", "opportunity_version")
    op.drop_column("user_opportunity_matches", "algorithm_version")
    op.drop_column("user_opportunity_matches", "missing_info")
    op.drop_column("user_opportunity_matches", "score_breakdown")
