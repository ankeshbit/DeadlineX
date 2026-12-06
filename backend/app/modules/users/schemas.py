"""Pydantic schemas for user endpoints."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AccountDeleteIn(BaseModel):
    """Explicit confirmation payload required for immediate hard account deletion."""

    model_config = ConfigDict(extra="forbid")

    confirm: Literal["DELETE"]


class UserProfileSummaryOut(BaseModel):
    """Summary of the authenticated user's academic profile."""

    model_config = ConfigDict(from_attributes=True)

    full_name: str | None
    college: str | None
    degree: str | None
    branch: str | None
    current_year: int | None
    graduation_year: int | None
    timezone: str
    onboarding_step: int
    onboarding_completed_at: datetime | None


class MeOut(BaseModel):
    """Response payload for GET /v1/me."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    email_verified: bool
    role: Literal["student", "admin"]
    status: Literal["active", "suspended", "deleted"]
    onboarding_completed: bool
    age_confirmed_at: datetime | None = None
    age_confirmed_minimum: int | None = None
    profile: UserProfileSummaryOut | None
