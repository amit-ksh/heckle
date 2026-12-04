"""Store custom heckler profiles, membership sync state, and preview costs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hecklers", sa.Column("profile", JSONB(), server_default="{}", nullable=False))
    for table in ("agents", "hecklers"):
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column(
        "agents",
        sa.Column("simulated_security_bug", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column("members", sa.Column("name", sa.String()))
    op.add_column("members", sa.Column("email", sa.String()))
    op.add_column("members", sa.Column("clerk_event_at", sa.BigInteger()))
    op.add_column(
        "members", sa.Column("removed", sa.Boolean(), server_default="false", nullable=False)
    )
    op.alter_column("cost_ledger", "call_id", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM cost_ledger WHERE call_id IS NULL")
    op.alter_column("cost_ledger", "call_id", nullable=False)
    op.drop_column("members", "removed")
    op.drop_column("members", "clerk_event_at")
    op.drop_column("members", "email")
    op.drop_column("members", "name")
    op.drop_column("agents", "simulated_security_bug")
    for table in ("agents", "hecklers"):
        op.drop_column(table, "deleted_at")
    op.drop_column("hecklers", "profile")
