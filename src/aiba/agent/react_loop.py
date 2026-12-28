"""ReAct (Observe-Think-Act) execution loop for browser automation agents."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from aiba.agent.base import (
    AgentConfig,
    AgentContext,
    AgentLifecycleObserver,
    AgentState,
    AgentStepResult,
    BaseAgentLoop,
)


@dataclass(frozen=True, slots=True)
class Observation:
    """Snapshot of the observable browser environment at a step boundary."""

    url: str
    title: str = ""
    text_excerpt: str = ""
    elements: tuple[dict[str, Any], ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def digest(self) -> str:
        """Return a concise single-line digest suitable for logging and prompts."""
        excerpt = self.text_excerpt.strip().replace("\n", " ")[:120]
        return f"[{self.url}] {self.title!r} ({len(self.elements)} els): {excerpt}"


@dataclass(frozen=True, slots=True)
class ActionRequest:
    """Structured tool invocation proposed by the reasoner."""

    action: str
    arguments: dict[str, Any] = field(default_factory=dict)
    idempotency_key: str | None = None

    @property
    def is_finish(self) -> bool:
        """Return whether this action terminates the ReAct loop."""
        return self.action.lower() in {"finish", "done", "complete"}


@dataclass(frozen=True, slots=True)
class Thought:
    """Reasoning output produced before acting on an observation."""

    rationale: str
    next_action: ActionRequest
    confidence: float = 0.5
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ActionResult:
    """Outcome of executing a single :class:`ActionRequest`."""

    success: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ReActTraceEntry:
    """Complete record of one Observe-Think-Act iteration."""

    step_index: int
    observation: Observation
    thought: Thought
    result: ActionResult
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Serialize trace entry to a dictionary."""
        return {
            "step_index": self.step_index,
            "url": self.observation.url,
            "title": self.observation.title,
            "rationale": self.thought.rationale,
            "confidence": self.thought.confidence,
            "action": self.thought.next_action.action,
            "arguments": dict(self.thought.next_action.arguments),
            "success": self.result.success,
            "error": self.result.error,
            "duration_ms": round(self.result.duration_ms, 2),
            "timestamp": self.timestamp,
        }


class Observer(Protocol):
    """Component that captures the current browser state."""

    def observe(self, context: AgentContext) -> Observation:
        """Return a fresh :class:`Observation`."""


class Reasoner(Protocol):
    """Component that maps observation + history to a :class:`Thought`."""

    def think(
        self,
        context: AgentContext,
        observation: Observation,
        trace: tuple[ReActTraceEntry, ...],
    ) -> Thought:
        """Decide the next action given current context and trace."""


class Actor(Protocol):
    """Component that executes a proposed :class:`ActionRequest`."""

    def act(self, context: AgentContext, request: ActionRequest) -> ActionResult:
        """Execute ``request`` and return its outcome."""


@dataclass(frozen=True, slots=True)
class ReActConfig:
    """Tuning parameters specific to the ReAct execution loop."""

    agent_config: AgentConfig = field(default_factory=lambda: AgentConfig(require_plan=False))
    action_retries: int = 1
    min_confidence: float = 0.0
    abort_on_low_confidence: bool = False


