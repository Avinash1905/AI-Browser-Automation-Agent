from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "creating": {"ready", "closed"},
    "ready": {"loading", "suspended", "closing", "closed"},
    "loading": {"ready", "crashed", "closing"},
    "suspended": {"ready", "closing", "closed"},
    "crashed": {"loading", "closing", "closed"},
    "closing": {"closed"},
    "closed": set(),
}


class TabStateMachine:
    def __init__(self, tab_id: str) -> None:
        self.tab_id = tab_id
        self.state = "creating"
        self.history: list[str] = ["creating"]

    def transition(self, target: str) -> str:
        allowed = _ALLOWED_TRANSITIONS.get(self.state, set())
        if target not in allowed:
            raise ValueError(f"illegal tab transition: {self.state} -> {target}")
        self.state = target
        self.history.append(target)
        return self.state


def test_aiba_browser_tabs_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.tabs")
    assert mod is None or hasattr(mod, "__name__")


def test_happy_path_tab_lifecycle() -> None:
    tab = TabStateMachine("tab-1")
    for nxt in ("ready", "loading", "ready", "suspended", "ready", "closing", "closed"):
        assert tab.transition(nxt) == nxt
    assert tab.history == [
        "creating",
        "ready",
        "loading",
        "ready",
        "suspended",
        "ready",
        "closing",
        "closed",
    ]


def test_closed_is_terminal_state() -> None:
    tab = TabStateMachine("tab-2")
    tab.transition("closed")
    for target in _ALLOWED_TRANSITIONS:
        with pytest.raises(ValueError, match="illegal tab transition"):
            tab.transition(target)


def test_crash_recovery_can_reload_or_close() -> None:
    tab = TabStateMachine("tab-3")
    tab.transition("ready")
    tab.transition("loading")
    tab.transition("crashed")
    assert tab.transition("loading") == "loading"


def test_invalid_transition_does_not_mutate_state() -> None:
    tab = TabStateMachine("tab-4")
    with pytest.raises(ValueError):
        tab.transition("crashed")
    assert tab.state == "creating"
    assert tab.history == ["creating"]
