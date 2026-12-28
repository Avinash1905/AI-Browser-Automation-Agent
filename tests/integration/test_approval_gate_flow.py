from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

RISKY_ACTIONS = frozenset({"submit_payment", "delete_account", "send_email"})


@dataclass
class ApprovalTicket:
    ticket_id: str
    action: str
    expires_at: float
    status: str = "pending"


class ApprovalGate:
    def __init__(self, ttl_s: float = 60.0) -> None:
        self.ttl_s = ttl_s
        self._tickets: dict[str, ApprovalTicket] = {}

    def request(self, ticket_id: str, action: str, now: float) -> str:
        if action not in RISKY_ACTIONS:
            return "auto_approved"
        self._tickets[ticket_id] = ApprovalTicket(ticket_id, action, now + self.ttl_s)
        return "awaiting_approval"

    def resolve(self, ticket_id: str, decision: str, now: float) -> str:
        ticket = self._tickets[ticket_id]
        if ticket.status != "pending":
            raise RuntimeError("approval ticket already resolved")
        if now >= ticket.expires_at:
            ticket.status = "expired"
            return "expired"
        if decision not in {"approved", "denied"}:
            raise ValueError("invalid approval decision")
        ticket.status = decision
        return decision


def test_aiba_approvals_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.security.approvals")
    except ImportError:
        pytest.skip("aiba.security.approvals is not installed in this environment")
    assert mod is not None


def test_safe_action_is_auto_approved() -> None:
    gate = ApprovalGate()
    assert gate.request("t0", "scroll_page", now=0.0) == "auto_approved"


def test_risky_action_pauses_then_resumes_on_approval() -> None:
    gate = ApprovalGate(ttl_s=30.0)
    assert gate.request("t1", "submit_payment", now=10.0) == "awaiting_approval"
    assert gate.resolve("t1", "approved", now=25.0) == "approved"


def test_denied_and_expired_tickets_block_execution() -> None:
    gate = ApprovalGate(ttl_s=10.0)
    gate.request("t2", "delete_account", now=0.0)
    assert gate.resolve("t2", "denied", now=2.0) == "denied"
    gate.request("t3", "send_email", now=0.0)
    assert gate.resolve("t3", "approved", now=10.0) == "expired"


def test_double_resolution_raises_runtime_error() -> None:
    gate = ApprovalGate()
    gate.request("t4", "submit_payment", now=0.0)
    gate.resolve("t4", "approved", now=1.0)
    with pytest.raises(RuntimeError, match="already resolved"):
        gate.resolve("t4", "denied", now=2.0)
