"""W1 core schema, composite FKs, least-privilege grants, and FORCE RLS.

Revision ID: 0001_w1_core
Revises:
Create Date: 2026-12-24 14:20:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0001_w1_core"
down_revision = None
branch_labels = None
depends_on = None

RLS_TABLES = ("sessions", "turns", "messages", "idempotency_requests")


def _rls_predicate(table_name: str) -> str:
    return (
        f"workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid "
        f"AND EXISTS ("
        f"SELECT 1 FROM public.memberships m "
        f"WHERE m.workspace_id = public.{table_name}.workspace_id "
        f"AND m.identity_id = NULLIF(current_setting('app.identity_id', true), '')::uuid"
        f")"
    )


def upgrade() -> None:
    op.create_table(
        "identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("username", name="uq_identities_username"),
    )

    op.create_table(
        "auth_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["identity_id"], ["identities.id"], name="fk_auth_tokens_identity"),
        sa.UniqueConstraint("token_hash", name="uq_auth_tokens_token_hash"),
    )

    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("slug", name="uq_workspaces_slug"),
    )

    op.create_table(
        "memberships",
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("role IN ('owner','member','reader')", name="ck_memberships_role"),
        sa.ForeignKeyConstraint(["identity_id"], ["identities.id"], name="fk_memberships_identity"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_memberships_workspace"),
        sa.PrimaryKeyConstraint("workspace_id", "identity_id", name="pk_memberships"),
    )

    op.create_table(
        "sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_identity_id"], ["identities.id"], name="fk_sessions_created_by_identity"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_sessions_workspace"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "created_by_identity_id"],
            ["memberships.workspace_id", "memberships.identity_id"],
            name="fk_sessions_workspace_member",
        ),
        sa.UniqueConstraint("workspace_id", "id", name="uq_sessions_workspace_id_id"),
    )

    op.create_table(
        "turns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_release_id", sa.BigInteger(), nullable=False),
        sa.Column("snapshot_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("status IN ('queued','completed','failed')", name="ck_turns_status"),
        sa.CheckConstraint("mode = 'direct_lookup_no_ai'", name="ck_turns_mode"),
        sa.CheckConstraint("source_kind = 'public_github_release'", name="ck_turns_source_kind"),
        sa.ForeignKeyConstraint(
            ["created_by_identity_id"], ["identities.id"], name="fk_turns_created_by_identity"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "created_by_identity_id"],
            ["memberships.workspace_id", "memberships.identity_id"],
            name="fk_turns_workspace_member",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "session_id"],
            ["sessions.workspace_id", "sessions.id"],
            name="fk_turns_workspace_session",
        ),
        sa.UniqueConstraint("workspace_id", "id", name="uq_turns_workspace_id_id"),
    )

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("role IN ('user','assistant','system')", name="ck_messages_role"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "session_id"],
            ["sessions.workspace_id", "sessions.id"],
            name="fk_messages_workspace_session",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "turn_id"],
            ["turns.workspace_id", "turns.id"],
            name="fk_messages_workspace_turn",
        ),
    )

    op.create_table(
        "idempotency_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("route", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("payload_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["identity_id"], ["identities.id"], name="fk_idempotency_requests_identity"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "identity_id"],
            ["memberships.workspace_id", "memberships.identity_id"],
            name="fk_idempotency_requests_workspace_member",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "turn_id"],
            ["turns.workspace_id", "turns.id"],
            name="fk_idempotency_requests_workspace_turn",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "identity_id",
            "route",
            "idempotency_key",
            name="uq_idempotency_requests_scope_key",
        ),
    )

    # Least-privilege grants to runtime role agentos_app.
    op.execute("GRANT USAGE ON SCHEMA public TO agentos_app")
    op.execute("GRANT SELECT ON TABLE alembic_version, identities, workspaces, memberships TO agentos_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE "
        "auth_tokens, sessions, turns, messages, idempotency_requests TO agentos_app"
    )

    # Enforce row-level security (including owner) on workspace-scoped tables.
    for table_name in RLS_TABLES:
        predicate = _rls_predicate(table_name)
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table_name}_workspace_member_policy "
            f"ON public.{table_name} "
            f"FOR ALL "
            f"USING ({predicate}) "
            f"WITH CHECK ({predicate})"
        )


def downgrade() -> None:
    for table_name in reversed(RLS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table_name}_workspace_member_policy ON public.{table_name}")
        op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY")

    op.drop_table("idempotency_requests")
    op.drop_table("messages")
    op.drop_table("turns")
    op.drop_table("sessions")
    op.drop_table("memberships")
    op.drop_table("workspaces")
    op.drop_table("auth_tokens")
    op.drop_table("identities")
