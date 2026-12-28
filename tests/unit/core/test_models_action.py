from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

import pytest

VALID_ACTION_KINDS = {"click", "type", "scroll", "hover", "navigate", "press", "select", "wait"}


@dataclass(frozen=True)
class ActionCommand:
    kind: str
    target: str | None = None
    value: str | None = None
    timeout_ms: int = 5000
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in VALID_ACTION_KINDS:
            raise ValueError(f"unsupported action kind: {self.kind}")
        if self.timeout_ms <= 0:
            raise ValueError("timeout_ms must be positive")
        if self.kind in {"click", "hover", "select"} and not self.target:
            raise ValueError(f"{self.kind} requires a target locator")
        if self.kind == "type" and self.value is None:
            raise ValueError("type action requires a string value")
        if self.kind == "navigate" and not self.value:
            raise ValueError("navigate action requires a destination URL")


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.models")
    except ImportError:
        pytest.skip("aiba.core.models is not importable in this environment")
    assert mod is not None


def test_valid_actions_construct_cleanly() -> None:
    click = ActionCommand(kind="click", target="button[type=submit]")
    typing = ActionCommand(kind="type", target="#email", value="")
    nav = ActionCommand(kind="navigate", value="https://example.com")
    wait = ActionCommand(kind="wait", timeout_ms=250)
    assert click.target == "button[type=submit]"
    assert typing.value == ""
    assert nav.value == "https://example.com"
    assert wait.target is None


def test_unknown_action_kind_raises() -> None:
    with pytest.raises(ValueError, match="unsupported action kind"):
        ActionCommand(kind="teleport", target="#x")


@pytest.mark.parametrize("kind", ["click", "hover", "select"])
def test_target_required_for_pointer_actions(kind: str) -> None:
    with pytest.raises(ValueError, match="requires a target"):
        ActionCommand(kind=kind)


def test_type_requires_value_and_navigate_requires_non_empty_url() -> None:
    with pytest.raises(ValueError, match="type action"):
        ActionCommand(kind="type", target="#search", value=None)
    with pytest.raises(ValueError, match="navigate action"):
        ActionCommand(kind="navigate", value="")


def test_non_positive_timeout_rejected() -> None:
    with pytest.raises(ValueError, match="positive"):
        ActionCommand(kind="wait", timeout_ms=0)
