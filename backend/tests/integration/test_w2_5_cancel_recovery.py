"""W2.5 integration tests: cooperative cancellation, cancel-after-commit conflict, step-2 crash recovery."""

from __future__ import annotations

import time
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import Engine, text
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
) -> str:
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        resp = client.post(
            f"/api/v1/workspaces/{workspace_id}/sessions/{session_id}/turns",
            headers={
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": f"w2-5-{uuid4()}",
            },
            json={"prompt": prompt, "release_id": release_id},
        )
    assert resp.status_code == 202, resp.text
    return str(resp.json()["turn_id"])


def _wait_lease_expired(admin_engine: Engine, turn_id: str, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with admin_engine.connect() as conn:
            expired = bool(
                conn.execute(
                    text("SELECT clock_timestamp() > lease_expires_at FROM public.turns WHERE id = :tid"),
                    {"tid": turn_id},
                ).scalar_one()
            )
        if expired:
            return
        time.sleep(0.1)
    raise AssertionError(f"Lease for turn {turn_id} did not expire within {timeout}s")


def test_w2_5_cooperative_cancel_and_step2_crash_recovery(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    snapshot_payload, _ = load_locked_snapshot()
    expected_primary = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_PRIMARY_ID)
    expected_secondary = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_SECONDARY_ID)

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            # Part A: Create TWO separate sessions (Turn 1 in session 1 cancelled mid-step;
            # Turn 2 in session 2 must finish cleanly).
            session_1_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            session_2_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.extend([session_1_id, session_2_id])

            turn_1_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_1_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            turn_2_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_2_id,
                tok_a,
                prompt=release_url(RELEASE_SECONDARY_ID),
                release_id=RELEASE_SECONDARY_ID,
            )

            slow_worker = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w25-slow-worker",
                    "AGENTOS_WORKER_LEASE_SECONDS": "6",
                    "AGENTOS_WORKER_HEARTBEAT_INTERVAL_SECONDS": "1.0",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_STEP_DELAY_SECONDS": "3.0",
                }
            )
            with slow_worker:
                # Wait until Worker claims Turn 1 (oldest queued turn) and enters running.
                wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_1_id,
                    {"running"},
                    timeout=15.0,
                )

                # Send cancel request for Turn 1 while it is running -> 202 cancel_requested: true.
                with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                    cancel_1 = client.post(
                        f"/api/v1/workspaces/{ws_alpha}/turns/{turn_1_id}/cancel",
                        headers={"Authorization": f"Bearer {tok_a}"},
                    )
                assert cancel_1.status_code == 202, cancel_1.text
                assert cancel_1.json()["cancel_requested"] is True

                # Wait until Turn 1 reaches cancelled and Turn 2 reaches completed.
                turn_1_final = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_1_id,
                    {"cancelled"},
                    timeout=25.0,
                )
                assert turn_1_final["status"] == "cancelled"
                assert turn_1_final["result_json"] is None

                turn_2_final = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_2_id,
                    {"completed"},
                    timeout=25.0,
                )
                assert turn_2_final["status"] == "completed"
                assert turn_2_final["result_json"]["release"] == expected_secondary

            # Cancel Turn 2 AFTER commit -> 409 TURN_ALREADY_FINALIZED, state unchanged.
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                cancel_2 = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/turns/{turn_2_id}/cancel",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
            assert cancel_2.status_code == 409, cancel_2.text
            assert cancel_2.json()["error_code"] == "TURN_ALREADY_FINALIZED"

            with db_admin_engine.connect() as conn:
                t2_check = (
                    conn.execute(
                        text("SELECT status, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_2_id},
                    )
                    .mappings()
                    .one()
                )
            assert t2_check["status"] == "completed"
            assert t2_check["result_json"]["release"] == expected_secondary

            # Read both sessions back from fresh HTTP connections and verify independent states.
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                sess_1_resp = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_1_id}",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
                sess_2_resp = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_2_id}",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
            assert sess_1_resp.status_code == 200
            assert sess_2_resp.status_code == 200
            assert [t["status"] for t in sess_1_resp.json()["turns"]] == ["cancelled"]
            assert [t["status"] for t in sess_2_resp.json()["turns"]] == ["completed"]

            # Part B: queued -> cancelled edge (cancel immediately while queued, no worker running).
            session_3_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_3_id)

            turn_queued_cancel_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_3_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                cancel_q = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/turns/{turn_queued_cancel_id}/cancel",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
            assert cancel_q.status_code == 200, cancel_q.text
            assert cancel_q.json()["status"] == "cancelled"
            with db_admin_engine.connect() as conn:
                q_events = [
                    (str(r[0]), str(r[1]), str(r[2]))
                    for r in conn.execute(
                        text(
                            "SELECT event_type, from_status, to_status "
                            "FROM public.turn_events WHERE turn_id = :tid ORDER BY seq ASC"
                        ),
                        {"tid": turn_queued_cancel_id},
                    ).all()
                ]
            assert q_events[-1] == ("turn_cancelled", "queued", "cancelled")

            # Part C: Crash at write boundary of step 2 (render_technical_report -> exit 91).
            turn_3_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_3_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )

            crash_step2_worker = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w25-crash-before-step2",
                    "AGENTOS_WORKER_LEASE_SECONDS": "2",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_EXIT_BEFORE_COMMIT": "render_technical_report",
                }
            )
            with crash_step2_worker:
                rc3 = crash_step2_worker.wait(timeout=15.0)
                assert rc3 == 91, (
                    f"Expected exit 91 before step 2 commit, got {rc3}:\n{crash_step2_worker.read_logs()}"
                )

            with db_admin_engine.connect() as conn:
                t3_mid = (
                    conn.execute(
                        text("SELECT status, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_3_id},
                    )
                    .mappings()
                    .one()
                )
                step_rows_3 = (
                    conn.execute(
                        text("SELECT id FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_3_id},
                    )
                    .mappings()
                    .all()
                )

            assert t3_mid["status"] == "running"
            assert t3_mid["result_json"] is None
            assert len(step_rows_3) == 1
            result_id_3 = str(step_rows_3[0]["id"])

            _wait_lease_expired(db_admin_engine, turn_3_id)

            recover_worker = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w25-recover-worker",
                    "AGENTOS_WORKER_LEASE_SECONDS": "5",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                }
            )
            with recover_worker:
                turn_3_final = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_3_id,
                    {"completed"},
                    timeout=25.0,
                )

            assert turn_3_final["status"] == "completed"
            assert turn_3_final["result_json"]["result_id"] == result_id_3
            assert turn_3_final["result_json"]["release"] == expected_primary
            assert turn_3_final["lease_epoch"] == 2

            with db_admin_engine.connect() as conn:
                step_count_3 = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_3_id},
                    ).scalar_one()
                )
            assert step_count_3 == 1

            # Part D: running -> failed edge (MAX_ATTEMPTS_EXCEEDED) naturally after 3 crashes.
            turn_4_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_3_id,
                tok_a,
                prompt=release_url(RELEASE_SECONDARY_ID),
                release_id=RELEASE_SECONDARY_ID,
            )
            for attempt in range(1, 4):
                crash_worker = WorkerProcess(
                    extra_env={
                        "AGENTOS_WORKER_ID": f"w25-max-attempt-{attempt}",
                        "AGENTOS_WORKER_LEASE_SECONDS": "1",
                        "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                        "AGENTOS_WORKER_EXIT_BEFORE_COMMIT": "fetch_release_metadata",
                    }
                )
                with crash_worker:
                    rc = crash_worker.wait(timeout=15.0)
                    assert rc == 91, (
                        f"Expected exit 91 on attempt {attempt}, got {rc}:\n{crash_worker.read_logs()}"
                    )
                _wait_lease_expired(db_admin_engine, turn_4_id)

            with WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w25-max-attempt-finalizer",
                    "AGENTOS_WORKER_LEASE_SECONDS": "5",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                }
            ):
                turn_4_final = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_4_id,
                    {"failed"},
                    timeout=25.0,
                )

            assert turn_4_final["status"] == "failed"
            assert turn_4_final["error_code"] == "MAX_ATTEMPTS_EXCEEDED"
            assert turn_4_final["result_json"] is None
            with db_admin_engine.connect() as conn:
                t4_row = (
                    conn.execute(
                        text(
                            "SELECT status, attempt_count, max_attempts, error_code "
                            "FROM public.turns WHERE id = :tid"
                        ),
                        {"tid": turn_4_id},
                    )
                    .mappings()
                    .one()
                )
                t4_last_event = (
                    conn.execute(
                        text(
                            "SELECT event_type, from_status, to_status "
                            "FROM public.turn_events WHERE turn_id = :tid ORDER BY seq DESC LIMIT 1"
                        ),
                        {"tid": turn_4_id},
                    )
                    .mappings()
                    .one()
                )
            assert int(t4_row["attempt_count"]) == int(t4_row["max_attempts"]) == 3
            assert t4_row["error_code"] == "MAX_ATTEMPTS_EXCEEDED"
            assert (
                t4_last_event["event_type"],
                t4_last_event["from_status"],
                t4_last_event["to_status"],
            ) == ("turn_failed", "running", "failed")
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"]],
        )


