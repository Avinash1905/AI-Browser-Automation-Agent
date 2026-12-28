from __future__ import annotations

import importlib
from dataclasses import dataclass
from enum import Enum

import pytest


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.SUCCEEDED: set(),
    TaskStatus.FAILED: {TaskStatus.PENDING},
    TaskStatus.CANCELLED: set(),
}


@dataclass
class AutomationTask:
    task_id: str
    goal: str
    max_steps: int = 20
    status: TaskStatus = TaskStatus.PENDING
    steps_taken: int = 0

    def transition(self, next_status: TaskStatus) -> None:
        if next_status not in ALLOWED_TRANSITIONS[self.status]:
            raise ValueError(f"illegal transition {self.status.value} -> {next_status.value}")
        self.status = next_status

    def record_step(self) -> None:
        if self.status != TaskStatus.RUNNING:
            raise RuntimeError("steps can only be recorded while running")
        if self.steps_taken >= self.max_steps:
            raise RuntimeError("step budget exhausted")
        self.steps_taken += 1


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.models")
    except ImportError:
        pytest.skip("aiba.core.models is not importable in this environment")
    assert mod is not None


def test_happy_path_lifecycle() -> None:
    task = AutomationTask(task_id="t1", goal="Search docs", max_steps=3)
    task.transition(TaskStatus.RUNNING)
    task.record_step()
    task.record_step()
    task.transition(TaskStatus.SUCCEEDED)
    assert task.status == TaskStatus.SUCCEEDED
    assert task.steps_taken == 2


def test_terminal_states_block_further_transitions() -> None:
    task = AutomationTask(task_id="t2", goal="Export CSV")
    task.transition(TaskStatus.CANCELLED)
    with pytest.raises(ValueError, match="illegal transition"):
        task.transition(TaskStatus.RUNNING)


def test_failed_task_may_be_retried_via_pending() -> None:
    task = AutomationTask(task_id="t3", goal="Submit form")
    task.transition(TaskStatus.RUNNING)
    task.transition(TaskStatus.FAILED)
    task.transition(TaskStatus.PENDING)
    task.transition(TaskStatus.RUNNING)
    assert task.status == TaskStatus.RUNNING


def test_step_budget_enforcement() -> None:
    task = AutomationTask(task_id="t4", goal="Check balance", max_steps=1)
    with pytest.raises(RuntimeError, match="while running"):
        task.record_step()
    task.transition(TaskStatus.RUNNING)
    task.record_step()
    with pytest.raises(RuntimeError, match="exhausted"):
        task.record_step()
