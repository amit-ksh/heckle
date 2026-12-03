import pytest

from heckle.api.main import create_app

# HTTP and WebSocket operations listed in System Architecture section 7.
OPERATIONS = {
    "/agents": {"post": "createAgent", "get": "listAgents"},
    "/agents/{id}": {"get": "getAgent", "patch": "updateAgent"},
    "/agents/{id}/authorise": {"post": "authoriseAgent"},
    "/agents/{id}/test-call": {"post": "testAgentCall"},
    "/agents/{id}/test-call/{call_id}": {"get": "getAgentTestCall"},
    "/agents/{id}/versions": {"post": "createAgentVersion"},
    "/hecklers": {"get": "listHecklers", "post": "createHeckler"},
    "/agents/{id}/gauntlets:generate": {"post": "generateGauntlet"},
    "/gauntlets/{id}": {"get": "getGauntlet", "patch": "updateGauntlet"},
    "/gauntlets/{id}/scenarios": {"post": "createScenario"},
    "/scenarios/{id}": {
        "patch": "updateScenario",
        "delete": "deleteScenario",
    },
    "/runs": {"post": "createRun", "get": "listRuns"},
    "/runs/{id}": {"get": "getRun"},
    "/runs/{id}/events": {"get": "streamRunEvents"},
    "/runs/{id}/cancel": {"post": "cancelRun"},
    "/calls/{id}": {"get": "getCall"},
    "/findings": {"get": "listFindings"},
    "/findings/{id}": {"patch": "updateFinding"},
    "/findings/{id}/lock": {"post": "lockFinding"},
    "/locked-tests/{id}/verify": {"post": "verifyLockedTest"},
    "/verifications/{id}": {"get": "getVerification"},
    "/runs/{id}/report-card": {"post": "createReportCard"},
    "/r/{token}": {"get": "getPublicReportCard"},
    "/public/heckle-me": {"post": "requestPublicHeckle"},
    "/twilio/status": {"post": "receiveTwilioStatus"},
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
