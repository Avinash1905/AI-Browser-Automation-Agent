# API Guide

The `aiba` HTTP API serves REST endpoints under `/api/v1` alongside system probes at `/health` and `/ready`.

## Starting the Server

```bash
pip install -e ".[dev]" fastapi uvicorn pydantic httpx
aiba serve --host 127.0.0.1 --port 8000
```

## Endpoints

### System
- `GET /health` — liveness probe
- `GET /ready` — readiness probe with in-memory store counts
- `GET /api/v1/meta` — package metadata and runtime stats

### Sessions & Tasks
- `POST /api/v1/sessions` — create browser session (`chromium`, `firefox`, `webkit`)
- `GET /api/v1/sessions` — list active and closed sessions
- `POST /api/v1/sessions/{session_id}/navigate` — navigate session URL (`http`/`https` only)
- `DELETE /api/v1/sessions/{session_id}` — close session
- `POST /api/v1/tasks` — queue automation task (high-risk goals enter `awaiting_approval`)
- `GET /api/v1/tasks/{task_id}/trace` — retrieve ordered step trace history
- `POST /api/v1/tasks/{task_id}/cancel` — cancel running or pending task
- `GET /api/v1/approvals` — list approval queue items
- `POST /api/v1/approvals/{approval_id}/decision` — approve or reject a queued action

### Workflows & Extraction
- `POST /api/v1/workflows` — create reusable multi-step workflow
- `POST /api/v1/workflows/{workflow_id}/run` — execute workflow with variable interpolation and optional `dry_run`
- `POST /api/v1/extractions` — extract tables, links, and headings from HTML or URL
- `GET /api/v1/locators/health` — inspect selector hit/heal/failure telemetry

## Python SDK Example

```python
from aiba.api.client import AibaClient

with AibaClient("http://127.0.0.1:8000") as client:
    session = client.create_session(start_url="https://example.com")
    task = client.create_task("Collect pricing table", session_id=session["session_id"])
    print(task["task_id"], task["status"])
```
