"""Deterministic validation and scam-heuristic screening for ingested candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

from app.ingestion.fetcher import SSRFBlockedError, validate_public_http_url

_URL_SHORTENERS = frozenset({"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "rb.gy", "is.gd"})
_FREE_REG_FEE_RE = re.compile(
    r"\b(?:zero|no|without(?:\s+any)?)\s+registration\s+fees?\b|"
    r"\bregistration\s+fees?\s*(?::|-|is|are)?\s*(?:free|nil|none|0|₹\s*0)\b",
    re.IGNORECASE,
)
_SCAM_PHRASES = (
    "pay to apply",
    "registration fee",
    "processing fee",
    "security deposit required",
    "whatsapp only",
)


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Validation errors (blocking promotion) and warnings (surfaced to admin reviewers)."""

    is_valid: bool
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _check_url(url: str | None, *, field_name: str, errors: list[str], warnings: list[str]) -> None:
    if not url or not url.strip():
        errors.append(f"{field_name} is required")
        return
    cleaned = url.strip()
    if len(cleaned) > 2048:
        errors.append(f"{field_name} exceeds 2048 characters")
        return
    parts = urlsplit(cleaned)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        errors.append(f"{field_name} must be an HTTP(S) URL")
        return
    host = (parts.hostname or "").strip().lower()
    if host in _URL_SHORTENERS:
        warnings.append(f"{field_name} uses a URL shortener ({host}); verify destination manually")
    # Static SSRF host sanity check (no DNS needed on candidate apply links that aren't fetched)
    try:
        validate_public_http_url(cleaned, resolver=lambda _h, _p: ["93.184.216.34"])
    except SSRFBlockedError as exc:
        errors.append(f"{field_name} blocked by URL safety check: {exc}")


def validate_candidate(
    *,
    title: str | None,
    organization: str | None,
    category_slug: str | None,
    valid_category_slugs: set[str],
    source_url: str | None,
    application_url: str | None,
    description: str | None,
    deadline_at: datetime | None,
    deadline_ambiguous: bool,
    extraction_warnings: list[str],
    now: datetime,
) -> ValidationResult:
    """Validate an extracted candidate deterministically without modifying or inventing fields."""
    errors: list[str] = []
    warnings: list[str] = list(extraction_warnings)

    if not title or len(title.strip()) < 3:
        errors.append("title must be at least 3 characters")
    elif len(title.strip()) > 240:
        errors.append("title exceeds 240 characters")

    if not category_slug or category_slug not in valid_category_slugs:
        errors.append(
            f"category '{category_slug or 'missing'}' is not supported "
            f"(expected one of {sorted(valid_category_slugs)})"
        )

    if organization is None or not organization.strip():
        warnings.append("Organization could not be extracted; add organization before approving")
    elif len(organization.strip()) > 200:
        errors.append("organization exceeds 200 characters")

    _check_url(source_url, field_name="source_url", errors=errors, warnings=warnings)
    _check_url(
        application_url or source_url,
        field_name="application_url",
        errors=errors,
        warnings=warnings,
    )

    if deadline_ambiguous:
        warnings.append("Ambiguous numeric deadline date detected; verify DD/MM vs MM/DD")

    if deadline_at is not None and deadline_at <= now:
        warnings.append("Deadline is already in the past at ingestion time")

    combined_text = f"{title or ''} {description or ''}".lower()
    for phrase in _SCAM_PHRASES:
        if phrase in combined_text:
            if phrase == "registration fee" and _FREE_REG_FEE_RE.search(combined_text):
                continue
            warnings.append(f"Flagged suspicious phrase '{phrase}' — verify legitimacy")

    return ValidationResult(
        is_valid=len(errors) == 0,
        warnings=list(dict.fromkeys(warnings)),
        errors=list(dict.fromkeys(errors)),
    )
