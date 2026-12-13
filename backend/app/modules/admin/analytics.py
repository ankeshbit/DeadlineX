"""SQL-aggregated platform analytics and operational health overview for admins."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, case, exists, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.admin.audit import parse_optional_utc_window
from app.modules.applications.models import Application
from app.modules.catalog.models import Category
from app.modules.opportunities.models import (
    ACTIVE_REPORT_STATUSES,
    SCAM_REPORT_REASONS,
    Opportunity,
    OpportunityReport,
    OpportunitySubmission,
)
from app.modules.profiles.models import UserProfile
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.users.models import User

_VERIFICATION_STATUS_ORDER: tuple[str, ...] = (
    "pending_verification",
    "verified",
    "reported",
    "expired",
    "rejected",
)
_APPLICATION_STATUS_ORDER: tuple[str, ...] = (
    "interested",
    "saved",
    "preparing",
    "applied",
    "shortlisted",
    "interviewing",
    "selected",
    "rejected",
    "expired",
)
_RUN_STATUS_ORDER: tuple[str, ...] = (
    "completed",
    "success",
    "partial",
    "failed",
    "skipped_robots",
    "rate_limited",
    "running",
    "pending",
)


class AnalyticsWindowOut(BaseModel):
    """Inclusive UTC date window applied to time-bounded activity metrics."""

    model_config = ConfigDict(extra="forbid")

    date_from: datetime
    date_to: datetime


class AnalyticsBucketCountOut(BaseModel):
    """Named count bucket for status breakdowns."""

    model_config = ConfigDict(extra="forbid")

    key: str
    count: int


class AnalyticsCategoryCountOut(BaseModel):
    """Opportunity count per category."""

    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    slug: str
    name: str
    count: int


class AnalyticsDailyRegistrationOut(BaseModel):
    """Actual UTC-day user registration count backed by stored created_at timestamps."""

    model_config = ConfigDict(extra="forbid")

    date: str
    count: int


class AnalyticsSourceHealthOut(BaseModel):
    """Operational summary of an ingestion source (without config secrets or terms notes)."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    source_type: str
    enabled: bool
    consecutive_failures: int
    last_attempted_at: datetime | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_run_status: str | None = None
    last_error_message: str | None = None
    last_run_items_found: int = 0
    last_run_items_new: int = 0
    last_run_items_changed: int = 0
    last_run_duplicates_detected: int = 0
    last_run_items_rejected: int = 0


class AnalyticsUsersTotalsOut(BaseModel):
    """Current platform user population metrics."""

    model_config = ConfigDict(extra="forbid")

    total_users: int
    active_users: int
    verified_users: int
    onboarded_users: int


class AnalyticsOpportunitiesTotalsOut(BaseModel):
    """Current platform opportunity catalog breakdown."""

    model_config = ConfigDict(extra="forbid")

    total_opportunities: int
    archived_opportunities: int
    active_opportunities: int
    expired_opportunities: int
    missing_deadlines_count: int = 0
    by_verification_status: list[AnalyticsBucketCountOut] = Field(default_factory=list)
    by_category: list[AnalyticsCategoryCountOut] = Field(default_factory=list)
    by_geographic_scope: list[AnalyticsBucketCountOut] = Field(default_factory=list)


class AnalyticsEngagementTotalsOut(BaseModel):
    """Current bookmark and application funnel totals."""

    model_config = ConfigDict(extra="forbid")

    total_saved_opportunities: int
    total_applications: int
    applications_by_status: list[AnalyticsBucketCountOut] = Field(default_factory=list)


class AnalyticsModerationTotalsOut(BaseModel):
    """Current moderation report queue backlog metrics."""

    model_config = ConfigDict(extra="forbid")

    open_reports_count: int
    open_scam_reports_count: int


class AnalyticsIngestionHealthOut(BaseModel):
    """Current ingestion source counts, failing sources, and in-window run outcomes."""

    model_config = ConfigDict(extra="forbid")

    total_sources: int
    enabled_sources: int
    failing_sources: int
    pending_submissions_count: int = 0
    items_found_in_window: int = 0
    items_new_in_window: int = 0
    items_changed_in_window: int = 0
    duplicates_detected_in_window: int = 0
    items_rejected_in_window: int = 0
    runs_in_window_by_status: list[AnalyticsBucketCountOut] = Field(default_factory=list)
    sources: list[AnalyticsSourceHealthOut] = Field(default_factory=list)


