"""Extend opportunity_reports for P4-01 moderation workflows and trust rules.

Revision ID: 0006_p4_01_reporting
Revises: 0005_p1_10_reminders_preferences
Create Date: 2026-12-06 21:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_p4_01_reporting"
down_revision: str | None = "0005_p1_10_reminders_preferences"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("opportunity_reports", sa.Column("evidence_url", sa.Text(), nullable=True))
    op.add_column("opportunity_reports", sa.Column("resolution", sa.Text(), nullable=True))
    op.add_column("opportunity_reports", sa.Column("admin_notes", sa.Text(), nullable=True))
    op.add_column("opportunity_reports", sa.Column("assigned_admin_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_opportunity_reports_assigned_admin_id_users"),
        "opportunity_reports",
        "users",
        ["assigned_admin_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.drop_constraint(
        op.f("ck_opportunity_reports_reason_valid"), "opportunity_reports", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_reason_valid"),
        "opportunity_reports",
        "reason IN ("
        "'fake_or_scam', 'expired_or_closed', 'incorrect_deadline', "
        "'incorrect_eligibility', 'misleading_information', 'broken_application_link', "
        "'duplicate_opportunity', 'suspicious_organization', 'other', "
        "'scam', 'expired', 'wrong_deadline', 'broken_link', 'duplicate'"
        ")",
    )

    op.drop_constraint(
        op.f("ck_opportunity_reports_status_valid"), "opportunity_reports", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_status_valid"),
        "opportunity_reports",
        "status IN ('open', 'under_review', 'resolved', 'dismissed', 'confirmed')",
    )

    op.create_check_constraint(
        op.f("ck_opportunity_reports_evidence_url_http"),
        "opportunity_reports",
        "evidence_url IS NULL OR (char_length(evidence_url) <= 2048 AND evidence_url ~* '^https?://')",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_resolution_valid"),
        "opportunity_reports",
        "resolution IS NULL OR resolution IN ("
        "'opportunity_corrected', 'opportunity_expired', 'opportunity_rejected', "
        "'opportunity_hidden', 'duplicate_confirmed', 'no_issue_found', "
        "'insufficient_evidence', 'other'"
        ")",
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_admin_notes_max_len"),
        "opportunity_reports",
        "admin_notes IS NULL OR char_length(admin_notes) <= 2000",
    )

    op.drop_index(
        "uq_opportunity_reports_open_unique",
        table_name="opportunity_reports",
        postgresql_where=sa.text("status = 'open' AND reporter_id IS NOT NULL"),
    )
    op.create_index(
        "uq_opportunity_reports_active_unique",
        "opportunity_reports",
        ["opportunity_id", "reporter_id", "reason"],
        unique=True,
        postgresql_where=sa.text("status IN ('open', 'under_review') AND reporter_id IS NOT NULL"),
    )
    op.create_index(
        "ix_opportunity_reports_status_created",
        "opportunity_reports",
        ["status", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_reports_opp_status",
        "opportunity_reports",
        ["opportunity_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_reports_reason_status",
        "opportunity_reports",
        ["reason", "status"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_reports_reporter_created",
        "opportunity_reports",
        ["reporter_id", sa.literal_column("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_opportunity_reports_reporter_created", table_name="opportunity_reports")
    op.drop_index("ix_opportunity_reports_reason_status", table_name="opportunity_reports")
    op.drop_index("ix_opportunity_reports_opp_status", table_name="opportunity_reports")
    op.drop_index("ix_opportunity_reports_status_created", table_name="opportunity_reports")
    op.drop_index(
        "uq_opportunity_reports_active_unique",
        table_name="opportunity_reports",
        postgresql_where=sa.text("status IN ('open', 'under_review') AND reporter_id IS NOT NULL"),
    )
    op.create_index(
        "uq_opportunity_reports_open_unique",
        "opportunity_reports",
        ["opportunity_id", "reporter_id", "reason"],
        unique=True,
        postgresql_where=sa.text("status = 'open' AND reporter_id IS NOT NULL"),
    )

    op.drop_constraint(
        op.f("ck_opportunity_reports_admin_notes_max_len"),
        "opportunity_reports",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_opportunity_reports_resolution_valid"),
        "opportunity_reports",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_opportunity_reports_evidence_url_http"),
        "opportunity_reports",
        type_="check",
    )

    op.execute("UPDATE opportunity_reports SET status = 'open' WHERE status = 'under_review'")
    op.execute("UPDATE opportunity_reports SET status = 'confirmed' WHERE status = 'resolved'")
    op.drop_constraint(
        op.f("ck_opportunity_reports_status_valid"), "opportunity_reports", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_status_valid"),
        "opportunity_reports",
        "status IN ('open', 'dismissed', 'confirmed')",
    )

    op.execute(
        """
        UPDATE opportunity_reports
        SET reason = CASE reason
            WHEN 'fake_or_scam' THEN 'scam'
            WHEN 'expired_or_closed' THEN 'expired'
            WHEN 'incorrect_deadline' THEN 'wrong_deadline'
            WHEN 'broken_application_link' THEN 'broken_link'
            WHEN 'duplicate_opportunity' THEN 'duplicate'
            WHEN 'incorrect_eligibility' THEN 'other'
            WHEN 'misleading_information' THEN 'other'
            WHEN 'suspicious_organization' THEN 'other'
            ELSE reason
        END
        """
    )
    op.drop_constraint(
        op.f("ck_opportunity_reports_reason_valid"), "opportunity_reports", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_opportunity_reports_reason_valid"),
        "opportunity_reports",
        "reason IN ('expired', 'wrong_deadline', 'broken_link', 'scam', 'duplicate', 'other')",
    )

    op.drop_constraint(
        op.f("fk_opportunity_reports_assigned_admin_id_users"),
        "opportunity_reports",
        type_="foreignkey",
    )
    op.drop_column("opportunity_reports", "assigned_admin_id")
    op.drop_column("opportunity_reports", "admin_notes")
    op.drop_column("opportunity_reports", "resolution")
    op.drop_column("opportunity_reports", "evidence_url")
