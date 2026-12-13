"""Create additive opportunity_audits table for Phase 5 quality & trust auditing.

Revision ID: 0009_p5_opportunity_audits
Revises: 0008_p4_06_geography_metadata
Create Date: 2026-12-13 14:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009_p5_opportunity_audits"
down_revision: str | None = "0008_p4_06_geography_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "opportunity_audits",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("opportunity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audit_version", sa.Text(), server_default=sa.text("'1.0.0'"), nullable=False),
        sa.Column("audit_status", sa.Text(), nullable=False),
        sa.Column("source_trust", sa.Text(), nullable=False),
        sa.Column("source_classification", sa.Text(), nullable=False),
        sa.Column("source_trust_reason", sa.Text(), nullable=False),
        sa.Column("opportunity_status", sa.Text(), nullable=False),
        sa.Column("link_status", sa.Text(), nullable=False),
        sa.Column("link_http_status", sa.Integer(), nullable=True),
        sa.Column("link_redirect_url", sa.Text(), nullable=True),
        sa.Column("link_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("link_evidence", sa.Text(), nullable=True),
        sa.Column("category_assessment", sa.Text(), nullable=False),
        sa.Column("audience_relevance", sa.Text(), nullable=False),
        sa.Column("geographic_accuracy", sa.Text(), nullable=False),
        sa.Column("eligibility_quality", sa.Text(), nullable=False),
        sa.Column("deadline_quality", sa.Text(), nullable=False),
        sa.Column("duplicate_status", sa.Text(), nullable=False),
        sa.Column("duplicate_group_key", sa.Text(), nullable=True),
        sa.Column("duplicate_recommendation", sa.Text(), nullable=True),
        sa.Column("risk_level", sa.Text(), nullable=False),
        sa.Column(
            "risk_indicators",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("quality_score", sa.Integer(), nullable=False),
        sa.Column("score_band", sa.Text(), nullable=False),
        sa.Column(
            "score_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "correction_proposals",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "audited_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "audit_status IN ('ready_for_approval', 'needs_review', 'needs_corrections', 'hold', 'duplicate_candidate', 'expired_or_closed', 'reject_recommended')",
            name=op.f("ck_opportunity_audits_audit_status_valid"),
        ),
        sa.CheckConstraint(
            "source_trust IN ('high', 'medium', 'low', 'unknown')",
            name=op.f("ck_opportunity_audits_source_trust_valid"),
        ),
        sa.CheckConstraint(
            "opportunity_status IN ('open', 'closing_soon', 'rolling', 'deadline_not_announced', 'registration_closed', 'event_completed', 'temporarily_unavailable', 'unverifiable', 'potentially_withdrawn')",
            name=op.f("ck_opportunity_audits_opportunity_status_valid"),
        ),
        sa.CheckConstraint(
            "link_status IN ('verified_official', 'verified_platform', 'redirected_valid', 'requires_manual_review', 'broken', 'unknown')",
            name=op.f("ck_opportunity_audits_audit_link_status_valid"),
        ),
        sa.CheckConstraint(
            "eligibility_quality IN ('verified', 'partially_verified', 'uncertain', 'incorrect', 'not_available')",
            name=op.f("ck_opportunity_audits_eligibility_quality_valid"),
        ),
        sa.CheckConstraint(
            "deadline_quality IN ('verified_exact', 'verified_date_only', 'rolling', 'not_announced', 'ambiguous', 'incorrect', 'not_available')",
            name=op.f("ck_opportunity_audits_deadline_quality_valid"),
        ),
        sa.CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical', 'unknown')",
            name=op.f("ck_opportunity_audits_risk_level_valid"),
        ),
        sa.CheckConstraint(
            "quality_score >= 0 AND quality_score <= 100",
            name=op.f("ck_opportunity_audits_quality_score_range"),
        ),
        sa.CheckConstraint(
            "recommended_action IN ('approve', 'edit_and_approve', 'keep_pending', 'reject', 'mark_expired', 'mark_duplicate')",
            name=op.f("ck_opportunity_audits_recommended_action_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            name=op.f("fk_opportunity_audits_opportunity_id_opportunities"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opportunity_audits")),
        sa.UniqueConstraint("opportunity_id", name=op.f("uq_opportunity_audits_opportunity_id")),
    )
    op.create_index(
        "ix_opportunity_audits_status_score",
        "opportunity_audits",
        ["audit_status", sa.text("quality_score DESC")],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_audits_risk_level", "opportunity_audits", ["risk_level"], unique=False
    )
    op.create_index(
        "ix_opportunity_audits_recommended_action",
        "opportunity_audits",
        ["recommended_action"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_audits_source_trust",
        "opportunity_audits",
        ["source_trust"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_audits_deadline_quality",
        "opportunity_audits",
        ["deadline_quality"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_audits_link_status", "opportunity_audits", ["link_status"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_opportunity_audits_link_status", table_name="opportunity_audits")
    op.drop_index("ix_opportunity_audits_deadline_quality", table_name="opportunity_audits")
    op.drop_index("ix_opportunity_audits_source_trust", table_name="opportunity_audits")
    op.drop_index("ix_opportunity_audits_recommended_action", table_name="opportunity_audits")
    op.drop_index("ix_opportunity_audits_risk_level", table_name="opportunity_audits")
    op.drop_index("ix_opportunity_audits_status_score", table_name="opportunity_audits")
    op.drop_table("opportunity_audits")
