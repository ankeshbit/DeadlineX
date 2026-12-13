"""Service layer for rule-based matching, bounded refreshes, persistence, and APIs."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from fastapi import status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BadRequestError, NotFoundError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.rate_limit import enforce_rate_limit
from app.core.time import utcnow
from app.modules.matching import repository
from app.modules.matching.engine import (
    MatchEvaluationResult,
    OpportunityMatchTarget,
    SkillInputData,
    StudentMatchProfile,
    evaluate_match,
    pick_summary_reason,
)
from app.modules.matching.models import UserOpportunityMatch
from app.modules.matching.rules import ELIGIBILITY_RANK, MATCHING_ALGORITHM_VERSION, SCORE_WEIGHTS
from app.modules.matching.schemas import (
    EligibilityStatusLiteral,
    MatchOpportunitySnippetOut,
    MatchReasonOut,
    MatchRefreshOut,
    MatchResultOut,
    MatchSortLiteral,
    MissingInfoWarningOut,
    ScoreBreakdownOut,
    UserMatchesPageOut,
    UserMatchItemOut,
)
from app.modules.opportunities.models import (
    ACTIVE_REPORT_STATUSES,
    SCAM_REPORT_REASONS,
    Opportunity,
)
from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)
from app.modules.profiles.models import UserProfile

MATCH_BATCH_SIZE = 200
_VALID_ELIGIBILITY_STATUSES = frozenset(
    {"eligible", "possibly_eligible", "not_eligible", "unknown"}
)


def _compute_days_remaining(deadline_at: datetime | None, now: datetime) -> tuple[int | None, bool]:
    if deadline_at is None:
        return None, False
    delta_seconds = (deadline_at - now).total_seconds()
    if delta_seconds <= 0:
        return 0, True
    return max(0, math.ceil(delta_seconds / 86400)), False


def _build_student_snapshot(
    *,
    user_id: UUID,
    profile: UserProfile | None,
    skill_ids: set[UUID],
    active_category_ids: set[UUID],
) -> StudentMatchProfile:
    if profile is None:
        return StudentMatchProfile(
            user_id=user_id,
            college=None,
            degree=None,
            branch=None,
            current_year=None,
            graduation_year=None,
            interests=(),
            preferred_category_ids=(),
            preferred_locations=(),
            work_mode_pref=None,
            skill_ids=frozenset(skill_ids),
            profile_version=1,
        )
    filtered_cats = tuple(
        cat_id for cat_id in profile.preferred_category_ids if cat_id in active_category_ids
    )
    return StudentMatchProfile(
        user_id=user_id,
        college=profile.college,
        degree=profile.degree,
        branch=profile.branch,
        current_year=profile.current_year,
        graduation_year=profile.graduation_year,
        interests=tuple(profile.interests),
        preferred_category_ids=filtered_cats,
        preferred_locations=tuple(profile.preferred_locations),
        work_mode_pref=profile.work_mode_pref,
        skill_ids=frozenset(skill_ids),
        profile_version=profile.profile_version,
    )


def _build_opportunity_target(opp: Opportunity) -> OpportunityMatchTarget:
    skills = tuple(
        SkillInputData(
            skill_id=link.skill_id,
            name=link.skill.name,
            is_required=link.is_required,
        )
        for link in opp.opportunity_skills
        if link.skill is not None
    )
    return OpportunityMatchTarget(
        opportunity_id=opp.id,
        category_id=opp.category_id,
        category_name=opp.category.name if opp.category else "Opportunity",
        title=opp.title,
        summary=opp.summary,
        description=opp.description,
        eligibility_text=opp.eligibility_text,
        eligibility=dict(opp.eligibility or {}),
        deadline_at=opp.deadline_at,
        location=opp.location,
        work_mode=opp.work_mode,
        compensation_text=opp.compensation_text,
        published_at=opp.published_at,
        skills=skills,
        opportunity_version=opp.version,
    )


def _evaluation_to_db_row(
    *,
    user_id: UUID,
    opportunity_id: UUID,
    profile_version: int,
    opportunity_version: int,
    result: MatchEvaluationResult,
    computed_at: datetime,
) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "opportunity_id": opportunity_id,
        "eligibility_status": result.eligibility_status,
        "score": result.match_score,
        "reasons": [reason.to_dict() for reason in result.reasons],
        "score_breakdown": result.to_score_breakdown_dict(),
        "missing_info": [warning.to_dict() for warning in result.missing_info],
        "algorithm_version": result.algorithm_version,
        "profile_version": profile_version,
        "opportunity_version": opportunity_version,
        "computed_at": computed_at,
    }


def _normalize_score_breakdown(
    raw: dict[str, Any] | None,
    *,
    fallback_score: int,
    eligibility_status: str,
    algorithm_version: str,
) -> ScoreBreakdownOut:
    data = raw or {}
    if "components" in data and "weights" in data:
        return ScoreBreakdownOut.model_validate(data)
    return ScoreBreakdownOut(
        algorithm_version=algorithm_version,
        total_score=fallback_score,
        disqualified_by_eligibility=eligibility_status == "not_eligible",
        weights=dict(SCORE_WEIGHTS),
        components=[],
        matched_skills=[],
        missing_required_skills=[],
        missing_optional_skills=[],
    )


def _persisted_to_result_out(
    match: UserOpportunityMatch,
    *,
    current_profile_version: int,
    current_opportunity_version: int,
) -> MatchResultOut:
    reasons_list = [MatchReasonOut.model_validate(r) for r in (match.reasons or [])]
    missing_list = [MissingInfoWarningOut.model_validate(m) for m in (match.missing_info or [])]
    breakdown = _normalize_score_breakdown(
        match.score_breakdown,
        fallback_score=match.score,
        eligibility_status=match.eligibility_status,
        algorithm_version=match.algorithm_version,
    )
    is_stale = (
        match.profile_version != current_profile_version
        or match.opportunity_version != current_opportunity_version
        or match.algorithm_version != MATCHING_ALGORITHM_VERSION
    )
    return MatchResultOut(
        opportunity_id=match.opportunity_id,
        eligibility_status=cast(EligibilityStatusLiteral, match.eligibility_status),
        match_score=match.score,
        score=match.score,
        summary_reason=pick_summary_reason(match.eligibility_status, match.reasons or []),
        reasons=reasons_list,
        missing_info=missing_list,
        score_breakdown=breakdown,
        algorithm_version=match.algorithm_version,
        profile_version=match.profile_version,
        opportunity_version=match.opportunity_version,
        computed_at=match.computed_at,
        is_stale=is_stale,
    )


def _evaluation_to_result_out(
    *,
    opportunity_id: UUID,
    profile_version: int,
    opportunity_version: int,
    result: MatchEvaluationResult,
    computed_at: datetime,
) -> MatchResultOut:
    reason_dicts = [r.to_dict() for r in result.reasons]
    return MatchResultOut(
        opportunity_id=opportunity_id,
        eligibility_status=result.eligibility_status,
        match_score=result.match_score,
        score=result.match_score,
        summary_reason=pick_summary_reason(result.eligibility_status, reason_dicts),
        reasons=[MatchReasonOut.model_validate(r) for r in reason_dicts],
        missing_info=[
            MissingInfoWarningOut.model_validate(m.to_dict()) for m in result.missing_info
        ],
        score_breakdown=ScoreBreakdownOut.model_validate(result.to_score_breakdown_dict()),
        algorithm_version=result.algorithm_version,
        profile_version=profile_version,
        opportunity_version=opportunity_version,
        computed_at=computed_at,
        is_stale=False,
    )


def _is_opportunity_active_for_matches(opp: Opportunity, *, now: datetime) -> bool:
    if opp.archived_at is not None:
        return False
    if opp.deadline_at is not None and opp.deadline_at <= now:
        return False
    if opp.verification_status == "verified":
        return True
    if opp.verification_status == "reported":
        has_open_scam = any(
            rep.status in ACTIVE_REPORT_STATUSES and rep.reason in SCAM_REPORT_REASONS
            for rep in (opp.reports or [])
        )
        return not has_open_scam
    return False


def refresh_user_matches_in_tx(db: Session, *, user_id: UUID) -> MatchRefreshOut:
    """Recompute all active opportunity matches for user_id inside caller's transaction."""
    now = utcnow()
    profile, skill_ids = repository.get_student_profile_and_skills(db, user_id=user_id)
    active_category_ids = repository.get_active_category_ids(db)
    student = _build_student_snapshot(
        user_id=user_id,
        profile=profile,
        skill_ids=skill_ids,
        active_category_ids=active_category_ids,
    )

    counts = {
        "eligible": 0,
        "possibly_eligible": 0,
        "not_eligible": 0,
        "unknown": 0,
    }
    evaluated = 0
    after_id: UUID | None = None

    while True:
        batch = repository.list_active_opportunities_batch(
            db,
            now=now,
            after_id=after_id,
            batch_size=MATCH_BATCH_SIZE,
        )
        if not batch:
            break

        upsert_rows: list[dict[str, Any]] = []
        for opp in batch:
            target = _build_opportunity_target(opp)
            result = evaluate_match(student, target, now=now)
            counts[result.eligibility_status] += 1
            evaluated += 1
            upsert_rows.append(
                _evaluation_to_db_row(
                    user_id=user_id,
                    opportunity_id=opp.id,
                    profile_version=student.profile_version,
                    opportunity_version=opp.version,
                    result=result,
                    computed_at=now,
                )
            )

        repository.upsert_match_rows(db, rows=upsert_rows)
        after_id = batch[-1].id
        if len(batch) < MATCH_BATCH_SIZE:
            break

    removed = repository.delete_inactive_matches_for_user(db, user_id=user_id, now=now)
    return MatchRefreshOut(
        evaluated_count=evaluated,
        eligible_count=counts["eligible"],
        possibly_eligible_count=counts["possibly_eligible"],
        not_eligible_count=counts["not_eligible"],
        unknown_count=counts["unknown"],
        removed_stale_count=removed,
        profile_version=student.profile_version,
        algorithm_version=MATCHING_ALGORITHM_VERSION,
        refreshed_at=now,
    )


