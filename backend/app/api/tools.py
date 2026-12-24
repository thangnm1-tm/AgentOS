from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import (
    ArtifactIntegrityError,
    ResourceNotFoundError,
    ToolPolicyDeniedError,
    ToolSchemaValidationError,
)
from app.core.security import get_current_identity
from app.db.models import Identity
from app.db.session import get_db
from app.policy.engine import POLICY_VERSION
from app.tools.registry import (
    AuditedToolPolicyDeniedError,
    AuditedToolSchemaValidationError,
    invoke_workspace_tool,
    list_tool_audit_logs,
    list_workspace_tools,
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/tools", tags=["tools"])


class ToolInvokeRequest(BaseModel):
    """Request body for invoking a workspace-scoped tool through the policy engine."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=128)
    arguments: Any = Field(default_factory=dict)
    turn_id: UUID | None = None


@router.get("", status_code=status.HTTP_200_OK)
def list_tools(
    workspace_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """List allowlisted tools and strict input schemas for the caller's workspace."""
    settings = get_settings()
    policy_version = settings.policy_version or POLICY_VERSION
    try:
        tools = list_workspace_tools(db, workspace_id, identity.id, settings=settings)
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "policy_version": policy_version,
            "default_decision": "deny",
            "tools": tools,
        },
    )


@router.post("/invoke", status_code=status.HTTP_200_OK)
def invoke_tool(
    workspace_id: UUID,
    payload: ToolInvokeRequest,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Invoke a tool through default-deny policy, strict schema check, spillover, and audit."""
    try:
        response_body = invoke_workspace_tool(
            db,
            workspace_id,
            identity.id,
            tool_name=payload.tool_name,
            arguments=payload.arguments,
            turn_id=payload.turn_id,
        )
    except AuditedToolPolicyDeniedError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "error_code": exc.error_code,
                "detail": str(exc),
                "audit_id": exc.audit_id,
                "policy_version": exc.policy_version,
                "decision": exc.decision,
                "reason_code": exc.reason_code,
                "handler_invoked": exc.handler_invoked,
                "creates_approval": exc.creates_approval,
            },
        )
    except ToolPolicyDeniedError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "error_code": exc.error_code,
                "detail": str(exc),
                "handler_invoked": False,
                "creates_approval": False,
            },
        )
    except AuditedToolSchemaValidationError as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error_code": exc.error_code,
                "detail": str(exc),
                "audit_id": exc.audit_id,
                "policy_version": exc.policy_version,
                "decision": exc.decision,
                "reason_code": exc.reason_code,
                "handler_invoked": exc.handler_invoked,
                "creates_approval": exc.creates_approval,
                "error_count": exc.error_count,
                "error_types": exc.error_types,
            },
        )
    except ToolSchemaValidationError as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error_code": exc.error_code,
                "detail": str(exc),
                "handler_invoked": False,
                "creates_approval": False,
            },
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )
    except ArtifactIntegrityError as exc:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=response_body)


@router.get("/audit", status_code=status.HTTP_200_OK)
def get_tool_audit_logs(
    workspace_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    turn_id: UUID | None = Query(default=None),  # noqa: B008
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """List recent workspace-scoped tool audit log entries without raw content leakage."""
    settings = get_settings()
    policy_version = settings.policy_version or POLICY_VERSION
    try:
        items = list_tool_audit_logs(
            db,
            workspace_id,
            identity.id,
            limit=limit,
            turn_id=turn_id,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "workspace_id": str(workspace_id),
            "policy_version": policy_version,
            "count": len(items),
            "items": items,
        },
    )
