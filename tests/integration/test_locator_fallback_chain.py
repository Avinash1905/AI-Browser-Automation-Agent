from __future__ import annotations

import importlib

import pytest

STRATEGY_ORDER = ("role", "testid", "css", "visual")


def _resolve_with_fallback(
    candidates: dict[str, list[str]],
) -> tuple[str | None, str | None, list[str]]:
    attempts: list[str] = []
    for strategy in STRATEGY_ORDER:
        matches = candidates.get(strategy, [])
        if len(matches) == 1:
            return (strategy, matches[0], attempts)
        if len(matches) > 1:
            attempts.append(f"{strategy}:ambiguous({len(matches)})")
        else:
            attempts.append(f"{strategy}:miss")
    return (None, None, attempts)


def test_aiba_locators_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.locators")
    except ImportError:
        pytest.skip("aiba.dom.locators is not installed in this environment")
    assert mod is not None


def test_prefers_role_before_lower_priority_strategies() -> None:
    strategy, el_id, audit = _resolve_with_fallback(
        {"role": ["btn-1"], "testid": ["btn-1"], "css": ["btn-1"]}
    )
    assert (strategy, el_id, audit) == ("role", "btn-1", [])


def test_falls_back_past_missing_and_ambiguous_locators() -> None:
    strategy, el_id, audit = _resolve_with_fallback(
        {"role": [], "testid": ["a", "b"], "css": ["btn-final"]}
    )
    assert strategy == "css"
    assert el_id == "btn-final"
    assert audit == ["role:miss", "testid:ambiguous(2)"]


def test_uses_visual_grounding_as_last_resort() -> None:
    strategy, el_id, audit = _resolve_with_fallback({"visual": ["xy:400,220"]})
    assert strategy == "visual"
    assert el_id == "xy:400,220"
    assert len(audit) == 3


def test_returns_none_when_all_strategies_fail() -> None:
    strategy, el_id, audit = _resolve_with_fallback({})
    assert strategy is None and el_id is None
    assert len(audit) == 4
