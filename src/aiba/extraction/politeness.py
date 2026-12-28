"""Robots.txt policy caching and per-host politeness rate limiting."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser


@dataclass(frozen=True, slots=True)
class PolitenessConfig:
    """Politeness thresholds applied per target host."""

    user_agent: str = "AIBABot/1.0"
    default_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    respect_robots: bool = True
    robots_ttl_seconds: float = 3600.0
    fail_open_on_missing_robots: bool = True


@dataclass(frozen=True, slots=True)
class PolitenessDecision:
    """Outcome of evaluating whether and when a URL may be fetched."""

    url: str
    host: str
    allowed: bool
    wait_seconds: float
    reason: str
    crawl_delay: float


@dataclass(slots=True)
class _CachedRobots:
    parser: RobotFileParser | None
    crawl_delay: float | None
    fetched_at: float


class RobotsPolicyCache:
    """Caches parsed ``robots.txt`` rules and crawl delays per origin."""

    def __init__(
        self,
        config: PolitenessConfig | None = None,
        *,
        fetcher: Callable[[str], str | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config or PolitenessConfig()
        self._fetcher = fetcher
        self._clock = clock
        self._cache: dict[str, _CachedRobots] = {}

    @staticmethod
    def origin_of(url: str) -> str:
        """Extract normalized ``scheme://netloc`` origin from ``url``."""
        parsed = urlparse(url)
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"

    def register_robots_txt(self, origin: str, content: str) -> None:
        """Manually load ``robots.txt`` content for ``origin``."""
        parser = RobotFileParser()
        parser.parse(content.splitlines())
        raw_delay = parser.crawl_delay(self.config.user_agent)
        delay = float(raw_delay) if raw_delay is not None else None
        self._cache[origin.rstrip("/").lower()] = _CachedRobots(
            parser=parser,
            crawl_delay=delay,
            fetched_at=self._clock(),
        )

    def _get_entry(self, origin: str) -> _CachedRobots:
        key = origin.rstrip("/").lower()
        now = self._clock()
        cached = self._cache.get(key)
        if cached is not None and (now - cached.fetched_at) < self.config.robots_ttl_seconds:
            return cached

        if self._fetcher is None:
            entry = _CachedRobots(parser=None, crawl_delay=None, fetched_at=now)
            self._cache[key] = entry
            return entry

        robots_url = f"{key}/robots.txt"
        try:
            content = self._fetcher(robots_url)
        except Exception:
            content = None

        if content is None:
            entry = _CachedRobots(parser=None, crawl_delay=None, fetched_at=now)
            self._cache[key] = entry
            return entry

        self.register_robots_txt(key, content)
        return self._cache[key]

    def check(self, url: str) -> tuple[bool, float, str]:
        """Return ``(allowed, crawl_delay_seconds, reason)`` for ``url``."""
        if not self.config.respect_robots:
            return True, self.config.default_delay_seconds, "robots_disabled"

        origin = self.origin_of(url)
        entry = self._get_entry(origin)
        if entry.parser is None:
            allowed = self.config.fail_open_on_missing_robots
            reason = "robots_unavailable_allow" if allowed else "robots_unavailable_deny"
            return allowed, self.config.default_delay_seconds, reason

        allowed = entry.parser.can_fetch(self.config.user_agent, url)
        delay = entry.crawl_delay if entry.crawl_delay is not None else self.config.default_delay_seconds
        capped = max(0.0, min(delay, self.config.max_delay_seconds))
        return allowed, capped, "robots_allow" if allowed else "robots_disallow"


class DomainRateLimiter:
    """Per-host minimum interval rate limiter with injectable clock/sleep."""

    def __init__(
        self,
        default_delay_seconds: float = 1.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.default_delay_seconds = max(0.0, default_delay_seconds)
        self._clock = clock
        self._sleeper = sleeper
        self._last_access: dict[str, float] = {}

    def required_wait(self, host: str, delay_seconds: float | None = None) -> float:
        """Compute seconds remaining before ``host`` may be requested again."""
        key = host.strip().lower()
        delay = self.default_delay_seconds if delay_seconds is None else max(0.0, delay_seconds)
        last = self._last_access.get(key)
        if last is None:
            return 0.0
        elapsed = self._clock() - last
        return max(0.0, delay - elapsed)

    def acquire(self, host: str, delay_seconds: float | None = None) -> float:
        """Wait if necessary and record the current access timestamp for ``host``."""
        wait = self.required_wait(host, delay_seconds)
        if wait > 0.0:
            self._sleeper(wait)
        self._last_access[host.strip().lower()] = self._clock()
        return wait


class PolitenessController:
    """Combines ``robots.txt`` policy checks with per-host rate limiting."""

    def __init__(
        self,
        config: PolitenessConfig | None = None,
        *,
        robots_fetcher: Callable[[str], str | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or PolitenessConfig()
        self.robots = RobotsPolicyCache(self.config, fetcher=robots_fetcher, clock=clock)
        self.limiter = DomainRateLimiter(
            default_delay_seconds=self.config.default_delay_seconds,
            clock=clock,
            sleeper=sleeper,
        )
        self.allowed_count: int = 0
        self.blocked_count: int = 0
        self.total_wait_seconds: float = 0.0

    def evaluate(self, url: str) -> PolitenessDecision:
        """Evaluate ``url`` without sleeping or mutating rate-limit timestamps."""
        parsed = urlparse(url)
        host = (parsed.hostname or parsed.netloc).lower()
        allowed, delay, reason = self.robots.check(url)
        wait = self.limiter.required_wait(host, delay) if allowed else 0.0
        return PolitenessDecision(
            url=url,
            host=host,
            allowed=allowed,
            wait_seconds=round(wait, 4),
            reason=reason,
            crawl_delay=delay,
        )

    def acquire(self, url: str) -> PolitenessDecision:
        """Check ``robots.txt`` and throttle if allowed, updating counters."""
        decision = self.evaluate(url)
        if not decision.allowed:
            self.blocked_count += 1
            return decision
        waited = self.limiter.acquire(decision.host, decision.crawl_delay)
        self.allowed_count += 1
        self.total_wait_seconds += waited
        return PolitenessDecision(
            url=url,
            host=decision.host,
            allowed=True,
            wait_seconds=round(waited, 4),
            reason=decision.reason,
            crawl_delay=decision.crawl_delay,
        )

    def stats(self) -> dict[str, Any]:
        """Return politeness enforcement metrics."""
        return {
            "allowed_count": self.allowed_count,
            "blocked_count": self.blocked_count,
            "total_wait_seconds": round(self.total_wait_seconds, 4),
        }
