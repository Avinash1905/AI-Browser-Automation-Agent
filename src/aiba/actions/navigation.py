"""Navigation security guard, history tracker, and navigate action handler."""

from __future__ import annotations

import ipaddress
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)
from aiba.browser.base import NavigationError, NavigationOptions

DEFAULT_ALLOWED_SCHEMES = frozenset({"http", "https"})
LOOPBACK_HOSTS = frozenset({"localhost", "localhost.localdomain"})


class NavigationBlockedError(NavigationError):
    """Raised when a URL violates the active :class:`NavigationGuard` policy."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"Navigation to '{url}' blocked: {reason}", url=url)
        self.reason = reason


@dataclass(slots=True)
class NavigationPolicy:
    """Allow/deny policy applied prior to navigating to any URL."""

    allowed_schemes: frozenset[str] = DEFAULT_ALLOWED_SCHEMES
    allowed_hosts: frozenset[str] | None = None
    blocked_hosts: frozenset[str] = field(default_factory=frozenset)
    block_private_ips: bool = True
    block_localhost: bool = True
    max_url_length: int = 4096


class NavigationGuard:
    """Validates candidate navigation URLs against security and scope rules."""

    def __init__(self, policy: NavigationPolicy | None = None) -> None:
        self.policy = policy or NavigationPolicy()

    def _matches_host_set(self, host: str, hosts: frozenset[str]) -> bool:
        for entry in hosts:
            rule = entry.lower().strip()
            if rule.startswith("*."):
                suffix = rule[1:]
                if host.endswith(suffix) and host != suffix.lstrip("."):
                    return True
            elif host == rule:
                return True
        return False

    def validate(self, url: str) -> str:
        cleaned = url.strip()
        if not cleaned:
            raise NavigationBlockedError(url, "empty URL")
        if len(cleaned) > self.policy.max_url_length:
            raise NavigationBlockedError(cleaned, f"URL exceeds {self.policy.max_url_length} characters")

        parsed = urlparse(cleaned)
        scheme = parsed.scheme.lower()
        if scheme not in self.policy.allowed_schemes:
            raise NavigationBlockedError(cleaned, f"disallowed scheme '{scheme}'")

        host = (parsed.hostname or "").lower()
        if scheme in ("http", "https") and not host:
            raise NavigationBlockedError(cleaned, "missing hostname")

        if host in self.policy.blocked_hosts or self._matches_host_set(host, self.policy.blocked_hosts):
            raise NavigationBlockedError(cleaned, f"host '{host}' is explicitly blocked")

        if self.policy.block_localhost and host in LOOPBACK_HOSTS:
            raise NavigationBlockedError(cleaned, "localhost navigation is disabled")

        if self.policy.block_private_ips and host:
            try:
                addr = ipaddress.ip_address(host)
            except ValueError:
                addr = None
            if addr is not None and (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved):
                raise NavigationBlockedError(cleaned, f"private/reserved IP '{host}' is blocked")

        if self.policy.allowed_hosts is not None and not self._matches_host_set(host, self.policy.allowed_hosts):
            raise NavigationBlockedError(cleaned, f"host '{host}' is not in allowed_hosts")

        return cleaned


@dataclass(slots=True)
class HistoryEntry:
    """Single navigation record inside :class:`HistoryTracker`."""

    url: str
    title: str = ""
    status_code: int | None = None
    visited_at: float = field(default_factory=time.time)


class HistoryTracker:
    """Maintains a browser-like navigation stack with back/forward cursors."""

    def __init__(self, *, max_entries: int = 200) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive.")
        self.max_entries = max_entries
        self._entries: list[HistoryEntry] = []
        self._cursor: int = -1

    def record(self, url: str, *, title: str = "", status_code: int | None = None) -> HistoryEntry:
        if self._cursor < len(self._entries) - 1:
            del self._entries[self._cursor + 1 :]
        entry = HistoryEntry(url=url, title=title, status_code=status_code)
        self._entries.append(entry)
        if len(self._entries) > self.max_entries:
            overflow = len(self._entries) - self.max_entries
            del self._entries[:overflow]
        self._cursor = len(self._entries) - 1
        return entry

    @property
    def current(self) -> HistoryEntry | None:
        if 0 <= self._cursor < len(self._entries):
            return self._entries[self._cursor]
        return None

    def can_go_back(self) -> bool:
        return self._cursor > 0

    def can_go_forward(self) -> bool:
        return 0 <= self._cursor < len(self._entries) - 1

    def go_back(self) -> HistoryEntry | None:
        if not self.can_go_back():
            return None
        self._cursor -= 1
        return self._entries[self._cursor]

    def go_forward(self) -> HistoryEntry | None:
        if not self.can_go_forward():
            return None
        self._cursor += 1
        return self._entries[self._cursor]

    def entries(self) -> list[HistoryEntry]:
        return list(self._entries)

    def clear(self) -> None:
        self._entries.clear()
        self._cursor = -1


class NavigateHandler:
    """Validates target URLs with :class:`NavigationGuard` and records history."""

    def __init__(
        self,
        *,
        guard: NavigationGuard | None = None,
        history: HistoryTracker | None = None,
    ) -> None:
        self.guard = guard or NavigationGuard()
        self.history = history or HistoryTracker()

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_url = str(spec.require_param("url"))
        safe_url = self.guard.validate(raw_url)
        wait_until = str(spec.params.get("wait_until", "load"))
        if wait_until not in ("commit", "domcontentloaded", "load", "networkidle"):
            raise ActionValidationError(f"Invalid wait_until option: {wait_until!r}")
        referer = spec.params.get("referer")
        opts = NavigationOptions(
            wait_until=wait_until,  # type: ignore[arg-type]
            timeout_ms=ctx.resolve_timeout(spec),
            referer=str(referer) if referer is not None else None,
        )
        snapshot = await ctx.driver.navigate(safe_url, opts)
        self.history.record(snapshot.url, title=snapshot.title, status_code=snapshot.status_code)
        return ActionResult.success(
            spec,
            data={
                "url": snapshot.url,
                "title": snapshot.title,
                "status_code": snapshot.status_code,
                "history_size": len(self.history.entries()),
            },
        )


def make_navigation_handlers(
    *,
    guard: NavigationGuard | None = None,
    history: HistoryTracker | None = None,
) -> dict[ActionKind, Any]:
    """Return mapping of navigation :class:`ActionKind` values to handlers."""
    return {ActionKind.NAVIGATE: NavigateHandler(guard=guard, history=history)}
