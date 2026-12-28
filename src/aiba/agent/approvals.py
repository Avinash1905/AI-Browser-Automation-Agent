"""Human-in-the-loop approval gate for sensitive browser automation actions."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol


class ApprovalStatus(str, Enum):
    """Lifecycle status of an approval request."""

    PENDING = "pending"
    AUTO_APPROVED = "auto_approved"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class ApprovalPolicy:
    """Rules determining which actions require explicit human confirmation."""

    auto_approve_risks: frozenset[str] = field(
        default_factory=lambda: frozenset({"read_only", "interactive"})
    )
    always_require_actions: frozenset[str] = field(
        default_factory=lambda: frozenset({"submit_form", "purchase", "delete", "send_message"})
    )
    sensitive_keywords: tuple[str, ...] = (
        "password",
        "credit card",
        "delete",
        "checkout",
        "transfer",
        "confirm payment",
    )
    timeout_seconds: float = 300.0
    fail_closed: bool = True


@dataclass(slots=True)
class ApprovalRequest:
    """Tracked request awaiting or holding a human approval decision."""

    request_id: str
    action: str
    arguments: dict[str, Any]
    risk: str
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    reviewer: str | None = None
    note: str = ""
    created_at: float = field(default_factory=time.time)
    resolved_at: float | None = None

    @property
    def is_approved(self) -> bool:
        """Return whether this request allows execution."""
        return self.status in {ApprovalStatus.APPROVED, ApprovalStatus.AUTO_APPROVED}

    def is_expired(self, timeout_seconds: float, now: float | None = None) -> bool:
        """Return whether a pending request has passed its timeout."""
        if self.status != ApprovalStatus.PENDING:
            return False
        current = time.time() if now is None else now
        return (current - self.created_at) >= timeout_seconds

    def to_dict(self) -> dict[str, Any]:
        """Serialize request state for UI or audit storage."""
        return {
            "request_id": self.request_id,
            "action": self.action,
            "arguments": dict(self.arguments),
            "risk": self.risk,
            "reason": self.reason,
            "status": self.status.value,
            "reviewer": self.reviewer,
            "note": self.note,
            "created_at": self.created_at,
            "resolved_at": self.resolved_at,
        }


class ApprovalCallback(Protocol):
    """Optional synchronous callback invoked to resolve pending approvals."""

    def decide(self, request: ApprovalRequest) -> tuple[bool, str, str]:
        """Return ``(approved, reviewer, note)`` for ``request``."""


class ApprovalGate:
    """Coordinates policy-based approval checks and human review state."""

    def __init__(
        self,
        policy: ApprovalPolicy | None = None,
        callback: ApprovalCallback | None = None,
    ) -> None:
        self.policy = policy or ApprovalPolicy()
        self.callback = callback
        self._requests: dict[str, ApprovalRequest] = {}

    def requires_approval(
        self, action: str, arguments: dict[str, Any], risk: str
    ) -> str | None:
        """Return a reason string if approval is required, otherwise ``None``."""
        action_lower = action.strip().lower()
        if action_lower in {a.lower() for a in self.policy.always_require_actions}:
            return f"Action {action!r} always requires approval"

        haystack = f"{action_lower} {json.dumps(arguments, default=str).lower()}"
        for keyword in self.policy.sensitive_keywords:
            if keyword.lower() in haystack:
                return f"Sensitive keyword matched: {keyword!r}"

        if risk.lower() not in {r.lower() for r in self.policy.auto_approve_risks}:
            return f"Risk level {risk!r} is not auto-approved"
        return None

    def request(
        self,
        action: str,
        arguments: dict[str, Any] | None = None,
        *,
        risk: str = "interactive",
    ) -> ApprovalRequest:
        """Evaluate ``action`` and either auto-approve or seek confirmation."""
        args = dict(arguments or {})
        reason = self.requires_approval(action, args, risk)
        req_id = uuid.uuid4().hex[:12]

        if reason is None:
            approved = ApprovalRequest(
                request_id=req_id,
                action=action,
                arguments=args,
                risk=risk,
                reason="Auto-approved by policy",
                status=ApprovalStatus.AUTO_APPROVED,
                reviewer="policy",
                resolved_at=time.time(),
            )
            self._requests[req_id] = approved
            return approved

        pending = ApprovalRequest(
            request_id=req_id,
            action=action,
            arguments=args,
            risk=risk,
            reason=reason,
            status=ApprovalStatus.PENDING,
        )
        self._requests[req_id] = pending

        if self.callback is not None:
            try:
                ok, reviewer, note = self.callback.decide(pending)
                self.resolve(req_id, approved=ok, reviewer=reviewer, note=note)
            except Exception as exc:
                if self.policy.fail_closed:
                    self.resolve(
                        req_id,
                        approved=False,
                        reviewer="system",
                        note=f"Callback error (fail-closed): {exc}",
                    )
        return self._requests[req_id]

    def resolve(
        self,
        request_id: str,
        *,
        approved: bool,
        reviewer: str = "human",
        note: str = "",
    ) -> ApprovalRequest:
        """Approve or deny a pending request."""
        req = self._requests[request_id]
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval {request_id} is already {req.status.value}")
        req.status = ApprovalStatus.APPROVED if approved else ApprovalStatus.DENIED
        req.reviewer = reviewer
        req.note = note
        req.resolved_at = time.time()
        return req

    def expire_stale(self, now: float | None = None) -> list[ApprovalRequest]:
        """Transition timed-out pending requests to ``EXPIRED``."""
        current = time.time() if now is None else now
        expired: list[ApprovalRequest] = []
        for req in self._requests.values():
            if req.is_expired(self.policy.timeout_seconds, current):
                req.status = ApprovalStatus.EXPIRED
                req.reviewer = "timeout"
                req.note = f"Expired after {self.policy.timeout_seconds}s"
                req.resolved_at = current
                expired.append(req)
        return expired

    def pending(self) -> list[ApprovalRequest]:
        """Return all currently pending approval requests."""
        return [r for r in self._requests.values() if r.status == ApprovalStatus.PENDING]

    def history(self) -> tuple[ApprovalRequest, ...]:
        """Return all recorded approval requests."""
        return tuple(self._requests.values())
