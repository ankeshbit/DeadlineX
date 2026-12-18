"""Service layer for running opportunity audits, applying proposals, and exporting reports."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from bs4 import BeautifulSoup
from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.time import utcnow
from app.ingestion.fetcher import (
    FetchHttpError,
    FetchOversizedError,
    FetchRobotsBlockedError,
    FetchTimeoutError,
    SafeFetcher,
    SSRFBlockedError,
)
from app.modules.admin import service as admin_service
from app.modules.admin.repository import create_audit_log
from app.modules.audit import repository
from app.modules.audit.evaluator import (
    AUDIT_VERSION,
    UrlCheckEvidence,
    evaluate_all_opportunities,
)
from app.modules.audit.models import OpportunityAudit
from app.modules.audit.schemas import (
    ApplyCorrectionsIn,
    AuditOpportunityListOut,
    AuditOpportunityRowOut,
    AuditRunResultOut,
    AuditSummaryOut,
    CorrectionProposalOut,
)
from app.modules.opportunities.models import OpportunitySubmission
from app.modules.opportunities.safeguards import (
    evaluate_publication_blockers,
    evaluate_publication_warnings,
)
from app.modules.opportunities.schemas import (
    OpportunityApproveIn,
    OpportunityUpdateIn,
    OpportunityVerificationOut,
)
from app.modules.opportunities.service import serialize_admin_opportunity

_ALLOWED_CORRECTION_FIELDS = frozenset(
    {
        "title",
        "organization",
        "category_id",
        "location",
        "country",
        "geographic_scope",
        "deadline_date",
        "deadline_at",
        "deadline_has_time",
        "is_rolling",
        "compensation_text",
        "eligibility",
        "eligibility_text",
        "application_url",
        "work_mode",
        "summary",
        "description",
    }
)

_CLOSED_CUE_RE = re.compile(
    r"(no longer accepting|job (?:has )?closed|position (?:has been )?filled|"
    r"this job is no longer available|applications? (?:are |is )?closed|"
    r"registration(?:s)? (?:are |is )?closed|deadline has passed|event has ended|"
    r"submissions? closed|page not found|404 not found)",
    re.IGNORECASE,
)
_OPEN_CUE_RE = re.compile(
    r"(apply now|submit application|register now|apply for this job|participate|enter hackathon)",
    re.IGNORECASE,
)


def _to_row_out(
    audit: OpportunityAudit,
    *,
    submission: OpportunitySubmission | None = None,
    original_extracted: dict[str, Any] | None = None,
    include_verifications: bool = False,
) -> AuditOpportunityRowOut:
    opp = audit.opportunity
    opp_out = serialize_admin_opportunity(opp)
    now = utcnow()
    blockers = evaluate_publication_blockers(opp, audit, now=now)
    pub_warnings = evaluate_publication_warnings(opp, audit)
    verifications_out: list[OpportunityVerificationOut] = []
    if include_verifications and hasattr(opp, "verifications"):
        ordered = sorted(opp.verifications, key=lambda v: v.created_at, reverse=True)
        verifications_out = [OpportunityVerificationOut.model_validate(v) for v in ordered]
    provenance = opp.attributes.get("provenance") if isinstance(opp.attributes, dict) else None
    extracted_payload = (
        original_extracted
        if original_extracted is not None
        else (dict(provenance) if isinstance(provenance, dict) else None)
    )
    src = opp.primary_source
    return AuditOpportunityRowOut(
        id=audit.id,
        opportunity_id=audit.opportunity_id,
        audit_version=audit.audit_version,
        audit_status=audit.audit_status,
        source_trust=audit.source_trust,
        source_classification=audit.source_classification,
        source_trust_reason=audit.source_trust_reason,
        opportunity_status=audit.opportunity_status,
        link_status=audit.link_status,
        link_http_status=audit.link_http_status,
        link_redirect_url=audit.link_redirect_url,
        link_checked_at=audit.link_checked_at,
        link_evidence=audit.link_evidence,
        category_assessment=audit.category_assessment,
        audience_relevance=audit.audience_relevance,
        geographic_accuracy=audit.geographic_accuracy,
        eligibility_quality=audit.eligibility_quality,
        deadline_quality=audit.deadline_quality,
        duplicate_status=audit.duplicate_status,
        duplicate_group_key=audit.duplicate_group_key,
        duplicate_recommendation=audit.duplicate_recommendation,
        risk_level=audit.risk_level,
        risk_indicators=list(audit.risk_indicators or []),
        quality_score=audit.quality_score,
        score_band=audit.score_band,
        score_breakdown={str(k): int(v) for k, v in (audit.score_breakdown or {}).items()},
        recommended_action=audit.recommended_action,
        evidence=dict(audit.evidence or {}),
        warnings=list(audit.warnings or []),
        correction_proposals=[
            CorrectionProposalOut.model_validate(item)
            for item in (audit.correction_proposals or [])
        ],
        audited_at=audit.audited_at,
        source_name=src.name if src else None,
        source_last_success_at=src.last_success_at if src else None,
        source_last_run_status=(
            None
            if src is None
            else (
                "failing"
                if src.consecutive_failures > 0
                else ("ok" if src.last_success_at is not None else "never_run")
            )
        ),
        submission_id=submission.id if submission else None,
        duplicate_candidate_id=submission.duplicate_candidate_id if submission else None,
        publication_blockers=blockers,
        publication_warnings=pub_warnings,
        original_extracted=extracted_payload,
        verifications=verifications_out,
        opportunity=opp_out,
    )


def check_application_url_safely(url: str, *, fetcher: SafeFetcher) -> UrlCheckEvidence:
    """Verify an external application URL via SafeFetcher without bypassing ToS/robots/WAF."""
    now = utcnow()
    host = urlsplit(url).netloc.lower()
    if host == "devpost.com" or host.endswith(".devpost.com"):
        return UrlCheckEvidence(
            url=url,
            checked_at=now,
            http_status=None,
            redirect_destination=None,
            robots_allowed=True,
            blocked=True,
            content_inspected=False,
            page_title=None,
            cues=["devpost_tos_no_automation"],
            evidence_source=(
                "info.devpost.com/terms forbids automated crawling; skip automated fetch"
            ),
        )

    try:
        res = fetcher.fetch(url, respect_robots=True)
        title: str | None = None
        cues: list[str] = []
        content_inspected = False
        if res.body_text and (
            "html" in (res.content_type or "").lower() or "<title" in res.body_text[:1000].lower()
        ):
            content_inspected = True
            soup = BeautifulSoup(res.body_text[:250000], "html.parser")
            if soup.title and soup.title.string:
                title = " ".join(soup.title.string.split())[:180]
            text_val = " ".join(soup.get_text(" ", strip=True).split())[:30000]
            closed_m = _CLOSED_CUE_RE.search(text_val)
            if closed_m:
                cues.append(f"closed_cue:{closed_m.group(0).lower()}")
            if _OPEN_CUE_RE.search(text_val):
                cues.append("open_cta")
        return UrlCheckEvidence(
            url=url,
            checked_at=now,
            http_status=res.status_code,
            redirect_destination=res.final_url if res.final_url != url else None,
            robots_allowed=True,
            blocked=False,
            content_inspected=content_inspected,
            page_title=title,
            cues=cues,
            evidence_source="SafeFetcher live HTTP GET + robots.txt",
        )
    except FetchRobotsBlockedError as exc:
        return UrlCheckEvidence(
            url=url,
            checked_at=now,
            http_status=None,
            redirect_destination=None,
            robots_allowed=False,
            blocked=True,
            content_inspected=False,
            page_title=None,
            cues=["robots_disallowed"],
            evidence_source=str(exc),
        )
    except FetchHttpError as exc:
        return UrlCheckEvidence(
            url=url,
            checked_at=now,
            http_status=exc.http_status,
            redirect_destination=None,
            robots_allowed=True,
            blocked=exc.http_status in {401, 403, 429},
            content_inspected=False,
            page_title=None,
            cues=[f"http_{exc.http_status}"],
            evidence_source=str(exc),
        )
    except (FetchTimeoutError, FetchOversizedError, SSRFBlockedError) as exc:
        return UrlCheckEvidence(
            url=url,
            checked_at=now,
            http_status=getattr(exc, "http_status", None),
            redirect_destination=None,
            robots_allowed=True,
            blocked=isinstance(exc, SSRFBlockedError),
            content_inspected=False,
            page_title=None,
            cues=[type(exc).__name__],
            evidence_source=str(exc),
        )


def _build_cached_url_checks(
    opportunities: list[Any],
    existing_audits: dict[UUID, OpportunityAudit],
    seed_checks: dict[str, UrlCheckEvidence] | None = None,
) -> dict[str, UrlCheckEvidence]:
    url_checks: dict[str, UrlCheckEvidence] = dict(seed_checks or {})
    for opp in opportunities:
        if opp.application_url in url_checks:
            continue
        prev = existing_audits.get(opp.id)
        if prev is not None and prev.link_checked_at is not None:
            ev = dict(prev.evidence or {})
            cues = list(ev.get("page_cues") or [])
            if prev.link_status == "requires_manual_review" and not cues:
                if prev.link_evidence and "devpost" in prev.link_evidence.lower():
                    cues.append("devpost_tos_no_automation")
                elif prev.link_evidence and "robots" in prev.link_evidence.lower():
                    cues.append("robots_disallowed")
            url_checks[opp.application_url] = UrlCheckEvidence(
                url=opp.application_url,
                checked_at=prev.link_checked_at,
                http_status=prev.link_http_status,
                redirect_destination=prev.link_redirect_url,
                robots_allowed="robots_disallowed" not in cues,
                blocked=prev.link_status == "requires_manual_review",
                content_inspected=bool(ev.get("page_title")),
                page_title=ev.get("page_title"),
                cues=cues,
                evidence_source=prev.link_evidence or "Cached audit check",
            )
    return url_checks


def _extract_dismissed_map(
    existing_audits: dict[UUID, OpportunityAudit],
) -> dict[UUID, set[str]]:
    out: dict[UUID, set[str]] = {}
    for opp_id, audit in existing_audits.items():
        ev = audit.evidence if isinstance(audit.evidence, dict) else {}
        raw = ev.get("dismissed_corrections")
        if isinstance(raw, list) and raw:
            out[opp_id] = {str(x) for x in raw}
        elif isinstance(ev.get("dismissed_correction_details"), dict):
            out[opp_id] = {str(k) for k in ev["dismissed_correction_details"]}
    return out


def _assign_audit_fields(
    row: OpportunityAudit,
    *,
    ev_item: Any,
    now: datetime,
) -> OpportunityAudit:
    prev_ev = dict(row.evidence or {})
    new_ev = dict(ev_item.evidence or {})
    if isinstance(prev_ev.get("dismissed_correction_details"), dict):
        new_ev["dismissed_correction_details"] = prev_ev["dismissed_correction_details"]
    if isinstance(prev_ev.get("dismissed_corrections"), list):
        new_ev["dismissed_corrections"] = prev_ev["dismissed_corrections"]

    row.audit_version = AUDIT_VERSION
    row.audit_status = ev_item.audit_status
    row.source_trust = ev_item.source_trust
    row.source_classification = ev_item.source_classification
    row.source_trust_reason = ev_item.source_trust_reason
    row.opportunity_status = ev_item.opportunity_status
    row.link_status = ev_item.link_status
    row.link_http_status = ev_item.link_http_status
    row.link_redirect_url = ev_item.link_redirect_url
    row.link_checked_at = ev_item.link_checked_at
    row.link_evidence = ev_item.link_evidence
    row.category_assessment = ev_item.category_assessment
    row.audience_relevance = ev_item.audience_relevance
    row.geographic_accuracy = ev_item.geographic_accuracy
    row.eligibility_quality = ev_item.eligibility_quality
    row.deadline_quality = ev_item.deadline_quality
    row.duplicate_status = ev_item.duplicate_status
    row.duplicate_group_key = ev_item.duplicate_group_key
    row.duplicate_recommendation = ev_item.duplicate_recommendation
    row.risk_level = ev_item.risk_level
    row.risk_indicators = ev_item.risk_indicators
    row.quality_score = ev_item.quality_score
    row.score_band = ev_item.score_band
    row.score_breakdown = ev_item.score_breakdown
    row.recommended_action = ev_item.recommended_action
    row.evidence = new_ev
    row.warnings = ev_item.warnings
    row.correction_proposals = ev_item.correction_proposals
    row.audited_at = now
    return row


def _persist_evaluated_audit_row(
    db: Session,
    *,
    existing_row: OpportunityAudit | None,
    ev_item: Any,
    now: datetime,
) -> OpportunityAudit:
    if existing_row is not None:
        return _assign_audit_fields(existing_row, ev_item=ev_item, now=now)

    row = _assign_audit_fields(
        OpportunityAudit(opportunity_id=ev_item.opportunity_id),
        ev_item=ev_item,
        now=now,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        return row
    except IntegrityError:
        concurrent_row = db.scalar(
            select(OpportunityAudit)
            .where(OpportunityAudit.opportunity_id == ev_item.opportunity_id)
            .with_for_update()
        )
        if concurrent_row is None:
            raise
        return _assign_audit_fields(concurrent_row, ev_item=ev_item, now=now)


def refresh_opportunities_audit_in_tx(
    db: Session,
    *,
    opportunity_ids: Sequence[UUID],
) -> int:
    """Create or update target OpportunityAudit rows inside the caller's open transaction."""
    target_ids = set(opportunity_ids)
    if not target_ids:
        return 0

    now = utcnow()
    opportunities = repository.list_all_opportunities_for_audit(db)
    active_ids = {o.id for o in opportunities}
    targets_in_catalog = target_ids & active_ids
    if not targets_in_catalog:
        return 0

    opp_ids = [o.id for o in opportunities]
    subs_by_opp = repository.load_submissions_for_opportunities(db, opportunity_ids=opp_ids)
    locked_targets = {
        a.opportunity_id: a
        for a in db.scalars(
            select(OpportunityAudit)
            .where(OpportunityAudit.opportunity_id.in_(targets_in_catalog))
            .order_by(OpportunityAudit.opportunity_id)
            .with_for_update()
        ).all()
    }
    remaining_ids = [oid for oid in opp_ids if oid not in targets_in_catalog]
    existing_audits: dict[UUID, OpportunityAudit] = dict(locked_targets)
    if remaining_ids:
        for audit_row in db.scalars(
            select(OpportunityAudit).where(OpportunityAudit.opportunity_id.in_(remaining_ids))
        ).all():
            existing_audits[audit_row.opportunity_id] = audit_row

    url_checks = _build_cached_url_checks(opportunities, existing_audits)
    dismissed_map = _extract_dismissed_map(existing_audits)
    evaluated_list = evaluate_all_opportunities(
        opportunities,
        subs_by_opp,
        url_checks,
        now=now,
        dismissed_proposals_by_opp=dismissed_map,
    )
    persisted = 0
    for ev_item in evaluated_list:
        if ev_item.opportunity_id in targets_in_catalog:
            _persist_evaluated_audit_row(
                db,
                existing_row=locked_targets.get(ev_item.opportunity_id),
                ev_item=ev_item,
                now=now,
            )
            persisted += 1
    db.flush()
    return persisted


