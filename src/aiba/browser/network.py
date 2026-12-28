"""Network request interceptor, mock responder, and traffic logger."""

from __future__ import annotations

import enum
import fnmatch
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any


class InterceptAction(str, enum.Enum):
    """Decision returned by the network interceptor for an outgoing request."""

    ALLOW = "allow"
    BLOCK = "block"
    MOCK = "mock"
    MODIFY = "modify"


@dataclass(slots=True)
class NetworkRequest:
    """Normalized representation of an outbound browser request."""

    request_id: str
    url: str
    method: str = "GET"
    resource_type: str = "document"
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    timestamp: float = field(default_factory=time.time)


@dataclass(slots=True)
class NetworkResponse:
    """Normalized representation of an inbound or mocked browser response."""

    request_id: str
    url: str
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    latency_ms: float = 0.0
    from_mock: bool = False
    timestamp: float = field(default_factory=time.time)


@dataclass(slots=True)
class InterceptRule:
    """Pattern-matching rule evaluated in priority order against requests."""

    name: str
    url_pattern: str
    action: InterceptAction
    methods: frozenset[str] | None = None
    resource_types: frozenset[str] | None = None
    priority: int = 100
    extra_headers: dict[str, str] = field(default_factory=dict)
    mock_status: int = 200
    mock_headers: dict[str, str] = field(default_factory=dict)
    mock_body: str = ""
    enabled: bool = True

    def matches(self, request: NetworkRequest) -> bool:
        if not self.enabled:
            return False
        if self.methods is not None and request.method.upper() not in self.methods:
            return False
        if self.resource_types is not None and request.resource_type.lower() not in self.resource_types:
            return False
        return fnmatch.fnmatch(request.url, self.url_pattern)


@dataclass(slots=True)
class InterceptDecision:
    """Outcome of evaluating interceptor rules against a request."""

    action: InterceptAction
    rule_name: str | None = None
    modified_headers: dict[str, str] | None = None
    mock_response: NetworkResponse | None = None


@dataclass(slots=True)
class TrafficEntry:
    """Paired request/response log record."""

    request: NetworkRequest
    decision: InterceptDecision
    response: NetworkResponse | None = None


class NetworkLogger:
    """Bounded in-memory traffic log with filtering and summary analytics."""

    def __init__(self, max_entries: int = 500) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive.")
        self._entries: deque[TrafficEntry] = deque(maxlen=max_entries)
        self._by_id: dict[str, TrafficEntry] = {}

    def record_request(self, request: NetworkRequest, decision: InterceptDecision) -> TrafficEntry:
        entry = TrafficEntry(request=request, decision=decision, response=decision.mock_response)
        if len(self._entries) == self._entries.maxlen:
            dropped = self._entries[0]
            self._by_id.pop(dropped.request.request_id, None)
        self._entries.append(entry)
        self._by_id[request.request_id] = entry
        return entry

    def record_response(self, response: NetworkResponse) -> None:
        entry = self._by_id.get(response.request_id)
        if entry is not None:
            entry.response = response

    def entries(self, *, url_contains: str | None = None, status_min: int | None = None) -> list[TrafficEntry]:
        result = list(self._entries)
        if url_contains is not None:
            result = [e for e in result if url_contains in e.request.url]
        if status_min is not None:
            result = [e for e in result if e.response is not None and e.response.status >= status_min]
        return result

    def clear(self) -> None:
        self._entries.clear()
        self._by_id.clear()

    def summary(self) -> dict[str, Any]:
        total = len(self._entries)
        blocked = sum(1 for e in self._entries if e.decision.action == InterceptAction.BLOCK)
        mocked = sum(1 for e in self._entries if e.decision.action == InterceptAction.MOCK)
        errors = sum(1 for e in self._entries if e.response is not None and e.response.status >= 400)
        latencies = [e.response.latency_ms for e in self._entries if e.response is not None]
        avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
        return {
            "total_requests": total,
            "blocked": blocked,
            "mocked": mocked,
            "http_errors": errors,
            "avg_latency_ms": avg_latency,
        }


class NetworkInterceptor:
    """Applies prioritized interception rules and logs evaluated traffic."""

    def __init__(self, *, logger: NetworkLogger | None = None) -> None:
        self._rules: list[InterceptRule] = []
        self.logger = logger or NetworkLogger()

    def add_rule(self, rule: InterceptRule) -> None:
        self._rules.append(rule)
        self._rules.sort(key=lambda r: (r.priority, r.name))

    def remove_rule(self, name: str) -> bool:
        before = len(self._rules)
        self._rules = [r for r in self._rules if r.name != name]
        return len(self._rules) != before

    def block(self, url_pattern: str, *, name: str | None = None, resource_types: frozenset[str] | None = None) -> InterceptRule:
        rule = InterceptRule(
            name=name or f"block:{url_pattern}",
            url_pattern=url_pattern,
            action=InterceptAction.BLOCK,
            resource_types=resource_types,
            priority=10,
        )
        self.add_rule(rule)
        return rule

    def mock(
        self,
        url_pattern: str,
        *,
        body: str = "",
        status: int = 200,
        headers: dict[str, str] | None = None,
        name: str | None = None,
    ) -> InterceptRule:
        rule = InterceptRule(
            name=name or f"mock:{url_pattern}",
            url_pattern=url_pattern,
            action=InterceptAction.MOCK,
            mock_status=status,
            mock_headers=dict(headers or {}),
            mock_body=body,
            priority=20,
        )
        self.add_rule(rule)
        return rule

    def inject_headers(self, url_pattern: str, headers: dict[str, str], *, name: str | None = None) -> InterceptRule:
        rule = InterceptRule(
            name=name or f"headers:{url_pattern}",
            url_pattern=url_pattern,
            action=InterceptAction.MODIFY,
            extra_headers=dict(headers),
            priority=50,
        )
        self.add_rule(rule)
        return rule

    def evaluate(self, request: NetworkRequest) -> InterceptDecision:
        merged_headers: dict[str, str] = {}
        matched_modify_names: list[str] = []

        for rule in self._rules:
            if not rule.matches(request):
                continue
            if rule.action == InterceptAction.BLOCK:
                decision = InterceptDecision(action=InterceptAction.BLOCK, rule_name=rule.name)
                self.logger.record_request(request, decision)
                return decision
            if rule.action == InterceptAction.MOCK:
                mock_resp = NetworkResponse(
                    request_id=request.request_id,
                    url=request.url,
                    status=rule.mock_status,
                    headers=dict(rule.mock_headers),
                    body=rule.mock_body,
                    from_mock=True,
                )
                decision = InterceptDecision(
                    action=InterceptAction.MOCK,
                    rule_name=rule.name,
                    mock_response=mock_resp,
                )
                self.logger.record_request(request, decision)
                return decision
            if rule.action == InterceptAction.MODIFY:
                merged_headers.update(rule.extra_headers)
                matched_modify_names.append(rule.name)

        if matched_modify_names:
            updated = dict(request.headers)
            updated.update(merged_headers)
            decision = InterceptDecision(
                action=InterceptAction.MODIFY,
                rule_name=",".join(matched_modify_names),
                modified_headers=updated,
            )
        else:
            decision = InterceptDecision(action=InterceptAction.ALLOW)
        self.logger.record_request(request, decision)
        return decision

    @property
    def rules(self) -> list[InterceptRule]:
        return list(self._rules)
