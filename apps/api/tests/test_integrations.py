from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from heckle.api.fixtures import PUBLIC_HECKLE, fixture_id
from heckle.api.integrations import public_digest
from heckle.api.main import create_app
from heckle.core.config import Settings
from heckle.gateway.events import read_events
from heckle.gateway.relay import RelayOptions
from heckle.llm import FakeLLMClient


def test_public_intake_requires_a_phone_bound_single_use_proof():
    app = create_app(Settings(_env_file=None))
    redis = MagicMock()
    proofs = {"heckle:verified-phone:" + public_digest("valid-proof"): b"+14155550142"}
    redis.getdel = AsyncMock(side_effect=lambda key: proofs.pop(key, None))
    pipeline = MagicMock()
    pipeline.execute = AsyncMock(return_value=[1, True, 1, True])
    redis.pipeline.return_value.__aenter__.return_value = pipeline
    body = {"phone_number": "(415) 555-0142", "heckler_id": fixture_id("hkl", 1)}
    with TestClient(app) as client:
        app.state.redis = redis
        invalid = client.post("/public/heckle-me", json=body | {"verification_token": "invalid"})
        assert invalid.status_code == 403
        assert invalid.json()["error"]["code"] == "not_authorised_number"
        accepted = client.post(
            "/public/heckle-me", json=body | {"verification_token": "valid-proof"}
        )
        assert accepted.status_code == 202
        assert accepted.json() == PUBLIC_HECKLE.model_dump(mode="json")
        replay = client.post("/public/heckle-me", json=body | {"verification_token": "valid-proof"})
        assert replay.status_code == 403


def test_relay_requires_twilio_signature_and_rejects_reused_call_token(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        twilio_auth_token="fake-twilio-secret",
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
        f"{settings.gateway_public_wss}{path}",
        {},
    )
    with TestClient(app) as client:
        app.state.redis = redis
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path):
                pytest.fail("Unsigned relay reached the WebSocket handshake")
        headers = {"X-Twilio-Signature": signature}
        with client.websocket_connect(path, headers=headers) as connection:
            connection.send_json({"type": "setup", "callSid": call_sid})
            connection.send_json({"type": "prompt", "voicePrompt": "Hello", "last": True})
            assert connection.receive_json()["type"] == "text"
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
            assert connection.receive_json()["type"] == "end"
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path, headers=headers):
                pytest.fail("Reused call token reached the WebSocket handshake")
    events = read_events(tmp_path / call_sid / "events.jsonl")
    assert {"relay_dtmf", "relay_error", "relay_interrupt"} <= {event.type for event in events}
    assert events[-1].data["reason"] == "no_progress"