def refresh_single_opportunity_audit_in_tx(db: Session, *, opportunity_id: UUID) -> None:
    """Create or recompute the target OpportunityAudit row inside the caller's open transaction."""
    refresh_opportunities_audit_in_tx(db, opportunity_ids=[opportunity_id])


def run_opportunity_audit(
    db: Session,
    *,
    admin_user_id: UUID | None = None,
    check_live_urls: bool = False,
    limit_urls: int = 50,
    fetcher: SafeFetcher | None = None,
    cached_url_checks: dict[str, UrlCheckEvidence] | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
) -> AuditRunResultOut:
    """Recompute deterministic audits for non-archived opportunities cleanly."""
    now = utcnow()
    opportunities = repository.list_all_opportunities_for_audit(db)
    opp_ids = [o.id for o in opportunities]
    subs_by_opp = repository.load_submissions_for_opportunities(db, opportunity_ids=opp_ids)

    existing_audits = (
        {
            a.opportunity_id: a
            for a in db.scalars(
                select(OpportunityAudit)
                .where(OpportunityAudit.opportunity_id.in_(opp_ids))
                .order_by(OpportunityAudit.opportunity_id)
                .with_for_update()
            ).all()
        }
        if opp_ids
        else {}
    )
    url_checks = _build_cached_url_checks(
        opportunities,
        existing_audits,
        seed_checks=cached_url_checks if not check_live_urls else cached_url_checks,
    )
    if check_live_urls:
        url_checks = dict(cached_url_checks or {})

    urls_checked_now = 0
    if check_live_urls:
        resolved_fetcher = fetcher or SafeFetcher(
            connect_timeout=5.0,
            read_timeout=8.0,
            max_redirects=3,
            max_retries=1,
        )
        for opp in opportunities:
            if opp.application_url in url_checks:
                continue
            if urls_checked_now >= limit_urls:
                break
            url_checks[opp.application_url] = check_application_url_safely(
                opp.application_url, fetcher=resolved_fetcher
            )
            urls_checked_now += 1

    dismissed_map = _extract_dismissed_map(existing_audits)
    evaluated_list = evaluate_all_opportunities(
        opportunities,
        subs_by_opp,
        url_checks,
        now=now,
        dismissed_proposals_by_opp=dismissed_map,
    )

    by_status: dict[str, int] = {}
    by_action: dict[str, int] = {}
    for ev_item in evaluated_list:
        by_status[ev_item.audit_status] = by_status.get(ev_item.audit_status, 0) + 1
        by_action[ev_item.recommended_action] = by_action.get(ev_item.recommended_action, 0) + 1
        _persist_evaluated_audit_row(
            db,
            existing_row=existing_audits.get(ev_item.opportunity_id),
            ev_item=ev_item,
            now=now,
        )

    db.flush()
    if admin_user_id is not None:
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity_audit.completed",
            entity_type="opportunity_audit",
            entity_id=None,
            before=None,
            after={
                "total_audited": len(evaluated_list),
                "urls_checked": urls_checked_now,
                "by_audit_status": by_status,
            },
            ip=ip,
            user_agent=user_agent,
        )
    if commit:
        db.commit()

    return AuditRunResultOut(
        total_audited=len(evaluated_list),
        urls_checked=urls_checked_now,
        by_audit_status=by_status,
        by_recommended_action=by_action,
        audited_at=now,
    )


