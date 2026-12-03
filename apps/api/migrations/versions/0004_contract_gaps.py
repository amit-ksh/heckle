"""Store locked findings, connection failures and public report claims."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

FINDING_STATUSES = "'open', 'confirmed', 'not_a_bug'"
VERIFICATION_RESULTS = "'fix_verified', 'still_failing', 'new_failure'"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_findings_finding_status"), "findings", type_="check")
    op.create_check_constraint(
        op.f("ck_findings_finding_status"),
        "findings",
        f"status IN ({FINDING_STATUSES}, 'locked')",
    )
    op.execute(
        """
        UPDATE findings SET status = 'locked'
        FROM locked_tests
        WHERE findings.workspace_id = locked_tests.workspace_id
          AND findings.id = locked_tests.source_finding_id
        """
    )
    op.drop_constraint(op.f("ck_verifications_verification_result"), "verifications", type_="check")
    op.alter_column("verifications", "outcome", type_=sa.String(17), existing_nullable=True)
    op.create_check_constraint(
        op.f("ck_verifications_verification_result"),
        "verifications",
        f"outcome IN ({VERIFICATION_RESULTS}, 'connection_failed')",
    )
    op.execute(
        """
        UPDATE verifications SET outcome = 'connection_failed'
        FROM calls
        WHERE verifications.workspace_id = calls.workspace_id
          AND verifications.after_call_id = calls.id
          AND calls.status IN ('no_answer', 'couldnt_connect', 'timed_out', 'interrupted_by_infra')
        """
    )
    op.add_column(
        "report_cards",
        sa.Column(
            "claimed_workspace_id",
            sa.String(40),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
        ),
    )


def downgrade() -> None:
    op.drop_column("report_cards", "claimed_workspace_id")
    op.execute("UPDATE verifications SET outcome = NULL WHERE outcome = 'connection_failed'")
    op.drop_constraint(op.f("ck_verifications_verification_result"), "verifications", type_="check")
    op.alter_column("verifications", "outcome", type_=sa.String(13), existing_nullable=True)
    op.create_check_constraint(
        op.f("ck_verifications_verification_result"),
        "verifications",
        f"outcome IN ({VERIFICATION_RESULTS})",
    )
    op.execute("UPDATE findings SET status = 'confirmed' WHERE status = 'locked'")
    op.drop_constraint(op.f("ck_findings_finding_status"), "findings", type_="check")
    op.create_check_constraint(
        op.f("ck_findings_finding_status"), "findings", f"status IN ({FINDING_STATUSES})"
    )
