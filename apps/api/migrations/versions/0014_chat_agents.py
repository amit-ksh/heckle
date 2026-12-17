"""Let an agent be a text chatbot as well as a phone number."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents", sa.Column("channel", sa.String(), server_default="voice", nullable=False)
    )
    op.add_column("agents", sa.Column("chat_url", sa.String(), nullable=True))
    op.add_column("agents", sa.Column("chat_format", sa.String(), nullable=True))
    op.add_column("agents", sa.Column("chat_model", sa.String(), nullable=True))
    op.add_column("agents", sa.Column("chat_auth_encrypted", sa.String(), nullable=True))
    op.alter_column("agents", "phone_number", existing_type=sa.String(length=16), nullable=True)
    op.create_check_constraint(
        op.f("ck_agents_channel_target"),
        "agents",
        "(channel = 'voice' AND phone_number IS NOT NULL AND chat_url IS NULL)"
        " OR (channel = 'chat' AND phone_number IS NULL AND chat_url IS NOT NULL)",
    )


def downgrade() -> None:
    chat_agents = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM agents WHERE channel = 'chat'")
    )
    if chat_agents:
        raise RuntimeError(
            f"Cannot downgrade: {chat_agents} chat agent(s) exist and have no phone number. "
            "Delete them first."
        )
    op.drop_constraint(op.f("ck_agents_channel_target"), "agents", type_="check")
    op.alter_column("agents", "phone_number", existing_type=sa.String(length=16), nullable=False)
    for column in ("chat_auth_encrypted", "chat_model", "chat_format", "chat_url", "channel"):
        op.drop_column("agents", column)
