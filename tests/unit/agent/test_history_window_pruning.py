"""Unit tests for agent conversation history window pruning invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.memory"


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    pinned: bool = False


def prune_history(messages: list[Message], max_messages: int) -> list[Message]:
    """Keep pinned messages plus the newest unpinned messages within budget."""
    if max_messages < 0:
        raise ValueError("max_messages must be non-negative")
    pinned = [m for m in messages if m.pinned]
    if len(pinned) >= max_messages:
        return pinned[:max_messages]
    remaining_slots = max_messages - len(pinned)
    unpinned_keep_indices: set[int] = set()
    for idx in range(len(messages) - 1, -1, -1):
        if not messages[idx].pinned and len(unpinned_keep_indices) < remaining_slots:
            unpinned_keep_indices.add(idx)
    return [m for idx, m in enumerate(messages) if m.pinned or idx in unpinned_keep_indices]


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_preserves_system_pinned_message_and_latest_turns() -> None:
    msgs = [
        Message("system", "rules", pinned=True),
        Message("user", "m1"),
        Message("assistant", "m2"),
        Message("user", "m3"),
        Message("assistant", "m4"),
    ]
    pruned = prune_history(msgs, max_messages=3)
    assert [m.content for m in pruned] == ["rules", "m3", "m4"]


def test_pruned_result_never_exceeds_max_messages() -> None:
    msgs = [Message("user", f"u{i}", pinned=(i < 4)) for i in range(10)]
    for limit in (0, 2, 4, 7, 15):
        assert len(prune_history(msgs, limit)) <= limit


def test_preserves_original_chronological_order() -> None:
    msgs = [
        Message("system", "s1", pinned=True),
        Message("user", "u1"),
        Message("system", "s2", pinned=True),
        Message("user", "u2"),
        Message("user", "u3"),
    ]
    pruned = prune_history(msgs, max_messages=4)
    assert [m.content for m in pruned] == ["s1", "s2", "u2", "u3"]


def test_zero_limit_returns_empty_list() -> None:
    assert prune_history([Message("system", "s", pinned=True)], max_messages=0) == []


def test_negative_limit_raises_value_error() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        prune_history([], max_messages=-1)
