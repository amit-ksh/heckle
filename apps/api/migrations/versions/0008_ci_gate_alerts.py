"""Add workspace API keys, CI checks, and alert delivery tracking."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def record_columns() -> tuple[sa.Column, ...]:
    return (
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(40),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("billing_features", JSONB()))
    op.add_column("workspaces", sa.Column("billing_observed_at", sa.BigInteger()))
    op.add_column("workspaces", sa.Column("billing_expires_at", sa.DateTime(timezone=True)))
    op.add_column("credits", sa.Column("low_alerted_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint("uq_members_id_workspace_id", "members", ["id", "workspace_id"])
    op.create_table(
        "api_keys",
        *record_columns(),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("prefix", sa.String(8), nullable=False),
        sa.Column("secret_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("created_by", sa.String(40), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["created_by", "workspace_id"], ["members.id", "members.workspace_id"]
        ),
    )
    op.create_table(
        "ci_checks",
        *record_columns(),
        sa.Column("agent_id", sa.String(40), nullable=False),
        sa.Column("run_id", sa.String(40)),
        sa.Column("idempotency_key", sa.String(255)),
        sa.Column("commit_sha", sa.String()),
        sa.Column("ref", sa.String()),
        sa.Column("repo", sa.String()),
        sa.Column("pr_number", sa.Integer()),
        sa.Column("refusal", JSONB()),
        sa.UniqueConstraint(
            "workspace_id", "idempotency_key", name="uq_ci_checks_workspace_id_idempotency_key"
        ),
        sa.UniqueConstraint("workspace_id", "run_id", name="uq_ci_checks_workspace_id_run_id"),
        sa.ForeignKeyConstraint(["agent_id", "workspace_id"], ["agents.id", "agents.workspace_id"]),
        sa.ForeignKeyConstraint(["run_id", "workspace_id"], ["runs.id", "runs.workspace_id"]),
    )
    op.create_table(
        "alert_channels",
        *record_columns(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("target_url", sa.String(), nullable=False),
        sa.Column("events", JSONB(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("signing_secret", sa.String()),
    )
    op.create_table(
        "alert_deliveries",
        *record_columns(),
        sa.Column("channel_id", sa.String(40), nullable=False),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("event_key", sa.String(), nullable=False),
        sa.Column("payload", JSONB()),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("response_code", sa.Integer()),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.UniqueConstraint("workspace_id", "channel_id", "event", "event_key", "attempt"),
    )
    for table in ("api_keys", "ci_checks", "alert_channels", "alert_deliveries"):
        op.create_index(f"ix_{table}_workspace_id", table, ["workspace_id"])


def downgrade() -> None:
    for table in ("alert_deliveries", "alert_channels", "ci_checks", "api_keys"):
        op.drop_table(table)
    op.drop_constraint("uq_members_id_workspace_id", "members", type_="unique")
    op.drop_column("credits", "low_alerted_at")
    for column in ("billing_expires_at", "billing_observed_at", "billing_features"):
        op.drop_column("workspaces", column)
