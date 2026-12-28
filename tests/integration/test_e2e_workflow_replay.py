from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class RecordedStep:
    step_id: str
    action: str
    expected_hash: str


def _replay_recording(
    steps: list[RecordedStep],
    observed_hashes: dict[str, str],
) -> dict[str, object]:
    drifts: list[str] = []
    passed = 0
    for step in steps:
        actual = observed_hashes.get(step.step_id)
        if actual == step.expected_hash:
            passed += 1
        else:
            drifts.append(step.step_id)
    total = len(steps)
    return {
        "total": total,
        "passed": passed,
        "drifts": drifts,
        "ok": len(drifts) == 0,
    }


def test_aiba_replay_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.replay")
    except ImportError:
        pytest.skip("aiba.workflows.replay is not installed in this environment")
    assert mod is not None


def test_clean_replay_matches_all_fixture_snapshots() -> None:
    steps = [
        RecordedStep("s1", "goto", "h1"),
        RecordedStep("s2", "click", "h2"),
        RecordedStep("s3", "assert", "h3"),
    ]
    report = _replay_recording(steps, {"s1": "h1", "s2": "h2", "s3": "h3"})
    assert report == {"total": 3, "passed": 3, "drifts": [], "ok": True}


def test_snapshot_drift_is_reported_per_step() -> None:
    steps = [
        RecordedStep("s1", "goto", "h1"),
        RecordedStep("s2", "click", "h2"),
    ]
    report = _replay_recording(steps, {"s1": "h1", "s2": "changed"})
    assert report["ok"] is False
    assert report["passed"] == 1
    assert report["drifts"] == ["s2"]


def test_missing_snapshot_counts_as_drift() -> None:
    steps = [RecordedStep("s1", "goto", "h1")]
    report = _replay_recording(steps, {})
    assert report == {"total": 1, "passed": 0, "drifts": ["s1"], "ok": False}


def test_empty_recording_is_trivially_ok() -> None:
    assert _replay_recording([], {}) == {"total": 0, "passed": 0, "drifts": [], "ok": True}
