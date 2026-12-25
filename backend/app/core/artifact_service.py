from __future__ import annotations

import csv
import hashlib
import hmac
import json
import logging
import os
import re
import stat
import uuid
from collections.abc import AsyncIterator
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID

from sqlalchemy import event, select
from sqlalchemy.orm import Session, SessionTransaction

from app.config import get_settings
from app.core.errors import (
    ArtifactIntegrityError,
    ForbiddenRoleError,
    PayloadTooLargeError,
    ResourceNotFoundError,
    UnsupportedMediaTypeError,
)
from app.db.models import Artifact, Membership
from app.db.session import scoped_transaction

logger = logging.getLogger(__name__)

ALLOWED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/json",
        "text/csv",
        "text/plain",
        "text/markdown",
    }
)
ALLOWED_SOURCE_KINDS: frozenset[str] = frozenset({"upload", "tool_spillover"})
WRITE_ROLES: frozenset[str] = frozenset({"owner", "member"})
CHUNK_SIZE_BYTES = 64 * 1024
DEFAULT_FILENAME = "artifact"
MAX_FILENAME_LENGTH = 128
_UNSAFE_FILENAME_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")


def normalize_media_type(raw_content_type: str | None) -> str:
    """Normalize Content-Type by stripping parameters and validate against allowlist."""
    if raw_content_type is None or not raw_content_type.strip():
        raise UnsupportedMediaTypeError("Missing Content-Type header")
    media_type = raw_content_type.split(";", 1)[0].strip().lower()
    if media_type not in ALLOWED_MIME_TYPES:
        raise UnsupportedMediaTypeError(f"Unsupported media type: {media_type}")
    return media_type


def sanitize_filename(raw_filename: str | None) -> str:
    """Extract a safe basename without path traversal or unsafe characters."""
    if raw_filename is None:
        return DEFAULT_FILENAME
    cleaned = raw_filename.replace("\x00", "").strip().replace("\\", "/")
    if not cleaned:
        return DEFAULT_FILENAME
    basename = PurePosixPath(cleaned).name
    normalized = _UNSAFE_FILENAME_CHARS_RE.sub("_", basename).lstrip(".").rstrip(". ")
    if not normalized or normalized in {".", ".."}:
        return DEFAULT_FILENAME
    if len(normalized) > MAX_FILENAME_LENGTH:
        suffix = PurePosixPath(normalized).suffix
        if 1 < len(suffix) < 16:
            stem_limit = MAX_FILENAME_LENGTH - len(suffix)
            normalized = f"{normalized[:stem_limit].rstrip('. ')}{suffix}"
        else:
            normalized = normalized[:MAX_FILENAME_LENGTH]
    return normalized or DEFAULT_FILENAME


def resolve_artifact_path(storage_dir: Path, storage_relpath: str) -> Path:
    """Resolve an artifact relative path strictly inside storage_dir."""
    if not storage_relpath or storage_relpath.startswith(("/", "\\")) or "\\" in storage_relpath:
        raise ArtifactIntegrityError("Invalid artifact storage path")
    rel = PurePosixPath(storage_relpath)
    if rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
        raise ArtifactIntegrityError("Invalid artifact storage path")

    root = storage_dir.resolve()
    candidate = (root / Path(*rel.parts)).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise ArtifactIntegrityError("Artifact storage path escapes storage root")
    return candidate


def _unlink_quietly(path: Path) -> None:
    """Best-effort file removal for temp/orphan cleanup, handling Windows read-only bit."""
    try:
        if os.name == "nt" and path.exists():
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("artifact_cleanup_failed path=%s error_type=%s", path.name, type(exc).__name__)


def _validate_upload(path: Path, media_type: str) -> None:
    """Only parse a bounded, completely received file. Do not rewrite its bytes."""

    def reject_constant(value: str) -> None:
        raise ValueError("Non-JSON number")

    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            if media_type == "application/json":
                json.load(source, parse_constant=reject_constant)
            elif media_type == "text/csv":
                for row in csv.reader(source, strict=True):
                    if any("\x00" in field for field in row):
                        raise ValueError("Binary CSV")
            else:
                while piece := source.read(CHUNK_SIZE_BYTES):
                    if "\x00" in piece:
                        raise ValueError("Binary text")
    except (ValueError, RecursionError, csv.Error) as exc:
        raise UnsupportedMediaTypeError("Content does not match declared UTF-8 format") from exc


def _publish(tmp_path: Path, final_path: Path) -> None:
    os.replace(tmp_path, final_path)
    try:
        _mark_immutable_file(final_path)
    except BaseException:
        _unlink_quietly(final_path)
        raise


def _mark_immutable_file(path: Path) -> None:
    """Mark stored artifact read-only on POSIX.

    On Windows, chmod(0o444) sets the DOS read-only attribute which interferes
    with atomic replacement/cleanup, so POSIX read-only hardening is skipped there.
    """
    if os.name != "nt":
        os.chmod(path, 0o444)


