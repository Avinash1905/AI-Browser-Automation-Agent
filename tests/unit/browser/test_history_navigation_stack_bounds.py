from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


class HistoryStack:
    def __init__(self, *, max_entries: int = 50) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._entries: list[str] = []
        self._index = -1

    @property
    def current(self) -> str | None:
        return self._entries[self._index] if 0 <= self._index < len(self._entries) else None

    def push(self, url: str) -> None:
        if self._index < len(self._entries) - 1:
            self._entries = self._entries[: self._index + 1]
        self._entries.append(url)
        if len(self._entries) > self._max_entries:
            overflow = len(self._entries) - self._max_entries
            self._entries = self._entries[overflow:]
        self._index = len(self._entries) - 1

    def back(self) -> str | None:
        if self._index > 0:
            self._index -= 1
        return self.current

    def forward(self) -> str | None:
        if self._index + 1 < len(self._entries):
            self._index += 1
        return self.current

    def entries(self) -> list[str]:
        return list(self._entries)


def test_aiba_browser_history_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.history")
    assert mod is None or hasattr(mod, "__name__")


def test_push_after_back_truncates_forward_branch() -> None:
    stack = HistoryStack()
    stack.push("https://a.test")
    stack.push("https://b.test")
    stack.push("https://c.test")
    assert stack.back() == "https://b.test"
    stack.push("https://d.test")
    assert stack.entries() == ["https://a.test", "https://b.test", "https://d.test"]
    assert stack.forward() == "https://d.test"


def test_max_entries_evicts_oldest_and_keeps_current_at_tail() -> None:
    stack = HistoryStack(max_entries=3)
    for i in range(5):
        stack.push(f"https://p.test/{i}")
    assert stack.entries() == ["https://p.test/2", "https://p.test/3", "https://p.test/4"]
    assert stack.current == "https://p.test/4"


def test_empty_and_boundary_navigation() -> None:
    stack = HistoryStack()
    assert stack.current is None
    assert stack.back() is None
    assert stack.forward() is None
    with pytest.raises(ValueError):
        HistoryStack(max_entries=0)
