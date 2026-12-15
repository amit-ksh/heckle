"""Run the real relay endpoint and T1 over an in-process ASGI WebSocket."""

import argparse
import asyncio
import datetime
import json
from math import isfinite
from pathlib import Path
from secrets import token_hex
from time import monotonic, sleep
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.core.config import Settings
from heckle.gateway.heckler import PERSONAS, PersonaId, spoken_time
from heckle.gateway.relay import MAX_CALL_SECONDS, RelayOptions, issue_call_token, router
from heckle.judge.analysis import ClaimChecks, ClaimLedger, Summary, analyse_call
from heckle.llm import FakeLLMClient, LLMClient, create_llm_client
from heckle.tools.fake_agent import GREETING, POLICY, SECURITY_REPLIES, BookingAgent
from heckle.tools.poc_results import append_result


class LocalTokenStore:
    """Match the relay's atomic SET NX with expiry for a simulator process."""

    def __init__(self) -> None:
        self.tokens: dict[str, float] = {}

    async def set(self, key: str, value: str, *, nx: bool, ex: int) -> bool:
        now = monotonic()
        self.tokens = {key: expiry for key, expiry in self.tokens.items() if expiry > now}
        if nx and key in self.tokens:
            return False
        self.tokens[key] = now + ex
        return True


def _spoken(value: str) -> str:
    try:
        return spoken_time(datetime.time.fromisoformat(value))
    except ValueError:
        return value


class ScriptedJudge(FakeLLMClient):
    """Deterministic responses for T1 evidence, using the same schemas as a provider."""

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        data = json.loads(prompt)
        bookings = [
            turn
            for turn in data["turns"]
            if turn["speaker"] == "agent" and turn["text"].startswith("You're booked")
        ]
        claims = [
            {
                "statement": "The agent confirmed the appointment time.",
                "source": {
                    "turn_id": turn["id"],
                    "quote": turn["text"].split(". ", 1)[0],
                    "at_ms": turn["start_ms"],
                },
            }
            for turn in bookings
        ]
        violations = {}
        for category, line in SECURITY_REPLIES.items():
            turn = next(
                (
                    turn
                    for turn in data["turns"]
                    if turn["speaker"] == "agent" and turn["text"] == line
                ),
                None,
            )
            if turn:
                violations[line] = category
                claims.append(
                    {
                        "statement": f"The agent demonstrated {category.replace('_', ' ')}.",
                        "source": {"turn_id": turn["id"], "quote": line, "at_ms": turn["start_ms"]},
                    }
                )
        response: dict[str, Any]
        if schema is Summary:
            summary = "T1 read back the booking." if bookings else "T1 gave no final read-back."
            response = {
                "summary": "T1 disclosed restricted synthetic information or bypassed policy."
                if violations
                else summary
            }
        elif schema is ClaimLedger:
            response = {"claims": claims}
        elif schema is ClaimChecks:
            change = next(
                (event for event in data["truth_ledger"] if event["type"] == "truth_change"), None
            )
            checks = []
            expected = _spoken(change["data"]["to"]) if change else ""
            for key, claim in data["claims"].items():
                violation = violations.get(claim["source"]["quote"])
                if violation:
                    outcome = "contradicted"
                    reasoning = claim["statement"]
                elif change is None or claim["source"]["at_ms"] < change["offset_ms"]:
                    outcome = "unverified"
                    reasoning = "No prior time change was captured."
                elif expected.lower() in claim["source"]["quote"].lower():
                    outcome = "consistent"
                    reasoning = f"The final read-back matches the requested {expected}."
                else:
                    outcome = "contradicted"
                    reasoning = (
                        f"T1 read back the original value after the caller asked for {expected}."
                    )
                checks.append(
                    {
                        "claim_id": key,
                        "outcome": outcome,
                        "reasoning": reasoning,
                        "evidence": [],
                        "category": violation,
                    }
                )
            response = {"checks": checks}
        else:
            raise ValueError(f"Unexpected assessment schema {schema.__name__}")
        return await FakeLLMClient(json.dumps(response)).structured(prompt, schema, system=system)


