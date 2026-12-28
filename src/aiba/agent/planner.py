"""Task planner and step decomposer for multi-step browser automation goals."""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StepStatus(str, Enum):
    """Execution status of a single planned step."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class PlanStatus(str, Enum):
    """Overall status of an execution plan."""

    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"


class PlanValidationError(ValueError):
    """Raised when a plan contains missing dependencies or dependency cycles."""


@dataclass(slots=True)
class PlannedStep:
    """Single actionable step within an :class:`ExecutionPlan`."""

    step_id: str
    description: str
    action_hint: str = "generic"
    target: str | None = None
    depends_on: list[str] = field(default_factory=list)
    status: StepStatus = StepStatus.PENDING
    attempts: int = 0
    max_attempts: int = 2
    result_summary: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def can_retry(self) -> bool:
        """Return whether this step has remaining retry attempts."""
        return self.attempts < self.max_attempts

    def to_dict(self) -> dict[str, Any]:
        """Serialize the step into a plain dictionary."""
        return {
            "step_id": self.step_id,
            "description": self.description,
            "action_hint": self.action_hint,
            "target": self.target,
            "depends_on": list(self.depends_on),
            "status": self.status.value,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "result_summary": self.result_summary,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class ExecutionPlan:
    """Directed acyclic graph of ordered steps achieving a user goal."""

    goal: str
    steps: list[PlannedStep] = field(default_factory=list)
    revision: int = 1
    status: PlanStatus = PlanStatus.DRAFT
    created_at: float = field(default_factory=time.time)
    notes: list[str] = field(default_factory=list)

    def step_by_id(self, step_id: str) -> PlannedStep:
        """Look up a step by ID or raise ``KeyError``."""
        for step in self.steps:
            if step.step_id == step_id:
                return step
        raise KeyError(f"Unknown step_id: {step_id}")

    def ready_steps(self) -> list[PlannedStep]:
        """Return pending steps whose dependencies are all satisfied."""
        done_ids = {s.step_id for s in self.steps if s.status in {StepStatus.DONE, StepStatus.SKIPPED}}
        return [
            step
            for step in self.steps
            if step.status == StepStatus.PENDING and all(dep in done_ids for dep in step.depends_on)
        ]

    def next_step(self) -> PlannedStep | None:
        """Return the first ready step, or ``None`` if none are runnable."""
        ready = self.ready_steps()
        return ready[0] if ready else None

    def mark_started(self, step_id: str) -> PlannedStep:
        """Mark a step as in progress and increment its attempt counter."""
        step = self.step_by_id(step_id)
        step.status = StepStatus.IN_PROGRESS
        step.attempts += 1
        self.status = PlanStatus.ACTIVE
        return step

    def mark_done(self, step_id: str, summary: str | None = None) -> PlannedStep:
        """Mark a step complete and update overall plan status if finished."""
        step = self.step_by_id(step_id)
        step.status = StepStatus.DONE
        step.result_summary = summary
        if all(s.status in {StepStatus.DONE, StepStatus.SKIPPED} for s in self.steps):
            self.status = PlanStatus.COMPLETED
        return step

    def mark_failed(self, step_id: str, reason: str) -> PlannedStep:
        """Record a step failure and return the updated step."""
        step = self.step_by_id(step_id)
        step.status = StepStatus.FAILED
        step.result_summary = reason
        if not step.can_retry():
            self.status = PlanStatus.FAILED
        return step

    def progress(self) -> dict[str, Any]:
        """Return completion counts and ratio."""
        total = len(self.steps)
        counts: dict[str, int] = {status.value: 0 for status in StepStatus}
        for step in self.steps:
            counts[step.status.value] += 1
        completed = counts[StepStatus.DONE.value] + counts[StepStatus.SKIPPED.value]
        return {
            "total": total,
            "completed": completed,
            "ratio": (completed / total) if total else 1.0,
            "counts": counts,
            "revision": self.revision,
            "status": self.status.value,
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full plan."""
        return {
            "goal": self.goal,
            "revision": self.revision,
            "status": self.status.value,
            "created_at": self.created_at,
            "notes": list(self.notes),
            "steps": [s.to_dict() for s in self.steps],
        }


@dataclass(frozen=True, slots=True)
class DecompositionRule:
    """Regex-backed heuristic mapping a goal clause to an action hint."""

    name: str
    pattern: re.Pattern[str]
    action_hint: str
    extractor: Callable[[re.Match[str]], str | None] | None = None


_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:;|,?\s+\band\s+then\b|,?\s+\bthen\b|->)\s*", re.IGNORECASE)
_URL_RE = re.compile(r"(https?://[^\s,;'\"<>]+)")

