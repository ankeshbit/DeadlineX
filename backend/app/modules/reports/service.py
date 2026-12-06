"""Service layer for user reporting, moderation workflows, audit logs, and trust rules."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.time import utcnow
from app.modules.admin.repository import create_audit_log
from app.modules.matching import service as matching_service
from app.modules.notifications import repository as notif_repository
from app.modules.notifications.service import build_notification_dedupe_key
from app.modules.opportunities import presenters as opp_presenters
from app.modules.opportunities import repository as opp_repository
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import (
    ACTIVE_REPORT_STATUSES,
    SCAM_REPORT_REASONS,
    Opportunity,
    OpportunityReport,
)
from app.modules.opportunities.schemas import VerificationStatusLiteral
from app.modules.reminders import service as reminders_service
from app.modules.reports import repository
from app.modules.reports.schemas import (
    AdminReportDetailOut,
    AdminReportDismissIn,
    AdminReportListOut,
    AdminReportOpportunitySnippetOut,
    AdminReportOut,
    AdminReportResolveIn,
    AdminReportStatusIn,
    AdminReportSummaryOut,
    ReportCreateIn,
    ReportListOut,
    ReportOut,
    ReportSortLiteral,
    ReportStatusLiteral,
)

logger = logging.getLogger(__name__)

_HIDE_OPPORTUNITY_RESOLUTIONS = frozenset(
    {"opportunity_hidden", "opportunity_rejected", "duplicate_confirmed"}
)


def _to_report_out(report: OpportunityReport, opp: Opportunity) -> ReportOut:
    return ReportOut(
        id=report.id,
        opportunity_id=report.opportunity_id,
        opportunity_title=opp.title,
        opportunity_organization=opp.organization,
        opportunity_status=cast(VerificationStatusLiteral, opp.verification_status),
        reason=report.reason,
        description=report.details,
        evidence_url=report.evidence_url,
        status=cast(ReportStatusLiteral, report.status),
        resolution=report.resolution,
        created_at=report.created_at,
        updated_at=report.updated_at,
        resolved_at=report.resolved_at,
    )


def _to_admin_report_out(
    report: OpportunityReport,
    opp: Opportunity,
    reporter_email: str | None,
    *,
    distinct_active_reporters: int,
) -> AdminReportOut:
    return AdminReportOut(
        id=report.id,
        opportunity_id=report.opportunity_id,
        reporter_id=report.reporter_id,
        reporter_email=reporter_email,
        reason=report.reason,
        description=report.details,
        evidence_url=report.evidence_url,
        status=cast(ReportStatusLiteral, report.status),
        resolution=report.resolution,
        admin_notes=report.admin_notes,
        assigned_admin_id=report.assigned_admin_id,
        resolved_by=report.resolved_by,
        resolved_at=report.resolved_at,
        created_at=report.created_at,
        updated_at=report.updated_at,
        distinct_active_reporters=distinct_active_reporters,
        opportunity=AdminReportOpportunitySnippetOut(
            id=opp.id,
            title=opp.title,
            organization=opp.organization,
            verification_status=cast(VerificationStatusLiteral, opp.verification_status),
            deadline_at=opp.deadline_at,
            application_url=opp.application_url,
            version=opp.version,
        ),
    )


def _notify_reporter_outcome_safe(
    db: Session,
    *,
    report: OpportunityReport,
    opp: Opportunity,
    now: datetime,
) -> None:
    """Create a best-effort in-app notification for a resolved/dismissed report."""
    if report.reporter_id is None or report.status not in ("resolved", "dismissed"):
        return

    outcome_label = (
        f"resolved ({report.resolution.replace('_', ' ')})" if report.resolution else report.status
    )
    title = f"Report update: {opp.title}"
    body = f"Your report regarding '{opp.title}' by {opp.organization} was {outcome_label}."
    dedupe_key = build_notification_dedupe_key("report_outcome", report.id, report.status)
    try:
        with db.begin_nested():
            if notif_repository.is_channel_enabled(
                db,
                user_id=report.reporter_id,
                notif_type="system",
                channel="in_app",
            ):
                notif_repository.insert_notification_idempotent(
                    db,
                    user_id=report.reporter_id,
                    notif_type="system",
                    title=title,
                    body=body,
                    data={
                        "kind": "report_moderation",
                        "report_id": str(report.id),
                        "opportunity_id": str(opp.id),
                        "status": report.status,
                        "resolution": report.resolution,
                    },
                    channel="in_app",
                    status="sent",
                    dedupe_key=dedupe_key,
                    scheduled_for=now,
                    sent_at=now,
                    now=now,
                )
    except Exception:
        logger.warning(
            "Unable to enqueue reporter notification; keeping moderation state",
            extra={"report_id": str(report.id)},
            exc_info=True,
        )


def reconcile_opportunity_trust_state_in_tx(
    db: Session,
    *,
    opp: Opportunity,
    actor_user_id: UUID | None,
    now: datetime,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Apply DEC-003 & P4-01 automatic trust transitions under row lock on Opportunity."""
    if opp.archived_at is not None or opp.verification_status not in ("verified", "reported"):
        return

    has_active_scam, distinct_non_scam = repository.get_active_report_counts_for_opportunity(
        db, opportunity_id=opp.id
    )

    if has_active_scam:
        from_status = opp.verification_status
        if from_status != "reported":
            opp.verification_status = "reported"
            opp.version += 1
            opp.updated_at = now
            opp_repository.add_verification_entry(
                db,
                opportunity_id=opp.id,
                actor_user_id=actor_user_id,
                action="reported",
                from_status=from_status,
                to_status="reported",
                reason="Verified user filed scam/fraud report; hidden pending moderation",
            )
            create_audit_log(
                db,
                actor_user_id=actor_user_id,
                action="opportunity.reported_scam_hidden",
                entity_type="opportunity",
                entity_id=opp.id,
                before={"verification_status": from_status},
                after={"verification_status": "reported"},
                ip=ip,
                user_agent=user_agent,
            )
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=opp.id,
            reason="Opportunity hidden pending scam report review",
            now=now,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=opp.id)
        return

    if distinct_non_scam >= 2:
        if opp.verification_status != "reported":
            from_status = opp.verification_status
            opp.verification_status = "reported"
            opp.version += 1
            opp.updated_at = now
            opp_repository.add_verification_entry(
                db,
                opportunity_id=opp.id,
                actor_user_id=actor_user_id,
                action="reported",
                from_status=from_status,
                to_status="reported",
                reason=(
                    f"{distinct_non_scam} distinct users filed active reports; "
                    "kept visible with warning badge"
                ),
            )
            create_audit_log(
                db,
                actor_user_id=actor_user_id,
                action="opportunity.marked_reported",
                entity_type="opportunity",
                entity_id=opp.id,
                before={"verification_status": from_status},
                after={
                    "verification_status": "reported",
                    "distinct_active_reporters": distinct_non_scam,
                },
                ip=ip,
                user_agent=user_agent,
            )
        return

    # Fewer than 2 distinct active non-scam reports and zero active scam reports:
    # clear temporary reported warning cleanly if opportunity was reported.
    if opp.verification_status == "reported":
        is_expired = opp.deadline_at is not None and opp.deadline_at <= now
        restored_status = "expired" if is_expired else "verified"
        opp.verification_status = restored_status
        if restored_status == "verified" and opp.published_at is None:
            opp.published_at = now
        opp.last_checked_at = now
        opp.version += 1
        opp.updated_at = now
        opp_repository.add_verification_entry(
            db,
            opportunity_id=opp.id,
            actor_user_id=actor_user_id,
            action="report_dismissed",
            from_status="reported",
            to_status=restored_status,
            reason="Active report threshold no longer met after moderation review",
        )
        create_audit_log(
            db,
            actor_user_id=actor_user_id,
            action="opportunity.warning_removed",
            entity_type="opportunity",
            entity_id=opp.id,
            before={"verification_status": "reported"},
            after={"verification_status": restored_status},
            ip=ip,
            user_agent=user_agent,
        )
        if restored_status == "verified":
            matching_service.refresh_matches_for_opportunity(db, opportunity_id=opp.id)
            reminders_service.reconcile_reminders_for_opportunity(
                db,
                opportunity_id=opp.id,
                reason="Opportunity restored after report moderation",
                now=now,
            )


