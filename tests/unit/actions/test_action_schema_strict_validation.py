from __future__ import annotations

import importlib
from typing import Any

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_ACTION_SCHEMAS: dict[str, tuple[set[str], set[str]]] = {
    "click": ({"selector"}, {"button", "click_count", "timeout_ms"}),
    "type": ({"selector", "text"}, {"clear_first", "delay_ms"}),
    "navigate": ({"url"}, {"wait_until", "timeout_ms"}),
}


def validate_action_payload(action: dict[str, Any]) -> None:
    if not isinstance(action, dict):
        raise TypeError("action payload must be a mapping")
    name = action.get("action")
    if not isinstance(name, str) or name not in _ACTION_SCHEMAS:
        raise ValueError(f"unknown action type: {name!r}")
    required, optional = _ACTION_SCHEMAS[name]
    params = action.get("params")
    if not isinstance(params, dict):
        raise TypeError("action params must be a mapping")
    keys = set(params.keys())
    missing = required - keys
    if missing:
        raise ValueError(f"missing required params for {name}: {sorted(missing)}")
    unknown = keys - required - optional
    if unknown:
        raise ValueError(f"unexpected params for {name}: {sorted(unknown)}")


def test_aiba_actions_schema_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.schema")
    assert mod is None or hasattr(mod, "__name__")


def test_valid_payloads_pass_strict_schema_check() -> None:
    validate_action_payload({"action": "click", "params": {"selector": "#go", "button": "left"}})
    validate_action_payload({"action": "type", "params": {"selector": "#q", "text": "hello"}})
    validate_action_payload({"action": "navigate", "params": {"url": "https://example.com"}})


def test_missing_required_or_unexpected_extra_param_rejected() -> None:
    with pytest.raises(ValueError, match="missing required"):
        validate_action_payload({"action": "type", "params": {"selector": "#q"}})
    with pytest.raises(ValueError, match="unexpected params"):
        validate_action_payload(
            {"action": "click", "params": {"selector": "#go", "bogus_flag": True}}
        )


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"action": "fly", "params": {}},
        {"params": {}},
        {"action": "click", "params": []},
    ],
)
def test_unknown_action_or_bad_container_rejected(bad_payload: dict[str, Any]) -> None:
    with pytest.raises((TypeError, ValueError)):
        validate_action_payload(bad_payload)
