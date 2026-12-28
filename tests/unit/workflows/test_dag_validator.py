from __future__ import annotations

import importlib
from collections import deque

import pytest


def _validate_dag(nodes: list[str], edges: list[tuple[str, str]]) -> list[str]:
    node_set = set(nodes)
    if len(node_set) != len(nodes):
        raise ValueError("duplicate node ids detected")
    if len(set(edges)) != len(edges):
        raise ValueError("duplicate edges detected")
    indegree = {n: 0 for n in nodes}
    adj: dict[str, list[str]] = {n: [] for n in nodes}
    for src, dst in edges:
        if src not in node_set or dst not in node_set:
            raise ValueError(f"unknown node reference: {src} -> {dst}")
        if src == dst:
            raise ValueError(f"self-loop detected on node {src}")
        adj[src].append(dst)
        indegree[dst] += 1

    queue = deque(sorted(n for n, deg in indegree.items() if deg == 0))
    order: list[str] = []
    while queue:
        curr = queue.popleft()
        order.append(curr)
        for nxt in sorted(adj[curr]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(nodes):
        raise ValueError("cycle detected in workflow DAG")
    return order


def test_aiba_dag_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.dag")
    except ImportError:
        pytest.skip("aiba.workflows.dag is not installed in this environment")
    assert mod is not None


def test_valid_dag_produces_topological_order() -> None:
    nodes = ["open", "login", "search", "extract"]
    edges = [("open", "login"), ("login", "search"), ("search", "extract")]
    assert _validate_dag(nodes, edges) == ["open", "login", "search", "extract"]


def test_cycle_is_rejected() -> None:
    with pytest.raises(ValueError, match="cycle"):
        _validate_dag(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])


def test_self_loop_is_rejected() -> None:
    with pytest.raises(ValueError, match="self-loop"):
        _validate_dag(["a"], [("a", "a")])


def test_unknown_edge_endpoint_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown node"):
        _validate_dag(["a"], [("a", "ghost")])


def test_duplicate_node_and_edge_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate node"):
        _validate_dag(["a", "a"], [])
    with pytest.raises(ValueError, match="duplicate edges"):
        _validate_dag(["a", "b"], [("a", "b"), ("a", "b")])


def test_every_edge_respects_output_position() -> None:
    nodes = ["start", "a", "b", "join"]
    edges = [("start", "a"), ("start", "b"), ("a", "join"), ("b", "join")]
    order = _validate_dag(nodes, edges)
    pos = {n: i for i, n in enumerate(order)}
    assert all(pos[u] < pos[v] for u, v in edges)
