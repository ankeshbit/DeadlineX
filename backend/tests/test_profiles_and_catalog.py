"""Integration tests for student profiles, onboarding, skills, categories, and security."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier, require_verified
from app.core.time import utcnow
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.catalog.models import Category, Skill
from app.modules.notifications.models import NotificationPreference
from app.modules.opportunities.models import Opportunity, OpportunitySkill
from app.modules.profiles.models import UserProfile, UserSkill
from app.modules.users.models import User


@dataclass(frozen=True, slots=True)
class StubTokenEntry:
    """Stub token result modeling valid vs revoked Firebase tokens."""

    claims: VerifiedFirebaseClaims | None = None
    revoked: bool = False


class StubTokenVerifier:
    """In-memory TokenVerifier verifying check_revoked=True across P1-04 routes."""

    def __init__(self, tokens: dict[str, StubTokenEntry]) -> None:
        self.tokens = tokens
        self.check_revoked_calls: list[bool] = []

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        self.check_revoked_calls.append(check_revoked)
        entry = self.tokens.get(id_token)
        if entry is None:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        if check_revoked and entry.revoked:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        assert entry.claims is not None
        return entry.claims


def _cleanup_records(
    settings: Settings,
    *,
    uids: list[str],
    opp_ids: list[UUID],
    category_ids: list[UUID],
    skill_ids: list[UUID],
) -> None:
    with session_scope(settings) as session:
        if opp_ids:
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(opp_ids))
            ).all():
                session.delete(opp)
        if uids:
            for user in session.scalars(select(User).where(User.firebase_uid.in_(uids))).all():
                session.delete(user)
        if category_ids:
            for cat in session.scalars(select(Category).where(Category.id.in_(category_ids))).all():
                session.delete(cat)
        if skill_ids:
            for skill in session.scalars(select(Skill).where(Skill.id.in_(skill_ids))).all():
                session.delete(skill)


@pytest.fixture()
def test_env(
    test_settings: Settings,
) -> Generator[
    tuple[TestClient, StubTokenVerifier, dict[str, list]],
    None,
    None,
]:
    """Build TestClient backed by real PostgreSQL and cleanup registry."""
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {
        "uids": [],
        "opp_ids": [],
        "category_ids": [],
        "skill_ids": [],
    }
    verifier = StubTokenVerifier({})
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    @app.get("/_test/verified-only")
    def verified_only_probe(user: Annotated[User, Depends(require_verified)]) -> dict[str, str]:
        return {"email": user.email}

    try:
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        _cleanup_records(
            test_settings,
            uids=tracker["uids"],
            opp_ids=tracker["opp_ids"],
            category_ids=tracker["category_ids"],
            skill_ids=tracker["skill_ids"],
        )


def _register_and_sync(
    client: TestClient,
    verifier: StubTokenVerifier,
    tracker: dict[str, list],
    *,
    token: str,
    email_verified: bool = True,
    name: str | None = None,
) -> dict:
    tag = uuid4().hex[:10]
    uid = f"p104-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"student-{tag}@example.edu.in",
            email_verified=email_verified,
            name=name,
        )
    )
    resp = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    return resp.json()


def test_profile_progressive_onboarding_partial_updates_and_db_persistence(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = test_env
    synced = _register_and_sync(
        client,
        verifier,
        tracker,
        token="tok-student-1",
        name=None,
    )
    headers = {"Authorization": "Bearer tok-student-1"}

    # Initial profile exists from /auth/sync with 0% onboarding completion.
    initial = client.get("/v1/me/profile", headers=headers)
    assert initial.status_code == 200
    initial_data = initial.json()
    assert initial_data["user_id"] == synced["id"]
    assert initial_data["timezone"] == "Asia/Kolkata"
    assert initial_data["onboarding_completed"] is False
    assert initial_data["onboarding_status"]["is_complete"] is False
    assert initial_data["onboarding_status"]["completion_percentage"] == 0
    assert initial_data["onboarding_status"]["missing_required_fields"] == [
        "full_name",
        "college",
        "degree",
        "branch",
        "current_year",
        "graduation_year",
    ]
    start_version = initial_data["profile_version"]

    # Step 1: partial academic update normalizes whitespace/case and keeps incomplete status.
    valid_grad_year = utcnow().year + 1
    step1 = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={
            "full_name": "  Aarav   Sharma  ",
            "college": "  NIT   Surathkal  ",
            "degree": " BTech ",
            "branch": " CSE ",
            "onboarding_step": 1,
        },
    )
    assert step1.status_code == 200
    s1_data = step1.json()
    assert s1_data["full_name"] == "Aarav Sharma"
    assert s1_data["college"] == "NIT Surathkal"
    assert s1_data["degree"] == "btech"
    assert s1_data["branch"] == "cse"
    assert s1_data["onboarding_step"] == 1
    assert s1_data["onboarding_completed"] is False
    assert s1_data["onboarding_status"]["completion_percentage"] == 67
    assert s1_data["onboarding_status"]["completed_required_fields"] == [
        "full_name",
        "college",
        "degree",
        "branch",
    ]
    assert s1_data["onboarding_status"]["missing_required_fields"] == [
        "current_year",
        "graduation_year",
    ]
    assert s1_data["profile_version"] == start_version + 1

    # Step 2/3/4: add preferences & remaining required fields -> completes onboarding.
    cats_resp = client.get("/v1/categories")
    assert cats_resp.status_code == 200
    cat_ids = [item["id"] for item in cats_resp.json()["items"][:2]]
    assert len(cat_ids) == 2

    step_done = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={
            "current_year": 3,
            "graduation_year": valid_grad_year,
            "interests": ["  Backend ", "backend", "Distributed Systems"],
            "preferred_category_ids": [cat_ids[0], cat_ids[1], cat_ids[0]],
            "preferred_locations": [" Bengaluru ", "bengaluru", "Hyderabad"],
            "work_mode_pref": "Flexible",
            "timezone": "Asia/Tokyo",
            "onboarding_step": 4,
        },
    )
    assert step_done.status_code == 200
    done_data = step_done.json()
    assert done_data["onboarding_completed"] is True
    assert done_data["onboarding_completed_at"] is not None
    assert done_data["onboarding_status"]["is_complete"] is True
    assert done_data["onboarding_status"]["completion_percentage"] == 100
    assert done_data["onboarding_status"]["missing_required_fields"] == []
    assert done_data["interests"] == ["Backend", "Distributed Systems"]
    assert done_data["preferred_category_ids"] == cat_ids
    assert done_data["preferred_locations"] == ["Bengaluru", "Hyderabad"]
    assert done_data["work_mode_pref"] == "any"
    assert done_data["timezone"] == "Asia/Tokyo"
    # Earlier fields preserved without overwriting:
    assert done_data["full_name"] == "Aarav Sharma"
    assert done_data["college"] == "NIT Surathkal"
    assert done_data["degree"] == "btech"
    assert done_data["branch"] == "cse"

    # Dedicated onboarding status endpoint agrees and /v1/me reflects completion.
    onb_resp = client.get("/v1/me/onboarding", headers=headers)
    assert onb_resp.status_code == 200
    assert onb_resp.json()["is_complete"] is True
    assert onb_resp.json()["completion_percentage"] == 100

    me_resp = client.get("/v1/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["onboarding_completed"] is True

    # Partial update on a single field preserves all other fields and onboarding_completed_at.
    completed_at_before = done_data["onboarding_completed_at"]
    partial = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={"college": "IIIT Hyderabad"},
    )
    assert partial.status_code == 200
    p_data = partial.json()
    assert p_data["college"] == "IIIT Hyderabad"
    assert p_data["full_name"] == "Aarav Sharma"
    assert p_data["preferred_locations"] == ["Bengaluru", "Hyderabad"]
    assert p_data["onboarding_completed_at"] == completed_at_before

    # Clearing a required field resets server-computed onboarding_completed_at to null.
    cleared = client.patch("/v1/me/profile", headers=headers, json={"branch": None})
    assert cleared.status_code == 200
    assert cleared.json()["onboarding_completed"] is False
    assert cleared.json()["onboarding_completed_at"] is None
    assert cleared.json()["onboarding_status"]["missing_required_fields"] == ["branch"]

    # Confirm actual persistence in PostgreSQL.
    with session_scope(test_settings) as session:
        db_profile = session.scalar(
            select(UserProfile).where(UserProfile.user_id == UUID(synced["id"]))
        )
        assert db_profile is not None
        assert db_profile.college == "IIIT Hyderabad"
        assert db_profile.branch is None
        assert db_profile.work_mode_pref == "any"
        assert db_profile.onboarding_completed_at is None


def test_college_required_for_onboarding_completion(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = test_env
    synced = _register_and_sync(
        client,
        verifier,
        tracker,
        token="tok-college-req",
        name=None,
    )
    headers = {"Authorization": "Bearer tok-college-req"}
    valid_grad_year = utcnow().year + 1

    # Populate all required fields EXCEPT college -> must remain incomplete at 83%.
    without_college = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={
            "full_name": "Priya Nair",
            "degree": "btech",
            "branch": "ece",
            "current_year": 2,
            "graduation_year": valid_grad_year,
            "preferred_locations": ["Chennai"],
        },
    )
    assert without_college.status_code == 200
    wc_data = without_college.json()
    assert wc_data["college"] is None
    assert wc_data["onboarding_completed"] is False
    assert wc_data["onboarding_completed_at"] is None
    assert wc_data["onboarding_status"]["is_complete"] is False
    assert wc_data["onboarding_status"]["completed_required_fields"] == [
        "full_name",
        "degree",
        "branch",
        "current_year",
        "graduation_year",
    ]
    assert wc_data["onboarding_status"]["missing_required_fields"] == ["college"]
    assert wc_data["onboarding_status"]["completion_percentage"] == 83

    # Both /v1/me/profile and /v1/me/onboarding agree while incomplete.
    profile_get = client.get("/v1/me/profile", headers=headers)
    onboarding_get = client.get("/v1/me/onboarding", headers=headers)
    assert profile_get.status_code == 200
    assert onboarding_get.status_code == 200
    assert onboarding_get.json() == profile_get.json()["onboarding_status"]
    assert onboarding_get.json()["is_complete"] is False
    assert onboarding_get.json()["missing_required_fields"] == ["college"]
    assert onboarding_get.json()["completion_percentage"] == 83

    # Adding college completes onboarding while preserving existing fields.
    added_college = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={"college": "  NIT   Trichy  "},
    )
    assert added_college.status_code == 200
    ac_data = added_college.json()
    assert ac_data["college"] == "NIT Trichy"
    assert ac_data["full_name"] == "Priya Nair"
    assert ac_data["degree"] == "btech"
    assert ac_data["branch"] == "ece"
    assert ac_data["current_year"] == 2
    assert ac_data["graduation_year"] == valid_grad_year
    assert ac_data["preferred_locations"] == ["Chennai"]
    assert ac_data["onboarding_completed"] is True
    assert ac_data["onboarding_completed_at"] is not None
    assert ac_data["onboarding_status"]["is_complete"] is True
    assert ac_data["onboarding_status"]["missing_required_fields"] == []
    assert ac_data["onboarding_status"]["completion_percentage"] == 100

    # Both endpoints remain aligned once complete.
    profile_done = client.get("/v1/me/profile", headers=headers)
    onboarding_done = client.get("/v1/me/onboarding", headers=headers)
    assert profile_done.status_code == 200
    assert onboarding_done.status_code == 200
    assert onboarding_done.json() == profile_done.json()["onboarding_status"]
    assert onboarding_done.json()["is_complete"] is True

    # Unrelated partial update preserves college, completion timestamp, and other fields.
    completed_ts = ac_data["onboarding_completed_at"]
    unrelated_patch = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={"work_mode_pref": "remote"},
    )
    assert unrelated_patch.status_code == 200
    up_data = unrelated_patch.json()
    assert up_data["work_mode_pref"] == "remote"
    assert up_data["college"] == "NIT Trichy"
    assert up_data["preferred_locations"] == ["Chennai"]
    assert up_data["onboarding_completed_at"] == completed_ts

    # Clearing college resets onboarding_completed_at and updates both endpoints + DB.
    cleared_college = client.patch(
        "/v1/me/profile",
        headers=headers,
        json={"college": None},
    )
    assert cleared_college.status_code == 200
    cc_data = cleared_college.json()
    assert cc_data["college"] is None
    assert cc_data["onboarding_completed"] is False
    assert cc_data["onboarding_completed_at"] is None
    assert cc_data["onboarding_status"]["is_complete"] is False
    assert cc_data["onboarding_status"]["missing_required_fields"] == ["college"]
    assert cc_data["onboarding_status"]["completion_percentage"] == 83
    assert cc_data["work_mode_pref"] == "remote"

    onboarding_after_clear = client.get("/v1/me/onboarding", headers=headers)
    assert onboarding_after_clear.status_code == 200
    assert onboarding_after_clear.json() == cc_data["onboarding_status"]

    with session_scope(test_settings) as session:
        db_profile = session.scalar(
            select(UserProfile).where(UserProfile.user_id == UUID(synced["id"]))
        )
        assert db_profile is not None
        assert db_profile.college is None
        assert db_profile.onboarding_completed_at is None


def test_profile_validation_and_category_checks(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = test_env
    _register_and_sync(client, verifier, tracker, token="tok-val", name="Val Student")
    headers = {"Authorization": "Bearer tok-val"}

    inactive_cat = Category(
        slug=f"inactive-{uuid4().hex[:8]}",
        name="Archived Category",
        sort_order=99,
        is_active=False,
    )
    with session_scope(test_settings) as session:
        session.add(inactive_cat)
        session.flush()
        inactive_cat_id = inactive_cat.id
    tracker["category_ids"].append(inactive_cat_id)

    too_old_grad_year = utcnow().year - 2

    invalid_payloads: list[dict] = [
        {"full_name": "   "},
        {"full_name": "A" * 121},
        {"college": ""},
        {"college": "C" * 201},
        {"degree": "phd"},
        {"branch": "   "},
        {"current_year": 0},
        {"current_year": 7},
        {"current_year": True},
        {"graduation_year": too_old_grad_year},
        {"graduation_year": 2041},
        {"graduation_year": False},
        {"work_mode_pref": "telepathic"},
        {"timezone": "Mars/Olympus"},
        {"onboarding_step": 5},
        {"interests": None},
        {"interests": [""]},
        {"interests": [f"tag-{i}" for i in range(31)]},
        {"preferred_locations": None},
        {"preferred_category_ids": None},
        {"preferred_category_ids": [str(uuid4())]},  # unknown category
        {"preferred_category_ids": [str(inactive_cat_id)]},  # inactive category
        {"onboarding_completed": True},  # extra field forbidden
        {"role": "admin"},  # role injection forbidden
        {"user_id": str(uuid4())},  # identity injection forbidden
    ]

    for payload in invalid_payloads:
        resp = client.patch("/v1/me/profile", headers=headers, json=payload)
        assert resp.status_code == 422, (
            f"Expected 422 for {payload}, got {resp.status_code}: {resp.text}"
        )
        assert resp.json()["error"]["code"] == "validation_error"


def test_skills_typeahead_replace_dedupe_remove_and_ownership(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = test_env
    user_a = _register_and_sync(client, verifier, tracker, token="tok-skill-a", name="User A")
    user_b = _register_and_sync(client, verifier, tracker, token="tok-skill-b", name="User B")
    headers_a = {"Authorization": "Bearer tok-skill-a"}
    headers_b = {"Authorization": "Bearer tok-skill-b"}

    # Unauthenticated /v1/skills rejected.
    assert client.get("/v1/skills?q=py").status_code == 401

    # Case-insensitive & alias typeahead search.
    q_py = client.get("/v1/skills?q=PY&limit=10", headers=headers_a)
    assert q_py.status_code == 200
    py_items = q_py.json()["items"]
    assert any(item["name"] == "Python" for item in py_items)

    q_alias = client.get("/v1/skills?q=REACTJS&limit=5", headers=headers_a)
    assert q_alias.status_code == 200
    assert any(item["name"] == "React" for item in q_alias.json()["items"])

    all_skills_resp = client.get("/v1/skills?limit=50", headers=headers_a)
    assert all_skills_resp.status_code == 200
    all_skills = all_skills_resp.json()["items"]
    python_id = next(item["id"] for item in all_skills if item["name"] == "Python")

    # Duplicate skill IDs & case-insensitive skill_names deduplicate cleanly without 500.
    put_resp = client.put(
        "/v1/me/skills",
        headers=headers_a,
        json={
            "skill_ids": [python_id, python_id],
            "skill_names": ["sql", "SQL", "python"],
        },
    )
    assert put_resp.status_code == 200
    assigned_names = [item["name"] for item in put_resp.json()["skills"]]
    assert assigned_names == ["Python", "SQL"]
    assert put_resp.json()["profile_version"] >= 2

    # Unknown skill ID, unknown skill name, missing body, > 30 skills all return 422.
    assert (
        client.put(
            "/v1/me/skills", headers=headers_a, json={"skill_ids": [str(uuid4())]}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/v1/me/skills", headers=headers_a, json={"skill_names": ["MadeUpFramework"]}
        ).status_code
        == 422
    )
    assert client.put("/v1/me/skills", headers=headers_a, json={}).status_code == 422

    # Generate 31 distinct skills in DB to test max 30 enforcement.
    extra_skill_ids: list[UUID] = []
    with session_scope(test_settings) as session:
        existing_ids = list(session.scalars(select(Skill.id)).all())
        needed = max(0, 31 - len(existing_ids))
        for idx in range(needed):
            extra = Skill(
                name=f"ExtraSkill-{idx}-{uuid4().hex[:6]}",
                slug=f"extra-skill-{idx}-{uuid4().hex[:6]}",
                aliases=[],
            )
            session.add(extra)
            session.flush()
            extra_skill_ids.append(extra.id)
        thirty_one_ids = [str(sid) for sid in (existing_ids + extra_skill_ids)[:31]]
    tracker["skill_ids"].extend(extra_skill_ids)

    over_limit = client.put("/v1/me/skills", headers=headers_a, json={"skill_ids": thirty_one_ids})
    assert over_limit.status_code == 422

    # User B cannot delete User A's skill (404), and User A retains Python + SQL.
    cross_del = client.delete(f"/v1/me/skills/{python_id}", headers=headers_b)
    assert cross_del.status_code == 404
    assert [
        s["name"] for s in client.get("/v1/me/profile", headers=headers_a).json()["skills"]
    ] == [
        "Python",
        "SQL",
    ]

    # User A removes a single skill via DELETE and clears remaining via empty list.
    del_resp = client.delete(f"/v1/me/skills/{python_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert [item["name"] for item in del_resp.json()["skills"]] == ["SQL"]
    assert client.delete(f"/v1/me/skills/{python_id}", headers=headers_a).status_code == 404

    clear_resp = client.put("/v1/me/skills", headers=headers_a, json={"skill_ids": []})
    assert clear_resp.status_code == 200
    assert clear_resp.json()["skills"] == []

    # Verify DB state for both users.
    with session_scope(test_settings) as session:
        assert (
            session.scalars(select(UserSkill).where(UserSkill.user_id == UUID(user_a["id"]))).all()
            == []
        )
        assert (
            session.scalars(select(UserSkill).where(UserSkill.user_id == UUID(user_b["id"]))).all()
            == []
        )


def test_settings_and_public_catalog_filters_meta(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = test_env
    user = _register_and_sync(client, verifier, tracker, token="tok-set", name="Settings User")
    headers = {"Authorization": "Bearer tok-set"}

    initial = client.get("/v1/me/settings", headers=headers)
    assert initial.status_code == 200
    s_init = initial.json()
    assert s_init["timezone"] == "Asia/Kolkata"
    assert s_init["reminder_defaults"] == [10080, 4320, 1440, 0]
    assert s_init["email_digest_day"] is None
    assert any(
        item["type"] == "deadline_reminder"
        and item["channel"] == "email"
        and item["enabled"] is True
        for item in s_init["notification_preferences"]
    )

    updated = client.patch(
        "/v1/me/settings",
        headers=headers,
        json={
            "timezone": "America/New_York",
            "reminder_defaults": [1440, 60, 1440],
            "email_digest_day": 5,
            "notification_preferences": [
                {"type": "deadline_reminder", "channel": "email", "enabled": False},
                {"type": "system", "channel": "in_app", "enabled": False},
            ],
        },
    )
    assert updated.status_code == 200
    u_data = updated.json()
    assert u_data["timezone"] == "America/New_York"
    assert u_data["reminder_defaults"] == [1440, 60]
    assert u_data["email_digest_day"] == 5
    pref_map = {(p["type"], p["channel"]): p["enabled"] for p in u_data["notification_preferences"]}
    assert pref_map[("deadline_reminder", "email")] is False
    assert pref_map[("system", "in_app")] is False
    assert pref_map[("deadline_changed", "email")] is True

    # Invalid settings rejected with 422.
    assert (
        client.patch("/v1/me/settings", headers=headers, json={"timezone": "Bad/Zone"}).status_code
        == 422
    )
    assert (
        client.patch(
            "/v1/me/settings", headers=headers, json={"reminder_defaults": [50000]}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/v1/me/settings", headers=headers, json={"reminder_defaults": [1, 2, 3, 4, 5, 6, 7]}
        ).status_code
        == 422
    )
    assert (
        client.patch("/v1/me/settings", headers=headers, json={"email_digest_day": 7}).status_code
        == 422
    )

    with session_scope(test_settings) as session:
        prefs = session.scalars(
            select(NotificationPreference).where(NotificationPreference.user_id == UUID(user["id"]))
        ).all()
        assert len(prefs) == 2

    # Public /v1/categories and /v1/filters/meta count only active verified items.
    meta_before = client.get("/v1/filters/meta").json()
    hack_before = next(c["count"] for c in meta_before["categories"] if c["slug"] == "hackathons")
    work_before = {m["work_mode"]: m["count"] for m in meta_before["work_modes"]}
    py_before = next(
        (s["count"] for s in meta_before["top_skills"] if s["slug"] == "python"),
        0,
    )

    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]
    with session_scope(test_settings) as session:
        hack_cat = session.scalar(select(Category).where(Category.slug == "hackathons"))
        py_skill = session.scalar(select(Skill).where(Skill.slug == "python"))
        assert hack_cat is not None and py_skill is not None

        verified_opp = Opportunity(
            category_id=hack_cat.id,
            title=f"Verified Hack {tag}",
            organization="Org",
            organization_normalized="org",
            application_url=f"https://example.org/apply/{tag}-1",
            source_url=f"https://example.org/src/{tag}-1",
            canonical_url=f"https://example.org/src/{tag}-1",
            work_mode="remote",
            verification_status="verified",
            published_at=now,
            deadline_at=now + timedelta(days=5),
        )
        expired_opp = Opportunity(
            category_id=hack_cat.id,
            title=f"Expired Hack {tag}",
            organization="Org",
            organization_normalized="org",
            application_url=f"https://example.org/apply/{tag}-2",
            source_url=f"https://example.org/src/{tag}-2",
            canonical_url=f"https://example.org/src/{tag}-2",
            work_mode="onsite",
            verification_status="verified",
            published_at=now - timedelta(days=10),
            deadline_at=now - timedelta(days=1),
        )
        pending_opp = Opportunity(
            category_id=hack_cat.id,
            title=f"Pending Hack {tag}",
            organization="Org",
            organization_normalized="org",
            application_url=f"https://example.org/apply/{tag}-3",
            source_url=f"https://example.org/src/{tag}-3",
            canonical_url=f"https://example.org/src/{tag}-3",
            work_mode="hybrid",
            verification_status="pending_verification",
            deadline_at=now + timedelta(days=5),
        )
        session.add_all([verified_opp, expired_opp, pending_opp])
        session.flush()
        session.add(
            OpportunitySkill(
                opportunity_id=verified_opp.id,
                skill_id=py_skill.id,
                is_required=True,
            )
        )
        session.add(
            OpportunitySkill(
                opportunity_id=pending_opp.id,
                skill_id=py_skill.id,
                is_required=True,
            )
        )
        tracker["opp_ids"].extend([verified_opp.id, expired_opp.id, pending_opp.id])

    meta_resp = client.get("/v1/filters/meta")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    hack_meta = next(c for c in meta["categories"] if c["slug"] == "hackathons")
    assert hack_meta["count"] == hack_before + 1
    work_map = {m["work_mode"]: m["count"] for m in meta["work_modes"]}
    assert work_map["remote"] == work_before["remote"] + 1
    assert work_map["onsite"] == work_before["onsite"]
    assert work_map["hybrid"] == work_before["hybrid"]
    py_after = next(s["count"] for s in meta["top_skills"] if s["slug"] == "python")
    assert py_after == py_before + 1


def test_profile_security_revocation_unverified_and_cross_user_isolation(
    test_env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
) -> None:
    client, verifier, tracker = test_env

    # All /v1/me/* endpoints reject unauthenticated requests.
    for method, path, body in (
        ("GET", "/v1/me/profile", None),
        ("PATCH", "/v1/me/profile", {"full_name": "Anon"}),
        ("GET", "/v1/me/onboarding", None),
        ("PUT", "/v1/me/skills", {"skill_ids": []}),
        ("DELETE", f"/v1/me/skills/{uuid4()}", None),
        ("GET", "/v1/me/settings", None),
        ("PATCH", "/v1/me/settings", {"timezone": "UTC"}),
    ):
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "invalid_token"

    # Unverified user may complete onboarding (DEC-001); require_verified stays enforced.
    _register_and_sync(
        client,
        verifier,
        tracker,
        token="tok-unverified",
        email_verified=False,
        name="Unverified Student",
    )
    unv_headers = {"Authorization": "Bearer tok-unverified"}
    assert (
        client.patch("/v1/me/profile", headers=unv_headers, json={"degree": "bca"}).status_code
        == 200
    )
    verified_probe = client.get("/_test/verified-only", headers=unv_headers)
    assert verified_probe.status_code == 403
    assert verified_probe.json()["error"]["code"] == "email_not_verified"

    # User A & User B isolation on profile updates.
    _register_and_sync(client, verifier, tracker, token="tok-iso-a", name="User Alpha")
    _register_and_sync(client, verifier, tracker, token="tok-iso-b", name="User Beta")
    client.patch(
        "/v1/me/profile",
        headers={"Authorization": "Bearer tok-iso-a"},
        json={"college": "Alpha College"},
    )
    client.patch(
        "/v1/me/profile",
        headers={"Authorization": "Bearer tok-iso-b"},
        json={"college": "Beta College"},
    )
    assert (
        client.get("/v1/me/profile", headers={"Authorization": "Bearer tok-iso-a"}).json()[
            "college"
        ]
        == "Alpha College"
    )
    assert (
        client.get("/v1/me/profile", headers={"Authorization": "Bearer tok-iso-b"}).json()[
            "college"
        ]
        == "Beta College"
    )

    # Revoked Firebase token rejected across all P1-04 authenticated routes (check_revoked=True).
    verifier.tokens["tok-iso-a"] = StubTokenEntry(
        claims=verifier.tokens["tok-iso-a"].claims,
        revoked=True,
    )
    verifier.check_revoked_calls.clear()
    for method, path, body in (
        ("GET", "/v1/me/profile", None),
        ("PATCH", "/v1/me/profile", {"full_name": "Revoked"}),
        ("GET", "/v1/me/onboarding", None),
        ("PUT", "/v1/me/skills", {"skill_ids": []}),
        ("DELETE", f"/v1/me/skills/{uuid4()}", None),
        ("GET", "/v1/me/settings", None),
        ("PATCH", "/v1/me/settings", {"timezone": "UTC"}),
        ("GET", "/v1/skills?q=py", None),
    ):
        resp = client.request(
            method, path, headers={"Authorization": "Bearer tok-iso-a"}, json=body
        )
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "invalid_token"
    assert verifier.check_revoked_calls
    assert all(flag is True for flag in verifier.check_revoked_calls)
