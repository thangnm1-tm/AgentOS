from __future__ import annotations

import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.artifact_service import read_artifact_bytes
from app.core.releases import _load_snapshot_with_digest

_COUNTER_LOCK = threading.Lock()
_HANDLER_CALL_COUNTS: dict[str, int] = {}


def _increment_handler_call_count(tool_name: str) -> None:
    with _COUNTER_LOCK:
        _HANDLER_CALL_COUNTS[tool_name] = _HANDLER_CALL_COUNTS.get(tool_name, 0) + 1


def get_handler_call_count(tool_name: str) -> int:
    """Return the thread-safe entry count for a specific tool handler."""
    with _COUNTER_LOCK:
        return _HANDLER_CALL_COUNTS.get(tool_name, 0)


def get_all_handler_call_counts() -> dict[str, int]:
    """Return a snapshot copy of all tool handler entry counts."""
    with _COUNTER_LOCK:
        return dict(_HANDLER_CALL_COUNTS)


def reset_handler_call_counts() -> None:
    """Clear all recorded tool handler entry counts (intended for tests/probes)."""
    with _COUNTER_LOCK:
        _HANDLER_CALL_COUNTS.clear()


class PublicReleaseLookupInput(BaseModel):
    """Strict input schema for read-only public release snapshot lookup."""

    model_config = ConfigDict(extra="forbid", strict=True)

    version: str | None = Field(default=None, min_length=1, max_length=128)
    release_id: int | None = Field(default=None, gt=0)
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("version")
    @classmethod
    def _must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("version must not be blank")
        return value.strip() if value is not None else None


class ArtifactReadTextInput(BaseModel):
    """Strict input schema for read-only workspace artifact UTF-8 retrieval."""

    model_config = ConfigDict(extra="forbid", strict=True)

    artifact_id: str = Field(min_length=1, max_length=64)
    max_bytes: int | None = Field(default=None, ge=1, le=1_048_576)

    @field_validator("artifact_id")
    @classmethod
    def _validate_uuid_format(cls, value: str) -> str:
        stripped = value.strip()
        try:
            parsed = UUID(stripped)
        except ValueError as exc:
            raise ValueError("artifact_id must be a valid UUID string") from exc
        return str(parsed)


def handle_public_release_lookup(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    args: PublicReleaseLookupInput,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Look up releases from the locked, SHA-256-verified public snapshot."""
    _ = (db, workspace_id, identity_id)
    _increment_handler_call_count("public_release_lookup")

    snapshot, snapshot_sha256 = _load_snapshot_with_digest(settings=settings)
    rows: list[dict[str, Any]] = snapshot["rows"]

    filtered: list[dict[str, Any]] = []
    target_version = args.version
    target_version_no_v = target_version.lstrip("v") if target_version is not None else None

    for row in rows:
        if args.release_id is not None and row["id"] != args.release_id:
            continue
        if target_version is not None:
            tag = str(row["tag_name"])
            if tag != target_version and tag.lstrip("v") != target_version_no_v:
                continue
        filtered.append(dict(row))
        if len(filtered) >= args.limit:
            break

    return {
        "tool_name": "public_release_lookup",
        "ai_used": False,
        "source": str(snapshot["source"]),
        "snapshot_sha256": snapshot_sha256,
        "count": len(filtered),
        "items": filtered,
    }


def handle_artifact_read_text(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    args: ArtifactReadTextInput,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Read verified workspace artifact bytes as strictly untrusted UTF-8 text."""
    _increment_handler_call_count("artifact_read_text")

    artifact_uuid = UUID(args.artifact_id)
    artifact, raw_bytes = read_artifact_bytes(
        db,
        workspace_id=workspace_id,
        identity_id=identity_id,
        artifact_id=artifact_uuid,
        storage_dir=storage_dir,
    )

    # Apply both budgets together in the registry, with one UTF-8 boundary and byte accounting.
    text = raw_bytes.decode("utf-8", errors="strict")

    return {
        "tool_name": "artifact_read_text",
        "artifact_id": str(artifact.id),
        "filename": artifact.filename,
        "media_type": artifact.media_type,
        "sha256": artifact.sha256.strip().lower(),
        "size_bytes": artifact.size_bytes,
        "untrusted_data": True,
        "privilege_escalation_allowed": False,
        "content": text,
    }
