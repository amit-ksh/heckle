"""Number runs and store claim summaries, grouped findings and call costs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("number", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE runs SET number = ordered.number
        FROM (
            SELECT id, workspace_id,
                   row_number() OVER (PARTITION BY workspace_id ORDER BY created_at, id) AS number
            FROM runs
        ) AS ordered
        WHERE runs.id = ordered.id AND runs.workspace_id = ordered.workspace_id
    """)
    op.alter_column("runs", "number", nullable=False)
    op.create_unique_constraint(
        op.f("uq_runs_workspace_id_number"), "runs", ["workspace_id", "number"]
    )
    for name in ("actual_cost", "reserved_cost"):
        op.add_column(
            "calls", sa.Column(name, sa.Numeric(18, 8), server_default="0", nullable=False)
        )
    op.add_column("claims", sa.Column("summary", sa.String(), nullable=True))
    op.add_column(
        "findings",
        sa.Column(
            "dimensions", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("findings", "dimensions")
    op.drop_column("claims", "summary")
    op.drop_column("calls", "reserved_cost")
    op.drop_column("calls", "actual_cost")
    op.drop_constraint(op.f("uq_runs_workspace_id_number"), "runs", type_="unique")
    op.drop_column("runs", "number")
