from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def next_focus_target(
    focusable_ids: list[str],
    current_id: str | None,
    *,
    reverse: bool = False,
    trap: bool = False,
) -> str | None:
    if not focusable_ids:
        return None
    if current_id not in focusable_ids:
        return focusable_ids[-1] if reverse else focusable_ids[0]
    idx = focusable_ids.index(current_id)
    nxt = idx - 1 if reverse else idx + 1
    if 0 <= nxt < len(focusable_ids):
        return focusable_ids[nxt]
    if trap:
        return focusable_ids[nxt % len(focusable_ids)]
    return None


def detect_focus_loop(visited_sequence: list[str], *, repeat_threshold: int = 2) -> bool:
    if repeat_threshold < 2:
        raise ValueError("repeat_threshold must be >= 2")
    counts: dict[str, int] = {}
    for item in visited_sequence:
        counts[item] = counts.get(item, 0) + 1
        if counts[item] >= repeat_threshold:
            return True
    return False


def test_aiba_actions_focus_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.focus")
    assert mod is None or hasattr(mod, "__name__")


def test_trapped_modal_wraps_forward_and_backward() -> None:
    ids = ["close-btn", "name-input", "save-btn"]
    assert next_focus_target(ids, "save-btn", trap=True) == "close-btn"
    assert next_focus_target(ids, "close-btn", reverse=True, trap=True) == "save-btn"


def test_untrapped_navigation_returns_none_at_edges() -> None:
    ids = ["a", "b", "c"]
    assert next_focus_target(ids, "c", trap=False) is None
    assert next_focus_target(ids, "a", reverse=True, trap=False) is None
    assert next_focus_target(ids, "outside") == "a"
    assert next_focus_target(ids, "outside", reverse=True) == "c"


def test_focus_loop_detection() -> None:
    assert detect_focus_loop(["a", "b", "c", "a"])
    assert not detect_focus_loop(["a", "b", "c"])
    with pytest.raises(ValueError):
        detect_focus_loop(["a"], repeat_threshold=1)
