"""Unicode normalization, plain-text HTML cleaning, canonical helpers, and redaction."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from bs4 import BeautifulSoup

from app.modules.opportunities.service import canonicalize_url, normalize_organization

SECRET_KEY_TOKENS = (
    "secret",
    "token",
    "password",
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "cookie",
    "credential",
    "private_key",
)

_CATEGORY_SYNONYMS: dict[str, str] = {
    "internship": "internships",
    "internships": "internships",
    "intern": "internships",
    "summer internship": "internships",
    "hackathon": "hackathons",
    "hackathons": "hackathons",
    "hack": "hackathons",
    "coding challenge": "hackathons",
    "scholarship": "scholarships",
    "scholarships": "scholarships",
    "fellowship": "scholarships",
    "grant": "scholarships",
}

_WORK_MODE_SYNONYMS: dict[str, str] = {
    "remote": "remote",
    "wfh": "remote",
    "work from home": "remote",
    "virtual": "remote",
    "online": "remote",
    "onsite": "onsite",
    "on-site": "onsite",
    "in-office": "onsite",
    "in office": "onsite",
    "offline": "onsite",
    "hybrid": "hybrid",
}


def sanitize_source_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of source config with any credential/secret fields masked."""

    def _mask(obj: Any) -> Any:
        if isinstance(obj, dict):
            cleaned: dict[str, Any] = {}
            for key, val in obj.items():
                key_lower = str(key).lower()
                if any(tok in key_lower for tok in SECRET_KEY_TOKENS):
                    cleaned[key] = "***REDACTED***" if val not in (None, "") else val
                else:
                    cleaned[key] = _mask(val)
            return cleaned
        if isinstance(obj, list):
            return [_mask(item) for item in obj]
        return obj

    masked = _mask(config)
    return masked if isinstance(masked, dict) else {}


def merge_sanitized_config(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Preserve previously stored secrets when API callers echo '***REDACTED***'."""

    def _merge(old_obj: Any, new_obj: Any) -> Any:
        if isinstance(new_obj, dict):
            result: dict[str, Any] = {}
            old_dict = old_obj if isinstance(old_obj, dict) else {}
            for k, v in new_obj.items():
                if v == "***REDACTED***" and k in old_dict:
                    result[k] = old_dict[k]
                else:
                    result[k] = _merge(old_dict.get(k), v)
            return result
        return new_obj

    merged = _merge(existing, incoming)
    return merged if isinstance(merged, dict) else {}


def strip_html_to_text(raw: str | None, *, max_length: int = 8000) -> str | None:
    """Convert raw HTML or text into safe NFKC-normalized plain text."""
    if raw is None or not raw.strip():
        return None
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = " ".join(normalized.split())
    if not cleaned:
        return None
    return cleaned[:max_length]


def clean_plain_text(raw: str | None, *, max_length: int = 500) -> str | None:
    """Normalize plain text safely without synthesizing missing values."""
    if raw is None or not raw.strip():
        return None
    cleaned = " ".join(unicodedata.normalize("NFKC", raw).split())
    if not cleaned:
        return None
    return cleaned[:max_length]


def normalize_category_slug(
    raw_category: str | None, *, default_slug: str | None = None
) -> str | None:
    """Map raw category labels onto canonical category slugs."""
    if raw_category and raw_category.strip():
        cleaned = re.sub(r"[^a-z0-9\s]+", " ", raw_category.lower()).strip()
        cleaned = " ".join(cleaned.split())
        if cleaned in _CATEGORY_SYNONYMS:
            return _CATEGORY_SYNONYMS[cleaned]
        for token, slug in _CATEGORY_SYNONYMS.items():
            if token in cleaned:
                return slug
    return default_slug


def normalize_work_mode(raw_mode: str | None) -> str | None:
    """Normalize remote/onsite/hybrid work-mode labels when explicitly indicated."""
    if not raw_mode or not raw_mode.strip():
        return None
    cleaned = " ".join(raw_mode.lower().strip().split())
    if cleaned in _WORK_MODE_SYNONYMS:
        return _WORK_MODE_SYNONYMS[cleaned]
    for token, mode in _WORK_MODE_SYNONYMS.items():
        if token in cleaned:
            return mode
    return None


__all__ = [
    "canonicalize_url",
    "clean_plain_text",
    "merge_sanitized_config",
    "normalize_category_slug",
    "normalize_organization",
    "normalize_work_mode",
    "sanitize_source_config",
    "strip_html_to_text",
]
