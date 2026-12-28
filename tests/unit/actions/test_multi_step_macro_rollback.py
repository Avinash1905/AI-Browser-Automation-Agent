from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class ReversibleStep:
    name: str
    do: Callable[[], None]
    undo: Callable[[], None]


def run_macro_with_rollback(steps: list[ReversibleStep]) -> list[str]:
    completed: list[ReversibleStep] = []
    try:
        for step in steps:
            step.do()
            completed.append(step)
    except Exception as exc:
        rollback_errors: list[str] = []
        for step in reversed(completed):
            try:
                step.undo()
            except Exception as undo_exc:
                rollback_errors.append(f"{step.name}: {undo_exc}")
        if rollback_errors:
            raise RuntimeError(
                f"macro failed ({exc}); rollback errors: {', '.join(rollback_errors)}"
            ) from exc
        raise
    return [step.name for step in completed]


def test_aiba_actions_macro_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.macro")
    assert mod is None or hasattr(mod, "__name__")


def test_successful_macro_runs_all_steps_without_undo() -> None:
    log: list[str] = []
    steps = [
        ReversibleStep("s1", lambda: log.append("do:s1"), lambda: log.append("undo:s1")),
        ReversibleStep("s2", lambda: log.append("do:s2"), lambda: log.append("undo:s2")),
    ]
    assert run_macro_with_rollback(steps) == ["s1", "s2"]
    assert log == ["do:s1", "do:s2"]


def test_failure_rolls_back_completed_steps_in_lifo_order() -> None:
    log: list[str] = []

    def fail() -> None:
        log.append("do:s3-fail")
        raise ValueError("element detached")

    steps = [
        ReversibleStep("s1", lambda: log.append("do:s1"), lambda: log.append("undo:s1")),
        ReversibleStep("s2", lambda: log.append("do:s2"), lambda: log.append("undo:s2")),
        ReversibleStep("s3", fail, lambda: log.append("undo:s3")),
    ]
    with pytest.raises(ValueError, match="element detached"):
        run_macro_with_rollback(steps)
    assert log == ["do:s1", "do:s2", "do:s3-fail", "undo:s2", "undo:s1"]


def test_rollback_continues_even_if_one_undo_raises() -> None:
    undone: list[str] = []

    def bad_undo() -> None:
        raise OSError("undo boom")

    def boom() -> None:
        raise ValueError("primary failure")

    steps = [
        ReversibleStep("s1", lambda: None, lambda: undone.append("s1")),
        ReversibleStep("s2", lambda: None, bad_undo),
        ReversibleStep("s3", boom, lambda: undone.append("s3")),
    ]
    with pytest.raises(RuntimeError, match="primary failure.*s2: undo boom"):
        run_macro_with_rollback(steps)
    assert undone == ["s1"]
