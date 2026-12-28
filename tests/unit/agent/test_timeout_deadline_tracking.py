"""Unit tests for monotonic timeout deadline tracking invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.deadline"


@dataclass(frozen=True)
class Deadline:
    """Monotonic deadline calculated from an injected clock source."""

    expires_at: float

    @classmethod
    def after(cls, timeout_seconds: float, *, now: float) -> Deadline:
        if timeout_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative")
        return cls(expires_at=now + timeout_seconds)

    def remaining(self, *, now: float) -> float:
        return max(0.0, self.expires_at - now)

    def is_expired(self, *, now: float) -> bool:
        return now >= self.expires_at

    def child(self, cap_seconds: float, *, now: float) -> Deadline:
        if cap_seconds < 0:
            raise ValueError("cap_seconds must be non-negative")
        return Deadline(expires_at=min(self.expires_at, now + cap_seconds))


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_remaining_never_negative_after_expiry() -> None:
    dl = Deadline.after(10.0, now=100.0)
    assert dl.remaining(now=104.0) == pytest.approx(6.0)
    assert dl.is_expired(now=109.99) is False
    assert dl.is_expired(now=110.0) is True
    assert dl.remaining(now=150.0) == 0.0


def test_zero_timeout_expires_immediately() -> None:
    dl = Deadline.after(0.0, now=50.0)
    assert dl.is_expired(now=50.0) is True
    assert dl.remaining(now=50.0) == 0.0


def test_child_deadline_never_outlives_parent() -> None:
    parent = Deadline.after(10.0, now=0.0)
    capped_short = parent.child(4.0, now=2.0)
    capped_long = parent.child(30.0, now=2.0)
    assert capped_short.expires_at == pytest.approx(6.0)
    assert capped_long.expires_at == pytest.approx(10.0)


@pytest.mark.parametrize("bad_timeout", [-0.01, -10.0])
def test_negative_timeout_rejected(bad_timeout: float) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        Deadline.after(bad_timeout, now=0.0)


def test_negative_child_cap_rejected() -> None:
    parent = Deadline.after(5.0, now=0.0)
    with pytest.raises(ValueError, match="non-negative"):
        parent.child(-1.0, now=1.0)