def list_audited_opportunities(
    db: Session,
    *,
    category: str | None = None,
    organization: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    audit_status: str | None = None,
    source_trust: str | None = None,
    deadline_quality: str | None = None,
    link_status: str | None = None,
    duplicate_candidates: bool | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    expired_only: bool | None = None,
    risk_level: str | None = None,
    recommended_action: str | None = None,
    verification_status: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    has_corrections: bool | None = None,
    q: str | None = None,
    sort: str = "score_desc",
    limit: int = 50,
    offset: int = 0,
) -> AuditOpportunityListOut:
    """List paginated audited opportunities alongside SQL-aggregated summary counts."""
    cleaned_q = " ".join(q.split()) if q and q.strip() else None
    cleaned_org = " ".join(organization.split()) if organization and organization.strip() else None
    rows, total = repository.list_audited_opportunities(
        db,
        category=category,
        organization=cleaned_org,
        source_id=source_id,
        geographic_scope=geographic_scope,
        audit_status=audit_status,
        source_trust=source_trust,
        deadline_quality=deadline_quality,
        link_status=link_status,
        duplicate_candidates=duplicate_candidates,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        expired_only=expired_only,
        risk_level=risk_level,
        recommended_action=recommended_action,
        verification_status=verification_status,
        min_score=min_score,
        max_score=max_score,
        has_corrections=has_corrections,
        q=cleaned_q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    subs = repository.load_submissions_for_opportunities(
        db, opportunity_ids=[row.opportunity_id for row in rows]
    )
    summary_raw = repository.summarize_audited_opportunities(
        db,
        category=category,
        organization=cleaned_org,
        source_id=source_id,
        geographic_scope=geographic_scope,
        audit_status=audit_status,
        source_trust=source_trust,
        deadline_quality=deadline_quality,
        link_status=link_status,
        duplicate_candidates=duplicate_candidates,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        expired_only=expired_only,
        risk_level=risk_level,
        recommended_action=recommended_action,
        verification_status=verification_status,
        min_score=min_score,
        max_score=max_score,
        has_corrections=has_corrections,
        q=cleaned_q,
    )
    return AuditOpportunityListOut(
        items=[_to_row_out(row, submission=subs.get(row.opportunity_id)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        summary=AuditSummaryOut.model_validate(summary_raw),
    )


def get_audited_opportunity_detail(db: Session, *, opportunity_id: UUID) -> AuditOpportunityRowOut:
    """Fetch a single audited opportunity row with full provenance, history, and proposals."""
    audit = repository.get_audit_by_opportunity_id(
        db, opportunity_id=opportunity_id, include_verifications=True
    )
    if audit is None:
        raise NotFoundError("Opportunity audit record not found", code="audit_not_found")
    subs = repository.load_submissions_for_opportunities(db, opportunity_ids=[opportunity_id])
    extracted_map = repository.load_extraction_payloads_for_submissions(
        db, submissions=list(subs.values())
    )
    return _to_row_out(
        audit,
        submission=subs.get(opportunity_id),
        original_extracted=extracted_map.get(opportunity_id),
        include_verifications=True,
    )


def apply_audit_corrections(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: ApplyCorrectionsIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AuditOpportunityRowOut:
    """Explicitly review (accept/edit/reject) audit correction proposals in one atomic tx."""
    audit = repository.get_audit_by_opportunity_id(db, opportunity_id=opportunity_id)
    if audit is None:
        raise NotFoundError("Opportunity audit record not found", code="audit_not_found")

    available = {
        str(item["field"]): item
        for item in (audit.correction_proposals or [])
        if isinstance(item, dict) and "field" in item
    }

    accepted_fields: list[str] = []
    edited_fields: list[str] = []
    rejected_fields: list[str] = []
    rejected_details: dict[str, dict[str, Any]] = {}
    update_kwargs: dict[str, Any] = {"version": payload.version}

    decisions = list(payload.decisions)
    if not decisions and payload.fields:
        for fname in dict.fromkeys(payload.fields):
            if fname not in available:
                raise AppError(
                    f"Requested correction field(s) not present in audit proposals: {fname}",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "fields", "issue": f"missing proposal for {fname}"}],
                )
            if fname not in _ALLOWED_CORRECTION_FIELDS:
                raise AppError(
                    f"Field '{fname}' cannot be modified via audit correction",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "fields", "issue": f"disallowed field {fname}"}],
                )
            update_kwargs[fname] = available[fname]["proposed_value"]
            accepted_fields.append(fname)
    else:
        seen_fields: set[str] = set()
        now_iso = utcnow().isoformat()
        for dec in decisions:
            if dec.field in seen_fields:
                raise AppError(
                    f"Duplicate correction decision for field '{dec.field}'",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "decisions", "issue": f"duplicate field {dec.field}"}],
                )
            seen_fields.add(dec.field)
            if dec.field not in available:
                raise AppError(
                    f"Requested correction field not present in audit proposals: {dec.field}",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "decisions", "issue": f"missing proposal for {dec.field}"}],
                )
            if dec.field not in _ALLOWED_CORRECTION_FIELDS:
                raise AppError(
                    f"Field '{dec.field}' cannot be modified via audit correction",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "decisions", "issue": f"disallowed field {dec.field}"}],
                )
            if dec.decision == "accept":
                update_kwargs[dec.field] = available[dec.field]["proposed_value"]
                accepted_fields.append(dec.field)
            elif dec.decision == "edit":
                update_kwargs[dec.field] = dec.edited_value
                edited_fields.append(dec.field)
            elif dec.decision == "reject":
                rejected_fields.append(dec.field)
                rejected_details[dec.field] = {
                    "reason": dec.reason or "Rejected during admin review",
                    "rejected_at": now_iso,
                    "existing_value": available[dec.field].get("existing_value"),
                    "proposed_value": available[dec.field].get("proposed_value"),
                }

    try:
        current_version = payload.version
        if len(update_kwargs) > 1:
            updated_opp = admin_service.update_opportunity(
                db,
                opportunity_id=opportunity_id,
                admin_user_id=admin_user_id,
                payload=OpportunityUpdateIn.model_validate(update_kwargs),
                ip=ip,
                user_agent=user_agent,
                commit=False,
                refresh_audit=False,
            )
            current_version = updated_opp.version

        if rejected_details:
            ev = dict(audit.evidence or {})
            dismissed_list = list(ev.get("dismissed_corrections") or [])
            details_map = dict(ev.get("dismissed_correction_details") or {})
            for rfield, rinfo in rejected_details.items():
                if rfield not in dismissed_list:
                    dismissed_list.append(rfield)
                details_map[rfield] = rinfo
            ev["dismissed_corrections"] = dismissed_list
            ev["dismissed_correction_details"] = details_map
            audit.evidence = ev
            db.flush()

        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.corrections_reviewed",
            entity_type="opportunity",
            entity_id=opportunity_id,
            before={
                "proposed_fields": sorted(available.keys()),
            },
            after={
                "accepted_fields": accepted_fields,
                "edited_fields": edited_fields,
                "rejected_fields": rejected_fields,
                "rejected_details": rejected_details,
                "approve_after": payload.approve_after,
            },
            ip=ip,
            user_agent=user_agent,
        )

        # Recompute this opportunity's audit record cleanly inside the open transaction
        # so publication safeguards check the newly updated fields before any approval.
        refresh_single_opportunity_audit_in_tx(db, opportunity_id=opportunity_id)

        if payload.approve_after:
            admin_service.approve_opportunity(
                db,
                opportunity_id=opportunity_id,
                admin_user_id=admin_user_id,
                payload=OpportunityApproveIn(
                    version=current_version,
                    note=payload.note or "Approved after applying audited corrections",
                ),
                ip=ip,
                user_agent=user_agent,
                commit=False,
                refresh_audit=False,
            )
            refresh_single_opportunity_audit_in_tx(db, opportunity_id=opportunity_id)

        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_audited_opportunity_detail(db, opportunity_id=opportunity_id)


