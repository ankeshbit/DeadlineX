"""Pydantic schemas for authentication sync."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuthSyncIn(BaseModel):
    """Optional client payload during Firebase-to-PostgreSQL account synchronization."""

    model_config = ConfigDict(extra="forbid")

    age_confirmed: bool = False


class AuthSyncOut(BaseModel):
    """Response payload for POST /v1/auth/sync."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    email_verified: bool
    role: Literal["student", "admin"]
    onboarding_completed: bool
    age_confirmed_at: datetime | None = None
    age_confirmed_minimum: int | None = None
