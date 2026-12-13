"""Unicode normalization, plain-text HTML cleaning, canonical helpers, and redaction."""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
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
    "in_office": "onsite",
    "in office": "onsite",
    "in-person": "onsite",
    "offline": "onsite",
    "hybrid": "hybrid",
}

_INDIAN_CITY_ALIASES: dict[str, tuple[str, str]] = {
    "bangalore": ("Bengaluru", "Karnataka"),
    "bengaluru": ("Bengaluru", "Karnataka"),
    "bangalore urban": ("Bengaluru", "Karnataka"),
    "bengaluru urban": ("Bengaluru", "Karnataka"),
    "gurgaon": ("Gurugram", "Haryana"),
    "gurugram": ("Gurugram", "Haryana"),
    "new delhi": ("New Delhi", "Delhi"),
    "delhi": ("Delhi", "Delhi"),
    "delhi ncr": ("Delhi NCR", "Delhi"),
    "ncr": ("Delhi NCR", "Delhi"),
    "noida": ("Noida", "Uttar Pradesh"),
    "greater noida": ("Greater Noida", "Uttar Pradesh"),
    "faridabad": ("Faridabad", "Haryana"),
    "ghaziabad": ("Ghaziabad", "Uttar Pradesh"),
    "mumbai": ("Mumbai", "Maharashtra"),
    "navi mumbai": ("Navi Mumbai", "Maharashtra"),
    "thane": ("Thane", "Maharashtra"),
    "pune": ("Pune", "Maharashtra"),
    "hyderabad": ("Hyderabad", "Telangana"),
    "secunderabad": ("Secunderabad", "Telangana"),
    "chennai": ("Chennai", "Tamil Nadu"),
    "kolkata": ("Kolkata", "West Bengal"),
    "ahmedabad": ("Ahmedabad", "Gujarat"),
    "gandhinagar": ("Gandhinagar", "Gujarat"),
    "surat": ("Surat", "Gujarat"),
    "vadodara": ("Vadodara", "Gujarat"),
    "jaipur": ("Jaipur", "Rajasthan"),
    "udaipur": ("Udaipur", "Rajasthan"),
    "jodhpur": ("Jodhpur", "Rajasthan"),
    "chandigarh": ("Chandigarh", "Chandigarh"),
    "mohali": ("Mohali", "Punjab"),
    "patiala": ("Patiala", "Punjab"),
    "rajpura": ("Rajpura", "Punjab"),
    "ludhiana": ("Ludhiana", "Punjab"),
    "jalandhar": ("Jalandhar", "Punjab"),
    "nagpur": ("Nagpur", "Maharashtra"),
    "nashik": ("Nashik", "Maharashtra"),
    "kochi": ("Kochi", "Kerala"),
    "cochin": ("Kochi", "Kerala"),
    "thrissur": ("Thrissur", "Kerala"),
    "thiruvananthapuram": ("Thiruvananthapuram", "Kerala"),
    "trivandrum": ("Thiruvananthapuram", "Kerala"),
    "kozhikode": ("Kozhikode", "Kerala"),
    "indore": ("Indore", "Madhya Pradesh"),
    "bhopal": ("Bhopal", "Madhya Pradesh"),
    "bhubaneswar": ("Bhubaneswar", "Odisha"),
    "cuttack": ("Cuttack", "Odisha"),
    "rourkela": ("Rourkela", "Odisha"),
    "coimbatore": ("Coimbatore", "Tamil Nadu"),
    "madurai": ("Madurai", "Tamil Nadu"),
    "salem": ("Salem", "Tamil Nadu"),
    "vellore": ("Vellore", "Tamil Nadu"),
    "tiruchirappalli": ("Tiruchirappalli", "Tamil Nadu"),
    "guwahati": ("Guwahati", "Assam"),
    "lucknow": ("Lucknow", "Uttar Pradesh"),
    "kanpur": ("Kanpur", "Uttar Pradesh"),
    "gorakhpur": ("Gorakhpur", "Uttar Pradesh"),
    "varanasi": ("Varanasi", "Uttar Pradesh"),
    "prayagraj": ("Prayagraj", "Uttar Pradesh"),
    "allahabad": ("Prayagraj", "Uttar Pradesh"),
    "hamirpur": ("Hamirpur", "Himachal Pradesh"),
    "shimla": ("Shimla", "Himachal Pradesh"),
    "patna": ("Patna", "Bihar"),
    "ranchi": ("Ranchi", "Jharkhand"),
    "jamshedpur": ("Jamshedpur", "Jharkhand"),
    "visakhapatnam": ("Visakhapatnam", "Andhra Pradesh"),
    "vijayawada": ("Vijayawada", "Andhra Pradesh"),
    "warangal": ("Warangal", "Telangana"),
    "panaji": ("Panaji", "Goa"),
    "goa": ("Goa", "Goa"),
    "dehradun": ("Dehradun", "Uttarakhand"),
    "roorkee": ("Roorkee", "Uttarakhand"),
    "kharagpur": ("Kharagpur", "West Bengal"),
    "durgapur": ("Durgapur", "West Bengal"),
    "pilani": ("Pilani", "Rajasthan"),
    "manipal": ("Manipal", "Karnataka"),
    "mysuru": ("Mysuru", "Karnataka"),
    "mysore": ("Mysuru", "Karnataka"),
    "mangaluru": ("Mangaluru", "Karnataka"),
    "mangalore": ("Mangaluru", "Karnataka"),
    "hubballi": ("Hubballi", "Karnataka"),
    "raipur": ("Raipur", "Chhattisgarh"),
}

