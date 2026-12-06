"""Centralized rules, weights, aliases, and versioning for rule-based matching."""

from __future__ import annotations

import re
from types import MappingProxyType
from typing import Final

MATCHING_ALGORITHM_VERSION: Final[str] = "1.0.0"

SCORE_WEIGHTS: Final[MappingProxyType[str, int]] = MappingProxyType(
    {
        "skills": 40,
        "academic_relevance": 25,
        "category_preference": 15,
        "location_work_mode": 10,
        "completeness_freshness": 10,
    }
)

ELIGIBILITY_RANK: Final[MappingProxyType[str, int]] = MappingProxyType(
    {
        "eligible": 0,
        "possibly_eligible": 1,
        "unknown": 2,
        "not_eligible": 3,
    }
)

DEGREE_WILDCARDS: Final[frozenset[str]] = frozenset(
    {
        "all",
        "any",
        "all degrees",
        "any degree",
        "any graduate",
        "any undergraduate",
        "open to all",
        "all courses",
        "all programs",
    }
)

DEGREE_ALIASES: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "btech": "btech",
        "b tech": "btech",
        "bachelor of technology": "btech",
        "be": "be",
        "b e": "be",
        "bachelor of engineering": "be",
        "bca": "bca",
        "b c a": "bca",
        "bachelor of computer applications": "bca",
        "bachelor of computer application": "bca",
        "mca": "mca",
        "m c a": "mca",
        "master of computer applications": "mca",
        "master of computer application": "mca",
        "bsc": "bsc",
        "b sc": "bsc",
        "bachelor of science": "bsc",
        "msc": "msc",
        "m sc": "msc",
        "master of science": "msc",
        "mba": "mba",
        "m b a": "mba",
        "master of business administration": "mba",
        "mtech": "mtech",
        "m tech": "mtech",
        "master of technology": "mtech",
        "me": "me",
        "m e": "me",
        "master of engineering": "me",
        "phd": "phd",
        "ph d": "phd",
        "doctorate": "phd",
        "diploma": "diploma",
        "bba": "bba",
        "bcom": "bcom",
        "b com": "bcom",
        "mcom": "mcom",
        "m com": "mcom",
        "ba": "ba",
        "b a": "ba",
        "ma": "ma",
        "m a": "ma",
    }
)

DEGREE_AMBIGUOUS_HINTS: Final[tuple[str, ...]] = (
    "equivalent",
    "related",
    "relevant",
    "similar",
    "other",
    "etc",
)

BRANCH_WILDCARDS: Final[frozenset[str]] = frozenset(
    {
        "all",
        "any",
        "all branches",
        "any branch",
        "all streams",
        "any stream",
        "all departments",
        "open to all",
    }
)

BRANCH_ALIASES: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "cse": "cse",
        "cs": "cse",
        "computer science": "cse",
        "computer science and engineering": "cse",
        "computer science engineering": "cse",
        "computer engineering": "cse",
        "computer engg": "cse",
        "comp sci": "cse",
        "csc": "cse",
        "csbs": "cse",
        "it": "it",
        "information technology": "it",
        "info tech": "it",
        "infotech": "it",
        "ece": "ece",
        "electronics and communication": "ece",
        "electronics and communication engineering": "ece",
        "electronics engineering": "ece",
        "entc": "ece",
        "electronics and telecommunication": "ece",
        "eee": "eee",
        "ee": "eee",
        "electrical": "eee",
        "electrical engineering": "eee",
        "electrical and electronics": "eee",
        "electrical and electronics engineering": "eee",
        "me": "me",
        "mech": "me",
        "mechanical": "me",
        "mechanical engineering": "me",
        "ce": "ce",
        "civil": "ce",
        "civil engineering": "ce",
        "ai": "ai_ml",
        "aiml": "ai_ml",
        "ai ml": "ai_ml",
        "artificial intelligence": "ai_ml",
        "artificial intelligence and machine learning": "ai_ml",
        "aids": "ai_ds",
        "ai ds": "ai_ds",
        "artificial intelligence and data science": "ai_ds",
        "ds": "data_science",
        "data science": "data_science",
        "data science and engineering": "data_science",
        "che": "chemical",
        "chem": "chemical",
        "chemical": "chemical",
        "chemical engineering": "chemical",
        "bt": "biotech",
        "biotech": "biotech",
        "biotechnology": "biotech",
        "aero": "aerospace",
        "aerospace": "aerospace",
        "aerospace engineering": "aerospace",
        "aeronautical": "aerospace",
        "aeronautical engineering": "aerospace",
        "mnc": "mnc",
        "mathematics and computing": "mnc",
        "math and computing": "mnc",
        "mathematics": "mnc",
    }
)

