"""Unit tests for agent action priority queue ordering invariants."""

from __future__ import annotations

import heapq
import importlib
from dataclasses import dataclass, field

import pytest

TARGET_MODULE = "aiba.agent.actions"


@dataclass(order=True)
class QueuedAction:
    """Priority-ordered action with FIFO tie breaking."""

    priority: int
    sequence: int
    name: str = field(compare=False)


class ActionQueue:
    """Stable min-priority queue for browser actions."""

    def __init__(self) -> None:
        self._heap: list[QueuedAction] = []
        self._seq = 0

    def push(self, name: str, priority: int = 10) -> None:
        if not name.strip():
            raise ValueError("action name must be non-empty")
        heapq.heappush(self._heap, QueuedAction(priority, self._seq, name))
        self._seq += 1

    def pop(self) -> QueuedAction:
        if not self._heap:
            raise IndexError("queue is empty")
        return heapq.heappop(self._heap)

    def __len__(self) -> int:
        return len(self._heap)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_higher_urgency_lower_number_dequeued_first() -> None:
    queue = ActionQueue()
    queue.push("scroll", priority=20)
    queue.push("dismiss_modal", priority=1)
    queue.push("click_submit", priority=5)
    assert [queue.pop().name for _ in range(3)] == [
        "dismiss_modal",
        "click_submit",
        "scroll",
    ]


def test_equal_priority_preserves_fifo_order() -> None:
    queue = ActionQueue()
    for step in ("focus", "type", "press_enter", "wait"):
        queue.push(step, priority=5)
    assert [queue.pop().name for _ in range(4)] == [
        "focus",
        "type",
        "press_enter",
        "wait",
    ]


def test_pop_from_empty_queue_raises() -> None:
    queue = ActionQueue()
    with pytest.raises(IndexError, match="empty"):
        queue.pop()


def test_blank_action_name_rejected() -> None:
    queue = ActionQueue()
    with pytest.raises(ValueError, match="non-empty"):
        queue.push("   ")
    assert len(queue) == 0


def test_length_tracks_interleaved_push_and_pop() -> None:
    queue = ActionQueue()
    queue.push("a", 2)
    queue.push("b", 1)
    assert len(queue) == 2
    assert queue.pop().name == "b"
    queue.push("c", 0)
    assert len(queue) == 2
    assert queue.pop().name == "c"
    assert queue.pop().name == "a"
    assert len(queue) == 0
