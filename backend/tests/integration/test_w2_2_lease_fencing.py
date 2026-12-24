"""W2.2 + R03 + R04 integration tests: multi-worker lease competition, heartbeat renewal, stale fencing."""

from __future__ import annotations

import time
from pathlib import Path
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
                "Idempotency-Key": f"w2-2-{uuid4()}",
            },
            json={"prompt": prompt, "release_id": release_id},
        )
    assert resp.status_code == 202, resp.text
    return str(resp.json()["turn_id"])


def test_r03_two_workers_compete_and_heartbeat_renews(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    snapshot_payload, _ = load_locked_snapshot()
    expected_release = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_PRIMARY_ID)

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)
            turn_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )

            worker_env_base = {
                "AGENTOS_WORKER_LEASE_SECONDS": "2",
                "AGENTOS_WORKER_HEARTBEAT_INTERVAL_SECONDS": "0.5",
                "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                "AGENTOS_WORKER_STEP_DELAY_SECONDS": "2.5",
            }
            w1 = WorkerProcess(extra_env={**worker_env_base, "AGENTOS_WORKER_ID": "r03-worker-1"})
            w2 = WorkerProcess(extra_env={**worker_env_base, "AGENTOS_WORKER_ID": "r03-worker-2"})

            with w1, w2:
                # Poll until one worker claims the turn with lease_epoch=1.
                deadline = time.monotonic() + 15.0
                claimed_owner: str | None = None
                initial_expires_at = None
                while time.monotonic() < deadline:
                    with db_admin_engine.connect() as conn:
                        row = (
                            conn.execute(
                                text(
                                    "SELECT status, lease_owner, lease_epoch, lease_expires_at "
                                    "FROM public.turns WHERE id = :tid"
                                ),
                                {"tid": turn_id},
                            )
                            .mappings()
                            .one()
                        )
                    if row["status"] == "running" and row["lease_owner"] is not None:
                        claimed_owner = str(row["lease_owner"])
                        assert int(row["lease_epoch"]) == 1
                        initial_expires_at = row["lease_expires_at"]
                        break
                    time.sleep(0.05)

                assert claimed_owner in {"r03-worker-1", "r03-worker-2"}
                assert initial_expires_at is not None

                # Confirm NO FOR UPDATE / tuple row lock on turns is held across step I/O sleep.
                time.sleep(0.2)
                with db_admin_engine.connect() as conn:
                    held_locks = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM pg_locks l "
                                "JOIN pg_stat_activity a ON a.pid = l.pid "
                                "WHERE a.usename = 'agentos_worker' "
                                "AND (l.locktype = 'tuple' OR l.relation = 'public.turns'::regclass)"
                            )
                        ).scalar_one()
                    )
                assert held_locks == 0, f"Expected 0 worker locks held on turns during I/O, got {held_locks}"

                # Poll until heartbeat extends lease_expires_at strictly past initial_expires_at.
                renewed_expires_at = None
                deadline_hb = time.monotonic() + 10.0
                while time.monotonic() < deadline_hb:
                    with db_admin_engine.connect() as conn:
                        row = (
                            conn.execute(
                                text(
                                    "SELECT status, lease_owner, lease_epoch, lease_expires_at "
                                    "FROM public.turns WHERE id = :tid"
                                ),
                                {"tid": turn_id},
                            )
                            .mappings()
                            .one()
                        )
                    if row["status"] == "completed":
                        break
                    if row["lease_expires_at"] is not None and row["lease_expires_at"] > initial_expires_at:
                        renewed_expires_at = row["lease_expires_at"]
                        assert str(row["lease_owner"]) == claimed_owner
                        assert int(row["lease_epoch"]) == 1
                        break
                    time.sleep(0.1)

                assert renewed_expires_at is not None, (
                    "Heartbeat did not renew lease_expires_at before step end"
                )

                completed = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_id,
                    {"completed"},
                    timeout=25.0,
                )

            assert completed["status"] == "completed"
            assert completed["lease_epoch"] == 1
            assert completed["result_json"]["release"] == expected_release

            with db_admin_engine.connect() as conn:
                claimed_events = int(
                    conn.execute(
                        text(
                            "SELECT count(*) FROM public.turn_events "
                            "WHERE turn_id = :tid AND event_type = 'turn_claimed'"
                        ),
                        {"tid": turn_id},
                    ).scalar_one()
                )
                reclaimed_events = int(
                    conn.execute(
                        text(
                            "SELECT count(*) FROM public.turn_events "
                            "WHERE turn_id = :tid AND event_type = 'lease_reclaimed'"
                        ),
                        {"tid": turn_id},
                    ).scalar_one()
                )
                step_rows = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_id},
                    ).scalar_one()
                )

            assert claimed_events == 1
            assert reclaimed_events == 0
            assert step_rows == 1
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"]],
        )