BRANCH_AMBIGUOUS_HINTS: Final[tuple[str, ...]] = (
    "circuit",
    "related",
    "allied",
    "equivalent",
    "relevant",
    "interdisciplinary",
    "stem",
    "etc",
    "other",
    "non-cs",
    "non cs",
)

CITY_ALIASES: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "bengaluru": "bengaluru",
        "bangalore": "bengaluru",
        "blr": "bengaluru",
        "mumbai": "mumbai",
        "bombay": "mumbai",
        "navi mumbai": "mumbai",
        "delhi": "delhi",
        "new delhi": "delhi",
        "ncr": "delhi",
        "delhi ncr": "delhi",
        "gurgaon": "delhi",
        "gurugram": "delhi",
        "noida": "delhi",
        "faridabad": "delhi",
        "hyderabad": "hyderabad",
        "hyd": "hyderabad",
        "secunderabad": "hyderabad",
        "chennai": "chennai",
        "madras": "chennai",
        "pune": "pune",
        "kolkata": "kolkata",
        "calcutta": "kolkata",
        "ahmedabad": "ahmedabad",
        "gandhinagar": "ahmedabad",
        "kochi": "kochi",
        "cochin": "kochi",
        "jaipur": "jaipur",
        "chandigarh": "chandigarh",
        "bhubaneswar": "bhubaneswar",
        "indore": "indore",
    }
)

BROAD_LOCATION_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "pan india",
        "all india",
        "india",
        "multiple locations",
        "multiple cities",
        "anywhere in india",
        "nationwide",
    }
)

STRUCTURED_DEGREE_KEYS: Final[tuple[str, ...]] = ("allowed_degrees", "degrees", "degree")
STRUCTURED_BRANCH_KEYS: Final[tuple[str, ...]] = ("allowed_branches", "branches", "branch")
STRUCTURED_YEAR_KEYS: Final[tuple[str, ...]] = ("allowed_years", "years", "academic_years")
STRUCTURED_GRAD_YEAR_KEYS: Final[tuple[str, ...]] = (
    "allowed_graduation_years",
    "graduation_years",
    "batches",
)
KNOWN_ELIGIBILITY_KEYS: Final[frozenset[str]] = frozenset(
    {
        *STRUCTURED_DEGREE_KEYS,
        *STRUCTURED_BRANCH_KEYS,
        *STRUCTURED_YEAR_KEYS,
        *STRUCTURED_GRAD_YEAR_KEYS,
        "min_year",
        "max_year",
        "min_graduation_year",
        "max_graduation_year",
        "open_to_all",
    }
)

UNMAPPED_ELIGIBILITY_KEY_LABELS: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "min_cgpa": "minimum CGPA",
        "cgpa": "CGPA requirement",
        "min_percentage": "minimum percentage",
        "percentage": "percentage requirement",
        "gender": "gender eligibility",
        "citizenship": "citizenship / nationality",
        "nationality": "citizenship / nationality",
        "domicile": "state domicile",
        "income_limit": "family income cap",
        "income_cap": "family income cap",
        "max_income": "family income cap",
        "age_min": "minimum age",
        "age_max": "maximum age",
        "work_authorization": "work authorization",
        "backlogs_allowed": "backlog policy",
        "other_requirements": "additional eligibility criteria",
        "custom_restrictions": "custom restrictions",
    }
)

UNMAPPED_TEXT_PATTERNS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"\b(cgpa|sgpa|gpa)\b", re.IGNORECASE), "CGPA/GPA requirement in description"),
    (
        re.compile(r"\b\d{2,3}\s*%|percentage|minimum marks|aggregate\b", re.IGNORECASE),
        "academic percentage/marks threshold in eligibility text",
    ),
    (
        re.compile(r"\b(women|female|girls only|transgender)\b", re.IGNORECASE),
        "gender-specific restriction in eligibility text",
    ),
    (
        re.compile(
            r"\b(citizen|citizenship|nationality|indian national|domicile)\b", re.IGNORECASE
        ),
        "citizenship or domicile restriction in eligibility text",
    ),
    (
        re.compile(
            r"\b(family income|annual income|income cap|ews|sc/st|obc|pwd)\b", re.IGNORECASE
        ),
        "income or demographic category requirement in eligibility text",
    ),
    (
        re.compile(r"\b(no active backlog|no backlogs|zero backlogs|arrears)\b", re.IGNORECASE),
        "academic backlog requirement in eligibility text",
    ),
    (
        re.compile(r"\b(age limit|years of age|born after|born before)\b", re.IGNORECASE),
        "age restriction in eligibility text",
    ),
)