def build_pii_free_export_rows(db: Session) -> list[dict[str, Any]]:
    """Build deterministic, strictly PII-free opportunity audit export dictionaries."""
    rows, _total = repository.list_audited_opportunities(
        db, sort="score_desc", limit=1000, offset=0
    )
    subs = repository.load_submissions_for_opportunities(
        db, opportunity_ids=[r.opportunity_id for r in rows]
    )
    export_items: list[dict[str, Any]] = []
    for row in rows:
        opp = row.opportunity
        sub = subs.get(opp.id)
        export_items.append(
            {
                "opportunity_id": str(opp.id),
                "title": opp.title,
                "organization": opp.organization,
                "category": opp.category.slug if opp.category else None,
                "verification_status": opp.verification_status,
                "geographic_scope": opp.geographic_scope or "unknown",
                "country": opp.country,
                "location": opp.location,
                "work_mode": opp.work_mode,
                "deadline_at": opp.deadline_at.isoformat() if opp.deadline_at else None,
                "deadline_has_time": opp.deadline_has_time,
                "is_rolling": opp.is_rolling,
                "compensation_text": opp.compensation_text,
                "eligibility": dict(opp.eligibility or {}),
                "eligibility_text": opp.eligibility_text,
                "skills": [oskill.skill.name for oskill in opp.opportunity_skills if oskill.skill],
                "application_url": opp.application_url,
                "source_url": opp.source_url,
                "source_name": opp.primary_source.name if opp.primary_source else None,
                "source_trust": row.source_trust,
                "source_classification": row.source_classification,
                "opportunity_status": row.opportunity_status,
                "link_status": row.link_status,
                "link_http_status": row.link_http_status,
                "link_redirect_url": row.link_redirect_url,
                "link_checked_at": (
                    row.link_checked_at.isoformat() if row.link_checked_at else None
                ),
                "category_assessment": row.category_assessment,
                "audience_relevance": row.audience_relevance,
                "geographic_accuracy": row.geographic_accuracy,
                "eligibility_quality": row.eligibility_quality,
                "deadline_quality": row.deadline_quality,
                "duplicate_status": row.duplicate_status,
                "duplicate_candidate_id": (
                    str(sub.duplicate_candidate_id) if sub and sub.duplicate_candidate_id else None
                ),
                "duplicate_recommendation": row.duplicate_recommendation,
                "risk_level": row.risk_level,
                "risk_indicators": list(row.risk_indicators or []),
                "quality_score": row.quality_score,
                "score_band": row.score_band,
                "score_breakdown": dict(row.score_breakdown or {}),
                "audit_status": row.audit_status,
                "recommended_action": row.recommended_action,
                "warnings": list(row.warnings or []),
                "correction_proposals": list(row.correction_proposals or []),
                "audited_at": row.audited_at.isoformat() if row.audited_at else None,
            }
        )
    export_items.sort(key=lambda item: (-item["quality_score"], item["opportunity_id"]))
    return export_items


