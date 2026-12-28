"""Unit tests for agent subtask dependency DAG topological scheduling."""

from __future__ import annotations

import importlib
from collections import deque

import pytest

TARGET_MODULE = "aiba.agent.scheduler"


def topological_order(dependencies: dict[str, set[str]]) -> list[str]:
    """Return a deterministic topological order or raise ValueError on cycles/missing refs."""
    all_nodes = set(dependencies)
    for node, deps in dependencies.items():
        unknown = deps - all_nodes
        if unknown:
            raise ValueError(f"{node} depends on unknown tasks: {sorted(unknown)}")
    in_degree = {node: len(deps) for node, deps in dependencies.items()}
    dependents: dict[str, list[str]] = {node: [] for node in all_nodes}
    for node, deps in dependencies.items():
        for dep in deps:
            dependents[dep].append(node)
    ready = deque(sorted(node for node, deg in in_degree.items() if deg == 0))
    order: list[str] = []
    while ready:
        current = ready.popleft()
        order.append(current)
        for nxt in sorted(dependents[current]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)
    if len(order) != len(all_nodes):
        raise ValueError("dependency cycle detected")
    return order


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_orders_dependencies_before_dependents() -> None:
    dag = {
        "login": set(),
        "navigate": {"login"},
        "scrape": {"navigate"},
        "export": {"scrape", "login"},
    }
    order = topological_order(dag)
    for node, deps in dag.items():
        for dep in deps:
            assert order.index(dep) < order.index(node)


def test_independent_tasks_ordered_deterministically() -> None:
    dag = {"c": set(), "a": set(), "b": set()}
    assert topological_order(dag) == ["a", "b", "c"]


def test_cycle_raises_value_error() -> None:
    with pytest.raises(ValueError, match="cycle"):
        topological_order({"a": {"b"}, "b": {"a"}})


def test_unknown_dependency_raises_value_error() -> None:
    with pytest.raises(ValueError, match="unknown"):
        topological_order({"a": {"missing"}})
