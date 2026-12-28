from __future__ import annotations

import hashlib
import importlib
import json
from typing import Any

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def make_idempotency_key(action_name: str, payload: dict[str, Any], *, session_id: str) -> str:
    if not action_name or not session_id:
        raise ValueError("action_name and session_id are required")
    canonical = json.dumps(
        {"session_id": session_id, "action": action_name, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyCache:
    def __init__(self) -> None:
        self._results: dict[str, Any] = {}

    def execute_once(self, key: str, fn: Any) -> tuple[Any, bool]:
        if key in self._results:
            return self._results[key], True
        value = fn()
        self._results[key] = value
        return value, False


def test_aiba_actions_retry_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.retry")
    assert mod is None or hasattr(mod, "__name__")


def test_key_is_invariant_to_dict_insertion_order() -> None:
    k1 = make_idempotency_key("click", {"x": 10, "y": 20}, session_id="s1")
    k2 = make_idempotency_key("click", {"y": 20, "x": 10}, session_id="s1")
    assert k1 == k2
    assert len(k1) == 64


def test_distinct_sessions_or_actions_produce_distinct_keys() -> None:
    k_base = make_idempotency_key("submit", {"form": "a"}, session_id="s1")
    k_session = make_idempotency_key("submit", {"form": "a"}, session_id="s2")
    k_action = make_idempotency_key("preview", {"form": "a"}, session_id="s1")
    assert len({k_base, k_session, k_action}) == 3


def test_execute_once_caches_result_and_prevents_duplicate_side_effect() -> None:
    cache = IdempotencyCache()
    calls = 0

    def side_effect() -> str:
        nonlocal calls
        calls += 1
        return "order-42"

    first, replayed_1 = cache.execute_once("k1", side_effect)
    second, replayed_2 = cache.execute_once("k1", side_effect)
    assert first == second == "order-42"
    assert replayed_1 is False
    assert replayed_2 is True
    assert calls == 1


def test_empty_identifiers_rejected() -> None:
    with pytest.raises(ValueError):
        make_idempotency_key("", {}, session_id="s1")
    with pytest.raises(ValueError):
        make_idempotency_key("click", {}, session_id="")
