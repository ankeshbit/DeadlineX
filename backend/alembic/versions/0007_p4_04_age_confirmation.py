"""Add nullable minimum-age self-declaration metadata on users for P4-04.

Revision ID: 0007_p4_04_age_confirmation
Revises: 0006_p4_01_reporting
Create Date: 2026-12-06 22:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_p4_04_age_confirmation"
down_revision: str | None = "0006_p4_01_reporting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("age_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("age_confirmed_minimum", sa.SmallInteger(), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_users_age_confirmation_pair"),
        "users",
        "(age_confirmed_at IS NULL AND age_confirmed_minimum IS NULL) "
        "OR (age_confirmed_at IS NOT NULL AND age_confirmed_minimum BETWEEN 13 AND 100)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_age_confirmation_pair"), "users", type_="check")
    op.drop_column("users", "age_confirmed_minimum")
    op.drop_column("users", "age_confirmed_at")