def refresh_user_matches_for_endpoint(
    db: Session,
    *,
    settings: Settings,
    user_id: UUID,
) -> MatchRefreshOut:
    """Rate-limited endpoint handler to recalculate matches for the authenticated user."""
    enforce_rate_limit(
        settings,
        scope="match_refresh",
        subject_id=str(user_id),
        max_requests=settings.match_refresh_max_requests,
        window_seconds=settings.match_refresh_window_seconds,
    )
    summary = refresh_user_matches_in_tx(db, user_id=user_id)
    db.commit()
    return summary


def refresh_matches_for_opportunity(db: Session, *, opportunity_id: UUID) -> int:
    """Recompute matches for all active users against one opportunity inside caller's tx."""
    now = utcnow()
    opp = repository.get_opportunity_for_matching(
        db, opportunity_id=opportunity_id, detail_visible_only=False
    )
    if opp is None:
        return 0

    # Never persist matches for unpublished, rejected, archived, scam-reported, or expired items.
    active_opp = repository.get_opportunity_for_matching(
        db, opportunity_id=opportunity_id, detail_visible_only=True
    )
    if active_opp is None or not _is_opportunity_active_for_matches(active_opp, now=now):
        repository.delete_matches_for_opportunity(db, opportunity_id=opportunity_id)
        return 0

    target = _build_opportunity_target(active_opp)
    active_category_ids = repository.get_active_category_ids(db)
    after_user_id: UUID | None = None
    total_updated = 0

    while True:
        profiles, skills_map = repository.list_active_profiles_batch(
            db,
            after_user_id=after_user_id,
            batch_size=MATCH_BATCH_SIZE,
        )
        if not profiles:
            break

        rows: list[dict[str, Any]] = []
        for profile in profiles:
            student = _build_student_snapshot(
                user_id=profile.user_id,
                profile=profile,
                skill_ids=skills_map.get(profile.user_id, set()),
                active_category_ids=active_category_ids,
            )
            result = evaluate_match(student, target, now=now)
            rows.append(
                _evaluation_to_db_row(
                    user_id=profile.user_id,
                    opportunity_id=active_opp.id,
                    profile_version=student.profile_version,
                    opportunity_version=active_opp.version,
                    result=result,
                    computed_at=now,
                )
            )

        repository.upsert_match_rows(db, rows=rows)
        total_updated += len(rows)
        after_user_id = profiles[-1].user_id
        if len(profiles) < MATCH_BATCH_SIZE:
            break

    return total_updated


