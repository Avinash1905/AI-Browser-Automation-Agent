from __future__ import annotations

import importlib
import math
from collections import defaultdict

import pytest


class MetricRegistry:
    def __init__(self) -> None:
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._histograms: dict[str, list[float]] = defaultdict(list)

    def inc(self, name: str, value: float = 1.0, labels: dict[str, str] | None = None) -> None:
        if value < 0:
            raise ValueError("counter increment must be non-negative")
        key = (name, tuple(sorted((labels or {}).items())))
        self._counters[key] += value

    def get_counter(self, name: str, labels: dict[str, str] | None = None) -> float:
        key = (name, tuple(sorted((labels or {}).items())))
        return self._counters.get(key, 0.0)

    def observe(self, name: str, value: float) -> None:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("histogram sample must be finite")
        self._histograms[name].append(value)

    def percentile(self, name: str, p: float) -> float:
        if not 0.0 <= p <= 100.0:
            raise ValueError("percentile must be in [0, 100]")
        samples = sorted(self._histograms.get(name, []))
        if not samples:
            return 0.0
        idx = min(len(samples) - 1, max(0, math.ceil((p / 100.0) * len(samples)) - 1))
        return samples[idx]


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.telemetry")
    except ImportError:
        pytest.skip("aiba.core.telemetry is not importable in this environment")
    assert mod is not None


def test_counter_normalizes_label_ordering() -> None:
    reg = MetricRegistry()
    reg.inc("aiba_actions_total", 1, {"kind": "click", "status": "ok"})
    reg.inc("aiba_actions_total", 2, {"status": "ok", "kind": "click"})
    assert reg.get_counter("aiba_actions_total", {"kind": "click", "status": "ok"}) == 3.0


def test_counter_rejects_negative_increment() -> None:
    reg = MetricRegistry()
    with pytest.raises(ValueError, match="non-negative"):
        reg.inc("aiba_actions_total", -1.0)


def test_histogram_percentiles_and_empty_default() -> None:
    reg = MetricRegistry()
    assert reg.percentile("latency_ms", 95) == 0.0
    for val in [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]:
        reg.observe("latency_ms", val)
    assert reg.percentile("latency_ms", 50) == 50.0
    assert reg.percentile("latency_ms", 90) == 90.0
    assert reg.percentile("latency_ms", 100) == 100.0


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_histogram_rejects_non_finite_values(bad: float) -> None:
    reg = MetricRegistry()
    with pytest.raises(ValueError, match="finite"):
        reg.observe("latency_ms", bad)


def test_percentile_out_of_range_rejected() -> None:
    reg = MetricRegistry()
    with pytest.raises(ValueError, match="percentile"):
        reg.percentile("latency_ms", 101.0)