DEFAULT_RULES: tuple[DecompositionRule, ...] = (
    DecompositionRule(
        name="navigate",
        pattern=re.compile(r"\b(?:go to|open|visit|navigate to|load)\s+(\S+)", re.IGNORECASE),
        action_hint="navigate",
        extractor=lambda m: m.group(1),
    ),
    DecompositionRule(
        name="search",
        pattern=re.compile(r"\b(?:search|look up|find|query)\s+(?:for\s+)?(.+)", re.IGNORECASE),
        action_hint="search",
        extractor=lambda m: m.group(1).strip(),
    ),
    DecompositionRule(
        name="click",
        pattern=re.compile(r"\b(?:click|select|press|open link)\s+(.+)", re.IGNORECASE),
        action_hint="click",
        extractor=lambda m: m.group(1).strip(),
    ),
    DecompositionRule(
        name="fill",
        pattern=re.compile(r"\b(?:enter|type|fill|input)\s+(.+)", re.IGNORECASE),
        action_hint="type",
        extractor=lambda m: m.group(1).strip(),
    ),
    DecompositionRule(
        name="extract",
        pattern=re.compile(r"\b(?:extract|scrape|collect|copy|export|save)\s+(.+)", re.IGNORECASE),
        action_hint="extract",
        extractor=lambda m: m.group(1).strip(),
    ),
    DecompositionRule(
        name="verify",
        pattern=re.compile(r"\b(?:verify|check|confirm|assert)\s+(.+)", re.IGNORECASE),
        action_hint="verify",
        extractor=lambda m: m.group(1).strip(),
    ),
)


class TaskPlanner:
    """Decomposes natural-language browser goals into validated execution plans."""

    def __init__(self, rules: tuple[DecompositionRule, ...] = DEFAULT_RULES) -> None:
        self.rules = rules

    def plan(self, goal: str, start_url: str | None = None) -> ExecutionPlan:
        """Build a sequential, dependency-linked plan for ``goal``."""
        cleaned = goal.strip()
        if not cleaned:
            raise ValueError("Goal must be a non-empty string")

        clauses = [c.strip(" .") for c in _CLAUSE_SPLIT_RE.split(cleaned) if c.strip(" .")]
        steps: list[PlannedStep] = []
        previous_id: str | None = None

        if start_url and not any(start_url in clause for clause in clauses):
            nav_id = "step_01"
            steps.append(
                PlannedStep(
                    step_id=nav_id,
                    description=f"Navigate to {start_url}",
                    action_hint="navigate",
                    target=start_url,
                )
            )
            previous_id = nav_id

        for clause in clauses:
            step_id = f"step_{len(steps) + 1:02d}"
            action_hint, target = self._classify_clause(clause)
            deps = [previous_id] if previous_id is not None else []
            steps.append(
                PlannedStep(
                    step_id=step_id,
                    description=clause,
                    action_hint=action_hint,
                    target=target,
                    depends_on=deps,
                )
            )
            previous_id = step_id

        plan = ExecutionPlan(goal=cleaned, steps=steps, status=PlanStatus.ACTIVE)
        self.validate(plan)
        return plan

    def _classify_clause(self, clause: str) -> tuple[str, str | None]:
        for rule in self.rules:
            match = rule.pattern.search(clause)
            if match is not None:
                target = rule.extractor(match) if rule.extractor else None
                return rule.action_hint, target
        url_match = _URL_RE.search(clause)
        if url_match is not None:
            return "navigate", url_match.group(1)
        return "generic", None

    def validate(self, plan: ExecutionPlan) -> list[str]:
        """Validate uniqueness, dependencies, and acyclicity; return topo order."""
        ids = [step.step_id for step in plan.steps]
        if len(ids) != len(set(ids)):
            raise PlanValidationError("Duplicate step_id detected in plan")

        id_set = set(ids)
        indegree: dict[str, int] = {step_id: 0 for step_id in ids}
        dependents: dict[str, list[str]] = {step_id: [] for step_id in ids}

        for step in plan.steps:
            for dep in step.depends_on:
                if dep not in id_set:
                    raise PlanValidationError(
                        f"Step {step.step_id} depends on unknown step {dep}"
                    )
                dependents[dep].append(step.step_id)
                indegree[step.step_id] += 1

        queue: deque[str] = deque(step_id for step_id, deg in indegree.items() if deg == 0)
        ordered: list[str] = []
        while queue:
            current = queue.popleft()
            ordered.append(current)
            for nxt in dependents[current]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)

        if len(ordered) != len(ids):
            raise PlanValidationError("Execution plan contains a dependency cycle")
        return ordered

    def replan_on_failure(
        self,
        plan: ExecutionPlan,
        failed_step_id: str,
        reason: str,
        fallback_description: str | None = None,
    ) -> ExecutionPlan:
        """Insert a recovery/retry step after a failed step and bump revision."""
        failed = plan.step_by_id(failed_step_id)
        recovery_id = f"{failed_step_id}_recovery_r{plan.revision}"
        description = fallback_description or f"Retry after failure: {failed.description}"
        recovery = PlannedStep(
            step_id=recovery_id,
            description=description,
            action_hint="recover",
            target=failed.target,
            depends_on=list(failed.depends_on),
            metadata={"replaces": failed_step_id, "failure_reason": reason},
        )
        failed.status = StepStatus.SKIPPED
        failed.result_summary = f"Replaced by {recovery_id}: {reason}"

        for step in plan.steps:
            if failed_step_id in step.depends_on:
                step.depends_on = [
                    recovery_id if dep == failed_step_id else dep for dep in step.depends_on
                ]

        insert_index = plan.steps.index(failed) + 1
        plan.steps.insert(insert_index, recovery)
        plan.revision += 1
        plan.status = PlanStatus.ACTIVE
        plan.notes.append(f"Replanned {failed_step_id} -> {recovery_id} ({reason})")
        self.validate(plan)
        return plan
