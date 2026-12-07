"""Probe the configured provider once for each live LLM feature."""

import asyncio

from heckle.api.imports import ScenarioDraft
from heckle.core.config import Settings
from heckle.judge.analysis import DimensionVerdicts
from heckle.llm import LLMClient
from heckle.tools import live_client
from heckle.workers.generation import GeneratedGauntlet

_HECKLER = "hkl_00000000000000000000000001"
_TURN = 'Caller asked for Friday. Agent turn t1 at 1000 ms said "I can book Friday."'


async def check(llm: LLMClient) -> int:
    checks = (
        (
            "generation",
            GeneratedGauntlet,
            f"Generate five distinct booking QA scenarios using only heckler {_HECKLER}. "
            "Include synthetic identities, observable pass and fail conditions, and use "
            "120000 for max_call_duration_ms.",
        ),
        (
            "preview",
            None,
            "The booking agent asks what day you want. Ask for a Friday appointment.",
        ),
        (
            "judge",
            DimensionVerdicts,
            f"{_TURN} Judge the task_outcome dimension and cite the exact agent quote.",
        ),
        (
            "import draft",
            ScenarioDraft,
            f"{_TURN} Draft a regression scenario using library heckler {_HECKLER}. "
            "Include observable pass and fail conditions.",
        ),
    )
    exit_code = 0
    for name, schema, prompt in checks:
        try:
            if schema is None:
                text = "".join(
                    [
                        chunk
                        async for chunk in llm.stream(
                            prompt, system="Play a synthetic caller. Reply with spoken text only."
                        )
                    ]
                )
                if not text.strip():
                    raise ValueError("No preview text returned")
            else:
                await llm.structured(prompt, schema)
        except Exception as exc:
            print(f"{name}: failed ({type(exc).__name__}: {exc})")
            exit_code = 1
        else:
            print(f"{name}: ok")
    return exit_code


def main() -> None:
    llm = live_client(Settings())
    if llm is not None:
        raise SystemExit(asyncio.run(check(llm)))


if __name__ == "__main__":
    main()
