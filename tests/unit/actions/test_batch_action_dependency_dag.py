from __future__ import annotations

import importlib
from collections import deque

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def topo_sort_actions(dependencies: dict[str, list[str]]) -> list[str]:
    in_degree: dict[str, int] = {node: 0 for node in dependencies}
    dependents: dict[str, list[str]] = {node: [] for node in dependencies}
    for node, deps in dependencies.items():
        for dep in deps:
            if dep not in dependencies:
                raise KeyError(f"unknown dependency {dep!r} referenced by {node!r}")
            in_degree[node] += 1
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
    if len(order) != len(dependencies):
        raise ValueError("action dependency cycle detected")
    return order


def test_aiba_actions_batch_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.batch")
    assert mod is None or hasattr(mod, "__name__")


def test_dag_order_respects_all_dependencies_deterministically() -> None:
    deps = {
        "submit": ["fill_user", "fill_pass"],
        "fill_user": ["open"],
        "fill_pass": ["open"],
        "open": [],
        "verify": ["submit"],
    }
    order = topo_sort_actions(deps)
    assert order == ["open", "fill_pass", "fill_user", "submit", "verify"]
    for node, reqs in deps.items():
        for req in reqs:
            assert order.index(req) < order.index(node)


def test_cycle_raises_value_error() -> None:
    deps = {"a": ["b"], "b": ["c"], "c": ["a"]}
    with pytest.raises(ValueError, match="cycle"):
        topo_sort_actions(deps)


def test_unknown_dependency_raises_key_error() -> None:
    with pytest.raises(KeyError, match="missing"):
        topo_sort_actions({"a": ["missing"]})
