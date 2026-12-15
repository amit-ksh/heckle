"""Own workspaces, members and invites instead of mirroring Clerk."""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("workspaces", "clerk_org_id", new_column_name="scope_key")
    op.execute(
        "ALTER TABLE workspaces RENAME CONSTRAINT uq_workspaces_clerk_org_id_ "
        "TO uq_workspaces_scope_key_"
    )
    op.add_column(
        "workspaces",
        sa.Column("personal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute("UPDATE workspaces SET personal = true WHERE scope_key LIKE 'personal:%'")

    op.alter_column("members", "clerk_user_id", new_column_name="user_id")
    op.execute(
        "ALTER TABLE members RENAME CONSTRAINT uq_members_workspace_id_clerk_user_id "
        "TO uq_members_workspace_id_user_id"
    )
    op.drop_column("members", "clerk_event_at")
    op.alter_column("credits", "clerk_event_at", new_column_name="event_at")

    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("workspace_id", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.String(length=40), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workspace_invites_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by", "workspace_id"],
            ["members.id", "members.workspace_id"],
            name=op.f("fk_workspace_invites_invited_by_members"),
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by", "workspace_id"],
            ["members.id", "members.workspace_id"],
            name=op.f("fk_workspace_invites_accepted_by_members"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_invites")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_workspace_invites_token_hash_")),
    )
    op.create_index(
        op.f("ix_workspace_invites_workspace_id"), "workspace_invites", ["workspace_id"]
    )
    op.create_index(
        "ix_workspace_invites_workspace_email", "workspace_invites", ["workspace_id", "email"]
    )


def downgrade() -> None:
    op.drop_table("workspace_invites")
    op.alter_column("credits", "event_at", new_column_name="clerk_event_at")
    op.add_column("members", sa.Column("clerk_event_at", sa.BigInteger(), nullable=True))
    op.execute(
        "ALTER TABLE members RENAME CONSTRAINT uq_members_workspace_id_user_id "
        "TO uq_members_workspace_id_clerk_user_id"
    )
    op.alter_column("members", "user_id", new_column_name="clerk_user_id")
    op.drop_column("workspaces", "personal")
    op.execute(
        "ALTER TABLE workspaces RENAME CONSTRAINT uq_workspaces_scope_key_ "
        "TO uq_workspaces_clerk_org_id_"
    )
    op.alter_column("workspaces", "scope_key", new_column_name="clerk_org_id")
