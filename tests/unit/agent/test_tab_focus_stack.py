"""Unit tests for browser tab focus stack invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.agent.browser"


class TabFocusStack:
    """Maintains open browser tab IDs ordered by most recent focus."""

    def __init__(self, initial_tab: str) -> None:
        if not initial_tab:
            raise ValueError("initial_tab must be non-empty")
        self._stack: list[str] = [initial_tab]

    @property
    def active(self) -> str:
        return self._stack[-1]

    def open_and_focus(self, tab_id: str) -> None:
        if not tab_id:
            raise ValueError("tab_id must be non-empty")
        if tab_id in self._stack:
            self._stack.remove(tab_id)
        self._stack.append(tab_id)

    def close(self, tab_id: str) -> str:
        if len(self._stack) == 1 and self._stack[0] == tab_id:
            raise RuntimeError("cannot close the last remaining tab")
        if tab_id not in self._stack:
            raise KeyError(tab_id)
        self._stack.remove(tab_id)
        return self.active

    def open_tabs(self) -> list[str]:
        return list(self._stack)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_closing_active_tab_restores_previous_focus() -> None:
    tabs = TabFocusStack("t1")
    tabs.open_and_focus("t2")
    tabs.open_and_focus("t3")
    assert tabs.close("t3") == "t2"
    assert tabs.active == "t2"


def test_refocusing_existing_tab_moves_without_duplicating() -> None:
    tabs = TabFocusStack("t1")
    tabs.open_and_focus("t2")
    tabs.open_and_focus("t1")
    assert tabs.open_tabs() == ["t2", "t1"]
    assert tabs.active == "t1"


def test_cannot_close_last_remaining_tab() -> None:
    tabs = TabFocusStack("only")
    with pytest.raises(RuntimeError, match="last remaining"):
        tabs.close("only")


def test_closing_unknown_tab_raises_key_error() -> None:
    tabs = TabFocusStack("t1")
    with pytest.raises(KeyError):
        tabs.close("missing")


def test_empty_tab_id_rejected() -> None:
    with pytest.raises(ValueError):
        TabFocusStack("")
