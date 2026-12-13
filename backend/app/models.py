"""Central ORM model registry for Alembic metadata discovery."""

from app.core.db import Base
from app.modules.admin.models import AuditLog
from app.modules.analytics.models import Event
from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.audit.models import OpportunityAudit
from app.modules.catalog.models import Category, Skill
from app.modules.matching.models import UserOpportunityMatch
from app.modules.notifications.models import Notification, NotificationPreference
from app.modules.opportunities.models import (
    Opportunity,
    OpportunityReport,
    OpportunitySkill,
    OpportunitySubmission,
    OpportunityVerification,
)
from app.modules.profiles.models import UserProfile, UserSkill
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import (
    ExtractionJob,
    OpportunityRawItem,
    OpportunitySource,
    OpportunitySourceRun,
)
from app.modules.users.models import User

__all__ = [
    "Application",
    "ApplicationStatusHistory",
    "AuditLog",
    "Base",
    "Category",
    "Event",
    "ExtractionJob",
    "Notification",
    "NotificationPreference",
    "Opportunity",
    "OpportunityAudit",
    "OpportunityRawItem",
    "OpportunityReport",
    "OpportunitySkill",
    "OpportunitySource",
    "OpportunitySourceRun",
    "OpportunitySubmission",
    "OpportunityVerification",
    "Reminder",
    "SavedOpportunity",
    "Skill",
    "User",
    "UserOpportunityMatch",
    "UserProfile",
    "UserSkill",
]
