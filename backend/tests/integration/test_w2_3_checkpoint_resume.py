"""W2.3 integration tests: durable checkpoint resume and crash-before-commit safety."""

from __future__ import annotations

import json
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
                "Idempotency-Key": f"w2-3-{uuid4()}",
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


def test_w2_3_checkpoint_resume_and_crash_before_commit(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    tmp_path: Path,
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
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)

            # Positive: crash AFTER committing step 1 (os._exit(92)), resume without re-reading source.
            reads_log_1 = tmp_path / "reads1.jsonl"
            turn_1_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )

            w1_after = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w23-crash-after-step1",
                    "AGENTOS_WORKER_LEASE_SECONDS": "2",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_EXIT_AFTER_STEP": "fetch_release_metadata",
                    "AGENTOS_WORKER_SOURCE_READ_LOG": str(reads_log_1),
                }
            )
            with w1_after:
                rc1 = w1_after.wait(timeout=15.0)
                assert rc1 == 92, f"Expected exit 92 after step 1, got {rc1}:\n{w1_after.read_logs()}"

            with db_admin_engine.connect() as conn:
                t1_mid = (
                    conn.execute(
                        text("SELECT status, checkpoint_json, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_1_id},
                    )
                    .mappings()
                    .one()
                )
                step_rows_1 = (
                    conn.execute(
                        text("SELECT id, step_name FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_1_id},
                    )
                    .mappings()
                    .all()
                )

            assert len(step_rows_1) == 1
            result_id_1 = str(step_rows_1[0]["id"])
            assert t1_mid["status"] == "running"
            assert t1_mid["result_json"] is None
            assert isinstance(t1_mid["checkpoint_json"], dict)
            assert t1_mid["checkpoint_json"]["result_id"] == result_id_1

            _wait_lease_expired(db_admin_engine, turn_1_id)

            w2_resume = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w23-resume-worker",
                    "AGENTOS_WORKER_LEASE_SECONDS": "5",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_SOURCE_READ_LOG": str(reads_log_1),
                }
            )
            with w2_resume:
                completed_1 = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_1_id,
                    {"completed"},
                    timeout=25.0,
                )

            assert completed_1["status"] == "completed"
            assert completed_1["result_json"]["result_id"] == result_id_1
            assert completed_1["result_json"]["release"] == expected_primary
            # A real completed checkpoint must never be resumed as pending.
            from uuid import UUID

            from sqlalchemy.orm import Session

            from app.core.worker import InvalidCheckpoint, verified_step
            from app.db.models import Turn, TurnStepResult

            with Session(db_admin_engine) as session:
                final = session.get(Turn, UUID(turn_1_id))
                step = session.get(TurnStepResult, UUID(str(result_id_1)))
                assert final is not None and step is not None
                with pytest.raises(InvalidCheckpoint):
                    verified_step(final, step)
            assert completed_1["lease_epoch"] == 2

            with db_admin_engine.connect() as conn:
                step_count_1_after = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_1_id},
                    ).scalar_one()
                )
            assert step_count_1_after == 1

            read_lines_1 = [line for line in reads_log_1.read_text(encoding="utf-8").splitlines() if line]
            assert len(read_lines_1) == 1, (
                f"Expected exactly 1 source read (no redundant read on resume), got: {read_lines_1}"
            )
            parsed_read = json.loads(read_lines_1[0])
            assert parsed_read["worker_id"] == "w23-crash-after-step1"
            assert parsed_read["turn_id"] == turn_1_id

            # Negative: crash BEFORE committing step 1 (os._exit(91)), verify clean retry.
            turn_2_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_SECONDARY_ID),
                release_id=RELEASE_SECONDARY_ID,
            )

            w1_before = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w23-crash-before-step1",
                    "AGENTOS_WORKER_LEASE_SECONDS": "2",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                    "AGENTOS_WORKER_EXIT_BEFORE_COMMIT": "fetch_release_metadata",
                }
            )
            with w1_before:
                rc2 = w1_before.wait(timeout=15.0)
                assert rc2 == 91, (
                    f"Expected exit 91 before step 1 commit, got {rc2}:\n{w1_before.read_logs()}"
                )

            with db_admin_engine.connect() as conn:
                t2_mid = (
                    conn.execute(
                        text("SELECT status, checkpoint_json, result_json FROM public.turns WHERE id = :tid"),
                        {"tid": turn_2_id},
                    )
                    .mappings()
                    .one()
                )
                step_count_2_mid = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_2_id},
                    ).scalar_one()
                )

            assert t2_mid["status"] == "running"
            assert t2_mid["checkpoint_json"] is None
            assert t2_mid["result_json"] is None
            assert step_count_2_mid == 0

            _wait_lease_expired(db_admin_engine, turn_2_id)

            w2_retry = WorkerProcess(
                extra_env={
                    "AGENTOS_WORKER_ID": "w23-retry-worker",
                    "AGENTOS_WORKER_LEASE_SECONDS": "5",
                    "AGENTOS_WORKER_POLL_INTERVAL_SECONDS": "0.05",
                }
            )
            with w2_retry:
                completed_2 = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_2_id,
                    {"completed"},
                    timeout=25.0,
                )

            assert completed_2["status"] == "completed"
            assert completed_2["result_json"]["release"] == expected_secondary
            assert completed_2["lease_epoch"] == 2

            with db_admin_engine.connect() as conn:
                step_count_2_after = int(
                    conn.execute(
                        text("SELECT count(*) FROM public.turn_step_results WHERE turn_id = :tid"),
                        {"tid": turn_2_id},
                    ).scalar_one()
                )
            assert step_count_2_after == 1
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"]],
        )