class AnalyticsWindowActivityOut(BaseModel):
    """Activity counts occurring strictly inside the selected UTC window."""

    model_config = ConfigDict(extra="forbid")

    new_users: int
    new_opportunities: int
    new_applications: int
    new_reports: int
    registration_trend: list[AnalyticsDailyRegistrationOut] = Field(default_factory=list)


class AdminAnalyticsOverviewOut(BaseModel):
    """Response payload for GET /v1/admin/analytics/overview."""

    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    window: AnalyticsWindowOut
    users: AnalyticsUsersTotalsOut
    opportunities: AnalyticsOpportunitiesTotalsOut
    engagement: AnalyticsEngagementTotalsOut
    moderation: AnalyticsModerationTotalsOut
    ingestion: AnalyticsIngestionHealthOut
    activity_in_window: AnalyticsWindowActivityOut


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _to_source_health_out(
    src: OpportunitySource, latest_run: OpportunitySourceRun | None
) -> AnalyticsSourceHealthOut:
    err_msg = latest_run.error_message if latest_run is not None else None
    return AnalyticsSourceHealthOut(
        id=src.id,
        name=src.name,
        source_type=src.source_type,
        enabled=src.enabled,
        consecutive_failures=src.consecutive_failures,
        last_attempted_at=_as_utc_opt(src.last_attempted_at),
        last_success_at=_as_utc_opt(src.last_success_at),
        last_failure_at=_as_utc_opt(src.last_failure_at),
        last_run_status=latest_run.status if latest_run is not None else None,
        last_error_message=err_msg[:240] if err_msg else None,
        last_run_items_found=latest_run.items_found if latest_run is not None else 0,
        last_run_items_new=latest_run.items_new if latest_run is not None else 0,
        last_run_items_changed=latest_run.items_changed if latest_run is not None else 0,
        last_run_duplicates_detected=(
            latest_run.duplicates_detected if latest_run is not None else 0
        ),
        last_run_items_rejected=latest_run.items_rejected if latest_run is not None else 0,
    )


