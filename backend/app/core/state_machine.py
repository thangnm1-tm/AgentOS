from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import InvalidStateTransitionError
from app.db.models import Turn, TurnEvent

TERMINAL_STATES: frozenset[str] = frozenset({"completed", "failed", "cancelled"})

ALLOWED_TRANSITIONS: dict[tuple[str, str], frozenset[str]] = {
    ("queued", "running"): frozenset({"worker"}),
    ("queued", "cancelled"): frozenset({"operator", "worker"}),
    ("running", "running"): frozenset({"worker", "operator"}),
    ("running", "completed"): frozenset({"worker"}),
    ("running", "failed"): frozenset({"worker"}),
    ("running", "cancelled"): frozenset({"worker"}),
}

OPERATOR_SELF_EVENTS: frozenset[str] = frozenset({"cancel_requested"})

ALLOWED_EXTRA_TURN_UPDATES: frozenset[str] = frozenset(
    {
        "lease_owner",
        "lease_epoch",
        "lease_expires_at",
        "cancel_requested",
        "cancel_requested_at",
        "cancel_requested_by",
        "checkpoint_json",
        "checkpoint_version",
        "attempt_count",
        "max_attempts",
        "result_json",
        "error_code",
        "error_detail",
    }
)


def _build_transition_matrix() -> dict[str, dict[str, tuple[str, ...]]]:
    matrix: dict[str, dict[str, tuple[str, ...]]] = {}
    for (from_status, to_status), actors in sorted(ALLOWED_TRANSITIONS.items()):
        matrix.setdefault(from_status, {})[to_status] = tuple(sorted(actors))
    return matrix


ALLOWED_TRANSITION_MATRIX: dict[str, dict[str, tuple[str, ...]]] = _build_transition_matrix()


def append_turn_event(
    db: Session,
    *,
    workspace_id: UUID,
    turn_id: UUID,
    event_type: str,
    from_status: str | None,
    to_status: str,
    revision: int,
    actor: str,
    lease_epoch: int | None = None,
    payload: dict[str, Any] | None = None,
) -> TurnEvent:
    """Append a monotonically sequenced event to `turn_events` in the active transaction.

    Caller must hold a row lock on the parent `turns` row so `MAX(seq) + 1` is race-free.
    Does not commit; caller owns the transaction boundary.
    """
    next_seq = db.execute(
        select(func.coalesce(func.max(TurnEvent.seq), 0) + 1).where(
            TurnEvent.workspace_id == workspace_id,
            TurnEvent.turn_id == turn_id,
        )
    ).scalar_one()

    event = TurnEvent(
        workspace_id=workspace_id,
        turn_id=turn_id,
        seq=int(next_seq),
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        revision=revision,
        actor=actor,
        lease_epoch=lease_epoch,
        payload_json={} if payload is None else dict(payload),
    )
    db.add(event)
    db.flush()
    return event


def transition_turn(
    db: Session,
    *,
    turn: Turn,
    to_status: str,
    actor: str,
    event_type: str,
    expected_status: str | None = None,
    expected_revision: int | None = None,
    lease_epoch: int | None = None,
    payload: dict[str, Any] | None = None,
    extra_updates: Mapping[str, Any] | None = None,
) -> TurnEvent:
    """Validate and apply an atomic turn state transition plus event append.

    Performs an optimistic SQL UPDATE guarded by `(workspace_id, id, status, revision)`
    and increments `revision` with DB-side `updated_at = now()`, then appends the
    matching `TurnEvent` in the same transaction. Does not commit.
    """
    from_status = turn.status
    current_revision = turn.revision

    if from_status in TERMINAL_STATES:
        raise InvalidStateTransitionError(
            f"Cannot transition terminal turn from '{from_status}' to '{to_status}'."
        )

    if expected_status is not None and from_status != expected_status:
        raise InvalidStateTransitionError(f"Expected turn status '{expected_status}', found '{from_status}'.")

    if expected_revision is not None and current_revision != expected_revision:
        raise InvalidStateTransitionError(
            f"Expected turn revision {expected_revision}, found {current_revision}."
        )

    allowed_actors = ALLOWED_TRANSITIONS.get((from_status, to_status))
    if allowed_actors is None:
        raise InvalidStateTransitionError(f"Transition '{from_status}' -> '{to_status}' is not allowed.")

    if actor not in allowed_actors:
        raise InvalidStateTransitionError(
            f"Actor '{actor}' is not allowed to transition '{from_status}' -> '{to_status}'."
        )

    if (
        (from_status, to_status) == ("running", "running")
        and actor == "operator"
        and event_type not in OPERATOR_SELF_EVENTS
    ):
        raise InvalidStateTransitionError(
            f"Actor 'operator' may only emit {sorted(OPERATOR_SELF_EVENTS)} on 'running' -> 'running', "
            f"got '{event_type}'."
        )

    update_values: dict[str, Any] = {
        "status": to_status,
        "revision": Turn.revision + 1,
        "updated_at": func.now(),
    }
    if extra_updates:
        disallowed = set(extra_updates.keys()) - ALLOWED_EXTRA_TURN_UPDATES
        if disallowed:
            raise ValueError(f"Disallowed extra_updates columns for Turn: {sorted(disallowed)}")
        update_values.update(extra_updates)

    result = db.execute(
        update(Turn)
        .where(
            Turn.workspace_id == turn.workspace_id,
            Turn.id == turn.id,
            Turn.status == from_status,
            Turn.revision == current_revision,
        )
        .values(**update_values)
        .returning(Turn.revision)
    )
    new_revision = result.scalar_one_or_none()
    if new_revision is None:
        raise InvalidStateTransitionError(
            f"Concurrent modification detected while transitioning turn {turn.id} "
            f"from '{from_status}' (rev {current_revision}) to '{to_status}'."
        )

    db.refresh(turn)

    return append_turn_event(
        db,
        workspace_id=turn.workspace_id,
        turn_id=turn.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        revision=int(new_revision),
        actor=actor,
        lease_epoch=lease_epoch,
        payload=payload,
    )
