"""Timezone, date-only deadline, and reminder schedule utilities (DEC-004)."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST_ZONE = ZoneInfo("Asia/Kolkata")
UTC_ZONE = timezone.utc


def utcnow() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(UTC_ZONE)


def validate_iana_timezone(tz_name: str) -> ZoneInfo:
    """Validate an IANA timezone name and return its ZoneInfo."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA timezone: {tz_name}") from exc


def date_only_to_ist_eod_utc(target_date: date) -> datetime:
    """Convert a date-only deadline to 23:59:59 Asia/Kolkata expressed in UTC."""
    ist_eod = datetime.combine(target_date, time(23, 59, 59), tzinfo=IST_ZONE)
    return ist_eod.astimezone(UTC_ZONE)


def compute_reminder_fire_at(
    *,
    deadline_at: datetime,
    deadline_has_time: bool,
    offset_minutes: int,
    user_timezone: str,
) -> datetime:
    """Compute UTC reminder fire_at per approved DEC-004 rules.

    - Date-only deadlines (deadline_has_time=False) with whole-day offsets
      (offset_minutes % 1440 == 0, including 0) target 09:00 user-local time on
      canonical_ist_date - days_before, clamped to at least 2h before deadline_at
      so far-west timezones never fire after the IST end-of-day deadline.
    - Day-of reminders (offset_minutes == 0) for exact-time deadlines fire at 09:00
      user-local time on the deadline's local date, falling back to deadline_at - 2h
      if the exact-time deadline occurs at or before 09:00 user-local.
    - All other exact-time / sub-day offsets fire at deadline_at - offset_minutes.
    """
    if deadline_at.tzinfo is None:
        raise ValueError("deadline_at must be timezone-aware")

    user_tz = validate_iana_timezone(user_timezone)
    deadline_utc = deadline_at.astimezone(UTC_ZONE)

    if not deadline_has_time and offset_minutes >= 0 and offset_minutes % 1440 == 0:
        days_before = offset_minutes // 1440
        canonical_date = deadline_utc.astimezone(IST_ZONE).date()
        target_date = canonical_date - timedelta(days=days_before)
        local_fire = datetime.combine(target_date, time(9, 0, 0), tzinfo=user_tz)
        fire_utc = local_fire.astimezone(UTC_ZONE)
        fallback_utc = deadline_utc - timedelta(hours=2)
        return min(fire_utc, fallback_utc)

    if offset_minutes == 0:
        local_deadline = deadline_utc.astimezone(user_tz)
        morning_local = datetime.combine(local_deadline.date(), time(9, 0, 0), tzinfo=user_tz)
        if morning_local >= local_deadline:
            return deadline_utc - timedelta(hours=2)
        return morning_local.astimezone(UTC_ZONE)

    return deadline_utc - timedelta(minutes=offset_minutes)
