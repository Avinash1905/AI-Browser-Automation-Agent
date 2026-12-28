"""Pure-stdlib metrics for task success, step efficiency, and locator healing."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class LocatorEvent:
    """Single locator resolution attempt recorded during a task run."""

    selector: str
    matched_directly: bool
    healed: bool = False
    confidence: float = 1.0
    duration_ms: float = 0.0

    @property
    def resolved(self) -> bool:
        return self.matched_directly or self.healed


@dataclass(frozen=True, slots=True)
class TaskMetricRecord:
    """Evaluation outcome for a single benchmarked web automation task."""

    task_id: str
    category: str
    succeeded: bool
    steps_taken: int
    optimal_steps: int
    duration_ms: float
    locator_events: tuple[LocatorEvent, ...] = ()
    extraction_score: float | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvalSummary:
    """Aggregated evaluation report across a suite of web tasks."""

    total_tasks: int
    succeeded_tasks: int
    success_rate: float
    avg_step_efficiency: float
    locator_total_events: int
    locator_direct_rate: float
    locator_heal_rate: float
    locator_failure_rate: float
    avg_extraction_f1: float | None
    latency_p50_ms: float
    latency_p95_ms: float
    by_category: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def format_summary(self) -> str:
        lines = [
            f"Tasks: {self.succeeded_tasks}/{self.total_tasks} passed ({self.success_rate:.1%})",
            f"Avg step efficiency: {self.avg_step_efficiency:.3f}",
            f"Locator direct: {self.locator_direct_rate:.1%} | healed: {self.locator_heal_rate:.1%} | failed: {self.locator_failure_rate:.1%}",
            f"Latency p50={self.latency_p50_ms:.2f}ms p95={self.latency_p95_ms:.2f}ms",
        ]
        if self.avg_extraction_f1 is not None:
            lines.append(f"Extraction avg F1: {self.avg_extraction_f1:.3f}")
        return "\n".join(lines)


def task_success_rate(records: Sequence[TaskMetricRecord]) -> float:
    """Return fraction of tasks that succeeded in ``[0.0, 1.0]``."""
    if not records:
        return 0.0
    return sum(1 for r in records if r.succeeded) / len(records)


def step_efficiency(steps_taken: int, optimal_steps: int) -> float:
    """Return ``optimal_steps / steps_taken`` clamped to ``[0.0, 1.0]``."""
    if steps_taken <= 0 or optimal_steps <= 0:
        return 0.0
    return min(1.0, optimal_steps / steps_taken)


def locator_healing_rate(events: Sequence[LocatorEvent]) -> float:
    """Return fraction of *missed* direct lookups recovered via self-healing."""
    missed = [e for e in events if not e.matched_directly]
    if not missed:
        return 1.0 if events else 0.0
    healed = sum(1 for e in missed if e.healed)
    return healed / len(missed)


def extraction_f1(expected: Sequence[str], predicted: Sequence[str]) -> float:
    """Compute token/item set F1 score between expected and predicted values."""
    exp_set = {item.strip().lower() for item in expected if item.strip()}
    pred_set = {item.strip().lower() for item in predicted if item.strip()}
    if not exp_set and not pred_set:
        return 1.0
    if not exp_set or not pred_set:
        return 0.0
    tp = len(exp_set & pred_set)
    if tp == 0:
        return 0.0
    precision = tp / len(pred_set)
    recall = tp / len(exp_set)
    return 2.0 * precision * recall / (precision + recall)


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile ``pct`` in ``[0, 100]``."""
    if not values:
        return 0.0
    if not 0.0 <= pct <= 100.0:
        raise ValueError("pct must be in [0, 100].")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return float(ordered[lo])
    weight = rank - lo
    return float(ordered[lo] + weight * (ordered[hi] - ordered[lo]))


def aggregate_metrics(records: Sequence[TaskMetricRecord]) -> EvalSummary:
    """Aggregate per-task records into a full :class:`EvalSummary`."""
    total = len(records)
    succeeded = sum(1 for r in records if r.succeeded)
    eff_values = [step_efficiency(r.steps_taken, r.optimal_steps) for r in records if r.succeeded]
    avg_eff = sum(eff_values) / len(eff_values) if eff_values else 0.0

    all_events: list[LocatorEvent] = [ev for r in records for ev in r.locator_events]
    ev_total = len(all_events)
    if ev_total:
        direct_rate = sum(1 for e in all_events if e.matched_directly) / ev_total
        heal_rate = sum(1 for e in all_events if not e.matched_directly and e.healed) / ev_total
        fail_rate = sum(1 for e in all_events if not e.resolved) / ev_total
    else:
        direct_rate = heal_rate = fail_rate = 0.0

    f1_scores = [r.extraction_score for r in records if r.extraction_score is not None]
    avg_f1 = (sum(f1_scores) / len(f1_scores)) if f1_scores else None
    latencies = [r.duration_ms for r in records]

    by_category: dict[str, dict[str, Any]] = {}
    categories = sorted({r.category for r in records})
    for cat in categories:
        subset = [r for r in records if r.category == cat]
        by_category[cat] = {
            "total": len(subset),
            "succeeded": sum(1 for r in subset if r.succeeded),
            "success_rate": round(task_success_rate(subset), 4),
            "avg_duration_ms": round(sum(r.duration_ms for r in subset) / len(subset), 3),
        }

    return EvalSummary(
        total_tasks=total,
        succeeded_tasks=succeeded,
        success_rate=round(task_success_rate(records), 4),
        avg_step_efficiency=round(avg_eff, 4),
        locator_total_events=ev_total,
        locator_direct_rate=round(direct_rate, 4),
        locator_heal_rate=round(heal_rate, 4),
        locator_failure_rate=round(fail_rate, 4),
        avg_extraction_f1=round(avg_f1, 4) if avg_f1 is not None else None,
        latency_p50_ms=round(percentile(latencies, 50.0), 3),
        latency_p95_ms=round(percentile(latencies, 95.0), 3),
        by_category=by_category,
    )
