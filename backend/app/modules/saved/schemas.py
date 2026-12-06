"""Pydantic v2 schemas for student saved opportunities."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.modules.opportunities.schemas import OpportunityCardOut

SavedSortLiteral = Literal["saved_at", "deadline"]


class SavedStatusOut(BaseModel):
    """Confirmation payload returned when bookmarking an opportunity."""

    opportunity_id: UUID
    saved: bool
    saved_at: datetime | None = None


class SavedOpportunityItemOut(BaseModel):
    """Saved bookmark combined with opportunity card details and persisted match summary."""

    saved_id: UUID
    saved_at: datetime
    opportunity: OpportunityCardOut


class SavedOpportunityPageOut(BaseModel):
    """Signed cursor-paginated response envelope for saved opportunities."""

    items: list[SavedOpportunityItemOut]
    next_cursor: str | None
