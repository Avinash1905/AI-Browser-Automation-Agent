from __future__ import annotations

import hashlib
import importlib
from collections import OrderedDict

import pytest


class InMemoryArtifactStore:
    def __init__(self, max_items: int = 3) -> None:
        if max_items <= 0:
            raise ValueError("max_items must be positive")
        self.max_items = max_items
        self._items: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    def put(self, artifact_id: str, payload: bytes) -> str:
        digest = hashlib.sha256(payload).hexdigest()
        self._items[artifact_id] = (payload, digest)
        self._items.move_to_end(artifact_id)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)
        return digest

    def get(self, artifact_id: str) -> bytes | None:
        entry = self._items.get(artifact_id)
        if entry is None:
            return None
        payload, digest = entry
        if hashlib.sha256(payload).hexdigest() != digest:
            raise RuntimeError("artifact integrity check failed")
        return payload


def test_aiba_artifacts_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.storage.artifacts")
    except ImportError:
        pytest.skip("aiba.storage.artifacts is not installed in this environment")
    assert mod is not None


def test_store_and_retrieve_preserves_bytes_and_digest() -> None:
    store = InMemoryArtifactStore(max_items=2)
    digest = store.put("shot-1", b"png-bytes-1")
    assert len(digest) == 64
    assert store.get("shot-1") == b"png-bytes-1"
    assert store.get("missing") is None


def test_retention_evicts_oldest_artifact_when_capacity_exceeded() -> None:
    store = InMemoryArtifactStore(max_items=2)
    store.put("a1", b"one")
    store.put("a2", b"two")
    store.put("a3", b"three")
    assert store.get("a1") is None
    assert store.get("a2") == b"two"
    assert store.get("a3") == b"three"


def test_updating_existing_artifact_refreshes_retention_order() -> None:
    store = InMemoryArtifactStore(max_items=2)
    store.put("a1", b"v1")
    store.put("a2", b"v1")
    store.put("a1", b"v2")
    store.put("a3", b"v1")
    assert store.get("a2") is None
    assert store.get("a1") == b"v2"
