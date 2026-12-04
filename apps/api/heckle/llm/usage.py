"""Measure provider usage within one relay turn or judge attempt."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass

from heckle.core.logging import timing


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, usage: "TokenUsage") -> None:
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens


_collector: ContextVar[TokenUsage | None] = ContextVar("llm_usage", default=None)


@contextmanager
def collect_usage() -> Iterator[TokenUsage]:
    usage = TokenUsage()
    token = _collector.set(usage)
    try:
        yield usage
    finally:
        _collector.reset(token)


@contextmanager
def llm_request(provider: str, model: str, tier: str) -> Iterator[TokenUsage]:
    with timing("llm_request", provider=provider, model=model, tier=tier) as fields:
        usage = TokenUsage()
        try:
            yield usage
        finally:
            collector = _collector.get()
            if collector is not None:
                collector.add(usage)
            fields.update(asdict(usage))


def estimate_tokens(text: str) -> int:
    return (len(text) + 3) // 4
