"""Server-side publication safeguards and honest pre-approval warning helpers."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from app.modules.opportunities.models import Opportunity

if TYPE_CHECKING:
    from app.modules.audit.models import OpportunityAudit


def evaluate_publication_blockers(
    opp: Opportunity,
    audit: OpportunityAudit | None,
    *,
    now: datetime,
) -> list[str]:
    """Return blocking reasons preventing an opportunity from being published."""
    blockers: list[str] = []

    if not (opp.title or "").strip():
        blockers.append("Title is empty or invalid.")
    if not (opp.organization or "").strip():
        blockers.append("Organization is empty or invalid.")

    parsed_url = urlsplit((opp.application_url or "").strip())
    if parsed_url.scheme.lower() not in {"http", "https"} or not parsed_url.netloc:
        blockers.append("Application URL must be a valid HTTP or HTTPS URL.")

    if opp.opens_at is not None and opp.deadline_at is not None and opp.deadline_at < opp.opens_at:
        blockers.append("Deadline is earlier than opening date (contradictory schedule).")

    if opp.deadline_at is not None and opp.deadline_at <= now:
        blockers.append("Deadline has already passed.")

    if opp.duplicate_of_id is not None:
        blockers.append("Listing is marked as a duplicate of another opportunity.")

    if opp.link_status == "broken":
        blockers.append("Application link is marked broken.")

    if audit is not None:
        if (
            audit.duplicate_status == "true_duplicate"
            or audit.audit_status == "duplicate_candidate"
        ):
            blockers.append(
                "Listing is flagged as a confirmed duplicate candidate; "
                "mark duplicate instead of publishing."
            )
        if audit.audit_status == "expired_or_closed" or audit.opportunity_status in {
            "registration_closed",
            "event_completed",
        }:
            blockers.append(
                "Source evidence indicates registration is closed or opportunity has expired."
            )
        if audit.link_status == "broken":
            blockers.append("Latest URL verification failed (broken or unreachable link).")
        if audit.opportunity_status == "potentially_withdrawn":
            blockers.append(
                "Application link redirects to a generic careers page; "
                "confirm or update destination URL before publishing."
            )
        if audit.risk_level in {"high", "critical"} or audit.audit_status == "hold":
            blockers.append(
                f"Opportunity is on hold due to {audit.risk_level} risk or safety warnings."
            )
        if audit.audit_status == "reject_recommended":
            blockers.append("Listing is flagged for rejection (sample/test or invalid listing).")
        if audit.category_assessment == "mismatch":
            blockers.append(
                "Category classification is demonstrably incorrect for this opportunity."
            )
        if audit.deadline_quality == "incorrect":
            blockers.append(
                "Deadline contradicts official source evidence; "
                "correct or verify deadline before publishing."
            )

    return list(dict.fromkeys(blockers))


def evaluate_publication_warnings(
    opp: Opportunity,
    audit: OpportunityAudit | None,
) -> list[str]:
    """Return non-blocking caution notices shown to admins prior to explicit confirmation."""
    warnings: list[str] = []

    if opp.deadline_at is None:
        if opp.is_rolling:
            warnings.append("Deadline is marked as rolling.")
        else:
            warnings.append("Deadline is not announced; students will see 'Not announced'.")

    if not (opp.eligibility_text or "").strip() and not (opp.eligibility or {}):
        warnings.append(
            "Eligibility information is unavailable; students will see 'Eligibility unknown'."
        )

    if audit is not None:
        if audit.link_status == "requires_manual_review":
            warnings.append(
                "Automated link verification was restricted (robots.txt/ToS/403); "
                "verify official URL manually."
            )
        if audit.correction_proposals:
            warnings.append(
                f"{len(audit.correction_proposals)} suggested correction proposal(s) "
                "remain unreviewed."
            )
        if audit.risk_level == "medium":
            indicators = ", ".join(audit.risk_indicators or []) or "medium-risk notice"
            warnings.append(f"Medium-risk notice ({indicators}) — verify details before approval.")
        if audit.category_assessment == "non_technical":
            warnings.append(
                "Non-technical role classification — "
                "confirm student audience relevance before approval."
            )
        for item in audit.warnings or []:
            warnings.append(item)

    return list(dict.fromkeys(warnings))
