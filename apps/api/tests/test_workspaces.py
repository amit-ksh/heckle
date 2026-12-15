from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from test_api import api as api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.domain import models as m

TEAM = {"pla": "o:team", "fea": "o:roles"}


async def new_team(client, headers, user="user_alex", name="Clinic QA"):
    """A team workspace created through the API, returned with its request headers."""
    owner = headers(user=user, org=None)
    created = await client.post("/workspaces", headers=owner, json={"name": name})
    assert created.status_code == 201, created.text
    workspace = created.json()
    auth = owner | {"X-Heckle-Workspace": workspace["id"]}
    return workspace, auth


async def upgrade(sessions, workspace_id, plan="team"):
    from heckle.tools.set_plan import set_plan

    async with sessions.begin() as session:
        await set_plan(session, workspace_id, plan)


async def test_workspace_list_provisions_and_orders_personal_first(api):
    client, headers, _, _ = api
    auth = headers(org=None)
    listed = (await client.get("/workspaces", headers=auth)).json()
    assert [(w["name"], w["role"], w["personal"], w["plan"]) for w in listed] == [
        ("Personal workspace", "admin", True, "free")
    ]
    team, _ = await new_team(client, headers, name="Team A")
    assert team == {
        "id": team["id"],
        "name": "Team A",
        "role": "admin",
        "personal": False,
        "plan": "free",
    }
    listed = (await client.get("/workspaces", headers=auth)).json()
    assert [w["name"] for w in listed] == ["Personal workspace", "Team A"]
    assert (await client.get("/workspaces")).status_code == 401
    for name in ("", "x" * 81):
        bad = await client.post("/workspaces", headers=auth, json={"name": name})
        assert bad.status_code == 422


async def test_workspace_header_selects_workspace_and_rejects_non_members(api):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    personal = headers(org=None)
    assert (await client.get("/workspace", headers=personal)).json()["name"] == "Personal workspace"
    assert (await client.get("/workspace", headers=auth)).json()["name"] == "Clinic QA"

    # Data is scoped to the selected workspace.
    body = {"name": "Line", "description": "Helps", "phone_number": "+14155550142"}
    agent = (await client.post("/agents", headers=auth, json=body)).json()
    assert agent["id"] not in [
        a["id"] for a in (await client.get("/agents", headers=personal)).json()["items"]
    ]
    assert (await client.get(f"/agents/{agent['id']}", headers=auth)).status_code == 200

    stranger = headers(user="user_eve", org=None) | {"X-Heckle-Workspace": team["id"]}
    denied = await client.get("/workspace", headers=stranger)
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"
    unknown = headers(org=None) | {"X-Heckle-Workspace": "wsp_" + "Z" * 26}
    assert (await client.get("/workspace", headers=unknown)).status_code == 403


async def test_member_name_and_email_follow_the_token(api, sessions):
    client, headers, _, _ = api
    _, auth = await new_team(client, headers)
    renamed = headers(user="user_alex", org=None, name="Alex Renamed", email="alex@new.example")
    await client.get(
        "/workspace", headers=renamed | {"X-Heckle-Workspace": auth["X-Heckle-Workspace"]}
    )
    async with sessions() as session:
        members = list(
            await session.scalars(select(m.Member).where(m.Member.user_id == "user_alex"))
        )
        assert {(row.name, row.email) for row in members} >= {("Alex Renamed", "alex@new.example")}