def remove_matches_for_opportunity(db: Session, *, opportunity_id: UUID) -> int:
    """Remove all persisted matches for an unpublished/rejected/archived/scam opportunity."""
    return repository.delete_matches_for_opportunity(db, opportunity_id=opportunity_id)


def get_opportunity_match_for_user(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> MatchResultOut:
    """Return full match explanation for current student and a visible opportunity."""
    now = utcnow()
    opp = repository.get_opportunity_for_matching(
        db, opportunity_id=opportunity_id, detail_visible_only=True
    )
    if opp is None:
        raise NotFoundError("Opportunity not found")

    profile, skill_ids = repository.get_student_profile_and_skills(db, user_id=user_id)
    active_category_ids = repository.get_active_category_ids(db)
    student = _build_student_snapshot(
        user_id=user_id,
        profile=profile,
        skill_ids=skill_ids,
        active_category_ids=active_category_ids,
    )

    is_active = opp.deadline_at is None or opp.deadline_at > now
    if is_active and opp.verification_status in ("verified", "reported"):
        persisted = repository.get_persisted_match(
            db, user_id=user_id, opportunity_id=opportunity_id
        )
        if (
            persisted is not None
            and persisted.profile_version == student.profile_version
            and persisted.opportunity_version == opp.version
            and persisted.algorithm_version == MATCHING_ALGORITHM_VERSION
        ):
            return _persisted_to_result_out(
                persisted,
                current_profile_version=student.profile_version,
                current_opportunity_version=opp.version,
            )

        target = _build_opportunity_target(opp)
        result = evaluate_match(student, target, now=now)
        row = _evaluation_to_db_row(
            user_id=user_id,
            opportunity_id=opp.id,
            profile_version=student.profile_version,
            opportunity_version=opp.version,
            result=result,
            computed_at=now,
        )
        repository.upsert_match_rows(db, rows=[row])
        db.commit()
        return _evaluation_to_result_out(
            opportunity_id=opp.id,
            profile_version=student.profile_version,
            opportunity_version=opp.version,
            result=result,
            computed_at=now,
        )

    # Expired (non-archived, non-scam) opportunity: evaluate without persisting recommendation.
    target = _build_opportunity_target(opp)
    result = evaluate_match(student, target, now=now)
    return _evaluation_to_result_out(
        opportunity_id=opp.id,
        profile_version=student.profile_version,
        opportunity_version=opp.version,
        result=result,
        computed_at=now,
    )


def get_user_profile_version(db: Session, *, user_id: UUID) -> int:
    """Return current profile_version for user_id (defaults to 1 if uninitialized)."""
    profile, _ = repository.get_student_profile_and_skills(db, user_id=user_id)
    return profile.profile_version if profile is not None else 1


def get_opportunity_match_summary_data(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> dict[str, Any]:
    """Return compact match summary data for opportunity detail card."""
    res = get_opportunity_match_for_user(db, user_id=user_id, opportunity_id=opportunity_id)
    return {
        "status": res.eligibility_status,
        "eligibility_status": res.eligibility_status,
        "score": res.match_score,
        "match_score": res.match_score,
        "summary_reason": res.summary_reason,
        "missing_info": [item.model_dump() for item in res.missing_info],
        "is_stale": res.is_stale,
    }


def _validate_and_decode_matches_cursor(
    cursor: str | None,
    *,
    sort: str,
    secret: str,
) -> dict[str, Any] | None:
    if cursor is None:
        return None
    data = decode_cursor(cursor, secret)
    if data.get("sort") != sort:
        raise BadRequestError("Cursor does not match current sort parameter", code="bad_request")
    try:
        UUID(str(data["id"]))
        if sort == "deadline":
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["deadline_at"]))
        elif sort == "newest":
            datetime.fromisoformat(str(data["published_at"]))
        elif sort == "relevance":
            int(data["tier"])
            int(data["score"])
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["deadline_at"]))
            datetime.fromisoformat(str(data["published_at"]))
        else:
            int(data["score"])
            int(data["tier"])
            datetime.fromisoformat(str(data["published_at"]))
    except Exception as exc:
        raise BadRequestError("Invalid pagination cursor contents", code="bad_request") from exc
    return data


