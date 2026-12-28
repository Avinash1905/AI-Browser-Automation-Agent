"""Short-term working memory and searchable episodic memory for agents."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


@dataclass(frozen=True, slots=True)
class MemoryEntry:
    """Immutable step or note stored inside agent memory."""

    entry_id: str
    kind: str
    content: str
    tags: tuple[str, ...] = ()
    pinned: bool = False
    created_at: float = field(default_factory=time.time)
    ttl_seconds: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_expired(self, now: float | None = None) -> bool:
        """Return whether this entry has exceeded its TTL."""
        if self.ttl_seconds is None or self.pinned:
            return False
        current = time.time() if now is None else now
        return (current - self.created_at) >= self.ttl_seconds

    def to_dict(self) -> dict[str, Any]:
        """Serialize the entry."""
        return {
            "entry_id": self.entry_id,
            "kind": self.kind,
            "content": self.content,
            "tags": list(self.tags),
            "pinned": self.pinned,
            "created_at": self.created_at,
            "ttl_seconds": self.ttl_seconds,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoryEntry:
        """Reconstruct a :class:`MemoryEntry` from a dictionary."""
        return cls(
            entry_id=str(data["entry_id"]),
            kind=str(data["kind"]),
            content=str(data["content"]),
            tags=tuple(data.get("tags", ())),
            pinned=bool(data.get("pinned", False)),
            created_at=float(data.get("created_at", time.time())),
            ttl_seconds=data.get("ttl_seconds"),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(slots=True)
class Episode:
    """Archived sequence of memories representing one completed task run."""

    episode_id: str
    goal: str
    outcome: str
    success: bool
    entries: list[MemoryEntry] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    ended_at: float = field(default_factory=time.time)

    def searchable_text(self) -> str:
        """Combine goal, outcome, and entry content for similarity matching."""
        parts = [self.goal, self.outcome] + [e.content for e in self.entries]
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the episode."""
        return {
            "episode_id": self.episode_id,
            "goal": self.goal,
            "outcome": self.outcome,
            "success": self.success,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "entries": [e.to_dict() for e in self.entries],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Episode:
        """Reconstruct an :class:`Episode` from a dictionary."""
        return cls(
            episode_id=str(data["episode_id"]),
            goal=str(data["goal"]),
            outcome=str(data["outcome"]),
            success=bool(data["success"]),
            started_at=float(data.get("started_at", time.time())),
            ended_at=float(data.get("ended_at", time.time())),
            entries=[MemoryEntry.from_dict(item) for item in data.get("entries", [])],
        )


class WorkingMemory:
    """Bounded short-term buffer with pinning, TTL pruning, and a scratchpad."""

    def __init__(self, max_entries: int = 50) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self.max_entries = max_entries
        self._entries: list[MemoryEntry] = []
        self._scratchpad: dict[str, Any] = {}

    def add(
        self,
        kind: str,
        content: str,
        *,
        tags: tuple[str, ...] = (),
        pinned: bool = False,
        ttl_seconds: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryEntry:
        """Append a new entry and evict oldest unpinned items when over capacity."""
        entry = MemoryEntry(
            entry_id=uuid.uuid4().hex[:10],
            kind=kind,
            content=content,
            tags=tags,
            pinned=pinned,
            ttl_seconds=ttl_seconds,
            metadata=dict(metadata or {}),
        )
        self._entries.append(entry)
        self.prune()
        return entry

    def prune(self, now: float | None = None) -> int:
        """Remove expired entries and trim unpinned entries past ``max_entries``."""
        current = time.time() if now is None else now
        before = len(self._entries)
        self._entries = [e for e in self._entries if not e.is_expired(current)]
        while len(self._entries) > self.max_entries:
            evict_idx = next((i for i, e in enumerate(self._entries) if not e.pinned), None)
            if evict_idx is None:
                break
            self._entries.pop(evict_idx)
        return before - len(self._entries)

    def recent(self, limit: int = 10, kind: str | None = None) -> list[MemoryEntry]:
        """Return the most recent matching entries in chronological order."""
        self.prune()
        items = [e for e in self._entries if kind is None or e.kind == kind]
        return items[-max(0, limit) :]

    def set_note(self, key: str, value: Any) -> None:
        """Store a named value in the scratchpad."""
        self._scratchpad[key] = value

    def get_note(self, key: str, default: Any = None) -> Any:
        """Retrieve a named value from the scratchpad."""
        return self._scratchpad.get(key, default)

    def scratchpad(self) -> dict[str, Any]:
        """Return a shallow copy of the scratchpad dictionary."""
        return dict(self._scratchpad)

    def clear(self, include_pinned: bool = False) -> None:
        """Clear working memory entries and scratchpad."""
        if include_pinned:
            self._entries.clear()
        else:
            self._entries = [e for e in self._entries if e.pinned]
        self._scratchpad.clear()

    def __len__(self) -> int:
        return len(self._entries)


class EpisodicMemory:
    """Longer-term archive of past task episodes searchable by token overlap."""

    def __init__(self, max_episodes: int = 200) -> None:
        if max_episodes < 1:
            raise ValueError("max_episodes must be at least 1")
        self.max_episodes = max_episodes
        self._episodes: list[Episode] = []

    def record(self, episode: Episode) -> None:
        """Store an episode, discarding the oldest when over capacity."""
        self._episodes.append(episode)
        if len(self._episodes) > self.max_episodes:
            self._episodes = self._episodes[-self.max_episodes :]

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        success_only: bool = False,
        recency_weight: float = 0.15,
    ) -> list[tuple[Episode, float]]:
        """Rank episodes by Jaccard overlap combined with normalized recency."""
        query_tokens = _tokenize(query)
        candidates = [
            ep for ep in self._episodes if not success_only or ep.success
        ]
        if not candidates:
            return []

        newest = max(ep.ended_at for ep in candidates)
        oldest = min(ep.ended_at for ep in candidates)
        span = max(1.0, newest - oldest)

        scored: list[tuple[Episode, float]] = []
        for ep in candidates:
            doc_tokens = _tokenize(ep.searchable_text())
            union = query_tokens | doc_tokens
            overlap = (len(query_tokens & doc_tokens) / len(union)) if union else 0.0
            recency = (ep.ended_at - oldest) / span
            score = ((1.0 - recency_weight) * overlap) + (recency_weight * recency)
            if score > 0.0 or not query_tokens:
                scored.append((ep, round(score, 4)))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[: max(0, limit)]

    def all_episodes(self) -> tuple[Episode, ...]:
        """Return all stored episodes."""
        return tuple(self._episodes)

    def __len__(self) -> int:
        return len(self._episodes)


class AgentMemory:
    """Facade combining :class:`WorkingMemory` and :class:`EpisodicMemory`."""

    def __init__(self, max_working: int = 50, max_episodes: int = 200) -> None:
        self.working = WorkingMemory(max_entries=max_working)
        self.episodic = EpisodicMemory(max_episodes=max_episodes)
        self._episode_started_at: float = time.time()

    def record_step(
        self,
        kind: str,
        content: str,
        *,
        tags: tuple[str, ...] = (),
        pinned: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryEntry:
        """Record an observation, thought, or action in working memory."""
        return self.working.add(
            kind, content, tags=tags, pinned=pinned, metadata=metadata
        )

    def finalize_episode(self, goal: str, outcome: str, success: bool) -> Episode:
        """Archive current working memory entries as an :class:`Episode`."""
        now = time.time()
        episode = Episode(
            episode_id=uuid.uuid4().hex[:12],
            goal=goal,
            outcome=outcome,
            success=success,
            entries=self.working.recent(limit=self.working.max_entries),
            started_at=self._episode_started_at,
            ended_at=now,
        )
        self.episodic.record(episode)
        self.working.clear(include_pinned=False)
        self._episode_started_at = now
        return episode

    def to_json(self) -> str:
        """Serialize episodic memory and scratchpad to JSON."""
        payload = {
            "scratchpad": self.working.scratchpad(),
            "working": [e.to_dict() for e in self.working.recent(self.working.max_entries)],
            "episodes": [ep.to_dict() for ep in self.episodic.all_episodes()],
        }
        return json.dumps(payload, indent=2)

    @classmethod
    def from_json(cls, raw: str, max_working: int = 50, max_episodes: int = 200) -> AgentMemory:
        """Deserialize an :class:`AgentMemory` instance from JSON."""
        data = json.loads(raw)
        memory = cls(max_working=max_working, max_episodes=max_episodes)
        for key, value in dict(data.get("scratchpad", {})).items():
            memory.working.set_note(key, value)
        for item in data.get("working", []):
            entry = MemoryEntry.from_dict(item)
            memory.working._entries.append(entry)
        for ep_data in data.get("episodes", []):
            memory.episodic.record(Episode.from_dict(ep_data))
        return memory
