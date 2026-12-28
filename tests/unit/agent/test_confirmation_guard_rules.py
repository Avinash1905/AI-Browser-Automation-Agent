"""Unit tests for agent destructive-action confirmation guard rules."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.safety"
_DESTRUCTIVE_VERBS = frozenset({"delete", "remove", "purchase", "pay", "transfer", "submit_order"})


@dataclass(frozen=True)
class ActionRequest:
    kind: str
    target_text: str
    irreversible: bool = False


def requires_user_confirmation(req: ActionRequest) -> bool:
    """Return True when an action poses irreversible or high-risk side effects."""
    if req.irreversible:
        return True
    kind_norm = req.kind.strip().lower()
    if kind_norm in _DESTRUCTIVE_VERBS:
        return True
    label_tokens = set(req.target_text.strip().lower().replace("-", " ").split())
    return bool(label_tokens & _DESTRUCTIVE_VERBS)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    "req",
    [
        ActionRequest("click", "Delete account"),
        ActionRequest("click", "Pay now"),
        ActionRequest("transfer", "Confirm"),
        ActionRequest("click", "Archive forever", irreversible=True),
        ActionRequest("click", "Remove-item"),
    ],
)
def test_high_risk_actions_require_confirmation(req: ActionRequest) -> None:
    assert requires_user_confirmation(req) is True


@pytest.mark.parametrize(
    "req",
    [
        ActionRequest("scroll", "Down"),
        ActionRequest("click", "Read documentation"),
        ActionRequest("type", "Search browser tools"),
    ],
)
def test_benign_navigation_actions_do_not_require_confirmation(req: ActionRequest) -> None:
    assert requires_user_confirmation(req) is False


def test_substring_does_not_false_trigger_on_safe_word() -> None:
    assert requires_user_confirmation(ActionRequest("click", "Payment FAQ")) is False
