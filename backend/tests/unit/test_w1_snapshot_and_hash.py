"""Unit tests for locked snapshot verification, canonical payload hashing, and idempotency keys."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import (
    LOCKED_SNAPSHOT_SHA256,
    get_plan_path,
    get_snapshot_path,
    load_locked_snapshot,
)

from app.config import Settings
from app.core.idempotency import compute_payload_sha256, validate_idempotency_key
from app.core.releases import (
    ReleaseSnapshotError,
    load_snapshot,
    lookup_release,
)

EXPECTED_RELEASE_IDS = [491347874, 487069212, 486575499, 482083420, 478941344]


def _make_settings(*, snapshot_path: Path | None = None, plan_path: Path | None = None) -> Settings:
    return Settings(
        snapshot_path=snapshot_path if snapshot_path is not None else get_snapshot_path(),
        plan_path=plan_path if plan_path is not None else get_plan_path(),
    )


def test_load_snapshot_matches_locked_digest_and_rows() -> None:
    expected_payload, expected_sha256 = load_locked_snapshot()
    assert expected_sha256 == LOCKED_SNAPSHOT_SHA256

    snapshot = load_snapshot(settings=_make_settings())
    assert snapshot["source"] == expected_payload["source"]
    assert [row["id"] for row in snapshot["rows"]] == EXPECTED_RELEASE_IDS
    assert snapshot["rows"] == expected_payload["rows"]


def test_lookup_release_returns_exact_locked_row() -> None:
    expected_payload, expected_sha256 = load_locked_snapshot()
    expected_row = next(row for row in expected_payload["rows"] if row["id"] == 491347874)

    row, source_url, snapshot_sha256 = lookup_release(491347874, settings=_make_settings())
    assert row == expected_row
    assert row["tag_name"] == "0.168.4"
    assert source_url == expected_payload["source"]
    assert snapshot_sha256 == expected_sha256 == LOCKED_SNAPSHOT_SHA256


def test_missing_snapshot_path_raises_snapshot_error(tmp_path: Path) -> None:
    missing_path = tmp_path / "does-not-exist-fastapi-releases.json"
    cfg = _make_settings(snapshot_path=missing_path)

    with pytest.raises(ReleaseSnapshotError):
        load_snapshot(settings=cfg)

    with pytest.raises(ReleaseSnapshotError):
        lookup_release(491347874, settings=cfg)

    assert not missing_path.exists()


def test_compute_payload_sha256_canonical_determinism() -> None:
    import hashlib
    import json

    rows = load_locked_snapshot()[0]["rows"]
    digests = set()
    for row in rows:
        raw = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        expected = hashlib.sha256(raw).hexdigest()
        assert compute_payload_sha256(row) == expected
        assert compute_payload_sha256(dict(reversed(row.items()))) == expected
        assert validate_idempotency_key(expected) == expected
        digests.add(expected)
    assert len(digests) == len(rows)
