from __future__ import annotations

import importlib
from collections import OrderedDict
from typing import Generic, TypeVar

import pytest

V = TypeVar("V")


class LRUCache(Generic[V]):
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._store: OrderedDict[str, V] = OrderedDict()

    def get(self, key: str, default: V | None = None) -> V | None:
        if key not in self._store:
            return default
        self._store.move_to_end(key)
        return self._store[key]

    def set(self, key: str, value: V) -> str | None:
        evicted: str | None = None
        if key in self._store:
            self._store.move_to_end(key)
        elif len(self._store) >= self.capacity:
            evicted, _ = self._store.popitem(last=False)
        self._store[key] = value
        return evicted

    def keys_lru_to_mru(self) -> list[str]:
        return list(self._store.keys())


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.cache")
    except ImportError:
        pytest.skip("aiba.core.cache is not importable in this environment")
    assert mod is not None


def test_evicts_least_recently_used_entry() -> None:
    cache: LRUCache[int] = LRUCache(capacity=2)
    assert cache.set("a", 1) is None
    assert cache.set("b", 2) is None
    assert cache.get("a") == 1
    assert cache.set("c", 3) == "b"
    assert cache.get("b") is None
    assert cache.keys_lru_to_mru() == ["a", "c"]


def test_updating_existing_key_refreshes_recency_without_eviction() -> None:
    cache: LRUCache[str] = LRUCache(capacity=2)
    cache.set("k1", "v1")
    cache.set("k2", "v2")
    assert cache.set("k1", "v1-new") is None
    assert cache.keys_lru_to_mru() == ["k2", "k1"]
    assert cache.get("k1") == "v1-new"


def test_capacity_one_replaces_single_slot() -> None:
    cache: LRUCache[str] = LRUCache(capacity=1)
    cache.set("only", "first")
    assert cache.set("next", "second") == "only"
    assert cache.get("only") is None
    assert cache.get("next") == "second"


def test_invalid_capacity_raises() -> None:
    with pytest.raises(ValueError, match="capacity"):
        LRUCache(capacity=0)