def test_cancel_precedes_source_failure(db_admin_engine, principals, tmp_path):
    op = principals["operator_a"]
    ws = op["workspace_id"]
    sessions = []
    try:
        with UvicornServer(wait_ready=True) as server:
            token = login_operator(server.base_url, op["username"], op["password"])["access_token"]
            session = _create_session(server.base_url, ws, token, source_title())
            sessions.append(session)
            turn = _create_turn(
                server.base_url,
                ws,
                session,
                token,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            gate = tmp_path / "release"
            with WorkerProcess(
                extra_env={
                    "AGENTOS_SNAPSHOT_PATH": str(tmp_path / "unmounted"),
                    "AGENTOS_CLAIM_GATE": str(gate),
                    "AGENTOS_WORKER_LEASE_SECONDS": "40",
                }
            ):
                deadline = time.monotonic() + 20
                while not (tmp_path / "release.ready").exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                assert (tmp_path / "release.ready").is_file()
                response = httpx.post(
                    f"{server.base_url}/api/v1/workspaces/{ws}/turns/{turn}/cancel",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert response.status_code == 202
                gate.touch()
                result = wait_for_turn_status(server.base_url, token, ws, turn, {"cancelled"}, timeout=20)
                assert result["result_json"] is None
                with db_admin_engine.connect() as conn:
                    row = conn.execute(
                        text(
                            "SELECT event_type,payload_json FROM turn_events "
                            "WHERE turn_id=:t ORDER BY seq DESC LIMIT 1"
                        ),
                        {"t": turn},
                    ).one()
                    assert row.event_type == "turn_cancelled"
                    assert row.payload_json["reason"] == "cancel_requested_before_failure"
                    assert (
                        conn.scalar(
                            text("SELECT count(*) FROM turn_step_results WHERE turn_id=:t"), {"t": turn}
                        )
                        == 0
                    )
    finally:
        cleanup_sessions_and_tokens(db_admin_engine, session_ids=sessions, identity_ids=[op["identity_id"]])
