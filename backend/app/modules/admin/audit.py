"""Read-only admin audit log querying and server-side redaction services."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timezone
from typing import Any, Literal, cast
from uuid import UUID

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Text, and_, func, or_, select
from sqlalchemy import cast as sa_cast
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import AppError, NotFoundError
from app.modules.admin.models import AuditLog
from app.modules.opportunities.repository import _escape_like
from app.modules.users.models import User

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "credential",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "session",
    "firebase_uid",
    "service_account",
    "private_key",
    "signing",
    "signature",
    "email",
    "phone",
    "ip_address",
    "user_agent",
)
_EXACT_SENSITIVE_KEYS: frozenset[str] = frozenset({"ip", "ua", "ssn"})
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_URL_CRED_RE = re.compile(r"(?i)\b(https?://)([^:@/\s]+):([^@/\s]+)@")
_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_utc_bound(raw: str, *, field_name: str, is_end: bool) -> datetime:
    """Parse YYYY-MM-DD or ISO-8601 datetime string into an explicit UTC datetime."""
    cleaned = raw.strip()
    if not cleaned:
        raise AppError(
            f"{field_name} must not be empty",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": field_name, "issue": "must be a valid ISO date or datetime"}],
        )
    if _DATE_ONLY_RE.fullmatch(cleaned):
        try:
            parsed_date = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise AppError(
                f"Invalid {field_name}",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[{"field": field_name, "issue": "must be a valid YYYY-MM-DD date"}],
            ) from exc
        boundary = (
            time(23, 59, 59, 999999, tzinfo=timezone.utc)
            if is_end
            else time(0, 0, 0, 0, tzinfo=timezone.utc)
        )
        return datetime.combine(parsed_date, boundary)

    normalized = cleaned.replace("Z", "+00:00")
    try:
        parsed_dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise AppError(
            f"Invalid {field_name}",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": field_name, "issue": "must be a valid ISO-8601 date or datetime"}],
        ) from exc
    if parsed_dt.tzinfo is None:
        return parsed_dt.replace(tzinfo=timezone.utc)
    return parsed_dt.astimezone(timezone.utc)


def parse_optional_utc_window(
    *,
    date_from: str | None,
    date_to: str | None,
) -> tuple[datetime | None, datetime | None]:
    """Validate and convert optional date_from / date_to strings to ordered UTC bounds."""
    start_dt = (
        parse_utc_bound(date_from, field_name="date_from", is_end=False)
        if date_from is not None and date_from.strip() != ""
        else None
    )
    end_dt = (
        parse_utc_bound(date_to, field_name="date_to", is_end=True)
        if date_to is not None and date_to.strip() != ""
        else None
    )
    if start_dt is not None and end_dt is not None and start_dt > end_dt:
        raise AppError(
            "date_from must not be after date_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "date_from", "issue": "must be earlier than or equal to date_to"}],
        )
    return start_dt, end_dt


def mask_actor_email(email: str | None) -> str | None:
    """Return a privacy-preserving masked email identifier for admin attribution."""
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.strip().lower()
    if lowered in _EXACT_SENSITIVE_KEYS:
        return True
    return any(token in lowered for token in _SENSITIVE_KEY_TOKENS)


def _redact_string(value: str) -> str:
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", value)
    redacted = _URL_CRED_RE.sub(r"\1[REDACTED]:[REDACTED]@", redacted)
    return redacted


def _redact_value(value: Any, *, depth: int = 0) -> Any:
    if depth >= 12:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _is_sensitive_key(key_str):
                result[key_str] = "[REDACTED]"
            else:
                result[key_str] = _redact_value(v, depth=depth + 1)
        return result
    if isinstance(value, list):
        return [_redact_value(item, depth=depth + 1) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def redact_audit_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Recursively mask sensitive keys, bearer tokens, and URL credentials in JSONB payloads."""
    if payload is None:
        return None
    return cast(dict[str, Any], _redact_value(payload, depth=0))