_INDIAN_STATES: frozenset[str] = frozenset(
    {
        "andhra pradesh",
        "arunachal pradesh",
        "assam",
        "bihar",
        "chhattisgarh",
        "delhi",
        "goa",
        "gujarat",
        "haryana",
        "himachal pradesh",
        "jammu and kashmir",
        "jharkhand",
        "karnataka",
        "kerala",
        "madhya pradesh",
        "maharashtra",
        "manipur",
        "meghalaya",
        "mizoram",
        "nagaland",
        "odisha",
        "orissa",
        "punjab",
        "rajasthan",
        "sikkim",
        "tamil nadu",
        "telangana",
        "tripura",
        "uttar pradesh",
        "uttarakhand",
        "west bengal",
        "chandigarh",
        "puducherry",
        "ladakh",
    }
)

_INTERNATIONAL_COUNTRY_HINTS: tuple[tuple[str, str], ...] = (
    ("united states", "United States"),
    ("usa", "United States"),
    ("u.s.", "United States"),
    ("san francisco", "United States"),
    ("new york", "United States"),
    ("seattle", "United States"),
    ("austin", "United States"),
    ("palo alto", "United States"),
    ("menlo park", "United States"),
    ("mountain view", "United States"),
    ("sunnyvale", "United States"),
    ("san jose", "United States"),
    ("cupertino", "United States"),
    ("redmond", "United States"),
    ("boston", "United States"),
    ("california", "United States"),
    ("texas", "United States"),
    ("washington, dc", "United States"),
    ("chicago", "United States"),
    ("poland", "Poland"),
    ("warsaw", "Poland"),
    ("united kingdom", "United Kingdom"),
    ("london", "United Kingdom"),
    ("uk", "United Kingdom"),
    ("canada", "Canada"),
    ("toronto", "Canada"),
    ("vancouver", "Canada"),
    ("montreal", "Canada"),
    ("waterloo", "Canada"),
    ("singapore", "Singapore"),
    ("qatar", "Qatar"),
    ("doha", "Qatar"),
    ("germany", "Germany"),
    ("berlin", "Germany"),
    ("munich", "Germany"),
    ("france", "France"),
    ("paris", "France"),
    ("ireland", "Ireland"),
    ("dublin", "Ireland"),
    ("australia", "Australia"),
    ("sydney", "Australia"),
    ("melbourne", "Australia"),
    ("japan", "Japan"),
    ("tokyo", "Japan"),
    ("netherlands", "Netherlands"),
    ("amsterdam", "Netherlands"),
    ("thailand", "Thailand"),
    ("chiang mai", "Thailand"),
    ("united arab emirates", "United Arab Emirates"),
    ("dubai", "United Arab Emirates"),
)

