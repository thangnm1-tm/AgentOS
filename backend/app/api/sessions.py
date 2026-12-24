from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenRoleError, ResourceNotFoundError
from app.core.security import get_current_identity
from app.core.session_service import create_workspace_session, get_workspace_session
from app.db.models import Identity
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/workspaces", tags=["sessions"])


class CreateSessionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("title must not be blank")
        return stripped


@router.post("/{workspace_id}/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    workspace_id: UUID,
    payload: CreateSessionRequest,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Create a chat session scoped to the caller's authorized workspace."""
    try:
        response_body = create_workspace_session(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            title=payload.title,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )
    except ForbiddenRoleError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error_code": "FORBIDDEN", "detail": str(exc)},
        )

    return JSONResponse(status_code=status.HTTP_201_CREATED, content=response_body)


@router.get("/{workspace_id}/sessions/{session_id}")
def get_session(
    workspace_id: UUID,
    session_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Fetch a workspace-scoped session with its ordered turns and messages."""
    try:
        response_body = get_workspace_session(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            session_id=session_id,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=response_body)