def test_r04_expired_lease_fences_stale_worker(
    tmp_path: Path,
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    snapshot_payload, _ = load_locked_snapshot()
    expected_release = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_SECONDARY_ID)

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)
            turn_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_SECONDARY_ID),
                release_id=RELEASE_SECONDARY_ID,
            )

            stale_worker = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "worker-stale-1",
                    "AGENTOS_WORKER_LEASE_SECONDS": "2",
                    "AGENTOS_WORKER_DISABLE_HEARTBEAT": "1",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_STEP_GATE": str(tmp_path / "resume"),
                }
            )
            fresh_worker = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "worker-fresh-2",
                    "AGENTOS_WORKER_LEASE_SECONDS": "5",
                    "AGENTOS_WORKER_HEARTBEAT_INTERVAL_SECONDS": "1.0",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_STEP_DELAY_SECONDS": "0",
                }
            )

            with stale_worker:
                # Wait until stale worker claims epoch 1.
                deadline_claim = time.monotonic() + 15.0
                claimed_at = None
                while time.monotonic() < deadline_claim:
                    with db_admin_engine.connect() as conn:
                        row = (
                            conn.execute(
                                text(
                                    "SELECT status, lease_owner, lease_epoch, lease_expires_at "
                                    "FROM public.turns WHERE id = :tid"
                                ),
                                {"tid": turn_id},
                            )
                            .mappings()
                            .one()
                        )
                    if row["status"] == "running" and row["lease_owner"] == "worker-stale-1":
                        assert int(row["lease_epoch"]) == 1
                        claimed_at = time.monotonic()
                        break
                    time.sleep(0.05)
                assert claimed_at is not None, "worker-stale-1 did not claim the turn"

                # Wait for real PostgreSQL clock expiration (never altering system clock).
                deadline_exp = time.monotonic() + 10.0
                expired = False
                while time.monotonic() < deadline_exp:
                    with db_admin_engine.connect() as conn:
                        expired = bool(
                            conn.execute(
                                text(
                                    "SELECT clock_timestamp() > lease_expires_at "
                                    "FROM public.turns WHERE id = :tid"
                                ),
                                {"tid": turn_id},
                            ).scalar_one()
                        )
                    if expired:
                        break
                    time.sleep(0.1)
                assert expired, "Lease did not expire on PostgreSQL clock"

                deadline = time.monotonic() + 15
                while not (tmp_path / "resume.ready").exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                assert (tmp_path / "resume.ready").is_file()
                with fresh_worker:
                    completed = wait_for_turn_status(
                        server.base_url,
                        tok_a,
                        ws_alpha,
                        turn_id,
                        {"completed"},
                        timeout=25.0,
                    )
                    (tmp_path / "resume").touch()
                    assert completed["lease_epoch"] == 2
                    assert completed["result_json"]["release"] == expected_release

                    with db_admin_engine.connect() as conn:
                        completed_result = conn.execute(
                            text("SELECT result_json FROM public.turns WHERE id = :tid"),
                            {"tid": turn_id},
                        ).scalar_one()
                        completed_ev_count = int(
                            conn.execute(
                                text("SELECT count(*) FROM public.turn_events WHERE turn_id = :tid"),
                                {"tid": turn_id},
                            ).scalar_one()
                        )

                    # Verify that the released process attempted the fenced write.
                    deadline_stale = time.monotonic() + 8.0
                    while time.monotonic() < deadline_stale:
                        if "lease_lost" in stale_worker.read_logs():
                            break
                        time.sleep(0.15)
                    # Give any trailing milliseconds for attempted DB write to settle.
                    stale_logs = stale_worker.read_logs()
                    assert "lease_lost" in stale_logs, f"Expected lease_lost in stale logs:\n{stale_logs}"

            with db_admin_engine.connect() as conn:
                final_turn = (
                    conn.execute(
                        text("SELECT status, lease_epoch, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_id},
                    )
                    .mappings()
                    .one()
                )
                step_epochs = [
                    int(r[0])
                    for r in conn.execute(
                        text("SELECT lease_epoch FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_id},
                    ).all()
                ]
                events = (
                    conn.execute(
                        text(
                            "SELECT seq, event_type, lease_epoch "
                            "FROM public.turn_events WHERE turn_id = :tid ORDER BY seq ASC"
                        ),
                        {"tid": turn_id},
                    )
                    .mappings()
                    .all()
                )

            assert final_turn["status"] == "completed"
            assert int(final_turn["lease_epoch"]) == 2
            assert final_turn["result_json"] == completed_result
            assert len(events) == completed_ev_count
            from tests.runtime import record

            record(
                "R04",
                step_epochs=step_epochs,
                events=[[int(ev["seq"]), ev["event_type"], ev["lease_epoch"]] for ev in events],
                stale_refused="lease_lost" in stale_logs,
            )
            assert step_epochs == [2]

            reclaim_seqs = [int(ev["seq"]) for ev in events if ev["event_type"] == "lease_reclaimed"]
            assert len(reclaim_seqs) == 1
            reclaim_seq = reclaim_seqs[0]
            stale_after_reclaim = [
                ev for ev in events if int(ev["seq"]) > reclaim_seq and ev["lease_epoch"] == 1
            ]
            assert stale_after_reclaim == [], f"Stale epoch=1 events after reclaim: {stale_after_reclaim}"
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"]],
        )
