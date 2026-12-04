"""Store recurring workspace credit grants."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "credits",
        sa.Column("workspace_id", sa.String(40), nullable=False),
        sa.Column("plan", sa.String(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reset_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("clerk_event_at", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "plan", "starts_at"),
        sa.CheckConstraint(
            "amount > 0 AND reset_at > starts_at", name=op.f("ck_credits_valid_grant")
        ),
    )


def downgrade() -> None:
    op.drop_table("credits")
