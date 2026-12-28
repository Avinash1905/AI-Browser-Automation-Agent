from __future__ import annotations

import importlib
import math

import pytest


def _percentile(samples: list[float], pct: float) -> float:
    if not (0.0 < pct <= 100.0):
        raise ValueError("pct must be in (0, 100]")
    if not samples:
        raise ValueError("samples must not be empty")
    ordered = sorted(samples)
    rank = max(1, math.ceil((pct / 100.0) * len(ordered)))
    return ordered[rank - 1]


def _summary_ms(samples: list[float]) -> dict[str, float] | None:
    if not samples:
        return None
    return {
        "p50": _percentile(samples, 50.0),
        "p95": _percentile(samples, 95.0),
        "p99": _percentile(samples, 99.0),
    }


def test_aiba_eval_latency_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.latency")
    except ImportError:
        pytest.skip("aiba.eval.latency is not installed in this environment")
    assert mod is not None


def test_percentiles_are_monotone_and_within_sample_range() -> None:
    samples = [float(x) for x in range(1, 101)]
    stats = _summary_ms(samples)
    assert stats is not None
    assert stats["p50"] == 50.0
    assert stats["p95"] == 95.0
    assert stats["p99"] == 99.0
    assert min(samples) <= stats["p50"] <= stats["p95"] <= stats["p99"] <= max(samples)


def test_singleton_sample_returns_same_value_for_all_percentiles() -> None:
    assert _summary_ms([123.4]) == {"p50": 123.4, "p95": 123.4, "p99": 123.4}


def test_empty_samples_returns_none_summary() -> None:
    assert _summary_ms([]) is None


def test_unsorted_input_does_not_affect_result() -> None:
    data = [500.0, 10.0, 200.0, 50.0, 100.0]
    assert _percentile(data, 50.0) == _percentile(sorted(data), 50.0)


def test_invalid_percentile_raises() -> None:
    with pytest.raises(ValueError, match="pct"):
        _percentile([1.0, 2.0], 0.0)
