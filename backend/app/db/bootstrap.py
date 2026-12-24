from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import secrets
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Identity, Membership, Workspace

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Hash a password using scrypt and return `scrypt$<salt_hex>$<hash_hex>`."""
    if not password:
        raise ValueError("Password must not be empty.")
    salt_bytes = secrets.token_bytes(SCRYPT_SALT_BYTES) if salt is None else salt
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${salt_bytes.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a `scrypt$<salt_hex>$<hash_hex>` hash."""
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    _, salt_hex, expected_hex = parts
    try:
        salt_bytes = bytes.fromhex(salt_hex)
        expected_bytes = bytes.fromhex(expected_hex)
    except ValueError:
        return False
    computed = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=len(expected_bytes),
    )
    return hmac.compare_digest(computed, expected_bytes)


def _upsert_principal(
    session: Session,
    *,
    username: str,
    workspace_slug: str,
    workspace_name: str,
    role: str,
    password: str | None,
    update_passwords: bool,
) -> dict[str, Any]:
    identity = session.scalar(select(Identity).where(Identity.username == username))
    identity_created = False
    password_source = "unchanged"

    if identity is None:
        if password is not None:
            raw_password = password
            password_source = "provided"
        else:
            raw_password = secrets.token_urlsafe(24)
            password_source = "generated"
        identity = Identity(
            username=username,
            password_hash=hash_password(raw_password),
            is_active=True,
        )
        session.add(identity)
        session.flush()
        identity_created = True
    elif update_passwords and password is not None:
        identity.password_hash = hash_password(password)
        password_source = "updated"

    workspace = session.scalar(select(Workspace).where(Workspace.slug == workspace_slug))
    workspace_created = False
    if workspace is None:
        workspace = Workspace(slug=workspace_slug, name=workspace_name)
        session.add(workspace)
        session.flush()
        workspace_created = True

    membership = session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace.id,
            Membership.identity_id == identity.id,
        )
    )
    membership_created = False
    if membership is None:
        membership = Membership(
            workspace_id=workspace.id,
            identity_id=identity.id,
            role=role,
        )
        session.add(membership)
        session.flush()
        membership_created = True

    return {
        "identity_id": str(identity.id),
        "workspace_id": str(workspace.id),
        "workspace_slug": workspace.slug,
        "role": membership.role,
        "identity_created": identity_created,
        "workspace_created": workspace_created,
        "membership_created": membership_created,
        "password_source": password_source,
    }


def bootstrap_test_principals(
    *,
    admin_url: str | None = None,
    password_a: str | None = None,
    password_b: str | None = None,
    update_passwords: bool = False,
) -> dict[str, Any]:
    """Idempotently seed two isolated test identities and workspaces using the admin DB URL."""
    url = admin_url if admin_url is not None else get_settings().require_database_admin_url()
    pw_a = password_a if password_a is not None else os.environ.get("AGENTOS_TEST_USER_A_PASSWORD") or None
    pw_b = password_b if password_b is not None else os.environ.get("AGENTOS_TEST_USER_B_PASSWORD") or None

    engine = create_engine(url, pool_pre_ping=True, future=True)
    try:
        with Session(engine) as session:
            with session.begin():
                op_a = _upsert_principal(
                    session,
                    username="operator_a",
                    workspace_slug="ws-alpha",
                    workspace_name="Workspace Alpha",
                    role="owner",
                    password=pw_a,
                    update_passwords=update_passwords,
                )
                op_b = _upsert_principal(
                    session,
                    username="operator_b",
                    workspace_slug="ws-beta",
                    workspace_name="Workspace Beta",
                    role="owner",
                    password=pw_b,
                    update_passwords=update_passwords,
                )
    finally:
        engine.dispose()

    return {
        "identities": {
            "operator_a": op_a,
            "operator_b": op_b,
        }
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently seed operator_a/ws-alpha and operator_b/ws-beta in isolated test DB."
    )
    parser.add_argument(
        "--admin-url",
        default=None,
        help="Override AGENTOS_DATABASE_ADMIN_URL (admin/owner role only).",
    )
    parser.add_argument(
        "--password-a",
        default=None,
        help="Password for operator_a (defaults to AGENTOS_TEST_USER_A_PASSWORD env var).",
    )
    parser.add_argument(
        "--password-b",
        default=None,
        help="Password for operator_b (defaults to AGENTOS_TEST_USER_B_PASSWORD env var).",
    )
    parser.add_argument(
        "--update-passwords",
        action="store_true",
        help="Update stored password hashes for existing identities when passwords are provided.",
    )
    args = parser.parse_args(argv)
    summary = bootstrap_test_principals(
        admin_url=args.admin_url,
        password_a=args.password_a,
        password_b=args.password_b,
        update_passwords=args.update_passwords,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
