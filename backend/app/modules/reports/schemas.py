"""Pydantic schemas for student opportunity reporting and admin moderation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.opportunities.schemas import (
    AdminOpportunityDetailOut,
    OpportunityUpdateIn,
    VerificationStatusLiteral,
    _normalize_optional_text,
    _validate_http_url,
)

REPORT_REASONS: tuple[str, ...] = (
    "fake_or_scam",
    "expired_or_closed",
    "incorrect_deadline",
    "incorrect_eligibility",
    "misleading_information",
    "broken_application_link",
    "duplicate_opportunity",
    "suspicious_organization",
    "other",
)
REPORT_STATUSES: tuple[str, ...] = (
    "open",
    "under_review",
    "resolved",
    "dismissed",
    "confirmed",
)
REPORT_RESOLUTIONS: tuple[str, ...] = (
    "opportunity_corrected",
    "opportunity_expired",
    "opportunity_rejected",
    "opportunity_hidden",
    "duplicate_confirmed",
    "no_issue_found",
    "insufficient_evidence",
    "other",
)

ReportReasonLiteral = Literal[
    "fake_or_scam",
    "expired_or_closed",
    "incorrect_deadline",
    "incorrect_eligibility",
    "misleading_information",
    "broken_application_link",
    "duplicate_opportunity",
    "suspicious_organization",
    "other",
]
ReportStatusLiteral = Literal["open", "under_review", "resolved", "dismissed", "confirmed"]
AdminReportStatusPatchLiteral = Literal["open", "under_review"]
ReportResolutionLiteral = Literal[
    "opportunity_corrected",
    "opportunity_expired",
    "opportunity_rejected",
    "opportunity_hidden",
    "duplicate_confirmed",
    "no_issue_found",
    "insufficient_evidence",
    "other",
]
ReportSortLiteral = Literal["priority", "newest", "oldest"]


class ReportCreateIn(BaseModel):
    """Payload for verified student report submission."""

    model_config = ConfigDict(extra="forbid")

    reason: ReportReasonLiteral
    description: str | None = None
    evidence_url: str | None = None

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="description", max_length=1000, preserve_newlines=True
        )

    @field_validator("evidence_url")
    @classmethod
    def _validate_evidence_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = _validate_http_url(value, field_name="evidence_url")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("evidence_url must not contain whitespace")
        parsed = urlsplit(cleaned)
        if parsed.username or parsed.password:
            raise ValueError("evidence_url must not contain embedded credentials")
        return cleaned


class ReportOut(BaseModel):
    """Student-safe report representation without admin notes or other reporters' PII."""

    id: UUID
    opportunity_id: UUID
    opportunity_title: str
    opportunity_organization: str
    opportunity_status: VerificationStatusLiteral
    reason: str
    description: str | None
    evidence_url: str | None
    status: ReportStatusLiteral
    resolution: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class ReportListOut(BaseModel):
    """Paginated report history for GET /v1/me/reports."""

    items: list[ReportOut]
    total: int
    limit: int
    offset: int


class AdminReportOpportunitySnippetOut(BaseModel):
    """Compact opportunity context shown inside the admin moderation queue."""

    id: UUID
    title: str
    organization: str
    verification_status: VerificationStatusLiteral
    deadline_at: datetime | None
    application_url: str
    version: int


class AdminReportOut(BaseModel):
    """Admin moderation view for an opportunity report."""

    id: UUID
    opportunity_id: UUID
    reporter_id: UUID | None
    reporter_email: str | None
    reason: str
    description: str | None
    evidence_url: str | None
    status: ReportStatusLiteral
    resolution: str | None
    admin_notes: str | None
    assigned_admin_id: UUID | None
    resolved_by: UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    distinct_active_reporters: int
    opportunity: AdminReportOpportunitySnippetOut


class AdminReportListOut(BaseModel):
    """Paginated response for GET /v1/admin/reports."""

    items: list[AdminReportOut]
    total: int
    limit: int
    offset: int


class AdminReportDetailOut(AdminReportOut):
    """Full investigation view including opportunity verification history and sibling reports."""

    opportunity_detail: AdminOpportunityDetailOut
    sibling_active_reports: list[AdminReportOut] = Field(default_factory=list)


class AdminReportSummaryOut(BaseModel):
    """Queue overview counts for /admin/reports."""

    open_count: int
    under_review_count: int
    resolved_count: int
    dismissed_count: int
    multi_reported_opportunities_count: int
    open_scam_count: int


class AdminReportStatusIn(BaseModel):
    """Payload for PATCH /v1/admin/reports/{report_id}/status."""

    model_config = ConfigDict(extra="forbid")

    status: AdminReportStatusPatchLiteral
    admin_notes: str | None = None
    assign_to_me: bool = True

    @field_validator("admin_notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="admin_notes", max_length=2000, preserve_newlines=True
        )


class AdminReportResolveIn(BaseModel):
    """Payload for POST /v1/admin/reports/{report_id}/resolve."""

    model_config = ConfigDict(extra="forbid")

    resolution: ReportResolutionLiteral
    admin_notes: str | None = None
    resolve_sibling_reports: bool = True
    opportunity_correction: OpportunityUpdateIn | None = None

    @field_validator("admin_notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="admin_notes", max_length=2000, preserve_newlines=True
        )


class AdminReportDismissIn(BaseModel):
    """Payload for POST /v1/admin/reports/{report_id}/dismiss."""

    model_config = ConfigDict(extra="forbid")

    resolution: Literal["no_issue_found", "insufficient_evidence", "other"] = "no_issue_found"
    admin_notes: str | None = None
    dismiss_sibling_reports: bool = False

    @field_validator("admin_notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="admin_notes", max_length=2000, preserve_newlines=True
        )
