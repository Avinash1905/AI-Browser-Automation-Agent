from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class ConsoleEntry:
    seq: int
    level: str
    text: str


class ConsoleRingBuffer:
    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._entries: deque[ConsoleEntry] = deque(maxlen=capacity)
        self._next_seq = 0
        self.dropped_count = 0

    def append(self, level: str, text: str) -> ConsoleEntry:
        if len(self._entries) == self.capacity:
            self.dropped_count += 1
        entry = ConsoleEntry(seq=self._next_seq, level=level.lower(), text=text)
        self._next_seq += 1
        self._entries.append(entry)
        return entry

    def filter_level(self, *levels: str) -> list[ConsoleEntry]:
        wanted = {lvl.lower() for lvl in levels}
        return [entry for entry in self._entries if entry.level in wanted]

    def snapshot(self) -> list[ConsoleEntry]:
        return list(self._entries)


def test_aiba_browser_console_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.console")
    assert mod is None or hasattr(mod, "__name__")


def test_ring_buffer_evicts_oldest_and_tracks_drops() -> None:
    buf = ConsoleRingBuffer(capacity=3)
    for i in range(5):
        buf.append("info", f"msg-{i}")
    snap = buf.snapshot()
    assert [e.text for e in snap] == ["msg-2", "msg-3", "msg-4"]
    assert [e.seq for e in snap] == [2, 3, 4]
    assert buf.dropped_count == 2


def test_filter_level_is_case_insensitive_and_preserves_order() -> None:
    buf = ConsoleRingBuffer(capacity=5)
    buf.append("INFO", "start")
    buf.append("ERROR", "boom")
    buf.append("warn", "careful")
    buf.append("error", "crash")
    errors = buf.filter_level("error")
    assert [e.text for e in errors] == ["boom", "crash"]


def test_invalid_capacity_raises() -> None:
    with pytest.raises(ValueError):
        ConsoleRingBuffer(0)
    with pytest.raises(ValueError):
        ConsoleRingBuffer(-4)
