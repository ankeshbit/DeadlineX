"""Pure unit tests for the deterministic rule-based eligibility & recommendation engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.modules.matching.engine import (
    OpportunityMatchTarget,
    SkillInputData,
    StudentMatchProfile,
    evaluate_match,
)
from app.modules.matching.rules import SCORE_WEIGHTS

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
CAT_INTERNSHIPS = uuid4()
CAT_HACKATHONS = uuid4()
SKILL_PY = uuid4()
SKILL_SQL = uuid4()
SKILL_DOCKER = uuid4()


def _student(**overrides: object) -> StudentMatchProfile:
    defaults: dict[str, object] = {
        "user_id": uuid4(),
        "college": "NIT Surathkal",
        "degree": "btech",
        "branch": "cse",
        "current_year": 3,
        "graduation_year": 2027,
        "interests": ("backend", "distributed systems"),
        "preferred_category_ids": (CAT_INTERNSHIPS,),
        "preferred_locations": ("Bengaluru",),
        "work_mode_pref": "remote",
        "skill_ids": frozenset({SKILL_PY, SKILL_SQL}),
        "profile_version": 1,
    }
    defaults.update(overrides)
    return StudentMatchProfile(**defaults)  # type: ignore[arg-type]


def _opportunity(**overrides: object) -> OpportunityMatchTarget:
    defaults: dict[str, object] = {
        "opportunity_id": uuid4(),
        "category_id": CAT_INTERNSHIPS,
        "category_name": "Internships",
        "title": "Backend Engineering Intern",
        "summary": "Build scalable distributed systems in Python.",
        "description": "Work on backend APIs and SQL storage.",
        "eligibility_text": None,
        "eligibility": {},
        "deadline_at": NOW + timedelta(days=10),
        "location": "Bengaluru",
        "work_mode": "remote",
        "compensation_text": "INR 50,000/month",
        "published_at": NOW - timedelta(days=2),
        "skills": (
            SkillInputData(skill_id=SKILL_PY, name="Python", is_required=True),
            SkillInputData(skill_id=SKILL_SQL, name="SQL", is_required=True),
        ),
        "opportunity_version": 1,
    }
    defaults.update(overrides)
    return OpportunityMatchTarget(**defaults)  # type: ignore[arg-type]


def test_weights_sum_to_100() -> None:
    assert sum(SCORE_WEIGHTS.values()) == 100
    assert dict(SCORE_WEIGHTS) == {
        "skills": 40,
        "academic_relevance": 25,
        "category_preference": 15,
        "location_work_mode": 10,
        "completeness_freshness": 10,
    }


def test_eligible_classification_and_perfect_score_breakdown() -> None:
    student = _student()
    opp = _opportunity(
        eligibility={
            "allowed_degrees": ["B.Tech", "B.E."],
            "allowed_branches": ["Computer Science and Engineering", "IT"],
            "allowed_years": [3, 4],
            "allowed_graduation_years": [2027],
        }
    )

    result = evaluate_match(student, opp, now=NOW)
    assert result.eligibility_status == "eligible"
    assert result.disqualified_by_eligibility is False
    assert result.match_score == 100
    assert sum(c.score for c in result.components) == result.match_score
    assert set(result.matched_skills) == {"Python", "SQL"}
    assert result.missing_required_skills == ()
    assert all(r.result == "pass" for r in result.reasons)
    assert result.missing_info == ()


def test_branch_and_degree_normalization_positive_and_negative_cases() -> None:
    opp = _opportunity(
        eligibility={
            "allowed_degrees": ["B.Tech/B.E."],
            "allowed_branches": ["Computer Science & Engineering", "Information Technology"],
        }
    )
    assert (
        evaluate_match(_student(degree="be", branch="comp sci"), opp, now=NOW).eligibility_status
        == "eligible"
    )
    assert (
        evaluate_match(
            _student(degree="btech", branch="info tech"), opp, now=NOW
        ).eligibility_status
        == "eligible"
    )
    # Unrelated values are never silently treated as equivalent
    assert (
        evaluate_match(_student(degree="mca", branch="cse"), opp, now=NOW).eligibility_status
        == "not_eligible"
    )
    assert (
        evaluate_match(_student(degree="btech", branch="ece"), opp, now=NOW).eligibility_status
        == "not_eligible"
    )
    assert (
        evaluate_match(
            _student(degree="btech", branch="mechanical engineering"), opp, now=NOW
        ).eligibility_status
        == "not_eligible"
    )


def test_degree_other_and_ambiguous_branch_produce_uncertainty_not_false_pass() -> None:
    opp_deg = _opportunity(eligibility={"allowed_degrees": ["B.Tech"]})
    res_other = evaluate_match(_student(degree="other"), opp_deg, now=NOW)
    assert res_other.eligibility_status == "possibly_eligible"
    assert any(r.criterion == "degree" and r.result == "unknown" for r in res_other.reasons)

    opp_ambig_branch = _opportunity(eligibility={"allowed_branches": ["CSE", "circuit branches"]})
    # Student in CSE explicitly satisfies "CSE" -> eligible
    assert (
        evaluate_match(_student(branch="cse"), opp_ambig_branch, now=NOW).eligibility_status
        == "eligible"
    )
    # Student in ECE hits ambiguous "circuit branches" -> possibly_eligible instead of guessing
    assert (
        evaluate_match(_student(branch="ece"), opp_ambig_branch, now=NOW).eligibility_status
        == "possibly_eligible"
    )


def test_academic_year_and_graduation_year_boundaries() -> None:
    opp = _opportunity(
        eligibility={
            "min_year": 2,
            "max_year": 3,
            "min_graduation_year": 2027,
            "max_graduation_year": 2028,
        }
    )
    assert (
        evaluate_match(
            _student(current_year=2, graduation_year=2027), opp, now=NOW
        ).eligibility_status
        == "eligible"
    )
    assert (
        evaluate_match(
            _student(current_year=3, graduation_year=2028), opp, now=NOW
        ).eligibility_status
        == "eligible"
    )
    assert (
        evaluate_match(
            _student(current_year=1, graduation_year=2027), opp, now=NOW
        ).eligibility_status
        == "not_eligible"
    )
    assert (
        evaluate_match(
            _student(current_year=4, graduation_year=2027), opp, now=NOW
        ).eligibility_status
        == "not_eligible"
    )
    assert (
        evaluate_match(
            _student(current_year=3, graduation_year=2026), opp, now=NOW
        ).eligibility_status
        == "not_eligible"
    )
    assert (
        evaluate_match(
            _student(current_year=3, graduation_year=2029), opp, now=NOW
        ).eligibility_status
        == "not_eligible"
    )


def test_missing_profile_data_never_yields_eligible() -> None:
    opp = _opportunity(
        eligibility={
            "allowed_degrees": ["btech"],
            "allowed_branches": ["cse"],
            "allowed_years": [3],
        }
    )
    incomplete = _student(branch=None, current_year=None, skill_ids=frozenset())
    res = evaluate_match(incomplete, opp, now=NOW)
    assert res.eligibility_status == "possibly_eligible"
    missing_fields = {(w.source, w.field) for w in res.missing_info}
    assert ("profile", "branch") in missing_fields
    assert ("profile", "current_year") in missing_fields
    assert ("profile", "skills") in missing_fields

    # Even open_to_all=True requires academic identity before claiming eligible
    open_opp = _opportunity(eligibility={"open_to_all": True})
    assert (
        evaluate_match(_student(degree=None, branch=None), open_opp, now=NOW).eligibility_status
        == "possibly_eligible"
    )
    assert evaluate_match(_student(), open_opp, now=NOW).eligibility_status == "eligible"


def test_missing_opportunity_eligibility_returns_unknown_without_fake_points() -> None:
    bare_opp = _opportunity(
        title="General Notice",
        eligibility={},
        eligibility_text=None,
        skills=(),
        location=None,
        work_mode=None,
        compensation_text=None,
        deadline_at=None,
        summary=None,
        description=None,
    )
    res = evaluate_match(_student(interests=()), bare_opp, now=NOW)
    assert res.eligibility_status == "unknown"
    by_key = {c.key: c for c in res.components}
    assert by_key["skills"].score == 0
    assert by_key["academic_relevance"].score == 0
    assert by_key["location_work_mode"].score == 0
    assert sum(c.score for c in res.components) == res.match_score


def test_unmapped_restrictions_yield_possibly_eligible_unless_hard_fail() -> None:
    opp_cgpa = _opportunity(
        eligibility={"allowed_degrees": ["btech"], "allowed_branches": ["cse"], "min_cgpa": 8.0}
    )
    res_uncertain = evaluate_match(_student(degree="btech", branch="cse"), opp_cgpa, now=NOW)
    assert res_uncertain.eligibility_status == "possibly_eligible"
    assert any(r.criterion == "unmapped_requirement" for r in res_uncertain.reasons)

    # Text-only CGPA/gender/citizenship requirements also produce uncertainty
    opp_text = _opportunity(
        eligibility={},
        eligibility_text="Open to women students with minimum 75% marks and Indian nationals.",
    )
    res_text = evaluate_match(_student(), opp_text, now=NOW)
    assert res_text.eligibility_status == "possibly_eligible"
    assert any(r.criterion == "unmapped_text_requirement" for r in res_text.reasons)


def test_hard_ineligibility_always_overrides_high_skill_and_preference_scores() -> None:
    opp = _opportunity(
        eligibility={"allowed_branches": ["ece"]},  # Student is CSE -> hard fail
        skills=(
            SkillInputData(skill_id=SKILL_PY, name="Python", is_required=True),
            SkillInputData(skill_id=SKILL_SQL, name="SQL", is_required=True),
        ),
        category_id=CAT_INTERNSHIPS,
        work_mode="remote",
    )
    res = evaluate_match(_student(branch="cse"), opp, now=NOW)
    assert res.eligibility_status == "not_eligible"
    assert res.disqualified_by_eligibility is True
    by_key = {c.key: c for c in res.components}
    assert by_key["skills"].score == 40
    assert by_key["category_preference"].score == 15
    assert by_key["location_work_mode"].score == 10
    assert res.match_score >= 65
    # Classification strictly stays not_eligible despite high numerical preference score
    assert res.eligibility_status == "not_eligible"


def test_skills_category_and_location_scoring_rules() -> None:
    # Mixed required (1/2) + optional (1/1) -> 32 * 0.5 + 8 * 1.0 = 24
    opp = _opportunity(
        category_id=CAT_HACKATHONS,  # Not in student preferred_category_ids
        work_mode="onsite",
        location="Bangalore, Karnataka",  # Matches Bengaluru alias
        skills=(
            SkillInputData(skill_id=SKILL_PY, name="Python", is_required=True),
            SkillInputData(skill_id=SKILL_DOCKER, name="Docker", is_required=True),
            SkillInputData(skill_id=SKILL_SQL, name="SQL", is_required=False),
        ),
    )
    student = _student(
        work_mode_pref="onsite",
        preferred_locations=("Bengaluru",),
        preferred_category_ids=(CAT_INTERNSHIPS,),
    )
    res = evaluate_match(student, opp, now=NOW)
    by_key = {c.key: c for c in res.components}
    assert by_key["skills"].score == 24
    assert by_key["category_preference"].score == 0
    assert by_key["location_work_mode"].score == 10
    assert res.missing_required_skills == ("Docker",)

    # Omitted optional student preferences receive neutral points (no arbitrary penalties)
    neutral_student = _student(
        preferred_category_ids=(),
        preferred_locations=(),
        work_mode_pref=None,
        interests=(),
    )
    res_neutral = evaluate_match(neutral_student, opp, now=NOW)
    neutral_by_key = {c.key: c for c in res_neutral.components}
    assert neutral_by_key["category_preference"].score == 8
    assert neutral_by_key["location_work_mode"].score == 5
