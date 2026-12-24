"""W2.1 + R10 integration tests: turn state machine, contiguous event ledger, terminal immutability."""

from __future__ import annotations

from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from tests.conftest import (
    UvicornServer,
    WorkerProcess,
    cleanup_sessions_and_tokens,
    load_locked_snapshot,
    login_operator,
    release_url,
    source_title,
    wait_for_turn_status,
)

from app.core.errors import InvalidStateTransitionError
from app.core.state_machine import transition_turn
from app.db.models import Turn

pytestmark = pytest.mark.integration

RELEASE_PRIMARY_ID = 491347874  # 0.168.4
RELEASE_SECONDARY_ID = 487069212  # 0.168.3


def _create_session(base_url: str, workspace_id: str, token: str, title: str) -> str:
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        resp = client.post(
            f"/api/v1/workspaces/{workspace_id}/sessions",
            headers={"Authorization": f"Bearer {token}"},
            json={"title": title},
        )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


def _create_turn(
    base_url: str,
    workspace_id: str,
    session_id: str,
    token: str,
    *,
    prompt: str,
    release_id: int,
) -> dict[str, object]:
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        resp = client.post(
            f"/api/v1/workspaces/{workspace_id}/sessions/{session_id}/turns",
            headers={
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": f"w2-1-{uuid4()}",
            },
            json={"prompt": prompt, "release_id": release_id},
        )
    assert resp.status_code == 202, resp.text
    return dict(resp.json())


def test_w2_1_state_machine_and_r10_terminal_immutability(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    snapshot_payload, expected_sha256 = load_locked_snapshot()
    expected_release = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_PRIMARY_ID)

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)

            # Positive: create queued turn and run real WorkerProcess to completed.
            queued_body = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            turn_1_id = str(queued_body["turn_id"])
            assert queued_body["status"] == "queued"
            assert queued_body["revision"] == 1
            assert queued_body["lease_epoch"] == 0

            with WorkerProcess():
                completed = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_1_id,
                    {"completed"},
                    timeout=25.0,
                )

            assert completed["status"] == "completed"
            assert completed["snapshot_sha256"] == expected_sha256
            assert completed["result_json"]["release"] == expected_release

            # Verify contiguous turn_events sequence matches turns.status and turns.revision.
            with db_admin_engine.connect() as conn:
                turn_1_row = (
                    conn.execute(
                        text(
                            "SELECT status, revision, lease_epoch, result_json "
                            "FROM public.turns WHERE id = :tid"
                        ),
                        {"tid": turn_1_id},
                    )
                    .mappings()
                    .one()
                )
                events_1 = (
                    conn.execute(
                        text(
                            "SELECT seq, event_type, from_status, to_status, revision, actor, lease_epoch "
                            "FROM public.turn_events WHERE turn_id = :tid ORDER BY seq ASC"
                        ),
                        {"tid": turn_1_id},
                    )
                    .mappings()
                    .all()
                )

            seqs = [int(ev["seq"]) for ev in events_1]
            revs = [int(ev["revision"]) for ev in events_1]
            assert seqs == list(range(1, len(events_1) + 1))
            assert seqs == revs
            assert [ev["event_type"] for ev in events_1] == [
                "turn_queued",
                "turn_claimed",
                "step_committed",
                "turn_completed",
            ]
            assert events_1[-1]["to_status"] == turn_1_row["status"] == "completed"
            assert int(events_1[-1]["revision"]) == int(turn_1_row["revision"]) == len(events_1)
            assert int(turn_1_row["lease_epoch"]) == 1
            assert int(completed["last_event_seq"]) == len(events_1)
            assert int(completed["revision"]) == int(turn_1_row["revision"])

            original_result_json = turn_1_row["result_json"]
            original_event_count_1 = len(events_1)
            original_revision_1 = int(turn_1_row["revision"])

            # Negative R10a: HTTP cancel on completed turn must return 409 TURN_ALREADY_FINALIZED.
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                cancel_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/turns/{turn_1_id}/cancel",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
            assert cancel_resp.status_code == 409, cancel_resp.text
            assert cancel_resp.json()["error_code"] == "TURN_ALREADY_FINALIZED"

            # Negative R10b: Direct transition_turn out of terminal state raises InvalidStateTransitionError.
            with Session(db_admin_engine) as db:
                with db.begin():
                    t1_obj = db.scalar(select(Turn).where(Turn.id == UUID(turn_1_id)))
                    assert t1_obj is not None
                    with pytest.raises(InvalidStateTransitionError):
                        transition_turn(
                            db,
                            turn=t1_obj,
                            to_status="queued",
                            actor="worker",
                            event_type="turn_queued",
                        )

            # Negative R10c: On a queued turn (no worker running), wrong expected_revision and
            # unauthorized actor for ("queued", "running") must raise InvalidStateTransitionError.
            queued_2 = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_SECONDARY_ID),
                release_id=RELEASE_SECONDARY_ID,
            )
            turn_2_id = str(queued_2["turn_id"])

            with Session(db_admin_engine) as db:
                with db.begin():
                    t2_obj = db.scalar(select(Turn).where(Turn.id == UUID(turn_2_id)))
                    assert t2_obj is not None
                    with pytest.raises(InvalidStateTransitionError):
                        transition_turn(
                            db,
                            turn=t2_obj,
                            to_status="running",
                            actor="worker",
                            event_type="turn_claimed",
                            expected_status="queued",
                            expected_revision=int(completed["revision"]),
                        )
                    with pytest.raises(InvalidStateTransitionError):
                        transition_turn(
                            db,
                            turn=t2_obj,
                            to_status="running",
                            actor="operator",
                            event_type="turn_claimed",
                            expected_status="queued",
                            expected_revision=1,
                        )

            # Independent DB verification: neither turn was mutated by rejected transitions.
            with db_admin_engine.connect() as conn:
                t1_after = (
                    conn.execute(
                        text("SELECT status, revision, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_1_id},
                    )
                    .mappings()
                    .one()
                )
                t1_ev_count = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_events WHERE turn_id = :tid"),
                        {"tid": turn_1_id},
                    ).scalar_one()
                )
                t2_after = (
                    conn.execute(
                        text("SELECT status, revision, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_2_id},
                    )
                    .mappings()
                    .one()
                )
                t2_ev_count = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_events WHERE turn_id = :tid"),
                        {"tid": turn_2_id},
                    ).scalar_one()
                )

            assert t1_after["status"] == "completed"
            assert int(t1_after["revision"]) == original_revision_1
            assert t1_after["result_json"] == original_result_json
            assert t1_ev_count == original_event_count_1

            assert t2_after["status"] == "queued"
            assert int(t2_after["revision"]) == 1
            assert t2_after["result_json"] is None
            assert t2_ev_count == 1
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"]],
        )
