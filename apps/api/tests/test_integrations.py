from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from heckle.api.main import create_app
from heckle.core.config import Settings
from heckle.gateway.events import read_events
from heckle.gateway.relay import RelayOptions
from heckle.llm import FakeLLMClient


def test_relay_requires_twilio_signature_and_rejects_reused_call_token(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        twilio_auth_token="fake-twilio-secret",
        twilio_account_sid="AC" + "8" * 32,
        relay_token_secret="test-relay-key-long-enough-for-hs256",
    )
    app = create_app(settings)
    app.state.relay_options = RelayOptions(llm=FakeLLMClient("NONE"), run_root=tmp_path)
    redis = MagicMock()
    redis.set = AsyncMock(side_effect=[True, None])
    call_sid = "CA" + "8" * 32
    token = jwt.encode(
        {
            "sub": call_sid,
            "jti": "relay-test",
            "aud": "heckle-relay",
            "exp": datetime.now(UTC) + timedelta(minutes=1),
        },
        settings.relay_token_secret.get_secret_value(),
        algorithm="HS256",
    )
    path = f"/relay/{token}"
    signature = RequestValidator(settings.twilio_auth_token.get_secret_value()).compute_signature(
        f"{settings.gateway_public_wss}{path}/",
        {},
    )
    with TestClient(app) as client:
        app.state.redis = redis
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path):
                pytest.fail("Unsigned relay reached the WebSocket handshake")
        headers = {"X-Twilio-Signature": signature}
        with client.websocket_connect(path, headers=headers) as connection:
            connection.send_json(
                {
                    "type": "setup",
                    "callSid": call_sid,
                    "accountSid": settings.twilio_account_sid,
                    "sessionId": "VX" + "0" * 32,
                    "parentCallSid": "",
                    "customParameters": {},
                }
            )
            connection.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "",
                    "lang": "en-US",
                    "last": False,
                    "turnState": "start",
                }
            )
            connection.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "Hello",
                    "lang": "en-US",
                    "last": True,
                    "turnState": "end",
                }
            )
            first = connection.receive_json()
            assert first["type"] == "text" and isinstance(first["last"], bool)
            assert first.keys() == {"type", "token", "last"}
            connection.send_json({"type": "dtmf", "digit": "1"})
            connection.send_json({"type": "error", "description": "Test relay error"})
            connection.send_json(
                {
                    "type": "interrupt",
                    "utteranceUntilInterrupt": "Hello",
                    "durationUntilInterruptMs": 1,
                }
            )
            for _ in range(3):
                connection.send_json({"type": "prompt", "voicePrompt": "Okay", "last": True})
                assert connection.receive_json()["type"] == "text"
            end = connection.receive_json()
            assert end["type"] == "end" and '"reason"' in end["handoffData"]
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path, headers=headers):
                pytest.fail("Reused call token reached the WebSocket handshake")
    events = read_events(tmp_path / call_sid / "events.jsonl")
    assert {"relay_dtmf", "relay_error", "relay_interrupt"} <= {event.type for event in events}
    assert events[-1].data["reason"] == "no_progress"