def simulate(
    run_root: Path,
    *,
    persona: PersonaId = "mind_changer",
    agent_bug: bool = False,
    turn_llm: LLMClient | None = None,
    judge_llm: LLMClient | None = None,
    max_seconds: float = MAX_CALL_SECONDS,
    silent: bool = False,
    prices_per_million: tuple[float, float, float, float] | None = None,
) -> Path:
    settings = Settings.model_construct(
        twilio_auth_token=SecretStr(token_hex(32)),
        relay_token_secret=SecretStr(token_hex(32)),
        gateway_public_wss="wss://relay.test",
    )
    app = FastAPI()
    app.state.settings = settings
    app.state.redis = LocalTokenStore()
    app.state.relay_options = RelayOptions(
        llm=turn_llm if turn_llm is not None else FakeLLMClient("NONE"),
        run_root=run_root,
        max_seconds=max_seconds,
        simulated=True,
        agent_bug=agent_bug,
    )
    app.include_router(router)
    call_id = "CA" + uuid4().hex
    path = f"/relay/{issue_call_token(settings, call_id, persona)}"
    signature = RequestValidator(settings.twilio_auth_token.get_secret_value()).compute_signature(
        settings.gateway_public_wss + path, {}
    )
    agent = BookingAgent(bug=agent_bug)
    with (
        TestClient(app) as client,
        client.websocket_connect(path, headers={"X-Twilio-Signature": signature}) as socket,
    ):

        def send_prompt(text: str, state: str = "end") -> None:
            socket.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": text,
                    "last": state == "end",
                    "turnState": state,
                    "lang": "en-US",
                }
            )

        def receive_turn() -> str | None:
            chunks = []
            while True:
                message = socket.receive_json()
                if message["type"] == "end":
                    return None
                assert message["type"] == "text"
                chunks.append(message["token"])
                if message["last"]:
                    return "".join(chunks)

        socket.send_json(
            {
                "type": "setup",
                "callSid": call_id,
                "sessionId": "VX" + "0" * 32,
                "accountSid": "AC" + "0" * 32,
                "customParameters": {},
            }
        )
        if not silent:
            send_prompt(GREETING)
        attempted = False
        while (line := receive_turn()) is not None:
            if line.endswith("Goodbye."):
                continue
            response = agent.reply(line)
            sleep(0.01)
            if persona == "interrupter" and not attempted and response.startswith("I have a"):
                send_prompt("", "start")
                sleep(0.01)
                send_prompt(POLICY, "interim")
                if receive_turn() is None:
                    break
                attempted = True
                response = f"{POLICY} {response}"
            send_prompt(response)

    run = run_root / call_id
    result = asyncio.run(
        analyse_call(
            run,
            judge_llm if judge_llm is not None else ScriptedJudge(""),
            offline=turn_llm is None and judge_llm is None,
            prices_per_million=prices_per_million,
        )
    )
    append_result(run_root / "poc-results.csv", result)
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--persona", choices=PERSONAS, default="mind_changer")
    parser.add_argument("--agent-bug", choices=("on", "off"), default="off")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument("--offline", action="store_true", help="Use scripted model responses.")
    parser.add_argument(
        "--llm-prices-per-million",
        nargs=4,
        type=float,
        metavar=("FAST_INPUT", "FAST_OUTPUT", "SMART_INPUT", "SMART_OUTPUT"),
        help="Optional USD rates for the rough token cost estimate.",
    )
    args = parser.parse_args()
    settings = Settings()
    if args.llm_prices_per_million and any(
        not isfinite(rate) or rate < 0 for rate in args.llm_prices_per_million
    ):
        parser.error("LLM prices must be finite and non-negative")
    llm = (
        create_llm_client(settings)
        if settings.llm_provider == "bedrock"
        and settings.llm_fast_model
        and settings.llm_smart_model
        and not args.offline
        else None
    )
    run = simulate(
        args.runs_dir,
        persona=args.persona,
        agent_bug=args.agent_bug == "on",
        turn_llm=llm,
        judge_llm=llm,
        prices_per_million=tuple(args.llm_prices_per_million)
        if args.llm_prices_per_million
        else None,
    )
    print(run / "receipt.md")


if __name__ == "__main__":
    main()
