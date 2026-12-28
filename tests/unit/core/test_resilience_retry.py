from __future__ import annotations

import importlib
from typing import Callable, TypeVar

import pytest

T = TypeVar("T")


def retry_call(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    retry_on: tuple[type[BaseException], ...] = (TimeoutError, ConnectionError),
    on_retry: Callable[[int, BaseException], None] | None = None,
) -> T:
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except retry_on as exc:
            last_exc = exc
            if attempt == max_attempts:
                break
            if on_retry is not None:
                on_retry(attempt, exc)
    assert last_exc is not None
    raise last_exc


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.resilience")
    except ImportError:
        pytest.skip("aiba.core.resilience is not importable in this environment")
    assert mod is not None


def test_succeeds_after_transient_failures() -> None:
    attempts = 0
    hooks: list[int] = []

    def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TimeoutError(f"attempt {attempts}")
        return "ok"

    result = retry_call(flaky, max_attempts=3, on_retry=lambda n, _: hooks.append(n))
    assert result == "ok"
    assert attempts == 3
    assert hooks == [1, 2]


def test_non_retryable_exception_propagates_immediately() -> None:
    calls = 0

    def bad() -> None:
        nonlocal calls
        calls += 1
        raise ValueError("invalid selector")

    with pytest.raises(ValueError, match="invalid selector"):
        retry_call(bad, max_attempts=4)
    assert calls == 1


def test_exhausting_attempts_reraises_last_error() -> None:
    count = 0

    def always_timeout() -> None:
        nonlocal count
        count += 1
        raise TimeoutError(f"fail-{count}")

    with pytest.raises(TimeoutError, match="fail-2"):
        retry_call(always_timeout, max_attempts=2)
    assert count == 2


def test_invalid_max_attempts_rejected() -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        retry_call(lambda: 1, max_attempts=0)
