"""Core action primitives, execution context, result schema, and registry."""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from aiba.browser.base import BrowserDriver, BrowserError


class ActionKind(str, enum.Enum):
    """Canonical categories for browser automation actions."""

    NAVIGATE = "navigate"
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    HOVER = "hover"
    TYPE = "type"
    PRESS = "press"
    SHORTCUT = "shortcut"
    SCROLL = "scroll"
    SWIPE = "swipe"
    DRAG_DROP = "drag_drop"
    UPLOAD = "upload"
    WAIT = "wait"
    FILL_FORM = "fill_form"
    ASSERT = "assert"
    EVALUATE = "evaluate"


class ActionStatus(str, enum.Enum):
    """Execution outcome states for an action."""

    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"
    TIMEOUT = "timeout"


class ActionError(BrowserError):
    """Base error raised while validating or running an action."""

    def __init__(self, message: str, *, action_id: str = "", code: str = "ACTION_ERROR") -> None:
        super().__init__(message, code=code, details={"action_id": action_id})
        self.action_id = action_id


class ActionValidationError(ActionError):
    """Raised when an :class:`ActionSpec` contains invalid parameters."""

    def __init__(self, message: str, *, action_id: str = "") -> None:
        super().__init__(message, action_id=action_id, code="ACTION_VALIDATION_ERROR")


@dataclass(slots=True)
class ActionSpec:
    """Declarative description of a single browser action."""

    kind: ActionKind
    params: dict[str, Any] = field(default_factory=dict)
    selector: str | None = None
    timeout_ms: int | None = None
    description: str = ""
    action_id: str = field(default_factory=lambda: f"act_{uuid.uuid4().hex[:10]}")
    sensitive: bool = False

    def require_selector(self) -> str:
        if not self.selector or not self.selector.strip():
            raise ActionValidationError(
                f"Action '{self.kind.value}' requires a non-empty selector.",
                action_id=self.action_id,
            )
        return self.selector.strip()

    def require_param(self, key: str) -> Any:
        if key not in self.params:
            raise ActionValidationError(
                f"Action '{self.kind.value}' missing required parameter '{key}'.",
                action_id=self.action_id,
            )
        return self.params[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "kind": self.kind.value,
            "selector": self.selector,
            "params": {} if self.sensitive else dict(self.params),
            "timeout_ms": self.timeout_ms,
            "description": self.description,
            "sensitive": self.sensitive,
        }


@dataclass(slots=True)
class ActionResult:
    """Structured outcome returned by every action execution."""

    action_id: str
    kind: ActionKind
    status: ActionStatus
    duration_ms: float = 0.0
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    error_code: str | None = None
    timestamp: float = field(default_factory=time.time)

    @property
    def ok(self) -> bool:
        return self.status == ActionStatus.OK

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "kind": self.kind.value,
            "status": self.status.value,
            "duration_ms": round(self.duration_ms, 3),
            "data": dict(self.data),
            "error": self.error,
            "error_code": self.error_code,
            "timestamp": self.timestamp,
        }

    @classmethod
    def success(
        cls,
        spec: ActionSpec,
        *,
        data: dict[str, Any] | None = None,
        duration_ms: float = 0.0,
    ) -> ActionResult:
        return cls(
            action_id=spec.action_id,
            kind=spec.kind,
            status=ActionStatus.OK,
            duration_ms=duration_ms,
            data=dict(data or {}),
        )

    @classmethod
    def failure(
        cls,
        spec: ActionSpec,
        error: Exception | str,
        *,
        status: ActionStatus = ActionStatus.FAILED,
        duration_ms: float = 0.0,
    ) -> ActionResult:
        code = error.code if isinstance(error, BrowserError) else None
        return cls(
            action_id=spec.action_id,
            kind=spec.kind,
            status=status,
            duration_ms=duration_ms,
            error=str(error),
            error_code=code,
        )


@dataclass(slots=True)
class ActionContext:
    """Execution environment passed to action handlers."""

    driver: BrowserDriver
    default_timeout_ms: int = 30_000
    trace_id: str = field(default_factory=lambda: f"tr_{uuid.uuid4().hex[:8]}")
    variables: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False

    def resolve_timeout(self, spec: ActionSpec) -> int:
        return spec.timeout_ms if spec.timeout_ms is not None else self.default_timeout_ms


@runtime_checkable
class ActionHandler(Protocol):
    """Protocol implemented by concrete action handlers."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult: ...


async def execute_action(handler: ActionHandler, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
    """Run an action handler while capturing duration and structured errors."""
    started = time.perf_counter()
    if ctx.dry_run:
        return ActionResult(
            action_id=spec.action_id,
            kind=spec.kind,
            status=ActionStatus.SKIPPED,
            duration_ms=(time.perf_counter() - started) * 1000.0,
            data={"dry_run": True},
        )
    try:
        result = await handler.handle(spec, ctx)
    except Exception as exc:
        elapsed = (time.perf_counter() - started) * 1000.0
        status = ActionStatus.TIMEOUT if isinstance(exc, TimeoutError) else ActionStatus.FAILED
        return ActionResult.failure(spec, exc, status=status, duration_ms=elapsed)
    if result.duration_ms == 0.0:
        result.duration_ms = (time.perf_counter() - started) * 1000.0
    return result


class ActionRegistry:
    """Maps :class:`ActionKind` values to registered handlers."""

    def __init__(self) -> None:
        self._handlers: dict[ActionKind, ActionHandler] = {}

    def register(self, kind: ActionKind, handler: ActionHandler, *, overwrite: bool = False) -> None:
        if kind in self._handlers and not overwrite:
            raise ActionError(f"Handler already registered for action kind '{kind.value}'.")
        self._handlers[kind] = handler

    def get(self, kind: ActionKind) -> ActionHandler:
        handler = self._handlers.get(kind)
        if handler is None:
            raise ActionError(f"No handler registered for action kind '{kind.value}'.", code="UNKNOWN_ACTION")
        return handler

    def supported_kinds(self) -> list[ActionKind]:
        return list(self._handlers.keys())

    async def dispatch(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        handler = self.get(spec.kind)
        return await execute_action(handler, spec, ctx)
