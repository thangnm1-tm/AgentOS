from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import (
    ForbiddenRoleError,
    IdempotencyConflictError,
    InvalidIdempotencyKeyError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    TurnAlreadyFinalizedError,
)
from app.core.idempotency import compute_payload_sha256, validate_idempotency_key
from app.core.releases import lookup_release
from app.core.state_machine import TERMINAL_STATES, append_turn_event, transition_turn
from app.db.models import ChatSession, IdempotencyRequest, Membership, Message, Turn, TurnEvent
from app.db.session import scoped_transaction

WRITE_ROLES = frozenset({"owner", "member"})
TURN_CREATE_ROUTE_TEMPLATE = "POST /api/v1/workspaces/{workspace_id}/sessions/{session_id}/turns"
DIRECT_LOOKUP_NOTICE = "Truy vấn trực tiếp từ nguồn công khai đã khóa (chưa dùng AI)"
SAFE_CHECKPOINT_KEYS = frozenset(
    {
        "version",
        "phase",
        "step",
        "source_id",
        "result_id",
        "result_digest",
        "attempt_count",
        "max_attempts",
    }
)


def _sanitize_checkpoint(checkpoint_json: dict[str, Any] | None) -> dict[str, Any] | None:
    if checkpoint_json is None:
        return None
    return {key: value for key, value in checkpoint_json.items() if key in SAFE_CHECKPOINT_KEYS}


def _get_last_event_seq(db: Session, *, workspace_id: UUID, turn_id: UUID) -> int:
    value = db.execute(
        select(func.coalesce(func.max(TurnEvent.seq), 0)).where(
            TurnEvent.workspace_id == workspace_id,
            TurnEvent.turn_id == turn_id,
        )
    ).scalar_one()
    return int(value)


def _serialize_cancel_summary(db: Session, turn: Turn) -> dict[str, Any]:
    last_event_seq = _get_last_event_seq(db, workspace_id=turn.workspace_id, turn_id=turn.id)
    return {
        "turn_id": str(turn.id),
        "workspace_id": str(turn.workspace_id),
        "session_id": str(turn.session_id),
        "status": turn.status,
        "revision": turn.revision,
        "lease_epoch": turn.lease_epoch,
        "cancel_requested": turn.cancel_requested,
        "cancel_requested_at": (
            turn.cancel_requested_at.isoformat() if turn.cancel_requested_at is not None else None
        ),
        "last_event_seq": last_event_seq,
        "updated_at": turn.updated_at.isoformat(),
    }


