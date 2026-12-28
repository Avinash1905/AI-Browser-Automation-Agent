"""Tests for agent planning, step traces, and high-risk action guardrails."""

from __future__ import annotations

import importlib
import importlib.util

import pytest

from aiba.api.app import InMemoryStore
from aiba.api.routes_sessions import SessionTaskService


def test_high_risk_goal_triggers_approval_guardrail(memory_store: InMemoryStore) -> None:
    service = SessionTaskService(memory_store)
    task = service.create_task(
        {
            "goal": "Complete purchase on checkout page",
            "start_url": "https://shop.example.com/checkout",
            "planned_actions": [{"action_type": "click", "target": "#pay-now"}],
        }
    )
    assert task["status"] == "awaiting_approval"
    assert task["requires_approval"] is True

    approvals = service.list_approvals(status="pending")
    assert len(approvals) == 1
    approval_id = approvals[0]["approval_id"]

    decided = service.decide_approval(
        approval_id,
        {"decision": "approved", "reviewer": "sec-ops", "comment": "Verified order total"},
    )
    assert decided["status"] == "approved"
    assert service.get_task(task["task_id"])["status"] == "running"


def test_rejected_approval_cancels_task(memory_store: InMemoryStore) -> None:
    service = SessionTaskService(memory_store)
    task = service.create_task({"goal": "Delete production workspace"})
    approval = service.list_approvals(status="pending")[0]
    service.decide_approval(approval["approval_id"], {"decision": "rejected"})
    assert service.get_task(task["task_id"])["status"] == "cancelled"

    with pytest.raises(ValueError, match="already decided"):
        service.decide_approval(approval["approval_id"], {"decision": "approved"})


def test_safe_task_records_trace_and_can_cancel(memory_store: InMemoryStore) -> None:
    service = SessionTaskService(memory_store)
    task = service.create_task(
        {
            "goal": "Read public documentation index",
            "start_url": "https://docs.example.com",
            "planned_actions": [{"action_type": "extract", "target": "main"}],
        }
    )
    assert task["status"] == "running"
    trace = service.get_trace(task["task_id"])
    assert len(trace) == 2
    assert trace[0]["action_type"] == "navigate"
    cancelled = service.cancel_task(task["task_id"])
    assert cancelled["status"] == "cancelled"


def test_agent_package_importable_when_present() -> None:
    spec = importlib.util.find_spec("aiba.agent")
    if spec is None:
        return
    module = importlib.import_module("aiba.agent")
    assert module is not None
