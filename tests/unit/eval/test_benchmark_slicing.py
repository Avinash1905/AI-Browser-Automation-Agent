from __future__ import annotations

import importlib
from collections import defaultdict
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class TaskItem:
    task_id: str
    category: str
    tags: frozenset[str]


def _filter_by_tags(items: list[TaskItem], required: set[str]) -> list[TaskItem]:
    return [item for item in items if required.issubset(item.tags)]


def _stratified_split(items: list[TaskItem], eval_ratio: float = 0.5) -> tuple[list[TaskItem], list[TaskItem]]:
    if not (0.0 < eval_ratio < 1.0):
        raise ValueError("eval_ratio must be strictly inside (0, 1)")
    grouped: dict[str, list[TaskItem]] = defaultdict(list)
    for item in sorted(items, key=lambda t: t.task_id):
        grouped[item.category].append(item)
    train: list[TaskItem] = []
    eval_set: list[TaskItem] = []
    for category in sorted(grouped):
        bucket = grouped[category]
        cut = max(1, round(len(bucket) * (1.0 - eval_ratio))) if len(bucket) > 1 else 1
        train.extend(bucket[:cut])
        eval_set.extend(bucket[cut:])
    return (train, eval_set)


def test_aiba_eval_slicing_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.slicing")
    except ImportError:
        pytest.skip("aiba.eval.slicing is not installed in this environment")
    assert mod is not None


def test_stratified_split_is_disjoint_and_exhaustive() -> None:
    items = [
        TaskItem(f"form-{i}", "forms", frozenset({"dom"})) for i in range(4)
    ] + [
        TaskItem(f"nav-{i}", "navigation", frozenset({"multi-tab"})) for i in range(4)
    ]
    train, eval_set = _stratified_split(items, eval_ratio=0.5)
    train_ids = {t.task_id for t in train}
    eval_ids = {t.task_id for t in eval_set}
    assert train_ids.isdisjoint(eval_ids)
    assert train_ids | eval_ids == {t.task_id for t in items}


def test_stratified_split_preserves_every_category() -> None:
    items = [
        TaskItem("a1", "auth", frozenset()),
        TaskItem("a2", "auth", frozenset()),
        TaskItem("c1", "checkout", frozenset()),
        TaskItem("c2", "checkout", frozenset()),
    ]
    train, eval_set = _stratified_split(items, eval_ratio=0.5)
    assert {t.category for t in train} == {"auth", "checkout"}
    assert {t.category for t in eval_set} == {"auth", "checkout"}


def test_tag_filter_requires_all_specified_tags() -> None:
    items = [
        TaskItem("t1", "forms", frozenset({"smoke", "fast"})),
        TaskItem("t2", "forms", frozenset({"smoke"})),
    ]
    assert [t.task_id for t in _filter_by_tags(items, {"smoke", "fast"})] == ["t1"]


def test_invalid_eval_ratio_raises() -> None:
    with pytest.raises(ValueError, match="eval_ratio"):
        _stratified_split([], eval_ratio=1.0)