async def test_rename_workspace_including_personal(api):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    renamed = await client.patch("/workspace", headers=auth, json={"name": "Renamed"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Renamed"
    personal = headers(org=None)
    assert (await client.patch("/workspace", headers=personal, json={"name": "Mine"})).json()[
        "name"
    ] == "Mine"
    viewer = headers(user="user_view", org="org_x", member_role="viewer")
    assert (
        await client.patch("/workspace", headers=viewer, json={"name": "No"})
    ).status_code == 403


async def invite(client, auth, email="sam@example.test", role="tester"):
    return await client.post(
        "/workspace/invites", headers=auth, json={"email": email, "role": role}
    )


async def test_invite_lifecycle_create_list_revoke_and_replace(api, sessions):
    client, headers, _, settings = api
    team, auth = await new_team(client, headers)
    # Invites are a Team feature; the plan is stored on the workspace.
    assert (await invite(client, auth)).status_code == 403
    await upgrade(sessions, team["id"])

    created = await invite(client, auth, "Sam@Example.test ")
    assert created.status_code == 201, created.text
    first = created.json()
    assert set(first) == {
        "id",
        "email",
        "role",
        "invited_by",
        "created_at",
        "expires_at",
        "token",
        "url",
    }
    assert first["email"] == "sam@example.test" and first["role"] == "tester"
    assert first["url"] == f"{settings.public_web_url}/invite/{first['token']}"
    assert created.headers["cache-control"] == "no-store"
    expires = datetime.fromisoformat(first["expires_at"])
    assert timedelta(days=6, hours=23) < expires - datetime.now(UTC) <= timedelta(days=7)
    async with sessions() as session:
        stored = await session.scalar(select(m.WorkspaceInvite))
        assert stored.token_hash != first["token"] and len(stored.token_hash) == 64

    listed = (await client.get("/workspace/invites", headers=auth)).json()
    assert [row["id"] for row in listed] == [first["id"]] and "token" not in listed[0]

    # Re-inviting the same pending email replaces the old invite.
    second = (await invite(client, auth, "sam@example.test", "viewer")).json()
    listed = (await client.get("/workspace/invites", headers=auth)).json()
    assert [(row["id"], row["role"]) for row in listed] == [(second["id"], "viewer")]
    sam = headers(user="user_sam", org=None)
    assert (await client.get(f"/invites/{first['token']}", headers=sam)).status_code == 410

    revoked = await client.delete(f"/workspace/invites/{second['id']}", headers=auth)
    assert revoked.status_code == 204
    assert (
        await client.delete(f"/workspace/invites/{second['id']}", headers=auth)
    ).status_code == 204
    assert (await client.get("/workspace/invites", headers=auth)).json() == []
    gone = await client.post(f"/invites/{second['token']}/accept", headers=sam)
    assert gone.status_code == 410 and gone.json()["error"]["code"] == "invite_revoked"
    assert (
        await client.delete(f"/workspace/invites/inv_{'0' * 26}", headers=auth)
    ).status_code == 404
    async with sessions() as session:
        actions = list(
            await session.scalars(select(m.AuditLog.action).order_by(m.AuditLog.created_at))
        )
        assert actions.count("invite.created") == 2 and actions.count("invite.revoked") == 2 - 1


async def test_invite_permissions_and_personal_workspaces(api, sessions):
    client, headers, _, _ = api
    personal = headers(org=None)
    assert (await invite(client, personal)).status_code in (403, 409)
    await upgrade(sessions, (await client.get("/workspaces", headers=personal)).json()[0]["id"])
    refused = await invite(client, personal)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "conflict"

    team, auth = await new_team(client, headers)
    await upgrade(sessions, team["id"])
    assert (
        await client.post(
            "/workspace/invites", headers=auth, json={"email": "bad", "role": "tester"}
        )
    ).status_code == 422
    assert (
        await client.post(
            "/workspace/invites", headers=auth, json={"email": "a@b.co", "role": "boss"}
        )
    ).status_code == 422
    tester = headers(
        user="user_t",
        org=None,
    ) | {"X-Heckle-Workspace": team["id"]}
    created = (await invite(client, auth, "user_t@example.test")).json()
    await client.post(
        f"/invites/{created['token']}/accept", headers=headers(user="user_t", org=None)
    )
    assert (await invite(client, tester, "x@example.test")).status_code == 403
    assert (await client.get("/workspace/invites", headers=tester)).status_code == 403
    already = await invite(client, auth, "user_t@example.test")
    assert already.status_code == 409


async def test_accept_invite_flow_single_use_and_email_match(api, sessions):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    await upgrade(sessions, team["id"])
    created = (await invite(client, auth, "user_sam@example.test", "viewer")).json()
    token = created["token"]

    sam = headers(user="user_sam", org=None)
    preview = (await client.get(f"/invites/{token}", headers=sam)).json()
    assert preview == {
        "workspace_name": "Clinic QA",
        "role": "viewer",
        "inviter_name": "Alex",
        "expires_at": created["expires_at"],
        "email_matches": True,
    }
    other = headers(user="user_eve", org=None)
    assert (await client.get(f"/invites/{token}", headers=other)).json()["email_matches"] is False
    mismatch = await client.post(f"/invites/{token}/accept", headers=other)
    assert mismatch.status_code == 403 and mismatch.json()["error"]["code"] == "forbidden"
    assert (await client.get(f"/invites/{token}")).status_code == 401
    assert (await client.get("/invites/not-a-token", headers=sam)).status_code == 404

    # Email comparison is case-insensitive.
    shouting = headers(user="user_sam", org=None, email="USER_SAM@Example.TEST")
    accepted = await client.post(f"/invites/{token}/accept", headers=shouting)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {
        "id": team["id"],
        "name": "Clinic QA",
        "role": "viewer",
        "personal": False,
        "plan": "team",
    }
    replay = await client.post(f"/invites/{token}/accept", headers=sam)
    assert replay.status_code == 410 and replay.json()["error"]["code"] == "invite_used"
    assert (await client.get("/workspace/invites", headers=auth)).json() == []

    viewer = sam | {"X-Heckle-Workspace": team["id"]}
    assert (await client.get("/workspace", headers=viewer)).json()["role"] == "viewer"
    assert team["id"] in [w["id"] for w in (await client.get("/workspaces", headers=sam)).json()]
    members = (await client.get("/workspace/members", headers=auth)).json()
    assert {(row["user_id"], row["role"]) for row in members} == {
        ("user_alex", "admin"),
        ("user_sam", "viewer"),
    }
    async with sessions() as session:
        actions = list(await session.scalars(select(m.AuditLog.action)))
        assert "invite.accepted" in actions


async def test_expired_invites_are_rejected_and_hidden(api, sessions):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    await upgrade(sessions, team["id"])
    created = (await invite(client, auth, "user_sam@example.test")).json()
    async with sessions.begin() as session:
        row = await session.scalar(select(m.WorkspaceInvite))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    sam = headers(user="user_sam", org=None)
    expired = await client.post(f"/invites/{created['token']}/accept", headers=sam)
    assert expired.status_code == 410 and expired.json()["error"]["code"] == "invite_expired"
    assert (await client.get(f"/invites/{created['token']}", headers=sam)).status_code == 410
    assert (await client.get("/workspace/invites", headers=auth)).json() == []


async def test_reactivating_a_removed_member_through_an_invite(api, sessions):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    await upgrade(sessions, team["id"])
    sam = headers(user="user_sam", org=None)
    token = (await invite(client, auth, "user_sam@example.test", "tester")).json()["token"]
    await client.post(f"/invites/{token}/accept", headers=sam)
    [member] = [
        row
        for row in (await client.get("/workspace/members", headers=auth)).json()
        if row["user_id"] == "user_sam"
    ]
    assert (
        await client.delete(f"/workspace/members/{member['id']}", headers=auth)
    ).status_code == 204
    gone = await client.get("/workspace", headers=sam | {"X-Heckle-Workspace": team["id"]})
    assert gone.status_code == 403
    token = (await invite(client, auth, "user_sam@example.test", "viewer")).json()["token"]
    assert (await client.post(f"/invites/{token}/accept", headers=sam)).json()["role"] == "viewer"
    back = await client.get("/workspace", headers=sam | {"X-Heckle-Workspace": team["id"]})
    assert back.json()["role"] == "viewer"


async def test_member_role_changes_removal_and_last_admin_protection(api, sessions):
    client, headers, _, _ = api
    team, auth = await new_team(client, headers)
    await upgrade(sessions, team["id"])
    token = (await invite(client, auth, "user_sam@example.test", "tester")).json()["token"]
    sam_plain = headers(user="user_sam", org=None)
    await client.post(f"/invites/{token}/accept", headers=sam_plain)
    sam = sam_plain | {"X-Heckle-Workspace": team["id"]}
    members = {
        row["user_id"]: row for row in (await client.get("/workspace/members", headers=auth)).json()
    }
    alex, sam_member = members["user_alex"], members["user_sam"]

    # Last admin can neither be demoted nor removed.
    for call in (
        client.patch(f"/workspace/members/{alex['id']}", headers=auth, json={"role": "tester"}),
        client.delete(f"/workspace/members/{alex['id']}", headers=auth),
    ):
        blocked = await call
        assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "conflict"

    # Non-admins can't change roles or remove others, but can leave.
    assert (
        await client.patch(f"/workspace/members/{alex['id']}", headers=sam, json={"role": "viewer"})
    ).status_code == 403
    assert (await client.delete(f"/workspace/members/{alex['id']}", headers=sam)).status_code == 403
    assert (
        await client.patch(
            f"/workspace/members/{sam_member['id']}", headers=auth, json={"role": "boss"}
        )
    ).status_code == 422

    promoted = await client.patch(
        f"/workspace/members/{sam_member['id']}", headers=auth, json={"role": "admin"}
    )
    assert promoted.status_code == 200 and promoted.json()["role"] == "admin"
    demoted = await client.patch(
        f"/workspace/members/{alex['id']}", headers=sam, json={"role": "viewer"}
    )
    assert demoted.status_code == 200
    # Sam is now the only admin and is blocked from leaving.
    assert (
        await client.delete(f"/workspace/members/{sam_member['id']}", headers=sam)
    ).status_code == 409
    # Alex (a viewer now) can leave by themselves.
    assert (
        await client.delete(f"/workspace/members/{alex['id']}", headers=auth)
    ).status_code == 204
    assert (await client.get("/workspace", headers=auth)).status_code == 403
    assert (
        await client.delete(f"/workspace/members/mem_{'0' * 26}", headers=sam)
    ).status_code == 404
    async with sessions() as session:
        actions = list(await session.scalars(select(m.AuditLog.action)))
        assert "member.role_changed" in actions and "member.removed" in actions


async def test_personal_workspace_owner_cannot_be_removed(api):
    client, headers, _, _ = api
    personal = headers(org=None)
    workspace = (await client.get("/workspace", headers=personal)).json()
    assert workspace["role"] == "admin"
    owner = (
        await client.get(
            "/workspace/members", headers=headers(org=None, pla="o:team", fea="o:roles")
        )
    ).json()[0]
    removed = await client.delete(f"/workspace/members/{owner['id']}", headers=personal)
    assert removed.status_code == 409
    assert (await client.get("/workspace", headers=personal)).status_code == 200
