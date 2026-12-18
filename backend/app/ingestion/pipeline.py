"""End-to-end ingestion pipeline: fetch, parse, extract, validate, dedupe, score, stage."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from threading import Lock
from typing import Any
from uuid import UUID, uuid4

from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, NotFoundError, RateLimitedError
from app.core.rate_limit import enforce_rate_limit
from app.core.time import utcnow
from app.ingestion.confidence import score_extracted_candidate
from app.ingestion.connectors.api import JsonApiConnector, build_paginated_url
from app.ingestion.connectors.base import ConnectorConfigError, RawEntry, get_connector
from app.ingestion.deduplicator import detect_duplicate_opportunity
from app.ingestion.extractor import ExtractedOpportunity, extract_opportunity_fields
from app.ingestion.fetcher import (
    FetchResult,
    FetchRobotsBlockedError,
    IngestionFetchError,
    SafeFetcher,
)
from app.ingestion.normalizer import (
    canonicalize_url,
    clean_plain_text,
    normalize_organization,
)
from app.ingestion.validator import validate_candidate
from app.modules.catalog.models import Category, Skill
from app.modules.matching import service as matching_service
from app.modules.opportunities.models import (
    Opportunity,
    OpportunitySkill,
    OpportunitySubmission,
    OpportunityVerification,
)
from app.modules.opportunities.service import compute_content_hash
from app.modules.reminders import service as reminders_service
from app.modules.sources.models import (
    ExtractionJob,
    OpportunityRawItem,
    OpportunitySource,
    OpportunitySourceRun,
)

logger = logging.getLogger(__name__)

_LOCAL_LOCKS_GUARD = Lock()
_LOCAL_SOURCE_LOCKS: dict[UUID, Lock] = {}
_AUTO_DISABLE_FAILURE_THRESHOLD = 5

_RELEASE_SOURCE_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

_EXTEND_SOURCE_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
return 0
"""


def _source_lock_ttl_seconds(settings: Settings) -> int:
    """Derive source ingestion lock TTL from configured Celery hard limit plus margin."""
    return max(60, int(settings.celery_task_time_limit_seconds) + 120)


@dataclass(slots=True)
class _SourceRunLockLease:
    """Token-owned distributed lock lease supporting safe conditional TTL extension."""

    redis_client: Redis | None
    lock_key: str
    lock_token: str
    ttl_seconds: int
    last_extended_at: float = field(default_factory=time.monotonic)

    def extend(self, *, force: bool = False) -> bool:
        """Refresh TTL if owned by this lease when at least 1/3 of TTL has elapsed."""
        if self.redis_client is None:
            return True
        now = time.monotonic()
        if not force and (now - self.last_extended_at) < max(1.0, self.ttl_seconds / 3.0):
            return False
        try:
            extended = bool(
                self.redis_client.eval(
                    _EXTEND_SOURCE_LOCK_LUA,
                    1,
                    self.lock_key,
                    self.lock_token,
                    str(self.ttl_seconds),
                )
            )
            if extended:
                self.last_extended_at = now
            return extended
        except Exception:
            logger.warning(
                "Failed extending Redis lock TTL for key %s",
                self.lock_key,
                exc_info=True,
            )
            return False


@dataclass(frozen=True, slots=True)
class PipelineStageOutcome:
    """In-memory per-item result produced during ingestion."""

    raw_entry: RawEntry
    extracted: ExtractedOpportunity
    validation_errors: list[str]
    validation_warnings: list[str]
    confidence_score: Decimal
    confidence_reasons: list[dict[str, Any]]
    field_confidence: dict[str, float]
    duplicate_match_type: str
    duplicate_candidate_id: UUID | None
    exact_duplicate_id: UUID | None
    disposition: (
        str  # created_pending | staged_needs_org | duplicate_existing | rejected | unchanged
    )
    opportunity_id: UUID | None = None


@dataclass(slots=True)
class IngestionRunSummary:
    """Aggregate summary returned after running a configured source."""

    run: OpportunitySourceRun
    outcomes: list[PipelineStageOutcome] = field(default_factory=list)


@contextmanager
def _acquire_source_run_lock(settings: Settings, source_id: UUID) -> Iterator[_SourceRunLockLease]:
    """Acquire non-blocking distributed lock per source_id via Redis or local fallback."""
    redis_client: Redis | None = None
    lock_key = f"ingestion:source_lock:{source_id}"
    lock_token = str(uuid4())
    ttl_seconds = _source_lock_ttl_seconds(settings)
    acquired_redis = False

    try:
        redis_client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        acquired_redis = bool(redis_client.set(lock_key, lock_token, nx=True, ex=ttl_seconds))
    except Exception:
        logger.warning(
            "Redis unavailable for ingestion run lock; falling back to local process lock",
            extra={"source_id": str(source_id)},
            exc_info=True,
        )
        if redis_client is not None:
            redis_client.close()
            redis_client = None

    if redis_client is not None:
        if not acquired_redis:
            redis_client.close()
            raise ConflictError(
                "An ingestion run is already in progress for this source",
                code="run_in_progress",
            )
        lease = _SourceRunLockLease(
            redis_client=redis_client,
            lock_key=lock_key,
            lock_token=lock_token,
            ttl_seconds=ttl_seconds,
        )
        try:
            yield lease
        finally:
            try:
                redis_client.eval(_RELEASE_SOURCE_LOCK_LUA, 1, lock_key, lock_token)
            except Exception:
                logger.warning("Failed deleting Redis lock for source %s", source_id, exc_info=True)
            redis_client.close()
        return

    with _LOCAL_LOCKS_GUARD:
        local_lock = _LOCAL_SOURCE_LOCKS.setdefault(source_id, Lock())
    if not local_lock.acquire(blocking=False):
        raise ConflictError(
            "An ingestion run is already in progress for this source",
            code="run_in_progress",
        )
    try:
        yield _SourceRunLockLease(
            redis_client=None,
            lock_key=lock_key,
            lock_token=lock_token,
            ttl_seconds=ttl_seconds,
        )
    finally:
        local_lock.release()


