"""Deterministic field, deadline, eligibility, and metadata extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
from typing import Any

from app.core.time import IST_ZONE, UTC_ZONE, date_only_to_ist_eod_utc
from app.db.seed import DEFAULT_SKILLS
from app.ingestion.connectors.base import RawEntry
from app.ingestion.normalizer import (
    classify_and_normalize_geography,
    clean_plain_text,
    normalize_category_slug,
    normalize_work_mode,
    strip_html_to_text,
)
from app.modules.matching.rules import BRANCH_ALIASES, DEGREE_ALIASES

_RELATIVE_DATE_RE = re.compile(
    r"\b(in\s+\d+\s+(day|days|week|weeks|month|months)|"
    r"next\s+(week|month|friday|monday)|soon|asap|tbd|tba|to be decided)\b",
    re.IGNORECASE,
)
_ROLLING_RE = re.compile(
    r"\b(rolling|ongoing|open until filled|apply anytime|continuous)\b", re.IGNORECASE
)
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_SLASH_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
_DMY_MONTH_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})\b", re.IGNORECASE
)
_MDY_MONTH_RE = re.compile(
    r"\b([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.IGNORECASE
)
_MONTH_DAY_YEAR_TIME_TZ_RE = re.compile(
    r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\s+(\d{1,2}):(\d{2})\s*(AM|PM)\s*"
    r"(IST|UTC|GMT|PST|PDT|EST|EDT)\b",
    re.IGNORECASE,
)
_TZ_OFFSETS: dict[str, tzinfo] = {
    "IST": IST_ZONE,
    "UTC": UTC_ZONE,
    "GMT": UTC_ZONE,
    "PST": timezone(timedelta(hours=-8)),
    "PDT": timezone(timedelta(hours=-7)),
    "EST": timezone(timedelta(hours=-5)),
    "EDT": timezone(timedelta(hours=-4)),
}
_COMPENSATION_SNIPPET_RE = re.compile(
    r"(?:₹|Rs\.?\s*|INR\s*|USD\s*|\$)\s*\d[\d,]*(?:\s*[-–to]+\s*(?:₹|Rs\.?\s*|INR\s*|\$)?\s*\d[\d,]*)?"
    r"(?:\s*(?:/\s*(?:month|mo|year|annum|week)|per\s+month|per\s+annum|pm|cash\s+prize|prize\s+pool|stipend|scholarship\s+pool))?",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_GRAD_YEAR_RE = re.compile(
    r"(?:\b(?:batch|class of|graduating|graduation|passout)\s*(?:of|:)?\s*(202[4-9]|203[0-5])\b|"
    r"\b(202[4-9]|203[0-5])\s*(?:batch|passout|graduating)\b)",
    re.IGNORECASE,
)
_YEAR_OF_STUDY_RE = re.compile(r"\b([1-5])(?:st|nd|rd|th)\s+year\b", re.IGNORECASE)
_OPEN_TO_ALL_RE = re.compile(r"\bopen to all(?:\s+(?:students|branches|degrees))?\b", re.IGNORECASE)


def _compile_skill_patterns() -> list[tuple[str, re.Pattern[str]]]:
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for entry in DEFAULT_SKILLS:
        terms = [entry["name"], *entry["aliases"]]
        valid_terms: list[str] = []
        for term in terms:
            low = term.lower().strip()
            # Skip short 1-2 character generic tokens unless punctuated (e.g. C++).
            if len(low) <= 2 and low.isalnum():
                continue
            valid_terms.append(re.escape(low))
        if valid_terms:
            joined = "|".join(sorted(set(valid_terms), key=len, reverse=True))
            patterns.append(
                (
                    entry["name"],
                    re.compile(rf"(?<![a-z0-9])(?:{joined})(?![a-z0-9])", re.IGNORECASE),
                )
            )
    return patterns


_SAFE_SKILL_PATTERNS = _compile_skill_patterns()


def extract_skills_from_text(text_blob: str | None) -> list[str]:
    """Deterministically detect curated skills mentioned in job text."""
    if not text_blob or not text_blob.strip():
        return []
    matched: list[str] = []
    lowered = text_blob.lower()
    for skill_name, pattern in _SAFE_SKILL_PATTERNS:
        if pattern.search(lowered):
            matched.append(skill_name)
    return matched


@dataclass(frozen=True, slots=True)
class ParsedDeadline:
    """Deterministic parsed deadline result preserving ambiguity flags."""

    deadline_at: datetime | None
    deadline_has_time: bool
    is_rolling: bool
    ambiguous: bool
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ExtractedOpportunity:
    """Normalized, deterministically extracted opportunity representation."""

    title: str | None
    organization: str | None
    category_slug: str | None
    description: str | None
    summary: str | None
    eligibility_text: str | None
    eligibility: dict[str, Any]
    deadline_at: datetime | None
    deadline_has_time: bool
    is_rolling: bool
    deadline_ambiguous: bool
    location: str | None
    country: str | None
    state: str | None
    city: str | None
    geographic_scope: str | None
    is_india: bool
    work_mode: str | None
    compensation_text: str | None
    application_url: str | None
    source_url: str
    contact_info: str | None
    skills_raw: list[str]
    extraction_warnings: list[str]
    provenance: dict[str, Any]
    event_starts_at_raw: str | None = None
    event_ends_at_raw: str | None = None


def parse_deadline_text(raw_text: str | None) -> ParsedDeadline:
    """Parse explicit deadlines deterministically without guessing vague/relative phrases."""
    if not raw_text or not raw_text.strip():
        return ParsedDeadline(None, False, False, False, [])

    cleaned = " ".join(raw_text.strip().split())
    if _ROLLING_RE.search(cleaned):
        return ParsedDeadline(None, False, True, False, [])

    if _RELATIVE_DATE_RE.search(cleaned):
        return ParsedDeadline(
            None,
            False,
            False,
            False,
            [f"Relative or vague deadline '{cleaned}' ignored; deadline kept NULL"],
        )

    # Explicit MMM DD, YYYY HH:MM AM/PM <TZ> (e.g. 'Dec 13, 2026 11:59 PM IST')
    tz_time_match = _MONTH_DAY_YEAR_TIME_TZ_RE.search(cleaned)
    if tz_time_match:
        month_num = _MONTH_MAP.get(tz_time_match.group(1).lower())
        tz_obj = _TZ_OFFSETS.get(tz_time_match.group(7).upper())
        if month_num and tz_obj:
            try:
                hour = int(tz_time_match.group(4))
                minute = int(tz_time_match.group(5))
                ampm = tz_time_match.group(6).upper()
                if ampm == "PM" and hour != 12:
                    hour += 12
                elif ampm == "AM" and hour == 12:
                    hour = 0
                dt = datetime(
                    int(tz_time_match.group(3)),
                    month_num,
                    int(tz_time_match.group(2)),
                    hour,
                    minute,
                    tzinfo=tz_obj,
                )
                return ParsedDeadline(dt.astimezone(UTC_ZONE), True, False, False, [])
            except ValueError:
                pass

    # Full ISO-8601 timestamp with time component (e.g., 2026-12-20T18:00:00Z)
    if "T" in cleaned or re.search(r"\d{2}:\d{2}", cleaned):
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST_ZONE)
            return ParsedDeadline(dt.astimezone(UTC_ZONE), True, False, False, [])
        except ValueError:
            pass

    # RFC-2822 timestamp
    try:
        rfc_dt = parsedate_to_datetime(cleaned)
        if rfc_dt.tzinfo is None:
            rfc_dt = rfc_dt.replace(tzinfo=UTC_ZONE)
        return ParsedDeadline(rfc_dt.astimezone(UTC_ZONE), True, False, False, [])
    except (TypeError, ValueError):
        pass

    # YYYY-MM-DD
    iso_match = _ISO_DATE_RE.search(cleaned)
    if iso_match:
        try:
            d = date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
            return ParsedDeadline(date_only_to_ist_eod_utc(d), False, False, False, [])
        except ValueError:
            return ParsedDeadline(None, False, False, False, [f"Invalid ISO date '{cleaned}'"])

    # DD MMM YYYY
    dmy_month = _DMY_MONTH_RE.search(cleaned)
    if dmy_month:
        month_num = _MONTH_MAP.get(dmy_month.group(2).lower())
        if month_num:
            try:
                d = date(int(dmy_month.group(3)), month_num, int(dmy_month.group(1)))
                return ParsedDeadline(date_only_to_ist_eod_utc(d), False, False, False, [])
            except ValueError:
                pass

    # MMM DD, YYYY
    mdy_month = _MDY_MONTH_RE.search(cleaned)
    if mdy_month:
        month_num = _MONTH_MAP.get(mdy_month.group(1).lower())
        if month_num:
            try:
                d = date(int(mdy_month.group(3)), month_num, int(mdy_month.group(2)))
                return ParsedDeadline(date_only_to_ist_eod_utc(d), False, False, False, [])
            except ValueError:
                pass

    # Numeric DD/MM/YYYY (day-first IST; flag ambiguity when both <= 12)
    slash_match = _DMY_SLASH_RE.search(cleaned)
    if slash_match:
        first = int(slash_match.group(1))
        second = int(slash_match.group(2))
        year = int(slash_match.group(3))
        ambiguous = first <= 12 and second <= 12 and first != second
        try:
            d = date(year, second, first)
            return ParsedDeadline(date_only_to_ist_eod_utc(d), False, False, ambiguous, [])
        except ValueError:
            return ParsedDeadline(None, False, False, False, [f"Invalid numeric date '{cleaned}'"])

    return ParsedDeadline(
        None,
        False,
        False,
        False,
        [f"Unrecognized deadline text '{cleaned[:80]}'; deadline kept NULL"],
    )


_STRICT_SHORT_DEGREE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "be",
        re.compile(
            r"(?<![A-Za-z0-9])(?:B\.E\.?|BE(?:\s*/|\s+or\s+B\.?Tech|\s+in\b|\s+degree|\s+students|\s+graduates))(?![A-Za-z0-9])"
        ),
    ),
    (
        "me",
        re.compile(
            r"(?<![A-Za-z0-9])(?:M\.E\.?|ME(?:\s*/|\s+or\s+M\.?Tech|\s+in\b|\s+degree|\s+students|\s+graduates))(?![A-Za-z0-9])"
        ),
    ),
    ("ba", re.compile(r"(?<![A-Za-z0-9])B\.A\.?(?![A-Za-z0-9])")),
    ("ma", re.compile(r"(?<![A-Za-z0-9])M\.A\.?(?![A-Za-z0-9])")),
)

_STRICT_SHORT_BRANCH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cse", re.compile(r"(?<![A-Za-z0-9])CS(?![A-Za-z0-9])")),
    (
        "ai_ml",
        re.compile(
            r"(?<![A-Za-z0-9])AI\s*(?:/|&|-|\band\b)\s*ML(?![A-Za-z0-9])",
            re.IGNORECASE,
        ),
    ),
)


def extract_eligibility_rules(text_blob: str | None) -> dict[str, Any]:
    """Deterministically extract degree, branch, year, and open_to_all rules from text."""
    if not text_blob or not text_blob.strip():
        return {}

    normalized = " ".join(re.sub(r"[^a-z0-9\s]+", " ", text_blob.lower()).split())
    rules: dict[str, Any] = {}

    if _OPEN_TO_ALL_RE.search(text_blob):
        rules["open_to_all"] = True

    degrees: list[str] = []
    for canonical, strict_pattern in _STRICT_SHORT_DEGREE_PATTERNS:
        if strict_pattern.search(text_blob) and canonical not in degrees:
            degrees.append(canonical)
    for phrase, canonical in DEGREE_ALIASES.items():
        # Skip short ambiguous 2-letter tokens (`be`, `me`, `ba`, `ma`) from loose prose scans.
        if len(phrase) <= 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized):
            if canonical not in degrees:
                degrees.append(canonical)
    if degrees:
        rules["degrees"] = sorted(degrees)

    branches: list[str] = []
    for canonical, strict_pattern in _STRICT_SHORT_BRANCH_PATTERNS:
        if strict_pattern.search(text_blob) and canonical not in branches:
            branches.append(canonical)
    for phrase, canonical in BRANCH_ALIASES.items():
        # Skip short ambiguous 2-letter tokens (`ai`, `cs`, `ds`, `it`, `ee`, `me`, `ce`) on prose.
        if len(phrase) <= 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized):
            if canonical not in branches:
                branches.append(canonical)
    if branches:
        rules["branches"] = sorted(branches)

    grad_years = sorted(
        {
            int(m.group(1) or m.group(2))
            for m in _GRAD_YEAR_RE.finditer(text_blob)
            if (m.group(1) or m.group(2))
        }
    )
    if grad_years:
        rules["graduation_years"] = grad_years

    study_years: list[int] = []
    for m in _YEAR_OF_STUDY_RE.finditer(text_blob):
        window_after = text_blob[m.end() : min(len(text_blob), m.end() + 45)].lower()
        window_before = text_blob[max(0, m.start() - 35) : m.start()].lower()
        # Skip negated year restrictions such as "2nd year or above are not eligible"
        if re.search(
            r"\b(?:are\s+not|is\s+not|not\s+eligible|cannot\s+apply|ineligible)\b",
            window_after,
        ) or re.search(
            r"\b(?:not\s+open\s+to|except|excluding|other\s+than)\b",
            window_before,
        ):
            continue
        yr = int(m.group(1))
        if yr not in study_years:
            study_years.append(yr)
    study_years.sort()
    if study_years:
        rules["current_years"] = study_years

    return rules


def extract_opportunity_fields(
    entry: RawEntry,
    *,
    default_category_slug: str | None = None,
    source_name: str | None = None,
) -> ExtractedOpportunity:
    """Convert a RawEntry into a deterministically normalized ExtractedOpportunity."""
    title = clean_plain_text(entry.title, max_length=240)
    organization = clean_plain_text(entry.organization, max_length=200)
    description = strip_html_to_text(entry.description, max_length=8000)
    summary_raw = strip_html_to_text(entry.summary, max_length=280)
    summary = summary_raw
    if summary is None and description:
        summary = description[:277].rstrip() + "..." if len(description) > 280 else description

    eligibility_text = strip_html_to_text(entry.eligibility_raw, max_length=1000)
    combined_elig_blob = " ".join(part for part in (eligibility_text, description) if part)
    eligibility = extract_eligibility_rules(combined_elig_blob or None)

    deadline_parsed = parse_deadline_text(entry.deadline_raw)
    category_slug = normalize_category_slug(entry.category, default_slug=default_category_slug)
    if category_slug is None and title:
        category_slug = normalize_category_slug(title, default_slug=default_category_slug)

    raw_location = clean_plain_text(entry.location, max_length=160)
    work_mode = normalize_work_mode(entry.work_mode_raw)
    if work_mode is None and raw_location:
        work_mode = normalize_work_mode(raw_location)

    geo = classify_and_normalize_geography(
        location=raw_location,
        work_mode=work_mode,
        raw_country=entry.country_raw,
        raw_state=entry.state_raw,
        raw_city=entry.city_raw,
        context_text=" ".join(p for p in (title, description, eligibility_text) if p),
    )

    compensation_text = clean_plain_text(entry.compensation_text, max_length=200)
    if compensation_text is None and description:
        comp_match = _COMPENSATION_SNIPPET_RE.search(description)
        if comp_match:
            preceding = description[max(0, comp_match.start() - 60) : comp_match.start()].lower()
            is_non_comp_context = any(
                kw in preceding
                for kw in (
                    "registration fee",
                    "entry fee",
                    "participation fee",
                    "application fee",
                    "family income",
                    "annual income",
                    "gross income",
                    "income limit",
                    "income should",
                )
            )
            candidate_comp = clean_plain_text(comp_match.group(0), max_length=120)
            if (
                not is_non_comp_context
                and candidate_comp
                and any(ch.isdigit() for ch in candidate_comp)
                and len(candidate_comp) >= 4
            ):
                # Ignore tiny 1-2 digit currency noise unless paired with a period/pool keyword
                digits_only = "".join(c for c in candidate_comp if c.isdigit())
                if len(digits_only) >= 3 or any(
                    kw in candidate_comp.lower()
                    for kw in ("month", "year", "stipend", "prize", "pool")
                ):
                    compensation_text = candidate_comp

    contact_info = clean_plain_text(entry.contact_info, max_length=200)
    if contact_info is None and description:
        email_match = _EMAIL_RE.search(description)
        if email_match:
            contact_info = email_match.group(0)

    skills_raw: list[str] = []
    seen_skills: set[str] = set()
    for raw_skill in entry.skills_raw:
        cleaned_skill = clean_plain_text(raw_skill, max_length=80)
        if cleaned_skill and cleaned_skill.lower() not in seen_skills:
            seen_skills.add(cleaned_skill.lower())
            skills_raw.append(cleaned_skill)

    skill_blob = " ".join(part for part in (title, description, eligibility_text) if part)
    for inferred_skill in extract_skills_from_text(skill_blob or None):
        if inferred_skill.lower() not in seen_skills:
            seen_skills.add(inferred_skill.lower())
            skills_raw.append(inferred_skill)

    provenance = {
        "source_name": source_name,
        "external_id": entry.external_id,
        "source_url": entry.source_url,
        "content_type": entry.content_type,
        "published_at_raw": entry.published_at_raw,
        "deadline_raw": entry.deadline_raw,
        **({"event_starts_at": entry.event_starts_at_raw} if entry.event_starts_at_raw else {}),
        **({"event_ends_at": entry.event_ends_at_raw} if entry.event_ends_at_raw else {}),
    }

    return ExtractedOpportunity(
        title=title,
        organization=organization,
        category_slug=category_slug,
        description=description,
        summary=summary,
        eligibility_text=eligibility_text,
        eligibility=eligibility,
        deadline_at=deadline_parsed.deadline_at,
        deadline_has_time=deadline_parsed.deadline_has_time,
        is_rolling=deadline_parsed.is_rolling,
        deadline_ambiguous=deadline_parsed.ambiguous,
        location=geo.location,
        country=geo.country,
        state=geo.state,
        city=geo.city,
        geographic_scope=geo.geographic_scope,
        is_india=geo.is_india,
        work_mode=work_mode,
        compensation_text=compensation_text,
        application_url=clean_plain_text(entry.application_url, max_length=2048),
        source_url=clean_plain_text(entry.source_url, max_length=2048) or "",
        contact_info=contact_info,
        skills_raw=skills_raw,
        extraction_warnings=list(deadline_parsed.warnings),
        provenance=provenance,
        event_starts_at_raw=entry.event_starts_at_raw,
        event_ends_at_raw=entry.event_ends_at_raw,
    )
