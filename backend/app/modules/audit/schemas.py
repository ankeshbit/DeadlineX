"""Pydantic contracts for the Phase 5 opportunity quality audit system and admin UI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ingestion.normalizer import clean_plain_text
from app.modules.opportunities.schemas import AdminOpportunityOut, OpportunityVerificationOut

AuditStatusLiteral = Literal[
    "ready_for_approval",
    "needs_review",
    "needs_corrections",
    "hold",
    "duplicate_candidate",
    "expired_or_closed",
    "reject_recommended",
]
SourceTrustLiteral = Literal["high", "medium", "low", "unknown"]
OpportunityAuditLifecycleLiteral = Literal[
    "open",
    "closing_soon",
    "rolling",
    "deadline_not_announced",
    "registration_closed",
    "event_completed",
    "temporarily_unavailable",
    "unverifiable",
    "potentially_withdrawn",
]
AuditLinkStatusLiteral = Literal[
    "verified_official",
    "verified_platform",
    "redirected_valid",
    "requires_manual_review",
    "broken",
    "unknown",
]
EligibilityQualityLiteral = Literal[
    "verified", "partially_verified", "uncertain", "incorrect", "not_available"
]
DeadlineQualityLiteral = Literal[
    "verified_exact",
    "verified_date_only",
    "rolling",
    "not_announced",
    "ambiguous",
    "incorrect",
    "not_available",
]
RiskLevelLiteral = Literal["low", "medium", "high", "critical", "unknown"]
RecommendedActionLiteral = Literal[
    "approve",
    "edit_and_approve",
    "keep_pending",
    "reject",
    "mark_expired",
    "mark_duplicate",
]


class CorrectionProposalOut(BaseModel):
    """Structured suggested correction produced by the deterministic audit engine."""

    model_config = ConfigDict(extra="forbid")

    field: str
    existing_value: Any
    proposed_value: Any
    reason: str
    evidence_url: str | None = None
    evidence_timestamp: datetime | None = None
    confidence: str = "high"
    manual_approval_required: bool = True


class AuditOpportunityRowOut(BaseModel):
    """Audited opportunity item returned in list and detail endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    opportunity_id: UUID
    audit_version: str
    audit_status: AuditStatusLiteral
    source_trust: SourceTrustLiteral
    source_classification: str
    source_trust_reason: str
    opportunity_status: OpportunityAuditLifecycleLiteral
    link_status: AuditLinkStatusLiteral
    link_http_status: int | None
    link_redirect_url: str | None
    link_checked_at: datetime | None
    link_evidence: str | None
    category_assessment: str
    audience_relevance: str
    geographic_accuracy: str
    eligibility_quality: EligibilityQualityLiteral
    deadline_quality: DeadlineQualityLiteral
    duplicate_status: str
    duplicate_group_key: str | None
    duplicate_recommendation: str | None
    risk_level: RiskLevelLiteral
    risk_indicators: list[str]
    quality_score: int
    score_band: str
    score_breakdown: dict[str, int]
    recommended_action: RecommendedActionLiteral
    evidence: dict[str, Any]
    warnings: list[str]
    correction_proposals: list[CorrectionProposalOut]
    audited_at: datetime
    source_name: str | None = None
    source_last_success_at: datetime | None = None
    source_last_run_status: str | None = None
    submission_id: UUID | None = None
    duplicate_candidate_id: UUID | None = None
    publication_blockers: list[str] = Field(default_factory=list)
    publication_warnings: list[str] = Field(default_factory=list)
    original_extracted: dict[str, Any] | None = None
    verifications: list[OpportunityVerificationOut] = Field(default_factory=list)
    opportunity: AdminOpportunityOut


class AuditSummaryOut(BaseModel):
    """SQL-aggregated summary counts across audited opportunities and DB publication states."""

    model_config = ConfigDict(extra="forbid")

    total_audited: int = 0
    by_audit_status: dict[str, int] = Field(default_factory=dict)
    by_recommended_action: dict[str, int] = Field(default_factory=dict)
    by_verification_status: dict[str, int] = Field(default_factory=dict)
    published_count: int = 0
    pending_verification_count: int = 0
    by_risk_level: dict[str, int] = Field(default_factory=dict)
    by_source_trust: dict[str, int] = Field(default_factory=dict)
    by_link_status: dict[str, int] = Field(default_factory=dict)
    by_deadline_quality: dict[str, int] = Field(default_factory=dict)
    by_eligibility_quality: dict[str, int] = Field(default_factory=dict)
    by_geographic_scope: dict[str, int] = Field(default_factory=dict)
    with_correction_proposals: int = 0
    average_quality_score: float = 0.0


class AuditOpportunityListOut(BaseModel):
    """Paginated response for GET /v1/admin/audit/opportunities."""

    items: list[AuditOpportunityRowOut]
    total: int
    limit: int
    offset: int
    summary: AuditSummaryOut = Field(default_factory=AuditSummaryOut)


class AuditRunIn(BaseModel):
    """Payload for POST /v1/admin/audit/run."""

    model_config = ConfigDict(extra="forbid")

    check_live_urls: bool = False
    limit_urls: int = Field(default=50, ge=1, le=250)


class AuditRunResultOut(BaseModel):
    """Summary returned after recomputing opportunity audits."""

    model_config = ConfigDict(extra="forbid")

    total_audited: int
    urls_checked: int
    by_audit_status: dict[str, int]
    by_recommended_action: dict[str, int]
    audited_at: datetime


class CorrectionDecisionIn(BaseModel):
    """Individual admin review decision on a single correction proposal field."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=64)
    decision: Literal["accept", "edit", "reject"]
    edited_value: Any = None
    reason: str | None = Field(default=None, max_length=300)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=300)


class ApplyCorrectionsIn(BaseModel):
    """Admin-explicit payload reviewing and applying selected correction proposals."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    fields: list[str] = Field(default_factory=list, max_length=15)
    decisions: list[CorrectionDecisionIn] = Field(default_factory=list, max_length=15)
    approve_after: bool = False
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _require_fields_or_decisions(self) -> ApplyCorrectionsIn:
        if not self.fields and not self.decisions:
            raise ValueError("Provide at least one field or correction decision")
        return self

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=500)


class OpportunityExpireIn(BaseModel):
    """Payload for POST /v1/admin/opportunities/{opportunity_id}/expire."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = clean_plain_text(value, max_length=500)
        if not cleaned or len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters")
        return cleaned


class OpportunityMarkDuplicateIn(BaseModel):
    """Payload for POST /v1/admin/opportunities/{opportunity_id}/mark-duplicate."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    duplicate_of_opportunity_id: UUID
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=500)
