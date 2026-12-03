"""Store simulated agent behavior and gauntlet generation state."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("simulated_agent_bug", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "gauntlets",
        sa.Column("generation_status", sa.String(), server_default="ready", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("gauntlets", "generation_status")
    op.drop_column("agents", "simulated_agent_bug")
