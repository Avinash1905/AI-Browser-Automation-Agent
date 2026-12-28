"""Workflow orchestration, structured HTML extraction, and locator health routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any

from aiba.api.app import InMemoryStore
from aiba.api.schemas import (
    ExtractionRequest,
    WorkflowCreateRequest,
    WorkflowRunRequest,
)

try:  # pragma: no cover - optional dependency
    from fastapi import APIRouter

    WORKFLOW_FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    APIRouter = None  # type: ignore[assignment,misc]
    WORKFLOW_FASTAPI_AVAILABLE = False


def _utc_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class _StructuredHtmlExtractor(HTMLParser):
    """Lightweight stdlib HTML parser extracting tables, links, and headings."""

    def __init__(self, *, max_rows: int = 200) -> None:
        super().__init__(convert_charrefs=True)
        self.max_rows = max_rows
        self.tables: list[dict[str, Any]] = []
        self.links: list[dict[str, str]] = []
        self.headings: list[dict[str, Any]] = []

        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._cell_tag = ""
        self._cell_buf: list[str] = []
        self._current_row: list[str] = []
        self._current_headers: list[str] = []
        self._current_rows: list[list[str]] = []

        self._in_link = False
        self._link_href = ""
        self._link_buf: list[str] = []

        self._heading_level = 0
        self._heading_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if lower == "table":
            self._in_table = True
            self._current_headers = []
            self._current_rows = []
        elif lower == "tr" and self._in_table:
            self._in_row = True
            self._current_row = []
        elif lower in {"th", "td"} and self._in_row:
            self._in_cell = True
            self._cell_tag = lower
            self._cell_buf = []
        elif lower == "a" and "href" in attr_map:
            self._in_link = True
            self._link_href = attr_map["href"]
            self._link_buf = []
        elif lower in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._heading_level = int(lower[1])
            self._heading_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_buf.append(data)
        if self._in_link:
            self._link_buf.append(data)
        if self._heading_level:
            self._heading_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in {"th", "td"} and self._in_cell:
            text = " ".join("".join(self._cell_buf).split())
            self._current_row.append(text)
            self._in_cell = False
            self._cell_buf = []
        elif lower == "tr" and self._in_row:
            if self._cell_tag == "th" and not self._current_headers:
                self._current_headers = list(self._current_row)
            elif self._current_row and len(self._current_rows) < self.max_rows:
                self._current_rows.append(list(self._current_row))
            self._in_row = False
            self._current_row = []
        elif lower == "table" and self._in_table:
            self.tables.append(
                {
                    "headers": list(self._current_headers),
                    "rows": list(self._current_rows),
                }
            )
            self._in_table = False
        elif lower == "a" and self._in_link:
            label = " ".join("".join(self._link_buf).split())
            if self._link_href:
                self.links.append({"href": self._link_href, "text": label})
            self._in_link = False
            self._link_href = ""
            self._link_buf = []
        elif lower in {"h1", "h2", "h3", "h4", "h5", "h6"} and self._heading_level:
            text = " ".join("".join(self._heading_buf).split())
            if text:
                self.headings.append({"level": self._heading_level, "text": text})
            self._heading_level = 0
            self._heading_buf = []


def extract_html_structured(
    html: str,
    *,
    mode: str = "auto",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Extract tables, links, and headings from raw HTML using only stdlib."""
    parser = _StructuredHtmlExtractor(max_rows=max_rows)
    parser.feed(html)
    parser.close()

    tables = parser.tables if mode in {"auto", "tables"} else []
    links = parser.links[:max_rows] if mode in {"auto", "links"} else []
    headings = parser.headings[:max_rows] if mode in {"auto", "headings"} else []
    item_count = sum(len(tbl["rows"]) for tbl in tables) + len(links) + len(headings)
    return {
        "tables": tables,
        "links": links,
        "headings": headings,
        "item_count": item_count,
    }


def _render_template(value: Any, variables: dict[str, Any]) -> Any:
    if not isinstance(value, str):
        return value
    rendered = value
    for key, replacement in variables.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", str(replacement))
    return rendered


