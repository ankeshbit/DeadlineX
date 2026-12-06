"""Pydantic v2 response schemas for rule-based matching endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)

EligibilityStatusLiteral = Literal["eligible", "possibly_eligible", "not_eligible", "unknown"]
ReasonResultLiteral = Literal["pass", "fail", "unknown"]
MatchSortLiteral = Literal["score", "relevance", "newest", "deadline"]


class MatchReasonOut(BaseModel):
    """Single explainable criterion evaluation entry."""

    criterion: str
    result: ReasonResultLiteral
    text: str


class MissingInfoWarningOut(BaseModel):
    """Missing profile or opportunity information warning."""

    source: Literal["profile", "opportunity"]
    field: str
    message: str


class ScoreComponentOut(BaseModel):
    """Single weighted score component contribution."""

    key: str
    label: str
    score: int
    max_score: int
    explanation: str


class ScoreBreakdownOut(BaseModel):
    """Full transparent breakdown of the 0-100 match score."""

    algorithm_version: str
    total_score: int
    disqualified_by_eligibility: bool
    weights: dict[str, int]
    components: list[ScoreComponentOut]
    matched_skills: list[str]
    missing_required_skills: list[str]
    missing_optional_skills: list[str]


class MatchResultOut(BaseModel):
    """Full student match explanation for a single opportunity."""

    opportunity_id: UUID
    eligibility_status: EligibilityStatusLiteral
    match_score: int
    score: int
    summary_reason: str | None = None
    reasons: list[MatchReasonOut]
    missing_info: list[MissingInfoWarningOut]
    score_breakdown: ScoreBreakdownOut
    algorithm_version: str
    profile_version: int
    opportunity_version: int
    computed_at: datetime
    is_stale: bool = False


class MatchOpportunitySnippetOut(BaseModel):
    """Compact opportunity context embedded in GET /v1/me/matches items."""

    id: UUID
    title: str
    organization: str
    category: OpportunityCategoryOut
    summary: str | None
    deadline_at: datetime | None
    deadline_has_time: bool
    days_remaining: int | None
    is_expired: bool
    is_rolling: bool
    location: str | None
    work_mode: WorkModeLiteral | None
    verification_status: VerificationStatusLiteral
    published_at: datetime | None


class UserMatchItemOut(MatchResultOut):
    """Persisted match row combined with active opportunity metadata."""

    opportunity: MatchOpportunitySnippetOut


class UserMatchesPageOut(BaseModel):
    """Cursor-paginated response envelope for GET /v1/me/matches."""

    items: list[UserMatchItemOut]
    next_cursor: str | None


class MatchRefreshOut(BaseModel):
    """Summary returned after recalculating a student's matches."""

    evaluated_count: int = Field(ge=0)
    eligible_count: int = Field(ge=0)
    possibly_eligible_count: int = Field(ge=0)
    not_eligible_count: int = Field(ge=0)
    unknown_count: int = Field(ge=0)
    removed_stale_count: int = Field(ge=0)
    profile_version: int = Field(ge=1)
    algorithm_version: str
    refreshed_at: datetime
