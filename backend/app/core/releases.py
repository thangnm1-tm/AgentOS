from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

from app.config import Settings, get_settings

ALLOWED_FIELDS: tuple[str, ...] = (
    "id",
    "tag_name",
    "published_at",
    "html_url",
    "draft",
    "prerelease",
)
_ALLOWED_FIELD_SET = frozenset(ALLOWED_FIELDS)
LOCKED_SOURCE_URL = "https://api.github.com/repos/fastapi/fastapi/releases?per_page=5"
TAG_URL_PREFIX = "https://github.com/fastapi/fastapi/releases/tag/"


class ReleaseSnapshotError(RuntimeError):
    """Raised when the public release snapshot is missing, invalid, or fails integrity checks."""


class ReleaseNotFoundError(LookupError):
    """Raised when a requested release ID does not exist in the verified snapshot."""


def _validate_row(row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise ReleaseSnapshotError("Snapshot row must be a JSON object")
    if set(row.keys()) != _ALLOWED_FIELD_SET:
        raise ReleaseSnapshotError("Snapshot row contains unexpected or missing fields")

    release_id = row["id"]
    if type(release_id) is not int or release_id <= 0:
        raise ReleaseSnapshotError("Snapshot row id must be a positive integer")

    tag_name = row["tag_name"]
    if type(tag_name) is not str or not tag_name:
        raise ReleaseSnapshotError("Snapshot row tag_name must be a non-empty string")

    html_url = row["html_url"]
    if type(html_url) is not str or html_url != f"{TAG_URL_PREFIX}{tag_name}":
        raise ReleaseSnapshotError("Snapshot row html_url does not match expected tag URL")

    if row["draft"] is not False:
        raise ReleaseSnapshotError("Snapshot row draft must be false")

    if type(row["prerelease"]) is not bool:
        raise ReleaseSnapshotError("Snapshot row prerelease must be a boolean")

    published_at = row["published_at"]
    if type(published_at) is not str:
        raise ReleaseSnapshotError("Snapshot row published_at must be an ISO 8601 string")
    try:
        parsed_dt = datetime.fromisoformat(published_at)
    except ValueError as exc:
        raise ReleaseSnapshotError("Snapshot row published_at is not valid ISO 8601") from exc
    if parsed_dt.tzinfo is None:
        raise ReleaseSnapshotError("Snapshot row published_at must include timezone info")

    return {field: row[field] for field in ALLOWED_FIELDS}


def _load_snapshot_with_digest(settings: Settings | None = None) -> tuple[dict[str, Any], str]:
    cfg = settings if settings is not None else get_settings()

    try:
        plan_bytes = cfg.plan_path.read_bytes()
    except OSError as exc:
        raise ReleaseSnapshotError("Plan metadata file could not be read") from exc

    try:
        plan_data = json.loads(plan_bytes)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReleaseSnapshotError("Plan metadata file is not valid JSON") from exc

    if not isinstance(plan_data, dict):
        raise ReleaseSnapshotError("Plan metadata file must be a JSON object")

    expected_sha256 = plan_data.get("public_sha256")
    if (
        not isinstance(expected_sha256, str)
        or len(expected_sha256) != 64
        or not all(ch in "0123456789abcdef" for ch in expected_sha256)
    ):
        raise ReleaseSnapshotError("Plan metadata public_sha256 is missing or malformed")

    try:
        snapshot_bytes = cfg.snapshot_path.read_bytes()
    except OSError as exc:
        raise ReleaseSnapshotError("Release snapshot file could not be read") from exc

    actual_sha256 = hashlib.sha256(snapshot_bytes).hexdigest()
    if not hmac.compare_digest(actual_sha256, expected_sha256):
        raise ReleaseSnapshotError("Release snapshot SHA-256 mismatch")

    try:
        payload = json.loads(snapshot_bytes)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReleaseSnapshotError("Release snapshot file is not valid JSON") from exc

    if not isinstance(payload, dict):
        raise ReleaseSnapshotError("Release snapshot root must be a JSON object")

    source = payload.get("source")
    if source != LOCKED_SOURCE_URL:
        raise ReleaseSnapshotError("Release snapshot source URL is missing or invalid")

    raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ReleaseSnapshotError("Release snapshot rows must be a non-empty list")

    validated_rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for raw_row in raw_rows:
        validated = _validate_row(raw_row)
        rid = validated["id"]
        if rid in seen_ids:
            raise ReleaseSnapshotError("Release snapshot contains duplicate release IDs")
        seen_ids.add(rid)
        validated_rows.append(validated)

    normalized: dict[str, Any] = {
        **payload,
        "source": source,
        "rows": validated_rows,
    }
    return normalized, actual_sha256


def load_snapshot(settings: Settings | None = None) -> dict[str, Any]:
    """Load and verify the locked public FastAPI releases snapshot."""
    snapshot, _ = _load_snapshot_with_digest(settings=settings)
    return snapshot


def lookup_release(release_id: int, settings: Settings | None = None) -> tuple[dict[str, Any], str, str]:
    """Look up a single release by positive integer ID in the verified snapshot.

    Returns ``(release_row, source_url, snapshot_sha256)``.
    """
    if type(release_id) is not int or release_id <= 0:
        raise ReleaseNotFoundError("Release ID must be a positive integer")

    snapshot, snapshot_sha256 = _load_snapshot_with_digest(settings=settings)
    for row in snapshot["rows"]:
        if row["id"] == release_id:
            return dict(row), str(snapshot["source"]), snapshot_sha256
    raise ReleaseNotFoundError(f"Release {release_id} not found in snapshot")
