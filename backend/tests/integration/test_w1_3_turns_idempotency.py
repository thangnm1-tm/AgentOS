"""W1.3 integration tests: concurrent idempotency (R01) and key conflict (R02) on real PG 17."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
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
    source_title,
    wait_for_turn_status,
)

from app.core.turn_service import TURN_CREATE_ROUTE_TEMPLATE

pytestmark = pytest.mark.integration

RELEASE_PRIMARY_ID = 491347874  # 0.168.4


def _create_session(base_url: str, workspace_id: str, token: str, title: str) -> str:
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        resp = client.post(
            f"/api/v1/workspaces/{workspace_id}/sessions",
            headers={"Authorization": f"Bearer {token}"},
            json={"title": title},
        )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


def _count_turn_artifacts(
    admin_engine: Engine,
    *,
    workspace_id: str,
    identity_id: str,
    session_id: str,
    route: str,
    idempotency_key: str,
) -> dict[str, int]:
    with admin_engine.connect() as conn:
        idem_count = int(
            conn.execute(
                text(
                    "SELECT count(*) FROM public.idempotency_requests "
                    "WHERE workspace_id = :wid AND identity_id = :iid "
                    "AND route = :route AND idempotency_key = :key"
                ),
                {"wid": workspace_id, "iid": identity_id, "route": route, "key": idempotency_key},
            ).scalar_one()
        )
        turn_count = int(
            conn.execute(
                text("SELECT count(*) FROM public.turns WHERE session_id = :sid"),
                {"sid": session_id},
            ).scalar_one()
        )
        msg_count = int(
            conn.execute(
                text("SELECT count(*) FROM public.messages WHERE session_id = :sid"),
                {"sid": session_id},
            ).scalar_one()
        )
        event_count = int(
            conn.execute(
                text(
                    "SELECT count(*) FROM public.turn_events "
                    "WHERE turn_id IN (SELECT id FROM public.turns WHERE session_id = :sid)"
                ),
                {"sid": session_id},
            ).scalar_one()
        )
    return {
        "idempotency_requests": idem_count,
        "turns": turn_count,
        "messages": msg_count,
        "turn_events": event_count,
    }


def test_r01_concurrent_idempotent_turn_creation(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    snapshot_payload, expected_sha256 = load_locked_snapshot()
    expected_release = next(row for row in snapshot_payload["rows"] if row["id"] == RELEASE_PRIMARY_ID)

    op_a = principals["operator_a"]
    op_b = principals["operator_b"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            tok_b = login_operator(server.base_url, op_b["username"], op_b["password"])["access_token"]
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)

            route = TURN_CREATE_ROUTE_TEMPLATE
            idem_key = f"r01-{uuid4()}"
            prompt = expected_release["html_url"]
            payload = {"prompt": prompt, "release_id": RELEASE_PRIMARY_ID}

            barrier = threading.Barrier(2)

            def _send_post() -> tuple[int, dict[str, object]]:
                with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                    barrier.wait(timeout=10.0)
                    resp = client.post(
                        f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}/turns",
                        headers={
                            "Authorization": f"Bearer {tok_a}",
                            "Idempotency-Key": idem_key,
                        },
                        json=payload,
                    )
                    return resp.status_code, resp.json()

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: _send_post(), range(2)))

            (status_1, body_1), (status_2, body_2) = results
            assert status_1 == 202, body_1
            assert status_2 == 202, body_2
            assert body_1["turn_id"] == body_2["turn_id"]
            assert body_1["status"] == "queued"
            assert body_2["status"] == "queued"
            assert body_1["revision"] == 1
            assert body_1["lease_epoch"] == 0
            assert body_1["payload_sha256"] == body_2["payload_sha256"]
            assert body_1["mode"] == "direct_lookup_no_ai"
            assert body_1["source_kind"] == "public_github_release"
            assert body_1["source_release_id"] == RELEASE_PRIMARY_ID
            assert body_1["snapshot_sha256"] == expected_sha256
            assert body_1["ai_used"] is False

            turn_id = str(body_1["turn_id"])

            # Independent PostgreSQL verification: exactly 1 row in each table (queued event seq=1).
            counts_before_restart = _count_turn_artifacts(
                db_admin_engine,
                workspace_id=ws_alpha,
                identity_id=op_a["identity_id"],
                session_id=session_id,
                route=route,
                idempotency_key=idem_key,
            )
            assert counts_before_restart == {
                "idempotency_requests": 1,
                "turns": 1,
                "messages": 1,
                "turn_events": 1,
            }

            # Start a real OS WorkerProcess to process the queued turn to completed.
            with WorkerProcess():
                turn_data = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_id,
                    {"completed"},
                    timeout=25.0,
                )
            assert turn_data["id"] == turn_id
            assert turn_data["status"] == "completed"
            assert turn_data["ai_used"] is False
            assert turn_data["mode"] == "direct_lookup_no_ai"
            assert turn_data["snapshot_sha256"] == expected_sha256
            assert turn_data["result_json"]["release"] == expected_release
            assert turn_data["result_json"]["ai_used"] is False
            assert len(turn_data["messages"]) == 1
            assert turn_data["messages"][0]["content"] == prompt

            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                # GET turn by unrelated operator_b must return 404 with no leak.
                get_b = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/turns/{turn_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
                assert get_b.status_code == 404
                assert expected_release["tag_name"] not in get_b.text
                assert prompt not in get_b.text

            # Restart real uvicorn API process and replay the exact same request & key.
            server.restart(wait_ready=True)
            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                replay = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}/turns",
                    headers={
                        "Authorization": f"Bearer {tok_a}",
                        "Idempotency-Key": idem_key,
                    },
                    json=payload,
                )
                assert replay.status_code == 202, replay.text
                assert replay.json()["turn_id"] == turn_id
                assert replay.json()["status"] == "queued"
                assert replay.json()["payload_sha256"] == body_1["payload_sha256"]

                # GET turn after restart still returns completed release data.
                get_a_after = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/turns/{turn_id}",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
                assert get_a_after.status_code == 200, get_a_after.text
                assert get_a_after.json()["status"] == "completed"
                assert get_a_after.json()["result_json"]["release"] == expected_release

            counts_after_restart = _count_turn_artifacts(
                db_admin_engine,
                workspace_id=ws_alpha,
                identity_id=op_a["identity_id"],
                session_id=session_id,
                route=route,
                idempotency_key=idem_key,
            )
            assert counts_after_restart["idempotency_requests"] == 1
            from tests.runtime import record

            record(
                "R01", before=counts_before_restart, after=counts_after_restart, source_sha256=expected_sha256
            )
            assert counts_after_restart["turns"] == 1
            assert counts_after_restart["messages"] == 1
            assert counts_after_restart["turn_events"] == int(turn_data["last_event_seq"])
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"], op_b["identity_id"]],
        )


def test_r02_idempotency_key_conflict(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    from tests.runtime import approved_requests

    first, second = approved_requests("R02", 2)
    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_sessions: list[str] = []

    try:
        with UvicornServer(wait_ready=True) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            session_id = _create_session(server.base_url, ws_alpha, tok_a, source_title())
            created_sessions.append(session_id)

            route = TURN_CREATE_ROUTE_TEMPLATE
            idem_key = f"r02-{uuid4()}"
            with httpx.Client(base_url=server.base_url, timeout=15) as client:
                url = f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}/turns"
                headers = {
                    "Authorization": f"Bearer {tok_a}",
                    "Idempotency-Key": idem_key,
                    "Content-Type": "application/json",
                }
                original = client.post(url, headers=headers, content=first)
                assert original.status_code == 202
                original_turn_id = original.json()["turn_id"]
                original_digest = original.json()["payload_sha256"]
                conflict = client.post(url, headers=headers, content=second)
                assert conflict.status_code == 409
                assert conflict.json()["error_code"] == "IDEMPOTENCY_KEY_CONFLICT"
            assert _count_turn_artifacts(
                db_admin_engine,
                workspace_id=ws_alpha,
                identity_id=op_a["identity_id"],
                session_id=session_id,
                route=route,
                idempotency_key=idem_key,
            ) == {"idempotency_requests": 1, "turns": 1, "messages": 1, "turn_events": 1}
            with db_admin_engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT turn_id,payload_sha256 FROM idempotency_requests "
                        "WHERE workspace_id=:wid AND identity_id=:iid AND route=:route "
                        "AND idempotency_key=:key"
                    ),
                    {"wid": ws_alpha, "iid": op_a["identity_id"], "route": route, "key": idem_key},
                ).one()
                assert str(row.turn_id) == original_turn_id
                assert row.payload_sha256 == original_digest
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine, session_ids=created_sessions, identity_ids=[op_a["identity_id"]]
        )