def get_analytics_overview(
    db: Session,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> AdminAnalyticsOverviewOut:
    """Compute SQL-aggregated platform totals and in-window activity metrics."""
    now = utcnow()
    start_dt, end_dt = parse_optional_utc_window(date_from=date_from, date_to=date_to)
    if end_dt is None:
        end_dt = now
    if start_dt is None:
        base_day = (end_dt - timedelta(days=29)).date()
        start_dt = datetime(base_day.year, base_day.month, base_day.day, tzinfo=timezone.utc)

    # Validate final resolved window ordering (handles future-dated single date_from bound)
    if start_dt > end_dt:
        raise AppError(
            "date_from must not be after date_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[
                {"field": "date_from", "issue": "must not be in the future when date_to is omitted"}
            ],
        )

    # 1. Users totals
    user_row = db.execute(
        select(
            func.count(User.id),
            func.count(case((User.status == "active", 1))),
            func.count(case((User.email_verified.is_(True), 1))),
        )
    ).one()
    onboarded_users = int(
        db.scalar(
            select(func.count(UserProfile.user_id)).where(
                UserProfile.onboarding_completed_at.is_not(None)
            )
        )
        or 0
    )

    # 2. Opportunities totals & breakdowns (SQL aggregation)
    opp_agg = db.execute(
        select(
            func.count(case((Opportunity.archived_at.is_(None), 1))),
            func.count(case((Opportunity.archived_at.is_not(None), 1))),
            func.count(
                case(
                    (
                        and_(
                            Opportunity.archived_at.is_(None),
                            Opportunity.verification_status.in_(("verified", "reported")),
                            or_(Opportunity.deadline_at.is_(None), Opportunity.deadline_at > now),
                            ~exists().where(
                                and_(
                                    OpportunityReport.opportunity_id == Opportunity.id,
                                    OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
                                    OpportunityReport.reason.in_(SCAM_REPORT_REASONS),
                                )
                            ),
                        ),
                        1,
                    )
                )
            ),
            func.count(
                case(
                    (
                        and_(
                            Opportunity.archived_at.is_(None),
                            or_(
                                Opportunity.verification_status == "expired",
                                and_(
                                    Opportunity.deadline_at.is_not(None),
                                    Opportunity.deadline_at <= now,
                                ),
                            ),
                        ),
                        1,
                    )
                )
            ),
        )
    ).one()

    ver_rows = db.execute(
        select(Opportunity.verification_status, func.count(Opportunity.id))
        .where(Opportunity.archived_at.is_(None))
        .group_by(Opportunity.verification_status)
    ).all()
    ver_map = {row[0]: int(row[1]) for row in ver_rows}
    by_verification_status = [
        AnalyticsBucketCountOut(key=st, count=ver_map.get(st, 0))
        for st in _VERIFICATION_STATUS_ORDER
    ]

    cat_rows = db.execute(
        select(
            Category.id,
            Category.slug,
            Category.name,
            func.count(case((Opportunity.archived_at.is_(None), Opportunity.id))),
        )
        .outerjoin(Opportunity, Opportunity.category_id == Category.id)
        .group_by(Category.id, Category.slug, Category.name, Category.sort_order)
        .order_by(Category.sort_order.asc(), Category.name.asc())
    ).all()
    by_category = [
        AnalyticsCategoryCountOut(
            category_id=row[0],
            slug=row[1],
            name=row[2],
            count=int(row[3] or 0),
        )
        for row in cat_rows
    ]

    missing_deadlines_count = int(
        db.scalar(
            select(func.count(Opportunity.id)).where(
                Opportunity.archived_at.is_(None),
                Opportunity.deadline_at.is_(None),
            )
        )
        or 0
    )
    geo_rows = db.execute(
        select(
            Opportunity.geographic_scope,
            func.count(Opportunity.id),
        )
        .where(Opportunity.archived_at.is_(None))
        .group_by(Opportunity.geographic_scope)
    ).all()
    geo_map: dict[str, int] = {}
    for scope_val, cnt in geo_rows:
        bucket = str(scope_val) if scope_val else "unknown"
        geo_map[bucket] = geo_map.get(bucket, 0) + int(cnt or 0)
    by_geographic_scope = [
        AnalyticsBucketCountOut(key=key, count=geo_map.get(key, 0))
        for key in ("india", "global", "international", "unknown")
    ]

    # 3. Engagement totals
    total_saved = int(db.scalar(select(func.count(SavedOpportunity.id))) or 0)
    app_rows = db.execute(
        select(Application.status, func.count(Application.id)).group_by(Application.status)
    ).all()
    app_map = {row[0]: int(row[1]) for row in app_rows}
    total_applications = sum(app_map.values())
    applications_by_status = [
        AnalyticsBucketCountOut(key=st, count=app_map.get(st, 0))
        for st in _APPLICATION_STATUS_ORDER
    ]

    # 4. Moderation queue totals
    mod_row = db.execute(
        select(
            func.count(case((OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES), 1))),
            func.count(
                case(
                    (
                        and_(
                            OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
                            OpportunityReport.reason.in_(SCAM_REPORT_REASONS),
                        ),
                        1,
                    )
                )
            ),
        )
    ).one()

    # 5. Ingestion source health & runs in window
    src_agg = db.execute(
        select(
            func.count(OpportunitySource.id),
            func.count(case((OpportunitySource.enabled.is_(True), 1))),
            func.count(case((OpportunitySource.consecutive_failures > 0, 1))),
        )
    ).one()

    run_rows = db.execute(
        select(OpportunitySourceRun.status, func.count(OpportunitySourceRun.id))
        .where(
            OpportunitySourceRun.started_at >= start_dt,
            OpportunitySourceRun.started_at <= end_dt,
        )
        .group_by(OpportunitySourceRun.status)
    ).all()
    run_map = {row[0]: int(row[1]) for row in run_rows}
    runs_in_window_by_status = [
        AnalyticsBucketCountOut(key=st, count=run_map.get(st, 0)) for st in _RUN_STATUS_ORDER
    ]

    run_totals = db.execute(
        select(
            func.coalesce(func.sum(OpportunitySourceRun.items_found), 0),
            func.coalesce(func.sum(OpportunitySourceRun.items_new), 0),
            func.coalesce(func.sum(OpportunitySourceRun.items_changed), 0),
            func.coalesce(func.sum(OpportunitySourceRun.duplicates_detected), 0),
            func.coalesce(func.sum(OpportunitySourceRun.items_rejected), 0),
        ).where(
            OpportunitySourceRun.started_at >= start_dt,
            OpportunitySourceRun.started_at <= end_dt,
        )
    ).one()

    pending_submissions_count = int(
        db.scalar(
            select(func.count(OpportunitySubmission.id)).where(
                OpportunitySubmission.status == "pending"
            )
        )
        or 0
    )

    top_sources = list(
        db.scalars(
            select(OpportunitySource)
            .order_by(
                OpportunitySource.consecutive_failures.desc(),
                OpportunitySource.last_failure_at.desc().nullslast(),
                OpportunitySource.name.asc(),
            )
            .limit(10)
        ).all()
    )
    latest_run_by_source: dict[UUID, OpportunitySourceRun] = {}
    if top_sources:
        latest_runs = db.scalars(
            select(OpportunitySourceRun)
            .distinct(OpportunitySourceRun.source_id)
            .where(OpportunitySourceRun.source_id.in_([s.id for s in top_sources]))
            .order_by(OpportunitySourceRun.source_id, OpportunitySourceRun.started_at.desc())
        ).all()
        latest_run_by_source = {r.source_id: r for r in latest_runs}

    # 6. Date-range activity aggregates (no fabricated zero-history outside DB rows)
    new_users = int(
        db.scalar(
            select(func.count(User.id)).where(
                User.created_at >= start_dt, User.created_at <= end_dt
            )
        )
        or 0
    )
    new_opportunities = int(
        db.scalar(
            select(func.count(Opportunity.id)).where(
                Opportunity.created_at >= start_dt,
                Opportunity.created_at <= end_dt,
            )
        )
        or 0
    )
    new_applications = int(
        db.scalar(
            select(func.count(Application.id)).where(
                Application.created_at >= start_dt,
                Application.created_at <= end_dt,
            )
        )
        or 0
    )
    new_reports = int(
        db.scalar(
            select(func.count(OpportunityReport.id)).where(
                OpportunityReport.created_at >= start_dt,
                OpportunityReport.created_at <= end_dt,
            )
        )
        or 0
    )

    day_bucket = func.date_trunc(text("'day'"), func.timezone(text("'UTC'"), User.created_at))
    trend_rows = db.execute(
        select(day_bucket.label("day"), func.count(User.id))
        .where(User.created_at >= start_dt, User.created_at <= end_dt)
        .group_by(day_bucket)
        .order_by(day_bucket.asc())
    ).all()
    registration_trend = [
        AnalyticsDailyRegistrationOut(
            date=row[0].strftime("%Y-%m-%d"),
            count=int(row[1]),
        )
        for row in trend_rows
        if row[0] is not None
    ]

    return AdminAnalyticsOverviewOut(
        generated_at=now,
        window=AnalyticsWindowOut(date_from=start_dt, date_to=end_dt),
        users=AnalyticsUsersTotalsOut(
            total_users=int(user_row[0] or 0),
            active_users=int(user_row[1] or 0),
            verified_users=int(user_row[2] or 0),
            onboarded_users=onboarded_users,
        ),
        opportunities=AnalyticsOpportunitiesTotalsOut(
            total_opportunities=int(opp_agg[0] or 0),
            archived_opportunities=int(opp_agg[1] or 0),
            active_opportunities=int(opp_agg[2] or 0),
            expired_opportunities=int(opp_agg[3] or 0),
            missing_deadlines_count=missing_deadlines_count,
            by_verification_status=by_verification_status,
            by_category=by_category,
            by_geographic_scope=by_geographic_scope,
        ),
        engagement=AnalyticsEngagementTotalsOut(
            total_saved_opportunities=total_saved,
            total_applications=total_applications,
            applications_by_status=applications_by_status,
        ),
        moderation=AnalyticsModerationTotalsOut(
            open_reports_count=int(mod_row[0] or 0),
            open_scam_reports_count=int(mod_row[1] or 0),
        ),
        ingestion=AnalyticsIngestionHealthOut(
            total_sources=int(src_agg[0] or 0),
            enabled_sources=int(src_agg[1] or 0),
            failing_sources=int(src_agg[2] or 0),
            pending_submissions_count=pending_submissions_count,
            items_found_in_window=int(run_totals[0] or 0),
            items_new_in_window=int(run_totals[1] or 0),
            items_changed_in_window=int(run_totals[2] or 0),
            duplicates_detected_in_window=int(run_totals[3] or 0),
            items_rejected_in_window=int(run_totals[4] or 0),
            runs_in_window_by_status=runs_in_window_by_status,
            sources=[
                _to_source_health_out(src, latest_run_by_source.get(src.id)) for src in top_sources
            ],
        ),
        activity_in_window=AnalyticsWindowActivityOut(
            new_users=new_users,
            new_opportunities=new_opportunities,
            new_applications=new_applications,
            new_reports=new_reports,
            registration_trend=registration_trend,
        ),
    )
