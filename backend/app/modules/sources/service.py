"""Business logic for source management, bounded ingestion runs, and admin submission review."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.time import utcnow
from app.ingestion.connectors.base import ConnectorConfigError, get_connector
from app.ingestion.fetcher import (
    DnsResolverFn,
    SafeFetcher,
    SSRFBlockedError,
    default_dns_resolver,
    validate_public_http_url,
)
from app.ingestion.normalizer import merge_sanitized_config, sanitize_source_config
from app.ingestion.pipeline import run_source_ingestion
from app.modules.admin.repository import create_audit_log
from app.modules.catalog.service import validate_active_category_ids
from app.modules.matching import service as matching_service
from app.modules.opportunities import repository as opp_repository
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.opportunities.schemas import (
    AdminOpportunityOut,
    OpportunityApproveIn,
    OpportunityRejectIn,
)
from app.modules.reminders import service as reminders_service
from app.modules.sources import repository
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.sources.schemas import (
    ExtractionJobSummaryOut,
    RawItemSummaryOut,
    SourceCreateIn,
    SourceDetailOut,
    SourceListOut,
    SourceOut,
    SourceRunListOut,
    SourceRunOut,
    SourceUpdateIn,
    SubmissionApproveIn,
    SubmissionDetailOut,
    SubmissionListOut,
    SubmissionMarkDuplicateIn,
    SubmissionOut,
    SubmissionRejectIn,
    SubmissionStatusLiteral,
    SubmissionSummaryOut,
)


def _validate_source_base_url(
    url: str,
    *,
    settings: Settings,
    dns_resolver: DnsResolverFn,
) -> str:
    try:
        validated, _host, _port, _ips = validate_public_http_url(
            url,
            allowed_domains=settings.ingestion_allowed_domain_list or None,
            resolver=dns_resolver,
        )
        return validated
    except SSRFBlockedError as exc:
        raise AppError(
            str(exc),
            code="ssrf_blocked",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "base_url", "issue": str(exc)}],
        ) from exc


def _to_run_out(run: OpportunitySourceRun) -> SourceRunOut:
    return SourceRunOut(
        id=run.id,
        source_id=run.source_id,
        started_at=run.started_at,
        finished_at=run.finished_at,
        status=run.status,
        items_found=run.items_found,
        items_parsed=run.items_parsed,
        items_new=run.items_new,
        items_changed=run.items_changed,
        items_rejected=run.items_rejected,
        duplicates_detected=run.duplicates_detected,
        retry_count=run.retry_count,
        http_status=run.http_status,
        error_message=run.error_message,
        errors=run.errors,
        created_at=run.created_at,
    )


def _to_source_out(
    source: OpportunitySource,
    *,
    latest_run: OpportunitySourceRun | None = None,
) -> SourceOut:
    return SourceOut(
        id=source.id,
        name=source.name,
        base_url=source.base_url,
        source_type=source.source_type,
        connector_key=source.connector_key,
        config=sanitize_source_config(source.config),
        fetch_interval_minutes=source.fetch_interval_minutes,
        rate_limit_per_minute=source.rate_limit_per_minute,
        enabled=source.enabled,
        robots_checked_at=source.robots_checked_at,
        terms_reviewed_at=source.terms_reviewed_at,
        terms_notes=source.terms_notes,
        default_category_id=source.default_category_id,
        reliability_score=source.reliability_score,
        last_attempted_at=source.last_attempted_at,
        last_success_at=source.last_success_at,
        last_failure_at=source.last_failure_at,
        consecutive_failures=source.consecutive_failures,
        etag=source.etag,
        last_modified=source.last_modified,
        created_at=source.created_at,
        updated_at=source.updated_at,
        latest_run=_to_run_out(latest_run) if latest_run else None,
    )


def list_sources(
    db: Session,
    *,
    enabled: bool | None = None,
    source_type: str | None = None,
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> SourceListOut:
    """List configured ingestion sources with latest run summaries and secret redaction."""
    cleaned_q = " ".join(q.split()) if q and q.strip() else None
    rows, total = repository.list_sources(
        db,
        enabled=enabled,
        source_type=source_type,
        q=cleaned_q,
        limit=limit,
        offset=offset,
    )
    latest_runs = repository.get_latest_runs_for_sources(db, source_ids=[row.id for row in rows])
    return SourceListOut(
        items=[_to_source_out(row, latest_run=latest_runs.get(row.id)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_source_detail(db: Session, *, source_id: UUID) -> SourceDetailOut:
    """Return full source metadata (secrets redacted) and recent runs."""
    source = repository.get_source_by_id(db, source_id=source_id)
    if source is None:
        raise NotFoundError("Opportunity source not found", code="source_not_found")
    runs, _total = repository.list_source_runs(db, source_id=source.id, limit=10, offset=0)
    run_outs = [_to_run_out(r) for r in runs]
    base = _to_source_out(source, latest_run=runs[0] if runs else None)
    return SourceDetailOut(**base.model_dump(), recent_runs=run_outs)


def create_source(
    db: Session,
    *,
    admin_user_id: UUID,
    payload: SourceCreateIn,
    settings: Settings | None = None,
    dns_resolver: DnsResolverFn = default_dns_resolver,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SourceOut:
    """Create an RSS/API/HTML source after SSRF URL and connector config validation."""
    resolved_settings = settings or get_settings()
    validated_url = _validate_source_base_url(
        payload.base_url,
        settings=resolved_settings,
        dns_resolver=dns_resolver,
    )
    assert payload.connector_key is not None
    try:
        connector = get_connector(payload.connector_key)
        connector.validate_config(payload.config)
    except ConnectorConfigError as exc:
        raise AppError(
            str(exc),
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "config", "issue": str(exc)}],
        ) from exc

    if payload.default_category_id is not None:
        validate_active_category_ids(db, category_ids=[payload.default_category_id])

    now = utcnow()
    source = OpportunitySource(
        name=payload.name,
        base_url=validated_url,
        source_type=payload.source_type,
        connector_key=payload.connector_key,
        config=dict(payload.config),
        fetch_interval_minutes=payload.fetch_interval_minutes,
        rate_limit_per_minute=payload.rate_limit_per_minute,
        enabled=payload.enabled,
        terms_reviewed_at=now if payload.terms_reviewed else None,
        terms_notes=payload.terms_notes,
        default_category_id=payload.default_category_id,
    )
    try:
        db.add(source)
        db.flush()
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="source.created",
            entity_type="opportunity_source",
            entity_id=source.id,
            before=None,
            after={
                "name": source.name,
                "source_type": source.source_type,
                "connector_key": source.connector_key,
                "enabled": source.enabled,
            },
            ip=ip,
            user_agent=user_agent,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            f"An opportunity source named '{payload.name}' already exists",
            code="conflict",
        ) from exc

    db.refresh(source)
    return _to_source_out(source)


def update_source(
    db: Session,
    *,
    source_id: UUID,
    admin_user_id: UUID,
    payload: SourceUpdateIn,
    settings: Settings | None = None,
    dns_resolver: DnsResolverFn = default_dns_resolver,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SourceOut:
    """Update a configured source, preserving untouched secrets and enforcing terms checks."""
    resolved_settings = settings or get_settings()
    source = repository.get_source_by_id(db, source_id=source_id)
    if source is None:
        raise NotFoundError("Opportunity source not found", code="source_not_found")

    fields_set = payload.model_fields_set
    before_summary = {
        "name": source.name,
        "base_url": source.base_url,
        "enabled": source.enabled,
        "fetch_interval_minutes": source.fetch_interval_minutes,
    }

    if "name" in fields_set and payload.name is not None:
        source.name = payload.name

    if "base_url" in fields_set and payload.base_url is not None:
        source.base_url = _validate_source_base_url(
            payload.base_url,
            settings=resolved_settings,
            dns_resolver=dns_resolver,
        )

    if "connector_key" in fields_set and payload.connector_key is not None:
        expected_map = {
            "rss": "rss_generic",
            "api": "json_api_generic",
            "html": "html_selector",
        }
        expected = expected_map.get(source.source_type)
        if expected and payload.connector_key != expected:
            raise AppError(
                f"source_type '{source.source_type}' requires connector_key '{expected}'",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        source.connector_key = payload.connector_key

    if "config" in fields_set and payload.config is not None:
        merged_config = merge_sanitized_config(source.config or {}, payload.config)
        try:
            connector = get_connector(source.connector_key)
            connector.validate_config(merged_config)
        except ConnectorConfigError as exc:
            raise AppError(
                str(exc),
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[{"field": "config", "issue": str(exc)}],
            ) from exc
        source.config = merged_config

    if "fetch_interval_minutes" in fields_set and payload.fetch_interval_minutes is not None:
        source.fetch_interval_minutes = payload.fetch_interval_minutes

    if "rate_limit_per_minute" in fields_set and payload.rate_limit_per_minute is not None:
        source.rate_limit_per_minute = payload.rate_limit_per_minute

    if "default_category_id" in fields_set:
        if payload.default_category_id is not None:
            validate_active_category_ids(db, category_ids=[payload.default_category_id])
        source.default_category_id = payload.default_category_id

    if "terms_notes" in fields_set:
        source.terms_notes = payload.terms_notes

    if payload.terms_reviewed is True and source.terms_reviewed_at is None:
        source.terms_reviewed_at = utcnow()
    elif payload.terms_reviewed is False:
        source.terms_reviewed_at = None

    if "enabled" in fields_set and payload.enabled is not None:
        if payload.enabled:
            if source.terms_reviewed_at is None:
                raise AppError(
                    "Terms must be reviewed before enabling this source",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "terms_reviewed", "issue": "required before enabling"}],
                )
            source.consecutive_failures = 0
        source.enabled = payload.enabled

    if not source.enabled and source.terms_reviewed_at is None and payload.enabled is True:
        raise AppError(
            "Terms must be reviewed before enabling this source",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    source.updated_at = utcnow()
    try:
        db.flush()
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="source.updated",
            entity_type="opportunity_source",
            entity_id=source.id,
            before=before_summary,
            after={
                "name": source.name,
                "base_url": source.base_url,
                "enabled": source.enabled,
                "fetch_interval_minutes": source.fetch_interval_minutes,
            },
            ip=ip,
            user_agent=user_agent,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "Source update violated uniqueness or constraint rules",
            code="conflict",
        ) from exc

    db.refresh(source)
    latest = repository.get_latest_runs_for_sources(db, source_ids=[source.id])
    return _to_source_out(source, latest_run=latest.get(source.id))


def trigger_source_run(
    db: Session,
    *,
    source_id: UUID,
    admin_user_id: UUID,
    fetcher: SafeFetcher | None = None,
    settings: Settings | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SourceRunOut:
    """Trigger a bounded manual ingestion run for an enabled source and audit log it."""
    summary = run_source_ingestion(
        db,
        source_id=source_id,
        fetcher=fetcher,
        settings=settings,
    )
    create_audit_log(
        db,
        actor_user_id=admin_user_id,
        action="source.run_triggered",
        entity_type="opportunity_source",
        entity_id=source_id,
        before=None,
        after={
            "run_id": str(summary.run.id),
            "status": summary.run.status,
            "items_found": summary.run.items_found,
            "items_new": summary.run.items_new,
            "duplicates_detected": summary.run.duplicates_detected,
        },
        ip=ip,
        user_agent=user_agent,
    )
    db.commit()
    return _to_run_out(summary.run)


def list_source_runs(
    db: Session,
    *,
    source_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> SourceRunListOut:
    """Return paginated run history for a source."""
    source = repository.get_source_by_id(db, source_id=source_id)
    if source is None:
        raise NotFoundError("Opportunity source not found", code="source_not_found")
    rows, total = repository.list_source_runs(db, source_id=source_id, limit=limit, offset=offset)
    return SourceRunListOut(
        items=[_to_run_out(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _serialize_submission(
    submission: OpportunitySubmission,
    *,
    source_name: str | None,
    opportunity: Opportunity | None,
    duplicate_candidate: Opportunity | None,
    extracted: dict[str, Any] | None,
) -> SubmissionOut:
    opp_out: AdminOpportunityOut | None = (
        opp_service.serialize_admin_opportunity(opportunity) if opportunity else None
    )
    dup_out: AdminOpportunityOut | None = (
        opp_service.serialize_admin_opportunity(duplicate_candidate)
        if duplicate_candidate
        else None
    )
    status_val: SubmissionStatusLiteral = submission.status  # type: ignore[assignment]
    return SubmissionOut(
        id=submission.id,
        submission_kind=submission.submission_kind,
        source_id=submission.source_id,
        source_name=source_name,
        source_run_id=submission.source_run_id,
        raw_item_id=submission.raw_item_id,
        extraction_job_id=submission.extraction_job_id,
        duplicate_candidate_id=submission.duplicate_candidate_id,
        opportunity_id=submission.opportunity_id,
        url=submission.url,
        title=submission.title,
        notes=submission.notes,
        status=status_val,
        confidence_score=submission.confidence_score,
        confidence_reasons=list(submission.confidence_reasons or []),
        validation_warnings=list(submission.validation_warnings or []),
        validation_errors=list(submission.validation_errors or []),
        reviewed_by=submission.reviewed_by,
        reviewed_at=submission.reviewed_at,
        created_at=submission.created_at,
        updated_at=submission.updated_at,
        opportunity=opp_out,
        duplicate_candidate=dup_out,
        extracted=extracted,
    )


def list_submissions(
    db: Session,
    *,
    status_filter: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    category: str | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    duplicate_candidates: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> SubmissionListOut:
    """List staged ingestion submissions for admin verification and deduplication."""
    cleaned_cat = category.strip().lower() if category and category.strip() else None
    rows, total, summary_data = repository.list_submissions(
        db,
        status_filter=status_filter,
        source_id=source_id,
        geographic_scope=geographic_scope,
        category_slug=cleaned_cat,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        duplicate_candidates=duplicate_candidates,
        limit=limit,
        offset=offset,
    )
    sources_map, opps_map, jobs_map, _raws_map = repository.batch_load_submission_context(
        db, submissions=rows
    )
    items: list[SubmissionOut] = []
    for sub in rows:
        src = sources_map.get(sub.source_id) if sub.source_id else None
        opp = opps_map.get(sub.opportunity_id) if sub.opportunity_id else None
        dup = opps_map.get(sub.duplicate_candidate_id) if sub.duplicate_candidate_id else None
        job = jobs_map.get(sub.extraction_job_id) if sub.extraction_job_id else None
        items.append(
            _serialize_submission(
                sub,
                source_name=src.name if src else None,
                opportunity=opp,
                duplicate_candidate=dup,
                extracted=job.extracted if job else None,
            )
        )
    return SubmissionListOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        summary=SubmissionSummaryOut(**summary_data),
    )


def get_submission_detail(db: Session, *, submission_id: UUID) -> SubmissionDetailOut:
    """Return full submission detail including raw item provenance and extraction job."""
    submission = repository.get_submission_by_id(db, submission_id=submission_id)
    if submission is None:
        raise NotFoundError("Ingestion submission not found", code="submission_not_found")
    sources_map, opps_map, jobs_map, raws_map = repository.batch_load_submission_context(
        db, submissions=[submission]
    )
    src = sources_map.get(submission.source_id) if submission.source_id else None
    opp = opps_map.get(submission.opportunity_id) if submission.opportunity_id else None
    dup = (
        opps_map.get(submission.duplicate_candidate_id)
        if submission.duplicate_candidate_id
        else None
    )
    job = jobs_map.get(submission.extraction_job_id) if submission.extraction_job_id else None
    raw = raws_map.get(submission.raw_item_id) if submission.raw_item_id else None

    base = _serialize_submission(
        submission,
        source_name=src.name if src else None,
        opportunity=opp,
        duplicate_candidate=dup,
        extracted=job.extracted if job else None,
    )
    return SubmissionDetailOut(
        **base.model_dump(),
        raw_item=RawItemSummaryOut(
            id=raw.id,
            external_id=raw.external_id,
            source_url=raw.source_url,
            fetched_at=raw.fetched_at,
            content_type=raw.content_type,
            content_hash=raw.content_hash,
            opportunity_id=raw.opportunity_id,
        )
        if raw
        else None,
        extraction_job=ExtractionJobSummaryOut(
            id=job.id,
            status=job.status,
            stage=job.stage,
            extracted=job.extracted,
            errors=job.errors,
            attempts=job.attempts,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )
        if job
        else None,
    )


def approve_submission(
    db: Session,
    *,
    submission_id: UUID,
    admin_user_id: UUID,
    payload: SubmissionApproveIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SubmissionDetailOut:
    """Review, optionally edit/complete, and publish an ingested submission via admin workflow."""
    try:
        sub = repository.get_submission_by_id(db, submission_id=submission_id, for_update=True)
        if sub is None:
            raise NotFoundError("Ingestion submission not found", code="submission_not_found")
        if sub.status != "pending":
            raise ConflictError(
                f"Cannot approve submission already in '{sub.status}' status",
                code="invalid_transition",
            )

        now = utcnow()
        before_status = sub.status
        target_opp_id: UUID

        if sub.opportunity_id is not None:
            current_opp = opp_repository.get_opportunity_by_id_for_admin(
                db, opportunity_id=sub.opportunity_id
            )
            if current_opp is None:
                raise NotFoundError("Linked candidate opportunity not found", code="not_found")
            edited_deadline = False
            if payload.edits is not None:
                updated_opp, changes = opp_service.update_opportunity_by_admin(
                    db,
                    opportunity_id=sub.opportunity_id,
                    admin_user_id=admin_user_id,
                    payload=payload.edits,
                )
                edited_deadline = bool(
                    changes.keys() & {"deadline_at", "deadline_has_time", "is_rolling"}
                )
                if changes:
                    create_audit_log(
                        db,
                        actor_user_id=admin_user_id,
                        action="opportunity.edited",
                        entity_type="opportunity",
                        entity_id=updated_opp.id,
                        before={k: v["old"] for k, v in changes.items()},
                        after={k: v["new"] for k, v in changes.items()},
                        ip=ip,
                        user_agent=user_agent,
                    )
                approve_version = updated_opp.version
            else:
                approve_version = (
                    payload.opportunity_version
                    if payload.opportunity_version is not None
                    else current_opp.version
                )
            target_opp_id = sub.opportunity_id
        else:
            edited_deadline = False
            if payload.create_payload is None:
                raise AppError(
                    "create_payload is required because this submission has no staged "
                    "opportunity (missing required fields such as organization)",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            created_opp, after_summary = opp_service.create_opportunity_by_admin(
                db,
                admin_user_id=admin_user_id,
                payload=payload.create_payload,
            )
            create_audit_log(
                db,
                actor_user_id=admin_user_id,
                action="opportunity.created",
                entity_type="opportunity",
                entity_id=created_opp.id,
                before=None,
                after=after_summary,
                ip=ip,
                user_agent=user_agent,
            )
            sub.opportunity_id = created_opp.id
            approve_version = created_opp.version
            target_opp_id = created_opp.id

            if sub.raw_item_id is not None:
                _s, _o, _j, raws = repository.batch_load_submission_context(db, submissions=[sub])
                if sub.raw_item_id in raws:
                    raws[sub.raw_item_id].opportunity_id = created_opp.id

        approved_opp, approve_details = opp_service.approve_opportunity_by_admin(
            db,
            opportunity_id=target_opp_id,
            admin_user_id=admin_user_id,
            payload=OpportunityApproveIn(version=approve_version, note=payload.note),
        )
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.approved",
            entity_type="opportunity",
            entity_id=approved_opp.id,
            before={"verification_status": approve_details["from_status"]},
            after={
                "verification_status": approve_details["to_status"],
                "note": approve_details["note"],
            },
            ip=ip,
            user_agent=user_agent,
        )
        if edited_deadline:
            reminders_service.reconcile_reminders_for_opportunity(
                db,
                opportunity_id=approved_opp.id,
                reason="Deadline updated during submission approval",
                notify_deadline_change=True,
            )
        matching_service.refresh_matches_for_opportunity(db, opportunity_id=approved_opp.id)

        sub.status = "accepted"
        sub.reviewed_by = admin_user_id
        sub.reviewed_at = now
        if payload.note:
            sub.notes = payload.note
        sub.updated_at = now
        db.flush()

        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="submission.approved",
            entity_type="opportunity_submission",
            entity_id=sub.id,
            before={"status": before_status},
            after={
                "status": sub.status,
                "opportunity_id": str(approved_opp.id),
                "note": payload.note,
            },
            ip=ip,
            user_agent=user_agent,
        )
        from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

        refresh_single_opportunity_audit_in_tx(db, opportunity_id=approved_opp.id)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_submission_detail(db, submission_id=submission_id)


def reject_submission(
    db: Session,
    *,
    submission_id: UUID,
    admin_user_id: UUID,
    payload: SubmissionRejectIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SubmissionDetailOut:
    """Reject a staged ingestion submission and any linked pending opportunity."""
    try:
        sub = repository.get_submission_by_id(db, submission_id=submission_id, for_update=True)
        if sub is None:
            raise NotFoundError("Ingestion submission not found", code="submission_not_found")
        if sub.status != "pending":
            raise ConflictError(
                f"Cannot reject submission already in '{sub.status}' status",
                code="invalid_transition",
            )

        now = utcnow()
        before_status = sub.status

        if sub.opportunity_id is not None:
            current_opp = opp_repository.get_opportunity_by_id_for_admin(
                db, opportunity_id=sub.opportunity_id
            )
            if current_opp is not None and current_opp.verification_status in {
                "pending_verification",
                "reported",
            }:
                opp_version = (
                    payload.opportunity_version
                    if payload.opportunity_version is not None
                    else current_opp.version
                )
                rejected_opp, reject_details = opp_service.reject_opportunity_by_admin(
                    db,
                    opportunity_id=current_opp.id,
                    admin_user_id=admin_user_id,
                    payload=OpportunityRejectIn(version=opp_version, reason=payload.reason),
                )
                create_audit_log(
                    db,
                    actor_user_id=admin_user_id,
                    action="opportunity.rejected",
                    entity_type="opportunity",
                    entity_id=rejected_opp.id,
                    before={"verification_status": reject_details["from_status"]},
                    after={
                        "verification_status": reject_details["to_status"],
                        "reason": reject_details["reason"],
                    },
                    ip=ip,
                    user_agent=user_agent,
                )
                matching_service.remove_matches_for_opportunity(db, opportunity_id=rejected_opp.id)
                reminders_service.cancel_reminders_for_opportunity(
                    db,
                    opportunity_id=rejected_opp.id,
                    reason=f"Submission rejected: {reject_details['reason']}",
                )

        sub.status = "rejected"
        sub.notes = payload.reason
        sub.reviewed_by = admin_user_id
        sub.reviewed_at = now
        sub.updated_at = now
        db.flush()

        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="submission.rejected",
            entity_type="opportunity_submission",
            entity_id=sub.id,
            before={"status": before_status},
            after={"status": sub.status, "reason": payload.reason},
            ip=ip,
            user_agent=user_agent,
        )
        if sub.opportunity_id is not None:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=sub.opportunity_id)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_submission_detail(db, submission_id=submission_id)


def mark_submission_duplicate(
    db: Session,
    *,
    submission_id: UUID,
    admin_user_id: UUID,
    payload: SubmissionMarkDuplicateIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SubmissionDetailOut:
    """Mark an ingested submission duplicate of an existing opportunity cleanly."""
    try:
        sub = repository.get_submission_by_id(db, submission_id=submission_id, for_update=True)
        if sub is None:
            raise NotFoundError("Ingestion submission not found", code="submission_not_found")
        if sub.status != "pending":
            raise ConflictError(
                f"Cannot mark duplicate on submission in '{sub.status}' status",
                code="invalid_transition",
            )

        target = opp_repository.get_opportunity_by_id_for_admin(
            db, opportunity_id=payload.duplicate_of_opportunity_id
        )
        if target is None or target.archived_at is not None:
            raise NotFoundError(
                "Target duplicate_of opportunity not found", code="target_not_found"
            )
        if sub.opportunity_id is not None and target.id == sub.opportunity_id:
            raise ConflictError(
                "An opportunity cannot be marked as a duplicate of itself",
                code="invalid_duplicate_target",
            )

        now = utcnow()
        before_status = sub.status

        if sub.opportunity_id is not None:
            candidate: Opportunity | None = opp_repository.get_opportunity_by_id_for_admin(
                db, opportunity_id=sub.opportunity_id, for_update=True
            )
            if candidate is not None and candidate.archived_at is None:
                from_status = candidate.verification_status
                candidate.duplicate_of_id = target.id
                candidate.verification_status = "rejected"
                candidate.updated_by = admin_user_id
                candidate.version += 1
                candidate.updated_at = now
                db.flush()
                opp_repository.add_verification_entry(
                    db,
                    opportunity_id=candidate.id,
                    actor_user_id=admin_user_id,
                    action="merged",
                    from_status=from_status,
                    to_status="rejected",
                    changes={
                        "duplicate_of_id": {"old": None, "new": str(target.id)},
                    },
                    reason=payload.note or f"Marked duplicate of {target.id}",
                )
                matching_service.remove_matches_for_opportunity(db, opportunity_id=candidate.id)
                reminders_service.cancel_reminders_for_opportunity(
                    db,
                    opportunity_id=candidate.id,
                    reason=f"Marked duplicate of {target.id}",
                )

        sub.status = "duplicate"
        sub.duplicate_candidate_id = target.id
        sub.notes = payload.note or f"Marked duplicate of {target.title} ({target.id})"
        sub.reviewed_by = admin_user_id
        sub.reviewed_at = now
        sub.updated_at = now
        db.flush()

        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="submission.marked_duplicate",
            entity_type="opportunity_submission",
            entity_id=sub.id,
            before={"status": before_status},
            after={
                "status": "duplicate",
                "duplicate_candidate_id": str(target.id),
                "note": payload.note,
            },
            ip=ip,
            user_agent=user_agent,
        )
        if sub.opportunity_id is not None:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=sub.opportunity_id)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_submission_detail(db, submission_id=submission_id)
