"""Thread-safe LRU/TTL cache and deterministic content hashing utilities."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


def hash_bytes(data: bytes, *, algorithm: str = "sha256", length: int | None = None) -> str:
    """Compute a hex digest for raw bytes using ``hashlib``."""
    digest = hashlib.new(algorithm, data).hexdigest()
    return digest[:length] if length is not None else digest


def hash_text(text: str, *, algorithm: str = "sha256", length: int | None = None) -> str:
    """Compute a hex digest for a UTF-8 string."""
    return hash_bytes(text.encode("utf-8"), algorithm=algorithm, length=length)


def hash_object(obj: Any, *, algorithm: str = "sha256", length: int | None = None) -> str:
    """Compute a deterministic digest for a JSON-serializable object."""
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hash_text(canonical, algorithm=algorithm, length=length)


def normalize_and_hash_html(html: str, *, length: int = 16) -> str:
    """Hash HTML after collapsing consecutive whitespace to reduce noise."""
    collapsed = " ".join(html.split())
    return hash_text(collapsed, length=length)


def make_cache_key(namespace: str, *parts: Any) -> str:
    """Build a compact, collision-resistant cache key."""
    payload = {"ns": namespace, "parts": list(parts)}
    return f"{namespace}:{hash_object(payload, length=24)}"


@dataclass(frozen=True, slots=True)
class CacheStats:
    """Snapshot of cache performance counters."""

    hits: int
    misses: int
    evictions: int
    expirations: int
    size: int
    max_size: int

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


@dataclass(slots=True)
class _CacheEntry(Generic[V]):
    value: V
    expires_at: float | None


class LRUTTLCache(Generic[K, V]):
    """Bounded least-recently-used cache with optional per-entry TTL."""

    def __init__(
        self,
        max_size: int = 512,
        default_ttl_seconds: float | None = 300.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_size <= 0:
            raise ValueError("max_size must be a positive integer.")
        if default_ttl_seconds is not None and default_ttl_seconds <= 0.0:
            raise ValueError("default_ttl_seconds must be positive when set.")
        self.max_size = max_size
        self.default_ttl_seconds = default_ttl_seconds
        self._clock = clock
        self._lock = threading.RLock()
        self._store: OrderedDict[K, _CacheEntry[V]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0

    def _is_expired(self, entry: _CacheEntry[V], now: float) -> bool:
        return entry.expires_at is not None and now >= entry.expires_at

    def get(self, key: K, default: V | None = None) -> V | None:
        """Retrieve a cached value, refreshing its LRU recency."""
        now = self._clock()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return default
            if self._is_expired(entry, now):
                del self._store[key]
                self._expirations += 1
                self._misses += 1
                return default
            self._store.move_to_end(key)
            self._hits += 1
            return entry.value

    def set(self, key: K, value: V, *, ttl_seconds: float | None = None) -> None:
        """Store ``value`` under ``key`` with an optional TTL override."""
        effective_ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if effective_ttl is not None and effective_ttl <= 0.0:
            self.delete(key)
            return
        expires_at = None if effective_ttl is None else self._clock() + effective_ttl
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = _CacheEntry(value=value, expires_at=expires_at)
            while len(self._store) > self.max_size:
                self._store.popitem(last=False)
                self._evictions += 1

    def get_or_compute(
        self,
        key: K,
        factory: Callable[[], V],
        *,
        ttl_seconds: float | None = None,
    ) -> V:
        """Return cached value for ``key`` or compute, cache, and return it."""
        sentinel = object()
        existing = self.get(key, default=sentinel)  # type: ignore[arg-type]
        if existing is not sentinel:
            return existing  # type: ignore[return-value]
        computed = factory()
        self.set(key, computed, ttl_seconds=ttl_seconds)
        return computed

    def delete(self, key: K) -> bool:
        with self._lock:
            return self._store.pop(key, None) is not None

    def prune_expired(self) -> int:
        """Eagerly remove all expired entries and return the number deleted."""
        now = self._clock()
        removed = 0
        with self._lock:
            expired_keys = [
                key for key, entry in self._store.items() if self._is_expired(entry, now)
            ]
            for key in expired_keys:
                del self._store[key]
                removed += 1
            self._expirations += removed
        return removed

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> CacheStats:
        with self._lock:
            return CacheStats(
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                expirations=self._expirations,
                size=len(self._store),
                max_size=self.max_size,
            )

    def __contains__(self, key: object) -> bool:
        now = self._clock()
        with self._lock:
            entry = self._store.get(key)  # type: ignore[arg-type]
            if entry is None:
                return False
            if self._is_expired(entry, now):
                del self._store[key]  # type: ignore[arg-type]
                self._expirations += 1
                return False
            return True

    def __len__(self) -> int:
        self.prune_expired()
        with self._lock:
            return len(self._store)


class ContentAddressedCache:
    """Cache keyed by deterministic content hash of source documents."""

    def __init__(self, max_size: int = 256, default_ttl_seconds: float | None = 300.0) -> None:
        self._cache: LRUTTLCache[str, Any] = LRUTTLCache(
            max_size=max_size,
            default_ttl_seconds=default_ttl_seconds,
        )

    def get_for_content(self, namespace: str, content: str) -> Any:
        key = f"{namespace}:{hash_text(content, length=24)}"
        return self._cache.get(key)

    def set_for_content(
        self,
        namespace: str,
        content: str,
        value: Any,
        *,
        ttl_seconds: float | None = None,
    ) -> str:
        key = f"{namespace}:{hash_text(content, length=24)}"
        self._cache.set(key, value, ttl_seconds=ttl_seconds)
        return key

    def stats(self) -> CacheStats:
        return self._cache.stats()