class ReActExecutor(BaseAgentLoop):
    """Runs an Observe -> Think -> Act loop with full trace capture."""

    def __init__(
        self,
        observer: Observer,
        reasoner: Reasoner,
        actor: Actor,
        config: ReActConfig | None = None,
        lifecycle_observers: list[AgentLifecycleObserver] | None = None,
    ) -> None:
        self.react_config = config or ReActConfig()
        agent_cfg = self.react_config.agent_config
        super().__init__(
            config=AgentConfig(
                max_steps=agent_cfg.max_steps,
                max_duration_seconds=agent_cfg.max_duration_seconds,
                max_consecutive_errors=agent_cfg.max_consecutive_errors,
                stop_on_error=agent_cfg.stop_on_error,
                require_plan=False,
                metadata=dict(agent_cfg.metadata),
            ),
            observers=lifecycle_observers,
        )
        self.observer = observer
        self.reasoner = reasoner
        self.actor = actor
        self._trace: list[ReActTraceEntry] = []

    @property
    def trace(self) -> tuple[ReActTraceEntry, ...]:
        """Return an immutable snapshot of all executed ReAct entries."""
        return tuple(self._trace)

    def _execute_with_retry(
        self, context: AgentContext, request: ActionRequest
    ) -> ActionResult:
        attempts = max(1, self.react_config.action_retries + 1)
        last_result = ActionResult(success=False, error="No attempts executed")
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            try:
                result = self.actor.act(context, request)
                duration_ms = (time.perf_counter() - started) * 1000.0
                if result.duration_ms == 0.0:
                    result = ActionResult(
                        success=result.success,
                        output=result.output,
                        error=result.error,
                        duration_ms=duration_ms,
                        metadata={**result.metadata, "attempt": attempt},
                    )
                last_result = result
            except Exception as exc:
                duration_ms = (time.perf_counter() - started) * 1000.0
                last_result = ActionResult(
                    success=False,
                    error=f"{type(exc).__name__}: {exc}",
                    duration_ms=duration_ms,
                    metadata={"attempt": attempt},
                )
            if last_result.success:
                return last_result
        return last_result

    def step(self, context: AgentContext) -> AgentStepResult:
        """Perform one Observe -> Think -> Act cycle."""
        if self.state != AgentState.OBSERVING:
            self.transition_to(AgentState.OBSERVING, reason="begin ReAct observation")

        observation = self.observer.observe(context)
        context.data["last_observation"] = observation
        self._emit("observed", {"url": observation.url, "digest": observation.digest()})

        self.transition_to(AgentState.THINKING, reason="reasoning over observation")
        thought = self.reasoner.think(context, observation, self.trace)
        self._emit(
            "thought",
            {
                "action": thought.next_action.action,
                "confidence": thought.confidence,
                "rationale": thought.rationale,
            },
        )

        if (
            self.react_config.abort_on_low_confidence
            and thought.confidence < self.react_config.min_confidence
        ):
            reason = (
                f"Confidence {thought.confidence:.2f} below threshold "
                f"{self.react_config.min_confidence:.2f}"
            )
            return AgentStepResult(done=True, success=False, error=reason)

        if thought.next_action.is_finish:
            answer = thought.next_action.arguments.get("answer", thought.rationale)
            finish_result = ActionResult(success=True, output=answer)
            self._trace.append(
                ReActTraceEntry(
                    step_index=context.step_index,
                    observation=observation,
                    thought=thought,
                    result=finish_result,
                )
            )
            return AgentStepResult(done=True, success=True, output=answer)

        self.transition_to(AgentState.ACTING, reason=f"execute {thought.next_action.action}")
        action_result = self._execute_with_retry(context, thought.next_action)
        self._trace.append(
            ReActTraceEntry(
                step_index=context.step_index,
                observation=observation,
                thought=thought,
                result=action_result,
            )
        )
        self._emit(
            "acted",
            {
                "action": thought.next_action.action,
                "success": action_result.success,
                "error": action_result.error,
                "duration_ms": round(action_result.duration_ms, 2),
            },
        )

        return AgentStepResult(
            done=False,
            success=action_result.success,
            output=action_result.output,
            error=action_result.error,
            next_state=AgentState.OBSERVING,
        )

    def summary(self) -> dict[str, Any]:
        """Return aggregate metrics for the executed ReAct trace."""
        total = len(self._trace)
        succeeded = sum(1 for entry in self._trace if entry.result.success)
        total_ms = sum(entry.result.duration_ms for entry in self._trace)
        actions = [entry.thought.next_action.action for entry in self._trace]
        return {
            "state": self.state.value,
            "steps": total,
            "succeeded": succeeded,
            "failed": total - succeeded,
            "total_action_ms": round(total_ms, 2),
            "actions": actions,
        }