class AdminAuditLogOut(BaseModel):
    """Redacted immutable audit entry returned to admins without raw IP, UA, or secrets."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    created_at: datetime
    actor_user_id: UUID | None = None
    actor_role: Literal["student", "admin"] | None = None
    actor_label: str
    action: str
    entity_type: str
    entity_id: UUID | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class AdminAuditLogListOut(BaseModel):
    """Paginated response for GET /v1/admin/audit-logs."""

    model_config = ConfigDict(extra="forbid")

    items: list[AdminAuditLogOut]
    total: int
    limit: int
    offset: int
    available_actions: list[str] = Field(default_factory=list)
    available_entity_types: list[str] = Field(default_factory=list)


def _to_audit_out(
    entry: AuditLog,
    actor_role: str | None,
    actor_email: str | None,
) -> AdminAuditLogOut:
    masked = mask_actor_email(actor_email)
    if entry.actor_user_id is None:
        label = "System / Deleted account"
    elif masked:
        label = f"{masked} ({actor_role or 'user'})"
    else:
        label = f"User {str(entry.actor_user_id)[:8]} ({actor_role or 'user'})"

    created = (
        entry.created_at.replace(tzinfo=timezone.utc)
        if entry.created_at.tzinfo is None
        else entry.created_at.astimezone(timezone.utc)
    )
    resolved_role = (
        cast(Literal["student", "admin"], actor_role)
        if actor_role in ("student", "admin")
        else None
    )
    return AdminAuditLogOut(
        id=entry.id,
        created_at=created,
        actor_user_id=entry.actor_user_id,
        actor_role=resolved_role,
        actor_label=label,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        before=redact_audit_payload(entry.before),
        after=redact_audit_payload(entry.after),
    )


def list_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    actor_user_id: UUID | None = None,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    q: str | None = None,
    sort: Literal["newest", "oldest"] = "newest",
    limit: int = 20,
    offset: int = 0,
) -> AdminAuditLogListOut:
    """Query immutable audit logs with filtering, safe search, sorting, and redaction."""
    start_dt, end_dt = parse_optional_utc_window(date_from=date_from, date_to=date_to)

    conditions: list[ColumnElement[bool]] = []
    if action is not None and action.strip():
        conditions.append(AuditLog.action == action.strip())
    if actor_user_id is not None:
        conditions.append(AuditLog.actor_user_id == actor_user_id)
    if entity_type is not None and entity_type.strip():
        conditions.append(AuditLog.entity_type == entity_type.strip())
    if entity_id is not None:
        conditions.append(AuditLog.entity_id == entity_id)
    if start_dt is not None:
        conditions.append(AuditLog.created_at >= start_dt)
    if end_dt is not None:
        conditions.append(AuditLog.created_at <= end_dt)
    if q is not None and q.strip():
        pattern = f"%{_escape_like(' '.join(q.split()))}%"
        conditions.append(
            or_(
                AuditLog.action.ilike(pattern, escape="\\"),
                AuditLog.entity_type.ilike(pattern, escape="\\"),
                sa_cast(AuditLog.entity_id, Text).ilike(pattern, escape="\\"),
                sa_cast(AuditLog.actor_user_id, Text).ilike(pattern, escape="\\"),
            )
        )

    count_stmt = select(func.count(AuditLog.id))
    stmt = select(AuditLog, User.role, User.email).outerjoin(
        User, User.id == AuditLog.actor_user_id
    )
    if conditions:
        where_expr = and_(*conditions)
        count_stmt = count_stmt.where(where_expr)
        stmt = stmt.where(where_expr)

    total = int(db.scalar(count_stmt) or 0)

    if sort == "oldest":
        stmt = stmt.order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    else:
        stmt = stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())

    rows = db.execute(stmt.limit(limit).offset(offset)).all()
    available_actions = list(
        db.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action.asc())).all()
    )
    available_entity_types = list(
        db.scalars(
            select(AuditLog.entity_type).distinct().order_by(AuditLog.entity_type.asc())
        ).all()
    )
    return AdminAuditLogListOut(
        items=[_to_audit_out(row[0], row[1], row[2]) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        available_actions=available_actions,
        available_entity_types=available_entity_types,
    )


def get_audit_log_detail(db: Session, *, audit_id: UUID) -> AdminAuditLogOut:
    """Return one redacted immutable audit log entry by ID."""
    row = db.execute(
        select(AuditLog, User.role, User.email)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.id == audit_id)
    ).first()
    if row is None:
        raise NotFoundError("Audit log entry not found")
    return _to_audit_out(row[0], row[1], row[2])
