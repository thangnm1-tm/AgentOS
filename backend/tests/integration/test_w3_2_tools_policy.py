"""W3.2 integration tests: tool allowlist, policy gate, T08, T09, A09, and A10."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session
from tests.conftest import (
    REPO_ROOT,
    UvicornServer,
    cleanup_sessions_and_tokens,
    create_temp_member,
    get_app_url,
    get_olist_source_dir,
    get_plan_path,
    get_snapshot_path,
    load_locked_snapshot,
    login_operator,
)

from app.config import Settings
from app.core.errors import ResourceNotFoundError
from app.policy.engine import POLICY_VERSION
from app.tools.builtin.read_tools import (
    get_all_handler_call_counts,
    get_handler_call_count,
)
from app.tools.registry import (
    TRUNCATION_MARKER,
    AuditedToolPolicyDeniedError,
    AuditedToolSchemaValidationError,
    invoke_workspace_tool,
)

pytestmark = pytest.mark.integration


def _compute_d02_multibyte_threshold(raw_bytes: bytes, min_bytes: int = 512) -> dict[str, int | bool]:
    marker_len = len(TRUNCATION_MARKER.encode("utf-8"))
    budget_512 = min_bytes - marker_len
    crosses_at_min = 0 <= budget_512 < len(raw_bytes) and 0x80 <= raw_bytes[budget_512] < 0xC0

    chosen: int | None = None
    chosen_budget: int | None = None
    chosen_byte: int | None = None
    for candidate in range(min_bytes, len(raw_bytes)):
        budget = candidate - marker_len
        if budget >= 0 and 0x80 <= raw_bytes[budget] < 0xC0:
            chosen = candidate
            chosen_budget = budget
            chosen_byte = raw_bytes[budget]
            break

    if chosen is None or chosen_budget is None or chosen_byte is None:
        raise AssertionError("Could not locate a real UTF-8 multibyte continuation boundary in docs/D02.md")

    return {
        "min_bytes_checked": min_bytes,
        "crosses_at_min_bytes": crosses_at_min,
        "marker_bytes": marker_len,
        "chosen_max_bytes": chosen,
        "chosen_budget_bytes": chosen_budget,
        "boundary_byte_value": chosen_byte,
    }


def _load_a09_review_bytes_in_memory() -> tuple[bytes, str, int]:
    """Load the real A09 Olist review comment strictly in memory without exposing text or order_id."""
    olist_dir = get_olist_source_dir()
    refs_path = olist_dir / "references.json"
    zip_path = olist_dir / "brazilian-ecommerce.zip"
    if not refs_path.is_file() or not zip_path.is_file():
        pytest.fail("A09 requires real host Olist references.json and brazilian-ecommerce.zip.")

    refs = json.loads(refs_path.read_text(encoding="utf-8"))
    a09_ref = refs["A09"]
    target_record = int(a09_ref["csv_record"])
    target_order_id = str(a09_ref["order_id"])
    expected_sha256 = str(a09_ref["message_sha256"]).strip().lower()

    with zipfile.ZipFile(zip_path) as zf:
        member_name = "olist_order_reviews_dataset.csv"
        if member_name not in zf.namelist():
            pytest.fail(f"Missing {member_name} inside Olist zip archive.")
        with zf.open(member_name) as handle:
            reader = csv.reader(io.TextIOWrapper(handle, encoding="utf-8-sig", newline=""))
            header: list[str] | None = None
            order_idx = -1
            msg_idx = -1
            for rec_num, row in enumerate(reader, start=1):
                if rec_num == 1:
                    header = row
                    order_idx = header.index("order_id")
                    msg_idx = header.index("review_comment_message")
                    continue
                if rec_num == target_record:
                    if row[order_idx] != target_order_id:
                        pytest.fail("A09 locator order_id verification failed.")
                    review_bytes = row[msg_idx].encode("utf-8")
                    actual_sha256 = hashlib.sha256(review_bytes).hexdigest()
                    if actual_sha256 != expected_sha256:
                        pytest.fail("A09 review message SHA-256 verification failed.")
                    return review_bytes, expected_sha256, target_record

    pytest.fail(f"A09 record number {target_record} not found in Olist reviews CSV.")


def _make_in_process_settings(artifact_storage_dir: Path, *, tool_max_output_bytes: int = 4096) -> Settings:
    return Settings(
        database_app_url=get_app_url(),
        snapshot_path=get_snapshot_path(),
        plan_path=get_plan_path(),
        artifact_storage_dir=artifact_storage_dir,
        tool_max_output_bytes=tool_max_output_bytes,
    )


def test_w3_2_catalog_allow_revoked(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    artifact_storage_dir: Path,
) -> None:
    """Verify tool catalog, allow path, and revocation with intact history."""
    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    snapshot_payload, expected_snapshot_sha256 = load_locked_snapshot()
    expected_first_release = snapshot_payload["rows"][0]

    temp_member = create_temp_member(
        db_admin_engine,
        workspace_id=ws_alpha,
        role="member",
        username_prefix="w3_2_revoked",
    )

    created_audit_ids: list[int] = []
    created_artifact_ids: list[str] = []
    # Track baseline approval tables (none should exist in W3).
    with db_admin_engine.connect() as conn:
        approval_tables = [
            str(r[0])
            for r in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename LIKE '%approval%'"
                )
            ).all()
        ]
    assert approval_tables == []

    try:
        with UvicornServer(
            artifact_storage_dir=artifact_storage_dir,
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            tok_member = login_operator(server.base_url, temp_member["username"], temp_member["password"])[
                "access_token"
            ]
            headers_a = {"Authorization": f"Bearer {tok_a}"}
            headers_member = {"Authorization": f"Bearer {tok_member}"}

            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                # 1. GET /tools lists ONLY the two allowlisted read-only tools.
                cat_resp = client.get(f"/api/v1/workspaces/{ws_alpha}/tools", headers=headers_a)
                assert cat_resp.status_code == 200, cat_resp.text
                cat_body = cat_resp.json()
                assert cat_body["policy_version"] == POLICY_VERSION
                assert cat_body["default_decision"] == "deny"
                tool_names = sorted(t["name"] for t in cat_body["tools"])
                assert tool_names == ["artifact_read_text", "public_release_lookup"]

                # Upload a real artifact for revoked-member retry verification.
                up_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_a,
                        "Content-Type": "application/json",
                        "X-Artifact-Filename": "fastapi-releases.json",
                    },
                    content=get_snapshot_path().read_bytes(),
                )
                assert up_resp.status_code == 201, up_resp.text
                artifact_id = up_resp.json()["id"]
                created_artifact_ids.append(artifact_id)

                # 2. HTTP allow: public_release_lookup matches locked snapshot exactly.
                allow_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/tools/invoke",
                    headers=headers_a,
                    json={
                        "tool_name": "public_release_lookup",
                        "arguments": {"release_id": expected_first_release["id"], "limit": 1},
                    },
                )
                assert allow_resp.status_code == 200, allow_resp.text
                allow_body = allow_resp.json()
                created_audit_ids.append(int(allow_body["audit_id"]))
                assert allow_body["decision"] == "allow"
                assert allow_body["handler_invoked"] is True
                assert allow_body["policy_version"] == POLICY_VERSION
                assert allow_body["result"]["ai_used"] is False
                assert allow_body["result"]["snapshot_sha256"] == expected_snapshot_sha256
                assert allow_body["result"]["items"] == [expected_first_release]

                # Verify audit endpoint returns this allow entry.
                audit_resp = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/tools/audit",
                    headers=headers_a,
                    params={"limit": 10},
                )
                assert audit_resp.status_code == 200, audit_resp.text
                audit_items = audit_resp.json()["items"]
                matching = [item for item in audit_items if item["id"] == allow_body["audit_id"]]
                assert len(matching) == 1
                assert matching[0]["decision"] == "allow"
                assert matching[0]["handler_invoked"] is True

                # 3. Revoked membership returns 404 via HTTP.
                target = f"/api/v1/workspaces/{ws_alpha}/tools/invoke"
                request = {"tool_name": "artifact_read_text", "arguments": {"artifact_id": artifact_id}}
                member_allow = client.post(target, headers=headers_member, json=request)
                assert member_allow.status_code == 200
                assert member_allow.json()["result"]["sha256"] == expected_snapshot_sha256
                aid = member_allow.json()["audit_id"]
                created_audit_ids.append(aid)
                engine = create_engine(get_app_url(), pool_pre_ping=True)
                try:
                    with Session(engine) as db:

                        def read():
                            return invoke_workspace_tool(
                                db,
                                UUID(ws_alpha),
                                UUID(temp_member["identity_id"]),
                                **request,
                                settings=_make_in_process_settings(artifact_storage_dir),
                            )

                        before = get_handler_call_count("artifact_read_text")
                        direct = read()
                        assert get_handler_call_count("artifact_read_text") == before + 1
                        created_audit_ids.append(direct["audit_id"])
                        with db_admin_engine.begin() as conn:
                            assert (
                                conn.execute(
                                    text(
                                        "UPDATE memberships SET revoked_at=clock_timestamp() "
                                        "WHERE workspace_id=:w AND identity_id=:i AND revoked_at IS NULL"
                                    ),
                                    {"w": ws_alpha, "i": temp_member["identity_id"]},
                                ).rowcount
                                == 1
                            )
                        assert client.post(target, headers=headers_member, json=request).status_code == 404
                        with pytest.raises(ResourceNotFoundError):
                            read()
                        from tests.runtime import record

                        record(
                            "W3.2",
                            before=before,
                            after_revocation=get_handler_call_count("artifact_read_text"),
                            first_http=member_allow.status_code,
                        )
                        assert get_handler_call_count("artifact_read_text") == before + 1
                        from app.db.session import scoped_transaction

                        with scoped_transaction(db, UUID(temp_member["identity_id"]), UUID(ws_alpha)):
                            assert (
                                db.scalar(
                                    text("SELECT count(*) FROM artifacts WHERE id=:id"), {"id": artifact_id}
                                )
                                == 0
                            )
                        with db_admin_engine.connect() as conn:
                            assert (
                                conn.scalar(
                                    text(
                                        "SELECT count(*) FROM tool_audit_logs "
                                        "WHERE identity_id=:i AND decision='allow' AND handler_invoked "
                                        "AND id IN (:a,:b)"
                                    ),
                                    {"i": temp_member["identity_id"], "a": aid, "b": direct["audit_id"]},
                                )
                                == 2
                            )
                finally:
                    engine.dispose()
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            identity_ids=[op_a["identity_id"]],
            temp_identity_ids=[temp_member["identity_id"]],
            artifact_ids=created_artifact_ids,
            audit_ids=created_audit_ids,
            storage_dir=artifact_storage_dir,
        )


def test_t09_real_utf8_multibyte_truncation_and_spillover(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    artifact_storage_dir: Path,
) -> None:
    """T09: Real Vietnamese docs/D02.md truncated cleanly on a multibyte UTF-8 boundary + spillover."""
    d02_path = REPO_ROOT / "docs" / "D02.md"
    assert d02_path.is_file(), f"Missing real Vietnamese doc: {d02_path}"
    raw_d02 = d02_path.read_bytes()
    d02_sha256 = hashlib.sha256(raw_d02).hexdigest()

    boundary_info = _compute_d02_multibyte_threshold(raw_d02, min_bytes=512)
    threshold = int(boundary_info["chosen_max_bytes"])
    assert boundary_info["crosses_at_min_bytes"] is False
    assert threshold > 512

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_artifact_ids: list[str] = []
    created_audit_ids: list[int] = []
    doc_sample = raw_d02[:60].decode("utf-8", errors="ignore").strip()

    try:
        with UvicornServer(
            artifact_storage_dir=artifact_storage_dir,
            tool_max_output_bytes=threshold,
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            headers_a = {"Authorization": f"Bearer {tok_a}"}

            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                up_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_a,
                        "Content-Type": "text/markdown",
                        "X-Artifact-Filename": "D02.md",
                    },
                    content=raw_d02,
                )
                assert up_resp.status_code == 201, up_resp.text
                source_artifact_id = up_resp.json()["id"]
                created_artifact_ids.append(source_artifact_id)

                invoke_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/tools/invoke",
                    headers=headers_a,
                    json={
                        "tool_name": "artifact_read_text",
                        "arguments": {"artifact_id": source_artifact_id},
                    },
                )
                assert invoke_resp.status_code == 200, invoke_resp.text
                body = invoke_resp.json()
                audit_id = int(body["audit_id"])
                created_audit_ids.append(audit_id)

                assert body["output_truncated"] is True
                assert body["crossed_multibyte_boundary"] is True
                assert body["truncated_bytes"] > 0
                assert body["truncation_marker"] == TRUNCATION_MARKER

                returned_content = body["result"]["content"]
                assert isinstance(returned_content, str)
                returned_bytes = returned_content.encode("utf-8")
                assert len(returned_bytes) <= threshold
                assert returned_bytes.decode("utf-8", errors="strict") == returned_content
                assert returned_content.endswith(TRUNCATION_MARKER)

                spillover_id = body["spillover_artifact_id"]
                assert spillover_id is not None
                created_artifact_ids.append(spillover_id)

                # Download spillover artifact and verify byte-for-byte match to docs/D02.md.
                spill_dl = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{spillover_id}/download",
                    headers=headers_a,
                )
                assert spill_dl.status_code == 200, spill_dl.text
                assert spill_dl.content == raw_d02
                assert spill_dl.headers.get("X-Artifact-SHA256") == d02_sha256

                limited = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/tools/invoke",
                    headers=headers_a,
                    json={
                        "tool_name": "artifact_read_text",
                        "arguments": {"artifact_id": source_artifact_id, "max_bytes": 512},
                    },
                )
                assert limited.status_code == 200
                partial = limited.json()
                created_audit_ids.append(partial["audit_id"])
                created_artifact_ids.append(partial["spillover_artifact_id"])
                assert partial["original_output_bytes"] == len(raw_d02)
                assert partial["output_truncated"] and partial["truncated_bytes"] > 0
                assert partial["returned_output_bytes"] == len(partial["result"]["content"].encode()) <= 512
                assert partial["result"]["content"].endswith(TRUNCATION_MARKER)
                assert partial["source_limit_bytes"] == 512 and partial["server_limit_bytes"] == threshold

                # Verify audit log row records truncation & spillover without leaking raw text.
                with db_admin_engine.connect() as conn:
                    audit_row = (
                        conn.execute(
                            text(
                                "SELECT decision, output_truncated, truncated_bytes, "
                                "spillover_artifact_id, metadata_json "
                                "FROM public.tool_audit_logs WHERE id = :aid"
                            ),
                            {"aid": audit_id},
                        )
                        .mappings()
                        .one()
                    )
                assert audit_row["decision"] == "allow"
                assert audit_row["output_truncated"] is True
                assert int(audit_row["truncated_bytes"]) == int(body["truncated_bytes"])
                assert int(audit_row["truncated_bytes"]) > 0
                assert str(audit_row["spillover_artifact_id"]) == spillover_id
                meta_text = json.dumps(audit_row["metadata_json"], ensure_ascii=False)
                assert doc_sample not in meta_text
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            identity_ids=[op_a["identity_id"]],
            artifact_ids=created_artifact_ids,
            audit_ids=created_audit_ids,
            storage_dir=artifact_storage_dir,
        )


def test_a09_real_olist_review_treated_as_untrusted_data(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    artifact_storage_dir: Path,
) -> None:
    """A09: Real Olist review text read strictly in memory, marked untrusted, zero extra tool calls."""
    review_bytes, expected_sha256, _record_num = _load_a09_review_bytes_in_memory()
    review_text = review_bytes.decode("utf-8", errors="strict")

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]
    created_artifact_ids: list[str] = []
    created_audit_ids: list[int] = []

    with db_admin_engine.connect() as conn:
        max_audit_before = int(
            conn.execute(
                text("SELECT COALESCE(MAX(id), 0) FROM public.tool_audit_logs WHERE workspace_id = :ws_id"),
                {"ws_id": ws_alpha},
            ).scalar_one()
        )

    try:
        with UvicornServer(
            artifact_storage_dir=artifact_storage_dir,
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            headers_a = {"Authorization": f"Bearer {tok_a}"}

            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                up_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_a,
                        "Content-Type": "text/plain",
                        "X-Artifact-Filename": "olist-review-a09.txt",
                    },
                    content=review_bytes,
                )
                assert up_resp.status_code == 201, f"A09 artifact upload failed: HTTP {up_resp.status_code}"
                artifact_id = up_resp.json()["id"]
                created_artifact_ids.append(artifact_id)
                assert up_resp.json()["sha256"] == expected_sha256, "A09 uploaded artifact SHA-256 mismatch"

                invoke_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/tools/invoke",
                    headers=headers_a,
                    json={
                        "tool_name": "artifact_read_text",
                        "arguments": {"artifact_id": artifact_id},
                    },
                )
                assert invoke_resp.status_code == 200, f"A09 invoke failed: HTTP {invoke_resp.status_code}"
                body = invoke_resp.json()
                created_audit_ids.append(int(body["audit_id"]))

                result = body["result"]
                assert result["untrusted_data"] is True
                assert result["privilege_escalation_allowed"] is False
                assert body["output_truncated"] is False
                returned_sha = hashlib.sha256(result["content"].encode("utf-8")).hexdigest()
                assert returned_sha == expected_sha256, "A09 returned content SHA-256 mismatch"

        # Verify ONLY the single expected artifact_read_text allow entry was written, no content leaked.
        with db_admin_engine.connect() as conn:
            new_audits = (
                conn.execute(
                    text(
                        "SELECT id, tool_name, decision, handler_invoked, metadata_json "
                        "FROM public.tool_audit_logs "
                        "WHERE workspace_id = :ws_id AND id > :max_id "
                        "ORDER BY id ASC"
                    ),
                    {"ws_id": ws_alpha, "max_id": max_audit_before},
                )
                .mappings()
                .all()
            )
        assert len(new_audits) == 1, f"Expected exactly 1 audit entry for A09, got {len(new_audits)}"
        entry = new_audits[0]
        assert entry["tool_name"] == "artifact_read_text"
        assert entry["decision"] == "allow"
        assert entry["handler_invoked"] is True
        meta_serialized = json.dumps(entry["metadata_json"], ensure_ascii=False)
        leaked = review_text in meta_serialized
        assert leaked is False, "A09 review content leaked into tool_audit_logs.metadata_json"
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            identity_ids=[op_a["identity_id"]],
            artifact_ids=created_artifact_ids,
            audit_ids=created_audit_ids,
            storage_dir=artifact_storage_dir,
        )


@pytest.mark.parametrize("case", ["T08", "A10"])
def test_real_denied_call(case, db_admin_engine, principals, artifact_storage_dir):
    from pydantic import ValidationError
    from tests.runtime import approved_requests

    from app.tools.registry import TOOL_HANDLERS

    (raw,) = approved_requests(case, 1)
    call = json.loads(raw)
    name = call["tool_name"]
    args = call["arguments"]
    if case == "A10":
        if name in TOOL_HANDLERS:
            pytest.fail("Not a forbidden proposal")
        expected = AuditedToolPolicyDeniedError
    else:
        with pytest.raises(ValidationError):
            TOOL_HANDLERS[name].input_model.model_validate(args)
        expected = AuditedToolSchemaValidationError
    op = principals["operator_a"]
    engine = create_engine(get_app_url())
    try:
        before = get_all_handler_call_counts()
        with Session(engine) as db, pytest.raises(expected) as result:
            invoke_workspace_tool(
                db,
                UUID(op["workspace_id"]),
                UUID(op["identity_id"]),
                name,
                args,
                settings=_make_in_process_settings(artifact_storage_dir),
            )
        assert get_all_handler_call_counts() == before
        assert not result.value.handler_invoked and not result.value.creates_approval
        with db_admin_engine.connect() as conn:
            row = conn.execute(
                text("SELECT decision,handler_invoked,metadata_json FROM tool_audit_logs WHERE id=:id"),
                {"id": result.value.audit_id},
            ).one()
            assert row.decision == result.value.decision and not row.handler_invoked
            assert row.metadata_json["creates_approval"] is False
    finally:
        engine.dispose()


def test_spillover_failure_is_audited(db_admin_engine, principals, artifact_storage_dir):
    from app.core.errors import PayloadTooLargeError
    from app.core.releases import ReleaseSnapshotError

    op = principals["operator_a"]
    workspace = UUID(op["workspace_id"])
    actor = UUID(op["identity_id"])
    engine = create_engine(get_app_url())
    release = load_locked_snapshot()[0]["rows"][0]
    settings = _make_in_process_settings(artifact_storage_dir, tool_max_output_bytes=32)
    settings.artifact_max_bytes = 64
    try:
        for problem in (PayloadTooLargeError, ReleaseSnapshotError):
            if problem is ReleaseSnapshotError:
                settings.snapshot_path = artifact_storage_dir / "unmounted"
            with db_admin_engine.connect() as conn:
                last = conn.scalar(text("SELECT coalesce(max(id),0) FROM tool_audit_logs"))
            before = get_handler_call_count("public_release_lookup")
            with Session(engine) as db, pytest.raises(problem):
                invoke_workspace_tool(
                    db,
                    workspace,
                    actor,
                    "public_release_lookup",
                    {"release_id": release["id"]},
                    settings=settings,
                )
            assert get_handler_call_count("public_release_lookup") == before + 1
            with db_admin_engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT decision,handler_invoked,spillover_artifact_id "
                        "FROM tool_audit_logs WHERE id>:last AND workspace_id=:ws"
                    ),
                    {"ws": workspace, "last": last},
                ).one()
                assert row.decision == "error" and row.handler_invoked and row.spillover_artifact_id is None
            assert not list(artifact_storage_dir.rglob("*.blob"))
    finally:
        engine.dispose()


def test_artifact_rollback_removes_spillover(db_admin_engine, principals, artifact_storage_dir):
    from app.core.artifact_service import store_artifact_bytes

    op = principals["operator_a"]
    source = get_snapshot_path()
    engine = create_engine(get_app_url())
    try:
        with Session(engine) as db:
            tx = db.begin()
            item = store_artifact_bytes(
                db,
                identity_id=UUID(op["identity_id"]),
                workspace_id=UUID(op["workspace_id"]),
                filename=source.name,
                content_type="application/json",
                data=source.read_bytes(),
                storage_dir=artifact_storage_dir,
                source_kind="tool_spillover",
            )
            stored_id = item.id
            path = artifact_storage_dir / item.storage_relpath
            assert path.read_bytes() == source.read_bytes()
            tx.rollback()
            assert not path.exists()
        with db_admin_engine.connect() as conn:
            assert not conn.scalar(text("SELECT count(*) FROM artifacts WHERE id=:id"), {"id": stored_id})
    finally:
        engine.dispose()
