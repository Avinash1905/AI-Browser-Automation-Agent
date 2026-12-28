"""Browser session, task execution, trace, and approval routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from aiba.api.app import InMemoryStore
from aiba.api.schemas import (
    ApprovalDecisionRequest,
    BrowserSessionCreateRequest,
    NavigateRequest,
    TaskCreateRequest,
)

try:  # pragma: no cover - optional dependency
    from fastapi import APIRouter

    ROUTES_FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    APIRouter = None  # type: ignore[assignment,misc]
    ROUTES_FASTAPI_AVAILABLE = False

HIGH_RISK_KEYWORDS = frozenset({"delete", "purchase", "checkout", "transfer", "drop", "pay", "submit order"})


def _utc_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Only absolute http/https URLs are allowed, got: {url!r}")
    return url.strip()


def _is_high_risk_goal(goal: str) -> bool:
    lowered = goal.lower()
    return any(keyword in lowered for keyword in HIGH_RISK_KEYWORDS)


class SessionTaskService:
    """Framework-agnostic service managing browser sessions, tasks, and approvals."""

    def __init__(self, store: InMemoryStore) -> None:
        self._store = store

    def create_session(self, payload: BrowserSessionCreateRequest | dict[str, Any]) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        start_url = data.get("start_url")
        if start_url:
            start_url = _validate_url(str(start_url))
        now = _utc_iso()
        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        record = {
            "session_id": session_id,
            "status": "ready",
            "browser_type": str(data.get("browser_type", "chromium")),
            "headless": bool(data.get("headless", True)),
            "viewport_width": int(data.get("viewport_width", 1280)),
            "viewport_height": int(data.get("viewport_height", 720)),
            "current_url": start_url,
            "title": "" if not start_url else f"Page @ {urlparse(start_url).netloc}",
            "created_at": now,
            "updated_at": now,
            "metadata": dict(data.get("metadata") or {}),
        }
        with self._store.lock:
            self._store.sessions[session_id] = record
        return dict(record)

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._store.lock:
            return [dict(item) for item in self._store.sessions.values()]

    def get_session(self, session_id: str) -> dict[str, Any]:
        with self._store.lock:
            if session_id not in self._store.sessions:
                raise KeyError(f"Session {session_id!r} not found.")
            return dict(self._store.sessions[session_id])

    def navigate_session(self, session_id: str, payload: NavigateRequest | dict[str, Any]) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        url = _validate_url(str(data["url"]))
        with self._store.lock:
            if session_id not in self._store.sessions:
                raise KeyError(f"Session {session_id!r} not found.")
            record = self._store.sessions[session_id]
            if record["status"] == "closed":
                raise ValueError(f"Session {session_id!r} is closed.")
            record["current_url"] = url
            record["title"] = f"Page @ {urlparse(url).netloc}"
            record["updated_at"] = _utc_iso()
            return dict(record)

    def close_session(self, session_id: str) -> dict[str, Any]:
        with self._store.lock:
            if session_id not in self._store.sessions:
                raise KeyError(f"Session {session_id!r} not found.")
            record = self._store.sessions[session_id]
            record["status"] = "closed"
            record["updated_at"] = _utc_iso()
            return dict(record)

    def create_task(self, payload: TaskCreateRequest | dict[str, Any]) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        goal = str(data.get("goal", "")).strip()
        if not goal:
            raise ValueError("Task goal must be non-empty.")
        session_id = data.get("session_id")
        start_url = data.get("start_url")
        if start_url:
            start_url = _validate_url(str(start_url))

        now = _utc_iso()
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        requires_approval = bool(data.get("require_approval_for_high_risk", True)) and _is_high_risk_goal(goal)
        status = "awaiting_approval" if requires_approval else "running"

        with self._store.lock:
            if session_id is not None and session_id not in self._store.sessions:
                raise KeyError(f"Session {session_id!r} not found.")

            record: dict[str, Any] = {
                "task_id": task_id,
                "goal": goal,
                "session_id": session_id,
                "start_url": start_url,
                "status": status,
                "max_steps": int(data.get("max_steps", 50)),
                "step_count": 0,
                "requires_approval": requires_approval,
                "error": None,
                "created_at": now,
                "updated_at": now,
                "metadata": dict(data.get("metadata") or {}),
            }
            self._store.tasks[task_id] = record
            trace: list[dict[str, Any]] = []
            if start_url:
                trace.append(
                    {
                        "step_index": 0,
                        "action_type": "navigate",
                        "target": start_url,
                        "status": "succeeded" if not requires_approval else "pending",
                        "duration_ms": 12.4,
                        "healed": False,
                        "error": None,
                        "timestamp": now,
                    }
                )
            for idx, step in enumerate(data.get("planned_actions") or [], start=len(trace)):
                trace.append(
                    {
                        "step_index": idx,
                        "action_type": str(step.get("action_type", "noop")),
                        "target": step.get("target"),
                        "status": "pending",
                        "duration_ms": 0.0,
                        "healed": False,
                        "error": None,
                        "timestamp": now,
                    }
                )
            record["step_count"] = len(trace)
            self._store.traces[task_id] = trace

            if requires_approval:
                approval_id = f"appr_{uuid.uuid4().hex[:10]}"
                self._store.approvals[approval_id] = {
                    "approval_id": approval_id,
                    "task_id": task_id,
                    "action_type": "high_risk_goal",
                    "target": start_url,
                    "risk_level": "high",
                    "reason": f"Goal matched high-risk safeguard policy: {goal}",
                    "status": "pending",
                    "reviewer": None,
                    "comment": "",
                    "created_at": now,
                    "decided_at": None,
                }
        return dict(record)

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._store.lock:
            return [dict(item) for item in self._store.tasks.values()]

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._store.lock:
            if task_id not in self._store.tasks:
                raise KeyError(f"Task {task_id!r} not found.")
            return dict(self._store.tasks[task_id])

    def get_trace(self, task_id: str) -> list[dict[str, Any]]:
        with self._store.lock:
            if task_id not in self._store.tasks:
                raise KeyError(f"Task {task_id!r} not found.")
            return [dict(step) for step in self._store.traces.get(task_id, [])]

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        with self._store.lock:
            if task_id not in self._store.tasks:
                raise KeyError(f"Task {task_id!r} not found.")
            record = self._store.tasks[task_id]
            if record["status"] in {"succeeded", "failed"}:
                raise ValueError(f"Cannot cancel completed task {task_id!r}.")
            record["status"] = "cancelled"
            record["updated_at"] = _utc_iso()
            return dict(record)

    def list_approvals(self, *, status: str | None = None) -> list[dict[str, Any]]:
        with self._store.lock:
            items = list(self._store.approvals.values())
            if status is not None:
                items = [item for item in items if item.get("status") == status]
            return [dict(item) for item in items]

    def decide_approval(
        self,
        approval_id: str,
        payload: ApprovalDecisionRequest | dict[str, Any],
    ) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        decision = str(data["decision"])
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be 'approved' or 'rejected'.")
        now = _utc_iso()
        with self._store.lock:
            if approval_id not in self._store.approvals:
                raise KeyError(f"Approval {approval_id!r} not found.")
            item = self._store.approvals[approval_id]
            if item["status"] != "pending":
                raise ValueError(f"Approval {approval_id!r} already decided as {item['status']!r}.")
            item["status"] = decision
            item["reviewer"] = str(data.get("reviewer", "operator"))
            item["comment"] = str(data.get("comment", ""))
            item["decided_at"] = now
            task = self._store.tasks.get(item["task_id"])
            if task is not None and task["status"] == "awaiting_approval":
                task["status"] = "running" if decision == "approved" else "cancelled"
                task["updated_at"] = now
            return dict(item)


def create_router(store: InMemoryStore, prefix: str = "/api/v1") -> Any:
    """Create a FastAPI router for sessions, tasks, traces, and approvals."""
    if not ROUTES_FASTAPI_AVAILABLE:
        return None

    service = SessionTaskService(store)
    router = APIRouter(prefix=prefix, tags=["sessions-tasks"])

    @router.post("/sessions", status_code=201)
    async def create_session(payload: BrowserSessionCreateRequest) -> dict[str, Any]:
        return service.create_session(payload)

    @router.get("/sessions")
    async def list_sessions() -> dict[str, Any]:
        items = service.list_sessions()
        return {"items": items, "total": len(items)}

    @router.get("/sessions/{session_id}")
    async def get_session(session_id: str) -> dict[str, Any]:
        return service.get_session(session_id)

    @router.post("/sessions/{session_id}/navigate")
    async def navigate_session(session_id: str, payload: NavigateRequest) -> dict[str, Any]:
        return service.navigate_session(session_id, payload)

    @router.delete("/sessions/{session_id}")
    async def close_session(session_id: str) -> dict[str, Any]:
        return service.close_session(session_id)

    @router.post("/tasks", status_code=201)
    async def create_task(payload: TaskCreateRequest) -> dict[str, Any]:
        return service.create_task(payload)

    @router.get("/tasks")
    async def list_tasks() -> dict[str, Any]:
        items = service.list_tasks()
        return {"items": items, "total": len(items)}

    @router.get("/tasks/{task_id}")
    async def get_task(task_id: str) -> dict[str, Any]:
        return service.get_task(task_id)

    @router.get("/tasks/{task_id}/trace")
    async def get_task_trace(task_id: str) -> dict[str, Any]:
        items = service.get_trace(task_id)
        return {"task_id": task_id, "items": items, "total": len(items)}

    @router.post("/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str) -> dict[str, Any]:
        return service.cancel_task(task_id)

    @router.get("/approvals")
    async def list_approvals(status: str | None = None) -> dict[str, Any]:
        items = service.list_approvals(status=status)
        return {"items": items, "total": len(items)}

    @router.post("/approvals/{approval_id}/decision")
    async def decide_approval(approval_id: str, payload: ApprovalDecisionRequest) -> dict[str, Any]:
        return service.decide_approval(approval_id, payload)

    return router