TEXT_MENTIONS_DEGREE_OR_BRANCH: Final[re.Pattern[str]] = re.compile(
    r"\b(b\.?\s*tech|b\.?\s*e\.?|m\.?\s*tech|bca|mca|b\.?\s*sc|m\.?\s*sc|mba|"
    r"cse|ece|eee|mechanical|civil|it branch|1st year|2nd year|3rd year|4th year|"
    r"final year|pre-final|batch of 20\d{2}|20\d{2} batch|graduating in 20\d{2})\b",
    re.IGNORECASE,
)


def clean_alias_text(raw: str) -> str:
    """Lowercase, normalize punctuation/connectors, and collapse whitespace."""
    normalized = raw.strip().lower()
    normalized = normalized.replace("&", " and ")
    normalized = re.sub(r"[.\-()]+", " ", normalized)
    return " ".join(normalized.split())


def split_compound_tokens(raw: str) -> list[str]:
    """Split compound delimiter-separated tokens like 'B.Tech/B.E.' or 'CSE, IT'."""
    parts = re.split(r"[/,|;]+|\bor\b", raw, flags=re.IGNORECASE)
    return [part.strip() for part in parts if part and part.strip()]


def normalize_degree_tokens(raw: str) -> tuple[set[str] | None, bool]:
    """Normalize a degree string into canonical code(s) or wildcard/ambiguous indicator.

    Returns (tokens, is_ambiguous):
    - ({"all"}, False) when open to all degrees
    - ({"btech"}, False) or ({"btech", "be"}, False) when cleanly mapped
    - (None, True) when text cannot be safely interpreted without guessing
    """
    cleaned_full = clean_alias_text(raw)
    if not cleaned_full:
        return None, True
    if cleaned_full in DEGREE_WILDCARDS:
        return {"all"}, False

    tokens: set[str] = set()
    for part in split_compound_tokens(raw):
        cleaned = clean_alias_text(part)
        if not cleaned:
            continue
        if cleaned in DEGREE_WILDCARDS:
            return {"all"}, False
        if any(hint in cleaned for hint in DEGREE_AMBIGUOUS_HINTS):
            return None, True
        mapped = DEGREE_ALIASES.get(cleaned)
        if mapped is None:
            return None, True
        tokens.add(mapped)

    if not tokens:
        return None, True
    return tokens, False


def normalize_student_degree(raw: str | None) -> str | None:
    """Normalize a student's single stored degree value ('other' stays 'other')."""
    if raw is None or not raw.strip():
        return None
    cleaned = clean_alias_text(raw)
    if cleaned == "other":
        return "other"
    return DEGREE_ALIASES.get(cleaned, cleaned)


def normalize_branch_tokens(raw: str) -> tuple[set[str] | None, bool]:
    """Normalize an opportunity branch entry into canonical branch token(s).

    Returns (tokens, is_ambiguous). Unknown specific single-discipline names normalize
    to cleaned plain text when safe; vague descriptors flag ambiguity instead of guessing.
    """
    cleaned_full = clean_alias_text(raw)
    if not cleaned_full:
        return None, True
    if cleaned_full in BRANCH_WILDCARDS:
        return {"all"}, False

    tokens: set[str] = set()
    for part in split_compound_tokens(raw):
        cleaned = clean_alias_text(part)
        if not cleaned:
            continue
        if cleaned in BRANCH_WILDCARDS:
            return {"all"}, False
        if any(re.search(rf"\b{re.escape(hint)}\b", cleaned) for hint in BRANCH_AMBIGUOUS_HINTS):
            return None, True
        mapped = BRANCH_ALIASES.get(cleaned)
        if mapped is not None:
            tokens.add(mapped)
        elif len(cleaned.split()) <= 4:
            # Specific unambiguous branch name outside standard alias dictionary.
            tokens.add(cleaned)
        else:
            return None, True

    if not tokens:
        return None, True
    return tokens, False


def normalize_student_branch(raw: str | None) -> str | None:
    """Normalize a student's profile branch into canonical branch code when possible."""
    if raw is None or not raw.strip():
        return None
    cleaned = clean_alias_text(raw)
    if not cleaned:
        return None
    return BRANCH_ALIASES.get(cleaned, cleaned)


def normalize_city_token(raw: str) -> str:
    """Normalize an Indian city string using CITY_ALIASES."""
    cleaned = clean_alias_text(raw)
    return CITY_ALIASES.get(cleaned, cleaned)