def _verify_membership(
    db: Session,
    *,
    workspace_id: UUID,
    identity_id: UUID,
    require_write: bool,
) -> None:
    membership = db.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.identity_id == identity_id,
            Membership.revoked_at.is_(None),
        )
    )
    if membership is None:
        raise ResourceNotFoundError("Resource not found")
    if require_write and membership.role not in WRITE_ROLES:
        raise ForbiddenRoleError("Insufficient role to create artifact")


def serialize_artifact(artifact: Artifact) -> dict[str, Any]:
    """Serialize artifact metadata without leaking host storage paths."""
    return {
        "id": str(artifact.id),
        "workspace_id": str(artifact.workspace_id),
        "filename": artifact.filename,
        "media_type": artifact.media_type,
        "size_bytes": artifact.size_bytes,
        "sha256": artifact.sha256.strip().lower(),
        "source_kind": artifact.source_kind,
        "created_at": artifact.created_at.isoformat(),
    }


def _place_artifact_file_from_bytes(
    *,
    root: Path,
    workspace_id: UUID,
    artifact_id: UUID,
    data: bytes,
) -> tuple[str, Path, str]:
    tmp_dir = root / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"{uuid.uuid4()}.part"
    storage_relpath = f"{workspace_id}/{artifact_id}.blob"
    final_path = resolve_artifact_path(root, storage_relpath)
    final_path.parent.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256(data).hexdigest()
    try:
        with tmp_path.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _publish(tmp_path, final_path)
    except BaseException:
        _unlink_quietly(tmp_path)
        raise

    return storage_relpath, final_path, digest


def _register_rollback_cleanup(db: Session, placed_path: Path) -> None:
    """Keep each blob tied to the transaction that owns its metadata."""
    pending_key = "_artifact_cleanup_by_transaction"
    transaction = db.get_nested_transaction() or db.get_transaction()
    assert transaction is not None

    if pending_key not in db.info:
        pending: dict[SessionTransaction, list[Path]] = {}
        committed: set[SessionTransaction] = set()
        db.info[pending_key] = pending

        def on_commit(session: Session) -> None:
            current = session.get_nested_transaction() or session.get_transaction()
            if current is not None and current in pending:
                committed.add(current)

        def on_transaction_end(_session: Session, finished: SessionTransaction) -> None:
            paths = pending.pop(finished, None)
            if paths is None:
                return
            if finished in committed:
                committed.remove(finished)
                # Releasing a savepoint transfers ownership to its parent.
                if finished.parent is not None:
                    pending.setdefault(finished.parent, []).extend(paths)
                return
            # Explicit rollback and Session.close() both end uncommitted transactions.
            for path in paths:
                _unlink_quietly(path)

        event.listen(db, "after_commit", on_commit)
        event.listen(db, "after_transaction_end", on_transaction_end)

    db.info[pending_key].setdefault(transaction, []).append(placed_path)


async def store_artifact_stream(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    filename: str | None,
    content_type: str | None,
    chunks: AsyncIterator[bytes],
    storage_dir: Path | None = None,
    max_bytes: int | None = None,
    source_kind: str = "upload",
) -> dict[str, Any]:
    """Stream chunks to immutable storage, enforce byte limit, and record DB metadata."""
    media_type = normalize_media_type(content_type)
    if source_kind not in ALLOWED_SOURCE_KINDS:
        raise ValueError(f"Invalid artifact source_kind: {source_kind}")
    safe_filename = sanitize_filename(filename)

    settings = get_settings()
    root = storage_dir.resolve() if storage_dir is not None else settings.resolve_artifact_storage_dir()
    limit = max_bytes if max_bytes is not None else settings.artifact_max_bytes
    if limit <= 0:
        raise ValueError("max_bytes must be positive")

    # Reject unauthorized callers before writing anything to disk.
    with scoped_transaction(db, identity_id, workspace_id):
        _verify_membership(db, workspace_id=workspace_id, identity_id=identity_id, require_write=True)

    artifact_id = uuid.uuid4()
    storage_relpath = f"{workspace_id}/{artifact_id}.blob"
    final_path = resolve_artifact_path(root, storage_relpath)
    tmp_dir = root / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = tmp_dir / f"{uuid.uuid4()}.part"
    placed_path: Path | None = None

    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        assert tmp_path is not None
        with tmp_path.open("wb") as handle:
            async for chunk in chunks:
                if not chunk:
                    continue
                if total_bytes + len(chunk) > limit:
                    raise PayloadTooLargeError(f"Artifact exceeds maximum size of {limit} bytes")
                for offset in range(0, len(chunk), CHUNK_SIZE_BYTES):
                    piece = chunk[offset : offset + CHUNK_SIZE_BYTES]
                    handle.write(piece)
                    hasher.update(piece)
                total_bytes += len(chunk)
            handle.flush()
            os.fsync(handle.fileno())

        _validate_upload(tmp_path, media_type)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        _publish(tmp_path, final_path)
        placed_path = final_path
        tmp_path = None
    except BaseException:
        if tmp_path is not None:
            _unlink_quietly(tmp_path)
        raise

    digest = hasher.hexdigest()

    try:
        with scoped_transaction(db, identity_id, workspace_id):
            _verify_membership(db, workspace_id=workspace_id, identity_id=identity_id, require_write=True)
            artifact = Artifact(
                id=artifact_id,
                workspace_id=workspace_id,
                created_by_identity_id=identity_id,
                filename=safe_filename,
                media_type=media_type,
                size_bytes=total_bytes,
                sha256=digest,
                storage_relpath=storage_relpath,
                source_kind=source_kind,
            )
            db.add(artifact)
            db.flush()
            db.refresh(artifact)
            result = serialize_artifact(artifact)
    except BaseException:
        if placed_path is not None:
            _unlink_quietly(placed_path)
        raise

    if db.in_transaction() and placed_path is not None:
        _register_rollback_cleanup(db, placed_path)

    return result


