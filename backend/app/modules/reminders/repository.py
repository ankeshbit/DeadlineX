"""PostgreSQL queries for reminder scheduling, deadlines, calendar aggregations, and firing."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.applications.models import Application
from app.modules.opportunities.models import Opportunity
from app.modules.profiles.models import UserProfile
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity


def lock_user_profile(db: Session, *, user_id: UUID) -> UserProfile | None:
    """Acquire row lock on UserProfile to serialize reminder reconciliation per user."""
    return db.scalar(select(UserProfile).where(UserProfile.user_id == user_id).with_for_update())


def get_user_saved_and_application_opportunity_ids(
    db: Session,
    *,
    user_id: UUID,
) -> set[UUID]:
    """Return union of saved and tracked opportunity IDs owned by user_id."""
    saved_ids = set(
        db.scalars(
            select(SavedOpportunity.opportunity_id).where(SavedOpportunity.user_id == user_id)
        ).all()
    )
    app_ids = set(
        db.scalars(select(Application.opportunity_id).where(Application.user_id == user_id)).all()
    )
    scheduled_ids = set(
        db.scalars(
            select(Reminder.opportunity_id).where(
                Reminder.user_id == user_id,
                Reminder.status == "scheduled",
            )
        ).all()
    )
    return saved_ids | app_ids | scheduled_ids


def get_reminders_for_user_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> list[Reminder]:
    """Return all reminders for (user_id, opportunity_id) ordered by creation."""
    return list(
        db.scalars(
            select(Reminder)
            .where(
                Reminder.user_id == user_id,
                Reminder.opportunity_id == opportunity_id,
            )
            .order_by(Reminder.created_at.asc())
        ).all()
    )


def get_reminder_by_dedupe_key(db: Session, *, dedupe_key: str) -> Reminder | None:
    """Lookup existing reminder by unique dedupe_key."""
    return db.scalar(select(Reminder).where(Reminder.dedupe_key == dedupe_key))


def get_scheduled_reminders_for_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
) -> list[Reminder]:
    """Return all active scheduled reminders across users for an opportunity."""
    return list(
        db.scalars(
            select(Reminder)
            .where(
                Reminder.opportunity_id == opportunity_id,
                Reminder.status == "scheduled",
            )
            .with_for_update()
        ).all()
    )


def get_affected_user_ids_for_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
) -> set[UUID]:
    """Return all users who have saved, applied to, or have scheduled reminders on opp."""
    saved_users = set(
        db.scalars(
            select(SavedOpportunity.user_id).where(
                SavedOpportunity.opportunity_id == opportunity_id
            )
        ).all()
    )
    app_users = set(
        db.scalars(
            select(Application.user_id).where(Application.opportunity_id == opportunity_id)
        ).all()
    )
    rem_users = set(
        db.scalars(
            select(Reminder.user_id).where(
                Reminder.opportunity_id == opportunity_id,
                Reminder.status == "scheduled",
            )
        ).all()
    )
    return saved_users | app_users | rem_users


def claim_due_reminders(
    db: Session,
    *,
    now: datetime,
    limit: int = 100,
) -> list[Reminder]:
    """Select and lock scheduled reminders whose fire_at <= now without double-claiming."""
    return list(
        db.scalars(
            select(Reminder)
            .options(selectinload(Reminder.opportunity), selectinload(Reminder.user))
            .where(
                Reminder.status == "scheduled",
                Reminder.fire_at <= now,
            )
            .order_by(Reminder.fire_at.asc(), Reminder.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
    )


def list_user_reminders(
    db: Session,
    *,
    user_id: UUID,
    status_filter: str | None = None,
    opportunity_id: UUID | None = None,
    kind: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Reminder], int]:
    """List owned reminders with opportunity eager-loaded."""
    conditions = [Reminder.user_id == user_id]
    if status_filter is not None:
        conditions.append(Reminder.status == status_filter)
    if opportunity_id is not None:
        conditions.append(Reminder.opportunity_id == opportunity_id)
    if kind is not None:
        conditions.append(Reminder.kind == kind)

    total = int(db.scalar(select(func.count(Reminder.id)).where(and_(*conditions))) or 0)
    rows = list(
        db.scalars(
            select(Reminder)
            .options(selectinload(Reminder.opportunity).selectinload(Opportunity.category))
            .where(and_(*conditions))
            .order_by(
                (Reminder.status == "scheduled").desc(),
                Reminder.fire_at.asc(),
                Reminder.created_at.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def get_owned_reminder(
    db: Session,
    *,
    user_id: UUID,
    reminder_id: UUID,
    for_update: bool = False,
) -> Reminder | None:
    """Return owned Reminder by primary key and user_id."""
    stmt = (
        select(Reminder)
        .options(selectinload(Reminder.opportunity).selectinload(Opportunity.category))
        .where(Reminder.id == reminder_id, Reminder.user_id == user_id)
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_user_saved_and_tracked_entries(
    db: Session,
    *,
    user_id: UUID,
) -> tuple[dict[UUID, SavedOpportunity], dict[UUID, Application], dict[UUID, Opportunity]]:
    """Load all non-archived saved & tracked opportunities for user_id cleanly in 3 queries."""
    saved_rows = db.scalars(
        select(SavedOpportunity).where(SavedOpportunity.user_id == user_id)
    ).all()
    app_rows = db.scalars(select(Application).where(Application.user_id == user_id)).all()

    saved_map = {row.opportunity_id: row for row in saved_rows}
    app_map = {row.opportunity_id: row for row in app_rows}
    all_opp_ids = set(saved_map.keys()) | set(app_map.keys())

    opps_map: dict[UUID, Opportunity] = {}
    if all_opp_ids:
        opp_rows = db.scalars(
            select(Opportunity)
            .options(selectinload(Opportunity.category))
            .where(
                Opportunity.id.in_(all_opp_ids),
                Opportunity.archived_at.is_(None),
                Opportunity.verification_status.in_(("verified", "reported", "expired")),
            )
        ).all()
        opps_map = {opp.id: opp for opp in opp_rows}

    return saved_map, app_map, opps_map


def get_reminder_rollup_by_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_ids: set[UUID],
) -> dict[UUID, list[Reminder]]:
    """Batch-load reminders for user_id keyed by opportunity_id."""
    if not opportunity_ids:
        return {}
    rows = db.scalars(
        select(Reminder)
        .where(
            Reminder.user_id == user_id,
            Reminder.opportunity_id.in_(opportunity_ids),
        )
        .order_by(Reminder.fire_at.asc())
    ).all()
    grouped: dict[UUID, list[Reminder]] = {}
    for row in rows:
        grouped.setdefault(row.opportunity_id, []).append(row)
    return grouped


def find_verified_expired_opportunities(db: Session, *, now: datetime) -> list[Opportunity]:
    """Return active verified/reported opportunities whose fixed deadline has passed."""
    return list(
        db.scalars(
            select(Opportunity).where(
                Opportunity.archived_at.is_(None),
                Opportunity.verification_status.in_(("verified", "reported")),
                Opportunity.is_rolling.is_(False),
                Opportunity.deadline_at.is_not(None),
                Opportunity.deadline_at <= now,
            )
        ).all()
    )


def find_stale_non_applied_applications(db: Session, *, opportunity_id: UUID) -> list[Application]:
    """Return interested/saved/preparing applications for an expired opportunity."""
    return list(
        db.scalars(
            select(Application).where(
                Application.opportunity_id == opportunity_id,
                Application.status.in_(("interested", "saved", "preparing")),
            )
        ).all()
    )
