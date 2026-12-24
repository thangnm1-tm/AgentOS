"""W3 artifacts and tool_audit_logs schema, least-privilege immutable grants, and FORCE RLS.

Revision ID: 0003_w3_artifacts_tools
Revises: 0002_w2_runtime
Create Date: 2026-12-24 16:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0003_w3_artifacts_tools"
down_revision = "0002_w2_runtime"
branch_labels = None
depends_on = None

W3_RLS_TABLES = ("artifacts", "tool_audit_logs")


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
        "artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("storage_relpath", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_artifacts_size_bytes_non_negative"),
        sa.CheckConstraint(
            "source_kind IN ('upload','tool_spillover')",
            name="ck_artifacts_source_kind",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "created_by_identity_id"],
            ["memberships.workspace_id", "memberships.identity_id"],
            name="fk_artifacts_workspace_member",
        ),
        sa.UniqueConstraint("storage_relpath", name="uq_artifacts_storage_relpath"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_artifacts_workspace_id_id"),
    )

    op.create_index(
        "ix_artifacts_workspace_created_at",
        "artifacts",
        ["workspace_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "tool_audit_logs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("identity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("tool_name", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.Text(), nullable=False),
        sa.Column("reason_code", sa.Text(), nullable=False),
        sa.Column("request_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("response_sha256", sa.CHAR(length=64), nullable=True),
        sa.Column("handler_invoked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("output_truncated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("truncated_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("spillover_artifact_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "decision IN ('allow','deny_policy','deny_schema','deny_scope','error')",
            name="ck_tool_audit_logs_decision",
        ),
        sa.CheckConstraint(
            "truncated_bytes >= 0",
            name="ck_tool_audit_logs_truncated_bytes_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "identity_id"],
            ["memberships.workspace_id", "memberships.identity_id"],
            name="fk_tool_audit_logs_workspace_member",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "turn_id"],
            ["turns.workspace_id", "turns.id"],
            name="fk_tool_audit_logs_workspace_turn",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "spillover_artifact_id"],
            ["artifacts.workspace_id", "artifacts.id"],
            name="fk_tool_audit_logs_workspace_spillover_artifact",
        ),
    )

    op.create_index(
        "ix_tool_audit_logs_workspace_created_at",
        "tool_audit_logs",
        ["workspace_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_tool_audit_logs_workspace_turn",
        "tool_audit_logs",
        ["workspace_id", "turn_id"],
    )

    # Immutable / append-only grants to agentos_app (no UPDATE, no DELETE).
    # No new grants are issued to agentos_worker.
    op.execute("GRANT SELECT, INSERT ON TABLE artifacts TO agentos_app")
    op.execute("GRANT SELECT, INSERT ON TABLE tool_audit_logs TO agentos_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE tool_audit_logs_id_seq TO agentos_app")

    # Enforce FORCE RLS scoped exclusively to agentos_app.
    for table_name in W3_RLS_TABLES:
        predicate = _rls_predicate(table_name)
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table_name}_workspace_member_policy "
            f"ON public.{table_name} "
            f"FOR ALL TO agentos_app "
            f"USING ({predicate}) "
            f"WITH CHECK ({predicate})"
        )


def downgrade() -> None:
    for table_name in reversed(W3_RLS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table_name}_workspace_member_policy ON public.{table_name}")
        op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY")

    op.execute("REVOKE USAGE, SELECT ON SEQUENCE tool_audit_logs_id_seq FROM agentos_app")
    op.execute("REVOKE SELECT, INSERT ON TABLE tool_audit_logs FROM agentos_app")
    op.execute("REVOKE SELECT, INSERT ON TABLE artifacts FROM agentos_app")

    op.drop_index("ix_tool_audit_logs_workspace_turn", table_name="tool_audit_logs")
    op.drop_index("ix_tool_audit_logs_workspace_created_at", table_name="tool_audit_logs")
    op.drop_table("tool_audit_logs")

    op.drop_index("ix_artifacts_workspace_created_at", table_name="artifacts")
    op.drop_table("artifacts")
