# Architecture

AI Browser Automation Agent (`aiba`) is a layered Python 3.10+ platform with a React/TypeScript operator console.

## Layered Overview

```text
+------------------------------------------------------------------+
| Operator Console (frontend/)                                     |
| LiveMonitor | TraceTimeline | LocatorInspector | WorkflowBuilder |
+------------------------------+-----------------------------------+
                               | HTTP / JSON (/api/v1)
+------------------------------v-----------------------------------+
| API & CLI Layer (src/aiba/api, src/aiba/cli.py)                  |
| FastAPI factory + middleware | Schemas | SDK client | Services   |
+------------------------------+-----------------------------------+
                               |
+------+---------------+-------+--------+---------------+----------+
| Core | Browser Layer | DOM / Healing  | Extraction    | Vision   |
|      | Drivers, Pool | A11y, Selectors| Tables, Lists | Diff,SoM |
+------+---------------+----------------+---------------+----------+
                               |
+------------------------------v-----------------------------------+
| Evaluation Harness (src/aiba/eval)                               |
| Task success | Step efficiency | Healing rate | Extraction F1    |
+------------------------------------------------------------------+
```

## Key Design Properties

- **Stdlib-first core:** `aiba` installs with zero required third-party runtime dependencies.
- **Guarded optional integrations:** `fastapi`, `pydantic`, `httpx`, and `uvicorn` are imported behind availability flags (`FASTAPI_AVAILABLE`, `PYDANTIC_AVAILABLE`, `HTTPX_AVAILABLE`, `UVICORN_AVAILABLE`) with clean fallbacks.
- **Framework-agnostic services:** `SessionTaskService` and `WorkflowExtractionService` operate directly on `InMemoryStore`, making business logic independently unit-testable.
- **Human-in-the-loop safety:** High-risk automation goals automatically pause in `awaiting_approval` until an operator approves or rejects them.
