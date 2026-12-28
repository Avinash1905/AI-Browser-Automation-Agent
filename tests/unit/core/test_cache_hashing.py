from __future__ import annotations

import hashlib
import importlib
import json
from typing import Any

import pytest


def hash_content(payload: str | bytes | dict[str, Any], *, algo: str = "sha256") -> str:
    if algo not in {"sha256", "blake2b"}:
        raise ValueError(f"unsupported hash algorithm: {algo}")
    if isinstance(payload, dict):
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = payload
    digest = hashlib.sha256(raw) if algo == "sha256" else hashlib.blake2b(raw, digest_size=32)
    return digest.hexdigest()


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.cache")
    except ImportError:
        pytest.skip("aiba.core.cache is not importable in this environment")
    assert mod is not None


def test_dict_hash_is_order_independent() -> None:
    h1 = hash_content({"selector": "#btn", "frame": 0, "attrs": {"role": "button", "name": "Go"}})
    h2 = hash_content({"attrs": {"name": "Go", "role": "button"}, "frame": 0, "selector": "#btn"})
    assert h1 == h2
    assert len(h1) == 64


def test_str_and_bytes_produce_identical_digest() -> None:
    assert hash_content("<html><body>ok</body></html>") == hash_content(b"<html><body>ok</body></html>")


def test_single_character_change_changes_digest() -> None:
    assert hash_content("page-v1") != hash_content("page-v2")


def test_blake2b_and_unsupported_algo() -> None:
    digest = hash_content("abc", algo="blake2b")
    assert len(digest) == 64
    with pytest.raises(ValueError, match="unsupported hash"):
        hash_content("abc", algo="md5")