def submit_opportunity_report(
    db: Session,
    *,
    opportunity_id: UUID,
    reporter_user_id: UUID,
    payload: ReportCreateIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ReportOut:
    """Create a user report safely with row lock, duplicate guard, audit log, and trust rules."""
    now = utcnow()
    opp = repository.get_reportable_opportunity(
        db,
        opportunity_id=opportunity_id,
        for_update=True,
    )
    if opp is None:
        raise NotFoundError("Opportunity not found")

    report = OpportunityReport(
        opportunity_id=opp.id,
        reporter_id=reporter_user_id,
        reason=payload.reason,
        details=payload.description,
        evidence_url=payload.evidence_url,
        status="open",
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(report)
            db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "You already have an active report for this reason on this opportunity",
            code="duplicate_report",
        ) from exc

    create_audit_log(
        db,
        actor_user_id=reporter_user_id,
        action="report.created",
        entity_type="opportunity_report",
        entity_id=report.id,
        before=None,
        after={
            "opportunity_id": str(opp.id),
            "reason": payload.reason,
            "has_evidence_url": payload.evidence_url is not None,
        },
        ip=ip,
        user_agent=user_agent,
    )

    reconcile_opportunity_trust_state_in_tx(
        db,
        opp=opp,
        actor_user_id=reporter_user_id,
        now=now,
        ip=ip,
        user_agent=user_agent,
    )
    db.commit()
    db.refresh(report)
    db.refresh(opp)
    return _to_report_out(report, opp)


def list_my_reports(
    db: Session,
    *,
    user_id: UUID,
    status_filter: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ReportListOut:
    """List reports owned strictly by the authenticated user."""
    rows, total = repository.list_reports_for_user(
        db,
        user_id=user_id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return ReportListOut(
        items=[_to_report_out(rep, opp) for rep, opp in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_admin_report_summary(db: Session) -> AdminReportSummaryOut:
    """Return moderation overview counters for admins."""
    return AdminReportSummaryOut(**repository.get_report_summary_metrics(db))


def list_admin_reports(
    db: Session,
    *,
    status_filter: str | None = None,
    reason: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    opportunity_id: UUID | None = None,
    q: str | None = None,
    sort: ReportSortLiteral = "priority",
    limit: int = 20,
    offset: int = 0,
) -> AdminReportListOut:
    """List filtered, priority-sorted reports for the admin moderation dashboard."""
    parsed_from = opp_presenters.parse_filter_boundary(
        date_from, end_of_day=False, field_name="date_from"
    )
    parsed_to = opp_presenters.parse_filter_boundary(date_to, end_of_day=True, field_name="date_to")
    rows, total = repository.list_admin_reports(
        db,
        status_filter=status_filter,
        reason=reason,
        date_from=parsed_from,
        date_to=parsed_to,
        opportunity_id=opportunity_id,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    counts_map = repository.get_active_reporter_counts_map(
        db,
        opportunity_ids=list({opp.id for _, opp, _ in rows}),
    )
    return AdminReportListOut(
        items=[
            _to_admin_report_out(
                rep,
                opp,
                email,
                distinct_active_reporters=counts_map.get(opp.id, 0),
            )
            for rep, opp, email in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_admin_report_detail(db: Session, *, report_id: UUID) -> AdminReportDetailOut:
    """Return full investigation details including opportunity history and sibling reports."""
    found = repository.get_admin_report_by_id(db, report_id=report_id)
    if found is None:
        raise NotFoundError("Report not found")
    rep, opp, reporter_email = found

    counts_map = repository.get_active_reporter_counts_map(db, opportunity_ids=[opp.id])
    distinct_count = counts_map.get(opp.id, 0)
    siblings = repository.list_active_sibling_reports(
        db, opportunity_id=opp.id, exclude_report_id=rep.id
    )
    opp_detail = opp_service.get_admin_opportunity_detail(db, opportunity_id=opp.id)

    base = _to_admin_report_out(
        rep,
        opp,
        reporter_email,
        distinct_active_reporters=distinct_count,
    )
    return AdminReportDetailOut(
        **base.model_dump(),
        opportunity_detail=opp_detail,
        sibling_active_reports=[
            _to_admin_report_out(
                s_rep,
                s_opp,
                s_email,
                distinct_active_reporters=distinct_count,
            )
            for s_rep, s_opp, s_email in siblings
        ],
    )


def update_admin_report_status(
    db: Session,
    *,
    report_id: UUID,
    admin_user_id: UUID,
    payload: AdminReportStatusIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AdminReportOut:
    """Transition an open/under_review report status and update internal moderation notes."""
    found = repository.get_admin_report_by_id(db, report_id=report_id, for_update=True)
    if found is None:
        raise NotFoundError("Report not found")
    report, opp, reporter_email = found

    if report.status not in ACTIVE_REPORT_STATUSES:
        raise ConflictError(
            "Closed reports cannot be moved back to review", code="invalid_transition"
        )

    now = utcnow()
    old_status = report.status
    report.status = payload.status
    if payload.assign_to_me:
        report.assigned_admin_id = admin_user_id
    if payload.admin_notes is not None:
        report.admin_notes = payload.admin_notes
    report.updated_at = now

    create_audit_log(
        db,
        actor_user_id=admin_user_id,
        action="report.marked_under_review"
        if payload.status == "under_review"
        else "report.reopened_review",
        entity_type="opportunity_report",
        entity_id=report.id,
        before={"status": old_status},
        after={"status": report.status, "assigned_admin_id": str(admin_user_id)},
        ip=ip,
        user_agent=user_agent,
    )
    db.commit()
    counts_map = repository.get_active_reporter_counts_map(db, opportunity_ids=[opp.id])
    return _to_admin_report_out(
        report,
        opp,
        reporter_email,
        distinct_active_reporters=counts_map.get(opp.id, 0),
    )


def resolve_admin_report(
    db: Session,
    *,
    report_id: UUID,
    admin_user_id: UUID,
    payload: AdminReportResolveIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AdminReportDetailOut:
    """Resolve an active report with optional opportunity correction/expiry/hiding."""
    found = repository.get_admin_report_by_id(db, report_id=report_id, for_update=True)
    if found is None:
        raise NotFoundError("Report not found")
    report, opp, _reporter_email = found

    if report.status not in ACTIVE_REPORT_STATUSES:
        raise ConflictError(
            "Report has already been resolved or dismissed", code="invalid_transition"
        )

    locked_opp = db.scalar(select(Opportunity).where(Opportunity.id == opp.id).with_for_update())
    assert locked_opp is not None

    now = utcnow()
    old_report_status = report.status

    if payload.opportunity_correction is not None:
        _out_corr, changes = opp_service.update_opportunity_by_admin(
            db,
            opportunity_id=locked_opp.id,
            admin_user_id=admin_user_id,
            payload=payload.opportunity_correction,
        )
        if changes:
            create_audit_log(
                db,
                actor_user_id=admin_user_id,
                action="opportunity.corrected",
                entity_type="opportunity",
                entity_id=locked_opp.id,
                before={k: v["old"] for k, v in changes.items()},
                after={k: v["new"] for k, v in changes.items()},
                ip=ip,
                user_agent=user_agent,
            )
            matching_service.refresh_matches_for_opportunity(db, opportunity_id=locked_opp.id)
            if changes.keys() & {"deadline_at", "deadline_has_time", "is_rolling"}:
                reminders_service.reconcile_reminders_for_opportunity(
                    db,
                    opportunity_id=locked_opp.id,
                    reason="Admin corrected reported opportunity deadline",
                    notify_deadline_change="deadline_at" in changes,
                    now=now,
                )
        db.refresh(locked_opp)

    if (
        payload.resolution in _HIDE_OPPORTUNITY_RESOLUTIONS
        and locked_opp.verification_status != "rejected"
    ):
        prev_status = locked_opp.verification_status
        locked_opp.verification_status = "rejected"
        locked_opp.updated_by = admin_user_id
        locked_opp.version += 1
        locked_opp.updated_at = now
        reason_text = payload.admin_notes or f"Moderation action: {payload.resolution}"
        opp_repository.add_verification_entry(
            db,
            opportunity_id=locked_opp.id,
            actor_user_id=admin_user_id,
            action="rejected",
            from_status=prev_status,
            to_status="rejected",
            reason=reason_text,
        )
        audit_action = (
            "opportunity.hidden_scam"
            if payload.resolution == "opportunity_hidden" or report.reason in SCAM_REPORT_REASONS
            else "opportunity.rejected_by_moderation"
        )
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action=audit_action,
            entity_type="opportunity",
            entity_id=locked_opp.id,
            before={"verification_status": prev_status},
            after={"verification_status": "rejected", "resolution": payload.resolution},
            ip=ip,
            user_agent=user_agent,
        )
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=locked_opp.id,
            reason="Opportunity removed following moderation review",
            now=now,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=locked_opp.id)
    elif (
        payload.resolution == "opportunity_expired" and locked_opp.verification_status != "expired"
    ):
        prev_status = locked_opp.verification_status
        locked_opp.verification_status = "expired"
        locked_opp.updated_by = admin_user_id
        locked_opp.version += 1
        locked_opp.updated_at = now
        opp_repository.add_verification_entry(
            db,
            opportunity_id=locked_opp.id,
            actor_user_id=admin_user_id,
            action="expired",
            from_status=prev_status,
            to_status="expired",
            reason=payload.admin_notes or "Marked expired following report review",
        )
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.expired_by_moderation",
            entity_type="opportunity",
            entity_id=locked_opp.id,
            before={"verification_status": prev_status},
            after={"verification_status": "expired"},
            ip=ip,
            user_agent=user_agent,
        )
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=locked_opp.id,
            reason="Opportunity marked expired by moderation",
            now=now,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=locked_opp.id)

    closed_reports: list[OpportunityReport] = [report]
    report.status = "resolved"
    report.resolution = payload.resolution
    if payload.admin_notes is not None:
        report.admin_notes = payload.admin_notes
    report.assigned_admin_id = report.assigned_admin_id or admin_user_id
    report.resolved_by = admin_user_id
    report.resolved_at = now
    report.updated_at = now

    if payload.resolve_sibling_reports:
        siblings = repository.list_active_sibling_reports(
            db, opportunity_id=locked_opp.id, exclude_report_id=report.id
        )
        for s_rep, _s_opp, _s_email in siblings:
            s_rep.status = "resolved"
            s_rep.resolution = payload.resolution
            if payload.admin_notes is not None and not s_rep.admin_notes:
                s_rep.admin_notes = payload.admin_notes
            s_rep.assigned_admin_id = s_rep.assigned_admin_id or admin_user_id
            s_rep.resolved_by = admin_user_id
            s_rep.resolved_at = now
            s_rep.updated_at = now
            closed_reports.append(s_rep)

    create_audit_log(
        db,
        actor_user_id=admin_user_id,
        action="report.resolved",
        entity_type="opportunity_report",
        entity_id=report.id,
        before={"status": old_report_status},
        after={
            "status": "resolved",
            "resolution": payload.resolution,
            "opportunity_id": str(locked_opp.id),
            "siblings_resolved": len(closed_reports) - 1,
        },
        ip=ip,
        user_agent=user_agent,
    )

    reconcile_opportunity_trust_state_in_tx(
        db,
        opp=locked_opp,
        actor_user_id=admin_user_id,
        now=now,
        ip=ip,
        user_agent=user_agent,
    )
    db.flush()

    for closed in closed_reports:
        _notify_reporter_outcome_safe(db, report=closed, opp=locked_opp, now=now)

    db.commit()
    return get_admin_report_detail(db, report_id=report.id)


def dismiss_admin_report(
    db: Session,
    *,
    report_id: UUID,
    admin_user_id: UUID,
    payload: AdminReportDismissIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AdminReportDetailOut:
    """Dismiss a report cleanly and restore listing visibility if warning threshold drops."""
    found = repository.get_admin_report_by_id(db, report_id=report_id, for_update=True)
    if found is None:
        raise NotFoundError("Report not found")
    report, opp, _reporter_email = found

    if report.status not in ACTIVE_REPORT_STATUSES:
        raise ConflictError(
            "Report has already been resolved or dismissed", code="invalid_transition"
        )

    locked_opp = db.scalar(select(Opportunity).where(Opportunity.id == opp.id).with_for_update())
    assert locked_opp is not None

    now = utcnow()
    old_status = report.status
    closed_reports: list[OpportunityReport] = [report]

    report.status = "dismissed"
    report.resolution = payload.resolution
    if payload.admin_notes is not None:
        report.admin_notes = payload.admin_notes
    report.assigned_admin_id = report.assigned_admin_id or admin_user_id
    report.resolved_by = admin_user_id
    report.resolved_at = now
    report.updated_at = now

    if payload.dismiss_sibling_reports:
        siblings = repository.list_active_sibling_reports(
            db, opportunity_id=locked_opp.id, exclude_report_id=report.id
        )
        for s_rep, _s_opp, _s_email in siblings:
            s_rep.status = "dismissed"
            s_rep.resolution = payload.resolution
            if payload.admin_notes is not None and not s_rep.admin_notes:
                s_rep.admin_notes = payload.admin_notes
            s_rep.assigned_admin_id = s_rep.assigned_admin_id or admin_user_id
            s_rep.resolved_by = admin_user_id
            s_rep.resolved_at = now
            s_rep.updated_at = now
            closed_reports.append(s_rep)

    create_audit_log(
        db,
        actor_user_id=admin_user_id,
        action="report.dismissed",
        entity_type="opportunity_report",
        entity_id=report.id,
        before={"status": old_status},
        after={
            "status": "dismissed",
            "resolution": payload.resolution,
            "opportunity_id": str(locked_opp.id),
        },
        ip=ip,
        user_agent=user_agent,
    )

    reconcile_opportunity_trust_state_in_tx(
        db,
        opp=locked_opp,
        actor_user_id=admin_user_id,
        now=now,
        ip=ip,
        user_agent=user_agent,
    )
    db.flush()

    for closed in closed_reports:
        _notify_reporter_outcome_safe(db, report=closed, opp=locked_opp, now=now)

    db.commit()
    return get_admin_report_detail(db, report_id=report.id)
