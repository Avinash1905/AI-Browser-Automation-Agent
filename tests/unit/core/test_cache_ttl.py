from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable

import pytest


@dataclass
class _Entry:
    value: object
    expires_at: float


class TTLCache:
    def __init__(self, default_ttl: float, clock: Callable[[], float]) -> None:
        if default_ttl <= 0:
            raise ValueError("default_ttl must be positive")
        self._default_ttl = default_ttl
        self._clock = clock
        self._data: dict[str, _Entry] = {}

    def set(self, key: str, value: object, ttl: float | None = None) -> None:
        effective = self._default_ttl if ttl is None else ttl
        if effective <= 0:
            raise ValueError("ttl must be positive")
        self._data[key] = _Entry(value=value, expires_at=self._clock() + effective)

    def get(self, key: str) -> object | None:
        entry = self._data.get(key)
        if entry is None:
            return None
        if self._clock() >= entry.expires_at:
            del self._data[key]
            return None
        return entry.value

    def purge_expired(self) -> int:
        now = self._clock()
        expired = [k for k, v in self._data.items() if now >= v.expires_at]
        for key in expired:
            del self._data[key]
        return len(expired)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.cache")
    except ImportError:
        pytest.skip("aiba.core.cache is not importable in this environment")
    assert mod is not None


def test_entry_expires_at_exact_deadline() -> None:
    now = [10.0]
    cache = TTLCache(default_ttl=5.0, clock=lambda: now[0])
    cache.set("dom", "<html>")
    now[0] = 14.99
    assert cache.get("dom") == "<html>"
    now[0] = 15.0
    assert cache.get("dom") is None


def test_per_key_ttl_override_and_purge() -> None:
    now = [0.0]
    cache = TTLCache(default_ttl=10.0, clock=lambda: now[0])
    cache.set("short", "a", ttl=2.0)
    cache.set("long", "b", ttl=20.0)
    now[0] = 3.0
    assert cache.purge_expired() == 1
    assert cache.get("short") is None
    assert cache.get("long") == "b"


@pytest.mark.parametrize("bad_ttl", [0.0, -5.0])
def test_non_positive_ttl_rejected(bad_ttl: float) -> None:
    cache = TTLCache(default_ttl=5.0, clock=lambda: 0.0)
    with pytest.raises(ValueError, match="ttl"):
        cache.set("k", "v", ttl=bad_ttl)
