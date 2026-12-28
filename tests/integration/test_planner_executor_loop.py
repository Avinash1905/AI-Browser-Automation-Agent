from __future__ import annotations

import importlib
from collections.abc import Callable

import pytest


def _run_agent_loop(
    actions: list[str],
    verify_done: Callable[[list[str]], bool],
    max_steps: int,
) -> tuple[str, list[str]]:
    executed: list[str] = []
    for step_idx in range(max_steps):
        if verify_done(executed):
            return ("completed", executed)
        if step_idx >= len(actions):
            return ("exhausted_plan", executed)
        executed.append(actions[step_idx])
    if verify_done(executed):
        return ("completed", executed)
    return ("max_steps_reached", executed)


def test_aiba_agent_loop_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.agent.loop")
    except ImportError:
        pytest.skip("aiba.agent.loop is not installed in this environment")
    assert mod is not None


def test_loop_stops_immediately_once_goal_is_verified() -> None:
    plan = ["goto:/login", "type:user", "type:pass", "click:submit", "noop"]
    status, ran = _run_agent_loop(plan, lambda hist: "click:submit" in hist, max_steps=10)
    assert status == "completed"
    assert ran == ["goto:/login", "type:user", "type:pass", "click:submit"]


def test_loop_respects_max_steps_limit() -> None:
    plan = ["s1", "s2", "s3", "s4"]
    status, ran = _run_agent_loop(plan, lambda hist: False, max_steps=2)
    assert status == "max_steps_reached"
    assert len(ran) == 2


def test_loop_completes_on_exact_last_allowed_step() -> None:
    plan = ["open", "submit"]
    status, ran = _run_agent_loop(plan, lambda hist: "submit" in hist, max_steps=2)
    assert status == "completed"
    assert ran == ["open", "submit"]


def test_loop_reports_exhausted_plan_when_verifier_never_passes() -> None:
    status, ran = _run_agent_loop(["only_step"], lambda hist: False, max_steps=5)
    assert status == "exhausted_plan"
    assert ran == ["only_step"]
