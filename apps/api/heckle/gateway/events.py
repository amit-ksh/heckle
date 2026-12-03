"""Append-only, relative-time evidence for a ConversationRelay call."""

from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from pydantic import BaseModel, NonNegativeInt


class Event(BaseModel):
    seq: int
    offset_ms: NonNegativeInt
    type: str
    data: dict[str, Any]


type EventSink = Callable[[str, Event], Awaitable[None]]


class CallLog:
    def __init__(
        self, root: Path, call_id: str, sinks: Iterable[EventSink] = (), *, save_file: bool = True
    ) -> None:
        self.call_id = call_id
        self.directory = root / call_id
        self.path = self.directory / "events.jsonl"
        self.save_file = save_file
        if save_file:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.path.touch(exist_ok=False)
        self.sinks = tuple(sinks)
        self.started_ns = perf_counter_ns()
        self.seq = 0

    def now(self) -> int:
        return (perf_counter_ns() - self.started_ns) // 1_000_000

    async def emit(self, kind: str, **data: Any) -> Event:
        self.seq += 1
        event = Event(seq=self.seq, offset_ms=self.now(), type=kind, data=data)
        if kind == "truth_change":
            event.data["at"] = event.offset_ms
        if self.save_file:
            with self.path.open("a", encoding="utf-8") as output:
                output.write(event.model_dump_json() + "\n")
        for sink in self.sinks:
            await sink(self.call_id, event)
        return event


def read_events(path: Path) -> list[Event]:
    with path.open(encoding="utf-8") as source:
        return [Event.model_validate_json(line) for line in source if line.strip()]
