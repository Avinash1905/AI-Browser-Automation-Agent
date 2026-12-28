"""Tests for pointer, keyboard, and wait action primitives."""

from __future__ import annotations

import importlib
import importlib.util

from aiba.core.models import Action, ActionResult, ActionType


def test_pointer_action_serialization() -> None:
    click = Action(
        action_type=ActionType.CLICK,
        target="button[type='submit']",
        options={"button": "left", "delay_ms": 25},
        timeout_ms=5_000,
        description="Submit checkout form",
    )
    payload = click.to_dict()
    assert payload["action_type"] == "click"
    assert payload["target"] == "button[type='submit']"
    assert payload["options"]["delay_ms"] == 25


def test_keyboard_and_type_actions() -> None:
    type_action = Action(action_type=ActionType.TYPE, target="#email", value="user@example.com")
    key_action = Action(action_type=ActionType.PRESS_KEY, target="#email", value="Enter")
    assert type_action.to_dict()["value"] == "user@example.com"
    assert key_action.to_dict()["action_type"] == "press_key"


def test_wait_action_result_roundtrip() -> None:
    wait = Action(action_type=ActionType.WAIT, target="#confirmation", timeout_ms=10_000)
    result = ActionResult(
        action=wait,
        success=True,
        duration_ms=123.4567,
        page_url_after="https://example.com/done",
    )
    data = result.to_dict()
    assert data["success"] is True
    assert data["duration_ms"] == 123.457
    assert data["page_url_after"] == "https://example.com/done"


def test_actions_package_importable_when_present() -> None:
    spec = importlib.util.find_spec("aiba.actions")
    if spec is None:
        return
    module = importlib.import_module("aiba.actions")
    assert module is not None
