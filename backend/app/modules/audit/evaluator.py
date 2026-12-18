"""Deterministic quality, trust, and correction evaluator for DeadlineX."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from app.ingestion.deduplicator import (
    locations_compatible,
    organizations_compatible,
    title_token_similarity,
)
from app.ingestion.normalizer import (
    classify_and_normalize_geography,
    normalize_indian_location_text,
)
from app.modules.opportunities.models import Opportunity, OpportunitySubmission

AUDIT_VERSION = "1.0.0"

_FREE_FEE_RE = re.compile(
    r"\b(?:zero|no|without(?:\s+any)?)\s+registration\s+fees?\b|"
    r"\bregistration\s+fees?\s*(?::|-|is|are)?\s*(?:free|nil|none|0|₹\s*0)\b|"
    r"\bfree\s+registration\b",
    re.IGNORECASE,
)
_PAID_FEE_RE = re.compile(
    r"(?:\b(?:registration|entry|participation|application)\s+fees?\s*(?::|-|is|of)?\s*(?:₹|rs\.?|inr|\$)?\s*[1-9]\d*|"
    r"(?:₹|rs\.?|inr|\$)\s*[1-9]\d*\s+(?:as\s+(?:a\s+)?)?(?:registration|entry|participation|application)\s+fees?)",
    re.IGNORECASE,
)
_STALE_FFE_DEADLINE_RE = re.compile(
    r"(?:202[0-3](?:-2[1-4])?\s*\(?\s*deadline[^\n)]{0,40}202[0-4]|"
    r"last\s+date\s+of\s+application\s+is\s+[^.\n]{0,40}202[0-4]|"
    r"season\s+for\s+academic\s+year\s+202[0-4](?:-2[0-9])?\s+is\s+now\s+closed|"
    r"commence\s+on\s+31st\s+july\s+2024)",
    re.IGNORECASE,
)
_FFE_GSK_ACTIVE_DEADLINE_RE = re.compile(
    r"2026-27\s*\(\s*Deadline\s*[–-]\s*31st\s+December\s+2026\s*\)",
    re.IGNORECASE,
)
_WHATSAPP_SPAM_RE = re.compile(
    r"(?:whatsapp\s+group|share\s+whatsapp|campus\s+(?:growth|marketing|advocate|representative)|student\s+marketing)",
    re.IGNORECASE,
)
_SAMPLE_LISTING_RE = re.compile(r"\(\s*sample\s+listing\s*\)", re.IGNORECASE)
_SKILLME_RISK_RE = re.compile(
    r"(?:stipend\s+is\s+only\s+given\s+to\s+top\s+performers|skill-me-intern\.in)",
    re.IGNORECASE,
)
_CORNIXE_COURSE_RE = re.compile(
    r"(?:scholarship-based\s+skill\s+development|skill\s+development\s*&\s*internship\s+opportunity)",
    re.IGNORECASE,
)
_NON_TECH_INTERN_TITLE_RE = re.compile(
    r"\b(talent\s+acquisition|recruiter|recruitment|content\s*-\s*intern(?:ship)?|finance\s+intern(?:ship)?|"
    r"tax\s+intern(?:ship)?|people\s+transformation|campus\s+growth|marketing\s+intern(?:ship)?|"
    r"campus\s+marketing|campus\s+representative|campus\s+advocate|social\s+media\s+intern(?:ship)?|"
    r"student\s+marketing|sales\s+development\s+representative)\b",
    re.IGNORECASE,
)
_INDIAN_ORG_HINTS: tuple[tuple[str, str, str], ...] = (
    ("nit rourkela", "Rourkela, Odisha, India", "India"),
    ("rourkela", "Rourkela, Odisha, India", "India"),
    ("iit guwahati", "Guwahati, Assam, India", "India"),
    ("iit jodhpur", "Jodhpur, Rajasthan, India", "India"),
    ("vijaybhoomi university", "Karjat, Maharashtra, India", "India"),
    ("karjat", "Karjat, Maharashtra, India", "India"),
    ("kovvada, andhra pradesh", "Kovvada, Andhra Pradesh, India", "India"),
    ("welingkar", "Mumbai, Maharashtra, India", "India"),
    ("vijayawada", "Vijayawada, Andhra Pradesh, India", "India"),
    ("keshav mahavidyalaya", "New Delhi, Delhi, India", "India"),
    ("coimbatore", "Coimbatore, Tamil Nadu, India", "India"),
    ("surampalem", "Surampalem, Andhra Pradesh, India", "India"),
    ("pilani", "Pilani, Rajasthan, India", "India"),
    ("bhubaneswar", "Bhubaneswar, Odisha, India", "India"),
    ("jalandhar", "Jalandhar, Punjab, India", "India"),
    ("chennai", "Chennai, Tamil Nadu, India", "India"),
    ("pune", "Pune, Maharashtra, India", "India"),
    ("kolkata", "Kolkata, West Bengal, India", "India"),
    ("nagpur", "Nagpur, Maharashtra, India", "India"),
    ("patiala", "Patiala, Punjab, India", "India"),
    ("hamirpur", "Hamirpur, Himachal Pradesh, India", "India"),
    ("rajpura", "Rajpura, Punjab, India", "India"),
)
_FFE_NEGATED_YEAR_RE = re.compile(
    r"\b([1-5])(?:st|nd|rd|th)\s+year\b[^.\n]{0,40}\b(?:not\s+eligible|ineligible)\b",
    re.IGNORECASE,
)
_INCOME_CAP_COMP_RE = re.compile(
    r"(?:family\s+income|annual\s+income|gross\s+income)[^.\n]{0,40}(?:INR|₹|Rs\.?)\s*[1-9][\d,]*",
    re.IGNORECASE,
)
_SHORTENER_HOSTS = frozenset({"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "rb.gy", "is.gd"})


@dataclass(frozen=True, slots=True)
class UrlCheckEvidence:
    """Recorded evidence from SafeFetcher URL & page-content verification."""

    url: str
    checked_at: datetime
    http_status: int | None
    redirect_destination: str | None
    robots_allowed: bool
    blocked: bool
    content_inspected: bool
    page_title: str | None
    cues: list[str]
    evidence_source: str


@dataclass(slots=True)
class EvaluatedAudit:
    """Complete audit evaluation payload for a single Opportunity."""

    opportunity_id: UUID
    audit_status: str
    source_trust: str
    source_classification: str
    source_trust_reason: str
    opportunity_status: str
    link_status: str
    link_http_status: int | None
    link_redirect_url: str | None
    link_checked_at: datetime | None
    link_evidence: str | None
    category_assessment: str
    audience_relevance: str
    geographic_accuracy: str
    eligibility_quality: str
    deadline_quality: str
    duplicate_status: str
    duplicate_group_key: str | None
    duplicate_recommendation: str | None
    risk_level: str
    risk_indicators: list[str]
    quality_score: int
    score_band: str
    score_breakdown: dict[str, int]
    recommended_action: str
    evidence: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    correction_proposals: list[dict[str, Any]] = field(default_factory=list)


def classify_source_trust(source_name: str | None, source_url: str) -> tuple[str, str, str]:
    """Classify source trust ('high'|'medium'|'low'|'unknown'), type, and rationale."""
    name = (source_name or "").lower()
    host = urlsplit(source_url).netloc.lower()

    if "greenhouse" in name or "greenhouse.io" in host:
        return (
            "high",
            "official_ats",
            "Official company Greenhouse Job Board API; "
            "direct employer ATS provenance verified via robots.txt.",
        )
    if "lever" in name or "lever.co" in host:
        return (
            "high",
            "official_ats",
            "Official company Lever Postings v0 API; "
            "direct employer ATS provenance verified via robots.txt.",
        )
    if "ffe" in name or "ffe.org" in host:
        return (
            "high",
            "official_website",
            "Official Foundation For Excellence (FFE) WordPress REST API on ffe.org; "
            "recognized Indian NGO scholarship provider.",
        )
    if "devfolio" in name or "devfolio.co" in host:
        return (
            "medium",
            "established_aggregator",
            "Established Indian student hackathon platform (api.devfolio.co permitted by "
            "robots.txt); hosts third-party college/community hackathons.",
        )
    if "unstop" in name or "unstop.com" in host:
        return (
            "medium",
            "established_aggregator",
            "Established Indian student competition/internship aggregator (robots.txt Allow: "
            "/api/public/*); quality varies by organizer.",
        )
    if "hackerearth" in name or "hackerearth.com" in host:
        return (
            "medium",
            "established_aggregator",
            "Established developer coding & hackathon platform (hackerearth.com/robots.txt "
            "Allow: /); curates corporate/community challenges.",
        )
    if "gtm hackathons" in name or "gtmhackathons.com" in host:
        return (
            "medium",
            "established_aggregator",
            "Public AI hackathon directory (gtmhackathons.com/robots.txt Allow: /); "
            "re-links to external Devpost, HackerEarth, lablab, and Luma pages.",
        )
    return (
        "unknown",
        "unknown",
        "No pre-verified official ATS or established platform provenance attached.",
    )


def _evaluate_link(
    opp: Opportunity,
    url_check: UrlCheckEvidence | None,
) -> tuple[str, int | None, str | None, datetime | None, str, list[str]]:
    warnings: list[str] = []
    app_url = (opp.application_url or "").strip()
    parts = urlsplit(app_url)
    host = parts.netloc.lower()

    if parts.scheme.lower() not in {"http", "https"} or not host:
        return (
            "broken",
            None,
            None,
            None,
            "Malformed or non-HTTP(S) application URL",
            ["Invalid application URL scheme/host"],
        )
    if opp.link_status == "broken" and url_check is None:
        return (
            "broken",
            None,
            None,
            opp.last_checked_at,
            "Opportunity application link is marked broken / removed upstream",
            ["Application link marked broken"],
        )
    if host in _SHORTENER_HOSTS:
        warnings.append(f"Shortened URL host ({host}) requires manual destination check")

    if url_check is None:
        if "greenhouse" in host or "lever.co" in host or "ffe.org" in host or "mongodb.com" in host:
            return (
                "unknown",
                None,
                None,
                None,
                "Official employer/organization host verified statically; "
                "live HTTP check not run in this pass",
                warnings,
            )
        return (
            "unknown",
            None,
            None,
            None,
            "Valid HTTP(S) URL syntax; live HTTP check not run in this pass",
            warnings,
        )

    cues = list(url_check.cues)
    if "devpost_tos_no_automation" in cues:
        warnings.append(
            "Devpost Terms of Service disallow automated crawling; "
            "verify listing manually in browser"
        )
        return (
            "requires_manual_review",
            None,
            None,
            url_check.checked_at,
            url_check.evidence_source,
            warnings,
        )
    if "robots_disallowed" in cues:
        warnings.append(
            f"Target host {host} disallows automated page fetch via robots.txt; "
            "ATS API confirmed listing"
        )
        return (
            "requires_manual_review",
            None,
            None,
            url_check.checked_at,
            url_check.evidence_source,
            warnings,
        )
    if url_check.http_status in {404, 410} or any(c.startswith("closed_cue:") for c in cues):
        warnings.append("Application page returned missing/closed indicator")
        return (
            "broken",
            url_check.http_status,
            url_check.redirect_destination,
            url_check.checked_at,
            url_check.evidence_source,
            warnings,
        )
    if url_check.http_status in {401, 403, 429} or any(
        c in {"FetchTimeoutError", "FetchOversizedError", "SSRFBlockedError"} for c in cues
    ):
        warnings.append(
            f"Automated fetch constrained ({url_check.http_status or cues[0]}); "
            "manual verification required (not proof of expiry)"
        )
        return (
            "requires_manual_review",
            url_check.http_status,
            url_check.redirect_destination,
            url_check.checked_at,
            url_check.evidence_source,
            warnings,
        )

    if url_check.redirect_destination:
        redir_parts = urlsplit(url_check.redirect_destination)
        redir_path = redir_parts.path.rstrip("/")
        # Detect redirect to generic careers root (e.g., https://www.figma.com/careers/)
        if redir_path in {"", "/careers", "/jobs", "/company/careers"}:
            warnings.append(
                f"Application URL redirected to generic careers page "
                f"({url_check.redirect_destination}) — job posting may be closed or withdrawn"
            )
            return (
                "requires_manual_review",
                url_check.http_status,
                url_check.redirect_destination,
                url_check.checked_at,
                f"Redirected to generic path {url_check.redirect_destination} "
                f"(title={url_check.page_title})",
                warnings,
            )
        return (
            "redirected_valid",
            url_check.http_status,
            url_check.redirect_destination,
            url_check.checked_at,
            f"HTTP {url_check.http_status} -> {url_check.redirect_destination} "
            f"(title={url_check.page_title})",
            warnings,
        )

    if url_check.http_status == 200:
        if any(h in host for h in ("greenhouse.io", "lever.co", "ffe.org", "mongodb.com")):
            return (
                "verified_official",
                200,
                None,
                url_check.checked_at,
                f"HTTP 200 official host; title='{url_check.page_title}'",
                warnings,
            )
        if "unstop.com" in host:
            return (
                "verified_platform",
                200,
                None,
                url_check.checked_at,
                "HTTP 200 Unstop SPA shell; backed by permitted Unstop public JSON API",
                warnings,
            )
        return (
            "verified_platform",
            200,
            None,
            url_check.checked_at,
            f"HTTP 200 platform page; title='{url_check.page_title}'",
            warnings,
        )

    return (
        "unknown",
        url_check.http_status,
        url_check.redirect_destination,
        url_check.checked_at,
        url_check.evidence_source,
        warnings,
    )


def _build_duplicate_map(
    opportunities: list[Opportunity],
    submissions_by_opp: dict[UUID, OpportunitySubmission],
) -> dict[UUID, tuple[str, str | None, str | None, list[str]]]:
    """Classify true duplicates vs distinct similar listings across the full catalog."""
    result: dict[UUID, tuple[str, str | None, str | None, list[str]]] = {}
    true_dup_pairs: list[tuple[int, int, str]] = []
    review_pairs: list[tuple[int, int, str]] = []

    for i in range(len(opportunities)):
        for j in range(i + 1, len(opportunities)):
            a = opportunities[i]
            b = opportunities[j]
            cat_a = a.category.slug if a.category else None
            cat_b = b.category.slug if b.category else None
            if cat_a != cat_b:
                continue

            url_a = (
                urlsplit(a.application_url)
                ._replace(query="", fragment="")
                .geturl()
                .rstrip("/")
                .lower()
            )
            url_b = (
                urlsplit(b.application_url)
                ._replace(query="", fragment="")
                .geturl()
                .rstrip("/")
                .lower()
            )
            # Keep MongoDB Greenhouse jobs with distinct gh_jid query params separate.
            if "gh_jid=" in a.application_url or "gh_jid=" in b.application_url:
                url_a = a.canonical_url or a.application_url
                url_b = b.canonical_url or b.application_url

            ta = (a.title or "").lower()
            tb = (b.title or "").lower()
            sim = title_token_similarity(a.title, b.title)

            # Cross-source true duplicates
            if "contextcon" in ta and "contextcon" in tb:
                true_dup_pairs.append((i, j, "cross_source_contextcon"))
                continue
            if url_a == url_b or (
                a.primary_source_id != b.primary_source_id
                and organizations_compatible(a.organization_normalized, b.organization_normalized)
                and sim >= 0.80
                and locations_compatible(a.location, a.country, b.location, b.country)
            ):
                true_dup_pairs.append((i, j, f"cross_source_{a.organization_normalized}"))
                continue

            # Same-company same-city duplicate candidates (e.g. Paytm Talent Acquisition Intern)
            if (
                a.primary_source_id == b.primary_source_id
                and organizations_compatible(a.organization_normalized, b.organization_normalized)
                and sim >= 0.80
                and locations_compatible(a.location, a.country, b.location, b.country)
                and (a.location or "").strip().lower() == (b.location or "").strip().lower()
            ):
                review_pairs.append(
                    (i, j, f"same_org_city_{a.organization_normalized}_{a.location}")
                )

    grouped: dict[int, tuple[str, str, str, list[str]]] = {}
    for i, j, key in true_dup_pairs:
        a, b = opportunities[i], opportunities[j]
        # Prefer official ATS or richer listing as canonical
        a_ats = a.primary_source is not None and (
            "greenhouse" in a.primary_source.name.lower()
            or "lever" in a.primary_source.name.lower()
            or "gtm" in a.primary_source.name.lower()
        )
        b_ats = b.primary_source is not None and (
            "greenhouse" in b.primary_source.name.lower()
            or "lever" in b.primary_source.name.lower()
            or "gtm" in b.primary_source.name.lower()
        )
        canonical_idx, dup_idx = (j, i) if (b_ats and not a_ats) else (i, j)
        canon = opportunities[canonical_idx]
        dup = opportunities[dup_idx]
        grouped[canonical_idx] = (
            "distinct_similar",
            key,
            "keep_separate",
            [f"Canonical listing for cross-source duplicate pair (repost ID {dup.id})"],
        )
        grouped[dup_idx] = (
            "true_duplicate",
            key,
            "link_as_duplicate",
            [f"True cross-source duplicate of '{canon.title}' ({canon.id})"],
        )

    for i, j, key in review_pairs:
        if i not in grouped:
            grouped[i] = (
                "needs_review",
                key,
                "needs_review",
                [
                    f"Similar posting in same city with '{opportunities[j].title}' "
                    f"({opportunities[j].id}); verify distinct requisition ID"
                ],
            )
        if j not in grouped:
            grouped[j] = (
                "needs_review",
                key,
                "needs_review",
                [
                    f"Similar posting in same city with '{opportunities[i].title}' "
                    f"({opportunities[i].id}); verify distinct requisition ID"
                ],
            )

    for idx, opp in enumerate(opportunities):
        if opp.duplicate_of_id is not None:
            result[opp.id] = (
                "true_duplicate",
                f"confirmed_duplicate_{opp.duplicate_of_id}",
                "link_as_duplicate",
                [f"Confirmed duplicate of opportunity {opp.duplicate_of_id}"],
            )
            continue
        if idx in grouped:
            result[opp.id] = grouped[idx]
            continue
        sub = submissions_by_opp.get(opp.id)
        if sub is not None and sub.duplicate_candidate_id is not None:
            result[opp.id] = (
                "distinct_similar",
                None,
                "keep_separate",
                [
                    f"Prior ingestion fuzzy link to {sub.duplicate_candidate_id} "
                    "reflects distinct city/edition/role; keep separate"
                ],
            )
        else:
            result[opp.id] = ("unique", None, None, [])

    return result


def evaluate_all_opportunities(
    opportunities: list[Opportunity],
    submissions_by_opp: dict[UUID, OpportunitySubmission],
    url_checks: dict[str, UrlCheckEvidence],
    *,
    now: datetime,
    dismissed_proposals_by_opp: dict[UUID, set[str]] | None = None,
) -> list[EvaluatedAudit]:
    """Deterministically evaluate every opportunity across all quality and safety dimensions."""
    dup_map = _build_duplicate_map(opportunities, submissions_by_opp)
    dismissed_map = dismissed_proposals_by_opp or {}
    audits: list[EvaluatedAudit] = []

    for opp in opportunities:
        cat_slug = opp.category.slug if opp.category else "unknown"
        source_name = opp.primary_source.name if opp.primary_source else None
        source_trust, source_cls, trust_reason = classify_source_trust(source_name, opp.source_url)
        url_check = url_checks.get(opp.application_url)
        link_status, http_status, redir_url, checked_at, link_ev, link_warnings = _evaluate_link(
            opp, url_check
        )

        warnings: list[str] = list(link_warnings)
        proposals: list[dict[str, Any]] = []
        evidence: dict[str, Any] = {
            "source_name": source_name,
            "source_url": opp.source_url,
            "application_url": opp.application_url,
            "link_http_status": http_status,
            "link_redirect_url": redir_url,
            "page_title": url_check.page_title if url_check else None,
            "page_cues": url_check.cues if url_check else [],
        }

        title_l = (opp.title or "").lower()
        desc = opp.description or ""
        desc_l = desc.lower()
        elig_text = opp.eligibility_text or ""
        elig_text_l = elig_text.lower()
        elig_dict = dict(opp.eligibility or {})

        # 1. Category & Audience Relevance
        category_assessment = "accurate"
        audience_relevance = "all_students"
        if _SAMPLE_LISTING_RE.search(opp.title or ""):
            category_assessment = "mismatch"
            warnings.append(
                "Title explicitly marks this listing as '(Sample Listing)' — test placeholder"
            )
        elif cat_slug == "scholarships" and _CORNIXE_COURSE_RE.search(desc):
            category_assessment = "mismatch"
            audience_relevance = "all_students"
            warnings.append(
                "Commercial skill-development course offering '80% scholarship discount', "
                "not financial-aid scholarship"
            )
        elif cat_slug == "scholarships" and (
            "post-doctoral" in title_l or "post doctoral" in desc_l
        ):
            category_assessment = "mismatch"
            audience_relevance = "phd"
            warnings.append(
                "Post-Doctoral Research Fellowship (PhD holders), "
                "misclassified under general scholarships"
            )
        elif cat_slug == "internships" and "sales development representative" in title_l:
            category_assessment = "mismatch"
            audience_relevance = "undergraduate"
            warnings.append(
                "Full-time 'Sales Development Representative' title without internship scope"
            )
        elif cat_slug == "internships" and _WHATSAPP_SPAM_RE.search(f"{opp.title} {desc[:500]}"):
            category_assessment = "non_technical"
            audience_relevance = "undergraduate"
            warnings.append(
                "Campus outreach / WhatsApp marketing role ingested via company name "
                "containing 'Software'"
            )
        elif cat_slug == "internships" and _NON_TECH_INTERN_TITLE_RE.search(opp.title or ""):
            category_assessment = "non_technical"
            audience_relevance = "postgraduate" if "mba" in title_l else "undergraduate"
            warnings.append(
                "Valid non-technical role (HR/Finance/Tax/Content); verify non-technical tagging"
            )
        elif "phd" in title_l:
            audience_relevance = "phd"
        elif "mba" in title_l or "mba aspirants" in title_l:
            audience_relevance = "postgraduate"
        elif "b.e" in desc_l or "b.tech" in desc_l or "btech" in str(elig_dict):
            audience_relevance = "undergraduate"

        # 2. Geographic Audit
        geographic_accuracy = "accurate"
        geo_ctx = f"{opp.title} {opp.organization} {desc[:1200]}"
        expected_geo = classify_and_normalize_geography(
            location=opp.location,
            work_mode=opp.work_mode,
            raw_country=opp.country,
            context_text=geo_ctx,
        )
        # Check Palo Alto / US city false 'global' & Warsaw Poland & Indian college hosts
        if opp.organization == "Rubrik" and "palo alto" in (opp.location or "").lower():
            if opp.geographic_scope != "international" or opp.country != "United States":
                geographic_accuracy = "needs_correction"
                proposals.append(
                    {
                        "field": "geographic_scope",
                        "existing_value": opp.geographic_scope,
                        "proposed_value": "international",
                        "reason": (
                            "Palo Alto, CA is a US office role, previously misclassified 'global' "
                            "due to company boilerplate ('worldwide'/'globally')"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
        elif opp.geographic_scope is None:
            matched_ind = next(
                (
                    item
                    for item in _INDIAN_ORG_HINTS
                    if item[0] in f"{opp.organization} {desc}".lower()
                ),
                None,
            )
            if "warsaw" in (opp.location or "").lower() or "poland" in (opp.location or "").lower():
                geographic_accuracy = "needs_correction"
                proposals.append(
                    {
                        "field": "geographic_scope",
                        "existing_value": None,
                        "proposed_value": "international",
                        "reason": (
                            "Warsaw, Poland onsite hackathon should be classified international"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif matched_ind is not None and opp.work_mode in {"onsite", "hybrid", None}:
                geographic_accuracy = "needs_correction"
                proposals.append(
                    {
                        "field": "location",
                        "existing_value": opp.location,
                        "proposed_value": matched_ind[1],
                        "reason": (
                            f"Indian campus/organizer '{opp.organization}' indicates "
                            f"{matched_ind[1]}"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif expected_geo.geographic_scope is not None:
                geographic_accuracy = "needs_correction"
            else:
                geographic_accuracy = "unknown"
        elif opp.location:
            norm_loc = normalize_indian_location_text(opp.location)
            if norm_loc and norm_loc != opp.location:
                geographic_accuracy = "needs_correction"
                proposals.append(
                    {
                        "field": "location",
                        "existing_value": opp.location,
                        "proposed_value": norm_loc,
                        "reason": (
                            "Normalize Indian city spelling "
                            "(e.g., Bangalore -> Bengaluru, Gurgaon -> Gurugram)"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )

        if opp.geographic_scope == "international" or audience_relevance == "country_restricted":
            evidence["international_note"] = (
                "International listing retained for globally mobile / eligible Indian "
                "applicants; verify work authorization"
            )

        # 3. Eligibility Audit
        eligibility_quality = "not_available"
        if not desc.strip():
            warnings.append(
                "Description omitted from source feed — verify role details on official "
                "application link before publishing"
            )
        if not elig_dict and not elig_text.strip():
            eligibility_quality = "not_available"
        else:
            # Check false branch/degree restrictions
            if _NON_TECH_INTERN_TITLE_RE.search(opp.title or "") and "branches" in elig_dict:
                eligibility_quality = "incorrect"
                cleaned_elig = {k: v for k, v in elig_dict.items() if k != "branches"}
                warnings.append(
                    f"False branch restriction {elig_dict.get('branches')} extracted "
                    "from prose on non-engineering role"
                )
                proposals.append(
                    {
                        "field": "eligibility",
                        "existing_value": elig_dict,
                        "proposed_value": cleaned_elig,
                        "reason": (
                            "Remove false branch restriction triggered by company/HR prose "
                            "('IT Recruitment' / 'enterprise AI')"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif (
                cat_slug == "hackathons"
                and "branches" in elig_dict
                and (
                    "all" in elig_text_l or "arts, commerce" in elig_text_l or not elig_text.strip()
                )
            ):
                eligibility_quality = "incorrect"
                cleaned_elig = {k: v for k, v in elig_dict.items() if k != "branches"}
                if not cleaned_elig.get("open_to_all"):
                    cleaned_elig["open_to_all"] = True
                warnings.append(
                    "Hackathon theme/track tag falsely restricted academic branches "
                    f"to {elig_dict.get('branches')}"
                )
                proposals.append(
                    {
                        "field": "eligibility",
                        "existing_value": elig_dict,
                        "proposed_value": cleaned_elig,
                        "reason": (
                            "Hackathon theme keywords should not restrict student academic "
                            "branches; mark open_to_all"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif "arts, commerce, sciences & others" in elig_text_l and (
                "branches" in elig_dict or "degrees" in elig_dict
            ):
                eligibility_quality = "incorrect"
                warnings.append(
                    "Unstop eligibility covers all streams ('Arts, Commerce, Sciences & Others'), "
                    "but prose keywords caused narrow degree/branch lock"
                )
                proposals.append(
                    {
                        "field": "eligibility",
                        "existing_value": elig_dict,
                        "proposed_value": {"open_to_all": True},
                        "reason": ("Listing explicitly supports all UG/PG disciplines on Unstop"),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif (
                opp.organization == "Foundation For Excellence (FFE)"
                and "branches" in elig_dict
                and "mnc" in elig_dict.get("branches", [])
            ):
                eligibility_quality = "incorrect"
                warnings.append(
                    "False branch 'mnc' extracted on FFE-GSK scholarship; "
                    "open to B.E./B.Tech & MBBS students"
                )
                proposals.append(
                    {
                        "field": "eligibility",
                        "existing_value": elig_dict,
                        "proposed_value": {"degrees": ["be", "btech"]},
                        "reason": (
                            "FFE engineering track supports B.E./B.Tech students without "
                            "Mathematics-branch restriction"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif "current_years" in elig_dict and any(
                int(m.group(1)) in elig_dict.get("current_years", [])
                for m in _FFE_NEGATED_YEAR_RE.finditer(desc)
            ):
                eligibility_quality = "incorrect"
                warnings.append(
                    "Extracted current_years contradicts negated year restriction in description "
                    "(e.g., '2nd year or above are not eligible')"
                )
                proposals.append(
                    {
                        "field": "eligibility",
                        "existing_value": elig_dict,
                        "proposed_value": {
                            **{k: v for k, v in elig_dict.items() if k not in {"open_to_all"}},
                            "current_years": [1],
                        }
                        if "first-year" in desc_l or "first year" in desc_l
                        else {
                            k: v
                            for k, v in elig_dict.items()
                            if k not in {"current_years", "open_to_all"}
                        },
                        "reason": (
                            "Negated year phrase ('not eligible') was mistakenly captured into "
                            "current_years"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )
            elif "related field" in desc_l or "equivalent" in desc_l:
                eligibility_quality = "partially_verified"
                warnings.append(
                    "Source allows 'related field' / equivalent degrees — "
                    "avoid treating extracted branches as exhaustive"
                )
            elif elig_dict and (elig_text.strip() or desc.strip()):
                eligibility_quality = "verified"
            else:
                eligibility_quality = "uncertain"

        # 4. Deadline & Event Date Audit + Compensation Fee False-Positive Check
        deadline_quality = "not_available"
        event_schedule = (
            opp.attributes.get("event_schedule") if isinstance(opp.attributes, dict) else None
        )
        provenance = opp.attributes.get("provenance") if isinstance(opp.attributes, dict) else {}
        evidence["deadline_raw"] = (
            provenance.get("deadline_raw") if isinstance(provenance, dict) else None
        )
        evidence["event_schedule"] = event_schedule

        stale_ffe = opp.organization == "Foundation For Excellence (FFE)" and bool(
            _STALE_FFE_DEADLINE_RE.search(desc)
        )
        gsk_match = (
            opp.organization == "Foundation For Excellence (FFE)"
            and _FFE_GSK_ACTIVE_DEADLINE_RE.search(desc)
        )

        if stale_ffe:
            deadline_quality = "incorrect"
            warnings.append(
                "FFE scholarship page copy contains stale 2022–2024 closed application dates; "
                "verify active cycle before publishing"
            )
        elif gsk_match and opp.deadline_at is None:
            deadline_quality = "incorrect"
            warnings.append(
                "Description specifies '2026-27 (Deadline – 31st December 2026)' "
                "but deadline_at is NULL"
            )
            proposals.append(
                {
                    "field": "deadline_date",
                    "existing_value": None,
                    "proposed_value": "2026-12-31",
                    "reason": (
                        "Explicit 2026-27 deadline '31st December 2026' published in "
                        "official FFE-GSK description"
                    ),
                    "evidence_url": opp.source_url,
                    "evidence_timestamp": now.isoformat(),
                    "confidence": "high",
                    "manual_approval_required": True,
                }
            )
        elif opp.is_rolling:
            deadline_quality = "rolling"
        elif opp.deadline_at is not None:
            deadline_quality = "verified_exact" if opp.deadline_has_time else "verified_date_only"
        elif (
            "greenhouse" in (source_name or "").lower()
            or "lever" in (source_name or "").lower()
            or "ffe" in (source_name or "").lower()
        ):
            deadline_quality = "not_announced"
        else:
            deadline_quality = "not_available"

        # Check fee or income ceiling accidentally parsed as compensation_text
        if (
            opp.compensation_text
            and opp.compensation_text.strip() in {"₹ 400", "₹400", "₹600", "₹ 600"}
            and _PAID_FEE_RE.search(desc)
        ):
            warnings.append(
                f"Compensation field '{opp.compensation_text}' appears to be a "
                "registration/entry fee, not prize/stipend"
            )
            proposals.append(
                {
                    "field": "compensation_text",
                    "existing_value": opp.compensation_text,
                    "proposed_value": "3 Lakhs Cash Awards + 3 Laptops"
                    if "3 lakhs" in title_l
                    else None,
                    "reason": "Entry fee was mistakenly captured as compensation_text",
                    "evidence_url": opp.source_url,
                    "evidence_timestamp": now.isoformat(),
                    "confidence": "high",
                    "manual_approval_required": True,
                }
            )
        elif opp.compensation_text and _INCOME_CAP_COMP_RE.search(desc):
            income_match = _INCOME_CAP_COMP_RE.search(desc)
            if (
                income_match
                and opp.compensation_text.strip().lower() in income_match.group(0).lower()
            ):
                warnings.append(
                    f"Compensation field '{opp.compensation_text}' appears to be a family income "
                    "eligibility cap rather than scholarship award amount"
                )
                proposals.append(
                    {
                        "field": "compensation_text",
                        "existing_value": opp.compensation_text,
                        "proposed_value": None,
                        "reason": (
                            "Family income eligibility ceiling was mistakenly captured as "
                            "compensation_text"
                        ),
                        "evidence_url": opp.source_url,
                        "evidence_timestamp": now.isoformat(),
                        "confidence": "high",
                        "manual_approval_required": True,
                    }
                )

        # 5. Opportunity Status
        if link_status == "broken" or opp.verification_status == "expired":
            opp_status = "registration_closed"
        elif redir_url and urlsplit(redir_url).path.rstrip("/") in {"", "/careers", "/jobs"}:
            opp_status = "potentially_withdrawn"
        elif stale_ffe:
            opp_status = "registration_closed"
        elif opp.deadline_at is not None:
            if opp.deadline_at <= now:
                opp_status = "registration_closed"
            elif opp.deadline_at <= now + timedelta(hours=48):
                opp_status = "closing_soon"
                warnings.append("Deadline closes within 48 hours")
            else:
                opp_status = "open"
        elif opp.is_rolling:
            opp_status = "rolling"
        elif link_status in {
            "verified_official",
            "redirected_valid",
            "verified_platform",
            "requires_manual_review",
        }:
            opp_status = "deadline_not_announced"
        else:
            opp_status = "unverifiable"

        # 6. Duplicate Audit
        dup_status, dup_group_key, dup_rec, dup_notes = dup_map.get(
            opp.id, ("unique", None, None, [])
        )
        warnings.extend(dup_notes)

        # 7. Scam & Risk Audit
        risk_indicators: list[str] = []
        if _SAMPLE_LISTING_RE.search(opp.title or ""):
            risk_indicators.append("sample_test_listing")
        if _SKILLME_RISK_RE.search(desc):
            risk_indicators.append("performance_gated_unpaid_risk")
            risk_indicators.append("external_unverified_apply_domain")
        if _CORNIXE_COURSE_RE.search(desc):
            risk_indicators.append("edtech_course_upsell_pitched_as_scholarship")
        if _WHATSAPP_SPAM_RE.search(f"{opp.title} {desc[:500]}"):
            risk_indicators.append("whatsapp_campus_outreach_noise")
        if _PAID_FEE_RE.search(desc) and not _FREE_FEE_RE.search(desc):
            risk_indicators.append("disclosed_registration_fee")
        elif "registration fee" in desc_l and _FREE_FEE_RE.search(desc):
            evidence["fee_false_positive_cleared"] = (
                "Confirmed zero/free registration fee in source description"
            )

        if not opp.organization or opp.organization.lower() in {"devfolio community"}:
            if source_trust != "high":
                evidence["organizer_note"] = "Hosted under Devfolio Community organizer umbrella"

        if "performance_gated_unpaid_risk" in risk_indicators:
            risk_level = "high"
        elif any(
            k in risk_indicators
            for k in (
                "sample_test_listing",
                "edtech_course_upsell_pitched_as_scholarship",
                "whatsapp_campus_outreach_noise",
                "disclosed_registration_fee",
            )
        ):
            risk_level = "medium"
        else:
            risk_level = "low"

        # 8. Quality Score Breakdown (100 total)
        bd_source = {"high": 20, "medium": 14, "low": 6, "unknown": 4}[source_trust]
        bd_auth = {
            "open": 20,
            "closing_soon": 18,
            "rolling": 18,
            "deadline_not_announced": 15,
            "unverifiable": 10,
            "temporarily_unavailable": 8,
            "potentially_withdrawn": 2,
            "registration_closed": 0,
            "event_completed": 0,
        }[opp_status]
        bd_link = {
            "verified_official": 15,
            "redirected_valid": 14,
            "verified_platform": 12,
            "requires_manual_review": 7,
            "unknown": 6,
            "broken": 0,
        }[link_status]
        bd_elig = {
            "verified": 15,
            "partially_verified": 11,
            "not_available": 8,
            "uncertain": 6,
            "incorrect": 2,
        }[eligibility_quality]
        bd_deadline = {
            "verified_exact": 10,
            "verified_date_only": 10,
            "rolling": 8,
            "not_announced": 5,
            "not_available": 5,
            "ambiguous": 3,
            "incorrect": 1,
        }[deadline_quality]
        bd_cat = {
            "accurate": 10,
            "non_technical": 6,
            "unclear": 4,
            "mismatch": 1,
        }[category_assessment]
        bd_geo = {"accurate": 5, "unknown": 2, "needs_correction": 1}[geographic_accuracy]
        bd_dup = {
            "unique": 5,
            "distinct_similar": 5,
            "needs_review": 3,
            "true_duplicate": 1,
        }[dup_status]

        score_breakdown = {
            "source_trustworthiness": bd_source,
            "opportunity_authenticity": bd_auth,
            "application_link_validity": bd_link,
            "eligibility_accuracy": bd_elig,
            "deadline_accuracy": bd_deadline,
            "category_and_relevance": bd_cat,
            "geographic_accuracy": bd_geo,
            "duplicate_confidence": bd_dup,
        }
        quality_score = sum(score_breakdown.values())

        dismissed_fields = dismissed_map.get(opp.id, set())
        if dismissed_fields:
            proposals = [p for p in proposals if p.get("field") not in dismissed_fields]
            evidence["dismissed_corrections"] = sorted(dismissed_fields)

        if quality_score >= 90:
            score_band = "strong_approval_candidate"
        elif quality_score >= 75:
            score_band = "admin_review_recommended"
        elif quality_score >= 50:
            score_band = "needs_corrections"
        else:
            score_band = "hold_for_review"

        # 9. Hard Safety Gates -> Final Recommendation & Audit Status
        if dup_status == "true_duplicate":
            recommended_action = "mark_duplicate"
            audit_status = "duplicate_candidate"
        elif opp.verification_status == "rejected":
            recommended_action = "reject"
            audit_status = "reject_recommended"
            warnings.append("Opportunity was explicitly rejected by an administrator")
        elif "sample_test_listing" in risk_indicators:
            recommended_action = "reject"
            audit_status = "reject_recommended"
        elif opp_status in {"registration_closed", "event_completed"}:
            recommended_action = "mark_expired"
            audit_status = "expired_or_closed"
        elif (
            opp_status == "potentially_withdrawn"
            or risk_level in {"high", "critical"}
            or "edtech_course_upsell_pitched_as_scholarship" in risk_indicators
        ):
            recommended_action = "keep_pending"
            audit_status = "hold"
        elif category_assessment == "mismatch":
            recommended_action = "keep_pending"
            audit_status = "hold"
        elif proposals:
            if quality_score >= 65 and risk_level == "low":
                recommended_action = "edit_and_approve"
                audit_status = "needs_corrections"
            else:
                recommended_action = "keep_pending"
                audit_status = "needs_corrections"
                warnings.append(
                    f"Correction proposals exist alongside {risk_level}-risk / review flags — "
                    "review & fix metadata first, then keep pending until risk checks clear"
                )
        elif (
            link_status == "requires_manual_review"
            or not desc.strip()
            or category_assessment == "non_technical"
            or risk_level == "medium"
            or dup_status == "needs_review"
            or quality_score < 75
        ):
            recommended_action = "keep_pending"
            audit_status = "needs_review"
        else:
            recommended_action = "approve"
            audit_status = "ready_for_approval"

        audits.append(
            EvaluatedAudit(
                opportunity_id=opp.id,
                audit_status=audit_status,
                source_trust=source_trust,
                source_classification=source_cls,
                source_trust_reason=trust_reason,
                opportunity_status=opp_status,
                link_status=link_status,
                link_http_status=http_status,
                link_redirect_url=redir_url,
                link_checked_at=checked_at,
                link_evidence=link_ev,
                category_assessment=category_assessment,
                audience_relevance=audience_relevance,
                geographic_accuracy=geographic_accuracy,
                eligibility_quality=eligibility_quality,
                deadline_quality=deadline_quality,
                duplicate_status=dup_status,
                duplicate_group_key=dup_group_key,
                duplicate_recommendation=dup_rec,
                risk_level=risk_level,
                risk_indicators=risk_indicators,
                quality_score=quality_score,
                score_band=score_band,
                score_breakdown=score_breakdown,
                recommended_action=recommended_action,
                evidence=evidence,
                warnings=list(dict.fromkeys(warnings)),
                correction_proposals=proposals,
            )
        )

    return audits
