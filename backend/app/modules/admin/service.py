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
        db.commit()
        return out
    except Exception:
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
) -> AdminOpportunityOut:
    """Approve and publish an opportunity with audit logging."""
    try:
        out, details = opp_service.approve_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            payload=payload,
        )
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
        db.commit()
        return out
    except Exception:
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
) -> AdminOpportunityOut:
    """Reject an opportunity with required reason and audit logging."""
    try:
        out, details = opp_service.reject_opportunity_by_admin(
            db,
            opportunity_id=opportunity_id,
            admin_user_id=admin_user_id,
            payload=payload,
        )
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
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise
