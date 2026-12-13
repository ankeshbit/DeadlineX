"""Opportunities, skills association, verifications, reports, and submissions models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    exists,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from app.core.db import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.applications.models import Application
    from app.modules.catalog.models import Category, Skill
    from app.modules.matching.models import UserOpportunityMatch
    from app.modules.reminders.models import Reminder
    from app.modules.saved.models import SavedOpportunity
    from app.modules.sources.models import OpportunitySource


class Opportunity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Core opportunity listing with verification state, FTS vector, and provenance."""

    __tablename__ = "opportunities"
    __table_args__ = (
        CheckConstraint(
            "summary IS NULL OR char_length(summary) <= 280",
            name="summary_max_len",
        ),
        CheckConstraint(
            "work_mode IS NULL OR work_mode IN ('remote', 'onsite', 'hybrid')",
            name="work_mode_valid",
        ),
        CheckConstraint(
            "application_url ~* '^https?://'",
            name="application_url_http",
        ),
        CheckConstraint(
            "verification_status IN "
            "('pending_verification', 'verified', 'rejected', 'expired', 'reported')",
            name="verification_status_valid",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_score_range",
        ),
        CheckConstraint(
            "link_status IN ('ok', 'broken', 'unchecked')",
            name="link_status_valid",
        ),
        CheckConstraint(
            "deadline_at IS NULL OR opens_at IS NULL OR deadline_at >= opens_at",
            name="deadline_after_opens",
        ),
        CheckConstraint(
            "verification_status <> 'verified' OR published_at IS NOT NULL",
            name="verified_requires_published_at",
        ),
        CheckConstraint(
            "geographic_scope IS NULL OR geographic_scope IN ('india', 'global', 'international')",
            name="geographic_scope_valid",
        ),
        Index("ix_opportunities_geographic_scope", "geographic_scope"),
        Index("ix_opportunities_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_opportunities_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
        Index(
            "ix_opportunities_org_norm_trgm",
            "organization_normalized",
            postgresql_using="gin",
            postgresql_ops={"organization_normalized": "gin_trgm_ops"},
        ),
        Index(
            "ix_opportunities_verified_deadline",
            "deadline_at",
            postgresql_where=text("verification_status = 'verified' AND archived_at IS NULL"),
        ),
        Index(
            "ix_opportunities_verified_category_published",
            "category_id",
            text("published_at DESC"),
            postgresql_where=text("verification_status = 'verified' AND archived_at IS NULL"),
        ),
        Index(
            "uq_opportunities_active_canonical_url",
            "canonical_url",
            unique=True,
            postgresql_where=text(
                "canonical_url IS NOT NULL AND archived_at IS NULL "
                "AND duplicate_of_id IS NULL AND verification_status <> 'rejected'"
            ),
        ),
        Index(
            "ix_opportunities_queue_status_confidence",
            "verification_status",
            "confidence_score",
        ),
        Index("ix_opportunities_content_hash", "content_hash"),
    )

    category_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    organization: Mapped[str] = mapped_column(Text, nullable=False)
    organization_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    eligibility_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    eligibility: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline_has_time: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_rolling: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    location: Mapped[str | None] = mapped_column(Text, nullable=True)
    country: Mapped[str | None] = mapped_column(Text, nullable=True)
    geographic_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_mode: Mapped[str | None] = mapped_column(Text, nullable=True)
    compensation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    application_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    primary_source_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    content_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="pending_verification",
        server_default=text("'pending_verification'"),
    )
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    field_confidence: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    link_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="unchecked", server_default=text("'unchecked'")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duplicate_of_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(organization, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(summary, '') || ' ' || "
            "coalesce(description, '')), 'C')",
            persisted=True,
        ),
    )
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    category: Mapped[Category] = relationship("Category", back_populates="opportunities")
    primary_source: Mapped[OpportunitySource | None] = relationship(
        "OpportunitySource", back_populates="opportunities"
    )
    opportunity_skills: Mapped[list[OpportunitySkill]] = relationship(
        "OpportunitySkill",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    verifications: Mapped[list[OpportunityVerification]] = relationship(
        "OpportunityVerification",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reports: Mapped[list[OpportunityReport]] = relationship(
        "OpportunityReport",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    saved_by: Mapped[list[SavedOpportunity]] = relationship(
        "SavedOpportunity",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    applications: Mapped[list[Application]] = relationship(
        "Application",
        back_populates="opportunity",
        passive_deletes=True,
    )
    reminders: Mapped[list[Reminder]] = relationship(
        "Reminder",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    user_matches: Mapped[list[UserOpportunityMatch]] = relationship(
        "UserOpportunityMatch",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class OpportunitySkill(CreatedAtMixin, Base):
    """Many-to-many join between opportunities and required/optional skills."""

    __tablename__ = "opportunity_skills"

    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        primary_key=True,
    )
    skill_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    opportunity: Mapped[Opportunity] = relationship(
        "Opportunity", back_populates="opportunity_skills"
    )
    skill: Mapped[Skill] = relationship("Skill", back_populates="opportunity_skills")


class OpportunitySubmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Submitted or automatically ingested candidate awaiting admin review."""

    __tablename__ = "opportunity_submissions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'duplicate')",
            name="status_valid",
        ),
        CheckConstraint(
            "submission_kind IN ('automated', 'user')",
            name="submission_kind_valid",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_score_range",
        ),
        Index(
            "ix_opportunity_submissions_status_created",
            "status",
            text("created_at DESC"),
        ),
        Index("ix_opportunity_submissions_source_id", "source_id"),
    )

    submitted_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_run_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_source_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    raw_item_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_raw_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    extraction_job_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("extraction_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    duplicate_candidate_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    submission_kind: Mapped[str] = mapped_column(
        Text, nullable=False, default="automated", server_default=text("'automated'")
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending", server_default=text("'pending'")
    )
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    confidence_reasons: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    validation_warnings: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    validation_errors: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    opportunity_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OpportunityVerification(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only verification and field-change history per opportunity."""

    __tablename__ = "opportunity_verifications"
    __table_args__ = (
        CheckConstraint(
            "action IN ("
            "'created', 'approved', 'rejected', 'edited', 'expired', "
            "'reported', 'report_dismissed', 'reopened', 'archived', 'merged', 'recheck_changed'"
            ")",
            name="action_valid",
        ),
        Index(
            "ix_opportunity_verifications_opp_created",
            "opportunity_id",
            text("created_at DESC"),
        ),
    )

    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    from_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    opportunity: Mapped[Opportunity] = relationship("Opportunity", back_populates="verifications")


class OpportunityReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Student-filed reports and moderation outcomes against opportunities."""

    __tablename__ = "opportunity_reports"
    __table_args__ = (
        CheckConstraint(
            "reason IN ("
            "'fake_or_scam', 'expired_or_closed', 'incorrect_deadline', "
            "'incorrect_eligibility', 'misleading_information', 'broken_application_link', "
            "'duplicate_opportunity', 'suspicious_organization', 'other', "
            "'scam', 'expired', 'wrong_deadline', 'broken_link', 'duplicate'"
            ")",
            name="reason_valid",
        ),
        CheckConstraint(
            "details IS NULL OR char_length(details) <= 1000",
            name="details_max_len",
        ),
        CheckConstraint(
            "evidence_url IS NULL OR "
            "(char_length(evidence_url) <= 2048 AND evidence_url ~* '^https?://')",
            name="evidence_url_http",
        ),
        CheckConstraint(
            "status IN ('open', 'under_review', 'resolved', 'dismissed', 'confirmed')",
            name="status_valid",
        ),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ("
            "'opportunity_corrected', 'opportunity_expired', 'opportunity_rejected', "
            "'opportunity_hidden', 'duplicate_confirmed', 'no_issue_found', "
            "'insufficient_evidence', 'other'"
            ")",
            name="resolution_valid",
        ),
        CheckConstraint(
            "admin_notes IS NULL OR char_length(admin_notes) <= 2000",
            name="admin_notes_max_len",
        ),
        Index(
            "uq_opportunity_reports_active_unique",
            "opportunity_id",
            "reporter_id",
            "reason",
            unique=True,
            postgresql_where=text("status IN ('open', 'under_review') AND reporter_id IS NOT NULL"),
        ),
        Index(
            "ix_opportunity_reports_status_created",
            "status",
            text("created_at DESC"),
        ),
        Index(
            "ix_opportunity_reports_opp_status",
            "opportunity_id",
            "status",
        ),
        Index(
            "ix_opportunity_reports_reason_status",
            "reason",
            "status",
        ),
        Index(
            "ix_opportunity_reports_reporter_created",
            "reporter_id",
            text("created_at DESC"),
        ),
    )

    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    reporter_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="open", server_default=text("'open'")
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_admin_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    opportunity: Mapped[Opportunity] = relationship("Opportunity", back_populates="reports")


ACTIVE_REPORT_STATUSES: tuple[str, ...] = ("open", "under_review")
SCAM_REPORT_REASONS: tuple[str, ...] = ("fake_or_scam", "scam")


def active_scam_report_exists_expr() -> ColumnElement[bool]:
    """Shared SQL predicate hiding any opportunity with an active scam report."""
    return exists(
        select(OpportunityReport.id).where(
            OpportunityReport.opportunity_id == Opportunity.id,
            OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
            OpportunityReport.reason.in_(SCAM_REPORT_REASONS),
        )
    )
