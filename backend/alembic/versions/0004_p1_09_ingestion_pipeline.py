"""Extend sources, source runs, and submissions for automated ingestion.

Revision ID: 0004_p1_09_ingestion
Revises: 0003_p1_08_tracker
Create Date: 2026-12-06 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_p1_09_ingestion"
down_revision: str | None = "0003_p1_08_tracker"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. opportunity_sources additions
    op.add_column(
        "opportunity_sources",
        sa.Column("default_category_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_sources",
        sa.Column("last_attempted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_opportunity_sources_default_category_id_categories"),
        "opportunity_sources",
        "categories",
        ["default_category_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 2. opportunity_source_runs additions and status / active-run constraint
    op.drop_constraint(
        op.f("ck_opportunity_source_runs_status_valid"),
        "opportunity_source_runs",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_source_runs_status_valid"),
        "opportunity_source_runs",
        "status IN ('pending', 'running', 'completed', 'success', 'partial', 'failed', 'skipped_robots', 'rate_limited')",
    )
    op.add_column(
        "opportunity_source_runs",
        sa.Column("items_parsed", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "opportunity_source_runs",
        sa.Column("items_rejected", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "opportunity_source_runs",
        sa.Column("duplicates_detected", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "opportunity_source_runs",
        sa.Column("retry_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "opportunity_source_runs",
        sa.Column("errors", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_index(
        "uq_opportunity_source_runs_single_active",
        "opportunity_source_runs",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'running')"),
    )

    # 3. opportunity_submissions provenance, confidence, and validation columns
    op.add_column(
        "opportunity_submissions",
        sa.Column("source_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column("source_run_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column("raw_item_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column("extraction_job_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column("duplicate_candidate_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column(
            "submission_kind",
            sa.Text(),
            server_default=sa.text("'automated'"),
            nullable=False,
        ),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=True),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column(
            "confidence_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column(
            "validation_warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "opportunity_submissions",
        sa.Column(
            "validation_errors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_foreign_key(
        op.f("fk_opportunity_submissions_source_id_opportunity_sources"),
        "opportunity_submissions",
        "opportunity_sources",
        ["source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_opportunity_submissions_source_run_id_opportunity_source_runs"),
        "opportunity_submissions",
        "opportunity_source_runs",
        ["source_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_opportunity_submissions_raw_item_id_opportunity_raw_items"),
        "opportunity_submissions",
        "opportunity_raw_items",
        ["raw_item_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_opportunity_submissions_extraction_job_id_extraction_jobs"),
        "opportunity_submissions",
        "extraction_jobs",
        ["extraction_job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_opportunity_submissions_duplicate_candidate_id_opportunities"),
        "opportunity_submissions",
        "opportunities",
        ["duplicate_candidate_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_submissions_submission_kind_valid"),
        "opportunity_submissions",
        "submission_kind IN ('automated', 'user')",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_submissions_confidence_score_range"),
        "opportunity_submissions",
        "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
    )
    op.create_index(
        "ix_opportunity_submissions_status_created",
        "opportunity_submissions",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_submissions_source_id",
        "opportunity_submissions",
        ["source_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_opportunity_submissions_source_id", table_name="opportunity_submissions")
    op.drop_index("ix_opportunity_submissions_status_created", table_name="opportunity_submissions")
    op.drop_constraint(
        op.f("ck_opportunity_submissions_confidence_score_range"),
        "opportunity_submissions",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_opportunity_submissions_submission_kind_valid"),
        "opportunity_submissions",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_opportunity_submissions_duplicate_candidate_id_opportunities"),
        "opportunity_submissions",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_opportunity_submissions_extraction_job_id_extraction_jobs"),
        "opportunity_submissions",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_opportunity_submissions_raw_item_id_opportunity_raw_items"),
        "opportunity_submissions",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_opportunity_submissions_source_run_id_opportunity_source_runs"),
        "opportunity_submissions",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_opportunity_submissions_source_id_opportunity_sources"),
        "opportunity_submissions",
        type_="foreignkey",
    )
    op.drop_column("opportunity_submissions", "validation_errors")
    op.drop_column("opportunity_submissions", "validation_warnings")
    op.drop_column("opportunity_submissions", "confidence_reasons")
    op.drop_column("opportunity_submissions", "confidence_score")
    op.drop_column("opportunity_submissions", "submission_kind")
    op.drop_column("opportunity_submissions", "duplicate_candidate_id")
    op.drop_column("opportunity_submissions", "extraction_job_id")
    op.drop_column("opportunity_submissions", "raw_item_id")
    op.drop_column("opportunity_submissions", "source_run_id")
    op.drop_column("opportunity_submissions", "source_id")

    op.drop_index("uq_opportunity_source_runs_single_active", table_name="opportunity_source_runs")
    op.drop_column("opportunity_source_runs", "errors")
    op.drop_column("opportunity_source_runs", "retry_count")
    op.drop_column("opportunity_source_runs", "duplicates_detected")
    op.drop_column("opportunity_source_runs", "items_rejected")
    op.drop_column("opportunity_source_runs", "items_parsed")
    op.drop_constraint(
        op.f("ck_opportunity_source_runs_status_valid"),
        "opportunity_source_runs",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_source_runs_status_valid"),
        "opportunity_source_runs",
        "status IN ('running', 'success', 'partial', 'failed', 'skipped_robots', 'rate_limited')",
    )

    op.drop_constraint(
        op.f("fk_opportunity_sources_default_category_id_categories"),
        "opportunity_sources",
        type_="foreignkey",
    )
    op.drop_column("opportunity_sources", "last_attempted_at")
    op.drop_column("opportunity_sources", "default_category_id")
