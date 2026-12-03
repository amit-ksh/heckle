"""Rough workload sizing for PoC runs without provider usage metadata."""


def estimate_tokens(text: str) -> int:
    return (len(text) + 3) // 4
