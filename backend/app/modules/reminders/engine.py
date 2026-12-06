"""Pure deterministic rules for reminder eligibility, DEC-004 fire times, and dedupe keys."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime

from app.core.time import IST_ZONE, compute_reminder_fire_at, validate_iana_timezone

ACTIVE_OPPORTUNITY_STATUSES: frozenset[str] = frozenset({"verified", "reported"})
ELIGIBLE_APPLICATION_STATUSES: frozenset[str] = frozenset(
    {"interested", "saved", "preparing", "applied", "shortlisted", "interviewing"}
)
TERMINAL_APPLICATION_STATUSES: frozenset[str] = frozenset({"selected", "rejected", "expired"})


@dataclass(frozen=True, slots=True)
class SourceEligibilityResult:
    """Whether an opportunity should currently carry auto-scheduled reminders for a user."""

    eligible: bool
    source_type: str | None  # 'application' | 'saved' | None
    reason: str


def evaluate_reminder_source_eligibility(
    *,
    archived_at: datetime | None,
    verification_status: str,
    deadline_at: datetime | None,
    is_rolling: bool,
    reminders_enabled: bool,
    remind_saved_opportunities: bool,
    remind_tracked_applications: bool,
    is_saved: bool,
    application_status: str | None,
    now: datetime,
) -> SourceEligibilityResult:
    """Determine strictly if an opportunity is eligible for scheduled default reminders."""
    if archived_at is not None:
        return SourceEligibilityResult(False, None, "Opportunity is archived")
    if verification_status not in ACTIVE_OPPORTUNITY_STATUSES:
        return SourceEligibilityResult(
            False, None, f"Opportunity status is '{verification_status}'"
        )
    if is_rolling or deadline_at is None:
        return SourceEligibilityResult(False, None, "Opportunity has no fixed deadline")
    if deadline_at <= now:
        return SourceEligibilityResult(False, None, "Opportunity deadline has passed")
    if not reminders_enabled:
        return SourceEligibilityResult(False, None, "Reminders disabled by user preference")

    if application_status is not None and application_status in TERMINAL_APPLICATION_STATUSES:
        return SourceEligibilityResult(
            False,
            None,
            f"Application in '{application_status}' status does not receive reminders",
        )

    if (
        application_status is not None
        and application_status in ELIGIBLE_APPLICATION_STATUSES
        and remind_tracked_applications
    ):
        return SourceEligibilityResult(
            True, "application", f"Active tracked application ({application_status})"
        )

    if is_saved and remind_saved_opportunities:
        if application_status is not None and not remind_tracked_applications:
            return SourceEligibilityResult(True, "saved", "Saved opportunity reminder")
        return SourceEligibilityResult(True, "saved", "Saved opportunity reminder")

    return SourceEligibilityResult(False, None, "Opportunity is neither actively saved nor tracked")


def build_reminder_dedupe_key(
    *,
    user_id: object,
    opportunity_id: object,
    kind: str,
    offset_minutes: int | None,
    deadline_snapshot: datetime,
    custom_tag: str | None = None,
) -> str:
    """Build deterministic SHA-256 dedupe key tied to user, opp, kind, offset, and snapshot."""
    snap_utc = deadline_snapshot.isoformat()
    raw = f"rem|{user_id}|{opportunity_id}|{kind}|{offset_minutes}|{snap_utc}|{custom_tag or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_calendar_display_date(
    *,
    deadline_at: datetime | None,
    deadline_has_time: bool,
    user_timezone: str,
) -> tuple[date | None, date | None]:
    """Return (canonical_ist_date, local_display_date) adhering to DEC-004.

    Date-only deadlines return identical Asia/Kolkata calendar date for local_display_date
    so they never shift day across timezones.
    """
    if deadline_at is None:
        return None, None
    canonical_date = deadline_at.astimezone(IST_ZONE).date()
    if not deadline_has_time:
        return canonical_date, canonical_date
    tz = validate_iana_timezone(user_timezone)
    local_date = deadline_at.astimezone(tz).date()
    return canonical_date, local_date


def calculate_default_fire_time(
    *,
    deadline_at: datetime,
    deadline_has_time: bool,
    offset_minutes: int,
    user_timezone: str,
) -> datetime:
    """Delegate directly to DEC-004 compute_reminder_fire_at in app.core.time."""
    return compute_reminder_fire_at(
        deadline_at=deadline_at,
        deadline_has_time=deadline_has_time,
        offset_minutes=offset_minutes,
        user_timezone=user_timezone,
    )