def _build_matches_cursor(
    match_row: UserOpportunityMatch,
    opp_row: Opportunity,
    *,
    sort: str,
    secret: str,
) -> str:
    if sort == "deadline":
        payload: dict[str, Any] = {
            "sort": "deadline",
            "is_null": opp_row.deadline_at is None,
            "deadline_at": opp_row.deadline_at.isoformat() if opp_row.deadline_at else None,
            "id": str(opp_row.id),
        }
    elif sort == "newest":
        published_val = opp_row.published_at or opp_row.created_at
        payload = {
            "sort": "newest",
            "published_at": published_val.isoformat(),
            "id": str(opp_row.id),
        }
    elif sort == "relevance":
        published_val = opp_row.published_at or opp_row.created_at
        payload = {
            "sort": "relevance",
            "tier": ELIGIBILITY_RANK.get(match_row.eligibility_status, 4),
            "score": match_row.score,
            "is_null": opp_row.deadline_at is None,
            "deadline_at": opp_row.deadline_at.isoformat() if opp_row.deadline_at else None,
            "published_at": published_val.isoformat(),
            "id": str(opp_row.id),
        }
    else:
        published_val = opp_row.published_at or opp_row.created_at
        payload = {
            "sort": "score",
            "score": match_row.score,
            "tier": ELIGIBILITY_RANK.get(match_row.eligibility_status, 4),
            "published_at": published_val.isoformat(),
            "id": str(opp_row.id),
        }
    return encode_cursor(payload, secret)


