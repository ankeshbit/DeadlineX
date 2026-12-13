"""Persistent quality, trust, verification, and correction-proposal audit model."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity


class OpportunityAudit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed quality audit record stored alongside each opportunity (1:1)."""

    __tablename__ = "opportunity_audits"
    __table_args__ = (
        CheckConstraint(
            "audit_status IN ("
            "'ready_for_approval', 'needs_review', 'needs_corrections', "
            "'hold', 'duplicate_candidate', 'expired_or_closed', 'reject_recommended'"
            ")",
            name="audit_status_valid",
        ),
        CheckConstraint(
            "source_trust IN ('high', 'medium', 'low', 'unknown')",
            name="source_trust_valid",
        ),
        CheckConstraint(
            "opportunity_status IN ("
            "'open', 'closing_soon', 'rolling', 'deadline_not_announced', "
            "'registration_closed', 'event_completed', 'temporarily_unavailable', "
            "'unverifiable', 'potentially_withdrawn'"
            ")",
            name="opportunity_status_valid",
        ),
        CheckConstraint(
            "link_status IN ("
            "'verified_official', 'verified_platform', 'redirected_valid', "
            "'requires_manual_review', 'broken', 'unknown'"
            ")",
            name="audit_link_status_valid",
        ),
        CheckConstraint(
            "eligibility_quality IN "
            "('verified', 'partially_verified', 'uncertain', 'incorrect', 'not_available')",
            name="eligibility_quality_valid",
        ),
        CheckConstraint(
            "deadline_quality IN ('verified_exact', 'verified_date_only', 'rolling', "
            "'not_announced', 'ambiguous', 'incorrect', 'not_available')",
            name="deadline_quality_valid",
        ),
        CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical', 'unknown')",
            name="risk_level_valid",
        ),
        CheckConstraint(
            "quality_score >= 0 AND quality_score <= 100",
            name="quality_score_range",
        ),
        CheckConstraint(
            "recommended_action IN ('approve', 'edit_and_approve', 'keep_pending', "
            "'reject', 'mark_expired', 'mark_duplicate')",
            name="recommended_action_valid",
        ),
        Index("ix_opportunity_audits_status_score", "audit_status", text("quality_score DESC")),
        Index("ix_opportunity_audits_risk_level", "risk_level"),
        Index("ix_opportunity_audits_recommended_action", "recommended_action"),
        Index("ix_opportunity_audits_source_trust", "source_trust"),
        Index("ix_opportunity_audits_deadline_quality", "deadline_quality"),
        Index("ix_opportunity_audits_link_status", "link_status"),
    )

    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    audit_version: Mapped[str] = mapped_column(
        Text, nullable=False, default="1.0.0", server_default=text("'1.0.0'")
    )
    audit_status: Mapped[str] = mapped_column(Text, nullable=False)
    source_trust: Mapped[str] = mapped_column(Text, nullable=False)
    source_classification: Mapped[str] = mapped_column(Text, nullable=False)
    source_trust_reason: Mapped[str] = mapped_column(Text, nullable=False)
    opportunity_status: Mapped[str] = mapped_column(Text, nullable=False)
    link_status: Mapped[str] = mapped_column(Text, nullable=False)
    link_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    link_redirect_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    link_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    link_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_assessment: Mapped[str] = mapped_column(Text, nullable=False)
    audience_relevance: Mapped[str] = mapped_column(Text, nullable=False)
    geographic_accuracy: Mapped[str] = mapped_column(Text, nullable=False)
    eligibility_quality: Mapped[str] = mapped_column(Text, nullable=False)
    deadline_quality: Mapped[str] = mapped_column(Text, nullable=False)
    duplicate_status: Mapped[str] = mapped_column(Text, nullable=False)
    duplicate_group_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_level: Mapped[str] = mapped_column(Text, nullable=False)
    risk_indicators: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    quality_score: Mapped[int] = mapped_column(Integer, nullable=False)
    score_band: Mapped[str] = mapped_column(Text, nullable=False)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    correction_proposals: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    audited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    opportunity: Mapped[Opportunity] = relationship("Opportunity")
