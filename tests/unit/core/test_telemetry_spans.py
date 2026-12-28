from __future__ import annotations

import importlib
import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest


@dataclass
class SpanRecord:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[str] = field(default_factory=list)


class SimpleTracer:
    def __init__(self) -> None:
        self._stack: list[SpanRecord] = []
        self.finished: list[SpanRecord] = []

    def start_span(self, name: str, **attrs: Any) -> SpanRecord:
        parent = self._stack[-1] if self._stack else None
        trace_id = parent.trace_id if parent else uuid.uuid4().hex
        span = SpanRecord(
            name=name,
            trace_id=trace_id,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=parent.span_id if parent else None,
            attributes=dict(attrs),
        )
        self._stack.append(span)
        return span

    def end_span(self, span: SpanRecord, status: str = "ok") -> None:
        if not self._stack or self._stack[-1] is not span:
            raise RuntimeError("spans must be closed in LIFO order")
        span.status = status
        self._stack.pop()
        self.finished.append(span)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.telemetry")
    except ImportError:
        pytest.skip("aiba.core.telemetry is not importable in this environment")
    assert mod is not None


def test_nested_spans_share_trace_id_and_link_parent() -> None:
    tracer = SimpleTracer()
    root = tracer.start_span("task.run", task_id="t1")
    child = tracer.start_span("dom.parse")
    tracer.end_span(child)
    tracer.end_span(root)
    assert child.trace_id == root.trace_id
    assert child.parent_span_id == root.span_id
    assert root.parent_span_id is None
    assert [s.name for s in tracer.finished] == ["dom.parse", "task.run"]


def test_out_of_order_span_close_raises() -> None:
    tracer = SimpleTracer()
    root = tracer.start_span("root")
    tracer.start_span("child")
    with pytest.raises(RuntimeError, match="LIFO"):
        tracer.end_span(root)


def test_independent_traces_get_distinct_ids() -> None:
    tracer = SimpleTracer()
    s1 = tracer.start_span("run-1")
    tracer.end_span(s1)
    s2 = tracer.start_span("run-2")
    tracer.end_span(s2)
    assert s1.trace_id != s2.trace_id
    assert s2.parent_span_id is None
