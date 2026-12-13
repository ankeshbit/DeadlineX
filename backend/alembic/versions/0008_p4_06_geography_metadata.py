"""Add country and geographic_scope metadata columns to opportunities.

Revision ID: 0008_p4_06_geography_metadata
Revises: 0007_p4_04_age_confirmation
Create Date: 2026-12-13 13:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.ingestion.normalizer import classify_and_normalize_geography

# revision identifiers, used by Alembic.
revision: str = "0008_p4_06_geography_metadata"
down_revision: str | None = "0007_p4_04_age_confirmation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("opportunities", sa.Column("country", sa.Text(), nullable=True))
    op.add_column("opportunities", sa.Column("geographic_scope", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_opportunities_geographic_scope_valid"),
        "opportunities",
        "geographic_scope IS NULL OR geographic_scope IN ('india', 'global', 'international')",
    )
    op.create_index(
        "ix_opportunities_geographic_scope",
        "opportunities",
        ["geographic_scope"],
        unique=False,
    )

    # Non-destructive backfill strictly populating country and geographic_scope.
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, location, work_mode, title, description FROM opportunities")
    ).mappings()
    for row in rows:
        geo = classify_and_normalize_geography(
            location=row["location"],
            work_mode=row["work_mode"],
            context_text=f"{row['title'] or ''} {row['description'] or ''}",
        )
        if geo.country or geo.geographic_scope:
            conn.execute(
                sa.text(
                    "UPDATE opportunities "
                    "SET country = :country, geographic_scope = :scope "
                    "WHERE id = :id"
                ),
                {"country": geo.country, "scope": geo.geographic_scope, "id": row["id"]},
            )


def downgrade() -> None:
    op.drop_index("ix_opportunities_geographic_scope", table_name="opportunities")
    op.drop_constraint(
        op.f("ck_opportunities_geographic_scope_valid"),
        "opportunities",
        type_="check",
    )
    op.drop_column("opportunities", "geographic_scope")
    op.drop_column("opportunities", "country")
