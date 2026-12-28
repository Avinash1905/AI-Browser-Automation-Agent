"""Action replay sanitizer, retry policy, and deterministic replay runner."""

from __future__ import annotations

import asyncio
import copy
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionRegistry,
    ActionResult,
    ActionSpec,
    ActionStatus,
)

REDACTED = "***REDACTED***"

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|api[_-]?key|authorization|cookie|credit[_-]?card|cvv|ssn)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:token|key|api_key|secret|password|access_token)=)([^&#]+)",
    re.IGNORECASE,
)

NON_IDEMPOTENT_KINDS = frozenset({ActionKind.CLICK, ActionKind.UPLOAD, ActionKind.FILL_FORM})


class ActionReplaySanitizer:
    """Redacts secrets and strips transient fields from recorded action specs."""

    def __init__(self, *, extra_sensitive_keys: frozenset[str] | None = None) -> None:
        self.extra_sensitive_keys = frozenset(k.lower() for k in (extra_sensitive_keys or frozenset()))

    def _is_sensitive_key(self, key: str) -> bool:
        return key.lower() in self.extra_sensitive_keys or _SENSITIVE_KEY_RE.search(key) is not None

    def _sanitize_string(self, value: str) -> str:
        value = _BEARER_RE.sub(r"\1" + REDACTED, value)
        value = _QUERY_SECRET_RE.sub(r"\1" + REDACTED, value)
        return value

    def sanitize_value(self, key: str, value: Any) -> Any:
        if self._is_sensitive_key(key):
            return REDACTED
        if isinstance(value, str):
            return self._sanitize_string(value)
        if isinstance(value, dict):
            return {str(k): self.sanitize_value(str(k), v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.sanitize_value(key, item) for item in value]
        return copy.deepcopy(value)

    def sanitize_spec(self, spec: ActionSpec) -> ActionSpec:
        if spec.sensitive:
            safe_params: dict[str, Any] = {k: REDACTED for k in spec.params}
        else:
            safe_params = {str(k): self.sanitize_value(str(k), v) for k, v in spec.params.items()}
        return ActionSpec(
            kind=spec.kind,
            params=safe_params,
            selector=spec.selector,
            timeout_ms=spec.timeout_ms,
            description=self._sanitize_string(spec.description),
            action_id=spec.action_id,
            sensitive=spec.sensitive,
        )

    def sanitize_trace(self, specs: list[ActionSpec]) -> list[dict[str, Any]]:
        return [
            {
                "action_id": safe.action_id,
                "kind": safe.kind.value,
                "selector": safe.selector,
                "params": safe.params,
                "timeout_ms": safe.timeout_ms,
                "description": safe.description,
                "sensitive": safe.sensitive,
            }
            for safe in (self.sanitize_spec(s) for s in specs)
        ]


@dataclass(slots=True)
class RetryPolicy:
    """Exponential-backoff retry policy for transient action failures."""

    max_attempts: int = 3
    base_delay_ms: int = 150
    max_delay_ms: int = 3_000
    backoff_factor: float = 2.0
    jitter_ratio: float = 0.2
    retry_non_idempotent: bool = False
    retryable_codes: frozenset[str] = field(
        default_factory=lambda: frozenset({"TIMEOUT", "ELEMENT_NOT_FOUND", "NAVIGATION_ERROR"})
    )

    def validate(self) -> None:
        if self.max_attempts <= 0:
            raise ValueError("max_attempts must be positive.")
        if self.base_delay_ms < 0 or self.max_delay_ms < self.base_delay_ms:
            raise ValueError("Invalid retry delay bounds.")
        if self.backoff_factor < 1.0:
            raise ValueError("backoff_factor must be >= 1.0.")
        if not (0.0 <= self.jitter_ratio <= 1.0):
            raise ValueError("jitter_ratio must be between 0.0 and 1.0.")

    def should_retry(self, spec: ActionSpec, result: ActionResult, attempt: int) -> bool:
        if result.ok or result.status == ActionStatus.SKIPPED:
            return False
        if attempt >= self.max_attempts:
            return False
        if spec.kind in NON_IDEMPOTENT_KINDS and not self.retry_non_idempotent:
            return False
        if result.status == ActionStatus.TIMEOUT:
            return True
        return result.error_code is not None and result.error_code in self.retryable_codes

    def compute_delay_seconds(self, attempt: int, *, rng: Callable[[], float] = random.random) -> float:
        raw_ms = min(self.max_delay_ms, self.base_delay_ms * (self.backoff_factor ** max(0, attempt - 1)))
        if self.jitter_ratio > 0:
            jitter = raw_ms * self.jitter_ratio * ((rng() * 2.0) - 1.0)
            raw_ms = max(0.0, raw_ms + jitter)
        return raw_ms / 1000.0


@dataclass(slots=True)
class ReplayReport:
    """Consolidated report from executing an action sequence."""

    results: list[ActionResult] = field(default_factory=list)
    attempts_by_action: dict[str, int] = field(default_factory=dict)
    aborted_at: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.aborted_at is None and all(r.ok or r.status == ActionStatus.SKIPPED for r in self.results)

    def to_dict(self) -> dict[str, Any]:
        return {
            "succeeded": self.succeeded,
            "executed": len(self.results),
            "aborted_at": self.aborted_at,
            "attempts_by_action": dict(self.attempts_by_action),
            "results": [r.to_dict() for r in self.results],
        }


class ReplayRunner:
    """Executes sequences of actions with retry policy and secret sanitization."""

    def __init__(
        self,
        registry: ActionRegistry,
        *,
        policy: RetryPolicy | None = None,
        sanitizer: ActionReplaySanitizer | None = None,
        sleep_fn: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.registry = registry
        self.policy = policy or RetryPolicy()
        self.policy.validate()
        self.sanitizer = sanitizer or ActionReplaySanitizer()
        self._sleep = sleep_fn

    async def run_one(self, spec: ActionSpec, ctx: ActionContext) -> tuple[ActionResult, int]:
        attempt = 0
        while True:
            attempt += 1
            result = await self.registry.dispatch(spec, ctx)
            if not self.policy.should_retry(spec, result, attempt):
                return result, attempt
            delay = self.policy.compute_delay_seconds(attempt)
            if delay > 0:
                await self._sleep(delay)

    async def run_sequence(
        self,
        specs: list[ActionSpec],
        ctx: ActionContext,
        *,
        stop_on_failure: bool = True,
    ) -> ReplayReport:
        report = ReplayReport()
        for spec in specs:
            result, attempts = await self.run_one(spec, ctx)
            report.results.append(result)
            report.attempts_by_action[spec.action_id] = attempts
            if not result.ok and result.status != ActionStatus.SKIPPED and stop_on_failure:
                report.aborted_at = spec.action_id
                break
        return report

    def export_sanitized(self, specs: list[ActionSpec]) -> list[dict[str, Any]]:
        return self.sanitizer.sanitize_trace(specs)
