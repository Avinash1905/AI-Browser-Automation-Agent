"""Tab pool and lifecycle manager for concurrent browser automation."""

from __future__ import annotations

import enum
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from aiba.browser.base import BrowserError


class TabState(str, enum.Enum):
    """Lifecycle states for a managed browser tab."""

    IDLE = "idle"
    ACTIVE = "active"
    PINNED = "pinned"
    CLOSED = "closed"


class TabPoolExhaustedError(BrowserError):
    """Raised when the pool cannot open or evict a tab slot."""

    def __init__(self, max_tabs: int) -> None:
        super().__init__(
            f"Tab pool exhausted (max_tabs={max_tabs}); no idle tabs available for eviction.",
            code="TAB_POOL_EXHAUSTED",
            details={"max_tabs": max_tabs},
        )


@dataclass(slots=True)
class TabHandle:
    """Metadata and lifecycle tracking for a single tab."""

    tab_id: str
    url: str = "about:blank"
    title: str = ""
    state: TabState = TabState.IDLE
    pinned: bool = False
    created_at: float = field(default_factory=time.time)
    last_used_at: float = field(default_factory=time.time)
    use_count: int = 0
    labels: dict[str, str] = field(default_factory=dict)

    def touch(self) -> None:
        self.last_used_at = time.time()
        self.use_count += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "tab_id": self.tab_id,
            "url": self.url,
            "title": self.title,
            "state": self.state.value,
            "pinned": self.pinned,
            "created_at": self.created_at,
            "last_used_at": self.last_used_at,
            "use_count": self.use_count,
            "labels": dict(self.labels),
        }


