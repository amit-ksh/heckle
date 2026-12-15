import pytest

from heckle.api.main import create_app

# HTTP and WebSocket operations listed in System Architecture section 7.
OPERATIONS = {
    "/agents": {"post": "createAgent", "get": "listAgents"},
    "/agents/{id}": {"get": "getAgent", "patch": "updateAgent", "delete": "deleteAgent"},
    "/agents/{id}/authorise": {"post": "authoriseAgent"},
    "/agents/{id}/test-call": {"post": "testAgentCall"},
    "/agents/{id}/test-call/{call_id}": {"get": "getAgentTestCall"},
    "/agents/{id}/versions": {"post": "createAgentVersion", "get": "listAgentVersions"},
    "/agents/{id}/imports": {"post": "createCallImport", "get": "listCallImports"},
    "/imports/{id}": {"get": "getCallImport"},
    "/imports/{id}/scenario": {"post": "createScenarioFromImport"},
    "/hecklers": {"get": "listHecklers", "post": "createHeckler"},
    "/hecklers/{id}": {"patch": "updateHeckler", "delete": "deleteHeckler"},
    "/hecklers/voices": {"get": "listHecklerVoices"},
    "/hecklers/{id}/preview": {"post": "previewHeckler"},
    "/agents/{id}/gauntlets:generate": {"post": "generateGauntlet"},
    "/gauntlets": {"get": "listGauntlets"},
    "/gauntlets/{id}": {"get": "getGauntlet", "patch": "updateGauntlet"},
    "/gauntlets/{id}/scenarios": {"post": "createScenario"},
    "/scenarios/{id}": {
        "patch": "updateScenario",
        "delete": "deleteScenario",
    },
    "/scenarios/{id}/regenerate": {"post": "regenerateScenario"},
    "/scenarios/{id}/regenerate/{job_id}": {"get": "getScenarioRegeneration"},
    "/runs": {"post": "createRun", "get": "listRuns"},
    "/runs/{id}": {"get": "getRun"},
    "/runs/{id}/events": {"get": "streamRunEvents"},
    "/runs/{id}/cancel": {"post": "cancelRun"},
    "/calls/{id}": {"get": "getCall"},
    "/findings": {"get": "listFindings"},
    "/findings/{id}": {"patch": "updateFinding"},
    "/findings/{id}/lock": {"post": "lockFinding"},
    "/locked-tests": {"get": "listLockedTests"},
    "/locked-tests/{id}": {"delete": "deleteLockedTest"},
    "/locked-tests/{id}/verify": {"post": "verifyLockedTest"},
    "/workspace/stats": {"get": "getWorkspaceStats"},
    "/workspace": {"get": "getWorkspace", "patch": "updateWorkspace"},
    "/workspace/usage": {"get": "getWorkspaceUsage"},
    "/workspace/api-keys": {"get": "listApiKeys", "post": "createApiKey"},
    "/workspace/api-keys/{id}": {"delete": "revokeApiKey"},
    "/ci/checks": {"post": "createCiCheck"},
    "/ci/checks/{id}": {"get": "getCiCheck"},
    "/workspace/alert-channels": {"get": "listAlertChannels", "post": "createAlertChannel"},
    "/workspace/alert-channels/{id}": {
        "patch": "updateAlertChannel",
        "delete": "deleteAlertChannel",
    },
    "/workspace/alert-channels/{id}/test": {"post": "testAlertChannel"},
    "/workspace/members": {"get": "listMembers"},
    "/workspace/members/{id}": {"patch": "updateMember", "delete": "removeMember"},
    "/workspaces": {"get": "listWorkspaces", "post": "createWorkspace"},
    "/workspace/invites": {"get": "listInvites", "post": "createInvite"},
    "/workspace/invites/{id}": {"delete": "revokeInvite"},
    "/invites/{token}": {"get": "previewInvite"},
    "/invites/{token}/accept": {"post": "acceptInvite"},
    "/verifications/{id}": {"get": "getVerification"},
    "/runs/{id}/report-card": {"post": "createReportCard"},
    "/r/{token}": {"get": "getPublicReportCard"},
    "/public/heckle-me": {"post": "requestPublicHeckle"},
    "/public/heckles/{id}": {"get": "getPublicHeckle"},
    "/public/heckles/{id}/claim": {"post": "claimPublicHeckle"},
    "/twilio/status": {"post": "receiveTwilioStatus"},
    "/twilio/answer": {"post": "receiveTwilioAnswer"},
    "/twilio/recording": {"post": "receiveTwilioRecording"},
    "/relay/{call_token}": {"x-websocket": "relayConversation"},
}


@pytest.mark.parametrize(("path", "methods"), OPERATIONS.items())
def test_architecture_operations_are_exported(path, methods):
    paths = create_app().openapi()["paths"]
    assert path in paths
    assert paths[path].keys() == methods.keys()
    for method, operation_id in methods.items():
        operation = paths[path][method]
        assert operation["operationId"] == operation_id
        assert operation["tags"]


@pytest.mark.parametrize("name", ["Gauntlet", "ScenarioRegeneration"])
def test_generation_error_is_an_optional_response_field(name):
    schema = create_app().openapi()["components"]["schemas"][name]
    assert schema["properties"]["generation_error"]["anyOf"] == [
        {"type": "string"},
        {"type": "null"},
    ]
    assert "generation_error" not in schema["required"]
