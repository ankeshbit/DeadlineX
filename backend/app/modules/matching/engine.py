"""Pure, deterministic rule-based eligibility and recommendation scoring engine."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.modules.matching.rules import (
    BROAD_LOCATION_TOKENS,
    KNOWN_ELIGIBILITY_KEYS,
    MATCHING_ALGORITHM_VERSION,
    SCORE_WEIGHTS,
    STRUCTURED_BRANCH_KEYS,
    STRUCTURED_DEGREE_KEYS,
    STRUCTURED_GRAD_YEAR_KEYS,
    STRUCTURED_YEAR_KEYS,
    TEXT_MENTIONS_DEGREE_OR_BRANCH,
    UNMAPPED_ELIGIBILITY_KEY_LABELS,
    UNMAPPED_TEXT_PATTERNS,
    clean_alias_text,
    normalize_branch_tokens,
    normalize_city_token,
    normalize_degree_tokens,
    normalize_student_branch,
    normalize_student_degree,
)

EligibilityStatus = Literal["eligible", "possibly_eligible", "not_eligible", "unknown"]
ReasonResult = Literal["pass", "fail", "unknown"]


@dataclass(frozen=True, slots=True)
class SkillInputData:
    """Skill entry attached to an opportunity."""

    skill_id: UUID
    name: str
    is_required: bool


@dataclass(frozen=True, slots=True)
class StudentMatchProfile:
    """Immutable student profile snapshot consumed by the pure matching engine."""

    user_id: UUID
    college: str | None
    degree: str | None
    branch: str | None
    current_year: int | None
    graduation_year: int | None
    interests: tuple[str, ...]
    preferred_category_ids: tuple[UUID, ...]
    preferred_locations: tuple[str, ...]
    work_mode_pref: str | None
    skill_ids: frozenset[UUID]
    profile_version: int


@dataclass(frozen=True, slots=True)
class OpportunityMatchTarget:
    """Immutable opportunity snapshot consumed by the pure matching engine."""

    opportunity_id: UUID
    category_id: UUID
    category_name: str
    title: str
    summary: str | None
    description: str | None
    eligibility_text: str | None
    eligibility: dict[str, Any]
    deadline_at: datetime | None
    location: str | None
    work_mode: str | None
    compensation_text: str | None
    published_at: datetime | None
    skills: tuple[SkillInputData, ...]
    opportunity_version: int


@dataclass(frozen=True, slots=True)
class CriterionReason:
    """Single explainable eligibility or preference check entry."""

    criterion: str
    result: ReasonResult
    text: str

    def to_dict(self) -> dict[str, str]:
        return {
            "criterion": self.criterion,
            "result": self.result,
            "text": self.text,
        }


@dataclass(frozen=True, slots=True)
class MissingInfoWarning:
    """Explicit gap warning for missing profile or opportunity fields."""

    source: Literal["profile", "opportunity"]
    field: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "source": self.source,
            "field": self.field,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class ScoreComponentBreakdown:
    """Weighted score contribution for one scoring component."""

    key: str
    label: str
    score: int
    max_score: int
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "score": self.score,
            "max_score": self.max_score,
            "explanation": self.explanation,
        }


@dataclass(frozen=True, slots=True)
class MatchEvaluationResult:
    """Complete deterministic output of evaluating one student against one opportunity."""

    eligibility_status: EligibilityStatus
    match_score: int
    reasons: tuple[CriterionReason, ...]
    missing_info: tuple[MissingInfoWarning, ...]
    components: tuple[ScoreComponentBreakdown, ...]
    matched_skills: tuple[str, ...]
    missing_required_skills: tuple[str, ...]
    missing_optional_skills: tuple[str, ...]
    disqualified_by_eligibility: bool
    algorithm_version: str = MATCHING_ALGORITHM_VERSION

    def to_score_breakdown_dict(self) -> dict[str, Any]:
        """Serialize score breakdown into the persisted JSONB payload."""
        return {
            "algorithm_version": self.algorithm_version,
            "total_score": self.match_score,
            "disqualified_by_eligibility": self.disqualified_by_eligibility,
            "weights": dict(SCORE_WEIGHTS),
            "components": [component.to_dict() for component in self.components],
            "matched_skills": list(self.matched_skills),
            "missing_required_skills": list(self.missing_required_skills),
            "missing_optional_skills": list(self.missing_optional_skills),
        }


def _first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _coerce_str_items(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        cleaned = raw.strip()
        return [cleaned] if cleaned else []
    if isinstance(raw, Iterable) and not isinstance(raw, (bytes, bytearray, dict)):
        items: list[str] = []
        for entry in raw:
            if isinstance(entry, str) and entry.strip():
                items.append(entry.strip())
            elif entry is not None:
                items.append(str(entry).strip())
        return [item for item in items if item]
    return []


def _parse_int_year(raw: Any, *, min_val: int, max_val: int) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if min_val <= raw <= max_val else None
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        ordinal_match = re.fullmatch(r"([1-6])(?:st|nd|rd|th)?(?:\s*year)?", cleaned)
        if ordinal_match:
            val = int(ordinal_match.group(1))
            return val if min_val <= val <= max_val else None
        if re.fullmatch(r"\d{1,4}", cleaned):
            val = int(cleaned)
            return val if min_val <= val <= max_val else None
    return None


def _parse_year_constraint(
    eligibility: dict[str, Any],
    *,
    list_keys: tuple[str, ...],
    min_key: str,
    max_key: str,
    min_val: int,
    max_val: int,
) -> tuple[bool, set[int], bool]:
    """Return (is_specified, allowed_ints, is_ambiguous)."""
    raw_list = _first_present(eligibility, list_keys)
    raw_min = eligibility.get(min_key)
    raw_max = eligibility.get(max_key)

    if raw_list is None and raw_min is None and raw_max is None:
        return False, set(), False

    allowed: set[int] = set()
    ambiguous = False

    if raw_list is not None:
        entries = (
            list(raw_list)
            if isinstance(raw_list, Iterable) and not isinstance(raw_list, (str, bytes, dict))
            else [raw_list]
        )
        if not entries:
            ambiguous = True
        for entry in entries:
            parsed = _parse_int_year(entry, min_val=min_val, max_val=max_val)
            if parsed is None:
                ambiguous = True
            else:
                allowed.add(parsed)

    if raw_min is not None or raw_max is not None:
        lo = (
            _parse_int_year(raw_min, min_val=min_val, max_val=max_val)
            if raw_min is not None
            else min_val
        )
        hi = (
            _parse_int_year(raw_max, min_val=min_val, max_val=max_val)
            if raw_max is not None
            else max_val
        )
        if lo is None or hi is None or lo > hi:
            ambiguous = True
        else:
            range_set = set(range(lo, hi + 1))
            allowed = (
                allowed & range_set if raw_list is not None and allowed else allowed | range_set
            )

    return True, allowed, ambiguous or (not allowed)


def _evaluate_hard_criteria(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
) -> tuple[list[CriterionReason], list[MissingInfoWarning], int, int]:
    """Evaluate all structured hard criteria and detect unmapped restrictions.

    Returns (reasons, missing_info, passed_structured_count, total_structured_count).
    """
    eligibility = opp.eligibility or {}
    reasons: list[CriterionReason] = []
    missing_info: list[MissingInfoWarning] = []
    passed_structured = 0
    total_structured = 0

    # 1. Degree check
    raw_degrees = _first_present(eligibility, STRUCTURED_DEGREE_KEYS)
    if raw_degrees is not None:
        degree_entries = _coerce_str_items(raw_degrees)
        if degree_entries:
            total_structured += 1
            parsed_degrees: set[str] = set()
            ambiguous_degree = False
            for entry in degree_entries:
                tokens, is_ambig = normalize_degree_tokens(entry)
                if is_ambig or tokens is None:
                    ambiguous_degree = True
                else:
                    parsed_degrees.update(tokens)

            student_deg = normalize_student_degree(student.degree)
            if "all" in parsed_degrees:
                if student_deg is None:
                    reasons.append(
                        CriterionReason(
                            criterion="degree",
                            result="unknown",
                            text="Opportunity is open to all degrees, but your degree is missing.",
                        )
                    )
                    missing_info.append(
                        MissingInfoWarning(
                            source="profile",
                            field="degree",
                            message=(
                                "Set your degree in your profile to confirm degree eligibility."
                            ),
                        )
                    )
                else:
                    passed_structured += 1
                    reasons.append(
                        CriterionReason(
                            criterion="degree",
                            result="pass",
                            text=(
                                f"Open to all degrees — matches your {student_deg.upper()} degree."
                            ),
                        )
                    )
            elif ambiguous_degree and (student_deg is None or student_deg not in parsed_degrees):
                reasons.append(
                    CriterionReason(
                        criterion="degree",
                        result="unknown",
                        text=(
                            "Degree requirement includes unmapped or broad terms — "
                            "verify on official page."
                        ),
                    )
                )
            elif student_deg is None:
                reasons.append(
                    CriterionReason(
                        criterion="degree",
                        result="unknown",
                        text=(
                            "Degree requirement specified, but your degree is missing "
                            "from your profile."
                        ),
                    )
                )
                missing_info.append(
                    MissingInfoWarning(
                        source="profile",
                        field="degree",
                        message=(
                            "Add your degree to confirm whether you meet the degree requirement."
                        ),
                    )
                )
            elif student_deg == "other":
                reasons.append(
                    CriterionReason(
                        criterion="degree",
                        result="unknown",
                        text=(
                            f"Opportunity specifies "
                            f"{', '.join(sorted(d.upper() for d in parsed_degrees))}; "
                            "your profile lists 'other', which cannot be confirmed automatically."
                        ),
                    )
                )
            elif student_deg in parsed_degrees:
                passed_structured += 1
                reasons.append(
                    CriterionReason(
                        criterion="degree",
                        result="pass",
                        text=(
                            f"Open to {', '.join(sorted(d.upper() for d in parsed_degrees))} — "
                            f"matches your {student_deg.upper()} degree."
                        ),
                    )
                )
            else:
                reasons.append(
                    CriterionReason(
                        criterion="degree",
                        result="fail",
                        text=(
                            f"Requires {', '.join(sorted(d.upper() for d in parsed_degrees))}, "
                            f"but your profile lists {student_deg.upper()}."
                        ),
                    )
                )
        elif raw_degrees != []:
            reasons.append(
                CriterionReason(
                    criterion="degree",
                    result="unknown",
                    text="Opportunity degree rule is empty or unreadable.",
                )
            )

    # 2. Branch check
    raw_branches = _first_present(eligibility, STRUCTURED_BRANCH_KEYS)
    if raw_branches is not None:
        branch_entries = _coerce_str_items(raw_branches)
        if branch_entries:
            total_structured += 1
            parsed_branches: set[str] = set()
            ambiguous_branch = False
            for entry in branch_entries:
                tokens, is_ambig = normalize_branch_tokens(entry)
                if is_ambig or tokens is None:
                    ambiguous_branch = True
                else:
                    parsed_branches.update(tokens)

            student_branch = normalize_student_branch(student.branch)
            if "all" in parsed_branches:
                if student_branch is None:
                    reasons.append(
                        CriterionReason(
                            criterion="branch",
                            result="unknown",
                            text=(
                                "Open to all branches, but your branch is missing "
                                "from your profile."
                            ),
                        )
                    )
                    missing_info.append(
                        MissingInfoWarning(
                            source="profile",
                            field="branch",
                            message="Add your branch/specialization to confirm branch eligibility.",
                        )
                    )
                else:
                    passed_structured += 1
                    reasons.append(
                        CriterionReason(
                            criterion="branch",
                            result="pass",
                            text=(
                                f"Open to all branches — matches your "
                                f"{student_branch.upper()} branch."
                            ),
                        )
                    )
            elif student_branch is None:
                reasons.append(
                    CriterionReason(
                        criterion="branch",
                        result="unknown",
                        text=(
                            "Branch requirement specified, but your branch is missing "
                            "from your profile."
                        ),
                    )
                )
                missing_info.append(
                    MissingInfoWarning(
                        source="profile",
                        field="branch",
                        message="Set your academic branch to verify branch eligibility.",
                    )
                )
            elif student_branch in parsed_branches:
                passed_structured += 1
                reasons.append(
                    CriterionReason(
                        criterion="branch",
                        result="pass",
                        text=(
                            f"Open to {', '.join(sorted(b.upper() for b in parsed_branches))} — "
                            f"matches your {student_branch.upper()} branch."
                        ),
                    )
                )
            elif ambiguous_branch:
                reasons.append(
                    CriterionReason(
                        criterion="branch",
                        result="unknown",
                        text=(
                            "Branch requirement contains broad/related branch phrasing "
                            "that cannot be verified safely — check the official listing."
                        ),
                    )
                )
            else:
                reasons.append(
                    CriterionReason(
                        criterion="branch",
                        result="fail",
                        text=(
                            f"Restricted to "
                            f"{', '.join(sorted(b.upper() for b in parsed_branches))}, "
                            f"whereas your branch is {student_branch.upper()}."
                        ),
                    )
                )

    # 3. Academic year check
    yr_spec, allowed_years, yr_ambig = _parse_year_constraint(
        eligibility,
        list_keys=STRUCTURED_YEAR_KEYS,
        min_key="min_year",
        max_key="max_year",
        min_val=1,
        max_val=6,
    )
    if yr_spec:
        total_structured += 1
        if yr_ambig:
            reasons.append(
                CriterionReason(
                    criterion="current_year",
                    result="unknown",
                    text="Academic year restriction could not be interpreted cleanly.",
                )
            )
        elif student.current_year is None:
            reasons.append(
                CriterionReason(
                    criterion="current_year",
                    result="unknown",
                    text=(
                        "Academic year is required by this opportunity, "
                        "but missing in your profile."
                    ),
                )
            )
            missing_info.append(
                MissingInfoWarning(
                    source="profile",
                    field="current_year",
                    message="Set your current academic year to check year-level eligibility.",
                )
            )
        elif student.current_year in allowed_years:
            passed_structured += 1
            years_str = ", ".join(str(y) for y in sorted(allowed_years))
            reasons.append(
                CriterionReason(
                    criterion="current_year",
                    result="pass",
                    text=(
                        f"Open to year {years_str} — matches your current year "
                        f"({student.current_year})."
                    ),
                )
            )
        else:
            years_str = ", ".join(str(y) for y in sorted(allowed_years))
            reasons.append(
                CriterionReason(
                    criterion="current_year",
                    result="fail",
                    text=(
                        f"Restricted to academic year {years_str}; "
                        f"your profile is year {student.current_year}."
                    ),
                )
            )

    # 4. Graduation year check
    grad_spec, allowed_grad_years, grad_ambig = _parse_year_constraint(
        eligibility,
        list_keys=STRUCTURED_GRAD_YEAR_KEYS,
        min_key="min_graduation_year",
        max_key="max_graduation_year",
        min_val=2020,
        max_val=2040,
    )
    if grad_spec:
        total_structured += 1
        if grad_ambig:
            reasons.append(
                CriterionReason(
                    criterion="graduation_year",
                    result="unknown",
                    text="Graduation year requirement could not be interpreted cleanly.",
                )
            )
        elif student.graduation_year is None:
            reasons.append(
                CriterionReason(
                    criterion="graduation_year",
                    result="unknown",
                    text=(
                        "Graduation year is specified on the listing, "
                        "but missing from your profile."
                    ),
                )
            )
            missing_info.append(
                MissingInfoWarning(
                    source="profile",
                    field="graduation_year",
                    message="Add your expected graduation year to verify batch eligibility.",
                )
            )
        elif student.graduation_year in allowed_grad_years:
            passed_structured += 1
            batches = ", ".join(str(y) for y in sorted(allowed_grad_years))
            reasons.append(
                CriterionReason(
                    criterion="graduation_year",
                    result="pass",
                    text=(
                        f"Open to graduation batch {batches} — "
                        f"matches your {student.graduation_year} batch."
                    ),
                )
            )
        else:
            batches = ", ".join(str(y) for y in sorted(allowed_grad_years))
            reasons.append(
                CriterionReason(
                    criterion="graduation_year",
                    result="fail",
                    text=(
                        f"Restricted to graduation batch {batches}; "
                        f"your profile lists {student.graduation_year}."
                    ),
                )
            )

    # 5. Explicit open_to_all flag
    if eligibility.get("open_to_all") is True and total_structured == 0:
        total_structured += 1
        if student.degree is not None and student.branch is not None:
            passed_structured += 1
            reasons.append(
                CriterionReason(
                    criterion="open_to_all",
                    result="pass",
                    text="Listing is marked open to all college students.",
                )
            )
        else:
            reasons.append(
                CriterionReason(
                    criterion="open_to_all",
                    result="unknown",
                    text=(
                        "Listing appears open to students, but your academic profile is incomplete."
                    ),
                )
            )
            if student.degree is None:
                missing_info.append(
                    MissingInfoWarning(
                        source="profile",
                        field="degree",
                        message="Complete your degree in your profile to confirm eligibility.",
                    )
                )
            if student.branch is None:
                missing_info.append(
                    MissingInfoWarning(
                        source="profile",
                        field="branch",
                        message="Complete your branch in your profile to confirm eligibility.",
                    )
                )

    # 6. Unmapped structured keys (e.g. min_cgpa, gender, citizenship, income_limit)
    for key, val in eligibility.items():
        if key in KNOWN_ELIGIBILITY_KEYS or val is None or val == "" or val == [] or val is False:
            continue
        label = UNMAPPED_ELIGIBILITY_KEY_LABELS.get(key, f"additional criterion ({key})")
        reasons.append(
            CriterionReason(
                criterion="unmapped_requirement",
                result="unknown",
                text=(
                    f"Listing includes {label} ({val}), which cannot be verified "
                    "against your profile automatically."
                ),
            )
        )

    # 7. Unmapped requirements mentioned in free-text eligibility_text
    if opp.eligibility_text:
        matched_text_labels: list[str] = []
        for pattern, label in UNMAPPED_TEXT_PATTERNS:
            if pattern.search(opp.eligibility_text):
                matched_text_labels.append(label)
        if matched_text_labels:
            reasons.append(
                CriterionReason(
                    criterion="unmapped_text_requirement",
                    result="unknown",
                    text=(
                        f"Eligibility text mentions {', '.join(matched_text_labels)} — "
                        "confirm on official page."
                    ),
                )
            )
        elif total_structured == 0 and TEXT_MENTIONS_DEGREE_OR_BRANCH.search(opp.eligibility_text):
            reasons.append(
                CriterionReason(
                    criterion="unstructured_eligibility_text",
                    result="unknown",
                    text=(
                        "Eligibility text mentions degree, branch, or batch criteria not yet "
                        "mapped to structured fields — verify on the official page."
                    ),
                )
            )

    return reasons, missing_info, passed_structured, total_structured


def _score_skills(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
) -> tuple[
    ScoreComponentBreakdown,
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    list[MissingInfoWarning],
]:
    max_weight = SCORE_WEIGHTS["skills"]
    required = [s for s in opp.skills if s.is_required]
    optional = [s for s in opp.skills if not s.is_required]

    matched_names = tuple(sorted([s.name for s in opp.skills if s.skill_id in student.skill_ids]))
    missing_req = tuple(sorted([s.name for s in required if s.skill_id not in student.skill_ids]))
    missing_opt = tuple(sorted([s.name for s in optional if s.skill_id not in student.skill_ids]))
    warnings: list[MissingInfoWarning] = []

    if not opp.skills:
        warnings.append(
            MissingInfoWarning(
                source="opportunity",
                field="skills",
                message="Opportunity does not specify required or optional skills.",
            )
        )
        return (
            ScoreComponentBreakdown(
                key="skills",
                label="Skills match",
                score=0,
                max_score=max_weight,
                explanation=(
                    "No skills listed on this opportunity "
                    "(0 pts; missing opportunity fields are not credited)."
                ),
            ),
            matched_names,
            missing_req,
            missing_opt,
            warnings,
        )

    if not student.skill_ids:
        warnings.append(
            MissingInfoWarning(
                source="profile",
                field="skills",
                message="Add skills to your profile to improve skill match accuracy.",
            )
        )

    req_matched = sum(1 for s in required if s.skill_id in student.skill_ids)
    opt_matched = sum(1 for s in optional if s.skill_id in student.skill_ids)

    if required and optional:
        req_pts = 32.0 * (req_matched / len(required))
        opt_pts = 8.0 * (opt_matched / len(optional))
        score = round(req_pts + opt_pts)
        explanation = (
            f"Matched {req_matched}/{len(required)} required skills and "
            f"{opt_matched}/{len(optional)} optional skills."
        )
    elif required:
        score = round(max_weight * (req_matched / len(required)))
        explanation = f"Matched {req_matched}/{len(required)} required skills."
    else:
        score = round(20.0 + 20.0 * (opt_matched / len(optional)))
        explanation = (
            f"No mandatory skills listed; matched {opt_matched}/{len(optional)} optional skills."
        )

    score = max(0, min(max_weight, score))
    return (
        ScoreComponentBreakdown(
            key="skills",
            label="Skills match",
            score=score,
            max_score=max_weight,
            explanation=explanation,
        ),
        matched_names,
        missing_req,
        missing_opt,
        warnings,
    )


def _score_academic_relevance(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
    *,
    eligibility_status: EligibilityStatus,
    passed_structured: int,
    total_structured: int,
) -> ScoreComponentBreakdown:
    max_weight = SCORE_WEIGHTS["academic_relevance"]
    academic_cap = 15
    interest_cap = 10

    if eligibility_status == "not_eligible":
        academic_pts = 0
        academic_note = "0/15 due to a hard academic requirement mismatch"
    elif total_structured == 0:
        academic_pts = 0
        academic_note = "0/15 because structured academic criteria are not specified"
    elif opp.eligibility.get("open_to_all") is True and len(opp.eligibility) == 1:
        academic_pts = 10 if eligibility_status == "eligible" else 5
        academic_note = f"{academic_pts}/15 (general open-to-all listing)"
    else:
        ratio = passed_structured / total_structured
        academic_pts = round(academic_cap * ratio)
        academic_note = (
            f"{academic_pts}/15 ({passed_structured}/{total_structured} "
            "structured criteria satisfied)"
        )

    has_descriptive_text = bool(
        (opp.summary and opp.summary.strip()) or (opp.description and opp.description.strip())
    )
    corpus = " ".join(
        part
        for part in (
            opp.title,
            opp.summary or "",
            opp.description or "",
            opp.category_name,
            opp.eligibility_text or "",
        )
        if part
    ).lower()

    if not has_descriptive_text:
        interest_pts = 0
        interest_note = "0/10 (insufficient opportunity description)"
    elif not student.interests:
        interest_pts = 5
        interest_note = "5/10 neutral (no personal interests configured)"
    else:
        matched_interests = [
            term
            for term in student.interests
            if clean_alias_text(term)
            and re.search(rf"\b{re.escape(term.strip().lower())}\b", corpus)
        ]
        if len(matched_interests) >= 2 or len(matched_interests) == len(student.interests):
            interest_pts = interest_cap
        elif len(matched_interests) == 1:
            interest_pts = 7
        else:
            interest_pts = 0
        interest_note = (
            f"{interest_pts}/10 ({len(matched_interests)}/{len(student.interests)} "
            "interests matched)"
        )

    total = max(0, min(max_weight, academic_pts + interest_pts))
    return ScoreComponentBreakdown(
        key="academic_relevance",
        label="Academic & profile relevance",
        score=total,
        max_score=max_weight,
        explanation=f"Academic: {academic_note}; Interests: {interest_note}.",
    )


def _score_category_preference(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
) -> ScoreComponentBreakdown:
    max_weight = SCORE_WEIGHTS["category_preference"]
    if not student.preferred_category_ids:
        return ScoreComponentBreakdown(
            key="category_preference",
            label="Category preference",
            score=8,
            max_score=max_weight,
            explanation="Neutral score (8/15): no preferred categories configured in your profile.",
        )

    if opp.category_id in student.preferred_category_ids:
        return ScoreComponentBreakdown(
            key="category_preference",
            label="Category preference",
            score=max_weight,
            max_score=max_weight,
            explanation=f"Matches your preferred category ({opp.category_name}).",
        )

    return ScoreComponentBreakdown(
        key="category_preference",
        label="Category preference",
        score=0,
        max_score=max_weight,
        explanation=f"{opp.category_name} is not in your preferred categories.",
    )


def _location_matches(preferred_locations: tuple[str, ...], opp_location: str) -> bool:
    opp_norm = clean_alias_text(opp_location)
    if not opp_norm:
        return False
    opp_tokens = {
        normalize_city_token(part.strip()) for part in opp_location.split(",") if part.strip()
    }
    opp_tokens.add(normalize_city_token(opp_norm))

    for pref in preferred_locations:
        pref_clean = clean_alias_text(pref)
        if not pref_clean:
            continue
        pref_city = normalize_city_token(pref_clean)
        if pref_city in opp_tokens or re.search(rf"\b{re.escape(pref_city)}\b", opp_norm):
            return True
    return False


def _score_location_and_work_mode(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
) -> ScoreComponentBreakdown:
    max_weight = SCORE_WEIGHTS["location_work_mode"]
    if opp.work_mode is None and opp.location is None:
        return ScoreComponentBreakdown(
            key="location_work_mode",
            label="Location & work-mode preference",
            score=0,
            max_score=max_weight,
            explanation="Opportunity does not specify work mode or location (0 pts).",
        )

    if student.work_mode_pref is None and not student.preferred_locations:
        return ScoreComponentBreakdown(
            key="location_work_mode",
            label="Location & work-mode preference",
            score=5,
            max_score=max_weight,
            explanation="Neutral score (5/10): no location or work-mode preferences configured.",
        )

    if opp.work_mode == "remote":
        if student.work_mode_pref in ("remote", "any"):
            score = 10
            note = "Remote opportunity matches your remote/flexible preference."
        elif student.work_mode_pref is None:
            score = 8
            note = "Remote opportunity is compatible with location preferences."
        elif student.work_mode_pref == "hybrid":
            score = 6
            note = "Remote opportunity partially fits your hybrid preference."
        else:
            score = 0
            note = "Remote opportunity differs from your on-site preference."
        return ScoreComponentBreakdown(
            key="location_work_mode",
            label="Location & work-mode preference",
            score=score,
            max_score=max_weight,
            explanation=note,
        )

    mode_pts = 0
    if opp.work_mode is not None:
        if student.work_mode_pref is None:
            mode_pts = 3
        elif student.work_mode_pref in ("any", opp.work_mode):
            mode_pts = 5
        elif (student.work_mode_pref, opp.work_mode) in {
            ("hybrid", "onsite"),
            ("onsite", "hybrid"),
        }:
            mode_pts = 3
        elif student.work_mode_pref == "remote" and opp.work_mode == "hybrid":
            mode_pts = 2

    loc_pts = 0
    if opp.location is not None:
        if not student.preferred_locations:
            loc_pts = 3
        elif _location_matches(student.preferred_locations, opp.location):
            loc_pts = 5
        elif any(token in clean_alias_text(opp.location) for token in BROAD_LOCATION_TOKENS):
            loc_pts = 4

    total = max(0, min(max_weight, mode_pts + loc_pts))
    return ScoreComponentBreakdown(
        key="location_work_mode",
        label="Location & work-mode preference",
        score=total,
        max_score=max_weight,
        explanation=f"Work-mode score {mode_pts}/5; location score {loc_pts}/5.",
    )


def _score_completeness_and_freshness(
    opp: OpportunityMatchTarget,
    *,
    now: datetime,
) -> ScoreComponentBreakdown:
    max_weight = SCORE_WEIGHTS["completeness_freshness"]

    completeness = 0
    if opp.summary or opp.description:
        completeness += 2
    if opp.eligibility or opp.eligibility_text:
        completeness += 1
    if opp.deadline_at is not None:
        completeness += 1
    if opp.location or opp.work_mode:
        completeness += 1
    if opp.compensation_text or opp.skills:
        completeness += 1

    freshness = 0
    if opp.published_at is not None:
        age_days = max(0.0, (now - opp.published_at).total_seconds() / 86400.0)
        if age_days <= 7.0:
            freshness = 4
        elif age_days <= 14.0:
            freshness = 3
        elif age_days <= 30.0:
            freshness = 2
        else:
            freshness = 1

    total = max(0, min(max_weight, completeness + freshness))
    return ScoreComponentBreakdown(
        key="completeness_freshness",
        label="Opportunity completeness & freshness",
        score=total,
        max_score=max_weight,
        explanation=f"Completeness {completeness}/6; freshness {freshness}/4.",
    )


def evaluate_match(
    student: StudentMatchProfile,
    opp: OpportunityMatchTarget,
    *,
    now: datetime,
) -> MatchEvaluationResult:
    """Deterministically evaluate student eligibility and weighted recommendation score."""
    hard_reasons, missing_info, passed_structured, total_structured = _evaluate_hard_criteria(
        student, opp
    )

    has_fail = any(reason.result == "fail" for reason in hard_reasons)
    has_uncertainty = any(reason.result == "unknown" for reason in hard_reasons)
    has_pass = any(reason.result == "pass" for reason in hard_reasons)

    if has_fail:
        eligibility_status: EligibilityStatus = "not_eligible"
    elif has_uncertainty:
        eligibility_status = "possibly_eligible"
    elif has_pass:
        eligibility_status = "eligible"
    else:
        eligibility_status = "unknown"
        hard_reasons.append(
            CriterionReason(
                criterion="eligibility_data",
                result="unknown",
                text=(
                    "Eligibility requirements are not specified in structured form — "
                    "check the official page."
                ),
            )
        )
        missing_info.append(
            MissingInfoWarning(
                source="opportunity",
                field="eligibility",
                message="Listing has no structured degree, branch, or year criteria.",
            )
        )

    skills_comp, matched_skills, missing_req_skills, missing_opt_skills, skill_warnings = (
        _score_skills(student, opp)
    )
    academic_comp = _score_academic_relevance(
        student,
        opp,
        eligibility_status=eligibility_status,
        passed_structured=passed_structured,
        total_structured=total_structured,
    )
    category_comp = _score_category_preference(student, opp)
    location_comp = _score_location_and_work_mode(student, opp)
    freshness_comp = _score_completeness_and_freshness(opp, now=now)

    components = (skills_comp, academic_comp, category_comp, location_comp, freshness_comp)
    total_score = max(0, min(100, sum(component.score for component in components)))

    all_warnings: list[MissingInfoWarning] = []
    seen_warnings: set[tuple[str, str]] = set()
    for warning in [*missing_info, *skill_warnings]:
        key = (warning.source, warning.field)
        if key not in seen_warnings:
            seen_warnings.add(key)
            all_warnings.append(warning)

    return MatchEvaluationResult(
        eligibility_status=eligibility_status,
        match_score=total_score,
        reasons=tuple(hard_reasons),
        missing_info=tuple(all_warnings),
        components=components,
        matched_skills=matched_skills,
        missing_required_skills=missing_req_skills,
        missing_optional_skills=missing_opt_skills,
        disqualified_by_eligibility=eligibility_status == "not_eligible",
        algorithm_version=MATCHING_ALGORITHM_VERSION,
    )


def pick_summary_reason(
    eligibility_status: str,
    reasons: list[dict[str, Any]],
) -> str | None:
    """Pick the highest-priority human-readable reason for feed cards."""
    priority_order: tuple[str, ...]
    if eligibility_status == "not_eligible":
        priority_order = ("fail", "unknown", "pass")
    elif eligibility_status == "possibly_eligible":
        priority_order = ("unknown", "pass", "fail")
    else:
        priority_order = ("pass", "unknown", "fail")

    for target_result in priority_order:
        for reason in reasons:
            if reason.get("result") == target_result and isinstance(reason.get("text"), str):
                return str(reason["text"])
    return None
