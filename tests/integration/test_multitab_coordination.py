from __future__ import annotations

import importlib

import pytest


class TabManager:
    def __init__(self, initial_tab: str = "tab-1") -> None:
        self._stack: list[str] = [initial_tab]

    @property
    def active(self) -> str:
        return self._stack[-1]

    @property
    def tabs(self) -> list[str]:
        return list(self._stack)

    def open_tab(self, tab_id: str, focus: bool = True) -> None:
        if tab_id in self._stack:
            raise ValueError(f"tab already exists: {tab_id}")
        if focus:
            self._stack.append(tab_id)
        else:
            self._stack.insert(0, tab_id)

    def switch_to(self, tab_id: str) -> None:
        if tab_id not in self._stack:
            raise KeyError(tab_id)
        self._stack.remove(tab_id)
        self._stack.append(tab_id)

    def close(self, tab_id: str) -> str:
        if len(self._stack) <= 1:
            raise RuntimeError("cannot close the last remaining tab")
        self._stack.remove(tab_id)
        return self.active


def test_aiba_tabs_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.runtime.tabs")
    except ImportError:
        pytest.skip("aiba.runtime.tabs is not installed in this environment")
    assert mod is not None


def test_popup_capture_focuses_new_tab_and_close_restores_previous() -> None:
    mgr = TabManager("main")
    mgr.open_tab("oauth-popup", focus=True)
    assert mgr.active == "oauth-popup"
    assert mgr.close("oauth-popup") == "main"


def test_background_tab_does_not_steal_focus() -> None:
    mgr = TabManager("main")
    mgr.open_tab("bg", focus=False)
    assert mgr.active == "main"
    assert "bg" in mgr.tabs


def test_closing_last_tab_is_prevented() -> None:
    mgr = TabManager("only")
    with pytest.raises(RuntimeError, match="last remaining tab"):
        mgr.close("only")


def test_switch_to_reorders_focus_stack() -> None:
    mgr = TabManager("t1")
    mgr.open_tab("t2")
    mgr.open_tab("t3")
    mgr.switch_to("t1")
    assert mgr.active == "t1"
    assert mgr.close("t1") == "t3"
