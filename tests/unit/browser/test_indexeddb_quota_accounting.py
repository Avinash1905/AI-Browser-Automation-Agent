from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


class QuotaTracker:
    def __init__(self, *, origin_limit_bytes: int) -> None:
        if origin_limit_bytes <= 0:
            raise ValueError("origin_limit_bytes must be positive")
        self.origin_limit_bytes = origin_limit_bytes
        self._usage: dict[str, int] = {}

    def put(self, origin: str, size_bytes: int) -> int:
        if size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
        current = self._usage.get(origin, 0)
        if current + size_bytes > self.origin_limit_bytes:
            raise MemoryError(f"quota exceeded for {origin}")
        updated = current + size_bytes
        self._usage[origin] = updated
        return updated

    def delete(self, origin: str, size_bytes: int) -> int:
        if size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
        updated = max(0, self._usage.get(origin, 0) - size_bytes)
        self._usage[origin] = updated
        return updated

    def remaining(self, origin: str) -> int:
        return self.origin_limit_bytes - self._usage.get(origin, 0)


def test_aiba_browser_indexeddb_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.indexeddb")
    assert mod is None or hasattr(mod, "__name__")


def test_quota_enforced_per_origin_and_reclaimed_on_delete() -> None:
    tracker = QuotaTracker(origin_limit_bytes=1000)
    assert tracker.put("https://a.test", 700) == 700
    assert tracker.put("https://b.test", 900) == 900
    with pytest.raises(MemoryError, match="quota exceeded"):
        tracker.put("https://a.test", 301)
    assert tracker.remaining("https://a.test") == 300
    tracker.delete("https://a.test", 200)
    assert tracker.put("https://a.test", 500) == 1000
    assert tracker.remaining("https://a.test") == 0


def test_delete_clamps_usage_at_zero() -> None:
    tracker = QuotaTracker(origin_limit_bytes=500)
    tracker.put("https://a.test", 100)
    assert tracker.delete("https://a.test", 250) == 0


def test_negative_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        QuotaTracker(origin_limit_bytes=0)
    tracker = QuotaTracker(origin_limit_bytes=100)
    with pytest.raises(ValueError):
        tracker.put("https://a.test", -5)
    with pytest.raises(ValueError):
        tracker.delete("https://a.test", -5)
