from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenRoleError, ResourceNotFoundError
from app.db.models import ChatSession, Membership, Message, Turn
from app.db.session import scoped_transaction

WRITE_ROLES = frozenset({"owner", "member"})


def create_workspace_session(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    title: str,
) -> dict[str, Any]:
    """Create a session scoped to the caller's authorized workspace."""
    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")
        if membership.role not in WRITE_ROLES:
            raise ForbiddenRoleError("Insufficient role to create session")

        chat_session = ChatSession(
            workspace_id=workspace_id,
            created_by_identity_id=identity_id,
            title=title,
        )
        db.add(chat_session)
        db.flush()
        db.refresh(chat_session)

        return {
            "id": str(chat_session.id),
            "workspace_id": str(chat_session.workspace_id),
            "created_by_identity_id": str(chat_session.created_by_identity_id),
            "title": chat_session.title,
            "created_at": chat_session.created_at.isoformat(),
            "updated_at": chat_session.updated_at.isoformat(),
        }


def get_workspace_session(
    db: Session,
    *,
    identity_id: UUID,
    workspace_id: UUID,
    session_id: UUID,
) -> dict[str, Any]:
    """Fetch a workspace-scoped session with ordered turns and messages."""
    with scoped_transaction(db, identity_id, workspace_id):
        membership = db.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace_id,
                Membership.identity_id == identity_id,
                Membership.revoked_at.is_(None),
            )
        )
        if membership is None:
            raise ResourceNotFoundError("Resource not found")

        chat_session = db.scalar(
            select(ChatSession).where(
                ChatSession.workspace_id == workspace_id,
                ChatSession.id == session_id,
            )
        )
        if chat_session is None:
            raise ResourceNotFoundError("Resource not found")

        turns = db.scalars(
            select(Turn)
            .where(
                Turn.workspace_id == workspace_id,
                Turn.session_id == session_id,
            )
            .order_by(Turn.created_at.asc(), Turn.id.asc())
        ).all()

        messages = db.scalars(
            select(Message)
            .where(
                Message.workspace_id == workspace_id,
                Message.session_id == session_id,
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
        ).all()

        return {
            "id": str(chat_session.id),
            "workspace_id": str(chat_session.workspace_id),
            "created_by_identity_id": str(chat_session.created_by_identity_id),
            "title": chat_session.title,
            "created_at": chat_session.created_at.isoformat(),
            "updated_at": chat_session.updated_at.isoformat(),
            "turns": [
                {
                    "id": str(turn.id),
                    "status": turn.status,
                    "mode": turn.mode,
                    "source_kind": turn.source_kind,
                    "source_release_id": turn.source_release_id,
                    "snapshot_sha256": turn.snapshot_sha256,
                    "created_at": turn.created_at.isoformat(),
                    "updated_at": turn.updated_at.isoformat(),
                }
                for turn in turns
            ],
            "messages": [
                {
                    "id": str(msg.id),
                    "turn_id": str(msg.turn_id),
                    "role": msg.role,
                    "content": msg.content,
                    "created_at": msg.created_at.isoformat(),
                }
                for msg in messages
            ],
        }
