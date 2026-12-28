"""Tamper-evident SHA-256 hash-chained audit log for browser automation."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
from pathlib import Path
import threading
import time
from typing import Any

GENESIS_HASH = "0" * 64


def _canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """Single immutable entry linked to its predecessor via ``prev_hash``."""

    seq: int
    timestamp: float
    actor: str
    action: str
    resource: str
    outcome: str
    prev_hash: str
    entry_hash: str
    details: dict[str, Any] = field(default_factory=dict)

    def core_payload(self) -> dict[str, Any]:
        """Return the canonical fields covered by ``entry_hash``."""
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "action": self.action,
            "resource": self.resource,
            "outcome": self.outcome,
            "prev_hash": self.prev_hash,
            "details": self.details,
        }

    def compute_hash(self, hmac_key: str | None = None) -> str:
        """Recompute the expected SHA-256 (or HMAC-SHA256) digest for this entry."""
        raw = _canonical_json(self.core_payload())
        if hmac_key:
            return hmac.new(hmac_key.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return hashlib.sha256(raw).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full audit entry including ``entry_hash``."""
        data = self.core_payload()
        data["entry_hash"] = self.entry_hash
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuditEvent:
        """Deserialize an :class:`AuditEvent` from a plain dictionary."""
        return cls(
            seq=int(data["seq"]),
            timestamp=float(data["timestamp"]),
            actor=str(data["actor"]),
            action=str(data["action"]),
            resource=str(data["resource"]),
            outcome=str(data["outcome"]),
            prev_hash=str(data["prev_hash"]),
            entry_hash=str(data["entry_hash"]),
            details=dict(data.get("details", {})),
        )


@dataclass(frozen=True, slots=True)
class AuditVerificationResult:
    """Outcome of verifying hash-chain continuity across an :class:`AuditLog`."""

    valid: bool
    checked_count: int
    broken_at_seq: int | None = None
    reason: str = ""


class AuditLog:
    """Thread-safe, append-only hash-chained automation audit log."""

    def __init__(
        self,
        *,
        path: Path | None = None,
        hmac_key: str | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self._hmac_key = hmac_key
        self._lock = threading.Lock()
        self._events: list[AuditEvent] = []
        if self.path is not None and self.path.is_file():
            self._load_existing()

    def _load_existing(self) -> None:
        assert self.path is not None
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                self._events.append(AuditEvent.from_dict(json.loads(stripped)))

    @property
    def last_hash(self) -> str:
        """Hash digest of the most recent entry, or :data:`GENESIS_HASH`."""
        with self._lock:
            return self._events[-1].entry_hash if self._events else GENESIS_HASH

    def append(
        self,
        actor: str,
        action: str,
        resource: str,
        outcome: str = "ok",
        *,
        details: dict[str, Any] | None = None,
        timestamp: float | None = None,
    ) -> AuditEvent:
        """Append a newly hashed audit record and persist it if ``path`` is set."""
        with self._lock:
            seq = len(self._events) + 1
            prev_hash = self._events[-1].entry_hash if self._events else GENESIS_HASH
            ts = time.time() if timestamp is None else float(timestamp)
            draft = AuditEvent(
                seq=seq,
                timestamp=ts,
                actor=actor,
                action=action,
                resource=resource,
                outcome=outcome,
                prev_hash=prev_hash,
                entry_hash="",
                details=dict(details) if details else {},
            )
            digest = draft.compute_hash(hmac_key=self._hmac_key)
            event = AuditEvent(
                seq=draft.seq,
                timestamp=draft.timestamp,
                actor=draft.actor,
                action=draft.action,
                resource=draft.resource,
                outcome=draft.outcome,
                prev_hash=draft.prev_hash,
                entry_hash=digest,
                details=draft.details,
            )
            self._events.append(event)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
            return event

    def entries(self) -> list[AuditEvent]:
        """Return a snapshot copy of all recorded audit events."""
        with self._lock:
            return list(self._events)

    def query(
        self,
        *,
        actor: str | None = None,
        action: str | None = None,
        outcome: str | None = None,
        since: float | None = None,
    ) -> list[AuditEvent]:
        """Filter recorded audit events by optional actor/action/outcome/time bounds."""
        with self._lock:
            result: list[AuditEvent] = []
            for event in self._events:
                if actor is not None and event.actor != actor:
                    continue
                if action is not None and event.action != action:
                    continue
                if outcome is not None and event.outcome != outcome:
                    continue
                if since is not None and event.timestamp < since:
                    continue
                result.append(event)
            return result

    def verify(self) -> AuditVerificationResult:
        """Verify sequence numbering, link hashes, and per-entry digests."""
        with self._lock:
            expected_prev = GENESIS_HASH
            for expected_seq, event in enumerate(self._events, start=1):
                if event.seq != expected_seq:
                    return AuditVerificationResult(
                        valid=False,
                        checked_count=expected_seq,
                        broken_at_seq=event.seq,
                        reason=f"Sequence gap: expected {expected_seq}, got {event.seq}",
                    )
                if event.prev_hash != expected_prev:
                    return AuditVerificationResult(
                        valid=False,
                        checked_count=expected_seq,
                        broken_at_seq=event.seq,
                        reason="prev_hash does not match preceding entry_hash",
                    )
                recomputed = event.compute_hash(hmac_key=self._hmac_key)
                if not hmac.compare_digest(recomputed, event.entry_hash):
                    return AuditVerificationResult(
                        valid=False,
                        checked_count=expected_seq,
                        broken_at_seq=event.seq,
                        reason="entry_hash digest mismatch (tampering detected)",
                    )
                expected_prev = event.entry_hash
            return AuditVerificationResult(
                valid=True,
                checked_count=len(self._events),
                reason="Audit chain verified",
            )

    def export_jsonl(self, destination: Path) -> Path:
        """Write all audit events as newline-delimited JSON."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            lines = [json.dumps(e.to_dict(), sort_keys=True) for e in self._events]
        dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return dest
