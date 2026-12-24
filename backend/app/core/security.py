from __future__ import annotations

import hashlib
import secrets

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.bootstrap import hash_password, verify_password
from app.db.models import AuthToken, Identity
from app.db.session import get_db

__all__ = [
    "generate_access_token",
    "get_current_identity",
    "hash_password",
    "hash_token",
    "verify_password",
]

_FORBIDDEN_QUERY_TOKEN_KEYS = frozenset({"token", "access_token", "authorization"})
_MAX_TOKEN_LENGTH = 512


def generate_access_token() -> str:
    """Generate a cryptographically strong bearer access token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the lowercase SHA-256 hex digest of a bearer token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _unauthorized(error_code: str, detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"error_code": error_code, "detail": detail},
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_identity(request: Request, db: Session = Depends(get_db)) -> Identity:  # noqa: B008
    """Authenticate the caller using only the ``Authorization: Bearer`` header."""
    for key in request.query_params:
        if key.lower() in _FORBIDDEN_QUERY_TOKEN_KEYS:
            raise _unauthorized(
                "TOKEN_IN_URL_FORBIDDEN",
                "Authentication tokens must not be passed in URL query parameters",
            )

    auth_header = request.headers.get("authorization")
    if not auth_header:
        raise _unauthorized("UNAUTHORIZED", "Missing Bearer authentication token")

    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise _unauthorized("UNAUTHORIZED", "Invalid Authorization header format")

    raw_token = parts[1]
    if (
        not raw_token
        or len(raw_token) > _MAX_TOKEN_LENGTH
        or any(ord(ch) < 0x21 or ord(ch) > 0x7E for ch in raw_token)
    ):
        raise _unauthorized("UNAUTHORIZED", "Invalid Bearer authentication token")

    token_digest = hash_token(raw_token)
    row = db.execute(
        select(AuthToken, Identity)
        .join(Identity, AuthToken.identity_id == Identity.id)
        .where(
            AuthToken.token_hash == token_digest,
            AuthToken.revoked_at.is_(None),
            AuthToken.expires_at > func.now(),
            Identity.is_active.is_(True),
        )
    ).first()

    if row is None:
        db.rollback()
        raise _unauthorized("UNAUTHORIZED", "Invalid or expired authentication token")

    request.state.auth_digest = token_digest
    identity: Identity = row[1]
    # Detach and end the read-only transaction cleanly so downstream handlers
    # can open a top-level `scoped_transaction` with local RLS settings.
    db.expunge(identity)
    db.rollback()
    return identity
