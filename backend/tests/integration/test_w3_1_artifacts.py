"""W3.1 integration tests: immutable artifacts, isolation, MIME/path safety, T07, and DB grants."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from uuid import UUID

import httpx
import psycopg.errors
import pytest
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from tests.conftest import (
    UvicornServer,
    cleanup_sessions_and_tokens,
    create_temp_member,
    get_app_url,
    get_olist_source_dir,
    get_snapshot_path,
    get_worker_url,
    login_operator,
)

from app.db.models import Artifact
from app.db.session import scoped_transaction

pytestmark = pytest.mark.integration


def _iter_file_chunks(path: Path, chunk_size: int = 4096) -> Iterator[bytes]:
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            yield chunk


def _count_artifact_files(storage_dir: Path) -> tuple[list[Path], list[Path]]:
    blobs = sorted(storage_dir.rglob("*.blob"))
    parts = sorted(storage_dir.rglob("*.part"))
    return blobs, parts


def test_w3_1_artifact_upload_download_isolation_mime_and_traversal(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    artifact_storage_dir: Path,
) -> None:
    op_a = principals["operator_a"]
    op_b = principals["operator_b"]
    ws_alpha = op_a["workspace_id"]
    ws_beta = op_b["workspace_id"]

    snapshot_path = get_snapshot_path()
    assert snapshot_path.is_file(), f"Locked snapshot missing: {snapshot_path}"
    original_bytes = snapshot_path.read_bytes()
    expected_sha256 = hashlib.sha256(original_bytes).hexdigest()

    reader_a = create_temp_member(
        db_admin_engine,
        workspace_id=ws_alpha,
        role="reader",
        username_prefix="w3_1_reader",
    )

    created_artifact_ids: list[str] = []
    try:
        with UvicornServer(
            artifact_storage_dir=artifact_storage_dir,
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            tok_b = login_operator(server.base_url, op_b["username"], op_b["password"])["access_token"]
            tok_reader = login_operator(server.base_url, reader_a["username"], reader_a["password"])[
                "access_token"
            ]

            headers_a = {"Authorization": f"Bearer {tok_a}"}
            headers_b = {"Authorization": f"Bearer {tok_b}"}
            headers_reader = {"Authorization": f"Bearer {tok_reader}"}

            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                # 1. Real upload of locked public snapshot.
                up_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_a,
                        "Content-Type": "application/json",
                        "X-Artifact-Filename": "fastapi-releases.json",
                    },
                    content=_iter_file_chunks(snapshot_path),
                )
                assert up_resp.status_code == 201, up_resp.text
                meta = up_resp.json()
                artifact_id = meta["id"]
                created_artifact_ids.append(artifact_id)
                UUID(artifact_id)
                assert "storage_relpath" not in meta
                assert meta["workspace_id"] == ws_alpha
                assert meta["filename"] == "fastapi-releases.json"
                assert meta["media_type"] == "application/json"
                assert meta["size_bytes"] == len(original_bytes)
                assert meta["sha256"] == expected_sha256
                assert meta["source_kind"] == "upload"

                # 2. Metadata read matches upload response.
                get_meta = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}",
                    headers=headers_a,
                )
                assert get_meta.status_code == 200, get_meta.text
                assert get_meta.json() == meta
                assert "storage_relpath" not in get_meta.json()

                # 3. Byte-for-byte download verification + integrity headers.
                dl_resp = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}/download",
                    headers=headers_a,
                )
                assert dl_resp.status_code == 200, dl_resp.text
                assert dl_resp.content == original_bytes
                assert dl_resp.headers.get("X-Artifact-SHA256") == expected_sha256
                assert dl_resp.headers.get("Cache-Control") == "no-store"
                assert dl_resp.headers.get("X-Content-Type-Options") == "nosniff"
                assert dl_resp.headers.get("Content-Type", "").startswith("application/json")

                # 4. Cross-workspace isolation: operator_b gets 404 on metadata and download.
                for url in (
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}",
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}/download",
                    f"/api/v1/workspaces/{ws_beta}/artifacts/{artifact_id}",
                    f"/api/v1/workspaces/{ws_beta}/artifacts/{artifact_id}/download",
                ):
                    denied = client.get(url, headers=headers_b)
                    assert denied.status_code == 404, f"Expected 404 for {url}, got {denied.status_code}"
                    assert artifact_id not in denied.text
                    assert expected_sha256 not in denied.text

                # 5. Reader role: 403 on upload, 200 on read and download.
                reader_up = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_reader,
                        "Content-Type": "text/plain",
                        "X-Artifact-Filename": "reader-denied.txt",
                    },
                    content=b"forbidden write",
                )
                assert reader_up.status_code == 403, reader_up.text
                assert reader_up.json()["error_code"] == "FORBIDDEN"

                reader_meta = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}",
                    headers=headers_reader,
                )
                assert reader_meta.status_code == 200, reader_meta.text
                assert reader_meta.json()["id"] == artifact_id

                reader_dl = client.get(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts/{artifact_id}/download",
                    headers=headers_reader,
                )
                assert reader_dl.status_code == 200, reader_dl.text
                assert reader_dl.content == original_bytes

                # 6. Disallowed MIME types return 415 with zero DB rows and zero files left.
                with db_admin_engine.connect() as conn:
                    count_before_mime = int(
                        conn.execute(text("SELECT count(*) FROM public.artifacts")).scalar_one()
                    )
                blobs_before_mime, parts_before_mime = _count_artifact_files(artifact_storage_dir)

                # Send an actual Python source file under its own MIME type without editing its contents.
                import mimetypes

                source = Path(__file__)
                mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
                bad_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={**headers_a, "Content-Type": mime, "X-Artifact-Filename": source.name},
                    content=source.read_bytes(),
                )
                assert bad_resp.status_code == 415
                assert bad_resp.json()["error_code"] == "UNSUPPORTED_MEDIA_TYPE"

                with db_admin_engine.connect() as conn:
                    count_after_mime = int(
                        conn.execute(text("SELECT count(*) FROM public.artifacts")).scalar_one()
                    )
                blobs_after_mime, parts_after_mime = _count_artifact_files(artifact_storage_dir)
                assert count_after_mime == count_before_mime
                assert blobs_after_mime == blobs_before_mime
                assert parts_after_mime == parts_before_mime

                # 7. Path traversal filename is sanitized and contained inside workspace dir.
                trav_resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        **headers_a,
                        "Content-Type": "application/json",
                        "X-Artifact-Filename": str(snapshot_path.relative_to(snapshot_path.parents[2])),
                    },
                    content=original_bytes,
                )
                assert trav_resp.status_code == 201, trav_resp.text
                trav_meta = trav_resp.json()
                trav_id = trav_meta["id"]
                created_artifact_ids.append(trav_id)
                assert trav_meta["filename"] == snapshot_path.name
                assert "storage_relpath" not in trav_meta

                with db_admin_engine.connect() as conn:
                    relpath = str(
                        conn.execute(
                            text("SELECT storage_relpath FROM public.artifacts WHERE id = :aid"),
                            {"aid": trav_id},
                        ).scalar_one()
                    )
                ws_root = (artifact_storage_dir / ws_alpha).resolve()
                stored_path = (artifact_storage_dir.resolve() / relpath).resolve()
                assert relpath == f"{ws_alpha}/{trav_id}.blob"
                assert stored_path.is_relative_to(ws_root)
                assert stored_path.is_file()
                assert stored_path.read_bytes() == original_bytes

        # 8. Live DB immutability & least-privilege enforcement.
        app_engine = create_engine(get_app_url(), pool_pre_ping=True, future=True)
        try:
            with Session(app_engine) as db_sess:
                with scoped_transaction(db_sess, UUID(op_b["identity_id"]), UUID(ws_beta)):
                    cross_rows = db_sess.scalars(
                        select(Artifact).where(Artifact.id == UUID(artifact_id))
                    ).all()
                    assert cross_rows == []

            with app_engine.connect() as conn:
                trans = conn.begin()
                try:
                    with pytest.raises(ProgrammingError) as upd_exc:
                        conn.execute(
                            text("UPDATE public.artifacts SET filename = filename WHERE id = :aid"),
                            {"aid": artifact_id},
                        )
                    assert isinstance(upd_exc.value.orig, psycopg.errors.InsufficientPrivilege)
                finally:
                    trans.rollback()

            with app_engine.connect() as conn:
                trans = conn.begin()
                try:
                    with pytest.raises(ProgrammingError) as del_exc:
                        conn.execute(
                            text("DELETE FROM public.artifacts WHERE id = :aid"),
                            {"aid": artifact_id},
                        )
                    assert isinstance(del_exc.value.orig, psycopg.errors.InsufficientPrivilege)
                finally:
                    trans.rollback()
        finally:
            app_engine.dispose()

        worker_engine = create_engine(get_worker_url(), pool_pre_ping=True, future=True)
        try:
            for tbl in ("artifacts", "tool_audit_logs"):
                with worker_engine.connect() as conn:
                    trans = conn.begin()
                    try:
                        with pytest.raises(ProgrammingError) as wk_exc:
                            conn.execute(text(f"SELECT 1 FROM public.{tbl} LIMIT 1"))
                        assert isinstance(wk_exc.value.orig, psycopg.errors.InsufficientPrivilege)
                    finally:
                        trans.rollback()
        finally:
            worker_engine.dispose()
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            identity_ids=[op_a["identity_id"], op_b["identity_id"]],
            temp_identity_ids=[reader_a["identity_id"]],
            artifact_ids=created_artifact_ids,
            storage_dir=artifact_storage_dir,
        )


def test_t07_oversized_real_file_rejected_without_leftovers(
    db_admin_engine: Engine,
    principals: dict[str, dict[str, str]],
    artifact_storage_dir: Path,
) -> None:
    """T07: Real Olist metadata.json (17,019 bytes) rejected with 413 at max_bytes=10,000."""
    olist_metadata_path = get_olist_source_dir() / "metadata.json"
    if not olist_metadata_path.is_file():
        pytest.fail(
            f"T07 requires real source file {olist_metadata_path}; failing closed without synthetic bytes."
        )

    real_size = olist_metadata_path.stat().st_size
    max_bytes = 10_000
    assert real_size > max_bytes, f"Expected real metadata.json > {max_bytes} bytes, got {real_size}"

    op_a = principals["operator_a"]
    ws_alpha = op_a["workspace_id"]

    with db_admin_engine.connect() as conn:
        count_before = int(conn.execute(text("SELECT count(*) FROM public.artifacts")).scalar_one())

    try:
        with UvicornServer(
            artifact_storage_dir=artifact_storage_dir,
            artifact_max_bytes=max_bytes,
            wait_ready=True,
        ) as server:
            tok_a = login_operator(server.base_url, op_a["username"], op_a["password"])["access_token"]
            with httpx.Client(base_url=server.base_url, timeout=15.0) as client:
                resp = client.post(
                    f"/api/v1/workspaces/{ws_alpha}/artifacts",
                    headers={
                        "Authorization": f"Bearer {tok_a}",
                        "Content-Type": "application/json",
                        "X-Artifact-Filename": "metadata.json",
                    },
                    content=_iter_file_chunks(olist_metadata_path, chunk_size=2048),
                )
            assert resp.status_code == 413, resp.text
            body = resp.json()
            assert body["error_code"] == "ARTIFACT_TOO_LARGE"

        with db_admin_engine.connect() as conn:
            count_after = int(conn.execute(text("SELECT count(*) FROM public.artifacts")).scalar_one())
        assert count_after == count_before

        blobs, parts = _count_artifact_files(artifact_storage_dir)
        assert blobs == [], f"Leftover .blob files found after T07 rejection: {len(blobs)}"
        assert parts == [], f"Leftover .part files found after T07 rejection: {len(parts)}"
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            identity_ids=[op_a["identity_id"]],
            storage_dir=artifact_storage_dir,
        )


@pytest.mark.parametrize(
    "outcome", ["sibling-rollback", "nested-release", "parent-rollback", "session-close"]
)
def test_artifact_transaction_lifecycle(db_admin_engine, principals, artifact_storage_dir, outcome):
    import asyncio

    from tests.conftest import REPO_ROOT, load_locked_snapshot
    from tests.runtime import record

    from app.core.artifact_service import store_artifact_bytes, store_artifact_stream

    operator = principals["operator_a"]
    workspace = UUID(operator["workspace_id"])
    actor = UUID(operator["identity_id"])
    snapshot = get_snapshot_path()
    expected_snapshot_sha = load_locked_snapshot()[1]
    document = REPO_ROOT / "docs" / "D02.md"
    sources = [snapshot, document]
    digests = [hashlib.sha256(source.read_bytes()).hexdigest() for source in sources]
    assert digests[0] == expected_snapshot_sha
    expected = [outcome != "session-close", outcome == "nested-release"]
    artifact_ids = []
    engine = create_engine(get_app_url())

    async def snapshot_chunks():
        with snapshot.open("rb") as handle:
            while chunk := handle.read(4096):
                yield chunk

    try:
        with Session(engine) as db:
            root = db.begin()
            upload = asyncio.run(
                store_artifact_stream(
                    db,
                    identity_id=actor,
                    workspace_id=workspace,
                    filename=snapshot.name,
                    content_type="application/json",
                    chunks=snapshot_chunks(),
                    storage_dir=artifact_storage_dir,
                )
            )
            artifact_ids.append(UUID(upload["id"]))
            parent = db.begin_nested()
            child = nullcontext() if outcome == "sibling-rollback" else db.begin_nested()
            with child:
                spill = store_artifact_bytes(
                    db,
                    identity_id=actor,
                    workspace_id=workspace,
                    filename=document.name,
                    content_type="text/markdown",
                    data=document.read_bytes(),
                    storage_dir=artifact_storage_dir,
                )
            artifact_ids.append(spill.id)

            files = [artifact_storage_dir / str(workspace) / f"{id_}.blob" for id_ in artifact_ids]
            assert [file.read_bytes() for file in files] == [source.read_bytes() for source in sources]
            if outcome == "session-close":
                db.close()
            else:
                if outcome == "nested-release":
                    parent.commit()
                    db.begin_nested().rollback()
                else:
                    # Discard the spillover through its savepoint or through its parent.
                    parent.rollback()
                root.commit()

        with db_admin_engine.connect() as conn:
            rows = dict(
                conn.execute(
                    select(Artifact.id, Artifact.sha256).where(
                        Artifact.workspace_id == workspace,
                        Artifact.id.in_(artifact_ids),
                    )
                )
                .tuples()
                .all()
            )
        present = [file.exists() for file in files]
        file_hashes = [
            hashlib.sha256(file.read_bytes()).hexdigest() if exists else None
            for file, exists in zip(files, present, strict=True)
        ]
        record(
            "W3.1",
            outcome=outcome,
            postgres_rows=len(rows),
            files_present=present,
            database_matches_source=[
                rows.get(id_) == digest for id_, digest in zip(artifact_ids, digests, strict=True)
            ],
            source_sha256=digests,
            file_sha256=file_hashes,
        )
        assert present == expected
        assert rows == {
            id_: digest for id_, digest, keep in zip(artifact_ids, digests, expected, strict=True) if keep
        }
        assert file_hashes == [
            digest if keep else None for digest, keep in zip(digests, expected, strict=True)
        ]
        assert not list(artifact_storage_dir.rglob("*.part"))
    finally:
        cleanup_sessions_and_tokens(
            db_admin_engine,
            artifact_ids=artifact_ids,
            storage_dir=artifact_storage_dir,
        )
        for id_ in artifact_ids:
            (artifact_storage_dir / str(workspace) / f"{id_}.blob").unlink(missing_ok=True)
        engine.dispose()
