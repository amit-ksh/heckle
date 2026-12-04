"""Track the source of workspace billing snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("billing_source", sa.String()))


def downgrade() -> None:
    op.drop_column("workspaces", "billing_source")
