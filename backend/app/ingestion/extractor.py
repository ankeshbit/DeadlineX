"""Deterministic field, deadline, eligibility, and metadata extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from app.core.time import IST_ZONE, UTC_ZONE, date_only_to_ist_eod_utc
from app.ingestion.connectors.base import RawEntry
from app.ingestion.normalizer import (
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
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_GRAD_YEAR_RE = re.compile(
    r"\b(?:batch|class of|graduating|graduation|passout)\s*(?:of|:)?\s*(202[4-9]|203[0-5])\b",
    re.IGNORECASE,
)
_YEAR_OF_STUDY_RE = re.compile(r"\b([1-5])(?:st|nd|rd|th)\s+year\b", re.IGNORECASE)
_OPEN_TO_ALL_RE = re.compile(r"\bopen to all(?:\s+(?:students|branches|degrees))?\b", re.IGNORECASE)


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
    work_mode: str | None
    compensation_text: str | None
    application_url: str | None
    source_url: str
    contact_info: str | None
    skills_raw: list[str]
    extraction_warnings: list[str]
    provenance: dict[str, Any]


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


def extract_eligibility_rules(text_blob: str | None) -> dict[str, Any]:
    """Deterministically extract degree, branch, year, and open_to_all rules from text."""
    if not text_blob or not text_blob.strip():
        return {}

    normalized = " ".join(re.sub(r"[^a-z0-9\s]+", " ", text_blob.lower()).split())
    rules: dict[str, Any] = {}

    if _OPEN_TO_ALL_RE.search(text_blob):
        rules["open_to_all"] = True

    degrees: list[str] = []
    for phrase, canonical in DEGREE_ALIASES.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized):
            if canonical not in degrees:
                degrees.append(canonical)
    if degrees:
        rules["degrees"] = sorted(degrees)

    branches: list[str] = []
    for phrase, canonical in BRANCH_ALIASES.items():
        # Skip short ambiguous 2-letter tokens unless exact cs/ai phrase
        if len(phrase) <= 2 and phrase not in {"cs", "ai"}:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized):
            if canonical not in branches:
                branches.append(canonical)
    if branches:
        rules["branches"] = sorted(branches)

    grad_years = sorted({int(m.group(1)) for m in _GRAD_YEAR_RE.finditer(text_blob)})
    if grad_years:
        rules["graduation_years"] = grad_years

    study_years = sorted({int(m.group(1)) for m in _YEAR_OF_STUDY_RE.finditer(text_blob)})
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

    location = clean_plain_text(entry.location, max_length=160)
    work_mode = normalize_work_mode(entry.work_mode_raw)
    if work_mode is None and location:
        work_mode = normalize_work_mode(location)

    compensation_text = clean_plain_text(entry.compensation_text, max_length=200)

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

    provenance = {
        "source_name": source_name,
        "external_id": entry.external_id,
        "source_url": entry.source_url,
        "content_type": entry.content_type,
        "published_at_raw": entry.published_at_raw,
        "deadline_raw": entry.deadline_raw,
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
        location=location,
        work_mode=work_mode,
        compensation_text=compensation_text,
        application_url=clean_plain_text(entry.application_url, max_length=2048),
        source_url=clean_plain_text(entry.source_url, max_length=2048) or "",
        contact_info=contact_info,
        skills_raw=skills_raw,
        extraction_warnings=list(deadline_parsed.warnings),
        provenance=provenance,
    )
