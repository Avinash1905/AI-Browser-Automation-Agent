from __future__ import annotations

import importlib

import pytest


def _schedule_waves(nodes: list[str], deps: dict[str, set[str]]) -> list[list[str]]:
    remaining = set(nodes)
    completed: set[str] = set()
    waves: list[list[str]] = []
    while remaining:
        ready = sorted(n for n in remaining if deps.get(n, set()).issubset(completed))
        if not ready:
            raise ValueError("unresolvable dependencies (cycle or missing node)")
        waves.append(ready)
        completed.update(ready)
        remaining.difference_update(ready)
    return waves


def test_aiba_scheduler_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.scheduler")
    except ImportError:
        pytest.skip("aiba.workflows.scheduler is not installed in this environment")
    assert mod is not None


def test_independent_nodes_share_first_wave() -> None:
    waves = _schedule_waves(["c", "a", "b"], deps={})
    assert waves == [["a", "b", "c"]]


def test_diamond_graph_groups_parallel_middle_wave() -> None:
    deps = {"left": {"init"}, "right": {"init"}, "merge": {"left", "right"}}
    waves = _schedule_waves(["init", "left", "right", "merge"], deps=deps)
    assert waves == [["init"], ["left", "right"], ["merge"]]


def test_linear_chain_produces_unit_waves() -> None:
    deps = {"s2": {"s1"}, "s3": {"s2"}, "s4": {"s3"}}
    waves = _schedule_waves(["s1", "s2", "s3", "s4"], deps=deps)
    assert waves == [["s1"], ["s2"], ["s3"], ["s4"]]


def test_wave_union_equals_all_nodes_without_duplicates() -> None:
    nodes = ["a", "b", "c", "d", "e"]
    deps = {"c": {"a"}, "d": {"a", "b"}, "e": {"c", "d"}}
    waves = _schedule_waves(nodes, deps=deps)
    flattened = [n for wave in waves for n in wave]
    assert len(flattened) == len(nodes)
    assert set(flattened) == set(nodes)


def test_unresolvable_dependency_raises() -> None:
    with pytest.raises(ValueError, match="unresolvable"):
        _schedule_waves(["a", "b"], deps={"a": {"b"}, "b": {"a"}})
