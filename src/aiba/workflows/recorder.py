"""Declarative browser workflow DSL and action recorder."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import time
from typing import Any
import uuid


class ActionType(str, Enum):
    """Supported primitive actions in a recorded browser workflow."""

    NAVIGATE = "navigate"
    CLICK = "click"
    INPUT = "input"
    SELECT = "select"
    WAIT = "wait"
    ASSERT = "assert"
    SCROLL = "scroll"
    SCREENSHOT = "screenshot"
    EXTRACT = "extract"


@dataclass(frozen=True, slots=True)
class WorkflowStep:
    """Immutable instruction representing a single browser action."""

    step_id: str
    action: ActionType
    target: str = ""
    value: str = ""
    timeout_s: float = 10.0
    retries: int = 0
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.timeout_s <= 0:
            raise ValueError(f"timeout_s must be positive, got {self.timeout_s}")
        if self.retries < 0:
            raise ValueError(f"retries must be non-negative, got {self.retries}")

    def to_dict(self) -> dict[str, Any]:
        """Serialize step to a JSON-compatible dictionary."""
        return {
            "step_id": self.step_id,
            "action": self.action.value,
            "target": self.target,
            "value": self.value,
            "timeout_s": self.timeout_s,
            "retries": self.retries,
            "description": self.description,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowStep:
        """Deserialize a step from a plain dictionary."""
        return cls(
            step_id=str(data["step_id"]),
            action=ActionType(data["action"]),
            target=str(data.get("target", "")),
            value=str(data.get("value", "")),
            timeout_s=float(data.get("timeout_s", 10.0)),
            retries=int(data.get("retries", 0)),
            description=str(data.get("description", "")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(slots=True)
class WorkflowDefinition:
    """Complete declarative browser workflow with typed parameter defaults."""

    name: str
    version: str = "1.0.0"
    description: str = ""
    parameters: dict[str, str] = field(default_factory=dict)
    steps: list[WorkflowStep] = field(default_factory=list)
    tags: tuple[str, ...] = ()
    created_at: float = field(default_factory=time.time)

    def validate(self) -> list[str]:
        """Return a list of schema/semantic validation issues (empty if valid)."""
        issues: list[str] = []
        if not self.name.strip():
            issues.append("Workflow name must not be empty")
        seen_ids: set[str] = set()
        for step in self.steps:
            if step.step_id in seen_ids:
                issues.append(f"Duplicate step_id: {step.step_id}")
            seen_ids.add(step.step_id)
            if step.action is ActionType.NAVIGATE and not step.target:
                issues.append(f"Step {step.step_id} (navigate) requires target URL")
            if step.action in (ActionType.CLICK, ActionType.INPUT, ActionType.SELECT):
                if not step.target:
                    issues.append(
                        f"Step {step.step_id} ({step.action.value}) requires target selector"
                    )
            if step.action is ActionType.INPUT and step.value == "":
                issues.append(f"Step {step.step_id} (input) has empty value")
        return issues

    def to_dict(self) -> dict[str, Any]:
        """Serialize the workflow definition to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "parameters": dict(self.parameters),
            "steps": [s.to_dict() for s in self.steps],
            "tags": list(self.tags),
            "created_at": self.created_at,
        }

    def to_json(self, indent: int = 2) -> str:
        """Encode the workflow definition as formatted JSON."""
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowDefinition:
        """Construct a :class:`WorkflowDefinition` from a dictionary."""
        return cls(
            name=str(data["name"]),
            version=str(data.get("version", "1.0.0")),
            description=str(data.get("description", "")),
            parameters={str(k): str(v) for k, v in data.get("parameters", {}).items()},
            steps=[WorkflowStep.from_dict(item) for item in data.get("steps", [])],
            tags=tuple(str(t) for t in data.get("tags", [])),
            created_at=float(data.get("created_at", time.time())),
        )

    @classmethod
    def from_json(cls, payload: str) -> WorkflowDefinition:
        """Decode a :class:`WorkflowDefinition` from a JSON string."""
        return cls.from_dict(json.loads(payload))


class WorkflowRecorder:
    """Interactive recorder capturing browser actions into a workflow DSL."""

    def __init__(
        self,
        name: str,
        *,
        version: str = "1.0.0",
        description: str = "",
        dedupe_consecutive_waits: bool = True,
    ) -> None:
        self.name = name
        self.version = version
        self.description = description
        self.dedupe_consecutive_waits = dedupe_consecutive_waits
        self._steps: list[WorkflowStep] = []
        self._parameters: dict[str, str] = {}
        self._recording = False
        self._started_at = 0.0

    @property
    def is_recording(self) -> bool:
        """Whether the recorder is currently accepting actions."""
        return self._recording

    def start(self) -> None:
        """Begin a new recording session."""
        self._steps.clear()
        self._recording = True
        self._started_at = time.time()

    def stop(self, tags: tuple[str, ...] = ()) -> WorkflowDefinition:
        """Stop recording and finalize the captured :class:`WorkflowDefinition`."""
        self._recording = False
        return WorkflowDefinition(
            name=self.name,
            version=self.version,
            description=self.description,
            parameters=dict(self._parameters),
            steps=list(self._steps),
            tags=tags,
            created_at=self._started_at or time.time(),
        )

    def declare_parameter(self, name: str, default: str = "") -> None:
        """Register a named parameter placeholder for replay substitution."""
        if not name.isidentifier():
            raise ValueError(f"Invalid parameter name: {name!r}")
        self._parameters[name] = default

    def record(
        self,
        action: ActionType,
        target: str = "",
        value: str = "",
        *,
        timeout_s: float = 10.0,
        retries: int = 0,
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> WorkflowStep:
        """Append a single action step while recording is active."""
        if not self._recording:
            raise RuntimeError("WorkflowRecorder is not currently recording")
        if (
            self.dedupe_consecutive_waits
            and action is ActionType.WAIT
            and self._steps
            and self._steps[-1].action is ActionType.WAIT
        ):
            self._steps.pop()

        step = WorkflowStep(
            step_id=f"s{len(self._steps) + 1:03d}_{uuid.uuid4().hex[:6]}",
            action=action,
            target=target,
            value=value,
            timeout_s=timeout_s,
            retries=retries,
            description=description,
            metadata=dict(metadata) if metadata else {},
        )
        self._steps.append(step)
        return step

    def navigate(self, url: str, description: str = "") -> WorkflowStep:
        """Shortcut for recording a navigation action."""
        return self.record(ActionType.NAVIGATE, target=url, description=description)

    def click(self, selector: str, description: str = "") -> WorkflowStep:
        """Shortcut for recording a click action."""
        return self.record(ActionType.CLICK, target=selector, description=description)

    def input_text(self, selector: str, value: str, description: str = "") -> WorkflowStep:
        """Shortcut for recording a text input action."""
        return self.record(
            ActionType.INPUT, target=selector, value=value, description=description
        )
