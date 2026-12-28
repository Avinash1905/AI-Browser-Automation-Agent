"""Proxy pool management, health tracking, and rotation strategies."""

from __future__ import annotations

import enum
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse, urlunparse

from aiba.browser.base import BrowserError

SUPPORTED_SCHEMES = frozenset({"http", "https", "socks4", "socks5"})


class RotationStrategy(str, enum.Enum):
    """Selection policies for picking the next healthy proxy."""

    ROUND_ROBIN = "round_robin"
    LOWEST_LATENCY = "lowest_latency"
    HIGHEST_SUCCESS_RATE = "highest_success_rate"


class NoHealthyProxyError(BrowserError):
    """Raised when every proxy in the pool is currently unhealthy or cooling down."""

    def __init__(self, total_proxies: int) -> None:
        super().__init__(
            f"No healthy proxies available (total configured: {total_proxies}).",
            code="NO_HEALTHY_PROXY",
            details={"total_proxies": total_proxies},
        )


@dataclass(slots=True)
class ProxyHealth:
    """Mutable health metrics for a proxy endpoint."""

    success_count: int = 0
    failure_count: int = 0
    consecutive_failures: int = 0
    avg_latency_ms: float = 0.0
    cooldown_until: float = 0.0
    last_error: str | None = None

    @property
    def total_requests(self) -> int:
        return self.success_count + self.failure_count

    @property
    def success_rate(self) -> float:
        if self.total_requests == 0:
            return 1.0
        return self.success_count / self.total_requests

    def is_available(self, now: float) -> bool:
        return now >= self.cooldown_until


@dataclass(slots=True)
class ProxyEndpoint:
    """Proxy connection specification with credential redaction helpers."""

    url: str
    region: str = "global"
    weight: int = 1
    tags: frozenset[str] = field(default_factory=frozenset)
    health: ProxyHealth = field(default_factory=ProxyHealth)

    def __post_init__(self) -> None:
        parsed = urlparse(self.url)
        if parsed.scheme.lower() not in SUPPORTED_SCHEMES:
            raise ValueError(f"Unsupported proxy scheme in {self.url!r}")
        if not parsed.hostname or parsed.port is None:
            raise ValueError(f"Proxy URL must include hostname and port: {self.url!r}")
        if self.weight <= 0:
            raise ValueError("Proxy weight must be positive.")

    @property
    def host(self) -> str:
        parsed = urlparse(self.url)
        return f"{parsed.hostname}:{parsed.port}"

    def redacted_url(self) -> str:
        """Return URL with embedded username/password masked."""
        parsed = urlparse(self.url)
        if parsed.username is None and parsed.password is None:
            return self.url
        netloc = f"***:***@{parsed.hostname}:{parsed.port}"
        return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))

    def to_summary(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.time() if now is None else now
        return {
            "url": self.redacted_url(),
            "region": self.region,
            "weight": self.weight,
            "tags": sorted(self.tags),
            "available": self.health.is_available(current),
            "success_rate": round(self.health.success_rate, 4),
            "avg_latency_ms": round(self.health.avg_latency_ms, 2),
            "consecutive_failures": self.health.consecutive_failures,
            "last_error": self.health.last_error,
        }


class ProxyPool:
    """Rotates browser traffic across healthy proxy endpoints with cooldowns."""

    def __init__(
        self,
        proxies: list[ProxyEndpoint] | None = None,
        *,
        strategy: RotationStrategy = RotationStrategy.ROUND_ROBIN,
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if failure_threshold <= 0:
            raise ValueError("failure_threshold must be positive.")
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must be non-negative.")
        self.strategy = strategy
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._proxies: list[ProxyEndpoint] = []
        self._by_url: dict[str, ProxyEndpoint] = {}
        self._cursor = 0
        for endpoint in proxies or []:
            self.add(endpoint)

    def __len__(self) -> int:
        return len(self._proxies)

    def add(self, endpoint: ProxyEndpoint) -> None:
        if endpoint.url in self._by_url:
            raise ValueError(f"Duplicate proxy endpoint: {endpoint.redacted_url()}")
        self._proxies.append(endpoint)
        self._by_url[endpoint.url] = endpoint

    def remove(self, url: str) -> bool:
        endpoint = self._by_url.pop(url, None)
        if endpoint is None:
            return False
        self._proxies.remove(endpoint)
        return True

    def available(self, *, region: str | None = None, tag: str | None = None) -> list[ProxyEndpoint]:
        now = self._clock()
        items = [p for p in self._proxies if p.health.is_available(now)]
        if region is not None:
            items = [p for p in items if p.region == region]
        if tag is not None:
            items = [p for p in items if tag in p.tags]
        return items

    def acquire(self, *, region: str | None = None, tag: str | None = None) -> ProxyEndpoint:
        candidates = self.available(region=region, tag=tag)
        if not candidates:
            raise NoHealthyProxyError(len(self._proxies))

        if self.strategy == RotationStrategy.ROUND_ROBIN:
            chosen = candidates[self._cursor % len(candidates)]
            self._cursor = (self._cursor + 1) % max(1, len(candidates))
            return chosen
        if self.strategy == RotationStrategy.LOWEST_LATENCY:
            return min(candidates, key=lambda p: (p.health.avg_latency_ms or float("inf"), p.health.consecutive_failures))
        return max(candidates, key=lambda p: (p.health.success_rate, p.weight, -p.health.avg_latency_ms))

    def record_success(self, url: str, *, latency_ms: float = 0.0) -> None:
        endpoint = self._by_url.get(url)
        if endpoint is None:
            return
        h = endpoint.health
        h.success_count += 1
        h.consecutive_failures = 0
        h.cooldown_until = 0.0
        h.last_error = None
        if latency_ms >= 0:
            if h.success_count == 1:
                h.avg_latency_ms = latency_ms
            else:
                h.avg_latency_ms = (h.avg_latency_ms * 0.7) + (latency_ms * 0.3)

    def record_failure(self, url: str, *, error: str = "request failed") -> bool:
        """Record a failure; return ``True`` if proxy entered cooldown."""
        endpoint = self._by_url.get(url)
        if endpoint is None:
            return False
        h = endpoint.health
        h.failure_count += 1
        h.consecutive_failures += 1
        h.last_error = error
        if h.consecutive_failures >= self.failure_threshold:
            h.cooldown_until = self._clock() + self.cooldown_seconds
            return True
        return False

    def reset_health(self) -> None:
        for endpoint in self._proxies:
            endpoint.health = ProxyHealth()

    def status_report(self) -> list[dict[str, Any]]:
        now = self._clock()
        return [p.to_summary(now=now) for p in self._proxies]
