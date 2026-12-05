"""Integration tests for ORM metadata, CRUD, relationships, constraints, and rollbacks."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.models as models
from app.core.db import Base, get_session_factory
from app.db.seed import seed_catalog
from app.modules.admin.models import AuditLog
from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.catalog.models import Category, Skill
from app.modules.matching.models import UserOpportunityMatch
from app.modules.notifications.models import Notification
from app.modules.opportunities.models import (
    Opportunity,
    OpportunitySkill,
    OpportunityVerification,
)
from app.modules.profiles.models import UserProfile, UserSkill
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource
from app.modules.users.models import User

EXPECTED_TABLES = {
    "users",
    "user_profiles",
    "skills",
    "user_skills",
    "categories",
    "opportunity_sources",
    "opportunity_source_runs",
    "opportunities",
    "opportunity_skills",
    "opportunity_raw_items",
    "extraction_jobs",
    "opportunity_submissions",
    "opportunity_verifications",
    "opportunity_reports",
    "saved_opportunities",
    "applications",
    "application_status_history",
    "reminders",
    "notifications",
    "notification_preferences",
    "user_opportunity_matches",
    "audit_logs",
    "events",
}


def test_all_expected_tables_registered_in_metadata() -> None:
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables.keys()))
    assert len(models.__all__) >= 23


def _create_user(db: Session, suffix: str | None = None) -> User:
    tag = suffix or uuid4().hex[:8]
    user = User(
        firebase_uid=f"uid-{tag}",
        email=f"student-{tag}@example.edu.in",
        email_verified=True,
    )
    db.add(user)
    db.flush()
    return user


def _create_category(db: Session, slug: str | None = None) -> Category:
    tag = slug or f"cat-{uuid4().hex[:8]}"
    cat = Category(slug=tag, name=f"Category {tag}", sort_order=1)
    db.add(cat)
    db.flush()
    return cat


def _create_opportunity(
    db: Session,
    category: Category,
    *,
    canonical_url: str | None = None,
    status: str = "verified",
    published_at: datetime | None = None,
    created_by: User | None = None,
) -> Opportunity:
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]
    opp = Opportunity(
        category_id=category.id,
        title=f"Summer Internship {tag}",
        organization="Acme Labs",
        organization_normalized="acme labs",
        description="Build distributed backend systems with Python and PostgreSQL.",
        application_url=f"https://example.org/apply/{tag}",
        source_url=f"https://example.org/opp/{tag}",
        canonical_url=canonical_url or f"https://example.org/opp/{tag}",
        verification_status=status,
        published_at=published_at or (now if status == "verified" else None),
        deadline_at=now + timedelta(days=10),
        created_by=created_by.id if created_by else None,
    )
    db.add(opp)
    db.flush()
    return opp


def test_foundational_crud_relationships_and_search_vector(db_session: Session) -> None:
    user = _create_user(db_session)
    profile = UserProfile(
        user_id=user.id,
        full_name="Aarav Sharma",
        college="NIT Example",
        degree="btech",
        branch="cse",
        current_year=3,
        graduation_year=2027,
    )
    skill = Skill(name=f"Python-{uuid4().hex[:6]}", slug=f"python-{uuid4().hex[:6]}")
    category = _create_category(db_session)
    source = OpportunitySource(
        name=f"Official RSS {uuid4().hex[:6]}",
        base_url="https://example.org/feed.xml",
        source_type="rss",
        connector_key="rss_generic",
    )
    db_session.add_all([profile, skill, source])
    db_session.flush()

    db_session.add(UserSkill(user_id=user.id, skill_id=skill.id))
    opp = _create_opportunity(db_session, category, created_by=user)
    opp.primary_source_id = source.id

    db_session.add_all(
        [
            OpportunitySkill(opportunity_id=opp.id, skill_id=skill.id, is_required=True),
            OpportunityVerification(
                opportunity_id=opp.id,
                actor_user_id=user.id,
                action="approved",
                from_status="pending_verification",
                to_status="verified",
            ),
            SavedOpportunity(user_id=user.id, opportunity_id=opp.id),
            UserOpportunityMatch(
                user_id=user.id,
                opportunity_id=opp.id,
                eligibility_status="eligible",
                score=88,
                reasons=[{"criterion": "degree", "result": "pass", "text": "Matches B.Tech"}],
                profile_version=profile.profile_version,
            ),
        ]
    )
    app = Application(user_id=user.id, opportunity_id=opp.id, status="applied")
    db_session.add(app)
    db_session.flush()

    db_session.add(
        ApplicationStatusHistory(
            application_id=app.id,
            from_status="preparing",
            to_status="applied",
            note="Submitted online",
        )
    )
    db_session.flush()
    db_session.refresh(user)
    db_session.refresh(opp)

    assert user.profile is not None
    assert user.profile.full_name == "Aarav Sharma"
    assert len(user.user_skills) == 1
    assert len(opp.verifications) == 1
    assert len(app.history) == 1

    # Verify PostgreSQL generated search_vector supports full-text search
    found_id = db_session.scalar(
        select(Opportunity.id).where(
            Opportunity.id == opp.id,
            text("search_vector @@ websearch_to_tsquery('english', 'distributed PostgreSQL')"),
        )
    )
    assert found_id == opp.id


def test_foreign_key_deletion_behaviors(db_session: Session) -> None:
    user = _create_user(db_session)
    db_session.add(UserProfile(user_id=user.id, full_name="Meera Nair"))
    cat = _create_category(db_session)
    opp = _create_opportunity(db_session, cat, created_by=user)
    db_session.add(SavedOpportunity(user_id=user.id, opportunity_id=opp.id))
    db_session.add(
        AuditLog(actor_user_id=user.id, action="opp_approved", entity_type="opportunity")
    )
    db_session.flush()

    # Category with opportunities cannot be deleted (ON DELETE RESTRICT)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.delete(cat)
            db_session.flush()

    # Deleting user cascades profile & saved_opportunities, nullifies audit_logs & created_by
    user_id = user.id
    opp_id = opp.id
    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    assert db_session.get(UserProfile, user_id) is None
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(SavedOpportunity)
            .where(SavedOpportunity.user_id == user_id)
        )
        == 0
    )
    persisted_opp = db_session.get(Opportunity, opp_id)
    assert persisted_opp is not None
    assert persisted_opp.created_by is None
    audit_count = db_session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "opp_approved")
    )
    assert (audit_count or 0) >= 1


def test_unique_constraints_and_partial_canonical_url_index(db_session: Session) -> None:
    tag = uuid4().hex[:8]
    u1 = User(firebase_uid=f"uid-{tag}", email=f"CaseTest-{tag}@College.ac.in")
    db_session.add(u1)
    db_session.flush()

    # CITEXT enforces case-insensitive uniqueness on email
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(User(firebase_uid=f"uid2-{tag}", email=f"casetest-{tag}@college.ac.in"))
            db_session.flush()

    cat = _create_category(db_session)
    url = f"https://example.org/events/{tag}"
    _create_opportunity(db_session, cat, canonical_url=url, status="verified")

    # Duplicate active canonical_url fails
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            _create_opportunity(db_session, cat, canonical_url=url, status="pending_verification")

    # Rejected opportunity at same canonical_url does NOT block a new active listing
    rejected_url = f"https://example.org/events/rej-{tag}"
    _create_opportunity(db_session, cat, canonical_url=rejected_url, status="rejected")
    accepted = _create_opportunity(db_session, cat, canonical_url=rejected_url, status="verified")
    assert accepted.id is not None


def test_check_constraints_enforced(db_session: Session) -> None:
    cat = _create_category(db_session)
    user = _create_user(db_session)

    # Invalid role
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(User(firebase_uid=f"bad-{uuid4().hex}", email="a@b.com", role="root"))
            db_session.flush()

    # Source cannot be enabled without terms_reviewed_at
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                OpportunitySource(
                    name=f"src-{uuid4().hex[:6]}",
                    base_url="https://example.org/rss",
                    source_type="rss",
                    connector_key="rss_generic",
                    enabled=True,
                )
            )
            db_session.flush()

    # Verified opportunity requires published_at
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Opportunity(
                    category_id=cat.id,
                    title="Missing published_at",
                    organization="Org",
                    organization_normalized="org",
                    application_url="https://example.org/apply",
                    source_url="https://example.org/src",
                    verification_status="verified",
                    published_at=None,
                )
            )
            db_session.flush()

    # Invalid application_url scheme
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Opportunity(
                    category_id=cat.id,
                    title="Bad scheme",
                    organization="Org",
                    organization_normalized="org",
                    application_url="javascript:alert(1)",
                    source_url="https://example.org/src",
                    verification_status="pending_verification",
                )
            )
            db_session.flush()

    # Match score > 100
    opp = _create_opportunity(db_session, cat)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                UserOpportunityMatch(
                    user_id=user.id,
                    opportunity_id=opp.id,
                    eligibility_status="eligible",
                    score=101,
                    profile_version=1,
                )
            )
            db_session.flush()

    # Notification supports skipped_quota (DEC-005) and rejects unknown statuses
    notif = Notification(
        user_id=user.id,
        type="deadline_reminder",
        title="Due soon",
        body="Tomorrow",
        channel="email",
        status="skipped_quota",
        dedupe_key=f"dedupe-{uuid4().hex}",
    )
    db_session.add(notif)
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Notification(
                    user_id=user.id,
                    type="deadline_reminder",
                    title="Bad",
                    body="Bad",
                    channel="email",
                    status="unknown_status",
                    dedupe_key=f"dedupe-{uuid4().hex}",
                )
            )
            db_session.flush()


def test_transaction_rollback_discards_uncommitted_writes() -> None:
    session = get_session_factory()()
    uid = f"rollback-{uuid4().hex[:8]}"
    try:
        session.add(User(firebase_uid=uid, email=f"{uid}@example.com"))
        session.flush()
        session.rollback()

        exists = session.scalar(select(User.id).where(User.firebase_uid == uid))
        assert exists is None
    finally:
        session.close()


def test_seed_catalog_is_idempotent(db_session: Session) -> None:
    seed_catalog(db_session)
    db_session.flush()
    cats_count = db_session.scalar(select(func.count()).select_from(Category))
    skills_count = db_session.scalar(select(func.count()).select_from(Skill))

    added_cats, added_skills = seed_catalog(db_session)
    assert added_cats == 0
    assert added_skills == 0
    assert (cats_count or 0) >= 3
    assert (skills_count or 0) >= 25
