"""Browser action primitives, result schemas, and registry exports."""

from __future__ import annotations

from aiba.actions.base import (
    ActionContext,
    ActionError,
    ActionHandler,
    ActionKind,
    ActionRegistry,
    ActionResult,
    ActionSpec,
    ActionStatus,
    ActionValidationError,
    execute_action,
)

__all__ = [
    "ActionContext",
    "ActionError",
    "ActionHandler",
    "ActionKind",
    "ActionRegistry",
    "ActionResult",
    "ActionSpec",
    "ActionStatus",
    "ActionValidationError",
    "execute_action",
]
