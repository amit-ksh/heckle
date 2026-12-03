"""Store agent profile details, finding resolutions and pending verifications."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("name", sa.String(), server_default="Agent", nullable=False))
    op.add_column("agents", sa.Column("prompt", sa.String()))
    op.add_column("agent_versions", sa.Column("prompt", sa.String()))
    op.add_column("findings", sa.Column("resolution_reason", sa.String()))
    op.alter_column("verifications", "outcome", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM verifications WHERE outcome IS NULL")
    op.alter_column("verifications", "outcome", nullable=False)
    op.drop_column("findings", "resolution_reason")
    op.drop_column("agent_versions", "prompt")
    op.drop_column("agents", "prompt")
    op.drop_column("agents", "name")
