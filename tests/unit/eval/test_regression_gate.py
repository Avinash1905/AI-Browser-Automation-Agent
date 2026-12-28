from __future__ import annotations

import importlib

import pytest


def _evaluate_regression_gate(
    baseline_pass_rate: float,
    candidate_pass_rate: float,
    max_drop: float = 0.02,
    required_suites_passed: bool = True,
    flaky_rate: float = 0.0,
    max_flaky_rate: float = 0.05,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if not required_suites_passed:
        reasons.append("required_suite_failed")
    if baseline_pass_rate - candidate_pass_rate > max_drop + 1e-12:
        reasons.append("pass_rate_regression")
    if flaky_rate > max_flaky_rate:
        reasons.append("flaky_rate_exceeded")
    return (len(reasons) == 0, reasons)


def test_aiba_eval_regression_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.regression")
    except ImportError:
        pytest.skip("aiba.eval.regression is not installed in this environment")
    assert mod is not None


def test_gate_passes_within_drop_tolerance() -> None:
    passed, reasons = _evaluate_regression_gate(0.90, 0.885, max_drop=0.02)
    assert passed is True
    assert reasons == []


def test_gate_blocks_pass_rate_drop_beyond_threshold() -> None:
    passed, reasons = _evaluate_regression_gate(0.90, 0.87, max_drop=0.02)
    assert passed is False
    assert "pass_rate_regression" in reasons


def test_gate_blocks_failed_required_suite_even_with_higher_score() -> None:
    passed, reasons = _evaluate_regression_gate(0.80, 0.95, required_suites_passed=False)
    assert passed is False
    assert reasons == ["required_suite_failed"]


def test_gate_blocks_excessive_flakiness() -> None:
    passed, reasons = _evaluate_regression_gate(0.90, 0.90, flaky_rate=0.08, max_flaky_rate=0.05)
    assert passed is False
    assert reasons == ["flaky_rate_exceeded"]
