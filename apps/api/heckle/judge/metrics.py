"""Numeric summaries for call timing."""

from math import ceil


def percentile(values: list[int], percentile: float) -> int | None:
    return sorted(values)[ceil(percentile * len(values)) - 1] if values else None
