"""Phase 5 Opportunity Quality Audit, URL checks, scoring, and moderation tests."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.ingestion.fetcher import SafeFetcher
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.applications.models import Application
from app.modules.audit import service as audit_service
from app.modules.audit.evaluator import (
    AUDIT_VERSION,
    UrlCheckEvidence,
    classify_source_trust,
    evaluate_all_opportunities,
)
from app.modules.audit.models import OpportunityAudit
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _StubEntry:
    claims: VerifiedFirebaseClaims | None = None
    revoked: bool = False


class _StubTokenVerifier:
    def __init__(self) -> None:
        self.tokens: dict[str, _StubEntry] = {}

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        entry = self.tokens.get(id_token)
        if entry is None or (check_revoked and entry.revoked):
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        assert entry.claims is not None
        return entry.claims


@pytest.fixture()
def audit_env(
    test_settings: Settings,
) -> Generator[tuple[TestClient, _StubTokenVerifier, dict[str, list[UUID]]], None, None]:
    verifier = _StubTokenVerifier()
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    created: dict[str, list[UUID]] = {"opp_ids": [], "source_ids": [], "user_ids": []}

    with session_scope(test_settings) as db:
        seed_catalog(db)

    verifier.tokens["admin-tok"] = _StubEntry(
        claims=VerifiedFirebaseClaims(
            uid="fb-audit-admin",
            email="audit-admin@college.edu.in",
            email_verified=True,
            name="Audit Admin",
        )
    )
    verifier.tokens["student-tok"] = _StubEntry(
        claims=VerifiedFirebaseClaims(
            uid="fb-audit-student",
            email="audit-student@college.edu.in",
            email_verified=True,
            name="Audit Student",
        )
    )

    with TestClient(app) as client:
        assert (
            client.post("/v1/auth/sync", headers={"Authorization": "Bearer admin-tok"}).status_code
            == 200
        )
        assert (
            client.post(
                "/v1/auth/sync", headers={"Authorization": "Bearer student-tok"}
            ).status_code
            == 200
        )
        with session_scope(test_settings) as db:
            admin_user = db.scalar(select(User).where(User.firebase_uid == "fb-audit-admin"))
            student_user = db.scalar(select(User).where(User.firebase_uid == "fb-audit-student"))
            assert admin_user is not None and student_user is not None
            set_role(db, user=admin_user, role="admin")
            created["user_ids"].extend([admin_user.id, student_user.id])

        yield client, verifier, created

    with session_scope(test_settings) as db:
        if created["opp_ids"]:
            db.execute(
                delete(OpportunitySubmission).where(
                    OpportunitySubmission.opportunity_id.in_(created["opp_ids"])
                )
            )
            for opp in db.scalars(
                select(Opportunity).where(Opportunity.id.in_(created["opp_ids"]))
            ).all():
                db.delete(opp)
        if created["source_ids"]:
            db.execute(
                delete(OpportunitySource).where(OpportunitySource.id.in_(created["source_ids"]))
            )
        if created["user_ids"]:
            db.execute(
                delete(AuditLog).where(
                    AuditLog.actor_user_id.in_(created["user_ids"])
                    | AuditLog.entity_id.in_(created["user_ids"])
                )
            )
            for user in db.scalars(select(User).where(User.id.in_(created["user_ids"]))).all():
                db.delete(user)


def test_source_trust_classifications() -> None:
    trust, cls, _ = classify_source_trust(
        "Rubrik Careers — Greenhouse Job Board API",
        "https://boards-api.greenhouse.io/v1/boards/rubrik/jobs",
    )
    assert trust == "high"
    assert cls == "official_ats"

    trust_ffe, cls_ffe, _ = classify_source_trust(
        "Foundation For Excellence (FFE) — India Scholarships API",
        "https://ffe.org/ffe-wsp-scholarship-program/",
    )
    assert trust_ffe == "high"
    assert cls_ffe == "official_website"

    trust_unstop, cls_unstop, _ = classify_source_trust(
        "Unstop Open Hackathons — Public API",
        "https://unstop.com/hackathons/demo",
    )
    assert trust_unstop == "medium"
    assert cls_unstop == "established_aggregator"

    trust_unk, cls_unk, _ = classify_source_trust(None, "https://unknown-site.example/opp")
    assert trust_unk == "unknown"
    assert cls_unk == "unknown"


def test_safe_url_check_handles_redirects_403_404_429_and_timeouts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if url_str.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if "/redirect-generic" in url_str:
            return httpx.Response(302, headers={"Location": "https://www.figma.com/careers/"})
        if url_str == "https://www.figma.com/careers/":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html"},
                text="<html><title>Careers at Figma</title><body>Careers</body></html>",
            )
        if "/status-403" in url_str:
            return httpx.Response(403, text="Forbidden")
        if "/status-404" in url_str:
            return httpx.Response(404, text="Not found")
        if "/status-429" in url_str:
            return httpx.Response(429, headers={"Retry-After": "1"}, text="Too many")
        if "/timeout" in url_str:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            text="<html><title>Job Application</title><body>Apply now</body></html>",
        )

    fetcher = SafeFetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        max_retries=0,
    )

    ok_ev = audit_service.check_application_url_safely(
        "https://job-boards.greenhouse.io/scaleai/jobs/1", fetcher=fetcher
    )
    assert ok_ev.http_status == 200
    assert "open_cta" in ok_ev.cues

    redir_ev = audit_service.check_application_url_safely(
        "https://boards.greenhouse.io/redirect-generic", fetcher=fetcher
    )
    assert redir_ev.redirect_destination == "https://www.figma.com/careers/"

    ev_403 = audit_service.check_application_url_safely(
        "https://example.org/status-403", fetcher=fetcher
    )
    assert ev_403.http_status == 403 and ev_403.blocked is True

    ev_404 = audit_service.check_application_url_safely(
        "https://example.org/status-404", fetcher=fetcher
    )
    assert ev_404.http_status == 404

    ev_429 = audit_service.check_application_url_safely(
        "https://example.org/status-429", fetcher=fetcher
    )
    assert ev_429.http_status == 429

    ev_to = audit_service.check_application_url_safely(
        "https://example.org/timeout", fetcher=fetcher
    )
    assert ev_to.cues == ["FetchTimeoutError"]


def test_audit_evaluator_scoring_determinism_proposals_and_safety_gates(
    test_settings: Settings,
) -> None:
    now = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)
    with session_scope(test_settings) as db:
        seed_catalog(db)
        cats = {c.slug: c for c in db.scalars(select(Category)).all()}

        src_gh = OpportunitySource(
            name=f"Audit Test GH {uuid4().hex[:6]}",
            base_url=f"https://boards-api.greenhouse.io/v1/boards/{uuid4().hex[:6]}/jobs",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=now,
            enabled=True,
        )
        src_unstop = OpportunitySource(
            name=f"Audit Test Unstop {uuid4().hex[:6]}",
            base_url=f"https://unstop.com/api/public/opportunity/search-result?test={uuid4().hex[:6]}",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=now,
            enabled=True,
        )
        src_ffe = OpportunitySource(
            name=f"Foundation For Excellence (FFE) Test {uuid4().hex[:6]}",
            base_url=f"https://ffe.org/wp-json/wp/v2/pages?test={uuid4().hex[:6]}",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=now,
            enabled=True,
        )
        db.add_all([src_gh, src_unstop, src_ffe])
        db.flush()

        # 1. Rubrik Palo Alto misclassified global
        opp_rubrik = Opportunity(
            id=uuid4(),
            category_id=cats["internships"].id,
            title="Product Growth Intern (MBA), Summer 2027",
            organization="Rubrik",
            organization_normalized="rubrik",
            description="At Rubrik we help enterprises worldwide.",
            eligibility={"degrees": ["mba"]},
            location="Palo Alto, CA",
            country="Global",
            geographic_scope="global",
            application_url=f"https://www.rubrik.com/company/careers/job.{uuid4().hex[:6]}",
            source_url=f"https://www.rubrik.com/company/careers/job.{uuid4().hex[:6]}",
            canonical_url=f"https://www.rubrik.com/company/careers/job.{uuid4().hex[:6]}",
            primary_source_id=src_gh.id,
        )
        # 2. Sample listing
        opp_sample = Opportunity(
            id=uuid4(),
            category_id=cats["hackathons"].id,
            title="Digital Safety Hackathon 2026 (Sample Listing)",
            organization="Test Uni",
            organization_normalized="test uni",
            description="Sample hackathon Zero Registration Fee",
            deadline_at=now + timedelta(days=5),
            deadline_has_time=True,
            location="Online (Global)",
            geographic_scope="global",
            application_url=f"https://unstop.com/hackathons/sample-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/hackathons/sample-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/hackathons/sample-{uuid4().hex[:6]}",
            primary_source_id=src_unstop.id,
        )
        # 3. FFE GSK with hidden Dec 31 2026 deadline and false mnc branch
        opp_gsk = Opportunity(
            id=uuid4(),
            category_id=cats["scholarships"].id,
            title="FFE-GSK Scholarship Program",
            organization="Foundation For Excellence (FFE)",
            organization_normalized="foundation for excellence ffe",
            description=(
                "GSK Scholars Programme in association with FFE "
                "2026-27 ( Deadline – 31st December 2026)"
            ),
            eligibility={"branches": ["mnc"]},
            location="India",
            country="India",
            geographic_scope="india",
            application_url=f"https://ffe.org/ffe-gsk-test-{uuid4().hex[:6]}/",
            source_url=f"https://ffe.org/ffe-gsk-test-{uuid4().hex[:6]}/",
            canonical_url=f"https://ffe.org/ffe-gsk-test-{uuid4().hex[:6]}/",
            primary_source_id=src_ffe.id,
        )
        # 4. SkillMe high-risk internship
        opp_skillme = Opportunity(
            id=uuid4(),
            category_id=cats["internships"].id,
            title="Software Development Internship",
            organization="SkillMe",
            organization_normalized="skillme",
            description=(
                "APPLY ON:- skill-me-intern.in/internships "
                "Stipend is only given to top performers typically 8-9 interns a month"
            ),
            deadline_at=now + timedelta(days=6),
            location="Remote, India",
            country="India",
            geographic_scope="india",
            work_mode="remote",
            application_url=f"https://unstop.com/internships/skillme-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/internships/skillme-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/internships/skillme-{uuid4().hex[:6]}",
            primary_source_id=src_unstop.id,
        )
        # 5. Cross-source duplicate Rubrik UI
        opp_ui_gh = Opportunity(
            id=uuid4(),
            category_id=cats["internships"].id,
            title="Software Engineer (UI) - Winter Intern",
            organization="Rubrik",
            organization_normalized="rubrik",
            description="UI engineering intern in Bangalore",
            eligibility={"branches": ["cse"]},
            location="Bangalore",
            country="India",
            geographic_scope="india",
            application_url=f"https://www.rubrik.com/company/careers/ui-{uuid4().hex[:6]}",
            source_url=f"https://www.rubrik.com/company/careers/ui-{uuid4().hex[:6]}",
            canonical_url=f"https://www.rubrik.com/company/careers/ui-{uuid4().hex[:6]}",
            primary_source_id=src_gh.id,
        )
        opp_ui_unstop = Opportunity(
            id=uuid4(),
            category_id=cats["internships"].id,
            title="Software Engineer (UI) - Winter Internship",
            organization="Rubrik",
            organization_normalized="rubrik",
            description="UI engineering intern in Bengaluru",
            eligibility={"branches": ["cse"]},
            location="Bengaluru",
            country="India",
            geographic_scope="india",
            application_url=f"https://unstop.com/internships/rubrik-ui-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/internships/rubrik-ui-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/internships/rubrik-ui-{uuid4().hex[:6]}",
            primary_source_id=src_unstop.id,
        )

        opps = [opp_rubrik, opp_sample, opp_gsk, opp_skillme, opp_ui_gh, opp_ui_unstop]
        for o in opps:
            o.category = cats[
                "internships"
                if o.category_id == cats["internships"].id
                else ("hackathons" if o.category_id == cats["hackathons"].id else "scholarships")
            ]
        opp_rubrik.primary_source = src_gh
        opp_ui_gh.primary_source = src_gh
        opp_sample.primary_source = src_unstop
        opp_skillme.primary_source = src_unstop
        opp_ui_unstop.primary_source = src_unstop
        opp_gsk.primary_source = src_ffe

        url_checks = {
            opp_gsk.application_url: UrlCheckEvidence(
                url=opp_gsk.application_url,
                checked_at=now,
                http_status=200,
                redirect_destination=None,
                robots_allowed=True,
                blocked=False,
                content_inspected=True,
                page_title="FFE-GSK Scholarship Program",
                cues=["open_cta"],
                evidence_source="Mock SafeFetcher",
            ),
            opp_skillme.application_url: UrlCheckEvidence(
                url=opp_skillme.application_url,
                checked_at=now,
                http_status=200,
                redirect_destination=None,
                robots_allowed=True,
                blocked=False,
                content_inspected=True,
                page_title="Unstop",
                cues=[],
                evidence_source="Mock SafeFetcher",
            ),
        }

        res1 = evaluate_all_opportunities(opps, {}, url_checks, now=now)
        res2 = evaluate_all_opportunities(opps, {}, url_checks, now=now)
        assert [(r.quality_score, r.audit_status, r.recommended_action) for r in res1] == [
            (r.quality_score, r.audit_status, r.recommended_action) for r in res2
        ]

        by_id = {r.opportunity_id: r for r in res1}
        assert by_id[opp_rubrik.id].geographic_accuracy == "needs_correction"
        assert any(
            p["field"] == "geographic_scope" and p["proposed_value"] == "international"
            for p in by_id[opp_rubrik.id].correction_proposals
        )
        assert by_id[opp_sample.id].recommended_action == "reject"
        assert "fee_false_positive_cleared" in by_id[opp_sample.id].evidence
        assert by_id[opp_gsk.id].deadline_quality == "incorrect"
        assert {p["field"] for p in by_id[opp_gsk.id].correction_proposals} >= {
            "deadline_date",
            "eligibility",
        }
        assert by_id[opp_skillme.id].risk_level == "high"
        assert by_id[opp_skillme.id].recommended_action == "keep_pending"
        assert by_id[opp_ui_unstop.id].duplicate_status == "true_duplicate"
        assert by_id[opp_ui_unstop.id].recommended_action == "mark_duplicate"

        # Cleanup transient source objects created only in session before rollback
        db.rollback()


def test_audit_api_rbac_correction_workflow_exports_and_preservation(
    test_settings: Settings,
    audit_env: tuple[TestClient, _StubTokenVerifier, dict[str, list[UUID]]],
) -> None:
    client, _verifier, created = audit_env

    # Unauthenticated & student access strictly rejected
    assert client.get("/v1/admin/audit/opportunities").status_code == 401
    assert (
        client.get(
            "/v1/admin/audit/opportunities",
            headers={"Authorization": "Bearer student-tok"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/admin/audit/export.csv",
            headers={"Authorization": "Bearer student-tok"},
        ).status_code
        == 403
    )

    with session_scope(test_settings) as db:
        cats = {c.slug: c for c in db.scalars(select(Category)).all()}
        student_user = db.scalar(select(User).where(User.firebase_uid == "fb-audit-student"))
        assert student_user is not None

        uid_hex = uuid4().hex[:8]
        opp_main = Opportunity(
            category_id=cats["internships"].id,
            title="Audited SWE Intern",
            organization="Trusted Corp",
            organization_normalized="trusted corp",
            description="Backend engineering intern in Bangalore",
            location="Bangalore",
            country="India",
            geographic_scope="india",
            deadline_at=datetime.now(timezone.utc) + timedelta(days=10),
            application_url=f"https://jobs.lever.co/trusted/{uid_hex}/apply",
            source_url=f"https://jobs.lever.co/trusted/{uid_hex}",
            canonical_url=f"https://jobs.lever.co/trusted/{uid_hex}/apply",
        )
        opp_canon = Opportunity(
            category_id=cats["internships"].id,
            title="Canonical Role",
            organization="Canonical Org",
            organization_normalized="canonical org",
            description="Official role",
            location="Bengaluru",
            country="India",
            geographic_scope="india",
            deadline_at=datetime.now(timezone.utc) + timedelta(days=12),
            application_url=f"https://jobs.lever.co/canonical/{uid_hex}/apply",
            source_url=f"https://jobs.lever.co/canonical/{uid_hex}",
            canonical_url=f"https://jobs.lever.co/canonical/{uid_hex}/apply",
            verification_status="verified",
            published_at=datetime.now(timezone.utc),
        )
        db.add_all([opp_main, opp_canon])
        db.flush()
        created["opp_ids"].extend([opp_main.id, opp_canon.id])

        # Seed a bookmark & application on opp_main to verify preservation
        db.add(SavedOpportunity(user_id=student_user.id, opportunity_id=opp_main.id))
        db.add(
            Application(
                user_id=student_user.id,
                opportunity_id=opp_main.id,
                status="preparing",
            )
        )
        opp_main_id = opp_main.id
        opp_canon_id = opp_canon.id

    # Admin triggers deterministic audit run (offline URL cache mode)
    run_res = client.post(
        "/v1/admin/audit/run",
        json={"check_live_urls": False},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert run_res.status_code == 200
    assert run_res.json()["total_audited"] >= 2

    # List & inspect opp_main audit
    detail_res = client.get(
        f"/v1/admin/audit/opportunities/{opp_main_id}",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["audit_version"] == AUDIT_VERSION
    assert any(
        p["field"] == "location" and p["proposed_value"] == "Bengaluru"
        for p in detail["correction_proposals"]
    )

    # Apply correction proposal explicitly via admin endpoint
    corr_res = client.post(
        f"/v1/admin/audit/opportunities/{opp_main_id}/apply-corrections",
        json={
            "version": detail["opportunity"]["version"],
            "fields": ["location"],
            "approve_after": False,
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert corr_res.status_code == 200
    assert corr_res.json()["opportunity"]["location"] == "Bengaluru"

    # CSV and JSON exports contain no user PII
    csv_res = client.get(
        "/v1/admin/audit/export.csv",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert csv_res.status_code == 200
    parsed_csv = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert any(row["opportunity_id"] == str(opp_main_id) for row in parsed_csv)
    assert "audit-student@college.edu.in" not in csv_res.text
    assert "fb-audit-student" not in csv_res.text

    json_res = client.get(
        "/v1/admin/audit/export.json",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert json_res.status_code == 200
    json_payload = json.loads(json_res.text)
    assert json_payload["total_opportunities"] >= 2
    assert "audit-student@college.edu.in" not in json_res.text

    # Expire opportunity cleanly & verify bookmark + application + audit log preserved
    curr_ver = corr_res.json()["opportunity"]["version"]
    exp_res = client.post(
        f"/v1/admin/opportunities/{opp_main_id}/expire",
        json={"version": curr_ver, "reason": "Confirmed closed on official board"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert exp_res.status_code == 200
    assert exp_res.json()["verification_status"] == "expired"

    with session_scope(test_settings) as db:
        assert (
            db.scalar(
                select(SavedOpportunity).where(SavedOpportunity.opportunity_id == opp_main_id)
            )
            is not None
        )
        assert (
            db.scalar(select(Application).where(Application.opportunity_id == opp_main_id))
            is not None
        )
        assert (
            db.scalar(
                select(AuditLog).where(
                    AuditLog.entity_id == opp_main_id,
                    AuditLog.action == "opportunity.expired",
                )
            )
            is not None
        )
        # Also test mark-duplicate endpoint cleanly on a fresh pending copy
        opp_dup = Opportunity(
            category_id=db.scalar(select(Category.id).where(Category.slug == "internships")),
            title="Duplicate Copy",
            organization="Canonical Org",
            organization_normalized="canonical org",
            description="Duplicate",
            location="Bengaluru",
            country="India",
            geographic_scope="india",
            application_url=f"https://jobs.lever.co/canonical-dup/{uuid4().hex[:6]}/apply",
            source_url=f"https://jobs.lever.co/canonical-dup/{uuid4().hex[:6]}",
            canonical_url=f"https://jobs.lever.co/canonical-dup/{uuid4().hex[:6]}/apply",
        )
        db.add(opp_dup)
        db.flush()
        created["opp_ids"].append(opp_dup.id)
        opp_dup_id = opp_dup.id

    dup_res = client.post(
        f"/v1/admin/opportunities/{opp_dup_id}/mark-duplicate",
        json={
            "version": 1,
            "duplicate_of_opportunity_id": str(opp_canon_id),
            "reason": "Cross-source duplicate",
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["verification_status"] == "rejected"
    assert dup_res.json()["duplicate_of_id"] == str(opp_canon_id)

    # Clean audit rows created for test opp_ids so main DB stays clean
    with session_scope(test_settings) as db:
        db.execute(
            delete(OpportunityAudit).where(OpportunityAudit.opportunity_id.in_(created["opp_ids"]))
        )


def test_phase6_evaluator_37_vs_36_discrepancy_fee_and_non_tech_regressions(
    test_settings: Settings,
) -> None:
    """Verify why CodeSpark hits keep_pending, plus Sherlock'D fee & non-tech fixes."""
    now = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)
    with session_scope(test_settings) as db:
        seed_catalog(db)
        cats = {c.slug: c for c in db.scalars(select(Category)).all()}
        src = OpportunitySource(
            name=f"Unstop Test {uuid4().hex[:6]}",
            base_url=f"https://unstop.com/api/public/test-{uuid4().hex[:6]}",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=now,
            enabled=True,
        )
        db.add(src)
        db.flush()

        # 1. Exact 37-vs-36 discrepancy: CodeSpark has corrections + fee warning
        opp_codespark = Opportunity(
            category_id=cats["hackathons"].id,
            primary_source_id=src.id,
            title=(
                "CodeSpark India 2027 – National-Level Hackathon + 3 LAPTOPS & 3 Lakhs Cash Awards"
            ),
            organization="Kakaraparti Bhavanarayana (KBN) College, Kothapet, Vijayawada",
            organization_normalized="kbn college",
            description=(
                "KBN College presents CodeSpark India 2027. "
                "Registration Fee: ₹600 per team. Compete for 3 Lakhs Cash Awards."
            ),
            eligibility_text="Engineering Students, Arts, Commerce, Sciences & Others",
            eligibility={"branches": ["ai_ml", "data_science"]},
            location=None,
            compensation_text="₹600",
            deadline_at=now + timedelta(days=15),
            application_url=f"https://unstop.com/hackathons/codespark-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/hackathons/codespark-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/hackathons/codespark-{uuid4().hex[:6]}",
        )
        # 2. Sherlock'D fee-before-phrase pattern: 'pay ₹ 400 as a registration fee'
        opp_sherlock = Opportunity(
            category_id=cats["hackathons"].id,
            primary_source_id=src.id,
            title="Sherlock'D : CTF Challenge",
            organization="R.V. College of Engineering (RVCE), Bangalore",
            organization_normalized="rvce",
            description=(
                "Round 2 teams which get qualified will have to pay ₹ 400 as a registration fee."
            ),
            eligibility_text="All",
            eligibility={},
            location="Bengaluru, Karnataka, India",
            country="India",
            geographic_scope="india",
            compensation_text="₹ 400",
            deadline_at=now + timedelta(days=20),
            application_url=f"https://unstop.com/hackathons/sherlock-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/hackathons/sherlock-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/hackathons/sherlock-{uuid4().hex[:6]}",
        )
        # 3. Non-technical 'Marketing Internship' suffix check
        opp_mktg = Opportunity(
            category_id=cats["internships"].id,
            primary_source_id=src.id,
            title="Marketing Internship",
            organization="Test Marketing Co",
            organization_normalized="test marketing co",
            description="Support campaign marketing outreach for college students.",
            eligibility_text="Undergraduate",
            eligibility={"degrees": ["btech"]},
            location="Bengaluru, Karnataka, India",
            country="India",
            geographic_scope="india",
            deadline_at=now + timedelta(days=10),
            application_url=f"https://unstop.com/internships/mktg-{uuid4().hex[:6]}",
            source_url=f"https://unstop.com/internships/mktg-{uuid4().hex[:6]}",
            canonical_url=f"https://unstop.com/internships/mktg-{uuid4().hex[:6]}",
        )
        db.add_all([opp_codespark, opp_sherlock, opp_mktg])
        db.flush()

        checks = {
            url: UrlCheckEvidence(
                url=url,
                checked_at=now,
                http_status=200,
                redirect_destination=None,
                robots_allowed=True,
                blocked=False,
                content_inspected=True,
                page_title="Unstop Event",
                cues=["open_cta"],
                evidence_source="mock",
            )
            for url in (
                opp_codespark.application_url,
                opp_sherlock.application_url,
                opp_mktg.application_url,
            )
        }
        evaluated = evaluate_all_opportunities(
            [opp_codespark, opp_sherlock, opp_mktg], {}, checks, now=now
        )
        by_id = {e.opportunity_id: e for e in evaluated}

        cs = by_id[opp_codespark.id]
        assert cs.audit_status == "needs_corrections"
        assert cs.recommended_action == "keep_pending"
        assert cs.risk_level == "medium"
        assert "disclosed_registration_fee" in cs.risk_indicators
        assert len(cs.correction_proposals) == 3
        assert any("risk / review flags" in w.lower() for w in cs.warnings)

        sh = by_id[opp_sherlock.id]
        assert "disclosed_registration_fee" in sh.risk_indicators
        assert any(
            p["field"] == "compensation_text" and p["proposed_value"] is None
            for p in sh.correction_proposals
        )

        mk = by_id[opp_mktg.id]
        assert mk.category_assessment == "non_technical"
        assert mk.audit_status == "needs_review"
        assert mk.recommended_action == "keep_pending"

        db.rollback()


