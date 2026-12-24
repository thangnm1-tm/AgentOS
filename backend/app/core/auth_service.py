from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import InvalidCredentialsError
from app.core.security import generate_access_token, hash_password, hash_token, verify_password
from app.db.models import AuthToken, Identity

# Generated once at import time so unknown/inactive username paths perform
# the same scrypt verification work as valid usernames.
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def authenticate_and_issue_token(
    db: Session,
    *,
    username: str,
    password: str,
) -> dict[str, Any]:
    """Authenticate an operator and persist a new opaque bearer token."""
    identity = db.scalar(select(Identity).where(Identity.username == username))
    if identity is None or not identity.is_active:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        db.rollback()
        raise InvalidCredentialsError("Invalid username or password")

    if not verify_password(password, identity.password_hash):
        db.rollback()
        raise InvalidCredentialsError("Invalid username or password")

    settings = get_settings()
    raw_token = generate_access_token()
    token_digest = hash_token(raw_token)
    db_now = db.execute(select(func.now())).scalar_one()
    expires_at = db_now + timedelta(hours=settings.token_ttl_hours)

    auth_token = AuthToken(
        identity_id=identity.id,
        token_hash=token_digest,
        expires_at=expires_at,
    )
    db.add(auth_token)
    db.commit()

    return {
        "access_token": raw_token,
        "token_type": "bearer",
        "expires_at": expires_at.isoformat(),
        "identity_id": str(identity.id),
    }
