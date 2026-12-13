"""Tests verifying local-only safety guards and idempotency of demo_seed."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.db import session_scope
from app.db.demo_seed import assert_local_demo_seed_allowed, seed_demo_data
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.sources.models import OpportunitySource


def test_demo_seed_refuses_non_local_environment_or_remote_host(test_settings: Settings) -> None:
    prod_settings = test_settings.model_copy(
        update={
            "app_env": "production",
            "cursor_signing_secret": "a" * 40,
            "cors_origins": "https://deadlinex.in",
            "firebase_auth_emulator_host": None,
            "firebase_project_id": "deadlinex-prod",
        }
    )
    with pytest.raises(RuntimeError, match="APP_ENV"):
        assert_local_demo_seed_allowed(prod_settings)

    remote_db_settings = test_settings.model_copy(
        update={
            "app_env": "local",
            "database_url": "postgresql+psycopg://user:pass@ep-demo.aws.neon.tech/neondb",
        }
    )
    with pytest.raises(RuntimeError, match="non-local database host"):
        assert_local_demo_seed_allowed(remote_db_settings)


def test_demo_seed_is_idempotent_on_local_postgres(test_settings: Settings) -> None:
    local_settings = test_settings.model_copy(update={"app_env": "local"})
    with session_scope(local_settings) as session:
        preexisting_demo_opps = set(
            session.scalars(
                select(Opportunity.canonical_url).where(
                    Opportunity.canonical_url.like("https://demo.deadlinex.invalid/%")
                )
            ).all()
        )
        preexisting_demo_sources = set(
            session.scalars(
                select(OpportunitySource.base_url).where(
                    OpportunitySource.base_url.like("https://demo.deadlinex.invalid/%")
                )
            ).all()
        )
        preexisting_demo_subs = set(
            session.scalars(
                select(OpportunitySubmission.url).where(
                    OpportunitySubmission.url.like("https://demo.deadlinex.invalid/%")
                )
            ).all()
        )

    try:
        first_counts = seed_demo_data(local_settings)
        assert first_counts["opportunities_added"] >= 0

        with session_scope(local_settings) as session:
            opp_count_after_first = session.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.canonical_url.like("https://demo.deadlinex.invalid/%")
                )
            )
            source_count_after_first = session.scalar(
                select(func.count(OpportunitySource.id)).where(
                    OpportunitySource.base_url.like("https://demo.deadlinex.invalid/%")
                )
            )
            sub_count_after_first = session.scalar(
                select(func.count(OpportunitySubmission.id)).where(
                    OpportunitySubmission.url.like("https://demo.deadlinex.invalid/%")
                )
            )

        assert (opp_count_after_first or 0) >= 13
        assert (source_count_after_first or 0) >= 2
        assert (sub_count_after_first or 0) >= 2

        # Second invocation must add 0 duplicate demo records
        second_counts = seed_demo_data(local_settings)
        assert second_counts["opportunities_added"] == 0
        assert second_counts["sources_added"] == 0
        assert second_counts["submissions_added"] == 0
    finally:
        from sqlalchemy import delete

        with session_scope(local_settings) as session:
            sub_stmt = delete(OpportunitySubmission).where(
                OpportunitySubmission.url.like("https://demo.deadlinex.invalid/%")
            )
            if preexisting_demo_subs:
                sub_stmt = sub_stmt.where(OpportunitySubmission.url.notin_(preexisting_demo_subs))
            session.execute(sub_stmt)

            opp_stmt = delete(Opportunity).where(
                Opportunity.canonical_url.like("https://demo.deadlinex.invalid/%")
            )
            if preexisting_demo_opps:
                opp_stmt = opp_stmt.where(Opportunity.canonical_url.notin_(preexisting_demo_opps))
            session.execute(opp_stmt)

            src_stmt = delete(OpportunitySource).where(
                OpportunitySource.base_url.like("https://demo.deadlinex.invalid/%")
            )
            if preexisting_demo_sources:
                src_stmt = src_stmt.where(
                    OpportunitySource.base_url.notin_(preexisting_demo_sources)
                )
            session.execute(src_stmt)
