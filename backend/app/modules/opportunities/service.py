"""Business logic for opportunity discovery, validation, lifecycle state machine, and mutations."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BadRequestError, ConflictError, NotFoundError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.time import IST_ZONE, UTC_ZONE, utcnow
from app.modules.catalog.service import resolve_skills, validate_active_category_ids
from app.modules.opportunities import repository
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    AdminOpportunityDetailOut,
    AdminOpportunityListOut,
    AdminOpportunityOut,
    OpportunityApproveIn,
    OpportunityCardOut,
    OpportunityCategoryOut,
    OpportunityCreateIn,
    OpportunityDetailOut,
    OpportunityPageOut,
    OpportunityRejectIn,
    OpportunitySkillInput,
    OpportunitySkillOut,
    OpportunitySortLiteral,
    OpportunityUpdateIn,
    OpportunityVerificationOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)

_TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "ref",
    }
)
_VALID_WORK_MODES = frozenset({"remote", "onsite", "hybrid"})
_VALID_APPROVE_SOURCES = frozenset({"pending_verification", "reported"})
_VALID_REJECT_SOURCES = frozenset({"pending_verification", "reported"})


def normalize_organization(organization: str) -> str:
    """Normalize organization names to lowercase alphanumeric tokens for dedupe/trgm matching."""
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", organization.lower())
    return " ".join(cleaned.split()) or organization.strip().lower()


def canonicalize_url(raw_url: str) -> str:
    """Normalize an application/source URL for deduplication."""
    parts = urlsplit(raw_url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/") or "/"
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_QUERY_PARAMS and not k.lower().startswith("utm_")
    ]
    filtered_query.sort()
    return urlunsplit((scheme, netloc, path, urlencode(filtered_query), ""))


def compute_content_hash(*, title: str, organization_normalized: str, canonical_url: str) -> str:
    """Compute SHA-256 fingerprint for deduplication checks."""
    payload = f"{' '.join(title.lower().split())}|{organization_normalized}|{canonical_url}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _parse_filter_boundary(
    raw: str | None, *, end_of_day: bool, field_name: str
) -> datetime | None:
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


def _compute_days_remaining(deadline_at: datetime | None, now: datetime) -> tuple[int | None, bool]:
    if deadline_at is None:
        return None, False
    delta_seconds = (deadline_at - now).total_seconds()
    if delta_seconds <= 0:
        return 0, True
    return max(0, math.ceil(delta_seconds / 86400)), False


def _serialize_skills(opp: Opportunity) -> list[OpportunitySkillOut]:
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


def _to_card_out(opp: Opportunity, *, now: datetime) -> OpportunityCardOut:
    days_remaining, is_expired = _compute_days_remaining(opp.deadline_at, now)
    if opp.verification_status == "expired":
        is_expired = True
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
        work_mode=cast(WorkModeLiteral | None, opp.work_mode),
        eligibility_summary=opp.eligibility_text,
        verification_status=cast(VerificationStatusLiteral, opp.verification_status),
        last_verified_at=opp.last_checked_at or opp.published_at,
        published_at=opp.published_at,
        skills=_serialize_skills(opp),
        match=None,
        is_saved=False,
    )


def _to_detail_out(opp: Opportunity, *, now: datetime) -> OpportunityDetailOut:
    card = _to_card_out(opp, now=now)
    return OpportunityDetailOut(
        **card.model_dump(),
        description=opp.description,
        eligibility=dict(opp.eligibility),
        opens_at=opp.opens_at,
        compensation_text=opp.compensation_text,
        attributes=dict(opp.attributes),
        application_url=opp.application_url,
        source_url=opp.source_url,
        link_status=cast(Literal["ok", "broken", "unchecked"], opp.link_status),
        version=opp.version,
        created_at=opp.created_at,
        updated_at=opp.updated_at,
    )


def _to_admin_out(opp: Opportunity) -> AdminOpportunityOut:
    return AdminOpportunityOut(
        id=opp.id,
        title=opp.title,
        organization=opp.organization,
        organization_normalized=opp.organization_normalized,
        category=OpportunityCategoryOut.model_validate(opp.category),
        summary=opp.summary,
        description=opp.description,
        eligibility_text=opp.eligibility_text,
        eligibility=dict(opp.eligibility),
        opens_at=opp.opens_at,
        deadline_at=opp.deadline_at,
        deadline_has_time=opp.deadline_has_time,
        is_rolling=opp.is_rolling,
        location=opp.location,
        work_mode=cast(WorkModeLiteral | None, opp.work_mode),
        compensation_text=opp.compensation_text,
        attributes=dict(opp.attributes),
        application_url=opp.application_url,
        source_url=opp.source_url,
        canonical_url=opp.canonical_url,
        verification_status=cast(VerificationStatusLiteral, opp.verification_status),
        confidence_score=opp.confidence_score,
        link_status=cast(Literal["ok", "broken", "unchecked"], opp.link_status),
        published_at=opp.published_at,
        last_checked_at=opp.last_checked_at,
        archived_at=opp.archived_at,
        duplicate_of_id=opp.duplicate_of_id,
        version=opp.version,
        created_by=opp.created_by,
        updated_by=opp.updated_by,
        created_at=opp.created_at,
        updated_at=opp.updated_at,
        skills=_serialize_skills(opp),
    )


def _validate_and_decode_cursor(
    cursor: str | None,
    *,
    effective_sort: str,
    secret: str,
) -> dict[str, Any] | None:
    if cursor is None:
        return None
    data = decode_cursor(cursor, secret)
    if data.get("sort") != effective_sort:
        raise BadRequestError("Cursor does not match current sort parameter", code="bad_request")
    try:
        UUID(str(data["id"]))
        if effective_sort == "deadline":
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["deadline_at"]))
        else:
            datetime.fromisoformat(str(data["published_at"]))
    except Exception as exc:
        raise BadRequestError("Invalid pagination cursor contents", code="bad_request") from exc
    return data


def _build_next_cursor(last: Opportunity, *, effective_sort: str, secret: str) -> str:
    if effective_sort == "deadline":
        payload: dict[str, Any] = {
            "sort": "deadline",
            "is_null": last.deadline_at is None,
            "deadline_at": last.deadline_at.isoformat() if last.deadline_at else None,
            "id": str(last.id),
        }
    else:
        assert last.published_at is not None
        payload = {
            "sort": "newest",
            "published_at": last.published_at.isoformat(),
            "id": str(last.id),
        }
    return encode_cursor(payload, secret)


def list_public_opportunities(
    db: Session,
    *,
    settings: Settings,
    q: str | None = None,
    categories: list[str] | None = None,
    deadline_from: str | None = None,
    deadline_to: str | None = None,
    deadline_within_days: int | None = None,
    no_deadline: bool = False,
    location: str | None = None,
    work_modes: list[str] | None = None,
    skills: list[str] | None = None,
    sort: OpportunitySortLiteral = "newest",
    limit: int = 20,
    cursor: str | None = None,
) -> OpportunityPageOut:
    """List verified, unexpired, non-archived items with search, filters, and keyset cursor."""
    now = utcnow()
    cleaned_q = " ".join(q.split()) if q and q.strip() else None
    normalized_q = normalize_organization(cleaned_q) if cleaned_q else None

    cleaned_work_modes = [mode.strip().lower() for mode in (work_modes or []) if mode.strip()]
    invalid_modes = [mode for mode in cleaned_work_modes if mode not in _VALID_WORK_MODES]
    if invalid_modes:
        raise AppError(
            "Invalid work_mode filter value",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[
                {"field": "work_mode", "issue": f"unsupported value: {m}"} for m in invalid_modes
            ],
        )

    parsed_from = _parse_filter_boundary(
        deadline_from, end_of_day=False, field_name="deadline_from"
    )
    parsed_to = _parse_filter_boundary(deadline_to, end_of_day=True, field_name="deadline_to")
    if deadline_within_days is not None:
        if no_deadline:
            raise AppError(
                "Cannot combine no_deadline=true with deadline_within_days",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[{"field": "deadline_within_days", "issue": "conflicts with no_deadline"}],
            )
        parsed_from = max(parsed_from, now) if parsed_from is not None else now
        within_to = now + timedelta(days=deadline_within_days)
        parsed_to = min(parsed_to, within_to) if parsed_to is not None else within_to

    if no_deadline and (parsed_from is not None or parsed_to is not None):
        raise AppError(
            "Cannot combine no_deadline=true with deadline_from/deadline_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "no_deadline", "issue": "conflicts with date range filters"}],
        )

    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise AppError(
            "deadline_from must be less than or equal to deadline_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "deadline_from", "issue": "must be <= deadline_to"}],
        )

    effective_sort = "newest" if sort == "relevance" else sort
    cursor_data = _validate_and_decode_cursor(
        cursor, effective_sort=effective_sort, secret=settings.cursor_signing_secret
    )

    feed_query = repository.OpportunityFeedQuery(
        q=cleaned_q,
        normalized_q=normalized_q,
        category_slugs=[c.strip().lower() for c in (categories or []) if c.strip()],
        deadline_from=parsed_from,
        deadline_to=parsed_to,
        no_deadline=no_deadline,
        location=" ".join(location.split()) if location and location.strip() else None,
        work_modes=list(dict.fromkeys(cleaned_work_modes)),
        skill_filters=[s.strip() for s in (skills or []) if s.strip()],
        sort=sort,
        limit=limit,
        cursor_data=cursor_data,
    )

    rows, has_more = repository.list_public_opportunities(db, query=feed_query, now=now)
    next_cursor = (
        _build_next_cursor(
            rows[-1], effective_sort=effective_sort, secret=settings.cursor_signing_secret
        )
        if has_more and rows
        else None
    )
    return OpportunityPageOut(
        items=[_to_card_out(opp, now=now) for opp in rows],
        next_cursor=next_cursor,
    )


def get_public_opportunity_detail(db: Session, *, opportunity_id: UUID) -> OpportunityDetailOut:
    """Return a single verified, non-scam reported, or expired (non-archived) opportunity."""
    opp = repository.get_public_opportunity_by_id(db, opportunity_id=opportunity_id)
    if opp is None:
        raise NotFoundError("Opportunity not found")
    return _to_detail_out(opp, now=utcnow())


def _resolve_skill_assignments(
    db: Session, *, skill_inputs: list[OpportunitySkillInput]
) -> list[tuple[UUID, bool]]:
    if not skill_inputs:
        return []
    deduped_map: dict[UUID, bool] = {}
    for item in skill_inputs:
        deduped_map[item.skill_id] = deduped_map.get(item.skill_id, False) or item.is_required

    resolve_skills(db, skill_ids=list(deduped_map.keys()), skill_names=[], max_skills=30)
    return list(deduped_map.items())


def create_opportunity_by_admin(
    db: Session,
    *,
    admin_user_id: UUID,
    payload: OpportunityCreateIn,
) -> tuple[AdminOpportunityOut, dict[str, Any]]:
    """Create a manual opportunity in pending_verification and record verification history."""
    validate_active_category_ids(db, category_ids=[payload.category_id])
    skill_assignments = _resolve_skill_assignments(db, skill_inputs=payload.skills)

    source_url = payload.source_url or payload.application_url
    org_norm = normalize_organization(payload.organization)
    canon_url = canonicalize_url(payload.application_url)
    c_hash = compute_content_hash(
        title=payload.title,
        organization_normalized=org_norm,
        canonical_url=canon_url,
    )

    opp = Opportunity(
        category_id=payload.category_id,
        title=payload.title,
        organization=payload.organization,
        organization_normalized=org_norm,
        description=payload.description,
        summary=payload.summary,
        eligibility_text=payload.eligibility_text,
        eligibility=dict(payload.eligibility),
        opens_at=payload.opens_at,
        deadline_at=payload.deadline_at,
        deadline_has_time=payload.deadline_has_time,
        is_rolling=payload.is_rolling,
        location=payload.location,
        work_mode=payload.work_mode,
        compensation_text=payload.compensation_text,
        attributes=dict(payload.attributes),
        application_url=payload.application_url,
        source_url=source_url,
        canonical_url=canon_url,
        content_hash=c_hash,
        verification_status="pending_verification",
        version=1,
        created_by=admin_user_id,
        updated_by=admin_user_id,
    )
    try:
        db.add(opp)
        db.flush()
        if skill_assignments:
            repository.replace_opportunity_skills(
                db, opportunity_id=opp.id, assignments=skill_assignments
            )
        repository.add_verification_entry(
            db,
            opportunity_id=opp.id,
            actor_user_id=admin_user_id,
            action="created",
            from_status=None,
            to_status="pending_verification",
            changes=None,
            reason=None,
        )
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "An active opportunity with this canonical URL already exists",
            code="conflict",
        ) from exc

    db.refresh(opp)
    loaded = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opp.id)
    assert loaded is not None
    out = _to_admin_out(loaded)
    return out, {"title": out.title, "verification_status": out.verification_status}


def _json_safe(value: Any) -> Any:
    if isinstance(value, (datetime, date, UUID)):
        return str(value)
    return value


def update_opportunity_by_admin(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityUpdateIn,
) -> tuple[AdminOpportunityOut, dict[str, Any]]:
    """Edit an opportunity with optimistic locking and verification diff logging."""
    opp = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opportunity_id)
    if opp is None:
        raise NotFoundError("Opportunity not found")
    if opp.archived_at is not None:
        raise ConflictError("Archived opportunities cannot be edited", code="conflict")
    if opp.version != payload.version:
        raise ConflictError(
            "Opportunity was modified by another admin",
            code="version_conflict",
            details={"current_version": opp.version},
        )

    fields_set = payload.model_fields_set
    if "category_id" in fields_set and payload.category_id is not None:
        validate_active_category_ids(db, category_ids=[payload.category_id])

    skill_assignments: list[tuple[UUID, bool]] | None = None
    if "skills" in fields_set:
        skill_assignments = _resolve_skill_assignments(db, skill_inputs=payload.skills or [])

    new_opens = payload.opens_at if "opens_at" in fields_set else opp.opens_at
    new_deadline = payload.deadline_at if "deadline_at" in fields_set else opp.deadline_at
    if new_opens is not None and new_deadline is not None and new_deadline < new_opens:
        raise AppError(
            "deadline_at must be greater than or equal to opens_at",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "deadline_at", "issue": "must be >= opens_at"}],
        )

    editable_fields = (
        "category_id",
        "title",
        "organization",
        "description",
        "summary",
        "eligibility_text",
        "eligibility",
        "opens_at",
        "deadline_at",
        "deadline_has_time",
        "is_rolling",
        "location",
        "work_mode",
        "compensation_text",
        "attributes",
        "application_url",
        "source_url",
    )

    changes: dict[str, dict[str, Any]] = {}
    for field_name in editable_fields:
        if field_name in fields_set:
            old_val = getattr(opp, field_name)
            new_val = getattr(payload, field_name)
            if old_val != new_val:
                changes[field_name] = {
                    "old": _json_safe(old_val),
                    "new": _json_safe(new_val),
                }
                setattr(opp, field_name, new_val)

    opp.organization_normalized = normalize_organization(opp.organization)
    opp.canonical_url = canonicalize_url(opp.application_url)
    opp.content_hash = compute_content_hash(
        title=opp.title,
        organization_normalized=opp.organization_normalized,
        canonical_url=opp.canonical_url,
    )

    if skill_assignments is not None:
        old_skills = sorted(
            [(link.skill_id, link.is_required) for link in opp.opportunity_skills],
            key=lambda x: str(x[0]),
        )
        new_skills = sorted(skill_assignments, key=lambda x: str(x[0]))
        if old_skills != new_skills:
            changes["skills"] = {
                "old": [{"skill_id": str(s), "is_required": req} for s, req in old_skills],
                "new": [{"skill_id": str(s), "is_required": req} for s, req in new_skills],
            }
            repository.replace_opportunity_skills(
                db, opportunity_id=opp.id, assignments=skill_assignments
            )

    if changes:
        opp.version = opp.version + 1
        opp.updated_by = admin_user_id
        opp.updated_at = utcnow()
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError(
                "An active opportunity with this canonical URL already exists",
                code="conflict",
            ) from exc

        repository.add_verification_entry(
            db,
            opportunity_id=opp.id,
            actor_user_id=admin_user_id,
            action="edited",
            from_status=opp.verification_status,
            to_status=opp.verification_status,
            changes=changes,
            reason=None,
        )

    db.refresh(opp)
    loaded = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opp.id)
    assert loaded is not None
    return _to_admin_out(loaded), changes


def approve_opportunity_by_admin(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityApproveIn,
) -> tuple[AdminOpportunityOut, dict[str, Any]]:
    """Approve and publish a pending or reported opportunity."""
    opp = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opportunity_id)
    if opp is None:
        raise NotFoundError("Opportunity not found")
    if opp.archived_at is not None:
        raise ConflictError("Archived opportunities cannot be approved", code="conflict")
    if opp.version != payload.version:
        raise ConflictError(
            "Opportunity was modified by another admin",
            code="version_conflict",
            details={"current_version": opp.version},
        )
    if opp.verification_status not in _VALID_APPROVE_SOURCES:
        raise ConflictError(
            f"Cannot approve an opportunity in '{opp.verification_status}' status",
            code="invalid_transition",
        )

    now = utcnow()
    if opp.deadline_at is not None and opp.deadline_at <= now:
        raise AppError(
            "Cannot approve an opportunity whose deadline has already passed",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "deadline_at", "issue": "must be in the future before approval"}],
        )

    from_status = opp.verification_status
    opp.verification_status = "verified"
    if opp.published_at is None:
        opp.published_at = now
    opp.last_checked_at = now
    opp.updated_by = admin_user_id
    opp.version = opp.version + 1
    opp.updated_at = now
    db.flush()

    repository.add_verification_entry(
        db,
        opportunity_id=opp.id,
        actor_user_id=admin_user_id,
        action="approved",
        from_status=from_status,
        to_status="verified",
        changes=None,
        reason=payload.note,
    )
    db.refresh(opp)
    loaded = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opp.id)
    assert loaded is not None
    out = _to_admin_out(loaded)
    return out, {"from_status": from_status, "to_status": "verified", "note": payload.note}


def reject_opportunity_by_admin(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityRejectIn,
) -> tuple[AdminOpportunityOut, dict[str, Any]]:
    """Reject a pending or reported opportunity with a required reason."""
    opp = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opportunity_id)
    if opp is None:
        raise NotFoundError("Opportunity not found")
    if opp.archived_at is not None:
        raise ConflictError("Archived opportunities cannot be rejected", code="conflict")
    if opp.version != payload.version:
        raise ConflictError(
            "Opportunity was modified by another admin",
            code="version_conflict",
            details={"current_version": opp.version},
        )
    if opp.verification_status not in _VALID_REJECT_SOURCES:
        raise ConflictError(
            f"Cannot reject an opportunity in '{opp.verification_status}' status",
            code="invalid_transition",
        )

    now = utcnow()
    from_status = opp.verification_status
    opp.verification_status = "rejected"
    opp.updated_by = admin_user_id
    opp.version = opp.version + 1
    opp.updated_at = now
    db.flush()

    repository.add_verification_entry(
        db,
        opportunity_id=opp.id,
        actor_user_id=admin_user_id,
        action="rejected",
        from_status=from_status,
        to_status="rejected",
        changes=None,
        reason=payload.reason,
    )
    db.refresh(opp)
    loaded = repository.get_opportunity_by_id_for_admin(db, opportunity_id=opp.id)
    assert loaded is not None
    out = _to_admin_out(loaded)
    return out, {"from_status": from_status, "to_status": "rejected", "reason": payload.reason}


def list_admin_opportunities(
    db: Session,
    *,
    status_filter: str | None = None,
    q: str | None = None,
    sort: Literal["confidence", "newest", "deadline"] = "newest",
    limit: int = 20,
    offset: int = 0,
) -> AdminOpportunityListOut:
    """List non-archived opportunities for administrative review/publishing."""
    cleaned_status = status_filter.strip() if status_filter and status_filter.strip() else None
    cleaned_q = " ".join(q.split()) if q and q.strip() else None
    items, total = repository.list_admin_opportunities(
        db,
        status_filter=cleaned_status,
        q=cleaned_q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return AdminOpportunityListOut(
        items=[_to_admin_out(opp) for opp in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_admin_opportunity_detail(db: Session, *, opportunity_id: UUID) -> AdminOpportunityDetailOut:
    """Return full opportunity fields plus verification history for admin views."""
    opp = repository.get_opportunity_by_id_for_admin(
        db, opportunity_id=opportunity_id, include_verifications=True
    )
    if opp is None:
        raise NotFoundError("Opportunity not found")
    base = _to_admin_out(opp)
    ordered_history = sorted(opp.verifications, key=lambda v: v.created_at, reverse=True)
    return AdminOpportunityDetailOut(
        **base.model_dump(),
        verifications=[OpportunityVerificationOut.model_validate(v) for v in ordered_history],
    )
