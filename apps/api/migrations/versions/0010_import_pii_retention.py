"""Store imported call metadata and workspace retention settings."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("redact_report_cards", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("workspaces", sa.Column("retention_days_override", sa.Integer()))
    op.add_column(
        "calls", sa.Column("imported", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("calls", sa.Column("purged_at", sa.DateTime(timezone=True)))
    op.add_column("calls", sa.Column("redaction_map", JSONB()))
    op.add_column("calls", sa.Column("archived_receipts", JSONB()))
    op.add_column("locked_tests", sa.Column("deleted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("locked_tests", "deleted_at")
    for column in ("archived_receipts", "redaction_map", "purged_at", "imported"):
        op.drop_column("calls", column)
    op.drop_column("workspaces", "retention_days_override")
    op.drop_column("workspaces", "redact_report_cards")