_WORLDWIDE_RE = re.compile(
    r"\b(worldwide|global|any country|all countries|international participants|open globally|"
    r"open to all countries|everywhere)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class NormalizedGeography:
    """Normalized location display string and geographic classification."""

    location: str | None
    country: str | None
    state: str | None
    city: str | None
    geographic_scope: str | None  # 'india' | 'global' | 'international'
    is_india: bool


def normalize_indian_location_text(raw_location: str | None) -> str | None:
    """Normalize common Indian city spellings (e.g. Bangalore -> Bengaluru, Gurgaon -> Gurugram)."""
    if not raw_location or not raw_location.strip():
        return None
    text = " ".join(unicodedata.normalize("NFKC", raw_location).split())
    text = re.sub(r"\bbangalore\b", "Bengaluru", text, flags=re.IGNORECASE)
    text = re.sub(r"\bgurgaon\b", "Gurugram", text, flags=re.IGNORECASE)
    text = re.sub(r"\btrivandrum\b", "Thiruvananthapuram", text, flags=re.IGNORECASE)
    text = re.sub(r"\bcochin\b", "Kochi", text, flags=re.IGNORECASE)
    text = re.sub(r"\bmysore\b", "Mysuru", text, flags=re.IGNORECASE)
    text = re.sub(r"\bmangalore\b", "Mangaluru", text, flags=re.IGNORECASE)
    return text[:160]


def classify_and_normalize_geography(
    *,
    location: str | None,
    work_mode: str | None = None,
    raw_country: str | None = None,
    raw_state: str | None = None,
    raw_city: str | None = None,
    context_text: str | None = None,
) -> NormalizedGeography:
    """Deterministically normalize location and classify india vs global vs international."""
    city = normalize_indian_location_text(raw_city) if raw_city else None
    state = clean_plain_text(raw_state, max_length=80)
    country = clean_plain_text(raw_country, max_length=80)
    norm_loc = normalize_indian_location_text(location)

    # Assemble location only when structured city/state exist (avoid masking remote+country).
    if not norm_loc and (city or state):
        parts = [p for p in (city, state, country) if p]
        deduped: list[str] = []
        seen: set[str] = set()
        for p in parts:
            if p.lower() not in seen:
                seen.add(p.lower())
                deduped.append(p)
        norm_loc = ", ".join(deduped)[:160]

    combined = " ".join(p for p in (norm_loc, city, state, country, raw_country) if p).lower()

    # Detect Indian cities/states cleanly.
    matched_city: str | None = city
    matched_state: str | None = state
    india_match = False

    if country and country.lower() in {"india", "in"}:
        country = "India"
        india_match = True

    if re.search(r"(?<![a-z])india(?![a-z])", combined) or re.search(r",\s*in\b", combined):
        india_match = True

    for alias, (canon_city, canon_state) in _INDIAN_CITY_ALIASES.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", combined):
            india_match = True
            matched_city = matched_city or canon_city
            matched_state = matched_state or canon_state
            break

    if not india_match:
        for st_name in _INDIAN_STATES:
            if re.search(rf"(?<![a-z0-9]){re.escape(st_name)}(?![a-z0-9])", combined):
                india_match = True
                matched_state = matched_state or st_name.title()
                break

    # Detect non-India country cues before deciding global vs international.
    intl_country: str | None = None
    if not india_match:
        for hint, label in _INTERNATIONAL_COUNTRY_HINTS:
            if re.search(rf"(?<![a-z0-9]){re.escape(hint)}(?![a-z0-9])", combined):
                intl_country = label
                break
        if (
            intl_country is None
            and country
            and country.lower() not in {"india", "global", "online"}
        ):
            intl_country = country

    ctx_lower = (context_text or "").lower()
    has_worldwide_signal = bool(
        _WORLDWIDE_RE.search(combined)
        or _WORLDWIDE_RE.search(ctx_lower)
        or (
            work_mode == "remote"
            and not intl_country
            and not india_match
            and (
                norm_loc is None or norm_loc.lower() in {"online", "remote", "global", "worldwide"}
            )
        )
    )

    if india_match:
        if not norm_loc and matched_city:
            norm_loc = (
                f"{matched_city}, India"
                if not matched_state
                else f"{matched_city}, {matched_state}, India"
            )
        elif not norm_loc:
            norm_loc = "Remote, India" if work_mode == "remote" else "India"
        return NormalizedGeography(
            location=norm_loc[:160],
            country="India",
            state=matched_state,
            city=matched_city,
            geographic_scope="india",
            is_india=True,
        )

    if intl_country:
        return NormalizedGeography(
            location=norm_loc[:160] if norm_loc else intl_country,
            country=intl_country,
            state=matched_state,
            city=matched_city,
            geographic_scope="international",
            is_india=False,
        )

    if has_worldwide_signal:
        return NormalizedGeography(
            location=norm_loc[:160] if norm_loc else "Online (Global)",
            country="Global",
            state=None,
            city=None,
            geographic_scope="global",
            is_india=False,
        )

    return NormalizedGeography(
        location=norm_loc[:160] if norm_loc else None,
        country=country,
        state=matched_state,
        city=matched_city,
        geographic_scope=None,
        is_india=False,
    )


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
    """Convert raw or entity-escaped HTML into safe NFKC-normalized plain text."""
    if raw is None or not raw.strip():
        return None
    # Decode entity-escaped markup (e.g. Greenhouse &lt;div&gt; descriptions) before parsing tags.
    unescaped = html.unescape(raw)
    soup = BeautifulSoup(unescaped, "html.parser")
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
    unescaped = html.unescape(raw)
    cleaned = " ".join(unicodedata.normalize("NFKC", unescaped).split())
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
    "NormalizedGeography",
    "canonicalize_url",
    "classify_and_normalize_geography",
    "clean_plain_text",
    "merge_sanitized_config",
    "normalize_category_slug",
    "normalize_indian_location_text",
    "normalize_organization",
    "normalize_work_mode",
    "sanitize_source_config",
    "strip_html_to_text",
]
