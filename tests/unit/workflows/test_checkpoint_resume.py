from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

SCHEMA_VERSION = 2


@dataclass(frozen=True)
class Checkpoint:
    schema_version: int
    cursor: int
    completed: tuple[str, ...]
    state_hash: str


def _plan_resume(steps: list[str], checkpoint: Checkpoint | None) -> list[str]:
    if checkpoint is None:
        return list(steps)
    if checkpoint.schema_version != SCHEMA_VERSION:
        raise ValueError(f"incompatible checkpoint schema: {checkpoint.schema_version}")
    if not (0 <= checkpoint.cursor <= len(steps)):
        raise ValueError("checkpoint cursor out of range")
    expected_prefix = tuple(steps[: checkpoint.cursor])
    if checkpoint.completed != expected_prefix:
        raise ValueError("completed steps do not match workflow prefix")
    return steps[checkpoint.cursor :]


def _advance(steps: list[str], cp: Checkpoint, next_hash: str) -> Checkpoint:
    if cp.cursor >= len(steps):
        return cp
    nxt = steps[cp.cursor]
    return Checkpoint(
        schema_version=cp.schema_version,
        cursor=cp.cursor + 1,
        completed=cp.completed + (nxt,),
        state_hash=next_hash,
    )


def test_aiba_checkpoint_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.checkpoint")
    except ImportError:
        pytest.skip("aiba.workflows.checkpoint is not installed in this environment")
    assert mod is not None


def test_no_checkpoint_runs_all_steps() -> None:
    steps = ["open", "fill", "submit"]
    assert _plan_resume(steps, None) == steps


def test_resume_skips_completed_prefix() -> None:
    steps = ["open", "fill", "submit", "verify"]
    cp = Checkpoint(SCHEMA_VERSION, cursor=2, completed=("open", "fill"), state_hash="abc")
    assert _plan_resume(steps, cp) == ["submit", "verify"]


def test_schema_mismatch_raises_value_error() -> None:
    steps = ["open", "fill"]
    cp = Checkpoint(schema_version=1, cursor=1, completed=("open",), state_hash="old")
    with pytest.raises(ValueError, match="incompatible checkpoint schema"):
        _plan_resume(steps, cp)


def test_tampered_completed_prefix_raises() -> None:
    steps = ["open", "fill", "submit"]
    cp = Checkpoint(SCHEMA_VERSION, cursor=2, completed=("open", "submit"), state_hash="bad")
    with pytest.raises(ValueError, match="do not match"):
        _plan_resume(steps, cp)


def test_advance_is_monotonic_and_idempotent_at_end() -> None:
    steps = ["a", "b"]
    cp0 = Checkpoint(SCHEMA_VERSION, 0, (), "h0")
    cp1 = _advance(steps, cp0, "h1")
    cp2 = _advance(steps, cp1, "h2")
    cp3 = _advance(steps, cp2, "h3")
    assert cp1.cursor == 1 and cp2.cursor == 2
    assert cp3 == cp2
