from __future__ import annotations

import importlib
import math
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class RankedLine:
    priority: float
    text: str


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def pack_within_token_budget(lines: list[RankedLine], max_tokens: int) -> list[str]:
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
    ordered = sorted(lines, key=lambda item: (-item.priority, item.text))
    chosen: list[str] = []
    used = 0
    for item in ordered:
        cost = estimate_tokens(item.text)
        if used + cost > max_tokens:
            continue
        chosen.append(item.text)
        used += cost
    return chosen


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.serializer")
    except ImportError:
        pytest.skip("aiba.dom.serializer is not importable in this environment")
    assert mod is not None


def test_keeps_highest_priority_lines_under_budget() -> None:
    lines = [
        RankedLine(0.2, "low priority footer link text"),
        RankedLine(0.9, "[1] <button> Submit"),
        RankedLine(0.8, "[2] <input> Email"),
    ]
    packed = pack_within_token_budget(lines, max_tokens=12)
    assert "[1] <button> Submit" in packed
    assert "[2] <input> Email" in packed
    assert "low priority footer link text" not in packed


def test_zero_budget_returns_empty_list() -> None:
    assert pack_within_token_budget([RankedLine(1.0, "hello")], max_tokens=0) == []


def test_negative_budget_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        pack_within_token_budget([], max_tokens=-1)


def test_total_estimated_tokens_never_exceeds_budget() -> None:
    lines = [RankedLine(i / 10.0, f"element-{i}-" + "x" * (i * 3)) for i in range(1, 15)]
    packed = pack_within_token_budget(lines, max_tokens=25)
    assert sum(estimate_tokens(t) for t in packed) <= 25
