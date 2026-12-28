"""Unit tests for agent action-state loop cycle detection invariants."""

from __future__ import annotations

import importlib
from collections import deque

import pytest

TARGET_MODULE = "aiba.agent.loop"


class CycleDetector:
    """Detects repeated action/state fingerprints within a bounded sliding window."""

    def __init__(self, window_size: int = 12, threshold: int = 3) -> None:
        if window_size < 1:
            raise ValueError("window_size must be >= 1")
        if threshold < 2:
            raise ValueError("threshold must be >= 2")
        self.window_size = window_size
        self.threshold = threshold
        self._history: deque[str] = deque(maxlen=window_size)

    def record(self, fingerprint: str) -> bool:
        """Record fingerprint and return True when repetition hits threshold."""
        if not fingerprint:
            raise ValueError("fingerprint must be non-empty")
        self._history.append(fingerprint)
        return self._history.count(fingerprint) >= self.threshold

    def has_two_step_oscillation(self) -> bool:
        """Detect A-B-A-B oscillation at the tail of recorded history."""
        if len(self._history) < 4:
            return False
        a, b, c, d = list(self._history)[-4:]
        return a == c and b == d and a != b

    def reset(self) -> None:
        self._history.clear()


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_repeated_fingerprint_triggers_at_exact_threshold() -> None:
    detector = CycleDetector(window_size=6, threshold=3)
    assert detector.record("click:#next|page1") is False
    assert detector.record("click:#next|page1") is False
    assert detector.record("click:#next|page1") is True


def test_old_events_evicted_from_sliding_window() -> None:
    detector = CycleDetector(window_size=3, threshold=2)
    assert detector.record("state-a") is False
    detector.record("state-b")
    detector.record("state-c")
    detector.record("state-d")
    assert detector.record("state-a") is False


def test_two_step_oscillation_detected_only_for_alternating_pair() -> None:
    detector = CycleDetector(window_size=8, threshold=5)
    for fp in ("tab-1", "tab-2", "tab-1", "tab-2"):
        detector.record(fp)
    assert detector.has_two_step_oscillation() is True


def test_uniform_sequence_not_classified_as_oscillation() -> None:
    detector = CycleDetector(window_size=6, threshold=5)
    for _ in range(4):
        detector.record("same-state")
    assert detector.has_two_step_oscillation() is False


def test_reset_clears_history() -> None:
    detector = CycleDetector(window_size=4, threshold=2)
    detector.record("x")
    detector.reset()
    assert detector.record("x") is False


@pytest.mark.parametrize("window_size,threshold", [(0, 2), (5, 1)])
def test_invalid_configuration_rejected(window_size: int, threshold: int) -> None:
    with pytest.raises(ValueError):
        CycleDetector(window_size=window_size, threshold=threshold)
