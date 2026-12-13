"""Exact and fuzzy duplicate detection for incoming ingested opportunities."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.ingestion.normalizer import classify_and_normalize_geography
from app.modules.opportunities.models import Opportunity


@dataclass(frozen=True, slots=True)
class DuplicateCheckResult:
    """Outcome of checking an extracted candidate against active/verified/pending listings."""

    exact_opportunity_id: UUID | None = None
    candidate_opportunity_id: UUID | None = None
    match_type: str = (
        "none"  # none | exact_canonical_url | exact_content_hash | exact_source_url | fuzzy
    )
    similarity_score: float = 0.0
    reason: str | None = None


def _tokens(text_val: str) -> set[str]:
    return {t for t in re.sub(r"[^a-z0-9\s]+", " ", text_val.lower()).split() if len(t) > 1}


def title_token_similarity(left: str, right: str) -> float:
    """Compute a conservative combined token-Jaccard and SequenceMatcher score."""
    l_clean = " ".join(re.sub(r"[^a-z0-9\s]+", " ", left.lower()).split())
    r_clean = " ".join(re.sub(r"[^a-z0-9\s]+", " ", right.lower()).split())
    if not l_clean or not r_clean:
        return 0.0
    seq_ratio = SequenceMatcher(None, l_clean, r_clean).ratio()
    lt = _tokens(l_clean)
    rt = _tokens(r_clean)
    jaccard = len(lt & rt) / max(1, len(lt | rt))
    return round((0.6 * seq_ratio) + (0.4 * jaccard), 4)


def organizations_compatible(org_norm_a: str | None, org_norm_b: str | None) -> bool:
    """Prevent false positives when titles are generic across distinct organizations."""
    if not org_norm_a or not org_norm_b:
        return False
    if org_norm_a == org_norm_b:
        return True
    if len(org_norm_a) >= 4 and len(org_norm_b) >= 4:
        if org_norm_a in org_norm_b or org_norm_b in org_norm_a:
            return True
    return SequenceMatcher(None, org_norm_a, org_norm_b).ratio() >= 0.85


def _deadlines_close(dl_a: datetime | None, dl_b: datetime | None) -> bool:
    if dl_a is None or dl_b is None:
        return True
    return abs((dl_a - dl_b).total_seconds()) <= 2 * 86400


def locations_compatible(
    loc_a: str | None,
    country_a: str | None,
    loc_b: str | None,
    country_b: str | None,
) -> bool:
    """Prevent merging identically titled roles in distinct cities or countries."""
    geo_a = classify_and_normalize_geography(location=loc_a, raw_country=country_a)
    geo_b = classify_and_normalize_geography(location=loc_b, raw_country=country_b)

    if geo_a.country and geo_b.country and geo_a.country.lower() != geo_b.country.lower():
        return False
    if geo_a.city and geo_b.city and geo_a.city.lower() != geo_b.city.lower():
        return False
    if loc_a and loc_b and geo_a.city is None and geo_b.city is None:
        tok_a = _tokens(loc_a)
        tok_b = _tokens(loc_b)
        if tok_a and tok_b and not (tok_a & tok_b):
            return False
    return True


def detect_duplicate_opportunity(
    db: Session,
    *,
    title: str,
    organization_normalized: str | None,
    canonical_url: str,
    source_url: str,
    content_hash: str,
    deadline_at: datetime | None,
    location: str | None = None,
    country: str | None = None,
    category_slug: str | None = None,
) -> DuplicateCheckResult:
    """Detect exact and conservative likely duplicates without mutating verified listings."""
    active_scope = and_(
        Opportunity.archived_at.is_(None),
        Opportunity.duplicate_of_id.is_(None),
        Opportunity.verification_status != "rejected",
    )

    # 1. Exact canonical_url match
    by_canonical = db.scalar(
        select(Opportunity).where(active_scope, Opportunity.canonical_url == canonical_url)
    )
    if by_canonical is not None:
        return DuplicateCheckResult(
            exact_opportunity_id=by_canonical.id,
            candidate_opportunity_id=by_canonical.id,
            match_type="exact_canonical_url",
            similarity_score=1.0,
            reason=f"Exact canonical URL match with existing opportunity {by_canonical.id}",
        )

    # 2. Exact content_hash match
    by_hash = db.scalar(
        select(Opportunity).where(active_scope, Opportunity.content_hash == content_hash)
    )
    if by_hash is not None:
        return DuplicateCheckResult(
            exact_opportunity_id=by_hash.id,
            candidate_opportunity_id=by_hash.id,
            match_type="exact_content_hash",
            similarity_score=1.0,
            reason=f"Exact content fingerprint match with existing opportunity {by_hash.id}",
        )

    # 3. Exact source_url match
    by_source_url = db.scalar(
        select(Opportunity).where(active_scope, Opportunity.source_url == source_url)
    )
    if by_source_url is not None:
        return DuplicateCheckResult(
            exact_opportunity_id=by_source_url.id,
            candidate_opportunity_id=by_source_url.id,
            match_type="exact_source_url",
            similarity_score=1.0,
            reason=f"Exact source URL match with existing opportunity {by_source_url.id}",
        )

    # 4. Conservative fuzzy match (organization + close deadline + >=0.80 title similarity)
    if not organization_normalized:
        return DuplicateCheckResult()

    candidate_rows = db.scalars(
        select(Opportunity)
        .options(selectinload(Opportunity.category))
        .where(
            active_scope,
            or_(
                Opportunity.organization_normalized == organization_normalized,
                Opportunity.organization_normalized.ilike(f"%{organization_normalized[:24]}%"),
            ),
        )
        .order_by(Opportunity.created_at.desc())
        .limit(100)
    ).all()

    best_match: Opportunity | None = None
    best_score = 0.0
    for candidate in candidate_rows:
        if (
            category_slug
            and candidate.category is not None
            and candidate.category.slug != category_slug
        ):
            continue
        if not organizations_compatible(organization_normalized, candidate.organization_normalized):
            continue
        if not locations_compatible(location, country, candidate.location, candidate.country):
            continue
        if not _deadlines_close(deadline_at, candidate.deadline_at):
            continue
        score = title_token_similarity(title, candidate.title)
        if score >= 0.80 and score > best_score:
            best_score = score
            best_match = candidate

    if best_match is not None:
        return DuplicateCheckResult(
            exact_opportunity_id=None,
            candidate_opportunity_id=best_match.id,
            match_type="fuzzy",
            similarity_score=best_score,
            reason=(
                f"Likely duplicate of '{best_match.title}' ({best_match.organization}) "
                f"[similarity={best_score:.2f}]"
            ),
        )

    return DuplicateCheckResult()
