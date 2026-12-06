"""Deterministic, explainable confidence scoring for ingested opportunity candidates."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.ingestion.validator import ValidationResult


@dataclass(frozen=True, slots=True)
class ConfidenceAssessment:
    """Transparent confidence breakdown stored on candidate opportunities & submissions."""

    score: Decimal
    field_confidence: dict[str, float]
    reasons: list[dict[str, Any]]


def score_extracted_candidate(
    *,
    title: str | None,
    organization: str | None,
    description: str | None,
    application_url: str | None,
    deadline_present: bool,
    deadline_ambiguous: bool,
    is_rolling: bool,
    eligibility: dict[str, Any],
    eligibility_text: str | None,
    source_reliability: Decimal | None,
    validation: ValidationResult,
) -> ConfidenceAssessment:
    """Compute a deterministic 0.000-1.000 confidence score with itemized explanations."""
    reasons: list[dict[str, Any]] = []
    field_scores: dict[str, float] = {}

    # 1. Title quality (0.15)
    if title and len(title.strip()) >= 8:
        t_score = 0.15
        reasons.append({"factor": "title_quality", "points": 0.15, "text": "Clear non-empty title"})
    elif title:
        t_score = 0.08
        reasons.append({"factor": "title_quality", "points": 0.08, "text": "Short title present"})
    else:
        t_score = 0.0
        reasons.append({"factor": "title_quality", "points": 0.0, "text": "Title missing"})
    field_scores["title"] = round(t_score / 0.15, 2)

    # 2. Organization availability (0.15)
    if organization and len(organization.strip()) >= 2:
        o_score = 0.15
        reasons.append(
            {"factor": "organization", "points": 0.15, "text": "Organization identified"}
        )
    else:
        o_score = 0.0
        reasons.append({"factor": "organization", "points": 0.0, "text": "Organization missing"})
    field_scores["organization"] = round(o_score / 0.15, 2)

    # 3. Description completeness (0.15)
    desc_len = len(description.strip()) if description else 0
    if desc_len >= 120:
        d_score = 0.15
        reasons.append(
            {"factor": "description", "points": 0.15, "text": "Detailed description present"}
        )
    elif desc_len >= 30:
        d_score = 0.08
        reasons.append(
            {"factor": "description", "points": 0.08, "text": "Brief description present"}
        )
    else:
        d_score = 0.0
        reasons.append(
            {"factor": "description", "points": 0.0, "text": "Description missing or very brief"}
        )
    field_scores["description"] = round(d_score / 0.15, 2)

    # 4. Application URL validity (0.20)
    if application_url and not any("application_url" in err for err in validation.errors):
        u_score = 0.20
        reasons.append(
            {
                "factor": "application_url",
                "points": 0.20,
                "text": "Valid public HTTP(S) application URL",
            }
        )
    else:
        u_score = 0.0
        reasons.append(
            {
                "factor": "application_url",
                "points": 0.0,
                "text": "Missing or invalid application URL",
            }
        )
    field_scores["application_url"] = round(u_score / 0.20, 2)

    # 5. Deadline clarity (0.15)
    if deadline_present and not deadline_ambiguous:
        dl_score = 0.15
        reasons.append(
            {"factor": "deadline", "points": 0.15, "text": "Unambiguous deadline parsed"}
        )
    elif is_rolling:
        dl_score = 0.12
        reasons.append(
            {"factor": "deadline", "points": 0.12, "text": "Explicitly marked rolling/ongoing"}
        )
    elif deadline_ambiguous:
        dl_score = 0.05
        reasons.append(
            {
                "factor": "deadline",
                "points": 0.05,
                "text": "Deadline format ambiguous; needs admin review",
            }
        )
    else:
        dl_score = 0.0
        reasons.append(
            {"factor": "deadline", "points": 0.0, "text": "No explicit deadline found (kept NULL)"}
        )
    field_scores["deadline"] = round(dl_score / 0.15, 2)

    # 6. Eligibility completeness (0.10)
    if eligibility or eligibility_text:
        e_score = 0.10
        reasons.append(
            {"factor": "eligibility", "points": 0.10, "text": "Eligibility criteria present"}
        )
    else:
        e_score = 0.0
        reasons.append({"factor": "eligibility", "points": 0.0, "text": "Eligibility unspecified"})
    field_scores["eligibility"] = round(e_score / 0.10, 2)

    # 7. Source reliability (0.10)
    rel = float(source_reliability) if source_reliability is not None else 0.75
    rel = max(0.0, min(1.0, rel))
    s_score = round(0.10 * rel, 3)
    reasons.append(
        {
            "factor": "source_reliability",
            "points": s_score,
            "text": f"Source reliability factor ({rel:.2f})",
        }
    )
    field_scores["source_reliability"] = round(rel, 2)

    raw_total = t_score + o_score + d_score + u_score + dl_score + e_score + s_score
    penalty = min(0.25, 0.05 * len(validation.warnings))
    if penalty > 0:
        reasons.append(
            {
                "factor": "validation_warnings",
                "points": -round(penalty, 3),
                "text": f"{len(validation.warnings)} validation warning(s) flagged",
            }
        )

    final = max(0.0, min(1.0, round(raw_total - penalty, 3)))
    return ConfidenceAssessment(
        score=Decimal(f"{final:.3f}"),
        field_confidence=field_scores,
        reasons=reasons,
    )
