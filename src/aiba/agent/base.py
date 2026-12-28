"""Core state machine and abstract execution loop for browser agents."""

from __future__ import annotations

import abc
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol


class AgentState(str, Enum):
    """Explicit lifecycle states for a browser automation agent."""

    IDLE = "idle"
    PLANNING = "planning"
    OBSERVING = "observing"
    THINKING = "thinking"
    AWAITING_APPROVAL = "awaiting_approval"
    ACTING = "acting"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATES: frozenset[AgentState] = frozenset(
    {AgentState.COMPLETED, AgentState.FAILED, AgentState.CANCELLED}
)

ALLOWED_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.IDLE: frozenset({AgentState.PLANNING, AgentState.OBSERVING, AgentState.CANCELLED}),
    AgentState.PLANNING: frozenset(
        {AgentState.OBSERVING, AgentState.FAILED, AgentState.CANCELLED}
    ),
    AgentState.OBSERVING: frozenset(
        {
            AgentState.THINKING,
            AgentState.RECOVERING,
            AgentState.COMPLETED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.THINKING: frozenset(
        {
            AgentState.ACTING,
            AgentState.AWAITING_APPROVAL,
            AgentState.PLANNING,
            AgentState.RECOVERING,
            AgentState.COMPLETED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.AWAITING_APPROVAL: frozenset(
        {AgentState.ACTING, AgentState.THINKING, AgentState.FAILED, AgentState.CANCELLED}
    ),
    AgentState.ACTING: frozenset(
        {
            AgentState.OBSERVING,
            AgentState.RECOVERING,
            AgentState.COMPLETED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.RECOVERING: frozenset(
        {
            AgentState.PLANNING,
            AgentState.OBSERVING,
            AgentState.THINKING,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.COMPLETED: frozenset(),
    AgentState.FAILED: frozenset(),
    AgentState.CANCELLED: frozenset(),
}


class AgentStateError(RuntimeError):
    """Raised when an invalid state transition or lifecycle violation occurs."""


@dataclass(frozen=True, slots=True)
class AgentConfig:
    """Configuration limits controlling a single agent run."""

    max_steps: int = 30
    max_duration_seconds: float = 180.0
    max_consecutive_errors: int = 3
    stop_on_error: bool = False
    require_plan: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        """Validate configuration bounds."""
        if self.max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        if self.max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be positive")
        if self.max_consecutive_errors < 1:
            raise ValueError("max_consecutive_errors must be at least 1")


@dataclass(frozen=True, slots=True)
class StateTransition:
    """Audit record of a single state machine transition."""

    from_state: AgentState
    to_state: AgentState
    reason: str
    step_index: int
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the transition record."""
        return {
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "reason": self.reason,
            "step_index": self.step_index,
            "timestamp": self.timestamp,
        }


@dataclass(frozen=True, slots=True)
class AgentEvent:
    """Lifecycle event emitted to observers during execution."""

    run_id: str
    name: str
    state: AgentState
    step_index: int
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass(slots=True)
class AgentStepResult:
    """Outcome returned by a single iteration of an agent loop."""

    done: bool = False
    success: bool = True
    output: Any = None
    error: str | None = None
    next_state: AgentState | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AgentContext:
    """Mutable runtime context carried across steps of an agent run."""

    goal: str
    start_url: str | None = None
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    step_index: int = 0
    consecutive_errors: int = 0
    started_at: float = field(default_factory=time.monotonic)
    last_error: str | None = None
    final_output: Any = None
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def elapsed_seconds(self) -> float:
        """Seconds elapsed since the run started."""
        return max(0.0, time.monotonic() - self.started_at)


class AgentLifecycleObserver(Protocol):
    """Observer callback interface for monitoring agent lifecycle events."""

    def on_event(self, event: AgentEvent) -> None:
        """Receive a lifecycle event."""


class BaseAgentLoop(abc.ABC):
    """Abstract base class implementing a guarded agent state machine loop."""

    def __init__(
        self,
        config: AgentConfig | None = None,
        observers: list[AgentLifecycleObserver] | None = None,
    ) -> None:
        self.config = config or AgentConfig()
        self.config.validate()
        self._state: AgentState = AgentState.IDLE
        self._history: list[StateTransition] = []
        self._observers: list[AgentLifecycleObserver] = list(observers or [])
        self._cancel_requested: bool = False
        self._context: AgentContext | None = None

    @property
    def state(self) -> AgentState:
        """Return the current agent state."""
        return self._state

    @property
    def is_terminal(self) -> bool:
        """Return whether the agent has reached a terminal state."""
        return self._state in TERMINAL_STATES

    @property
    def history(self) -> tuple[StateTransition, ...]:
        """Return an immutable snapshot of all state transitions."""
        return tuple(self._history)

    def add_observer(self, observer: AgentLifecycleObserver) -> None:
        """Register an observer to receive lifecycle events."""
        self._observers.append(observer)

    def request_cancel(self, reason: str = "cancel requested") -> None:
        """Signal cooperative cancellation for the active run."""
        self._cancel_requested = True
        if self._context is not None and not self.is_terminal:
            self._emit("cancel_requested", {"reason": reason})

    def transition_to(self, target: AgentState, reason: str = "") -> StateTransition:
        """Transition the state machine to ``target`` after validating the edge."""
        allowed = ALLOWED_TRANSITIONS.get(self._state, frozenset())
        if target not in allowed:
            raise AgentStateError(
                f"Invalid state transition: {self._state.value} -> {target.value}"
            )
        step_index = self._context.step_index if self._context else 0
        record = StateTransition(
            from_state=self._state,
            to_state=target,
            reason=reason,
            step_index=step_index,
        )
        self._state = target
        self._history.append(record)
        self._emit("state_transition", record.to_dict())
        return record

    def _emit(self, name: str, payload: dict[str, Any] | None = None) -> None:
        if not self._observers:
            return
        run_id = self._context.run_id if self._context else "uninitialized"
        step_index = self._context.step_index if self._context else 0
        event = AgentEvent(
            run_id=run_id,
            name=name,
            state=self._state,
            step_index=step_index,
            payload=dict(payload or {}),
        )
        for observer in self._observers:
            observer.on_event(event)

    def check_budgets(self, ctx: AgentContext) -> str | None:
        """Return a termination reason if step, time, or cancellation limits hit."""
        if self._cancel_requested:
            return "cancelled"
        if ctx.step_index >= self.config.max_steps:
            return f"max_steps_exceeded:{self.config.max_steps}"
        if ctx.elapsed_seconds >= self.config.max_duration_seconds:
            return f"max_duration_exceeded:{self.config.max_duration_seconds}"
        return None

    def run(self, context: AgentContext) -> AgentStepResult:
        """Execute the loop until completion, failure, cancellation, or budget exhaustion."""
        if self._state != AgentState.IDLE:
            raise AgentStateError(f"Cannot start loop from state {self._state.value}")
        self._context = context
        self._cancel_requested = False
        self._emit("run_started", {"goal": context.goal, "start_url": context.start_url})

        initial = AgentState.PLANNING if self.config.require_plan else AgentState.OBSERVING
        self.transition_to(initial, reason="run initialized")
        last_result = AgentStepResult(success=True)

        try:
            while not self.is_terminal:
                limit_reason = self.check_budgets(context)
                if limit_reason == "cancelled":
                    self.transition_to(AgentState.CANCELLED, reason="cooperative cancel")
                    last_result = AgentStepResult(
                        done=True, success=False, error="Run cancelled"
                    )
                    break
                if limit_reason is not None:
                    self.transition_to(AgentState.FAILED, reason=limit_reason)
                    last_result = AgentStepResult(
                        done=True, success=False, error=limit_reason
                    )
                    break

                context.step_index += 1
                self._emit("step_started", {"step_index": context.step_index})
                result = self.step(context)
                last_result = result
                self._emit(
                    "step_finished",
                    {"success": result.success, "done": result.done, "error": result.error},
                )

                if result.success:
                    context.consecutive_errors = 0
                else:
                    context.consecutive_errors += 1
                    context.last_error = result.error
                    if (
                        self.config.stop_on_error
                        or context.consecutive_errors >= self.config.max_consecutive_errors
                    ):
                        self.transition_to(
                            AgentState.FAILED,
                            reason=result.error or "consecutive error threshold reached",
                        )
                        break

                if result.done:
                    context.final_output = result.output
                    target = AgentState.COMPLETED if result.success else AgentState.FAILED
                    if not self.is_terminal:
                        self.transition_to(target, reason="step reported completion")
                    break

                if result.next_state is not None and result.next_state != self._state:
                    self.transition_to(result.next_state, reason="step requested transition")
        except Exception as exc:
            context.last_error = str(exc)
            if not self.is_terminal:
                self.transition_to(AgentState.FAILED, reason=f"unhandled exception: {exc}")
            last_result = AgentStepResult(done=True, success=False, error=str(exc))

        self._emit("run_finished", {"final_state": self._state.value})
        return last_result

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of the loop state."""
        ctx = self._context
        return {
            "state": self._state.value,
            "run_id": ctx.run_id if ctx else None,
            "goal": ctx.goal if ctx else None,
            "step_index": ctx.step_index if ctx else 0,
            "consecutive_errors": ctx.consecutive_errors if ctx else 0,
            "last_error": ctx.last_error if ctx else None,
            "transition_count": len(self._history),
            "cancel_requested": self._cancel_requested,
        }

    @abc.abstractmethod
    def step(self, context: AgentContext) -> AgentStepResult:
        """Execute one unit of work for the current agent state."""