def create_idempotent_turn(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    session_id: UUID,
    prompt: str,
    release_id: int,
    idempotency_key_raw: str | None,
) -> tuple[int, dict[str, Any]]:
    """Queue a direct-lookup turn atomically with workspace-scoped idempotency.

    Uses the fixed route template ``TURN_CREATE_ROUTE_TEMPLATE`` so reusing an
    ``Idempotency-Key`` across different sessions in the same workspace is
    properly rejected as a payload conflict (``409``).
    """
    try:
        idempotency_key = validate_idempotency_key(idempotency_key_raw)
    except ValueError as exc:
        raise InvalidIdempotencyKeyError(str(exc)) from exc

    canonical_payload = {
        "session_id": str(session_id),
        "prompt": prompt,
        "release_id": release_id,
    }
    payload_sha256 = compute_payload_sha256(canonical_payload)

    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")
        if membership.role not in WRITE_ROLES:
            raise ForbiddenRoleError("Insufficient role to create turn")

        chat_session = db.scalar(
            select(ChatSession).where(
                ChatSession.workspace_id == workspace_id,
                ChatSession.id == session_id,
            )
        )
        if chat_session is None:
            raise ResourceNotFoundError("Resource not found")

        lock_key = f"{workspace_id}:{identity_id}:{TURN_CREATE_ROUTE_TEMPLATE}:{idempotency_key}"
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": lock_key},
        )

        existing = db.scalar(
            select(IdempotencyRequest).where(
                IdempotencyRequest.workspace_id == workspace_id,
                IdempotencyRequest.identity_id == identity_id,
                IdempotencyRequest.route == TURN_CREATE_ROUTE_TEMPLATE,
                IdempotencyRequest.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if existing.payload_sha256 == payload_sha256:
                return existing.response_status, dict(existing.response_body)
            raise IdempotencyConflictError(
                "Idempotency-Key was already used with a different request payload"
            )

        release, _source_url, snapshot_sha256 = lookup_release(release_id)

        turn = Turn(
            workspace_id=workspace_id,
            session_id=session_id,
            created_by_identity_id=identity_id,
            status="queued",
            mode="direct_lookup_no_ai",
            source_kind="public_github_release",
            source_release_id=release["id"],
            snapshot_sha256=snapshot_sha256,
            result_json=None,
            revision=1,
            lease_epoch=0,
        )
        db.add(turn)
        db.flush()
        db.refresh(turn)

        message = Message(
            workspace_id=workspace_id,
            session_id=session_id,
            turn_id=turn.id,
            role="user",
            content=prompt,
        )
        db.add(message)

        append_turn_event(
            db,
            workspace_id=workspace_id,
            turn_id=turn.id,
            event_type="turn_queued",
            from_status=None,
            to_status="queued",
            revision=1,
            actor="operator",
            lease_epoch=None,
            payload={
                "source_release_id": release["id"],
                "snapshot_sha256": snapshot_sha256,
            },
        )

        response_body: dict[str, Any] = {
            "turn_id": str(turn.id),
            "workspace_id": str(workspace_id),
            "session_id": str(session_id),
            "idempotency_key": idempotency_key,
            "payload_sha256": payload_sha256,
            "status": turn.status,
            "revision": turn.revision,
            "lease_epoch": turn.lease_epoch,
            "mode": turn.mode,
            "source_kind": turn.source_kind,
            "source_release_id": turn.source_release_id,
            "snapshot_sha256": turn.snapshot_sha256,
            "ai_used": False,
            "notice": DIRECT_LOOKUP_NOTICE,
            "created_at": turn.created_at.isoformat(),
        }

        idem_record = IdempotencyRequest(
            workspace_id=workspace_id,
            identity_id=identity_id,
            route=TURN_CREATE_ROUTE_TEMPLATE,
            idempotency_key=idempotency_key,
            payload_sha256=payload_sha256,
            turn_id=turn.id,
            response_status=202,
            response_body=response_body,
        )
        db.add(idem_record)
        db.flush()

        return 202, response_body


def get_workspace_turn(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    turn_id: UUID,
) -> dict[str, Any]:
    """Fetch a workspace-scoped turn with lifecycle metadata, result, and messages."""
    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")

        turn = db.scalar(
            select(Turn).where(
                Turn.workspace_id == workspace_id,
                Turn.id == turn_id,
            )
        )
        if turn is None:
            raise ResourceNotFoundError("Resource not found")

        messages = db.scalars(
            select(Message)
            .where(
                Message.workspace_id == workspace_id,
                Message.turn_id == turn_id,
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
        ).all()

        last_event_seq = _get_last_event_seq(db, workspace_id=workspace_id, turn_id=turn_id)

        return {
            "id": str(turn.id),
            "workspace_id": str(turn.workspace_id),
            "session_id": str(turn.session_id),
            "created_by_identity_id": str(turn.created_by_identity_id),
            "status": turn.status,
            "revision": turn.revision,
            "lease_epoch": turn.lease_epoch,
            "cancel_requested": turn.cancel_requested,
            "checkpoint_json": _sanitize_checkpoint(turn.checkpoint_json),
            "error_code": turn.error_code,
            "error_detail": turn.error_detail,
            "last_event_seq": last_event_seq,
            "mode": turn.mode,
            "source_kind": turn.source_kind,
            "source_release_id": turn.source_release_id,
            "snapshot_sha256": turn.snapshot_sha256,
            "ai_used": False,
            "notice": DIRECT_LOOKUP_NOTICE,
            "result_json": turn.result_json,
            "created_at": turn.created_at.isoformat(),
            "updated_at": turn.updated_at.isoformat(),
            "messages": [
                {
                    "id": str(msg.id),
                    "turn_id": str(msg.turn_id),
                    "role": msg.role,
                    "content": msg.content,
                    "created_at": msg.created_at.isoformat(),
                }
                for msg in messages
            ],
        }


def request_turn_cancel(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    turn_id: UUID,
) -> tuple[int, dict[str, Any]]:
    """Cancel a queued turn immediately or record cooperative cancel on a running turn."""
    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")
        if membership.role not in WRITE_ROLES:
            raise ForbiddenRoleError("Insufficient role to cancel turn")

        turn = db.scalar(
            select(Turn)
            .where(
                Turn.workspace_id == workspace_id,
                Turn.id == turn_id,
            )
            .with_for_update()
        )
        if turn is None:
            raise ResourceNotFoundError("Resource not found")

        if turn.status in ("completed", "failed"):
            raise TurnAlreadyFinalizedError("Turn is already finalized and cannot be cancelled")

        if turn.status == "cancelled":
            return 200, _serialize_cancel_summary(db, turn)

        if turn.status == "queued":
            transition_turn(
                db,
                turn=turn,
                to_status="cancelled",
                actor="operator",
                event_type="turn_cancelled",
                expected_status="queued",
                expected_revision=turn.revision,
                lease_epoch=turn.lease_epoch,
                payload={"reason": "cancelled_while_queued"},
                extra_updates={
                    "cancel_requested": True,
                    "cancel_requested_at": func.now(),
                    "cancel_requested_by": identity_id,
                    "lease_owner": None,
                    "lease_expires_at": None,
                },
            )
            return 200, _serialize_cancel_summary(db, turn)

        if turn.status == "running":
            if turn.cancel_requested:
                return 202, _serialize_cancel_summary(db, turn)
            transition_turn(
                db,
                turn=turn,
                to_status="running",
                actor="operator",
                event_type="cancel_requested",
                expected_status="running",
                expected_revision=turn.revision,
                lease_epoch=turn.lease_epoch,
                payload={"requested_by_identity_id": str(identity_id)},
                extra_updates={
                    "cancel_requested": True,
                    "cancel_requested_at": func.now(),
                    "cancel_requested_by": identity_id,
                },
            )
            return 202, _serialize_cancel_summary(db, turn)

        raise InvalidStateTransitionError(f"Cannot cancel turn in unexpected status '{turn.status}'.")


def list_turn_events_after(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    turn_id: UUID,
    after_seq: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fetch committed turn events strictly after ``after_seq`` under workspace ACL/RLS."""
    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")

        turn = db.scalar(
            select(Turn).where(
                Turn.workspace_id == workspace_id,
                Turn.id == turn_id,
            )
        )
        if turn is None:
            raise ResourceNotFoundError("Resource not found")

        events = db.scalars(
            select(TurnEvent)
            .where(
                TurnEvent.workspace_id == workspace_id,
                TurnEvent.turn_id == turn_id,
                TurnEvent.seq > after_seq,
            )
            .order_by(TurnEvent.seq.asc())
        ).all()

        last_event_seq = _get_last_event_seq(db, workspace_id=workspace_id, turn_id=turn_id)

        turn_snapshot: dict[str, Any] = {
            "turn_id": str(turn.id),
            "workspace_id": str(turn.workspace_id),
            "status": turn.status,
            "revision": turn.revision,
            "lease_epoch": turn.lease_epoch,
            "cancel_requested": turn.cancel_requested,
            "last_event_seq": last_event_seq,
            "terminal": turn.status in TERMINAL_STATES,
        }
        serialized_events: list[dict[str, Any]] = [
            {
                "seq": event.seq,
                "event_type": event.event_type,
                "from_status": event.from_status,
                "to_status": event.to_status,
                "revision": event.revision,
                "actor": event.actor,
                "lease_epoch": event.lease_epoch,
                "payload_json": dict(event.payload_json),
                "committed": True,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ]
        return turn_snapshot, serialized_events