class TabPool:
    """Manages allocation, activation, LRU eviction, and cleanup of browser tabs."""

    def __init__(
        self,
        max_tabs: int = 8,
        *,
        idle_ttl_seconds: float | None = 300.0,
        on_close: Callable[[TabHandle], None] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if max_tabs <= 0:
            raise ValueError("max_tabs must be a positive integer.")
        self.max_tabs = max_tabs
        self.idle_ttl_seconds = idle_ttl_seconds
        self._on_close = on_close
        self._clock = clock
        self._tabs: dict[str, TabHandle] = {}
        self._active_tab_id: str | None = None
        self._closed_history: list[str] = []

    def __len__(self) -> int:
        return len(self._tabs)

    @property
    def active_tab(self) -> TabHandle | None:
        if self._active_tab_id is None:
            return None
        return self._tabs.get(self._active_tab_id)

    def open_tab(
        self,
        url: str = "about:blank",
        *,
        tab_id: str | None = None,
        pinned: bool = False,
        activate: bool = True,
        labels: dict[str, str] | None = None,
    ) -> TabHandle:
        """Open a new tab, evicting the oldest idle tab if at capacity."""
        self.evict_expired()
        if len(self._tabs) >= self.max_tabs:
            evicted = self._evict_lru_idle()
            if not evicted:
                raise TabPoolExhaustedError(self.max_tabs)

        now = self._clock()
        tid = tab_id or f"tab_{uuid.uuid4().hex[:10]}"
        if tid in self._tabs:
            raise BrowserError(f"Tab '{tid}' already exists.", code="DUPLICATE_TAB")

        handle = TabHandle(
            tab_id=tid,
            url=url,
            state=TabState.PINNED if pinned else TabState.IDLE,
            pinned=pinned,
            created_at=now,
            last_used_at=now,
            labels=dict(labels or {}),
        )
        self._tabs[tid] = handle
        if activate:
            self.activate(tid)
        return handle

    def get(self, tab_id: str) -> TabHandle:
        tab = self._tabs.get(tab_id)
        if tab is None:
            raise BrowserError(f"Unknown tab id: {tab_id}", code="TAB_NOT_FOUND")
        return tab

    def activate(self, tab_id: str) -> TabHandle:
        target = self.get(tab_id)
        if self._active_tab_id and self._active_tab_id in self._tabs and self._active_tab_id != tab_id:
            prev = self._tabs[self._active_tab_id]
            prev.state = TabState.PINNED if prev.pinned else TabState.IDLE
        target.state = TabState.PINNED if target.pinned else TabState.ACTIVE
        target.last_used_at = self._clock()
        target.use_count += 1
        self._active_tab_id = tab_id
        return target

    def pin(self, tab_id: str, pinned: bool = True) -> TabHandle:
        tab = self.get(tab_id)
        tab.pinned = pinned
        if pinned:
            tab.state = TabState.PINNED
        elif self._active_tab_id == tab_id:
            tab.state = TabState.ACTIVE
        else:
            tab.state = TabState.IDLE
        return tab

    def release(self, tab_id: str) -> TabHandle:
        tab = self.get(tab_id)
        if self._active_tab_id == tab_id:
            self._active_tab_id = None
        tab.state = TabState.PINNED if tab.pinned else TabState.IDLE
        tab.last_used_at = self._clock()
        return tab

    def update(self, tab_id: str, *, url: str | None = None, title: str | None = None) -> TabHandle:
        tab = self.get(tab_id)
        if url is not None:
            tab.url = url
        if title is not None:
            tab.title = title
        tab.last_used_at = self._clock()
        return tab

    def close_tab(self, tab_id: str, *, force: bool = False) -> bool:
        tab = self._tabs.get(tab_id)
        if tab is None:
            return False
        if tab.pinned and not force:
            raise BrowserError(f"Cannot close pinned tab '{tab_id}' without force=True.")
        self._tabs.pop(tab_id)
        tab.state = TabState.CLOSED
        self._closed_history.append(tab_id)
        if self._active_tab_id == tab_id:
            self._active_tab_id = next(iter(self._tabs), None)
            if self._active_tab_id is not None:
                self._tabs[self._active_tab_id].state = (
                    TabState.PINNED if self._tabs[self._active_tab_id].pinned else TabState.ACTIVE
                )
        if self._on_close is not None:
            self._on_close(tab)
        return True

    def _evict_lru_idle(self) -> bool:
        candidates = [t for t in self._tabs.values() if not t.pinned and t.tab_id != self._active_tab_id]
        if not candidates:
            return False
        victim = min(candidates, key=lambda t: t.last_used_at)
        return self.close_tab(victim.tab_id)

    def evict_expired(self) -> list[str]:
        if self.idle_ttl_seconds is None:
            return []
        cutoff = self._clock() - self.idle_ttl_seconds
        expired = [
            t.tab_id
            for t in self._tabs.values()
            if not t.pinned and t.tab_id != self._active_tab_id and t.last_used_at <= cutoff
        ]
        for tid in expired:
            self.close_tab(tid)
        return expired

    def close_all(self) -> int:
        ids = list(self._tabs.keys())
        for tid in ids:
            self.close_tab(tid, force=True)
        return len(ids)

    @contextmanager
    def lease(self, url: str = "about:blank", *, close_on_exit: bool = True) -> Iterator[TabHandle]:
        """Acquire a tab for a scoped block and release or close it on exit."""
        tab = self.open_tab(url, activate=True)
        try:
            yield tab
        finally:
            if tab.tab_id in self._tabs:
                if close_on_exit and not tab.pinned:
                    self.close_tab(tab.tab_id)
                else:
                    self.release(tab.tab_id)

    def find_by_url(self, substring: str) -> list[TabHandle]:
        return [t for t in self._tabs.values() if substring in t.url]

    def stats(self) -> dict[str, Any]:
        return {
            "open_tabs": len(self._tabs),
            "max_tabs": self.max_tabs,
            "active_tab_id": self._active_tab_id,
            "pinned_tabs": sum(1 for t in self._tabs.values() if t.pinned),
            "closed_total": len(self._closed_history),
        }
