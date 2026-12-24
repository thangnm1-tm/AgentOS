"""W2 runtime foundation: turn leasing, checkpoints, step results, events, worker role RLS.

Revision ID: 0002_w2_runtime
Revises: 0001_w1_core
Create Date: 2026-12-24 15:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0002_w2_runtime"
down_revision = "0001_w1_core"
branch_labels = None
depends_on = None

W2_RLS_TABLES = ("turn_step_results", "turn_events")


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
    # 1. Extend turns with leasing, cancellation, checkpointing, retry, and error metadata.
    op.alter_column(
        "turns",
        "result_json",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=True,
    )
    op.add_column(
        "turns",
        sa.Column("revision", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column("turns", sa.Column("lease_owner", sa.Text(), nullable=True))
    op.add_column(
        "turns",
        sa.Column("lease_epoch", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("turns", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "turns",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("turns", sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("turns", sa.Column("cancel_requested_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column(
        "turns",
        sa.Column("checkpoint_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "turns",
        sa.Column("checkpoint_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column(
        "turns",
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "turns",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("3")),
    )
    op.add_column("turns", sa.Column("error_code", sa.Text(), nullable=True))
    op.add_column("turns", sa.Column("error_detail", sa.Text(), nullable=True))

    op.create_foreign_key(
        "fk_turns_cancel_requested_by",
        "turns",
        "identities",
        ["cancel_requested_by"],
        ["id"],
    )

    op.drop_constraint("ck_turns_status", "turns", type_="check")
    op.create_check_constraint(
        "ck_turns_status",
        "turns",
        "status IN ('queued','running','completed','failed','cancelled')",
    )

    op.create_index(
        "ix_turns_claimable",
        "turns",
        ["status", "lease_expires_at", "created_at"],
    )

    # 2. Create turn_step_results table for idempotent step checkpoints.
    op.create_table(
        "turn_step_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_name", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("result_digest", sa.CHAR(length=64), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("lease_epoch", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "turn_id"],
            ["turns.workspace_id", "turns.id"],
            name="fk_turn_step_results_workspace_turn",
        ),
        sa.UniqueConstraint("workspace_id", "turn_id", "step_name", name="uq_turn_step_results_turn_step"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_turn_step_results_workspace_id_id"),
    )

    # 3. Create append-only turn_events ledger table.
    op.create_table(
        "turn_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("from_status", sa.Text(), nullable=True),
        sa.Column("to_status", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("lease_epoch", sa.Integer(), nullable=True),
        sa.Column(
            "payload_json",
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
        sa.ForeignKeyConstraint(
            ["workspace_id", "turn_id"],
            ["turns.workspace_id", "turns.id"],
            name="fk_turn_events_workspace_turn",
        ),
        sa.UniqueConstraint("workspace_id", "turn_id", "seq", name="uq_turn_events_turn_seq"),
    )

    # 4. Least-privilege grants to agentos_app and agentos_worker.
    op.execute("GRANT SELECT ON TABLE turn_step_results TO agentos_app")
    op.execute("GRANT SELECT, INSERT ON TABLE turn_events TO agentos_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE turn_events_id_seq TO agentos_app")

    op.execute("GRANT USAGE ON SCHEMA public TO agentos_worker")
    op.execute("GRANT SELECT, UPDATE ON TABLE turns TO agentos_worker")
    op.execute("GRANT SELECT, INSERT ON TABLE turn_step_results, turn_events TO agentos_worker")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE turn_events_id_seq TO agentos_worker")

    # 5. Enforce FORCE RLS on new tables and configure role-scoped policies.
    for table_name in W2_RLS_TABLES:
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

    # Scope turns_workspace_member_policy to agentos_app only so agentos_worker does not
    # trigger privilege checks on public.memberships (which agentos_worker has no access to).
    op.execute("ALTER POLICY turns_workspace_member_policy ON public.turns TO agentos_app")

    op.execute(
        "CREATE POLICY turns_worker_runtime_policy "
        "ON public.turns FOR ALL TO agentos_worker USING (true) WITH CHECK (true)"
    )
    op.execute(
        "CREATE POLICY turn_step_results_worker_runtime_policy "
        "ON public.turn_step_results FOR ALL TO agentos_worker USING (true) WITH CHECK (true)"
    )
    op.execute(
        "CREATE POLICY turn_events_worker_runtime_policy "
        "ON public.turn_events FOR ALL TO agentos_worker USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS turn_events_worker_runtime_policy ON public.turn_events")
    op.execute("DROP POLICY IF EXISTS turn_step_results_worker_runtime_policy ON public.turn_step_results")
    op.execute("DROP POLICY IF EXISTS turns_worker_runtime_policy ON public.turns")

    op.execute("ALTER POLICY turns_workspace_member_policy ON public.turns TO PUBLIC")

    for table_name in reversed(W2_RLS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table_name}_workspace_member_policy ON public.{table_name}")
        op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY")

    op.execute("REVOKE USAGE, SELECT ON SEQUENCE turn_events_id_seq FROM agentos_worker")
    op.execute("REVOKE SELECT, INSERT ON TABLE turn_step_results, turn_events FROM agentos_worker")
    op.execute("REVOKE SELECT, UPDATE ON TABLE turns FROM agentos_worker")

    op.execute("REVOKE USAGE, SELECT ON SEQUENCE turn_events_id_seq FROM agentos_app")
    op.execute("REVOKE SELECT, INSERT ON TABLE turn_events FROM agentos_app")
    op.execute("REVOKE SELECT ON TABLE turn_step_results FROM agentos_app")

    op.drop_table("turn_events")
    op.drop_table("turn_step_results")

    op.drop_index("ix_turns_claimable", table_name="turns")

    op.drop_constraint("ck_turns_status", "turns", type_="check")
    op.create_check_constraint(
        "ck_turns_status",
        "turns",
        "status IN ('queued','completed','failed')",
    )

    op.drop_constraint("fk_turns_cancel_requested_by", "turns", type_="foreignkey")

    op.drop_column("turns", "error_detail")
    op.drop_column("turns", "error_code")
    op.drop_column("turns", "max_attempts")
    op.drop_column("turns", "attempt_count")
    op.drop_column("turns", "checkpoint_version")
    op.drop_column("turns", "checkpoint_json")
    op.drop_column("turns", "cancel_requested_by")
    op.drop_column("turns", "cancel_requested_at")
    op.drop_column("turns", "cancel_requested")
    op.drop_column("turns", "lease_expires_at")
    op.drop_column("turns", "lease_epoch")
    op.drop_column("turns", "lease_owner")
    op.drop_column("turns", "revision")

    # Assumes no NULL result_json rows exist (standard for clean/empty-DB roundtrip).
    op.alter_column(
        "turns",
        "result_json",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=False,
    )
