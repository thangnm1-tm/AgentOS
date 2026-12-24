from __future__ import annotations

import hashlib
import json
from typing import Any

MAX_IDEMPOTENCY_KEY_LENGTH = 128


def canonical_payload_bytes(payload: dict[str, Any]) -> bytes:
    """Serialize a request payload canonically as UTF-8 JSON bytes."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    """Return the lowercase SHA-256 hex digest of the canonical payload."""
    return hashlib.sha256(canonical_payload_bytes(payload)).hexdigest()


def validate_idempotency_key(raw_key: str | None) -> str:
    """Validate an ``Idempotency-Key`` header value without mutating it."""
    if not isinstance(raw_key, str) or not raw_key or not raw_key.strip():
        raise ValueError("Idempotency-Key header is required and must not be empty")
    if raw_key != raw_key.strip():
        raise ValueError("Idempotency-Key must not have leading or trailing whitespace")
    if len(raw_key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise ValueError(f"Idempotency-Key must not exceed {MAX_IDEMPOTENCY_KEY_LENGTH} characters")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw_key):
        raise ValueError("Idempotency-Key must not contain control characters")
    return raw_key
