"""Store failure reasons for gauntlet generation and alert delivery."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gauntlets", sa.Column("generation_error", sa.String()))
    op.add_column("alert_deliveries", sa.Column("error", sa.String()))


def downgrade() -> None:
    op.drop_column("alert_deliveries", "error")
    op.drop_column("gauntlets", "generation_error")
