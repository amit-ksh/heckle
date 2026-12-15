from unittest.mock import MagicMock

from sqlalchemy import inspect, text
from test_data_model import isolated_db as isolated_db

from heckle.core.config import Settings
from heckle.storage import get_audio, put_audio, recording_client, sign_audio


def test_no_bucket_means_no_s3_client_and_local_files(tmp_path):
    settings = Settings(_env_file=None, environment="dev", recordings_dir=tmp_path)
    assert recording_client(settings) is None
    put_audio(settings, "recordings/a.wav", b"audio")
    assert get_audio(settings, "recordings/a.wav") == b"audio"


def test_bucket_selects_an_s3_client_using_the_default_credential_chain(monkeypatch):
    constructor = MagicMock()
    monkeypatch.setattr("heckle.storage.boto3.client", constructor)
    settings = Settings(_env_file=None, recordings_bucket="heckle-recordings")
    assert recording_client(settings) is constructor.return_value
    args, kwargs = constructor.call_args
    assert args == ("s3",)
    assert kwargs["region_name"] == "ap-southeast-2"
    assert kwargs["config"].signature_version == "s3v4"
    assert not {"endpoint_url", "aws_access_key_id", "aws_secret_access_key"} & set(kwargs)


def test_s3_storage_uses_the_bucket_and_presigns_for_five_minutes(monkeypatch):
    client = MagicMock()
    client.generate_presigned_url.return_value = "https://signed.example/key"
    monkeypatch.setattr("heckle.storage.boto3.client", MagicMock(return_value=client))
    settings = Settings(_env_file=None, recordings_bucket="heckle-recordings")
    put_audio(settings, "r/c.mp3", b"x")
    client.put_object.assert_called_once_with(
        Bucket="heckle-recordings", Key="r/c.mp3", Body=b"x", ContentType="audio/mpeg"
    )
    url, _ = sign_audio(settings, "r/c.mp3")
    assert url == "https://signed.example/key"
    client.generate_presigned_url.assert_called_once_with(
        "get_object", Params={"Bucket": "heckle-recordings", "Key": "r/c.mp3"}, ExpiresIn=300
    )


async def test_migration_0013_renames_columns_and_backfills_and_reverses(isolated_db):
    from alembic import command
    from alembic.config import Config
    from test_data_model import CONFIG_PATH

    def to(connection, revision):
        config = Config(str(CONFIG_PATH))
        config.attributes["connection"] = connection
        if revision == "0012":
            command.upgrade(config, "0012")
        elif revision == "head":
            command.upgrade(config, "head")
        else:
            command.downgrade(config, "0012")

    async with isolated_db.begin() as connection:
        await connection.run_sync(to, "0012")
        await connection.execute(
            text(
                "INSERT INTO workspaces (id, name, clerk_org_id) VALUES "
                "('wsp_p', 'P', 'personal:user_a'), ('wsp_o', 'O', 'org_x'), ('wsp_n', 'N', NULL)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO members (id, workspace_id, clerk_user_id, role, clerk_event_at) "
                "VALUES ('mem_a', 'wsp_p', 'user_a', 'admin', 5)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO credits "
                "(workspace_id, plan, starts_at, amount, reset_at, clerk_event_at)"
                " VALUES ('wsp_p', 'free', now(), 30, now() + interval '1 day', 77)"
            )
        )

    async with isolated_db.begin() as connection:
        await connection.run_sync(to, "head")
        rows = (
            await connection.execute(
                text("SELECT id, scope_key, personal FROM workspaces ORDER BY id")
            )
        ).all()
        assert rows == [
            ("wsp_n", None, False),
            ("wsp_o", "org_x", False),
            ("wsp_p", "personal:user_a", True),
        ]
        assert (await connection.execute(text("SELECT user_id FROM members"))).scalar() == "user_a"
        assert (await connection.execute(text("SELECT event_at FROM credits"))).scalar() == 77
        columns = await connection.run_sync(
            lambda conn: {c["name"] for c in inspect(conn).get_columns("members")}
        )
        assert "clerk_event_at" not in columns and "user_id" in columns
        invite_columns = await connection.run_sync(
            lambda conn: {c["name"] for c in inspect(conn).get_columns("workspace_invites")}
        )
        assert invite_columns == {
            "id",
            "workspace_id",
            "email",
            "role",
            "token_hash",
            "invited_by",
            "expires_at",
            "accepted_at",
            "accepted_by",
            "revoked_at",
            "created_at",
        }
        indexes = await connection.run_sync(
            lambda conn: inspect(conn).get_indexes("workspace_invites")
        )
        assert ["workspace_id", "email"] in [index["column_names"] for index in indexes]
        uniques = await connection.run_sync(
            lambda conn: inspect(conn).get_unique_constraints("workspace_invites")
        )
        assert ["token_hash"] in [u["column_names"] for u in uniques]

    async with isolated_db.begin() as connection:
        await connection.run_sync(to, "down")
        tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert "workspace_invites" not in tables
        assert (
            await connection.execute(text("SELECT clerk_org_id FROM workspaces WHERE id = 'wsp_p'"))
        ).scalar() == "personal:user_a"
        assert (
            await connection.execute(text("SELECT clerk_user_id FROM members"))
        ).scalar() == "user_a"
        assert (await connection.execute(text("SELECT clerk_event_at FROM credits"))).scalar() == 77
        workspace_columns = await connection.run_sync(
            lambda conn: {c["name"] for c in inspect(conn).get_columns("workspaces")}
        )
        assert "personal" not in workspace_columns
        await connection.run_sync(to, "head")
