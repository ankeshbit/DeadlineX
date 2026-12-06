"""HTTP endpoints for the current authenticated user."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import (
    AccountLifecycleManager,
    extract_request_audit_metadata,
    get_account_lifecycle_manager,
    get_current_user,
)
from app.modules.users.export import UserDataExportOut, export_my_data
from app.modules.users.models import User
from app.modules.users.schemas import AccountDeleteIn, MeOut
from app.modules.users.service import delete_my_account, get_me

router = APIRouter(prefix="/v1", tags=["users"])


@router.get("/me", response_model=MeOut)
def read_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MeOut:
    """Return the authenticated user's account and profile summary."""
    return get_me(db, user_id=current_user.id)


@router.get(
    "/me/export",
    response_model=UserDataExportOut,
    response_class=Response,
)
def export_me(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Export all data belonging strictly to the authenticated user as downloadable JSON."""
    enforce_rate_limit(
        settings,
        scope="data_export",
        subject_id=f"user:{current_user.id}",
        max_requests=settings.rate_limit_data_export_max_requests,
        window_seconds=settings.rate_limit_data_export_window_seconds,
        message="Data export rate limit reached. Please try again later.",
    )
    ip, user_agent = extract_request_audit_metadata(request)
    export_doc = export_my_data(
        db,
        user_id=current_user.id,
        ip=ip,
        user_agent=user_agent,
    )
    filename = f"deadlinex-data-export-{export_doc.generated_at.strftime('%Y-%m-%d')}.json"
    return Response(
        content=export_doc.model_dump_json(indent=2),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_me(
    _payload: AccountDeleteIn,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    account_manager: Annotated[AccountLifecycleManager, Depends(get_account_lifecycle_manager)],
) -> Response:
    """Immediately hard-delete the authenticated account after explicit DELETE confirmation."""
    enforce_rate_limit(
        settings,
        scope="account_delete",
        subject_id=f"user:{current_user.id}",
        max_requests=settings.rate_limit_account_delete_max_requests,
        window_seconds=settings.rate_limit_account_delete_window_seconds,
        message="Too many account deletion requests.",
    )
    delete_my_account(
        db,
        user_id=current_user.id,
        account_manager=account_manager,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
