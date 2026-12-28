# AI Browser Automation Agent

A modular browser automation and autonomous web-agent platform featuring DOM/accessibility tree parsing, self-healing element locators, action planning & state machines, Playwright/CDP adapters, visual diffing, session/proxy management, workflow DAGs, safety guardrails, extraction pipelines, and a live monitoring console.

## Module Layout

| Directory | Responsibility |
| --- | --- |
| `src/aiba/core/` | Config, exceptions, domain models, logging, telemetry, registry, resilience, cache, utils |
| `src/aiba/dom/` | HTML/DOM parser, a11y tree builder, selector generator, self-healing locator, frame tracker |
| `src/aiba/browser/` | Driver protocol, CDP/Playwright adapters, tab pool, viewport, cookies/storage, downloads |
| `src/aiba/actions/` | Click/type/scroll/drag/upload primitives, waits, retry guards, form filler, assertions |
| `src/aiba/agent/` | Planner, ReAct loop, memory, tool registry, prompt templates, LLM fallback, guardrails |
| `src/aiba/extraction/` | Table/list/card scrapers, schema mapping, pagination, deduplication, export writers |
| `src/aiba/vision/` | Screenshot diff, region crop, template match, layout boxes, OCR fallback |
| `src/aiba/workflows/` | YAML/JSON recorder, replay engine, DAG runner, scheduler, webhooks, audit logs |
| `src/aiba/api/` & `eval/` | FastAPI app/routes, SDK client, CLI, task eval & benchmark suite |
| `frontend/src/` | TypeScript types, API client, React console & Vitest component tests |
| `tests/` | Unit, integration, contract, and smoke test suites |
| `infra/` & `.github/` | Dockerfile, Compose, K8s, Helm, SQL schemas & CI/CD workflows |

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## License

MIT