def list_user_matches(
    db: Session,
    *,
    settings: Settings,
    user_id: UUID,
    eligibility_statuses: list[str] | None = None,
    min_score: int | None = None,
    sort: MatchSortLiteral = "score",
    limit: int = 20,
    cursor: str | None = None,
) -> UserMatchesPageOut:
    """Return paginated persisted match results strictly scoped to user_id."""
    now = utcnow()
    cleaned_statuses = [
        item.strip().lower() for item in (eligibility_statuses or []) if item.strip()
    ]
    invalid_statuses = [s for s in cleaned_statuses if s not in _VALID_ELIGIBILITY_STATUSES]
    if invalid_statuses:
        raise AppError(
            "Invalid eligibility_status filter value",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[
                {"field": "eligibility_status", "issue": f"unsupported value: {val}"}
                for val in invalid_statuses
            ],
        )

    cursor_data = _validate_and_decode_matches_cursor(
        cursor,
        sort=sort,
        secret=settings.cursor_signing_secret,
    )

    profile, _ = repository.get_student_profile_and_skills(db, user_id=user_id)
    current_profile_version = profile.profile_version if profile is not None else 1

    query = repository.UserMatchesQuery(
        user_id=user_id,
        eligibility_statuses=list(dict.fromkeys(cleaned_statuses)),
        min_score=min_score,
        sort=sort,
        limit=limit,
        cursor_data=cursor_data,
    )

    rows, has_more = repository.list_user_matches(db, query=query, now=now)
    next_cursor = (
        _build_matches_cursor(
            rows[-1][0],
            rows[-1][1],
            sort=sort,
            secret=settings.cursor_signing_secret,
        )
        if has_more and rows
        else None
    )

    items: list[UserMatchItemOut] = []
    for match_row, opp_row in rows:
        base = _persisted_to_result_out(
            match_row,
            current_profile_version=current_profile_version,
            current_opportunity_version=opp_row.version,
        )
        days_remaining, is_expired = _compute_days_remaining(opp_row.deadline_at, now)
        if opp_row.verification_status == "expired":
            is_expired = True
        snippet = MatchOpportunitySnippetOut(
            id=opp_row.id,
            title=opp_row.title,
            organization=opp_row.organization,
            category=OpportunityCategoryOut.model_validate(opp_row.category),
            summary=opp_row.summary,
            deadline_at=opp_row.deadline_at,
            deadline_has_time=opp_row.deadline_has_time,
            days_remaining=days_remaining,
            is_expired=is_expired,
            is_rolling=opp_row.is_rolling,
            location=opp_row.location,
            work_mode=cast(WorkModeLiteral | None, opp_row.work_mode),
            verification_status=cast(VerificationStatusLiteral, opp_row.verification_status),
            published_at=opp_row.published_at,
        )
        items.append(UserMatchItemOut(**base.model_dump(), opportunity=snippet))

    return UserMatchesPageOut(items=items, next_cursor=next_cursor)
