"""W1.2/W3.2 Preserve membership history while withdrawing access."""

import sqlalchemy as sa
from alembic import op

revision = "0004_active_membership"
down_revision = "0003_w3_artifacts_tools"
branch_labels = None
depends_on = None

_TABLES = (
    "sessions",
    "turns",
    "messages",
    "idempotency_requests",
    "turn_events",
    "turn_step_results",
    "artifacts",
    "tool_audit_logs",
)


def _policies(active_only: bool) -> None:
    for table in _TABLES:
        role = "agentos_app"
        if not active_only and table in {"sessions", "messages", "idempotency_requests"}:
            role = "PUBLIC"
        active = " AND m.revoked_at IS NULL" if active_only else ""
        predicate = (
            "workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid "
            "AND EXISTS (SELECT 1 FROM public.memberships m "
            f"WHERE m.workspace_id = public.{table}.workspace_id "
            "AND m.identity_id = NULLIF(current_setting('app.identity_id', true), '')::uuid"
            f"{active})"
        )
        op.execute(
            f"ALTER POLICY {table}_workspace_member_policy ON public.{table} TO {role} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )


def upgrade() -> None:
    op.add_column("memberships", sa.Column("revoked_at", sa.DateTime(timezone=True)))
    _policies(True)


def downgrade() -> None:
    # Dropping this column on a live workspace would silently restore access.
    op.execute("LOCK TABLE public.memberships IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM memberships WHERE revoked_at IS NOT NULL)")):
        raise RuntimeError("Downgrade blocked by revoked memberships")
    _policies(False)
    op.drop_column("memberships", "revoked_at")
