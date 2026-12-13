"""Shared serialization and date-boundary helpers for opportunities, saved items, and tracker."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, time
from typing import Literal, cast
from uuid import UUID

from fastapi import status

from app.core.errors import AppError
from app.core.time import IST_ZONE, UTC_ZONE
from app.modules.matching.engine import pick_summary_reason
from app.modules.matching.models import UserOpportunityMatch
from app.modules.matching.rules import MATCHING_ALGORITHM_VERSION
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    GeographicScopeLiteral,
    OpportunityCardOut,
    OpportunityCategoryOut,
    OpportunityMatchSummaryOut,
    OpportunitySkillOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)


def parse_filter_boundary(raw: str | None, *, end_of_day: bool, field_name: str) -> datetime | None:
    """Parse an ISO-8601 date or timezone-aware datetime filter boundary into UTC."""
    if raw is None or not raw.strip():
        return None
    cleaned = raw.strip()
    if len(cleaned) == 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        try:
            parsed_date = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise AppError(
                f"Invalid date for {field_name}",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[{"field": field_name, "issue": "must be ISO-8601 date or datetime"}],
            ) from exc
        t = time(23, 59, 59) if end_of_day else time(0, 0, 0)
        return datetime.combine(parsed_date, t, tzinfo=IST_ZONE).astimezone(UTC_ZONE)

    try:
        iso_dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(
            f"Invalid datetime for {field_name}",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": field_name, "issue": "must be ISO-8601 datetime"}],
        ) from exc
    if iso_dt.tzinfo is None:
        iso_dt = iso_dt.replace(tzinfo=UTC_ZONE)
    return iso_dt.astimezone(UTC_ZONE)


def compute_days_remaining(deadline_at: datetime | None, now: datetime) -> tuple[int | None, bool]:
    """Compute ceiling days remaining and expiry flag relative to UTC now."""
    if deadline_at is None:
        return None, False
    delta_seconds = (deadline_at - now).total_seconds()
    if delta_seconds <= 0:
        return 0, True
    return max(0, math.ceil(delta_seconds / 86400)), False


def serialize_opportunity_skills(opp: Opportunity) -> list[OpportunitySkillOut]:
    """Serialize attached skills in deterministic alphabetical order."""
    sorted_links = sorted(opp.opportunity_skills, key=lambda link: link.skill.name.lower())
    return [
        OpportunitySkillOut(
            id=link.skill.id,
            name=link.skill.name,
            slug=link.skill.slug,
            is_required=link.is_required,
        )
        for link in sorted_links
    ]


def build_match_summary(
    opp: Opportunity,
    match: UserOpportunityMatch | None,
    *,
    current_profile_version: int | None,
) -> OpportunityMatchSummaryOut | None:
    """Build compact match summary for card/list payloads."""
    if match is None:
        return None
    elig = cast(
        Literal["eligible", "possibly_eligible", "not_eligible", "unknown"],
        match.eligibility_status,
    )
    is_stale = (
        (current_profile_version is not None and match.profile_version != current_profile_version)
        or match.opportunity_version != opp.version
        or match.algorithm_version != MATCHING_ALGORITHM_VERSION
    )
    return OpportunityMatchSummaryOut(
        status=elig,
        eligibility_status=elig,
        score=match.score,
        match_score=match.score,
        summary_reason=pick_summary_reason(match.eligibility_status, match.reasons or []),
        missing_info=list(match.missing_info or []),
        is_stale=is_stale,
    )


def build_opportunity_card_out(
    opp: Opportunity,
    *,
    now: datetime,
    match: UserOpportunityMatch | None = None,
    current_profile_version: int | None = None,
    match_summary_override: OpportunityMatchSummaryOut | None = None,
    is_saved: bool = False,
    my_application_id: UUID | None = None,
    my_application_status: str | None = None,
) -> OpportunityCardOut:
    """Serialize an Opportunity ORM row into an OpportunityCardOut response."""
    days_remaining, is_expired = compute_days_remaining(opp.deadline_at, now)
    if opp.verification_status == "expired":
        is_expired = True
    summary_out = (
        match_summary_override
        if match_summary_override is not None
        else build_match_summary(opp, match, current_profile_version=current_profile_version)
    )
    return OpportunityCardOut(
        id=opp.id,
        title=opp.title,
        organization=opp.organization,
        category=OpportunityCategoryOut.model_validate(opp.category),
        summary=opp.summary,
        deadline_at=opp.deadline_at,
        deadline_has_time=opp.deadline_has_time,
        days_remaining=days_remaining,
        is_expired=is_expired,
        is_rolling=opp.is_rolling,
        location=opp.location,
        country=opp.country,
        geographic_scope=cast(GeographicScopeLiteral | None, opp.geographic_scope),
        work_mode=cast(WorkModeLiteral | None, opp.work_mode),
        eligibility_summary=opp.eligibility_text,
        verification_status=cast(VerificationStatusLiteral, opp.verification_status),
        reported_warning=(
            "Some details on this listing have been reported by students "
            "and are under admin review. "
            "This report is not yet a confirmed violation."
            if opp.verification_status == "reported"
            else None
        ),
        last_verified_at=opp.last_checked_at or opp.published_at,
        published_at=opp.published_at,
        skills=serialize_opportunity_skills(opp),
        match=summary_out,
        is_matched=summary_out is not None,
        is_saved=is_saved,
        my_application_id=my_application_id,
        my_application_status=my_application_status,
    )
