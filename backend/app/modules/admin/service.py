"""Transactional orchestration for administrative opportunity publishing and audit logging."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.admin.repository import create_audit_log
from app.modules.matching import service as matching_service
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.schemas import (
    AdminOpportunityDetailOut,
    AdminOpportunityListOut,
    AdminOpportunityOut,
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunityRejectIn,
    OpportunityUpdateIn,
)
from app.modules.reminders import service as reminders_service


def list_opportunities(
    db: Session,
    *,
    status_filter: str | None = None,
    q: str | None = None,
    sort: Literal["confidence", "newest", "deadline"] = "newest",
    limit: int = 20,
    offset: int = 0,
) -> AdminOpportunityListOut:
    """List opportunities for the administrative queue."""
    return opp_service.list_admin_opportunities(
        db,
        status_filter=status_filter,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )


def get_opportunity_detail(
    db: Session,
    *,
    opportunity_id: UUID,
) -> AdminOpportunityDetailOut:
    """Fetch an opportunity and its verification history for admin preview/edit."""
    return opp_service.get_admin_opportunity_detail(db, opportunity_id=opportunity_id)


def create_opportunity(
    db: Session,
    *,
    admin_user_id: UUID,
    payload: OpportunityCreateIn,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AdminOpportunityOut:
    """Create a manual opportunity and append an immutable audit log entry."""
    try:
        out, after_summary = opp_service.create_opportunity_by_admin(
            db,
            admin_user_id=admin_user_id,
            payload=payload,
        )
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.created",
            entity_type="opportunity",
            entity_id=out.id,
            before=None,
            after=after_summary,
            ip=ip,
            user_agent=user_agent,
        )
        from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

        refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


def update_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityUpdateIn,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
    refresh_audit: bool = True,
) -> AdminOpportunityOut:
    """Update an opportunity with optimistic concurrency and audit logging."""
    try:
        out, changes = opp_service.update_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            payload=payload,
        )
        if changes:
            create_audit_log(
                db,
                actor_user_id=admin_user_id,
                action="opportunity.edited",
                entity_type="opportunity",
                entity_id=out.id,
                before={k: v["old"] for k, v in changes.items()},
                after={k: v["new"] for k, v in changes.items()},
                ip=ip,
                user_agent=user_agent,
            )
            matching_service.refresh_matches_for_opportunity(db, opportunity_id=out.id)
            if changes.keys() & {"deadline_at", "deadline_has_time", "is_rolling"}:
                reminders_service.reconcile_reminders_for_opportunity(
                    db,
                    opportunity_id=out.id,
                    reason="Admin updated opportunity deadline",
                    notify_deadline_change="deadline_at" in changes,
                )
            if refresh_audit:
                from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

                refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        if commit:
            db.commit()
        return out
    except Exception:
        if commit:
            db.rollback()
        raise


def approve_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityApproveIn,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
    refresh_audit: bool = True,
) -> AdminOpportunityOut:
    """Approve and publish an opportunity with submission sync and immutable audit logging."""
    from sqlalchemy import select

    from app.core.time import utcnow
    from app.modules.opportunities.models import OpportunitySubmission

    try:
        out, details = opp_service.approve_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            payload=payload,
        )
        linked_subs = db.scalars(
            select(OpportunitySubmission).where(
                OpportunitySubmission.opportunity_id == opportunity_id,
                OpportunitySubmission.status == "pending",
            )
        ).all()
        now = utcnow()
        for sub in linked_subs:
            sub.status = "accepted"
            sub.reviewed_by = admin_user_id
            sub.reviewed_at = now
            if payload.note:
                sub.notes = payload.note
            sub.updated_at = now
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.approved",
            entity_type="opportunity",
            entity_id=out.id,
            before={"verification_status": details["from_status"]},
            after={"verification_status": details["to_status"], "note": details["note"]},
            ip=ip,
            user_agent=user_agent,
        )
        matching_service.refresh_matches_for_opportunity(db, opportunity_id=out.id)
        if refresh_audit:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        if commit:
            db.commit()
        return out
    except Exception:
        if commit:
            db.rollback()
        raise


def reject_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    payload: OpportunityRejectIn,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
    refresh_audit: bool = True,
) -> AdminOpportunityOut:
    """Reject an opportunity with required reason, submission sync, and audit logging."""
    from sqlalchemy import select

    from app.core.time import utcnow
    from app.modules.opportunities.models import OpportunitySubmission

    try:
        out, details = opp_service.reject_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            payload=payload,
        )
        linked_subs = db.scalars(
            select(OpportunitySubmission).where(
                OpportunitySubmission.opportunity_id == opportunity_id,
                OpportunitySubmission.status == "pending",
            )
        ).all()
        now = utcnow()
        for sub in linked_subs:
            sub.status = "rejected"
            sub.notes = details["reason"]
            sub.reviewed_by = admin_user_id
            sub.reviewed_at = now
            sub.updated_at = now
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.rejected",
            entity_type="opportunity",
            entity_id=out.id,
            before={"verification_status": details["from_status"]},
            after={"verification_status": details["to_status"], "reason": details["reason"]},
            ip=ip,
            user_agent=user_agent,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=out.id)
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=out.id,
            reason=f"Opportunity rejected: {details['reason']}",
        )
        if refresh_audit:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        if commit:
            db.commit()
        return out
    except Exception:
        if commit:
            db.rollback()
        raise


def expire_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    version: int,
    reason: str,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
    refresh_audit: bool = True,
) -> AdminOpportunityOut:
    """Mark an opportunity expired with audit log, match removal, and reminder cancellation."""
    from sqlalchemy import select

    from app.modules.opportunities.models import OpportunitySubmission

    try:
        out, details = opp_service.expire_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            version=version,
            reason=reason,
        )
        linked_subs = db.scalars(
            select(OpportunitySubmission).where(
                OpportunitySubmission.opportunity_id == opportunity_id,
                OpportunitySubmission.status == "pending",
            )
        ).all()
        for sub in linked_subs:
            sub.status = "rejected"
            sub.notes = f"Expired: {reason}"
            sub.reviewed_by = admin_user_id
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.expired",
            entity_type="opportunity",
            entity_id=out.id,
            before={"verification_status": details["from_status"]},
            after={"verification_status": details["to_status"], "reason": details["reason"]},
            ip=ip,
            user_agent=user_agent,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=out.id)
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=out.id,
            reason=f"Opportunity expired: {details['reason']}",
        )
        if refresh_audit:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        if commit:
            db.commit()
        return out
    except Exception:
        if commit:
            db.rollback()
        raise


def mark_opportunity_duplicate(
    db: Session,
    *,
    opportunity_id: UUID,
    admin_user_id: UUID,
    version: int,
    duplicate_of_opportunity_id: UUID,
    reason: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    commit: bool = True,
    refresh_audit: bool = True,
) -> AdminOpportunityOut:
    """Link an opportunity duplicate with audit log, submission sync, and reminder cancellation."""
    from sqlalchemy import select

    from app.modules.opportunities.models import OpportunitySubmission

    try:
        out, details = opp_service.mark_duplicate_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            version=version,
            duplicate_of_opportunity_id=duplicate_of_opportunity_id,
            reason=reason,
        )
        linked_subs = db.scalars(
            select(OpportunitySubmission).where(
                OpportunitySubmission.opportunity_id == opportunity_id,
                OpportunitySubmission.status == "pending",
            )
        ).all()
        for sub in linked_subs:
            sub.status = "duplicate"
            sub.duplicate_candidate_id = duplicate_of_opportunity_id
            sub.notes = details["reason"]
            sub.reviewed_by = admin_user_id
        create_audit_log(
            db,
            actor_user_id=admin_user_id,
            action="opportunity.marked_duplicate",
            entity_type="opportunity",
            entity_id=out.id,
            before={"verification_status": details["from_status"]},
            after={
                "verification_status": details["to_status"],
                "duplicate_of_id": details["duplicate_of_id"],
                "reason": details["reason"],
            },
            ip=ip,
            user_agent=user_agent,
        )
        matching_service.remove_matches_for_opportunity(db, opportunity_id=out.id)
        reminders_service.cancel_reminders_for_opportunity(
            db,
            opportunity_id=out.id,
            reason=f"Opportunity marked duplicate: {details['reason']}",
        )
        if refresh_audit:
            from app.modules.audit.service import refresh_single_opportunity_audit_in_tx

            refresh_single_opportunity_audit_in_tx(db, opportunity_id=out.id)
        if commit:
            db.commit()
        return out
    except Exception:
        if commit:
            db.rollback()
        raise
