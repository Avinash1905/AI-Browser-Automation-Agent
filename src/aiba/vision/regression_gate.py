"""Visual regression threshold gate for automated browser checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Sequence

from .base import BoundingBox, Frame
from .cropping import mask_regions
from .screenshot_diff import DiffResult, diff_frames


class GateStatus(str, Enum):
    """Outcome of evaluating a frame against its baseline snapshot."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class RegressionPolicy:
    """Thresholds controlling when a visual delta warns or fails CI."""

    channel_tolerance: int = 8
    max_change_ratio: float = 0.01
    warn_change_ratio: float = 0.002
    max_hash_distance: int = 4
    max_rmse: float = 12.0
    ignore_regions: tuple[BoundingBox, ...] = ()
    allow_size_mismatch: bool = False

    def __post_init__(self) -> None:
        if not (0.0 <= self.warn_change_ratio <= self.max_change_ratio <= 1.0):
            raise ValueError(
                "Expected 0 <= warn_change_ratio <= max_change_ratio <= 1"
            )
        if self.max_hash_distance < 0:
            raise ValueError("max_hash_distance must be non-negative")
        if self.max_rmse < 0.0:
            raise ValueError("max_rmse must be non-negative")


@dataclass(frozen=True, slots=True)
class GateViolation:
    """Single policy threshold breach recorded during gate evaluation."""

    metric: str
    actual: float
    threshold: float
    severity: GateStatus
    message: str


@dataclass(frozen=True, slots=True)
class GateReport:
    """Complete result for a single named visual regression assertion."""

    name: str
    status: GateStatus
    diff: DiffResult | None
    violations: tuple[GateViolation, ...] = field(default_factory=tuple)

    @property
    def passed(self) -> bool:
        """Return ``True`` unless the gate failed hard thresholds."""
        return self.status is not GateStatus.FAIL

    def to_dict(self) -> dict[str, object]:
        """Serialize this report into a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "status": self.status.value,
            "passed": self.passed,
            "change_ratio": self.diff.change_ratio if self.diff else None,
            "rmse": self.diff.rmse if self.diff else None,
            "hash_distance": self.diff.hash_distance if self.diff else None,
            "diff_box": self.diff.diff_box.to_dict() if self.diff and self.diff.diff_box else None,
            "violations": [
                {
                    "metric": v.metric,
                    "actual": v.actual,
                    "threshold": v.threshold,
                    "severity": v.severity.value,
                    "message": v.message,
                }
                for v in self.violations
            ],
        }


def evaluate_regression(
    name: str,
    baseline: Frame,
    candidate: Frame,
    policy: RegressionPolicy | None = None,
) -> GateReport:
    """Compare ``candidate`` against ``baseline`` under ``policy`` rules."""
    cfg = policy or RegressionPolicy()
    if baseline.width != candidate.width or baseline.height != candidate.height:
        severity = GateStatus.WARN if cfg.allow_size_mismatch else GateStatus.FAIL
        violation = GateViolation(
            metric="dimensions",
            actual=float(candidate.width * candidate.height),
            threshold=float(baseline.width * baseline.height),
            severity=severity,
            message=(
                f"Frame size changed from {baseline.width}x{baseline.height} "
                f"to {candidate.width}x{candidate.height}"
            ),
        )
        return GateReport(name=name, status=severity, diff=None, violations=(violation,))

    eff_base = baseline
    eff_cand = candidate
    if cfg.ignore_regions:
        eff_base = mask_regions(baseline, cfg.ignore_regions, default_fill=(0, 0, 0))
        eff_cand = mask_regions(candidate, cfg.ignore_regions, default_fill=(0, 0, 0))

    diff = diff_frames(eff_base, eff_cand, channel_tolerance=cfg.channel_tolerance)
    violations: list[GateViolation] = []

    if diff.change_ratio > cfg.max_change_ratio:
        violations.append(
            GateViolation(
                metric="change_ratio",
                actual=diff.change_ratio,
                threshold=cfg.max_change_ratio,
                severity=GateStatus.FAIL,
                message=(
                    f"Changed pixel ratio {diff.change_ratio:.4f} exceeds "
                    f"limit {cfg.max_change_ratio:.4f}"
                ),
            )
        )
    elif diff.change_ratio > cfg.warn_change_ratio:
        violations.append(
            GateViolation(
                metric="change_ratio",
                actual=diff.change_ratio,
                threshold=cfg.warn_change_ratio,
                severity=GateStatus.WARN,
                message=(
                    f"Changed pixel ratio {diff.change_ratio:.4f} exceeds "
                    f"warning threshold {cfg.warn_change_ratio:.4f}"
                ),
            )
        )

    if diff.hash_distance > cfg.max_hash_distance:
        violations.append(
            GateViolation(
                metric="hash_distance",
                actual=float(diff.hash_distance),
                threshold=float(cfg.max_hash_distance),
                severity=GateStatus.FAIL,
                message=(
                    f"Perceptual hash distance {diff.hash_distance} exceeds "
                    f"limit {cfg.max_hash_distance}"
                ),
            )
        )

    if diff.rmse > cfg.max_rmse:
        violations.append(
            GateViolation(
                metric="rmse",
                actual=diff.rmse,
                threshold=cfg.max_rmse,
                severity=GateStatus.FAIL,
                message=f"RMSE {diff.rmse:.2f} exceeds limit {cfg.max_rmse:.2f}",
            )
        )

    if any(v.severity is GateStatus.FAIL for v in violations):
        status = GateStatus.FAIL
    elif violations:
        status = GateStatus.WARN
    else:
        status = GateStatus.PASS

    return GateReport(name=name, status=status, diff=diff, violations=tuple(violations))


class RegressionGate:
    """Stateful collector evaluating multiple named screenshot checks."""

    def __init__(self, default_policy: RegressionPolicy | None = None) -> None:
        self.default_policy = default_policy or RegressionPolicy()
        self.reports: list[GateReport] = []

    def check(
        self,
        name: str,
        baseline: Frame,
        candidate: Frame,
        policy: RegressionPolicy | None = None,
    ) -> GateReport:
        """Evaluate and record one named regression check."""
        report = evaluate_regression(name, baseline, candidate, policy or self.default_policy)
        self.reports.append(report)
        return report

    @property
    def failed_reports(self) -> list[GateReport]:
        """Return all checks that resulted in :attr:`GateStatus.FAIL`."""
        return [r for r in self.reports if r.status is GateStatus.FAIL]

    def all_passed(self) -> bool:
        """Return ``True`` when no recorded check failed."""
        return not self.failed_reports

    def summary(self) -> dict[str, int]:
        """Count recorded reports by status."""
        counts = {status.value: 0 for status in GateStatus}
        for report in self.reports:
            counts[report.status.value] += 1
        return counts

    def to_json(self, indent: int = 2) -> str:
        """Serialize the full suite result to formatted JSON."""
        payload = {
            "summary": self.summary(),
            "all_passed": self.all_passed(),
            "reports": [r.to_dict() for r in self.reports],
        }
        return json.dumps(payload, indent=indent)

    def clear(self) -> None:
        """Reset recorded reports."""
        self.reports.clear()


def summarize_reports(reports: Sequence[GateReport]) -> str:
    """Format a compact multi-line summary of gate results."""
    lines = [
        f"[{r.status.value.upper()}] {r.name}"
        + (f" ({len(r.violations)} issue(s))" if r.violations else "")
        for r in reports
    ]
    return "\n".join(lines)
