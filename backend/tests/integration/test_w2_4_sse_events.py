"""W2.4 + R09 integration tests: SSE streaming, Last-Event-ID reconnect, cursor validation, ACL."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import Engine, text
from tests.conftest import (
    UvicornServer,
    WorkerProcess,
    cleanup_sessions_and_tokens,
    login_operator,
    release_url,
    source_title,
    wait_for_turn_status,
)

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
                "Idempotency-Key": f"w2-4-{uuid4()}",
            },
            json={"prompt": prompt, "release_id": release_id},
        )
    assert resp.status_code == 202, resp.text
    return str(resp.json()["turn_id"])


def _parse_sse_block(lines: list[str]) -> dict[str, Any]:
    event_id: int | None = None
    event_type: str | None = None
    data_lines: list[str] = []
    for raw in lines:
        if raw.startswith("id:"):
            event_id = int(raw.split(":", 1)[1].strip())
        elif raw.startswith("event:"):
            event_type = raw.split(":", 1)[1].strip()
        elif raw.startswith("data:"):
            data_lines.append(raw.split(":", 1)[1].lstrip())
    payload = json.loads("\n".join(data_lines)) if data_lines else {}
    return {
        "id": event_id,
        "event": event_type,
        "data": payload,
    }


def _read_sse_events(
    base_url: str,
    url: str,
    *,
    headers: dict[str, str],
    max_committed: int | None = None,
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    received: list[dict[str, Any]] = []
    committed_count = 0
    with httpx.Client(base_url=base_url, timeout=timeout) as client:
        with client.stream("GET", url, headers=headers) as resp:
            assert resp.status_code == 200, f"SSE HTTP {resp.status_code}: {resp.read()!r}"
            assert "text/event-stream" in resp.headers.get("content-type", "")
            buffer: list[str] = []
            for line in resp.iter_lines():
                if line == "":
                    if buffer:
                        ev = _parse_sse_block(buffer)
                        buffer = []
                        if ev["event"] == "heartbeat":
                            assert ev["data"].get("committed") is False
                            continue
                        received.append(ev)
                        if ev["data"].get("committed") is True:
                            committed_count += 1
                        if max_committed is not None and committed_count >= max_committed:
                            return received
                elif not line.startswith(":"):
                    buffer.append(line)
            if buffer:
                ev = _parse_sse_block(buffer)
                if ev["event"] != "heartbeat":
                    received.append(ev)
    return received


def test_r09_sse_reconnect_last_event_id_and_acl(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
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
            turn_id = _create_turn(
                server.base_url,
                ws_alpha,
                session_id,
                tok_a,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            events_url = f"/api/v1/workspaces/{ws_alpha}/turns/{turn_id}/events"

            # 1. Stream first committed event (turn_queued, seq=1) then disconnect client.
            first_batch = _read_sse_events(
                server.base_url,
                events_url,
                headers={"Authorization": f"Bearer {tok_a}"},
                max_committed=1,
            )
            assert len(first_batch) == 1
            first_ev = first_batch[0]
            assert first_ev["id"] == 1
            assert first_ev["event"] == "turn_queued"
            assert first_ev["data"]["committed"] is True
            assert first_ev["data"]["seq"] == 1

            # 2. Run real WorkerProcess until turn finishes completed.
            with WorkerProcess():
                completed = wait_for_turn_status(
                    server.base_url,
                    tok_a,
                    ws_alpha,
                    turn_id,
                    {"completed"},
                    timeout=25.0,
                )
            assert completed["status"] == "completed"

            # 3. Reconnect with Last-Event-ID: 1 and verify exact 1-to-1 match with DB events > 1.
            replayed_after_1 = _read_sse_events(
                server.base_url,
                events_url,
                headers={
                    "Authorization": f"Bearer {tok_a}",
                    "Last-Event-ID": str(first_ev["id"]),
                },
            )
            with db_admin_engine.connect() as conn:
                db_events_after_1 = (
                    conn.execute(
                        text(
                            "SELECT seq, event_type FROM public.turn_events "
                            "WHERE turn_id = :tid AND seq > 1 ORDER BY seq ASC"
                        ),
                        {"tid": turn_id},
                    )
                    .mappings()
                    .all()
                )
                db_events_all = (
                    conn.execute(
                        text(
                            "SELECT seq, event_type FROM public.turn_events "
                            "WHERE turn_id = :tid ORDER BY seq ASC"
                        ),
                        {"tid": turn_id},
                    )
                    .mappings()
                    .all()
                )

            assert len(db_events_after_1) >= 3
            assert [(ev["id"], ev["event"]) for ev in replayed_after_1] == [
                (int(row["seq"]), str(row["event_type"])) for row in db_events_after_1
            ]
            assert all(ev["data"]["committed"] is True for ev in replayed_after_1)

            # 4. Reconnect with Last-Event-ID: 0 and verify exact match with ALL events 1..N.
            replayed_all = _read_sse_events(
                server.base_url,
                events_url,
                headers={
                    "Authorization": f"Bearer {tok_a}",
                    "Last-Event-ID": "0",
                },
            )
            assert [(ev["id"], ev["event"]) for ev in replayed_all] == [
                (int(row["seq"]), str(row["event_type"])) for row in db_events_all
            ]
            assert all(ev["data"]["committed"] is True for ev in replayed_all)

            # 5. Negative ACL: operator_b gets 404 immediately with 0 SSE event bytes leaked.
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                unauth_resp = client.get(
                    events_url,
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
                assert unauth_resp.status_code == 404
                assert "event:" not in unauth_resp.text
                assert "turn_queued" not in unauth_resp.text
                assert "turn_completed" not in unauth_resp.text

                snapshot = client.get(
                    events_url.removesuffix("/events"), headers={"Authorization": f"Bearer {tok_a}"}
                ).json()
                applied = {}
                for event in first_batch + replayed_after_1 + replayed_all:
                    if event["id"] not in applied:
                        assert event["id"] == len(applied) + 1
                        applied[event["id"]] = event["data"]
                    else:
                        assert applied[event["id"]] == event["data"]
                from tests.runtime import record

                record("R09", seq=list(applied), cursor=first_ev["id"], revision=snapshot["revision"])
                assert len(applied) == snapshot["last_event_seq"]
                assert applied[len(applied)]["to_status"] == snapshot["status"]
                assert applied[len(applied)]["revision"] == snapshot["revision"]
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"], op_b["identity_id"]],
        )


@pytest.mark.parametrize("revocation", ["token", "membership"])
def test_active_stream_closes_on_revocation(revocation, db_admin_engine, principals):
    from tests.conftest import create_temp_member

    from app.core.security import hash_token

    op = principals["operator_a"]
    ws = op["workspace_id"]
    member = create_temp_member(db_admin_engine, workspace_id=ws, role="reader", username_prefix="stream")
    sessions = []
    try:
        with UvicornServer(wait_ready=True) as server:
            owner = login_operator(server.base_url, op["username"], op["password"])["access_token"]
            reader = login_operator(server.base_url, member["username"], member["password"])["access_token"]
            session = _create_session(server.base_url, ws, owner, source_title())
            sessions.append(session)
            turn = _create_turn(
                server.base_url,
                ws,
                session,
                owner,
                prompt=release_url(RELEASE_PRIMARY_ID),
                release_id=RELEASE_PRIMARY_ID,
            )
            target = f"/api/v1/workspaces/{ws}/turns/{turn}/events"
            with httpx.Client(base_url=server.base_url, timeout=8) as client:
                headers = {"Authorization": f"Bearer {reader}"}
                with client.stream("GET", target, headers=headers) as stream:
                    assert stream.status_code == 200
                    lines = stream.iter_lines()
                    first = []
                    for line in lines:
                        if not line:
                            break
                        first.append(line)
                    assert _parse_sse_block(first)["event"] == "turn_queued"
                    with db_admin_engine.begin() as conn:
                        if revocation == "token":
                            changed = conn.execute(
                                text(
                                    "UPDATE auth_tokens SET revoked_at=clock_timestamp() "
                                    "WHERE token_hash=:digest"
                                ),
                                {"digest": hash_token(reader)},
                            )
                        else:
                            changed = conn.execute(
                                text(
                                    "UPDATE memberships SET revoked_at=clock_timestamp() "
                                    "WHERE workspace_id=:w AND identity_id=:i"
                                ),
                                {"w": ws, "i": member["identity_id"]},
                            )
                        assert changed.rowcount == 1
                    assert not any(line.startswith("id:") for line in lines)
                assert client.get(target, headers=headers).status_code == (
                    401 if revocation == "token" else 404
                )
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=sessions,
            identity_ids=[op["identity_id"]],
            temp_identity_ids=[member["identity_id"]],
        )
