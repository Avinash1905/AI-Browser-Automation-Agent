"""Directed Acyclic Graph (DAG) workflow scheduler and parallel executor."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Any, Callable


class DagCycleError(ValueError):
    """Raised when a workflow DAG contains a dependency cycle."""


class NodeStatus(str, Enum):
    """Execution lifecycle state for a single DAG node."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(slots=True)
class DagNode:
    """Single executable unit with explicit upstream dependencies."""

    node_id: str
    handler: Callable[[dict[str, Any]], Any]
    depends_on: tuple[str, ...] = ()
    retries: int = 0
    condition: Callable[[dict[str, Any]], bool] | None = None

    def __post_init__(self) -> None:
        if not self.node_id:
            raise ValueError("node_id must not be empty")
        if self.retries < 0:
            raise ValueError("retries must be non-negative")


@dataclass(frozen=True, slots=True)
class DagNodeResult:
    """Outcome captured after running or skipping a DAG node."""

    node_id: str
    status: NodeStatus
    attempts: int
    duration_s: float
    value: Any = None
    error: str | None = None


@dataclass(slots=True)
class DagRunResult:
    """Summary of a full DAG execution pass."""

    results: dict[str, DagNodeResult] = field(default_factory=dict)
    total_duration_s: float = 0.0

    @property
    def succeeded(self) -> bool:
        """Return ``True`` when no node ended in :attr:`NodeStatus.FAILED`."""
        return all(r.status is not NodeStatus.FAILED for r in self.results.values())

    def values(self) -> dict[str, Any]:
        """Return output values for every succeeded node."""
        return {
            nid: res.value
            for nid, res in self.results.items()
            if res.status is NodeStatus.SUCCEEDED
        }


class WorkflowDAG:
    """Validates and executes :class:`DagNode` graphs in topological waves."""

    def __init__(self) -> None:
        self._nodes: dict[str, DagNode] = {}

    def add_node(self, node: DagNode) -> None:
        """Register a node in the DAG."""
        if node.node_id in self._nodes:
            raise ValueError(f"Duplicate DAG node_id: {node.node_id}")
        self._nodes[node.node_id] = node

    def _validate_edges(self) -> tuple[dict[str, list[str]], dict[str, int]]:
        """Validate dependency references and build adjacency + in-degree maps."""
        dependents: dict[str, list[str]] = {nid: [] for nid in self._nodes}
        in_degree: dict[str, int] = {nid: 0 for nid in self._nodes}
        for nid, node in self._nodes.items():
            for dep in node.depends_on:
                if dep not in self._nodes:
                    raise KeyError(f"Node '{nid}' depends on unknown node '{dep}'")
                if dep == nid:
                    raise DagCycleError(f"Self-cycle detected on node '{nid}'")
                dependents[dep].append(nid)
                in_degree[nid] += 1
        return dependents, in_degree

    def execution_waves(self) -> list[list[str]]:
        """Compute topological waves of nodes that can run concurrently."""
        dependents, in_degree = self._validate_edges()
        queue = deque(sorted(nid for nid, deg in in_degree.items() if deg == 0))
        waves: list[list[str]] = []
        visited = 0

        while queue:
            wave = list(queue)
            queue.clear()
            waves.append(wave)
            next_ready: list[str] = []
            for nid in wave:
                visited += 1
                for child in dependents[nid]:
                    in_degree[child] -= 1
                    if in_degree[child] == 0:
                        next_ready.append(child)
            queue.extend(sorted(next_ready))

        if visited != len(self._nodes):
            remaining = sorted(nid for nid, deg in in_degree.items() if deg > 0)
            raise DagCycleError(f"Cycle detected involving nodes: {remaining}")
        return waves

    def topological_order(self) -> list[str]:
        """Return a flattened deterministic topological ordering of node IDs."""
        order: list[str] = []
        for wave in self.execution_waves():
            order.extend(wave)
        return order

    def _run_node(self, node: DagNode, outputs: dict[str, Any]) -> DagNodeResult:
        start = time.monotonic()
        if node.condition is not None:
            try:
                should_run = bool(node.condition(outputs))
            except Exception as exc:  # noqa: BLE001
                return DagNodeResult(
                    node_id=node.node_id,
                    status=NodeStatus.FAILED,
                    attempts=0,
                    duration_s=time.monotonic() - start,
                    error=f"ConditionError: {type(exc).__name__}: {exc}",
                )
            if not should_run:
                return DagNodeResult(
                    node_id=node.node_id,
                    status=NodeStatus.SKIPPED,
                    attempts=0,
                    duration_s=time.monotonic() - start,
                )

        attempts = 0
        last_error: str | None = None
        while attempts <= node.retries:
            attempts += 1
            try:
                val = node.handler(dict(outputs))
                return DagNodeResult(
                    node_id=node.node_id,
                    status=NodeStatus.SUCCEEDED,
                    attempts=attempts,
                    duration_s=time.monotonic() - start,
                    value=val,
                )
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {exc}"

        return DagNodeResult(
            node_id=node.node_id,
            status=NodeStatus.FAILED,
            attempts=attempts,
            duration_s=time.monotonic() - start,
            error=last_error,
        )

    def execute(
        self,
        *,
        max_workers: int = 4,
        skip_on_upstream_failure: bool = True,
        initial_context: dict[str, Any] | None = None,
    ) -> DagRunResult:
        """Execute all waves using up to ``max_workers`` concurrent threads."""
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        waves = self.execution_waves()
        run_start = time.monotonic()
        results: dict[str, DagNodeResult] = {}
        shared_outputs: dict[str, Any] = dict(initial_context) if initial_context else {}

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for wave in waves:
                runnable: list[DagNode] = []
                for nid in wave:
                    node = self._nodes[nid]
                    if skip_on_upstream_failure and any(
                        results[dep].status in (NodeStatus.FAILED, NodeStatus.SKIPPED)
                        for dep in node.depends_on
                    ):
                        results[nid] = DagNodeResult(
                            node_id=nid,
                            status=NodeStatus.SKIPPED,
                            attempts=0,
                            duration_s=0.0,
                            error="Upstream dependency failed or skipped",
                        )
                    else:
                        runnable.append(node)

                if not runnable:
                    continue
                futures = {
                    pool.submit(self._run_node, node, shared_outputs): node.node_id
                    for node in runnable
                }
                for future in as_completed(futures):
                    res = future.result()
                    results[res.node_id] = res
                    if res.status is NodeStatus.SUCCEEDED:
                        shared_outputs[res.node_id] = res.value

        return DagRunResult(
            results=results,
            total_duration_s=time.monotonic() - run_start,
        )
