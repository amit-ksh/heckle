"""Store measured Twilio durations and distinguish voicemail calls."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_STATUSES = (
    "queued",
    "dialing",
    "in_call",
    "judging",
    "done",
    "no_answer",
    "couldnt_connect",
    "timed_out",
    "cancelled",
    "interrupted_by_infra",
)


def set_call_statuses(statuses: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_calls_call_status"), "calls", type_="check")
    op.create_check_constraint(
        op.f("ck_calls_call_status"), "calls", sa.column("status").in_(statuses)
    )


def upgrade() -> None:
    op.add_column("calls", sa.Column("provider_duration_seconds", sa.Integer()))
    op.add_column("calls", sa.Column("recording_duration_seconds", sa.Integer()))
    set_call_statuses((*_STATUSES, "voicemail"))


def downgrade() -> None:
    op.execute("UPDATE calls SET status = 'no_answer' WHERE status = 'voicemail'")
    set_call_statuses(_STATUSES)
    op.drop_column("calls", "recording_duration_seconds")
    op.drop_column("calls", "provider_duration_seconds")
