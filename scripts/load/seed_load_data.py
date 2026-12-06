"""Seed and clean up controlled synthetic benchmark data for k6 load testing.

Usage:
    backend/.venv/Scripts/python.exe scripts/load/seed_load_data.py
    backend/.venv/Scripts/python.exe scripts/load/seed_load_data.py --cleanup
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex",
)
os.environ.setdefault("DATABASE_DIRECT_URL", os.environ["DATABASE_URL"])
os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")

from sqlalchemy import delete, select  # noqa: E402

import app.main  # noqa: F401  - ensure all ORM models are registered
from app.core.config import get_settings  # noqa: E402
from app.core.db import session_scope  # noqa: E402
from app.db.seed import seed_catalog  # noqa: E402
from app.modules.admin.models import AuditLog  # noqa: E402
from app.modules.applications.models import Application  # noqa: E402
from app.modules.catalog.models import Category, Skill  # noqa: E402
from app.modules.opportunities import service as opp_service  # noqa: E402
from app.modules.opportunities.models import Opportunity  # noqa: E402
from app.modules.opportunities.schemas import (  # noqa: E402
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunitySkillInput,
)
from app.modules.users.models import User  # noqa: E402
from app.modules.users.repository import set_role  # noqa: E402

CONTEXT_FILE = Path(__file__).resolve().parent / ".tmp-load-context.json"


def _http_json(url: str, *, method: str = "GET", body: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def _emulator_create_user(emulator_host: str, *, email: str, password: str, name: str) -> tuple[str, str]:
    resp = _http_json(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key",
        method="POST",
        body={
            "email": email,
            "password": password,
            "displayName": name,
            "returnSecureToken": True,
        },
    )
    return str(resp["idToken"]), str(resp["localId"])


def _emulator_delete_user(emulator_host: str, *, email: str, password: str) -> None:
    try:
        sign_in = _http_json(
            f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-api-key",
            method="POST",
            body={"email": email, "password": password, "returnSecureToken": True},
        )
        _http_json(
            f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:delete?key=demo-api-key",
            method="POST",
            body={"idToken": sign_in["idToken"]},
        )
    except Exception:
        pass


def seed(*, num_opps: int = 100, num_students: int = 25) -> None:
    settings = get_settings()
    emulator_host = settings.firebase_auth_emulator_host or "127.0.0.1:9099"
    api_base_url = os.environ.get("LOAD_API_BASE_URL", "http://127.0.0.1:8000")
    tag = uuid4().hex[:8]
    password = "LoadTestPassword123!"

    with session_scope(settings) as session:
        seed_catalog(session)

    created_users: list[dict[str, str]] = []
    created_opp_ids: list[str] = []

    # Create and sync admin account
    admin_email = f"load-admin-{tag}@example.edu.in"
    admin_token, admin_uid = _emulator_create_user(
        emulator_host, email=admin_email, password=password, name="Load Test Admin"
    )
    admin_sync = _http_json(f"{api_base_url}/v1/auth/sync", method="POST", token=admin_token)
    admin_user_id = str(admin_sync["id"])
    created_users.append({"id": admin_user_id, "email": admin_email, "uid": admin_uid})

    with session_scope(settings) as session:
        admin_row = session.get(User, UUID(admin_user_id))
        assert admin_row is not None
        set_role(session, user=admin_row, role="admin")
        cats = list(session.scalars(select(Category)).all())
        skills = list(session.scalars(select(Skill)).all())
        assert cats, "Categories must be seeded"
        assert skills, "Skills must be seeded"

        # Seed synthetic verified opportunities
        work_modes = ["remote", "hybrid", "onsite"]
        for i in range(num_opps):
            cat = cats[i % len(cats)]
            skill = skills[i % len(skills)]
            opp, _ = opp_service.create_opportunity_by_admin(
                session,
                admin_user_id=UUID(admin_user_id),
                payload=OpportunityCreateIn(
                    title=f"LoadTestOpp {tag} #{i + 1:03d} Software Role",
                    organization=f"Benchmark Labs {(i % 10) + 1}",
                    category_id=cat.id,
                    work_mode=work_modes[i % len(work_modes)],
                    location="Bengaluru" if i % 2 == 0 else "Hyderabad",
                    description="Synthetic opportunity created for k6 load testing.",
                    application_url=f"https://example.org/load/{tag}/{i}",
                    source_url=f"https://example.org/load-src/{tag}/{i}",
                    deadline_at=datetime.now(timezone.utc) + timedelta(days=5 + (i % 45)),
                    skills=[OpportunitySkillInput(skill_id=skill.id, is_required=True)],
                ),
            )
            opp_service.approve_opportunity_by_admin(
                session,
                opportunity_id=opp.id,
                admin_user_id=UUID(admin_user_id),
                payload=OpportunityApproveIn(version=opp.version, note="k6 synthetic seed"),
            )
            created_opp_ids.append(str(opp.id))

        first_cat_id = cats[0].id
        first_skill_id = skills[0].id

    # Create and onboard 25 disposable student VUs with saved & tracked items
    student_tokens: list[str] = []
    for i in range(num_students):
        stu_email = f"load-stu-{i + 1:02d}-{tag}@example.edu.in"
        stu_token, stu_uid = _emulator_create_user(
            emulator_host, email=stu_email, password=password, name=f"Load Student {i + 1}"
        )
        stu_sync = _http_json(f"{api_base_url}/v1/auth/sync", method="POST", token=stu_token)
        stu_id = str(stu_sync["id"])
        created_users.append({"id": stu_id, "email": stu_email, "uid": stu_uid})
        student_tokens.append(stu_token)

        _http_json(
            f"{api_base_url}/v1/me/profile",
            method="PATCH",
            token=stu_token,
            body={
                "full_name": f"Load Student {i + 1}",
                "college": "NIT Trichy",
                "degree": "btech",
                "branch": "cse",
                "current_year": 3,
                "graduation_year": 2027,
                "preferred_category_ids": [str(first_cat_id)],
                "work_mode_pref": "remote",
            },
        )
        _http_json(
            f"{api_base_url}/v1/me/skills",
            method="PUT",
            token=stu_token,
            body={"skill_ids": [str(first_skill_id)]},
        )
        sample_opp_id = created_opp_ids[i % len(created_opp_ids)]
        _http_json(
            f"{api_base_url}/v1/me/saved-opportunities/{sample_opp_id}",
            method="POST",
            token=stu_token,
        )
        _http_json(
            f"{api_base_url}/v1/me/applications",
            method="POST",
            token=stu_token,
            body={
                "opportunity_id": sample_opp_id,
                "status": "applied",
                "notes": "Seeded for load test",
            },
        )

    context = {
        "api_base_url": api_base_url,
        "emulator_host": emulator_host,
        "password": password,
        "tag": tag,
        "admin_token": admin_token,
        "student_tokens": student_tokens,
        "opportunity_ids": created_opp_ids,
        "users": created_users,
    }
    CONTEXT_FILE.write_text(json.dumps(context, indent=2), encoding="utf-8")
    print(
        f"Seeded {len(created_opp_ids)} opportunities, {len(student_tokens)} students, "
        f"1 admin. Context written to {CONTEXT_FILE}"
    )


def cleanup() -> None:
    if not CONTEXT_FILE.exists():
        print(f"No context file found at {CONTEXT_FILE}; nothing to clean up.")
        return

    settings = get_settings()
    context = json.loads(CONTEXT_FILE.read_text(encoding="utf-8"))
    emulator_host = context.get("emulator_host", "127.0.0.1:9099")
    password = context.get("password", "LoadTestPassword123!")

    for user in context.get("users", []):
        _emulator_delete_user(emulator_host, email=user["email"], password=password)

    with session_scope(settings) as session:
        for user in context.get("users", []):
            uid = UUID(user["id"])
            session.execute(delete(Application).where(Application.user_id == uid))
            session.execute(
                delete(AuditLog).where((AuditLog.actor_user_id == uid) | (AuditLog.entity_id == uid))
            )
            row = session.get(User, uid)
            if row is not None:
                session.delete(row)

        for oid_str in context.get("opportunity_ids", []):
            oid = UUID(oid_str)
            session.execute(delete(AuditLog).where(AuditLog.entity_id == oid))
            opp = session.get(Opportunity, oid)
            if opp is not None:
                session.delete(opp)

    CONTEXT_FILE.unlink(missing_ok=True)
    print("Cleaned up all synthetic load-test users, emulator accounts, and opportunities.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or clean up DeadlineX load test data.")
    parser.add_argument("--cleanup", action="store_true", help="Remove seeded load-test fixtures.")
    parser.add_argument("--opps", type=int, default=100, help="Number of opportunities to seed.")
    parser.add_argument("--students", type=int, default=25, help="Number of student VUs to seed.")
    args = parser.parse_args()

    if args.cleanup:
        cleanup()
    else:
        seed(num_opps=args.opps, num_students=args.students)


if __name__ == "__main__":
    main()
