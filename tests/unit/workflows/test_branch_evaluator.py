from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable

import pytest


@dataclass(frozen=True)
class BranchRule:
    name: str
    target: str
    predicate: Callable[[dict[str, object]], bool]


def _select_branch(
    rules: list[BranchRule],
    context: dict[str, object],
    default_target: str,
) -> tuple[str, list[str]]:
    evaluated: list[str] = []
    for rule in rules:
        evaluated.append(rule.name)
        if rule.predicate(context):
            return (rule.target, evaluated)
    return (default_target, evaluated)


def test_aiba_branching_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.branching")
    except ImportError:
        pytest.skip("aiba.workflows.branching is not installed in this environment")
    assert mod is not None


def test_first_matching_branch_wins_and_short_circuits() -> None:
    rules = [
        BranchRule("needs_mfa", "mfa_step", lambda c: bool(c.get("mfa"))),
        BranchRule("logged_in", "dashboard", lambda c: bool(c.get("authed"))),
    ]
    target, evaluated = _select_branch(rules, {"mfa": True, "authed": True}, "login")
    assert target == "mfa_step"
    assert evaluated == ["needs_mfa"]


def test_falls_back_to_default_when_no_rule_matches() -> None:
    rules = [
        BranchRule("cart_non_empty", "checkout", lambda c: int(c.get("items", 0)) > 0),
    ]
    target, evaluated = _select_branch(rules, {"items": 0}, "browse")
    assert target == "browse"
    assert evaluated == ["cart_non_empty"]


def test_empty_rules_always_take_default_target() -> None:
    target, evaluated = _select_branch([], {"any": 1}, "fallback")
    assert target == "fallback"
    assert evaluated == []


def test_second_rule_evaluated_only_when_first_is_false() -> None:
    rules = [
        BranchRule("admin", "admin_panel", lambda c: c.get("role") == "admin"),
        BranchRule("editor", "editor_home", lambda c: c.get("role") == "editor"),
    ]
    target, evaluated = _select_branch(rules, {"role": "editor"}, "viewer")
    assert target == "editor_home"
    assert evaluated == ["admin", "editor"]