def test_phase6_publication_safeguards_correction_decisions_concurrency_and_visibility(
    test_settings: Settings,
    audit_env: tuple[TestClient, _StubTokenVerifier, dict[str, list[UUID]]],
) -> None:
    """Cover P6 publication guardrails, correction decisions, concurrency, and visibility."""
    from app.modules.matching.engine import (
        OpportunityMatchTarget,
        StudentMatchProfile,
        evaluate_match,
    )
    from app.modules.opportunities.models import OpportunityVerification

    client, _verifier, created = audit_env
    future_dl = datetime.now(timezone.utc) + timedelta(days=12)

    with session_scope(test_settings) as db:
        cats = {c.slug: c for c in db.scalars(select(Category)).all()}
        src_unstop = OpportunitySource(
            name=f"SafeTest Unstop {uuid4().hex[:6]}",
            base_url=f"https://unstop.com/api/public/safetest/{uuid4().hex[:6]}",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=datetime.now(timezone.utc),
            enabled=True,
        )
        src_gh = OpportunitySource(
            name=f"SafeTest Greenhouse {uuid4().hex[:6]}",
            base_url=f"https://boards-api.greenhouse.io/v1/boards/{uuid4().hex[:6]}/jobs",
            source_type="api",
            connector_key="json_api_generic",
            terms_reviewed_at=datetime.now(timezone.utc),
            enabled=True,
        )
        db.add_all([src_unstop, src_gh])
        db.flush()
        created["source_ids"].extend([src_unstop.id, src_gh.id])

        def _make_opp(
            *,
            title: str,
            org: str = "Safe Org",
            cat_slug: str = "internships",
            source_id: UUID | None = None,
            location: str | None = "Bengaluru",
            country: str | None = "India",
            geo: str | None = "india",
            desc: str = "Detailed student role description",
            elig: dict[str, object] | None = None,
            elig_text: str | None = "All college students",
            deadline: datetime | None = future_dl,
        ) -> Opportunity:
            slug = uuid4().hex[:8]
            opp = Opportunity(
                category_id=cats[cat_slug].id,
                primary_source_id=source_id or src_unstop.id,
                title=title,
                organization=org,
                organization_normalized=org.lower(),
                description=desc,
                eligibility=elig if elig is not None else {},
                eligibility_text=elig_text,
                location=location,
                country=country,
                geographic_scope=geo,
                deadline_at=deadline,
                application_url=f"https://unstop.com/opp/{slug}",
                source_url=f"https://unstop.com/opp/{slug}",
                canonical_url=f"https://unstop.com/opp/{slug}",
            )
            db.add(opp)
            db.flush()
            created["opp_ids"].append(opp.id)
            return opp

        # A: High-risk SkillMe listing -> must block approval even after apply-corrections attempt
        opp_high_risk = _make_opp(
            title="Software Development Internship",
            org="SkillMe",
            desc="Top performers only receive stipend. Apply at skill-me-intern.in.",
        )
        # B: Sample test listing -> must block approval
        opp_sample = _make_opp(
            title="Digital Safety Hackathon 2026 (Sample Listing)",
            cat_slug="hackathons",
        )
        # C: Confirm duplicate candidate (Unstop vs Greenhouse canonical) -> block dup approval
        opp_canon = _make_opp(
            title="Software Engineer (UI) - Winter Intern",
            org="Rubrik",
            source_id=src_gh.id,
            location="Bengaluru",
            deadline=None,
            elig_text=None,
            elig={},
        )
        opp_canon.application_url = f"https://www.rubrik.com/careers/{uuid4().hex[:8]}"
        opp_canon.source_url = (
            f"https://boards-api.greenhouse.io/v1/boards/rubrik/jobs/{uuid4().hex[:6]}"
        )
        opp_canon.canonical_url = opp_canon.application_url

        opp_dup = _make_opp(
            title="Software Engineer (UI) - Winter Internship",
            org="Rubrik",
            source_id=src_unstop.id,
        )
        # D: Clean listing with proposals for testing accept/edit/reject decisions + concurrency
        opp_fixable = _make_opp(
            title="Backend Engineering Intern",
            org="Trusted Indian Co",
            location="Bangalore",
            deadline=None,
            elig_text=None,
            elig={},
        )
        # E: Pending listing never published + Rejected listing never visible
        opp_pending = _make_opp(title="Strictly Pending Role")
        opp_rejected = _make_opp(title="Strictly Rejected Role")
        db.flush()

        high_risk_id = opp_high_risk.id
        sample_id = opp_sample.id
        canon_id = opp_canon.id
        dup_id = opp_dup.id
        fixable_id = opp_fixable.id
        pending_id = opp_pending.id
        rejected_id = opp_rejected.id

    # Run deterministic audit cleanly
    assert (
        client.post(
            "/v1/admin/audit/run",
            json={"check_live_urls": False},
            headers={"Authorization": "Bearer admin-tok"},
        ).status_code
        == 200
    )

    # Reject opp_rejected explicitly
    rej_res = client.post(
        f"/v1/admin/opportunities/{rejected_id}/reject",
        json={"version": 1, "reason": "Rejected in phase 6 test"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert rej_res.status_code == 200

    # Student token blocked from admin endpoints (403)
    assert (
        client.post(
            f"/v1/admin/opportunities/{fixable_id}/approve",
            json={"version": 1},
            headers={"Authorization": "Bearer student-tok"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/admin/audit/opportunities/{fixable_id}/apply-corrections",
            json={"version": 1, "fields": ["location"]},
            headers={"Authorization": "Bearer student-tok"},
        ).status_code
        == 403
    )

    # Safeguard 1-3: High-risk, sample placeholder, and duplicate candidate are all blocked (422)
    for blocked_id in (high_risk_id, sample_id, dup_id):
        res = client.post(
            f"/v1/admin/opportunities/{blocked_id}/approve",
            json={"version": 1, "note": "Attempt unsafe approval"},
            headers={"Authorization": "Bearer admin-tok"},
        )
        assert res.status_code == 422, f"Expected 422 for {blocked_id}, got {res.status_code}"
        assert res.json()["error"]["code"] == "publication_safeguard_blocked"

    # Non-blocking honesty: opp_canon lacks deadline & eligibility, allowed once confirmed
    canon_detail = client.get(
        f"/v1/admin/audit/opportunities/{canon_id}",
        headers={"Authorization": "Bearer admin-tok"},
    ).json()
    assert canon_detail["publication_blockers"] == []
    assert any("Deadline is not announced" in w for w in canon_detail["publication_warnings"])
    assert any(
        "Eligibility information is unavailable" in w for w in canon_detail["publication_warnings"]
    )

    canon_approve = client.post(
        f"/v1/admin/opportunities/{canon_id}/approve",
        json={"version": canon_detail["opportunity"]["version"], "note": "Verified manually"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert canon_approve.status_code == 200
    assert canon_approve.json()["deadline_at"] is None  # Missing deadline remains missing

    # Repeated/concurrent approval attempts on opp_canon fail cleanly with 409 Conflict
    stale_ver_approve = client.post(
        f"/v1/admin/opportunities/{canon_id}/approve",
        json={"version": canon_detail["opportunity"]["version"], "note": "Stale retry"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert stale_ver_approve.status_code == 409

    same_ver_repeat = client.post(
        f"/v1/admin/opportunities/{canon_id}/approve",
        json={"version": canon_approve.json()["version"], "note": "Double approve"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert same_ver_repeat.status_code == 409

    # Individual correction decisions: test 'edit' value AND 'reject' persistence cleanly
    fix_detail = client.get(
        f"/v1/admin/audit/opportunities/{fixable_id}",
        headers={"Authorization": "Bearer admin-tok"},
    ).json()
    assert any(p["field"] == "location" for p in fix_detail["correction_proposals"])

    edit_corr = client.post(
        f"/v1/admin/audit/opportunities/{fixable_id}/apply-corrections",
        json={
            "version": fix_detail["opportunity"]["version"],
            "decisions": [
                {
                    "field": "location",
                    "decision": "edit",
                    "edited_value": "Bengaluru, Karnataka, India",
                }
            ],
            "approve_after": False,
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert edit_corr.status_code == 200
    edit_body = edit_corr.json()
    assert edit_body["opportunity"]["location"] == "Bengaluru, Karnataka, India"
    assert edit_body["opportunity"]["title"] == "Backend Engineering Intern"  # Unrelated untouched
    assert edit_body["opportunity"]["verification_status"] == "pending_verification"

    # Reject a proposal (reset location back to Bangalore via PATCH, then reject proposal)
    patch_res = client.patch(
        f"/v1/admin/opportunities/{fixable_id}",
        json={"version": edit_body["opportunity"]["version"], "location": "Bangalore"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert patch_res.status_code == 200
    rej_prop_res = client.post(
        f"/v1/admin/audit/opportunities/{fixable_id}/apply-corrections",
        json={
            "version": patch_res.json()["version"],
            "decisions": [
                {
                    "field": "location",
                    "decision": "reject",
                    "reason": "Keep original source city text",
                }
            ],
            "approve_after": False,
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert rej_prop_res.status_code == 200
    assert rej_prop_res.json()["opportunity"]["location"] == "Bangalore"
    assert rej_prop_res.json()["correction_proposals"] == []
    assert "location" in (rej_prop_res.json()["evidence"].get("dismissed_corrections") or [])

    # Audit summary & queue filters separate publication state vs audit status cleanly
    list_res = client.get(
        "/v1/admin/audit/opportunities?missing_deadline=true&missing_eligibility=true",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert list_res.status_code == 200
    summary = list_res.json()["summary"]
    assert summary["published_count"] >= 1
    assert summary["pending_verification_count"] >= 1
    filtered_ids = {row["opportunity_id"] for row in list_res.json()["items"]}
    assert str(canon_id) in filtered_ids
    assert str(pending_id) not in filtered_ids

    # Student visibility check: ONLY canon_id appears; pending & rejected stay hidden
    public_feed = client.get("/v1/opportunities").json()
    public_ids = {item["id"] for item in public_feed["items"]}
    assert str(canon_id) in public_ids
    assert str(pending_id) not in public_ids
    assert str(rejected_id) not in public_ids
    assert str(high_risk_id) not in public_ids
    assert client.get(f"/v1/opportunities/{pending_id}").status_code == 404
    assert client.get(f"/v1/opportunities/{rejected_id}").status_code == 404

    # Unknown eligibility never becomes eligible even for complete student profile
    match_res = client.get(
        f"/v1/me/matches/{canon_id}",
        headers={"Authorization": "Bearer student-tok"},
    )
    assert match_res.status_code == 200
    assert match_res.json()["eligibility_status"] == "unknown"

    pure_match = evaluate_match(
        StudentMatchProfile(
            user_id=uuid4(),
            college="NIT Trichy",
            degree="btech",
            branch="cse",
            current_year=3,
            graduation_year=2027,
            interests=(),
            preferred_category_ids=(),
            preferred_locations=("Bengaluru",),
            work_mode_pref="remote",
            skill_ids=frozenset(),
            profile_version=1,
        ),
        OpportunityMatchTarget(
            opportunity_id=canon_id,
            category_id=uuid4(),
            category_name="Internships",
            title="Role",
            summary=None,
            description=None,
            eligibility_text=None,
            eligibility={},
            deadline_at=None,
            location="Bengaluru",
            work_mode=None,
            compensation_text=None,
            published_at=datetime.now(timezone.utc),
            skills=(),
            opportunity_version=1,
        ),
        now=datetime.now(timezone.utc),
    )
    assert pure_match.eligibility_status == "unknown"

    # Immutable audit log & verification entries exist for corrections review & moderation
    with session_scope(test_settings) as db:
        corr_logs = db.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == fixable_id,
                AuditLog.action == "opportunity.corrections_reviewed",
            )
        ).all()
        assert len(corr_logs) >= 2
        assert (
            db.scalar(
                select(OpportunityVerification).where(
                    OpportunityVerification.opportunity_id == canon_id,
                    OpportunityVerification.action == "approved",
                )
            )
            is not None
        )
        db.execute(
            delete(OpportunityAudit).where(OpportunityAudit.opportunity_id.in_(created["opp_ids"]))
        )


def test_phase9_auto_audit_on_ingestion_creation_expiry_idempotency_and_preservation(
    test_settings: Settings,
    audit_env: tuple[TestClient, _StubTokenVerifier, dict[str, list[UUID]]],
) -> None:
    """Verify ingestion/creation create audits atomically and recomputation preserves state."""
    from app.ingestion.pipeline import run_source_ingestion

    client, _verifier, created = audit_env
    future_iso = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    slug = uuid4().hex[:8]
    feed_url = f"https://unstop.com/api/public/p9-test/{slug}"

    # 1. Ingestion run automatically creates OpportunityAudit inside same transaction
    with session_scope(test_settings) as db:
        src = OpportunitySource(
            name=f"P9 AutoAudit Source {slug}",
            base_url=feed_url,
            source_type="api",
            connector_key="json_api_generic",
            config={
                "items_path": "items",
                "default_category": "internships",
                "fields": {
                    "external_id": "id",
                    "title": "title",
                    "organization": "org",
                    "description": "description",
                    "application_url": "apply_url",
                    "source_url": "source_url",
                    "deadline": "deadline",
                    "location": "location",
                },
            },
            terms_reviewed_at=datetime.now(timezone.utc),
            enabled=True,
        )
        db.add(src)
        db.flush()
        created["source_ids"].append(src.id)
        src_id = src.id

    payload_1 = json.dumps(
        {
            "items": [
                {
                    "id": f"p9-ext-{slug}",
                    "title": "P9 Software Engineering Internship",
                    "org": "Acme Tech India",
                    "description": "Summer internship for B.Tech CSE/IT students in Bengaluru.",
                    "apply_url": f"https://unstop.com/internships/p9-test-{slug}",
                    "source_url": f"https://unstop.com/internships/p9-test-{slug}",
                    "deadline": future_iso,
                    "location": "Bengaluru, India",
                }
            ]
        }
    )

    def _transport_first(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n", request=request)
        return httpx.Response(
            200,
            text=payload_1,
            headers={"content-type": "application/json"},
            request=request,
        )

    fetcher_1 = SafeFetcher(
        transport=httpx.MockTransport(_transport_first),
        resolver=lambda _h, _p: ["93.184.216.34"],
        max_retries=0,
    )
    with session_scope(test_settings) as db:
        summary = run_source_ingestion(
            db, source_id=src_id, fetcher=fetcher_1, settings=test_settings
        )
        assert summary.run.items_new == 1

    with session_scope(test_settings) as db:
        ingested_opp = db.scalar(select(Opportunity).where(Opportunity.primary_source_id == src_id))
        assert ingested_opp is not None
        ingested_id = ingested_opp.id
        created["opp_ids"].append(ingested_id)
        assert ingested_opp.verification_status == "pending_verification"

        audit_row = db.scalar(
            select(OpportunityAudit).where(OpportunityAudit.opportunity_id == ingested_id)
        )
        assert audit_row is not None

        # Simulate concurrent IntegrityError insert race safely via _persist_evaluated_audit_row
        ev_mock = evaluate_all_opportunities(
            [ingested_opp],
            {},
            {},
            now=datetime.now(timezone.utc),
        )[0]
        raced_row = audit_service._persist_evaluated_audit_row(
            db,
            existing_row=None,
            ev_item=ev_mock,
            now=datetime.now(timezone.utc),
        )
        assert raced_row.id == audit_row.id

    # 2. Removing upstream item marks expired and syncs audit row to expired_or_closed
    payload_2 = json.dumps(
        {
            "items": [
                {
                    "id": f"p9-ext-replacement-{slug}",
                    "title": "P9 Replacement Engineering Internship",
                    "org": "Acme Tech India",
                    "description": "Replacement internship for B.Tech students.",
                    "apply_url": f"https://unstop.com/internships/p9-rep-{slug}",
                    "source_url": f"https://unstop.com/internships/p9-rep-{slug}",
                    "deadline": future_iso,
                    "location": "Bengaluru, India",
                }
            ]
        }
    )

    def _transport_second(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n", request=request)
        return httpx.Response(
            200,
            text=payload_2,
            headers={"content-type": "application/json"},
            request=request,
        )

    fetcher_2 = SafeFetcher(
        transport=httpx.MockTransport(_transport_second),
        resolver=lambda _h, _p: ["93.184.216.34"],
        max_retries=0,
    )
    with session_scope(test_settings) as db:
        run_source_ingestion(db, source_id=src_id, fetcher=fetcher_2, settings=test_settings)
        rep_opp = db.scalar(
            select(Opportunity).where(
                Opportunity.primary_source_id == src_id,
                Opportunity.id != ingested_id,
            )
        )
        assert rep_opp is not None
        created["opp_ids"].append(rep_opp.id)

        expired_opp = db.get(Opportunity, ingested_id)
        expired_audit = db.scalar(
            select(OpportunityAudit).where(OpportunityAudit.opportunity_id == ingested_id)
        )
        assert expired_opp is not None and expired_opp.verification_status == "expired"
        assert expired_audit is not None
        assert expired_audit.audit_status == "expired_or_closed"
        assert expired_audit.recommended_action == "mark_expired"
        assert expired_audit.link_status == "broken"

    # 3. Manual admin create_opportunity immediately creates an OpportunityAudit row
    with session_scope(test_settings) as db:
        intern_cat_id = db.scalar(select(Category.id).where(Category.slug == "internships"))
        assert intern_cat_id is not None

    create_res = client.post(
        "/v1/admin/opportunities",
        json={
            "category_id": str(intern_cat_id),
            "title": "P9 Manual Created Role",
            "organization": "Manual Org",
            "description": "Participants must pay a registration fee of ₹ 400. Valid manual role.",
            "location": "Bengaluru",
            "compensation_text": "₹ 400",
            "deadline_at": future_iso,
            "application_url": f"https://unstop.com/internships/p9-manual-{slug}",
            "source_url": f"https://unstop.com/internships/p9-manual-{slug}",
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert create_res.status_code == 201
    manual_id = UUID(create_res.json()["id"])
    created["opp_ids"].append(manual_id)

    audit_detail_res = client.get(
        f"/v1/admin/audit/opportunities/{manual_id}",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert audit_detail_res.status_code == 200
    assert any(
        p["field"] == "compensation_text" for p in audit_detail_res.json()["correction_proposals"]
    )

    # Dismiss 'compensation_text' proposal and run audit recomputation TWICE -> idempotent
    dismiss_res = client.post(
        f"/v1/admin/audit/opportunities/{manual_id}/apply-corrections",
        json={
            "version": create_res.json()["version"],
            "decisions": [
                {
                    "field": "compensation_text",
                    "decision": "reject",
                    "reason": "Keep disclosed text",
                }
            ],
            "approve_after": False,
        },
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert dismiss_res.status_code == 200
    assert "compensation_text" in (
        dismiss_res.json()["evidence"].get("dismissed_corrections") or []
    )

    recompute_1 = client.post(
        "/v1/admin/audit/run",
        json={"check_live_urls": False},
        headers={"Authorization": "Bearer admin-tok"},
    )
    recompute_2 = client.post(
        "/v1/admin/audit/run",
        json={"check_live_urls": False},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert recompute_1.status_code == 200 and recompute_2.status_code == 200
    assert recompute_1.json()["total_audited"] == recompute_2.json()["total_audited"]

    after_recompute = client.get(
        f"/v1/admin/audit/opportunities/{manual_id}",
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert after_recompute.status_code == 200
    assert not any(
        p["field"] == "compensation_text" for p in after_recompute.json()["correction_proposals"]
    )
    assert "compensation_text" in (
        after_recompute.json()["evidence"].get("dismissed_corrections") or []
    )

    # Student cannot access audit endpoints or pending listings
    assert (
        client.get(
            f"/v1/admin/audit/opportunities/{manual_id}",
            headers={"Authorization": "Bearer student-tok"},
        ).status_code
        == 403
    )
    assert client.get(f"/v1/opportunities/{manual_id}").status_code == 404

    # Manual rejection stays preserved across audit recomputation
    rej_res = client.post(
        f"/v1/admin/opportunities/{manual_id}/reject",
        json={"version": after_recompute.json()["opportunity"]["version"], "reason": "Not needed"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert rej_res.status_code == 200
    assert (
        client.post(
            "/v1/admin/audit/run",
            json={"check_live_urls": False},
            headers={"Authorization": "Bearer admin-tok"},
        ).status_code
        == 200
    )
    rejected_audit = client.get(
        f"/v1/admin/audit/opportunities/{manual_id}",
        headers={"Authorization": "Bearer admin-tok"},
    ).json()
    assert rejected_audit["audit_status"] == "reject_recommended"
    assert rejected_audit["recommended_action"] == "reject"

    with session_scope(test_settings) as db:
        db.execute(
            delete(OpportunityAudit).where(OpportunityAudit.opportunity_id.in_(created["opp_ids"]))
        )


def test_phase9_publication_safeguards_complete_blocker_matrix(
    test_settings: Settings,
    audit_env: tuple[TestClient, _StubTokenVerifier, dict[str, list[UUID]]],
) -> None:
    """Verify evaluate_publication_blockers and backend /approve block every unsafe state."""
    from app.modules.opportunities.safeguards import (
        evaluate_publication_blockers,
        evaluate_publication_warnings,
    )

    client, _verifier, created = audit_env
    now = datetime.now(timezone.utc)
    future_dt = now + timedelta(days=10)
    past_dt = now - timedelta(days=2)

    with session_scope(test_settings) as db:
        cat_id = db.scalar(select(Category.id).where(Category.slug == "internships"))
        assert cat_id is not None

        def _spawn_opp(**overrides: object) -> Opportunity:
            slug = uuid4().hex[:8]
            opp = Opportunity(
                category_id=cat_id,
                title=str(overrides.get("title", f"P9 Blocker Test {slug}")),
                organization=str(overrides.get("organization", "Safe Blocker Org")),
                organization_normalized="safe blocker org",
                description="Valid description",
                eligibility=dict(overrides.get("eligibility", {})),  # type: ignore[arg-type]
                eligibility_text=overrides.get("eligibility_text"),  # type: ignore[arg-type]
                opens_at=overrides.get("opens_at"),  # type: ignore[arg-type]
                deadline_at=overrides.get("deadline_at", future_dt),  # type: ignore[arg-type]
                application_url=str(
                    overrides.get("application_url", f"https://example.org/p9-{slug}")
                ),
                source_url=f"https://example.org/p9-src-{slug}",
                canonical_url=f"https://example.org/p9-{slug}",
                link_status=str(overrides.get("link_status", "unchecked")),
                verification_status="pending_verification",
                version=1,
            )
            db.add(opp)
            db.flush()
            created["opp_ids"].append(opp.id)
            return opp

        def _attach_audit(opp: Opportunity, **overrides: object) -> OpportunityAudit:
            audit = OpportunityAudit(
                opportunity_id=opp.id,
                audit_status=str(overrides.get("audit_status", "ready_for_approval")),
                source_trust="medium",
                source_classification="established_aggregator",
                source_trust_reason="Test",
                opportunity_status=str(overrides.get("opportunity_status", "open")),
                link_status=str(overrides.get("link_status", "verified_platform")),
                category_assessment=str(overrides.get("category_assessment", "accurate")),
                audience_relevance="all_students",
                geographic_accuracy="accurate",
                eligibility_quality="not_available",
                deadline_quality=str(overrides.get("deadline_quality", "verified_exact")),
                duplicate_status=str(overrides.get("duplicate_status", "unique")),
                risk_level=str(overrides.get("risk_level", "low")),
                risk_indicators=[],
                quality_score=80,
                score_band="admin_review_recommended",
                score_breakdown={},
                recommended_action="approve",
                evidence={},
                warnings=[],
                correction_proposals=[],
            )
            db.add(audit)
            db.flush()
            return audit

        # Pure blocker coverage checks
        opp_blank_title = _spawn_opp(title="   ")
        assert evaluate_publication_blockers(opp_blank_title, None, now=now)

        opp_blank_org = _spawn_opp(organization="   ")
        assert evaluate_publication_blockers(opp_blank_org, None, now=now)

        opp_bad_url = Opportunity(
            category_id=cat_id,
            title="Bad URL Role",
            organization="Safe Blocker Org",
            organization_normalized="safe blocker org",
            application_url="ftp://invalid.example.org/job",
            source_url="https://example.org/p9-src-badurl",
            canonical_url="https://example.org/p9-badurl",
            deadline_at=future_dt,
            verification_status="pending_verification",
            version=1,
        )
        assert evaluate_publication_blockers(opp_bad_url, None, now=now)
        assert (
            client.post(
                "/v1/admin/opportunities",
                json={
                    "category_id": str(cat_id),
                    "title": "Bad URL API",
                    "organization": "Safe Blocker Org",
                    "application_url": "ftp://invalid.example.org/job",
                },
                headers={"Authorization": "Bearer admin-tok"},
            ).status_code
            == 422
        )

        opp_past_dl = _spawn_opp(deadline_at=past_dt)
        opp_contradict_sched = Opportunity(
            category_id=cat_id,
            title="Contradict Schedule",
            organization="Safe Blocker Org",
            organization_normalized="safe blocker org",
            opens_at=future_dt + timedelta(days=5),
            deadline_at=future_dt,
            application_url="https://example.org/p9-contradict",
            source_url="https://example.org/p9-src-contradict",
            canonical_url="https://example.org/p9-contradict",
            verification_status="pending_verification",
            version=1,
        )
        assert evaluate_publication_blockers(opp_contradict_sched, None, now=now)
        assert (
            client.post(
                "/v1/admin/opportunities",
                json={
                    "category_id": str(cat_id),
                    "title": "Contradict Schedule API",
                    "organization": "Safe Blocker Org",
                    "opens_at": (future_dt + timedelta(days=5)).isoformat(),
                    "deadline_at": future_dt.isoformat(),
                    "application_url": "https://example.org/p9-contradict-api",
                },
                headers={"Authorization": "Bearer admin-tok"},
            ).status_code
            == 422
        )

        opp_dup_cand = _spawn_opp()
        _attach_audit(
            opp_dup_cand, audit_status="duplicate_candidate", duplicate_status="true_duplicate"
        )

        opp_generic_redir = _spawn_opp()
        _attach_audit(opp_generic_redir, opportunity_status="potentially_withdrawn")

        opp_cat_mismatch = _spawn_opp()
        _attach_audit(opp_cat_mismatch, category_assessment="mismatch")

        opp_bad_deadline = _spawn_opp()
        _attach_audit(opp_bad_deadline, deadline_quality="incorrect")

        opp_high_risk = _spawn_opp()
        _attach_audit(opp_high_risk, risk_level="high", audit_status="hold")

        opp_reject_rec = _spawn_opp()
        _attach_audit(opp_reject_rec, audit_status="reject_recommended")

        opp_unknown_elig = _spawn_opp(eligibility={}, eligibility_text=None)
        unknown_audit = _attach_audit(opp_unknown_elig)
        assert evaluate_publication_blockers(opp_unknown_elig, unknown_audit, now=now) == []
        assert any(
            "Eligibility information is unavailable" in w
            for w in evaluate_publication_warnings(opp_unknown_elig, unknown_audit)
        )

        blocker_ids = [
            opp_past_dl.id,
            opp_dup_cand.id,
            opp_generic_redir.id,
            opp_cat_mismatch.id,
            opp_bad_deadline.id,
            opp_high_risk.id,
            opp_reject_rec.id,
        ]
        unknown_id = opp_unknown_elig.id

    # Verify HTTP API enforces blockers server-side (HTTP 422) and allows unknown eligibility
    for oid in blocker_ids:
        res = client.post(
            f"/v1/admin/opportunities/{oid}/approve",
            json={"version": 1, "note": "Should be blocked"},
            headers={"Authorization": "Bearer admin-tok"},
        )
        assert res.status_code == 422, f"Expected 422 for blocked opp {oid}, got {res.status_code}"

    ok_res = client.post(
        f"/v1/admin/opportunities/{unknown_id}/approve",
        json={"version": 1, "note": "Approved with unknown eligibility notice"},
        headers={"Authorization": "Bearer admin-tok"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["verification_status"] == "verified"

    with session_scope(test_settings) as db:
        db.execute(
            delete(OpportunityAudit).where(OpportunityAudit.opportunity_id.in_(created["opp_ids"]))
        )
