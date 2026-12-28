from __future__ import annotations

import importlib
import math

import pytest


def _pass_at_k(n: int, c: int, k: int) -> float:
    if n <= 0 or k <= 0 or k > n:
        raise ValueError("must satisfy 1 <= k <= n")
    if c < 0 or c > n:
        raise ValueError("c must satisfy 0 <= c <= n")
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def _weighted_accuracy(scores: list[float], weights: list[float]) -> float:
    if len(scores) != len(weights):
        raise ValueError("scores and weights must have equal length")
    if not scores:
        return 0.0
    total_w = sum(weights)
    if total_w <= 0:
        raise ValueError("weights must sum to a positive value")
    clamped = [max(0.0, min(1.0, s)) for s in scores]
    return sum(s * w for s, w in zip(clamped, weights)) / total_w


def test_aiba_eval_metrics_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.metrics")
    except ImportError:
        pytest.skip("aiba.eval.metrics is not installed in this environment")
    assert mod is not None


def test_pass_at_k_boundary_values() -> None:
    assert _pass_at_k(n=5, c=0, k=3) == 0.0
    assert _pass_at_k(n=5, c=5, k=1) == 1.0
    assert _pass_at_k(n=5, c=3, k=3) == 1.0


def test_pass_at_k_is_monotone_in_k() -> None:
    p1 = _pass_at_k(n=10, c=2, k=1)
    p3 = _pass_at_k(n=10, c=2, k=3)
    p5 = _pass_at_k(n=10, c=2, k=5)
    assert 0.0 <= p1 <= p3 <= p5 <= 1.0


def test_weighted_accuracy_clamps_partial_credit_and_handles_empty() -> None:
    assert _weighted_accuracy([], []) == 0.0
    assert _weighted_accuracy([1.5, -0.2], [1.0, 1.0]) == pytest.approx(0.5)


def test_weighted_accuracy_respects_relative_weights() -> None:
    assert _weighted_accuracy([1.0, 0.0], [3.0, 1.0]) == pytest.approx(0.75)


def test_invalid_inputs_raise_value_error() -> None:
    with pytest.raises(ValueError, match="1 <= k <= n"):
        _pass_at_k(3, 1, 5)
    with pytest.raises(ValueError, match="equal length"):
        _weighted_accuracy([1.0], [1.0, 2.0])
