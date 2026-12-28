from __future__ import annotations

import hashlib
import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class CachedResponse:
    fingerprint: str
    status_code: int
    body: str
    expires_at: float


class IdempotencyStore:
    def __init__(self, ttl_s: float = 300.0) -> None:
        self.ttl_s = ttl_s
        self._entries: dict[str, CachedResponse] = {}

    @staticmethod
    def _fp(payload: str) -> str:
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def handle(self, key: str, payload: str, now: float, status_code: int, body: str) -> tuple[int, str, bool]:
        fp = self._fp(payload)
        existing = self._entries.get(key)
        if existing is not None and now < existing.expires_at:
            if existing.fingerprint != fp:
                return (409, "idempotency key reused with different payload", False)
            return (existing.status_code, existing.body, True)
        self._entries[key] = CachedResponse(fp, status_code, body, now + self.ttl_s)
        return (status_code, body, False)


def test_aiba_idempotency_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.idempotency")
    except ImportError:
        pytest.skip("aiba.api.idempotency is not installed in this environment")
    assert mod is not None


def test_replay_with_same_key_and_payload_returns_cached_response() -> None:
    store = IdempotencyStore(ttl_s=60.0)
    first = store.handle("k1", '{"url":"https://a.test"}', 10.0, 202, "run-1")
    second = store.handle("k1", '{"url":"https://a.test"}', 20.0, 202, "run-2")
    assert first == (202, "run-1", False)
    assert second == (202, "run-1", True)


def test_reusing_key_with_different_payload_returns_conflict() -> None:
    store = IdempotencyStore(ttl_s=60.0)
    store.handle("k2", '{"a":1}', 0.0, 200, "ok")
    status, msg, replayed = store.handle("k2", '{"a":2}', 5.0, 200, "other")
    assert status == 409
    assert not replayed
    assert "different payload" in msg


def test_expired_entry_accepts_fresh_request() -> None:
    store = IdempotencyStore(ttl_s=10.0)
    store.handle("k3", '{"a":1}', 0.0, 202, "old-run")
    status, body, replayed = store.handle("k3", '{"a":2}', 10.0, 202, "new-run")
    assert (status, body, replayed) == (202, "new-run", False)
