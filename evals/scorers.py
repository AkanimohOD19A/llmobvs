"""Deterministic scorers. Each takes (answer, expected) and returns a score in [0, 1].

Start with deterministic scorers: they are free, fast and repeatable. An LLM-judge
scorer (e.g. faithfulness) can come later, but it adds cost and noise.
"""
from __future__ import annotations

import re
from typing import Any, Callable


def exact(answer: str, expected: Any) -> float:
    return float(answer.strip().casefold() == str(expected).strip().casefold())


def contains(answer: str, expected: Any) -> float:
    """All expected substrings must appear (case-insensitive)."""
    items = [expected] if isinstance(expected, str) else list(expected)
    low = answer.casefold()
    return float(all(str(x).casefold() in low for x in items))


def contains_any(answer: str, expected: Any) -> float:
    items = [expected] if isinstance(expected, str) else list(expected)
    low = answer.casefold()
    return float(any(str(x).casefold() in low for x in items))


def regex(answer: str, expected: Any) -> float:
    return float(re.search(str(expected), answer, flags=re.IGNORECASE) is not None)


SCORERS: dict[str, Callable[[str, Any], float]] = {
    "exact": exact,
    "contains": contains,
    "contains_any": contains_any,
    "regex": regex,
}