def store_artifact_bytes(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    filename: str | None,
    content_type: str,
    data: bytes,
    storage_dir: Path | None = None,
    max_bytes: int | None = None,
    source_kind: str = "tool_spillover",
) -> Artifact:
    """Persist an in-memory artifact (e.g. tool spillover) atomically within the DB scope."""
    media_type = normalize_media_type(content_type)
    if source_kind not in ALLOWED_SOURCE_KINDS:
        raise ValueError(f"Invalid artifact source_kind: {source_kind}")
    safe_filename = sanitize_filename(filename)

    settings = get_settings()
    root = storage_dir.resolve() if storage_dir is not None else settings.resolve_artifact_storage_dir()
    limit = max_bytes if max_bytes is not None else settings.artifact_max_bytes
    if limit <= 0:
        raise ValueError("max_bytes must be positive")

    size_bytes = len(data)
    if size_bytes > limit:
        raise PayloadTooLargeError(f"Artifact exceeds maximum size of {limit} bytes")

    artifact_id = uuid.uuid4()
    placed_path: Path | None = None

    try:
        with scoped_transaction(db, identity_id, workspace_id):
            _verify_membership(db, workspace_id=workspace_id, identity_id=identity_id, require_write=True)
            storage_relpath, placed_path, digest = _place_artifact_file_from_bytes(
                root=root,
                workspace_id=workspace_id,
                artifact_id=artifact_id,
                data=data,
            )
            artifact = Artifact(
                id=artifact_id,
                workspace_id=workspace_id,
                created_by_identity_id=identity_id,
                filename=safe_filename,
                media_type=media_type,
                size_bytes=size_bytes,
                sha256=digest,
                storage_relpath=storage_relpath,
                source_kind=source_kind,
            )
            db.add(artifact)
            db.flush()
            db.refresh(artifact)
            db.expunge(artifact)
    except BaseException:
        if placed_path is not None:
            _unlink_quietly(placed_path)
        raise

    if db.in_transaction() and placed_path is not None:
        _register_rollback_cleanup(db, placed_path)

    return artifact


def get_artifact_metadata(
    db: Session,
    *,
    workspace_id: UUID,
    identity_id: UUID,
    artifact_id: UUID,
) -> Artifact:
    """Fetch workspace-scoped artifact metadata, returning 404 if missing or out of scope."""
    with scoped_transaction(db, identity_id, workspace_id):
        _verify_membership(db, workspace_id=workspace_id, identity_id=identity_id, require_write=False)
        artifact = db.scalar(
            select(Artifact).where(
                Artifact.workspace_id == workspace_id,
                Artifact.id == artifact_id,
            )
        )
        if artifact is None:
            raise ResourceNotFoundError("Resource not found")
        # Do not issue implicit reloads outside this transaction-local RLS scope.
        db.expunge(artifact)
        return artifact


def read_artifact_bytes(
    db: Session,
    *,
    workspace_id: UUID,
    identity_id: UUID,
    artifact_id: UUID,
    storage_dir: Path | None = None,
) -> tuple[Artifact, bytes]:
    """Read artifact bytes from disk and verify exact size and SHA-256 integrity."""
    artifact = get_artifact_metadata(
        db,
        workspace_id=workspace_id,
        identity_id=identity_id,
        artifact_id=artifact_id,
    )
    settings = get_settings()
    root = storage_dir.resolve() if storage_dir is not None else settings.resolve_artifact_storage_dir()
    path = resolve_artifact_path(root, artifact.storage_relpath)

    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ArtifactIntegrityError("Stored artifact blob is unavailable") from exc

    actual_sha256 = hashlib.sha256(data).hexdigest()
    expected_sha256 = artifact.sha256.strip().lower()
    if len(data) != artifact.size_bytes or not hmac.compare_digest(actual_sha256, expected_sha256):
        raise ArtifactIntegrityError("Stored artifact failed integrity verification")

    return artifact, data
