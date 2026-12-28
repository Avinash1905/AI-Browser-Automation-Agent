"""Unit tests for ``aiba.core`` configuration, exceptions, and domain models."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aiba.core.config import BrowserSettings, load_settings
from aiba.core.exceptions import (
    AibaError,
    ElementNotFoundError,
    ErrorCode,
    RetryExhaustedError,
    is_retryable_error,
    wrap_exception,
)
from aiba.core.models import (
    Action,
    ActionResult,
    ActionType,
    BoundingBox,
    ElementInfo,
    PageState,
    Task,
    TaskStatus,
    Viewport,
)


def test_load_settings_env_and_json_override(tmp_path: Path) -> None:
    cfg_file = tmp_path / "settings.json"
    cfg_file.write_text(
        json.dumps({"browser": {"viewport_width": 1440}, "agent": {"max_steps": 25}}),
        encoding="utf-8",
    )
    settings = load_settings(
        config_path=cfg_file,
        env={"AIBA_ENV": "staging", "AIBA_BROWSER_HEADLESS": "false", "AIBA_LOG_LEVEL": "debug"},
    )
    assert settings.environment == "staging"
    assert settings.browser.viewport_width == 1440
    assert settings.browser.headless is False
    assert settings.agent.max_steps == 25
    assert settings.telemetry.log_level == "DEBUG"


def test_invalid_settings_raise_value_error() -> None:
    with pytest.raises(ValueError, match="Viewport"):
        BrowserSettings(viewport_width=0).validate()
    with pytest.raises(ValueError, match="environment"):
        load_settings(env={"AIBA_ENV": "invalid"})


def test_exception_serialization_and_retryability() -> None:
    err = ElementNotFoundError("Missing button", context={"selector": "#buy"})
    err.with_context(attempt=2)
    payload = err.to_dict()
    assert payload["code"] == ErrorCode.ELEMENT_NOT_FOUND.value
    assert payload["retryable"] is True
    assert payload["context"] == {"selector": "#buy", "attempt": 2}
    assert is_retryable_error(err) is True

    wrapped = wrap_exception(RuntimeError("boom"), "failed step")
    assert isinstance(wrapped, AibaError)
    assert is_retryable_error(wrapped) is False

    exhausted = RetryExhaustedError("gave up", attempts=3, last_error=err)
    assert exhausted.attempts == 3
    assert exhausted.retryable is False


def test_bounding_box_and_viewport_geometry() -> None:
    a = BoundingBox(0, 0, 100, 100)
    b = BoundingBox(50, 50, 100, 100)
    assert a.intersects(b) is True
    assert a.intersection_area(b) == 2500.0
    assert a.center == (50.0, 50.0)
    vp = Viewport(width=1280, height=720, scroll_x=0, scroll_y=100)
    assert vp.as_bounding_box().bottom == 820.0


def test_task_lifecycle_and_element_info() -> None:
    elem = ElementInfo(element_id="el_1", tag="button", text="Save", visible=True, enabled=True)
    assert elem.is_interactable is True

    task = Task(task_id="t1", goal="Checkout", start_url="https://example.com", max_steps=10)
    task.start()
    assert task.status is TaskStatus.RUNNING
    action = Action(action_type=ActionType.CLICK, target="#buy")
    task.record_result(ActionResult(action=action, success=True, duration_ms=14.2))
    task.complete(True)
    assert task.step_count == 1
    assert task.remaining_steps == 9
    assert task.success_rate == 1.0
    assert task.status is TaskStatus.SUCCEEDED

    state = PageState(url="https://example.com", title="Demo")
    assert state.to_dict()["url"] == "https://example.com"