def _raw_entry_content_hash(entry: RawEntry) -> str:
    payload = entry.raw_payload or json.dumps(
        {
            "source_url": entry.source_url,
            "title": entry.title,
            "organization": entry.organization,
            "deadline_raw": entry.deadline_raw,
            "application_url": entry.application_url,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def _resolve_skill_ids(db: Session, *, raw_skills: list[str]) -> list[UUID]:
    if not raw_skills:
        return []
    all_skills = db.scalars(select(Skill)).all()
    lookup: dict[str, UUID] = {}
    for skill in all_skills:
        lookup[skill.name.strip().lower()] = skill.id
        lookup[skill.slug.strip().lower()] = skill.id
        for alias in skill.aliases or []:
            cleaned_alias = alias.strip().lower()
            if cleaned_alias:
                lookup.setdefault(cleaned_alias, skill.id)

    matched: list[UUID] = []
    seen: set[UUID] = set()
    for raw in raw_skills:
        token = raw.strip().lower()
        skill_id = lookup.get(token)
        if skill_id is not None and skill_id not in seen:
            seen.add(skill_id)
            matched.append(skill_id)
    return matched


def _sync_same_source_opportunity(
    db: Session,
    *,
    opp: Opportunity,
    source: OpportunitySource,
    extracted: ExtractedOpportunity,
    opp_content_hash: str,
    confidence_score: Decimal,
    field_confidence: dict[str, float],
    now: datetime,
) -> bool:
    """Apply conservative updates to an existing opportunity owned by the same source."""
    opp.last_checked_at = now
    if opp.primary_source_id != source.id:
        return False
    if opp.archived_at is not None or opp.verification_status in {"rejected", "expired"}:
        return False

    changes: dict[str, Any] = {}
    edited_verifications = db.scalars(
        select(OpportunityVerification).where(
            OpportunityVerification.opportunity_id == opp.id,
            OpportunityVerification.actor_user_id.is_not(None),
            OpportunityVerification.action == "edited",
        )
    ).all()
    admin_edited_fields: set[str] = set()
    for ver in edited_verifications:
        if isinstance(ver.changes, dict):
            admin_edited_fields.update(str(k) for k in ver.changes.keys())

    def _maybe_set(attr: str, new_val: Any) -> None:
        if new_val is None:
            return
        old_val = getattr(opp, attr)
        if attr in admin_edited_fields and old_val not in (None, "", {}):
            # Preserve fields explicitly curated/corrected by an admin.
            return
        if attr in {"description", "eligibility_text"} and isinstance(old_val, str) and old_val:
            if isinstance(new_val, str) and len(new_val) < max(60, int(len(old_val) * 0.4)):
                return
        if old_val != new_val:
            changes[attr] = {
                "old": old_val.isoformat() if isinstance(old_val, datetime) else old_val,
                "new": new_val.isoformat() if isinstance(new_val, datetime) else new_val,
            }
            setattr(opp, attr, new_val)

    _maybe_set("title", extracted.title)
    if extracted.organization:
        prev_org = opp.organization
        _maybe_set("organization", extracted.organization)
        if opp.organization != prev_org:
            opp.organization_normalized = normalize_organization(opp.organization)
    _maybe_set("description", extracted.description)
    _maybe_set("summary", extracted.summary)
    _maybe_set("eligibility_text", extracted.eligibility_text)
    if extracted.eligibility:
        _maybe_set("eligibility", dict(extracted.eligibility))
    _maybe_set("location", extracted.location)
    _maybe_set("country", extracted.country)
    _maybe_set("geographic_scope", extracted.geographic_scope)
    _maybe_set("work_mode", extracted.work_mode)
    if (
        extracted.compensation_text
        and opp.compensation_text is None
        and "compensation_text" not in admin_edited_fields
    ):
        _maybe_set("compensation_text", extracted.compensation_text)

    deadline_admin_edited = "deadline_at" in admin_edited_fields
    deadline_changed = False
    if extracted.deadline_at is not None:
        if (opp.deadline_at is None or not deadline_admin_edited) and (
            opp.deadline_at != extracted.deadline_at
            or opp.deadline_has_time != extracted.deadline_has_time
        ):
            changes["deadline_at"] = {
                "old": opp.deadline_at.isoformat() if opp.deadline_at else None,
                "new": extracted.deadline_at.isoformat(),
            }
            opp.deadline_at = extracted.deadline_at
            opp.deadline_has_time = extracted.deadline_has_time
            opp.is_rolling = False
            deadline_changed = True
    elif (
        extracted.is_rolling
        and opp.deadline_at is None
        and not opp.is_rolling
        and not deadline_admin_edited
    ):
        changes["is_rolling"] = {"old": False, "new": True}
        opp.is_rolling = True
        deadline_changed = True

    skill_ids = _resolve_skill_ids(db, raw_skills=extracted.skills_raw)
    existing_skill_ids = set(
        db.scalars(
            select(OpportunitySkill.skill_id).where(OpportunitySkill.opportunity_id == opp.id)
        ).all()
    )
    added_skills = [sid for sid in skill_ids if sid not in existing_skill_ids]
    for skill_id in added_skills:
        db.add(
            OpportunitySkill(
                opportunity_id=opp.id,
                skill_id=skill_id,
                is_required=False,
            )
        )

    if not changes and not added_skills:
        return False

    opp.content_hash = opp_content_hash
    opp.confidence_score = confidence_score
    opp.field_confidence = field_confidence
    opp.version += 1
    opp.updated_at = now
    db.add(
        OpportunityVerification(
            opportunity_id=opp.id,
            actor_user_id=None,
            action="edited",
            from_status=opp.verification_status,
            to_status=opp.verification_status,
            changes=changes or {"skills_added": len(added_skills)},
            reason=f"Automatically updated from source '{source.name}'",
        )
    )
    db.flush()

    if deadline_changed:
        reminders_service.reconcile_reminders_for_opportunity(
            db,
            opportunity_id=opp.id,
            reason="Deadline updated from automated source synchronization",
            notify_deadline_change=True,
            now=now,
        )
    matching_service.refresh_matches_for_opportunity(db, opportunity_id=opp.id)
    return True


def _serialize_extracted_snapshot(
    extracted: ExtractedOpportunity,
    *,
    category_id: UUID | None,
    confidence_score: Decimal,
    field_confidence: dict[str, float],
    confidence_reasons: list[dict[str, Any]],
    duplicate_match_type: str,
    duplicate_candidate_id: UUID | None,
    duplicate_reason: str | None,
) -> dict[str, Any]:
    return {
        "title": extracted.title,
        "organization": extracted.organization,
        "category_slug": extracted.category_slug,
        "category_id": str(category_id) if category_id else None,
        "summary": extracted.summary,
        "description": extracted.description,
        "eligibility_text": extracted.eligibility_text,
        "eligibility": extracted.eligibility,
        "deadline_at": extracted.deadline_at.isoformat() if extracted.deadline_at else None,
        "deadline_has_time": extracted.deadline_has_time,
        "is_rolling": extracted.is_rolling,
        "deadline_ambiguous": extracted.deadline_ambiguous,
        "location": extracted.location,
        "country": extracted.country,
        "state": extracted.state,
        "city": extracted.city,
        "geographic_scope": extracted.geographic_scope,
        "is_india": extracted.is_india,
        "work_mode": extracted.work_mode,
        "compensation_text": extracted.compensation_text,
        "event_starts_at": extracted.event_starts_at_raw,
        "event_ends_at": extracted.event_ends_at_raw,
        "application_url": extracted.application_url,
        "source_url": extracted.source_url,
        "contact_info": extracted.contact_info,
        "skills_raw": extracted.skills_raw,
        "provenance": extracted.provenance,
        "confidence_score": str(confidence_score),
        "field_confidence": field_confidence,
        "confidence_reasons": confidence_reasons,
        "duplicate_match_type": duplicate_match_type,
        "duplicate_candidate_id": str(duplicate_candidate_id) if duplicate_candidate_id else None,
        "duplicate_reason": duplicate_reason,
    }


def _recompute_source_reliability(source: OpportunitySource, db: Session) -> None:
    """Compute a deterministic trailing-10 reliability score in [0.000, 1.000]."""
    recent_runs = db.scalars(
        select(OpportunitySourceRun)
        .where(
            OpportunitySourceRun.source_id == source.id,
            OpportunitySourceRun.status.notin_(("pending", "running")),
        )
        .order_by(OpportunitySourceRun.started_at.desc())
        .limit(10)
    ).all()
    if not recent_runs:
        source.reliability_score = None
        return
    success_weight = Decimal("0.000")
    for item in recent_runs:
        if item.status in {"completed", "success"}:
            success_weight += Decimal("1.000")
        elif item.status == "partial":
            success_weight += Decimal("0.500")
    source.reliability_score = (success_weight / Decimal(len(recent_runs))).quantize(
        Decimal("0.001")
    )


def _process_raw_entry(
    db: Session,
    *,
    source: OpportunitySource,
    run: OpportunitySourceRun,
    entry: RawEntry,
    categories_by_slug: dict[str, Category],
    default_category_slug: str | None,
    now: datetime,
) -> PipelineStageOutcome:
    raw_hash = _raw_entry_content_hash(entry)
    clean_source_url = clean_plain_text(entry.source_url, max_length=2048) or source.base_url

    existing_raw: OpportunityRawItem | None = None
    if entry.external_id:
        existing_raw = db.scalar(
            select(OpportunityRawItem).where(
                OpportunityRawItem.source_id == source.id,
                OpportunityRawItem.external_id == entry.external_id,
            )
        )
    else:
        existing_raw = db.scalar(
            select(OpportunityRawItem).where(
                OpportunityRawItem.source_id == source.id,
                OpportunityRawItem.external_id.is_(None),
                OpportunityRawItem.content_hash == raw_hash,
            )
        )

    extracted = extract_opportunity_fields(
        entry,
        default_category_slug=default_category_slug,
        source_name=source.name,
    )
    validation = validate_candidate(
        title=extracted.title,
        organization=extracted.organization,
        category_slug=extracted.category_slug,
        valid_category_slugs=set(categories_by_slug.keys()),
        source_url=extracted.source_url,
        application_url=extracted.application_url,
        description=extracted.description,
        deadline_at=extracted.deadline_at,
        deadline_ambiguous=extracted.deadline_ambiguous,
        extraction_warnings=extracted.extraction_warnings,
        now=now,
    )
    confidence = score_extracted_candidate(
        title=extracted.title,
        organization=extracted.organization,
        description=extracted.description,
        application_url=extracted.application_url or extracted.source_url,
        deadline_present=extracted.deadline_at is not None,
        deadline_ambiguous=extracted.deadline_ambiguous,
        is_rolling=extracted.is_rolling,
        eligibility=extracted.eligibility,
        eligibility_text=extracted.eligibility_text,
        source_reliability=source.reliability_score,
        validation=validation,
    )

    if existing_raw is not None and existing_raw.content_hash == raw_hash:
        if existing_raw.opportunity_id is not None:
            unchanged_opp = db.get(Opportunity, existing_raw.opportunity_id)
            if unchanged_opp is not None:
                unchanged_opp.last_checked_at = now
                db.flush()
        run.duplicates_detected += 1
        return PipelineStageOutcome(
            raw_entry=entry,
            extracted=extracted,
            validation_errors=validation.errors,
            validation_warnings=validation.warnings,
            confidence_score=confidence.score,
            confidence_reasons=confidence.reasons,
            field_confidence=confidence.field_confidence,
            duplicate_match_type="raw_unchanged",
            duplicate_candidate_id=existing_raw.opportunity_id,
            exact_duplicate_id=existing_raw.opportunity_id,
            disposition="unchanged",
        )

    if existing_raw is None:
        raw_item = OpportunityRawItem(
            source_id=source.id,
            external_id=entry.external_id,
            source_url=clean_source_url,
            fetched_at=now,
            content_type=entry.content_type,
            raw_payload=entry.raw_payload,
            content_hash=raw_hash,
        )
        db.add(raw_item)
        db.flush()
    else:
        raw_item = existing_raw
        raw_item.source_url = clean_source_url
        raw_item.fetched_at = now
        raw_item.content_type = entry.content_type
        raw_item.raw_payload = entry.raw_payload
        raw_item.content_hash = raw_hash
        run.items_changed += 1
        db.flush()

    idempotency_key = f"{raw_item.id}:{raw_hash}:v1"
    existing_job = db.scalar(
        select(ExtractionJob).where(ExtractionJob.idempotency_key == idempotency_key)
    )
    if existing_job is not None:
        run.duplicates_detected += 1
        return PipelineStageOutcome(
            raw_entry=entry,
            extracted=extracted,
            validation_errors=validation.errors,
            validation_warnings=validation.warnings,
            confidence_score=confidence.score,
            confidence_reasons=confidence.reasons,
            field_confidence=confidence.field_confidence,
            duplicate_match_type="job_idempotent",
            duplicate_candidate_id=raw_item.opportunity_id,
            exact_duplicate_id=raw_item.opportunity_id,
            disposition="unchanged",
            opportunity_id=raw_item.opportunity_id,
        )

    category_obj = (
        categories_by_slug.get(extracted.category_slug) if extracted.category_slug else None
    )

    if not validation.is_valid:
        job = ExtractionJob(
            raw_item_id=raw_item.id,
            status="failed",
            stage="validate",
            extracted=_serialize_extracted_snapshot(
                extracted,
                category_id=category_obj.id if category_obj else None,
                confidence_score=confidence.score,
                field_confidence=confidence.field_confidence,
                confidence_reasons=confidence.reasons,
                duplicate_match_type="none",
                duplicate_candidate_id=None,
                duplicate_reason=None,
            ),
            errors=validation.errors,
            attempts=1,
            started_at=now,
            finished_at=utcnow(),
            idempotency_key=idempotency_key,
        )
        db.add(job)
        db.flush()
        run.items_rejected += 1
        return PipelineStageOutcome(
            raw_entry=entry,
            extracted=extracted,
            validation_errors=validation.errors,
            validation_warnings=validation.warnings,
            confidence_score=confidence.score,
            confidence_reasons=confidence.reasons,
            field_confidence=confidence.field_confidence,
            duplicate_match_type="none",
            duplicate_candidate_id=None,
            exact_duplicate_id=None,
            disposition="rejected",
        )

    assert extracted.title is not None
    assert category_obj is not None
    app_url = extracted.application_url or clean_source_url
    canon_url = canonicalize_url(app_url)
    org_norm = normalize_organization(extracted.organization) if extracted.organization else ""
    opp_content_hash = compute_content_hash(
        title=extracted.title,
        organization_normalized=org_norm,
        canonical_url=canon_url,
    )

    dup = detect_duplicate_opportunity(
        db,
        title=extracted.title,
        organization_normalized=org_norm or None,
        canonical_url=canon_url,
        source_url=clean_source_url,
        content_hash=opp_content_hash,
        deadline_at=extracted.deadline_at,
        location=extracted.location,
        country=extracted.country,
        category_slug=extracted.category_slug,
    )

    snapshot = _serialize_extracted_snapshot(
        extracted,
        category_id=category_obj.id,
        confidence_score=confidence.score,
        field_confidence=confidence.field_confidence,
        confidence_reasons=confidence.reasons,
        duplicate_match_type=dup.match_type,
        duplicate_candidate_id=dup.candidate_opportunity_id,
        duplicate_reason=dup.reason,
    )

    if dup.exact_opportunity_id is not None:
        raw_item.opportunity_id = dup.exact_opportunity_id
        existing_opp = db.get(Opportunity, dup.exact_opportunity_id)
        updated = False
        if existing_opp is not None:
            updated = _sync_same_source_opportunity(
                db,
                opp=existing_opp,
                source=source,
                extracted=extracted,
                opp_content_hash=opp_content_hash,
                confidence_score=confidence.score,
                field_confidence=confidence.field_confidence,
                now=now,
            )

        job = ExtractionJob(
            raw_item_id=raw_item.id,
            status="succeeded",
            stage="dedupe",
            extracted=snapshot,
            errors=None,
            attempts=1,
            started_at=now,
            finished_at=utcnow(),
            idempotency_key=idempotency_key,
        )
        db.add(job)
        db.flush()
        if updated:
            if existing_raw is None:
                run.items_changed += 1
        else:
            run.duplicates_detected += 1
        return PipelineStageOutcome(
            raw_entry=entry,
            extracted=extracted,
            validation_errors=validation.errors,
            validation_warnings=validation.warnings,
            confidence_score=confidence.score,
            confidence_reasons=confidence.reasons,
            field_confidence=confidence.field_confidence,
            duplicate_match_type=dup.match_type,
            duplicate_candidate_id=dup.candidate_opportunity_id,
            exact_duplicate_id=dup.exact_opportunity_id,
            disposition="updated_existing" if updated else "duplicate_existing",
            opportunity_id=dup.exact_opportunity_id,
        )

    job = ExtractionJob(
        raw_item_id=raw_item.id,
        status="needs_review",
        stage="score",
        extracted=snapshot,
        errors=None,
        attempts=1,
        started_at=now,
        finished_at=utcnow(),
        idempotency_key=idempotency_key,
    )
    db.add(job)
    db.flush()

    created_opp_id: UUID | None = None
    disposition = "staged_needs_org"
    all_warnings = list(validation.warnings)
    if dup.reason:
        all_warnings.append(dup.reason)

    if extracted.organization:
        opp = Opportunity(
            category_id=category_obj.id,
            title=extracted.title,
            organization=extracted.organization,
            organization_normalized=org_norm,
            description=extracted.description,
            summary=extracted.summary,
            eligibility_text=extracted.eligibility_text,
            eligibility=dict(extracted.eligibility),
            deadline_at=extracted.deadline_at,
            deadline_has_time=extracted.deadline_has_time,
            is_rolling=extracted.is_rolling,
            location=extracted.location,
            country=extracted.country,
            geographic_scope=extracted.geographic_scope,
            work_mode=extracted.work_mode,
            compensation_text=extracted.compensation_text,
            attributes={
                "provenance": extracted.provenance,
                **(
                    {
                        "geography": {
                            "country": extracted.country,
                            "state": extracted.state,
                            "city": extracted.city,
                            "geographic_scope": extracted.geographic_scope,
                            "is_india": extracted.is_india,
                        }
                    }
                    if any(
                        (
                            extracted.country,
                            extracted.state,
                            extracted.city,
                            extracted.geographic_scope,
                        )
                    )
                    else {}
                ),
                **(
                    {
                        "event_schedule": {
                            "starts_at": extracted.event_starts_at_raw,
                            "ends_at": extracted.event_ends_at_raw,
                        }
                    }
                    if (extracted.event_starts_at_raw or extracted.event_ends_at_raw)
                    else {}
                ),
                **({"contact_info": extracted.contact_info} if extracted.contact_info else {}),
                **(
                    {"source_published_at": extracted.provenance["published_at_raw"]}
                    if extracted.provenance.get("published_at_raw")
                    else {}
                ),
            },
            application_url=app_url,
            source_url=clean_source_url,
            canonical_url=canon_url,
            primary_source_id=source.id,
            content_hash=opp_content_hash,
            verification_status="pending_verification",
            confidence_score=confidence.score,
            field_confidence=confidence.field_confidence,
            discovered_at=now,
            last_checked_at=now,
            version=1,
        )
        try:
            with db.begin_nested():
                db.add(opp)
                db.flush()
                skill_ids = _resolve_skill_ids(db, raw_skills=extracted.skills_raw)
                for skill_id in skill_ids:
                    db.add(
                        OpportunitySkill(
                            opportunity_id=opp.id,
                            skill_id=skill_id,
                            is_required=False,
                        )
                    )
                db.add(
                    OpportunityVerification(
                        opportunity_id=opp.id,
                        actor_user_id=None,
                        action="created",
                        from_status=None,
                        to_status="pending_verification",
                        changes=None,
                        reason=f"Automatically ingested from source '{source.name}'",
                    )
                )
                db.flush()
            created_opp_id = opp.id
            raw_item.opportunity_id = opp.id
            disposition = "created_pending"
        except IntegrityError:
            # Canonical URL race safeguard: fall back to duplicate warning cleanly.
            all_warnings.append("Canonical URL matched an active opportunity during staging")

    submission = OpportunitySubmission(
        submitted_by=None,
        source_id=source.id,
        source_run_id=run.id,
        raw_item_id=raw_item.id,
        extraction_job_id=job.id,
        duplicate_candidate_id=dup.candidate_opportunity_id,
        submission_kind="automated",
        url=app_url,
        title=extracted.title,
        notes=dup.reason,
        status="pending",
        confidence_score=confidence.score,
        confidence_reasons=confidence.reasons,
        validation_warnings=all_warnings,
        validation_errors=validation.errors,
        opportunity_id=created_opp_id,
    )
    db.add(submission)
    db.flush()
    run.items_new += 1

    return PipelineStageOutcome(
        raw_entry=entry,
        extracted=extracted,
        validation_errors=validation.errors,
        validation_warnings=all_warnings,
        confidence_score=confidence.score,
        confidence_reasons=confidence.reasons,
        field_confidence=confidence.field_confidence,
        duplicate_match_type=dup.match_type,
        duplicate_candidate_id=dup.candidate_opportunity_id,
        exact_duplicate_id=None,
        disposition=disposition,
        opportunity_id=created_opp_id,
    )


def _reconcile_removed_source_opportunities(
    db: Session,
    *,
    source: OpportunitySource,
    seen_external_ids: set[str],
    now: datetime,
) -> list[UUID]:
    """Mark opportunities closed/expired when absent from a clean non-truncated HTTP 200 snapshot.

    Never deletes historical opportunities, applications, bookmarks, or verification logs.
    """
    stmt = (
        select(Opportunity)
        .join(OpportunityRawItem, OpportunityRawItem.opportunity_id == Opportunity.id)
        .where(
            OpportunityRawItem.source_id == source.id,
            OpportunityRawItem.external_id.is_not(None),
            Opportunity.primary_source_id == source.id,
            Opportunity.archived_at.is_(None),
            Opportunity.verification_status.in_(("verified", "reported", "pending_verification")),
        )
    )
    if seen_external_ids:
        stmt = stmt.where(OpportunityRawItem.external_id.notin_(seen_external_ids))

    missing_opps = list(db.scalars(stmt.distinct()).all())
    retired_ids: list[UUID] = []
    for opp in missing_opps:
        prev_status = opp.verification_status
        prev_link_status = opp.link_status
        opp.verification_status = "expired"
        opp.link_status = "broken"
        opp.last_checked_at = now
        opp.version += 1
        opp.updated_at = now
        db.add(
            OpportunityVerification(
                opportunity_id=opp.id,
                actor_user_id=None,
                action="expired",
                from_status=prev_status,
                to_status="expired",
                changes={"link_status": {"old": prev_link_status, "new": "broken"}},
                reason=f"Listing no longer present on source '{source.name}'",
            )
        )
        pending_subs = db.scalars(
            select(OpportunitySubmission).where(
                OpportunitySubmission.opportunity_id == opp.id,
                OpportunitySubmission.source_id == source.id,
                OpportunitySubmission.status == "pending",
            )
        ).all()
        for sub in pending_subs:
            sub.status = "rejected"
            sub.reviewed_at = now
            sub.notes = "Automatically closed: listing removed from upstream source feed"
            sub.updated_at = now
        db.flush()
        if prev_status in {"verified", "reported"}:
            reminders_service.cancel_reminders_for_opportunity(
                db,
                opportunity_id=opp.id,
                reason="Listing removed from upstream source feed",
                now=now,
            )
            matching_service.refresh_matches_for_opportunity(db, opportunity_id=opp.id)
        retired_ids.append(opp.id)
    return retired_ids


def run_source_ingestion(
    db: Session,
    *,
    source_id: UUID,
    fetcher: SafeFetcher | None = None,
    settings: Settings | None = None,
) -> IngestionRunSummary:
    """Execute one bounded, lock-protected ingestion run for an enabled source."""
    resolved_settings = settings or get_settings()
    source = db.scalar(select(OpportunitySource).where(OpportunitySource.id == source_id))
    if source is None:
        raise NotFoundError("Opportunity source not found", code="source_not_found")
    if not source.enabled:
        raise ConflictError(
            "Disabled sources cannot be fetched. Review terms and enable the source first.",
            code="source_disabled",
        )
    if source.source_type not in {"rss", "api", "html"}:
        raise AppError(
            f"Source type '{source.source_type}' does not support automated fetching",
            code="unsupported_source_type",
            status_code=422,
        )

    connector = get_connector(source.connector_key)
    try:
        connector.validate_config(source.config)
    except ConnectorConfigError as exc:
        raise AppError(str(exc), code="invalid_source_config", status_code=422) from exc

    active_fetcher = fetcher or SafeFetcher(
        connect_timeout=resolved_settings.ingestion_connect_timeout_seconds,
        read_timeout=resolved_settings.ingestion_read_timeout_seconds,
        max_response_bytes=resolved_settings.ingestion_max_response_bytes,
        max_redirects=resolved_settings.ingestion_max_redirects,
        user_agent=resolved_settings.ingestion_user_agent,
        allowed_domains=resolved_settings.ingestion_allowed_domain_list or None,
    )

    with _acquire_source_run_lock(resolved_settings, source.id) as lock_lease:
        now = utcnow()
        run = OpportunitySourceRun(
            source_id=source.id,
            started_at=now,
            status="running",
            items_found=0,
            items_parsed=0,
            items_new=0,
            items_changed=0,
            items_rejected=0,
            duplicates_detected=0,
            retry_count=0,
        )
        try:
            db.add(run)
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError(
                "An active ingestion run is already recorded for this source",
                code="run_in_progress",
            ) from exc

        categories = db.scalars(select(Category).where(Category.is_active.is_(True))).all()
        categories_by_slug = {c.slug: c for c in categories}
        categories_by_id = {c.id: c for c in categories}
        default_category_slug = (
            categories_by_id[source.default_category_id].slug
            if source.default_category_id in categories_by_id
            else None
        )

        outcomes: list[PipelineStageOutcome] = []
        run_errors: list[dict[str, Any]] = []
        source.last_attempted_at = now

        try:
            max_items_cfg = int(
                (source.config or {}).get("max_items")
                or (100 if source.source_type == "api" else 50)
            )
            pagination_cfg = (
                (source.config or {}).get("pagination")
                if isinstance((source.config or {}).get("pagination"), dict)
                else None
            )
            use_pagination = (
                pagination_cfg is not None
                and isinstance(connector, JsonApiConnector)
                and int(pagination_cfg.get("max_pages", 1)) > 1
            )

            entries: list[RawEntry] = []
            pagination_truncated = False

            if not use_pagination:
                enforce_rate_limit(
                    resolved_settings,
                    scope="ingestion_source_fetch",
                    subject_id=str(source.id),
                    max_requests=source.rate_limit_per_minute,
                    window_seconds=60,
                    message=f"Source '{source.name}' exceeded its per-minute fetch rate limit.",
                )
                fetch_result: FetchResult = active_fetcher.fetch(
                    source.base_url,
                    respect_robots=True,
                    etag=source.etag,
                    last_modified=source.last_modified,
                )
                run.http_status = fetch_result.status_code
                run.retry_count = fetch_result.retry_count
                source.robots_checked_at = utcnow()

                if fetch_result.not_modified:
                    run.status = "completed"
                    run.finished_at = utcnow()
                    source.last_success_at = run.finished_at
                    source.consecutive_failures = 0
                    db.flush()
                    _recompute_source_reliability(source, db)
                    db.commit()
                    db.refresh(run)
                    return IngestionRunSummary(run=run, outcomes=outcomes)

                if fetch_result.etag:
                    source.etag = fetch_result.etag
                if fetch_result.last_modified:
                    source.last_modified = fetch_result.last_modified

                entries = connector.parse(
                    body_text=fetch_result.body_text,
                    base_url=fetch_result.final_url,
                    config=source.config,
                )
            else:
                assert pagination_cfg is not None
                assert isinstance(connector, JsonApiConnector)
                page_param = str(pagination_cfg.get("param", "page"))
                start_page = int(pagination_cfg.get("start", 1))
                max_pages = int(pagination_cfg.get("max_pages", 1))
                per_page_param = (
                    str(pagination_cfg["per_page_param"])
                    if pagination_cfg.get("per_page_param")
                    else None
                )
                per_page_val = (
                    int(pagination_cfg["per_page"])
                    if pagination_cfg.get("per_page") is not None
                    else None
                )
                seen_page_ext_ids: set[str] = set()
                for page_offset in range(max_pages):
                    lock_lease.extend()
                    if len(entries) >= max_items_cfg:
                        pagination_truncated = True
                        break
                    page_num = start_page + page_offset
                    if page_offset > 0 and source.rate_limit_per_minute < 30:
                        time.sleep(
                            min(1.5, max(0.25, 60.0 / max(1, source.rate_limit_per_minute) / 4.0))
                        )
                    page_url = build_paginated_url(
                        source.base_url,
                        param=page_param,
                        page=page_num,
                        per_page_param=per_page_param,
                        per_page=per_page_val,
                    )
                    try:
                        enforce_rate_limit(
                            resolved_settings,
                            scope="ingestion_source_fetch",
                            subject_id=str(source.id),
                            max_requests=source.rate_limit_per_minute,
                            window_seconds=60,
                            message=(
                                f"Source '{source.name}' exceeded its per-minute fetch rate limit."
                            ),
                        )
                        page_res = active_fetcher.fetch(
                            page_url,
                            respect_robots=True,
                        )
                    except (IngestionFetchError, RateLimitedError) as page_exc:
                        if page_offset == 0:
                            raise
                        pagination_truncated = True
                        run_errors.append(
                            {
                                "stage": "fetch_page",
                                "page": page_num,
                                "url": page_url,
                                "error": str(page_exc),
                            }
                        )
                        break

                    if page_offset == 0:
                        run.http_status = page_res.status_code
                        source.robots_checked_at = utcnow()
                    run.retry_count += page_res.retry_count

                    raw_count = connector.inspect_raw_items_count(
                        body_text=page_res.body_text, config=source.config
                    )
                    page_entries = connector.parse(
                        body_text=page_res.body_text,
                        base_url=page_res.final_url,
                        config=source.config,
                    )
                    for item in page_entries:
                        if len(entries) >= max_items_cfg:
                            pagination_truncated = True
                            break
                        if item.external_id:
                            if item.external_id in seen_page_ext_ids:
                                continue
                            seen_page_ext_ids.add(item.external_id)
                        entries.append(item)

                    if raw_count == 0 or (per_page_val is not None and raw_count < per_page_val):
                        break
                    if page_offset == max_pages - 1 and raw_count > 0:
                        pagination_truncated = True

            run.items_found = len(entries)

            for idx, entry in enumerate(entries):
                lock_lease.extend()
                try:
                    outcome = _process_raw_entry(
                        db,
                        source=source,
                        run=run,
                        entry=entry,
                        categories_by_slug=categories_by_slug,
                        default_category_slug=default_category_slug,
                        now=now,
                    )
                    run.items_parsed += 1
                    outcomes.append(outcome)
                except Exception as item_exc:
                    logger.exception(
                        "Error processing ingested entry %s for source %s", idx, source.id
                    )
                    run.items_rejected += 1
                    run_errors.append(
                        {
                            "stage": "process_entry",
                            "index": idx,
                            "source_url": entry.source_url,
                            "error": str(item_exc),
                        }
                    )

            retired_ids: list[UUID] = []
            seen_ext_ids = {e.external_id for e in entries if e.external_id}
            is_partial_cfg = bool((source.config or {}).get("partial_snapshot"))
            if (
                not run_errors
                and not pagination_truncated
                and not is_partial_cfg
                and len(entries) < max_items_cfg
                and bool(seen_ext_ids)
            ):
                retired_ids = _reconcile_removed_source_opportunities(
                    db,
                    source=source,
                    seen_external_ids=seen_ext_ids,
                    now=now,
                )

            affected_audit_ids = [
                outcome.opportunity_id
                for outcome in outcomes
                if outcome.opportunity_id is not None
                and outcome.disposition in {"created_pending", "updated_existing"}
            ]
            candidate_opp_ids = {
                outcome.opportunity_id for outcome in outcomes if outcome.opportunity_id is not None
            }
            if candidate_opp_ids:
                from app.modules.audit.models import OpportunityAudit

                audited_ids = set(
                    db.scalars(
                        select(OpportunityAudit.opportunity_id).where(
                            OpportunityAudit.opportunity_id.in_(candidate_opp_ids)
                        )
                    ).all()
                )
                for oid in candidate_opp_ids - audited_ids:
                    affected_audit_ids.append(oid)
            affected_audit_ids.extend(retired_ids)
            if affected_audit_ids:
                from app.modules.audit.service import refresh_opportunities_audit_in_tx

                refresh_opportunities_audit_in_tx(db, opportunity_ids=affected_audit_ids)

            run.errors = run_errors or None
            if run_errors and run.items_parsed > 0:
                run.status = "partial"
            else:
                run.status = "completed"
            run.finished_at = utcnow()
            source.last_success_at = run.finished_at
            source.consecutive_failures = 0
            db.flush()
            _recompute_source_reliability(source, db)
            db.commit()
            db.refresh(run)
            return IngestionRunSummary(run=run, outcomes=outcomes)

        except RateLimitedError as rl_exc:
            finish_ts = utcnow()
            run.status = "rate_limited"
            run.http_status = 429
            run.error_message = rl_exc.message
            run.errors = [{"stage": "rate_limit", "error": rl_exc.message}]
            run.finished_at = finish_ts
            db.flush()
            _recompute_source_reliability(source, db)
            db.commit()
            db.refresh(run)
            return IngestionRunSummary(run=run, outcomes=outcomes)

        except IngestionFetchError as fetch_exc:
            finish_ts = utcnow()
            run.http_status = fetch_exc.http_status
            run.error_message = str(fetch_exc)
            run.errors = [{"stage": "fetch", "error": str(fetch_exc)}]
            run.finished_at = finish_ts
            if isinstance(fetch_exc, FetchRobotsBlockedError):
                run.status = "skipped_robots"
            elif fetch_exc.http_status == 429:
                run.status = "rate_limited"
            else:
                run.status = "failed"
            source.last_failure_at = finish_ts
            source.consecutive_failures += 1
            if source.consecutive_failures >= _AUTO_DISABLE_FAILURE_THRESHOLD:
                source.enabled = False
            db.flush()
            _recompute_source_reliability(source, db)
            db.commit()
            db.refresh(run)
            return IngestionRunSummary(run=run, outcomes=outcomes)

        except Exception as exc:
            logger.exception("Ingestion run crashed for source %s", source.id)
            finish_ts = utcnow()
            run.status = "failed"
            run.error_message = str(exc)
            run.errors = [{"stage": "pipeline", "error": str(exc)}]
            run.finished_at = finish_ts
            source.last_failure_at = finish_ts
            source.consecutive_failures += 1
            if source.consecutive_failures >= _AUTO_DISABLE_FAILURE_THRESHOLD:
                source.enabled = False
            db.flush()
            _recompute_source_reliability(source, db)
            db.commit()
            db.refresh(run)
            return IngestionRunSummary(run=run, outcomes=outcomes)
