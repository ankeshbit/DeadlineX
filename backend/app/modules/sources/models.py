"""Opportunity source, run history, raw item staging, and extraction job models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity


class OpportunitySource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configured discovery source with compliance metadata and health state."""

    __tablename__ = "opportunity_sources"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('rss', 'api', 'html', 'pdf_feed', 'manual', 'submission')",
            name="source_type_valid",
        ),
        CheckConstraint("fetch_interval_minutes >= 60", name="fetch_interval_min"),
        CheckConstraint("rate_limit_per_minute > 0", name="rate_limit_positive"),
        CheckConstraint(
            "NOT enabled OR terms_reviewed_at IS NOT NULL",
            name="terms_reviewed_before_enable",
        ),
        CheckConstraint(
            "reliability_score IS NULL OR (reliability_score >= 0 AND reliability_score <= 1)",
            name="reliability_score_range",
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    connector_key: Mapped[str] = mapped_column(Text, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    fetch_interval_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=360, server_default=text("360")
    )
    rate_limit_per_minute: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10, server_default=text("10")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    robots_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    terms_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    terms_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_category_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    reliability_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    last_attempted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    etag: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_modified: Mapped[str | None] = mapped_column(Text, nullable=True)

    runs: Mapped[list[OpportunitySourceRun]] = relationship(
        "OpportunitySourceRun",
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    raw_items: Mapped[list[OpportunityRawItem]] = relationship(
        "OpportunityRawItem",
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    opportunities: Mapped[list[Opportunity]] = relationship(
        "Opportunity", back_populates="primary_source"
    )


class OpportunitySourceRun(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Audit log of each scheduled or manual fetch run for a source."""

    __tablename__ = "opportunity_source_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'success', 'partial', "
            "'failed', 'skipped_robots', 'rate_limited')",
            name="status_valid",
        ),
        Index(
            "ix_opportunity_source_runs_source_started",
            "source_id",
            text("started_at DESC"),
        ),
        Index(
            "uq_opportunity_source_runs_single_active",
            "source_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
    )

    source_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    items_found: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_parsed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_new: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_changed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_rejected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    duplicates_detected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    errors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    task_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[OpportunitySource] = relationship("OpportunitySource", back_populates="runs")


class OpportunityRawItem(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Staging table for fetched raw source payloads and provenance."""

    __tablename__ = "opportunity_raw_items"
    __table_args__ = (
        Index(
            "uq_opportunity_raw_items_source_external_id",
            "source_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "uq_opportunity_raw_items_source_content_hash",
            "source_id",
            "content_hash",
            unique=True,
            postgresql_where=text("external_id IS NULL"),
        ),
    )

    source_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    content_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    opportunity_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )

    source: Mapped[OpportunitySource] = relationship(
        "OpportunitySource", back_populates="raw_items"
    )
    extraction_jobs: Mapped[list[ExtractionJob]] = relationship(
        "ExtractionJob",
        back_populates="raw_item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ExtractionJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Idempotent extraction pipeline execution record per raw item."""

    __tablename__ = "extraction_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'needs_review', 'failed')",
            name="status_valid",
        ),
        CheckConstraint(
            "stage IN ('fetch', 'parse', 'extract', 'validate', 'dedupe', 'score')",
            name="stage_valid",
        ),
        Index("ix_extraction_jobs_status_created", "status", "created_at"),
    )

    raw_item_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunity_raw_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="queued", server_default=text("'queued'")
    )
    stage: Mapped[str] = mapped_column(
        Text, nullable=False, default="fetch", server_default=text("'fetch'")
    )
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    errors: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONB, nullable=True)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)

    raw_item: Mapped[OpportunityRawItem] = relationship(
        "OpportunityRawItem", back_populates="extraction_jobs"
    )
