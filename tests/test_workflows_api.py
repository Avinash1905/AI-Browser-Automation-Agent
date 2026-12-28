"""Tests for API factory, schemas, session/workflow services, and benchmarks."""

from __future__ import annotations

import json

import pytest

from aiba.api.app import FASTAPI_AVAILABLE, AppConfig, FallbackApp, InMemoryStore, create_app
from aiba.api.middleware import build_error_payload, generate_request_id, sanitize_header_value
from aiba.api.routes_sessions import SessionTaskService
from aiba.api.routes_workflows import WorkflowExtractionService
from aiba.api.schemas import BrowserSessionCreateRequest, TaskCreateRequest
from aiba.eval.benchmark import run_default_benchmark


def test_app_factory_and_middleware_helpers() -> None:
    app = create_app(AppConfig(title="AIBA Test API"))
    assert app.title == "AIBA Test API"
    if not FASTAPI_AVAILABLE:
        assert isinstance(app, FallbackApp)
        assert app.handle_health()["status"] == "ok"
        assert app.handle_ready()["status"] == "ready"
        assert app.handle_meta()["name"] == "aiba"

    req_id = generate_request_id()
    assert req_id.startswith("req_")
    assert sanitize_header_value("abc\r\nInjected: 1") == "abcInjected: 1"
    envelope = build_error_payload(code="BAD_REQ", message="nope", request_id=req_id)
    assert envelope["error"]["code"] == "BAD_REQ"
    assert envelope["request_id"] == req_id


def test_schema_serialization_and_validation() -> None:
    sess = BrowserSessionCreateRequest(browser_type="chromium", start_url="https://example.com")
    dumped = json.loads(sess.model_dump_json())
    assert dumped["browser_type"] == "chromium"
    task = TaskCreateRequest(goal="Inspect dashboard", max_steps=15)
    assert task.model_dump()["max_steps"] == 15


def test_session_navigation_and_close(memory_store: InMemoryStore) -> None:
    svc = SessionTaskService(memory_store)
    session = svc.create_session({"browser_type": "firefox", "start_url": "https://example.com"})
    sid = session["session_id"]
    nav = svc.navigate_session(sid, {"url": "https://example.com/pricing"})
    assert nav["current_url"] == "https://example.com/pricing"

    with pytest.raises(ValueError, match="http/https"):
        svc.navigate_session(sid, {"url": "javascript:alert(1)"})

    closed = svc.close_session(sid)
    assert closed["status"] == "closed"
    with pytest.raises(ValueError, match="closed"):
        svc.navigate_session(sid, {"url": "https://example.com"})


def test_workflow_crud_templated_run_and_extraction(memory_store: InMemoryStore) -> None:
    svc = WorkflowExtractionService(memory_store)
    wf = svc.create_workflow(
        {
            "name": "Catalog Scrape",
            "steps": [
                {"name": "open", "action_type": "navigate", "target": "{{base_url}}/catalog"},
                {"name": "grab", "action_type": "extract", "target": "table"},
            ],
            "tags": ["extraction"],
        }
    )
    run = svc.run_workflow(
        wf["workflow_id"],
        {"dry_run": True, "variables": {"base_url": "https://shop.example.com"}},
    )
    assert run["status"] == "dry_run_ok"
    assert run["outputs"]["steps"][0]["target"] == "https://shop.example.com/catalog"

    ext = svc.run_extraction(
        {
            "html": "<h1>Prices</h1><table><tr><th>A</th></tr><tr><td>10</td></tr></table>",
            "mode": "auto",
        }
    )
    assert ext["status"] == "succeeded"
    assert ext["item_count"] == 2
    assert len(svc.get_locator_health()) >= 1
    assert svc.delete_workflow(wf["workflow_id"])["deleted"] is True


def test_default_synthetic_benchmark_passes() -> None:
    report = run_default_benchmark()
    assert report.summary.total_tasks >= 5
    assert report.summary.success_rate == 1.0
    assert "aiba-default-synthetic" in report.format_summary()
