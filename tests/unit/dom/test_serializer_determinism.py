from __future__ import annotations

import hashlib
import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class DomItem:
    node_id: str
    score: float
    text: str


def canonical_prune(items: list[DomItem], limit: int) -> list[DomItem]:
    if limit < 0:
        raise ValueError("limit must be non-negative")
    ranked = sorted(items, key=lambda it: (-round(it.score, 6), it.node_id, it.text))
    return ranked[:limit]


def digest_selection(items: list[DomItem]) -> str:
    payload = "\n".join(f"{it.node_id}:{it.score:.6f}:{it.text}" for it in items)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.serializer")
    except ImportError:
        pytest.skip("aiba.dom.serializer is not importable in this environment")
    assert mod is not None


def test_pruning_is_invariant_under_input_permutations() -> None:
    a = [
        DomItem("n3", 0.75, "Pricing"),
        DomItem("n1", 0.75, "Docs"),
        DomItem("n2", 0.90, "Sign In"),
        DomItem("n4", 0.50, "Footer"),
    ]
    b = list(reversed(a))
    c = [a[2], a[0], a[3], a[1]]
    out_a = canonical_prune(a, 3)
    out_b = canonical_prune(b, 3)
    out_c = canonical_prune(c, 3)
    assert out_a == out_b == out_c
    assert digest_selection(out_a) == digest_selection(out_b) == digest_selection(out_c)
    assert [it.node_id for it in out_a] == ["n2", "n1", "n3"]


def test_limit_exceeding_length_keeps_all_sorted_items() -> None:
    items = [DomItem("b", 0.5, "B"), DomItem("a", 0.5, "A")]
    assert [it.node_id for it in canonical_prune(items, 10)] == ["a", "b"]


def test_limit_zero_and_negative_budget() -> None:
    assert canonical_prune([DomItem("a", 1.0, "X")], 0) == []
    with pytest.raises(ValueError, match="non-negative"):
        canonical_prune([], -2)
