"""W1.2 integration tests: workspace isolation, FORCE RLS, and single-connection pool reuse."""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session
from tests.conftest import (
    UvicornServer,
    cleanup_sessions_and_tokens,
    get_app_url,
    login_operator,
    source_title,
)

from app.db.models import ChatSession
from app.db.session import scoped_transaction

pytestmark = pytest.mark.integration


def test_w1_2_identity_scope_isolation_and_single_pool_reuse(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
) -> None:
    op_a = principals["operator_a"]
    op_b = principals["operator_b"]
    ws_alpha = op_a["workspace_id"]
    ws_beta = op_b["workspace_id"]

    created_sessions: list[str] = []
    session_marker = source_title()
    session_title = session_marker

    try:
        # Force single pooled connection so consecutive requests reuse the exact same PG backend.
        with UvicornServer(
            extra_env={"AGENTOS_DB_POOL_SIZE": "1", "AGENTOS_DB_MAX_OVERFLOW": "0"},
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            tok_b = login_operator(server.base_url, op_b["username"], op_b["password"])["access_token"]
            headers_a = {"Authorization": f"Bearer {tok_a}"}
            headers_b = {"Authorization": f"Bearer {tok_b}"}

            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                create_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/sessions",
                    headers=headers_a,
                    json={"title": session_title},
                )
                assert create_resp.status_code == 201, create_resp.text
                created = create_resp.json()
                session_id = created["id"]
                created_sessions.append(session_id)
                assert created["workspace_id"] == ws_alpha
                assert created["created_by_identity_id"] == op_a["identity_id"]
                assert created["title"] == session_title

                # Positive read by operator_a.
                get_a = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}",
                    headers=headers_a,
                )
                assert get_a.status_code == 200, get_a.text
                assert get_a.json()["id"] == session_id
                assert get_a.json()["title"] == session_title

                # Negative read by operator_b immediately reusing the single pooled connection.
                get_b_cross = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}",
                    headers=headers_b,
                )
                assert get_b_cross.status_code == 404
                assert session_marker not in get_b_cross.text
                assert session_id not in get_b_cross.text

                # Negative read by operator_b under own workspace ID with foreign session ID.
                get_b_own_ws = client.get(
                    f"/api/v1/workspaces/{ws_beta}/sessions/{session_id}",
                    headers=headers_b,
                )
                assert get_b_own_ws.status_code == 404
                assert session_marker not in get_b_own_ws.text

            # Verify persistence across a real API process restart.
            server.restart(wait_ready=True)
            with httpx.Client(base_url=server.base_url, timeout=10.0) as client:
                get_a_after = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}",
                    headers=headers_a,
                )
                assert get_a_after.status_code == 200
                assert get_a_after.json()["id"] == session_id
                assert get_a_after.json()["title"] == session_title
                assert get_a_after.json()["workspace_id"] == ws_alpha

                get_b_after = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/sessions/{session_id}",
                    headers=headers_b,
                )
                assert get_b_after.status_code == 404
                assert session_marker not in get_b_after.text

        # Direct PostgreSQL check via admin engine (independent DB confirmation).
        with db_admin_engine.connect() as conn:
            admin_row = (
                conn.execute(
                    text(
                        "SELECT id, workspace_id, created_by_identity_id, title "
                        "FROM public.sessions WHERE id = :sid"
                    ),
                    {"sid": session_id},
                )
                .mappings()
                .first()
            )
        assert admin_row is not None
        assert str(admin_row["workspace_id"]) == ws_alpha
        assert str(admin_row["created_by_identity_id"]) == op_a["identity_id"]
        assert admin_row["title"] == session_title

        # Direct RLS check as least-privilege role agentos_app reusing ONE backend connection.
        app_engine = create_engine(
            get_app_url(),
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
            future=True,
        )
        try:
            pids: list[int] = []
            with Session(app_engine) as db_sess:
                with scoped_transaction(db_sess, UUID(op_a["identity_id"]), UUID(ws_alpha)):
                    pids.append(int(db_sess.execute(text("SELECT pg_backend_pid()")).scalar_one()))
                    rows_a = db_sess.scalars(
                        select(ChatSession).where(ChatSession.id == UUID(session_id))
                    ).all()
                    assert len(rows_a) == 1

                with scoped_transaction(db_sess, UUID(op_b["identity_id"]), UUID(ws_beta)):
                    pids.append(int(db_sess.execute(text("SELECT pg_backend_pid()")).scalar_one()))
                    rows_b_own = db_sess.scalars(
                        select(ChatSession).where(ChatSession.id == UUID(session_id))
                    ).all()
                    assert rows_b_own == []

                with scoped_transaction(db_sess, UUID(op_b["identity_id"]), UUID(ws_alpha)):
                    pids.append(int(db_sess.execute(text("SELECT pg_backend_pid()")).scalar_one()))
                    rows_b_cross = db_sess.scalars(
                        select(ChatSession).where(ChatSession.id == UUID(session_id))
                    ).all()
                    assert rows_b_cross == []

                with db_sess.begin():
                    pids.append(int(db_sess.execute(text("SELECT pg_backend_pid()")).scalar_one()))
                    rows_unscoped = db_sess.scalars(
                        select(ChatSession).where(ChatSession.id == UUID(session_id))
                    ).all()
                    assert rows_unscoped == []

            assert len(set(pids)) == 1, f"Expected single reused PG backend PID, saw {pids}"
        finally:
            app_engine.dispose()
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            session_ids=created_sessions,
            identity_ids=[op_a["identity_id"], op_b["identity_id"]],
        )