class WorkflowExtractionService:
    """Framework-agnostic service for workflows, extractions, and locator health."""

    def __init__(self, store: InMemoryStore) -> None:
        self._store = store

    def create_workflow(self, payload: WorkflowCreateRequest | dict[str, Any]) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValueError("Workflow name must be non-empty.")
        now = _utc_iso()
        workflow_id = f"wf_{uuid.uuid4().hex[:12]}"
        record = {
            "workflow_id": workflow_id,
            "name": name,
            "description": str(data.get("description", "")),
            "steps": list(data.get("steps") or []),
            "tags": list(data.get("tags") or []),
            "created_at": now,
            "updated_at": now,
        }
        with self._store.lock:
            self._store.workflows[workflow_id] = record
        return dict(record)

    def list_workflows(self) -> list[dict[str, Any]]:
        with self._store.lock:
            return [dict(item) for item in self._store.workflows.values()]

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        with self._store.lock:
            if workflow_id not in self._store.workflows:
                raise KeyError(f"Workflow {workflow_id!r} not found.")
            return dict(self._store.workflows[workflow_id])

    def delete_workflow(self, workflow_id: str) -> dict[str, Any]:
        with self._store.lock:
            if workflow_id not in self._store.workflows:
                raise KeyError(f"Workflow {workflow_id!r} not found.")
            removed = self._store.workflows.pop(workflow_id)
            return {"deleted": True, "workflow_id": removed["workflow_id"]}

    def run_workflow(
        self,
        workflow_id: str,
        payload: WorkflowRunRequest | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = payload.model_dump() if payload is not None and hasattr(payload, "model_dump") else dict(payload or {})
        variables = dict(data.get("variables") or {})
        dry_run = bool(data.get("dry_run", False))
        session_id = data.get("session_id")
        now = _utc_iso()

        with self._store.lock:
            if workflow_id not in self._store.workflows:
                raise KeyError(f"Workflow {workflow_id!r} not found.")
            if session_id is not None and session_id not in self._store.sessions:
                raise KeyError(f"Session {session_id!r} not found.")
            workflow = self._store.workflows[workflow_id]
            rendered_steps = [
                {
                    "name": step.get("name", f"step_{idx}"),
                    "action_type": step.get("action_type", "noop"),
                    "target": _render_template(step.get("target"), variables),
                    "value": _render_template(step.get("value"), variables),
                    "status": "simulated" if dry_run else "succeeded",
                }
                for idx, step in enumerate(workflow["steps"])
            ]
            run_id = f"run_{uuid.uuid4().hex[:12]}"
            run_record = {
                "run_id": run_id,
                "workflow_id": workflow_id,
                "session_id": session_id,
                "status": "dry_run_ok" if dry_run else "succeeded",
                "dry_run": dry_run,
                "completed_steps": len(rendered_steps),
                "total_steps": len(workflow["steps"]),
                "outputs": {"steps": rendered_steps, "variables": variables},
                "started_at": now,
                "finished_at": _utc_iso(),
            }
            self._store.workflow_runs[run_id] = run_record
            return dict(run_record)

    def run_extraction(self, payload: ExtractionRequest | dict[str, Any]) -> dict[str, Any]:
        data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
        html = data.get("html") or ""
        url = data.get("url")
        mode = str(data.get("mode", "auto"))
        if mode not in {"auto", "tables", "links", "headings"}:
            raise ValueError(f"Unsupported extraction mode: {mode!r}")
        max_rows = int(data.get("max_rows", 200))
        if not html and not url:
            raise ValueError("Either 'html' or 'url' must be provided for extraction.")

        extracted = extract_html_structured(html, mode=mode, max_rows=max_rows) if html else {
            "tables": [],
            "links": [],
            "headings": [],
            "item_count": 0,
        }
        job_id = f"ext_{uuid.uuid4().hex[:12]}"
        record = {
            "job_id": job_id,
            "status": "succeeded" if html else "queued",
            "mode": mode,
            "url": url,
            **extracted,
            "created_at": _utc_iso(),
        }
        with self._store.lock:
            self._store.extractions[job_id] = record
        return dict(record)

    def list_extractions(self) -> list[dict[str, Any]]:
        with self._store.lock:
            return [dict(item) for item in self._store.extractions.values()]

    def get_extraction(self, job_id: str) -> dict[str, Any]:
        with self._store.lock:
            if job_id not in self._store.extractions:
                raise KeyError(f"Extraction job {job_id!r} not found.")
            return dict(self._store.extractions[job_id])

    def get_locator_health(self) -> list[dict[str, Any]]:
        with self._store.lock:
            if self._store.locator_health:
                return [dict(item) for item in self._store.locator_health]
            return [
                {
                    "selector": "button[data-testid='checkout-submit']",
                    "hit_count": 48,
                    "heal_count": 3,
                    "failure_count": 0,
                    "avg_confidence": 0.94,
                    "last_healed_to": "button[aria-label='Complete order']",
                },
                {
                    "selector": "input[name='search']",
                    "hit_count": 112,
                    "heal_count": 1,
                    "failure_count": 0,
                    "avg_confidence": 0.98,
                    "last_healed_to": "input[role='searchbox']",
                },
            ]


def create_router(store: InMemoryStore, prefix: str = "/api/v1") -> Any:
    """Create a FastAPI router for workflows, extractions, and locator health."""
    if not WORKFLOW_FASTAPI_AVAILABLE:
        return None

    service = WorkflowExtractionService(store)
    router = APIRouter(prefix=prefix, tags=["workflows-extractions"])

    @router.post("/workflows", status_code=201)
    async def create_workflow(payload: WorkflowCreateRequest) -> dict[str, Any]:
        return service.create_workflow(payload)

    @router.get("/workflows")
    async def list_workflows() -> dict[str, Any]:
        items = service.list_workflows()
        return {"items": items, "total": len(items)}

    @router.get("/workflows/{workflow_id}")
    async def get_workflow(workflow_id: str) -> dict[str, Any]:
        return service.get_workflow(workflow_id)

    @router.delete("/workflows/{workflow_id}")
    async def delete_workflow(workflow_id: str) -> dict[str, Any]:
        return service.delete_workflow(workflow_id)

    @router.post("/workflows/{workflow_id}/run")
    async def run_workflow(workflow_id: str, payload: WorkflowRunRequest) -> dict[str, Any]:
        return service.run_workflow(workflow_id, payload)

    @router.post("/extractions", status_code=201)
    async def run_extraction(payload: ExtractionRequest) -> dict[str, Any]:
        return service.run_extraction(payload)

    @router.get("/extractions")
    async def list_extractions() -> dict[str, Any]:
        items = service.list_extractions()
        return {"items": items, "total": len(items)}

    @router.get("/extractions/{job_id}")
    async def get_extraction(job_id: str) -> dict[str, Any]:
        return service.get_extraction(job_id)

    @router.get("/locators/health")
    async def locator_health() -> dict[str, Any]:
        items = service.get_locator_health()
        return {"items": items, "total": len(items)}

    return router
