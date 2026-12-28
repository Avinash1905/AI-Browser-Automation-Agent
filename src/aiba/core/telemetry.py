"""In-memory telemetry metrics (counters, gauges, histograms) and tracing spans."""

from __future__ import annotations

import contextvars
import math
import threading
import time
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

_ACTIVE_SPAN: contextvars.ContextVar[Span | None] = contextvars.ContextVar(
    "aiba_active_span",
    default=None,
)


def _metric_key(name: str, tags: Mapping[str, str] | None = None) -> tuple[str, tuple[tuple[str, str], ...]]:
    normalized = tuple(sorted((str(k), str(v)) for k, v in (tags or {}).items()))
    return (name, normalized)


@dataclass(frozen=True, slots=True)
class SpanEvent:
    """Timestamped annotation recorded inside a tracing span."""

    name: str
    timestamp_ns: int
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Span:
    """Single unit of timed work inside a distributed or local trace."""

    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    start_ns: int = field(default_factory=time.time_ns)
    end_ns: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[SpanEvent] = field(default_factory=list)
    status: str = "ok"
    error_message: str | None = None

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    def add_event(self, name: str, attributes: Mapping[str, Any] | None = None) -> None:
        self.events.append(
            SpanEvent(
                name=name,
                timestamp_ns=time.time_ns(),
                attributes=dict(attributes) if attributes else {},
            )
        )

    def record_error(self, error: BaseException) -> None:
        self.status = "error"
        self.error_message = f"{type(error).__name__}: {error}"
        self.add_event("exception", {"type": type(error).__name__, "message": str(error)})

    def finish(self) -> None:
        if self.end_ns is None:
            self.end_ns = time.time_ns()

    @property
    def duration_ms(self) -> float:
        end = self.end_ns if self.end_ns is not None else time.time_ns()
        return (end - self.start_ns) / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "duration_ms": round(self.duration_ms, 3),
            "status": self.status,
            "error_message": self.error_message,
            "attributes": dict(self.attributes),
            "events": [
                {
                    "name": event.name,
                    "timestamp_ns": event.timestamp_ns,
                    "attributes": dict(event.attributes),
                }
                for event in self.events
            ],
        }


@dataclass(frozen=True, slots=True)
class HistogramSummary:
    """Computed aggregate statistics for a histogram metric."""

    count: int
    total: float
    minimum: float
    maximum: float
    mean: float
    p50: float
    p95: float
    p99: float


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * (pct / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[low]
    weight = rank - low
    return sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight


class MetricsRegistry:
    """Thread-safe registry for counters, gauges, and latency histograms."""

    def __init__(self, max_histogram_samples: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._histograms: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = {}
        self._max_samples = max_histogram_samples

    def inc(self, name: str, amount: float = 1.0, tags: Mapping[str, str] | None = None) -> float:
        """Increment a counter and return its updated value."""
        key = _metric_key(name, tags)
        with self._lock:
            new_value = self._counters.get(key, 0.0) + amount
            self._counters[key] = new_value
            return new_value

    def set_gauge(self, name: str, value: float, tags: Mapping[str, str] | None = None) -> None:
        """Set a gauge to an absolute reading."""
        key = _metric_key(name, tags)
        with self._lock:
            self._gauges[key] = float(value)

    def observe(self, name: str, value: float, tags: Mapping[str, str] | None = None) -> None:
        """Append a sample to a histogram, trimming oldest samples if bounded."""
        key = _metric_key(name, tags)
        with self._lock:
            samples = self._histograms.setdefault(key, [])
            samples.append(float(value))
            if len(samples) > self._max_samples:
                del samples[: len(samples) - self._max_samples]

    def get_counter(self, name: str, tags: Mapping[str, str] | None = None) -> float:
        key = _metric_key(name, tags)
        with self._lock:
            return self._counters.get(key, 0.0)

    def get_gauge(self, name: str, tags: Mapping[str, str] | None = None) -> float | None:
        key = _metric_key(name, tags)
        with self._lock:
            return self._gauges.get(key)

    def summarize_histogram(
        self, name: str, tags: Mapping[str, str] | None = None
    ) -> HistogramSummary | None:
        key = _metric_key(name, tags)
        with self._lock:
            raw = list(self._histograms.get(key, ()))
        if not raw:
            return None
        raw.sort()
        total = sum(raw)
        return HistogramSummary(
            count=len(raw),
            total=total,
            minimum=raw[0],
            maximum=raw[-1],
            mean=total / len(raw),
            p50=_percentile(raw, 50.0),
            p95=_percentile(raw, 95.0),
            p99=_percentile(raw, 99.0),
        )

    def snapshot(self) -> dict[str, Any]:
        """Return a serializable snapshot of all registered metrics."""
        with self._lock:
            counters = {
                f"{name}{dict(tags)}": value for (name, tags), value in self._counters.items()
            }
            gauges = {
                f"{name}{dict(tags)}": value for (name, tags), value in self._gauges.items()
            }
            hist_keys = list(self._histograms.keys())
        histograms: dict[str, dict[str, float | int]] = {}
        for name, tags in hist_keys:
            summary = self.summarize_histogram(name, dict(tags))
            if summary is not None:
                histograms[f"{name}{dict(tags)}"] = {
                    "count": summary.count,
                    "mean": round(summary.mean, 3),
                    "p50": round(summary.p50, 3),
                    "p95": round(summary.p95, 3),
                    "p99": round(summary.p99, 3),
                }
        return {"counters": counters, "gauges": gauges, "histograms": histograms}

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()


class Tracer:
    """Lightweight in-memory tracer recording nested ``Span`` lifecycles."""

    def __init__(self, metrics: MetricsRegistry | None = None, enabled: bool = True) -> None:
        self.metrics = metrics
        self.enabled = enabled
        self._lock = threading.Lock()
        self._completed: list[Span] = []

    @property
    def current_span(self) -> Span | None:
        return _ACTIVE_SPAN.get()

    @contextmanager
    def start_span(
        self,
        name: str,
        attributes: Mapping[str, Any] | None = None,
    ) -> Iterator[Span]:
        """Start a child span, record errors, and persist completion timing."""
        parent = _ACTIVE_SPAN.get()
        trace_id = parent.trace_id if parent is not None else uuid.uuid4().hex
        span = Span(
            name=name,
            trace_id=trace_id,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=parent.span_id if parent is not None else None,
            attributes=dict(attributes) if attributes else {},
        )
        token = _ACTIVE_SPAN.set(span)
        try:
            yield span
        except BaseException as exc:
            span.record_error(exc)
            raise
        finally:
            span.finish()
            _ACTIVE_SPAN.reset(token)
            if self.enabled:
                with self._lock:
                    self._completed.append(span)
                if self.metrics is not None:
                    tags = {"span": name, "status": span.status}
                    self.metrics.inc("span.count", 1.0, tags=tags)
                    self.metrics.observe("span.duration_ms", span.duration_ms, tags=tags)

    def get_completed_spans(self) -> list[Span]:
        with self._lock:
            return list(self._completed)

    def clear(self) -> None:
        with self._lock:
            self._completed.clear()
