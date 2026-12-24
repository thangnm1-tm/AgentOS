from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import (
    ForbiddenRoleError,
    IdempotencyConflictError,
    InvalidIdempotencyKeyError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    TurnAlreadyFinalizedError,
)
from app.core.releases import ReleaseNotFoundError
from app.core.security import get_current_identity
from app.core.turn_service import (
    create_idempotent_turn,
    get_workspace_turn,
    list_turn_events_after,
    request_turn_cancel,
)
from app.db.models import AuthToken, Identity
from app.db.session import SessionLocal, get_db

router = APIRouter(prefix="/api/v1/workspaces", tags=["turns"])
logger = logging.getLogger(__name__)

SSE_POLL_INTERVAL_SECONDS = 0.2
SSE_HEARTBEAT_INTERVAL_SECONDS = 2.0


class CreateTurnRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    release_id: int = Field(gt=0)

    @field_validator("prompt")
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt must not be blank")
        return value


def _parse_event_cursor(last_event_id: str | None, after_seq: int | None) -> int:
    if last_event_id is not None and last_event_id.strip() != "":
        raw = last_event_id.strip()
        if not raw.isascii() or not raw.isdigit():
            raise ValueError("Last-Event-ID must be a non-negative integer")
        return int(raw)
    if after_seq is not None:
        if after_seq < 0:
            raise ValueError("after_seq must be a non-negative integer")
        return after_seq
    return 0


def _format_sse_event(event: dict[str, Any]) -> str:
    data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event['seq']}\nevent: {event['event_type']}\ndata: {data}\n\n"


def _format_sse_heartbeat(after_seq: int) -> str:
    data = json.dumps({"committed": False, "after_seq": after_seq}, separators=(",", ":"))
    return f"event: heartbeat\ndata: {data}\n\n"


def _poll_turn_events(
    *,
    auth_digest: str,
    identity_id: UUID,
    workspace_id: UUID,
    turn_id: UUID,
    after_seq: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with SessionLocal() as poll_db:
        with poll_db.begin():
            authorized = poll_db.scalar(
                select(AuthToken.identity_id)
                .join(Identity, Identity.id == AuthToken.identity_id)
                .where(
                    AuthToken.token_hash == auth_digest,
                    AuthToken.identity_id == identity_id,
                    AuthToken.revoked_at.is_(None),
                    AuthToken.expires_at > func.clock_timestamp(),
                    Identity.is_active.is_(True),
                )
            )
            if authorized is None:
                raise ResourceNotFoundError("Resource not found")
            return list_turn_events_after(
                poll_db,
                identity_id=identity_id,
                workspace_id=workspace_id,
                turn_id=turn_id,
                after_seq=after_seq,
            )


@router.post("/{workspace_id}/sessions/{session_id}/turns", status_code=status.HTTP_202_ACCEPTED)
def create_turn(
    workspace_id: UUID,
    session_id: UUID,
    payload: CreateTurnRequest,
    idempotency_key_raw: str | None = Header(default=None, alias="Idempotency-Key"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Queue a direct-lookup turn atomically with race-free idempotency protection."""
    try:
        http_status, response_body = create_idempotent_turn(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            session_id=session_id,
            prompt=payload.prompt,
            release_id=payload.release_id,
            idempotency_key_raw=idempotency_key_raw,
        )
    except InvalidIdempotencyKeyError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error_code": "INVALID_IDEMPOTENCY_KEY", "detail": str(exc)},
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
    except IdempotencyConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"error_code": "IDEMPOTENCY_KEY_CONFLICT", "detail": str(exc)},
        )
    except ReleaseNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "error_code": "RELEASE_NOT_FOUND",
                "detail": "Release ID was not found in the locked snapshot",
            },
        )

    return JSONResponse(status_code=http_status, content=response_body)


@router.get("/{workspace_id}/turns/{turn_id}")
def get_turn(
    workspace_id: UUID,
    turn_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Fetch a workspace-scoped turn with lifecycle state, direct-lookup result, and messages."""
    try:
        response_body = get_workspace_turn(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            turn_id=turn_id,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=response_body)


@router.post("/{workspace_id}/turns/{turn_id}/cancel")
def cancel_turn(
    workspace_id: UUID,
    turn_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Cancel a queued turn immediately or request cooperative cancellation on a running turn."""
    try:
        http_status, response_body = request_turn_cancel(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            turn_id=turn_id,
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
    except TurnAlreadyFinalizedError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"error_code": "TURN_ALREADY_FINALIZED", "detail": str(exc)},
        )
    except InvalidStateTransitionError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"error_code": "INVALID_STATE_TRANSITION", "detail": str(exc)},
        )

    return JSONResponse(status_code=http_status, content=response_body)


@router.get("/{workspace_id}/turns/{turn_id}/events", response_model=None)
def stream_turn_events(
    workspace_id: UUID,
    turn_id: UUID,
    request: Request,
    after_seq: int | None = Query(default=None),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> Response:
    """Stream committed turn lifecycle events as SSE with cursor resume and ACL re-checks."""
    try:
        cursor = _parse_event_cursor(last_event_id, after_seq)
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error_code": "INVALID_EVENT_CURSOR", "detail": str(exc)},
        )

    try:
        initial_snapshot, initial_events = list_turn_events_after(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            turn_id=turn_id,
            after_seq=cursor,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    caller_identity_id = identity.id

    async def event_stream() -> AsyncIterator[str]:
        current_cursor = cursor
        for event in initial_events:
            current_cursor = int(event["seq"])
            yield _format_sse_event(event)

        if initial_snapshot["terminal"] and current_cursor >= int(initial_snapshot["last_event_seq"]):
            return

        idle_seconds = 0.0
        while True:
            if await request.is_disconnected():
                return

            await asyncio.sleep(SSE_POLL_INTERVAL_SECONDS)

            try:
                poll_snapshot, poll_events = await asyncio.to_thread(
                    _poll_turn_events,
                    auth_digest=request.state.auth_digest,
                    identity_id=caller_identity_id,
                    workspace_id=workspace_id,
                    turn_id=turn_id,
                    after_seq=current_cursor,
                )
            except ResourceNotFoundError:
                return
            except SQLAlchemyError as exc:
                logger.warning(
                    "sse_poll_db_error workspace_id=%s turn_id=%s error_type=%s",
                    workspace_id,
                    turn_id,
                    type(exc).__name__,
                )
                return

            if poll_events:
                for event in poll_events:
                    current_cursor = int(event["seq"])
                    yield _format_sse_event(event)
                idle_seconds = 0.0
            else:
                idle_seconds += SSE_POLL_INTERVAL_SECONDS
                if idle_seconds >= SSE_HEARTBEAT_INTERVAL_SECONDS:
                    yield _format_sse_heartbeat(current_cursor)
                    idle_seconds = 0.0

            if poll_snapshot["terminal"] and current_cursor >= int(poll_snapshot["last_event_seq"]):
                return

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
