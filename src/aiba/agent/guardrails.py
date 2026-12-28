"""Domain allowlists, scheme checks, rate limits, and action guardrails."""

from __future__ import annotations

import ipaddress
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from urllib.parse import urlparse


class DecisionKind(str, Enum):
    """Outcome of evaluating an action or URL against guardrails."""

    ALLOW = "allow"
    DENY = "deny"


class GuardrailViolation(PermissionError):
    """Raised when an enforced action violates active guardrails."""

    def __init__(self, decision: PolicyDecision) -> None:
        self.decision = decision
        super().__init__(f"Guardrail denied [{decision.rule}]: {decision.reason}")


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Result of a single guardrail evaluation."""

    kind: DecisionKind
    rule: str
    reason: str
    target: str = ""
    timestamp: float = field(default_factory=time.time)

    @property
    def allowed(self) -> bool:
        """Return whether the evaluated action is permitted."""
        return self.kind == DecisionKind.ALLOW


@dataclass(frozen=True, slots=True)
class GuardrailPolicy:
    """Declarative safety policy for a browser agent session."""

    allowed_domains: frozenset[str] = field(default_factory=frozenset)
    denied_domains: frozenset[str] = field(default_factory=frozenset)
    allowed_schemes: frozenset[str] = field(default_factory=lambda: frozenset({"http", "https"}))
    blocked_actions: frozenset[str] = field(default_factory=frozenset)
    block_private_ips: bool = True
    require_https: bool = False
    max_actions_per_minute: int = 60
    max_input_length: int = 4000


class DomainMatcher:
    """Matches hostnames against exact or wildcard domain patterns (e.g. ``*.example.com``)."""

    @staticmethod
    def normalize_host(host: str) -> str:
        """Lowercase host and strip trailing dot or surrounding brackets."""
        return host.strip().lower().strip("[]").rstrip(".")

    @classmethod
    def matches(cls, host: str, patterns: frozenset[str]) -> str | None:
        """Return the matching pattern if ``host`` matches any pattern, else ``None``."""
        normalized = cls.normalize_host(host)
        for raw in patterns:
            pattern = cls.normalize_host(raw)
            if not pattern:
                continue
            if pattern.startswith("*."):
                suffix = pattern[2:]
                if normalized == suffix or normalized.endswith(f".{suffix}"):
                    return raw
            elif normalized == pattern:
                return raw
        return None

    @classmethod
    def is_private_or_local(cls, host: str) -> bool:
        """Return True for localhost aliases and private/loopback/link-local IPs."""
        normalized = cls.normalize_host(host)
        if normalized in {"localhost", "ip6-localhost"} or normalized.endswith(".localhost"):
            return True
        try:
            ip = ipaddress.ip_address(normalized)
        except ValueError:
            return False
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )


class ActionGuardrails:
    """Enforces URL, action, input-size, and rate-limit policies with auditing."""

    def __init__(self, policy: GuardrailPolicy | None = None) -> None:
        self.policy = policy or GuardrailPolicy()
        self._action_timestamps: deque[float] = deque()
        self._audit: list[PolicyDecision] = []

    def _record(self, decision: PolicyDecision) -> PolicyDecision:
        self._audit.append(decision)
        return decision

    def check_url(self, url: str) -> PolicyDecision:
        """Evaluate whether navigating to ``url`` satisfies policy."""
        parsed = urlparse(url.strip())
        scheme = parsed.scheme.lower()
        host = DomainMatcher.normalize_host(parsed.hostname or "")

        if not scheme or not host:
            return self._record(
                PolicyDecision(DecisionKind.DENY, "url_format", "URL must include scheme and host", url)
            )
        if self.policy.require_https and scheme != "https":
            return self._record(
                PolicyDecision(DecisionKind.DENY, "require_https", f"Scheme {scheme!r} rejected", url)
            )
        if scheme not in self.policy.allowed_schemes:
            return self._record(
                PolicyDecision(DecisionKind.DENY, "allowed_schemes", f"Scheme {scheme!r} not allowed", url)
            )
        if self.policy.block_private_ips and DomainMatcher.is_private_or_local(host):
            return self._record(
                PolicyDecision(DecisionKind.DENY, "private_ip", f"Private/local host blocked: {host}", url)
            )

        denied = DomainMatcher.matches(host, self.policy.denied_domains)
        if denied is not None:
            return self._record(
                PolicyDecision(DecisionKind.DENY, "denied_domain", f"Matched deny pattern {denied}", url)
            )

        if self.policy.allowed_domains:
            allowed = DomainMatcher.matches(host, self.policy.allowed_domains)
            if allowed is None:
                return self._record(
                    PolicyDecision(
                        DecisionKind.DENY,
                        "allowlist_miss",
                        f"Host {host!r} is not in allowlist",
                        url,
                    )
                )

        return self._record(
            PolicyDecision(DecisionKind.ALLOW, "url_ok", "URL permitted by policy", url)
        )

    def check_action(
        self,
        action: str,
        arguments: dict[str, Any] | None = None,
        *,
        now: float | None = None,
    ) -> PolicyDecision:
        """Validate an action invocation against blocklist, URL, size, and rate rules."""
        args = arguments or {}
        action_key = action.strip().lower()
        if action_key in {a.lower() for a in self.policy.blocked_actions}:
            return self._record(
                PolicyDecision(
                    DecisionKind.DENY, "blocked_action", f"Action {action!r} is blocked", action
                )
            )

        for key in ("url", "href", "target_url"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                url_decision = self.check_url(value)
                if not url_decision.allowed:
                    return url_decision

        for key, value in args.items():
            if isinstance(value, str) and len(value) > self.policy.max_input_length:
                return self._record(
                    PolicyDecision(
                        DecisionKind.DENY,
                        "input_length",
                        f"Argument {key!r} exceeds max length {self.policy.max_input_length}",
                        action,
                    )
                )

        current = time.monotonic() if now is None else now
        cutoff = current - 60.0
        while self._action_timestamps and self._action_timestamps[0] <= cutoff:
            self._action_timestamps.popleft()
        if len(self._action_timestamps) >= self.policy.max_actions_per_minute:
            return self._record(
                PolicyDecision(
                    DecisionKind.DENY,
                    "rate_limit",
                    f"Rate limit exceeded ({self.policy.max_actions_per_minute}/min)",
                    action,
                )
            )

        self._action_timestamps.append(current)
        return self._record(
            PolicyDecision(DecisionKind.ALLOW, "action_ok", "Action permitted by policy", action)
        )

    def enforce_action(
        self, action: str, arguments: dict[str, Any] | None = None, *, now: float | None = None
    ) -> None:
        """Check an action and raise :class:`GuardrailViolation` if denied."""
        decision = self.check_action(action, arguments, now=now)
        if not decision.allowed:
            raise GuardrailViolation(decision)

    @property
    def audit_log(self) -> tuple[PolicyDecision, ...]:
        """Return immutable history of guardrail decisions."""
        return tuple(self._audit)

    def denied_count(self) -> int:
        """Return total number of denied evaluations."""
        return sum(1 for item in self._audit if not item.allowed)
