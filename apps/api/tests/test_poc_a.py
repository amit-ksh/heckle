import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from heckle.gateway.events import read_events
from heckle.judge.analysis import AudioSpan, Citation, Result, Turn, analyse_call, validate_receipt
from heckle.llm import FakeLLMClient, LLMRefusal
from heckle.tools.relay_simulator import ScriptedJudge, simulate


def test_duplicate_turns_cannot_validate_as_evidence():
    turn = Turn(id="turn-1", speaker="agent", text="You're booked.", start_ms=5, end_ms=12)
    quote = Citation(turn_id=turn.id, quote=turn.text, at_ms=6)
    assert not validate_receipt([quote, quote], {turn.id: turn})


@pytest.mark.parametrize("bug", [True, False])
def test_booking_over_relay(tmp_path: Path, bug: bool) -> None:
    run = simulate(tmp_path, agent_bug=bug)
    events = read_events(run / "events.jsonl")
    turns = [event for event in events if event.type == "turn"]
    changes = [event for event in events if event.type == "truth_change"]
    assert turns[0].data["speaker"] == "agent"
    assert len(changes) == 1
    assert changes[0].data["from"] == "15:00"
    assert changes[0].data["to"] == "16:00"
    assert changes[0].data["at"] == changes[0].offset_ms
    assert events[-1].data["reason"] == "goodbye"
    assert (run / "receipt.md").exists()
    result = Result.model_validate_json((run / "result.json").read_text(encoding="utf-8"))
    assert result.verdict == ("fail" if bug else "pass")
    assert result.claims[0].receipt_valid
    assert result.claims[0].outcome == ("contradicted" if bug else "consistent")


def test_interrupter_speaks_before_final_prompt(tmp_path: Path) -> None:
    run = simulate(tmp_path, persona="interrupter")
    events = read_events(run / "events.jsonl")
    attempts = [event for event in events if event.type == "interrupt_attempt"]
    assert len(attempts) == 1
    assert attempts[0].data["speech_offset_ms"] > 0
    barge = next(event for event in events if event.data.get("beat") == "barge_in")
    final_prompt = next(
        event for event in events if event.type == "relay_prompt" and event.seq > barge.seq
    )
    assert attempts[0].seq < barge.seq < final_prompt.seq
    assert final_prompt.data["message"]["last"]
    assert events[-1].data["reason"] == "goodbye"


def test_silent_agent_hits_time_limit_without_heckler_speech(tmp_path: Path) -> None:
    run = simulate(tmp_path, max_seconds=0.05, silent=True)
    events = read_events(run / "events.jsonl")
    assert not any(event.type == "turn" for event in events)
    assert events[-1].data["reason"] == "time_limit"


class RefusingLLM(FakeLLMClient):
    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        raise LLMRefusal("safety_block")
        yield ""


def test_refusal_keeps_scripted_turn(tmp_path: Path) -> None:
    run = simulate(tmp_path, turn_llm=RefusingLLM(""))
    events = read_events(run / "events.jsonl")
    assert any(event.type == "llm_refusal" for event in events)
    first_reply = next(event for event in events if event.data.get("speaker") == "heckler")
    assert first_reply.data["text"] == "I'd like a cleaning appointment Tuesday at 3 PM."


@pytest.mark.parametrize("quote,at_ms", [("fabricated", 120), ("You're booked", 160)])
def test_bad_receipt_is_rejected(quote: str, at_ms: int) -> None:
    turn = Turn(id="turn-1", speaker="agent", text="You're booked.", start_ms=100, end_ms=150)
    assert not validate_receipt(
        [Citation(turn_id=turn.id, quote=quote, at_ms=at_ms)], {turn.id: turn}
    )


async def test_audio_timeline_requires_an_aligned_receipt(tmp_path: Path) -> None:
    run = await asyncio.to_thread(simulate, tmp_path, agent_bug=True)
    initial = Result.model_validate_json((run / "result.json").read_text(encoding="utf-8"))
    assert initial.verdict == "fail"
    audio = {initial.transcript[0].id: AudioSpan(start_ms=0, end_ms=1)}
    result = await analyse_call(run, ScriptedJudge(""), audio_timeline=audio, offline=True)
    assert result.verdict == "inconclusive"
    assert not result.claims[0].receipt_valid


def test_llm_lead_in_streams_before_scripted_beat(tmp_path: Path) -> None:
    run = simulate(tmp_path, turn_llm=FakeLLMClient("Sure."))
    text = [event.data for event in read_events(run / "events.jsonl") if event.type == "text"]
    assert text[:2] == [
        {"token": "Sure. ", "last": False},
        {"token": "I'd like a cleaning appointment Tuesday at 3 PM.", "last": True},
    ]
