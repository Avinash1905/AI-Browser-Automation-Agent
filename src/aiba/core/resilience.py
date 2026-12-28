"""Retry policies, backoff calculation, and circuit-breaker primitives."""

from __future__ import annotations

import functools
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, ParamSpec, TypeVar

from aiba.core.exceptions import CircuitOpenError, RetryExhaustedError, is_retryable_error

P = ParamSpec("P")
R = TypeVar("R")


class CircuitState(str, Enum):
    """States of a ``CircuitBreaker`` state machine."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Configuration for exponential backoff retries."""

    max_attempts: int = 3
    base_delay_seconds: float = 0.25
    max_delay_seconds: float = 10.0
    exponential_base: float = 2.0
    jitter_ratio: float = 0.2

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1.")
        if self.base_delay_seconds < 0.0:
            raise ValueError("base_delay_seconds cannot be negative.")
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("max_delay_seconds must be >= base_delay_seconds.")
        if not 0.0 <= self.jitter_ratio <= 1.0:
            raise ValueError("jitter_ratio must be between 0.0 and 1.0.")

    def compute_delay(self, attempt: int, *, rng: random.Random | None = None) -> float:
        """Compute wait time before retrying after failed ``attempt`` (1-indexed)."""
        if attempt < 1:
            raise ValueError("attempt must be >= 1.")
        raw = self.base_delay_seconds * (self.exponential_base ** (attempt - 1))
        capped = min(raw, self.max_delay_seconds)
        if self.jitter_ratio == 0.0 or capped == 0.0:
            return capped
        generator = rng if rng is not None else random
        jitter = capped * self.jitter_ratio * generator.uniform(-1.0, 1.0)
        return max(0.0, min(self.max_delay_seconds, capped + jitter))


def execute_with_retry(
    func: Callable[[], R],
    *,
    policy: RetryPolicy | None = None,
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
    sleep_fn: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, BaseException, float], None] | None = None,
) -> R:
    """Execute ``func`` according to ``policy``, raising ``RetryExhaustedError`` on failure."""
    cfg = policy or RetryPolicy()
    last_error: BaseException | None = None
    for attempt in range(1, cfg.max_attempts + 1):
        try:
            return func()
        except Exception as exc:
            last_error = exc
            if attempt >= cfg.max_attempts or not retry_if(exc):
                if attempt >= cfg.max_attempts:
                    raise RetryExhaustedError(
                        f"Operation failed after {attempt} attempts.",
                        attempts=attempt,
                        last_error=exc,
                    ) from exc
                raise
            delay = cfg.compute_delay(attempt)
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            if delay > 0.0:
                sleep_fn(delay)
    raise RetryExhaustedError(
        "Operation exhausted retries without executing.",
        attempts=cfg.max_attempts,
        last_error=last_error,
    )


def retry(
    *,
    policy: RetryPolicy | None = None,
    retry_if: Callable[[BaseException], bool] = is_retryable_error,
    sleep_fn: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, BaseException, float], None] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator wrapping a callable with ``execute_with_retry``."""

    def _decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def _wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            return execute_with_retry(
                lambda: func(*args, **kwargs),
                policy=policy,
                retry_if=retry_if,
                sleep_fn=sleep_fn,
                on_retry=on_retry,
            )

        return _wrapped

    return _decorator


@dataclass(frozen=True, slots=True)
class CircuitSnapshot:
    """Read-only diagnostic snapshot of a circuit breaker."""

    name: str
    state: CircuitState
    failure_count: int
    success_count: int
    total_rejected: int


class CircuitBreaker:
    """Thread-safe three-state circuit breaker protecting flaky operations."""

    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
        half_open_success_threshold: int = 2,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1.")
        if recovery_timeout_seconds < 0.0:
            raise ValueError("recovery_timeout_seconds cannot be negative.")
        if half_open_success_threshold < 1:
            raise ValueError("half_open_success_threshold must be >= 1.")
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.half_open_success_threshold = half_open_success_threshold
        self._clock = clock
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._opened_at: float | None = None
        self._total_rejected = 0

    def _refresh_state_locked(self) -> None:
        if self._state is CircuitState.OPEN and self._opened_at is not None:
            elapsed = self._clock() - self._opened_at
            if elapsed >= self.recovery_timeout_seconds:
                self._state = CircuitState.HALF_OPEN
                self._success_count = 0

    @property
    def state(self) -> CircuitState:
        with self._lock:
            self._refresh_state_locked()
            return self._state

    def allow_request(self) -> bool:
        """Return whether a call is currently permitted through the breaker."""
        with self._lock:
            self._refresh_state_locked()
            return self._state is not CircuitState.OPEN

    def record_success(self) -> None:
        with self._lock:
            self._refresh_state_locked()
            if self._state is CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.half_open_success_threshold:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._success_count = 0
                    self._opened_at = None
            elif self._state is CircuitState.CLOSED:
                self._failure_count = 0

    def record_failure(self) -> None:
        with self._lock:
            self._refresh_state_locked()
            self._failure_count += 1
            if self._state is CircuitState.HALF_OPEN or self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                self._success_count = 0

    def call(self, func: Callable[..., R], *args: Any, **kwargs: Any) -> R:
        """Invoke ``func`` guarded by this circuit breaker."""
        with self._lock:
            self._refresh_state_locked()
            if self._state is CircuitState.OPEN:
                self._total_rejected += 1
                raise CircuitOpenError(
                    f"Circuit breaker {self.name!r} is open.",
                    context={"circuit": self.name, "failure_count": self._failure_count},
                )
        try:
            result = func(*args, **kwargs)
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result

    def reset(self) -> None:
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._success_count = 0
            self._opened_at = None

    def snapshot(self) -> CircuitSnapshot:
        with self._lock:
            self._refresh_state_locked()
            return CircuitSnapshot(
                name=self.name,
                state=self._state,
                failure_count=self._failure_count,
                success_count=self._success_count,
                total_rejected=self._total_rejected,
            )
