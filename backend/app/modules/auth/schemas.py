"""Pydantic schemas for authentication sync."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuthSyncOut(BaseModel):
    """Response payload for POST /v1/auth/sync."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    email_verified: bool
    role: Literal["student", "admin"]
    onboarding_completed: bool