def render_audit_export_json(db: Session) -> str:
    """Serialize deterministic PII-free JSON inventory of all audited opportunities."""
    items = build_pii_free_export_rows(db)
    payload = {
        "schema_version": AUDIT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_opportunities": len(items),
        "opportunities": items,
    }
    return json.dumps(payload, indent=2, default=str)


def render_audit_export_csv(db: Session) -> str:
    """Serialize deterministic PII-free CSV review sheet of all audited opportunities."""
    items = build_pii_free_export_rows(db)
    buf = io.StringIO()
    fieldnames = [
        "opportunity_id",
        "title",
        "organization",
        "category",
        "verification_status",
        "geographic_scope",
        "country",
        "location",
        "source_name",
        "source_trust",
        "opportunity_status",
        "link_status",
        "link_http_status",
        "eligibility_quality",
        "deadline_quality",
        "deadline_at",
        "duplicate_status",
        "duplicate_recommendation",
        "risk_level",
        "risk_indicators",
        "quality_score",
        "audit_status",
        "recommended_action",
        "proposed_correction_fields",
        "warnings",
        "application_url",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for item in items:
        writer.writerow(
            {
                "opportunity_id": item["opportunity_id"],
                "title": item["title"],
                "organization": item["organization"],
                "category": item["category"],
                "verification_status": item["verification_status"],
                "geographic_scope": item["geographic_scope"],
                "country": item["country"] or "",
                "location": item["location"] or "",
                "source_name": item["source_name"] or "",
                "source_trust": item["source_trust"],
                "opportunity_status": item["opportunity_status"],
                "link_status": item["link_status"],
                "link_http_status": item["link_http_status"] or "",
                "eligibility_quality": item["eligibility_quality"],
                "deadline_quality": item["deadline_quality"],
                "deadline_at": item["deadline_at"] or "",
                "duplicate_status": item["duplicate_status"],
                "duplicate_recommendation": item["duplicate_recommendation"] or "",
                "risk_level": item["risk_level"],
                "risk_indicators": "; ".join(item["risk_indicators"]),
                "quality_score": item["quality_score"],
                "audit_status": item["audit_status"],
                "recommended_action": item["recommended_action"],
                "proposed_correction_fields": "; ".join(
                    c["field"] for c in item["correction_proposals"]
                ),
                "warnings": " | ".join(item["warnings"]),
                "application_url": item["application_url"],
            }
        )
    return buf.getvalue()
