"""Domain models for pages, elements, actions, and automation tasks."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(tz=timezone.utc)


class ActionType(str, Enum):
    """Supported browser automation action primitives."""

    NAVIGATE = "navigate"
    CLICK = "click"
    TYPE = "type"
    CLEAR = "clear"
    SELECT = "select"
    CHECK = "check"
    UNCHECK = "uncheck"
    HOVER = "hover"
    SCROLL = "scroll"
    PRESS_KEY = "press_key"
    WAIT = "wait"
    EXTRACT = "extract"


class TaskStatus(str, Enum):
    """Lifecycle states for an automation task."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Axis-aligned rectangle in CSS pixels."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)

    def intersects(self, other: BoundingBox) -> bool:
        """Return whether this rectangle overlaps ``other``."""
        return (
            self.x < other.right
            and self.right > other.x
            and self.y < other.bottom
            and self.bottom > other.y
        )

    def intersection_area(self, other: BoundingBox) -> float:
        """Return the overlapping area in square CSS pixels."""
        overlap_w = min(self.right, other.right) - max(self.x, other.x)
        overlap_h = min(self.bottom, other.bottom) - max(self.y, other.y)
        if overlap_w <= 0.0 or overlap_h <= 0.0:
            return 0.0
        return overlap_w * overlap_h


@dataclass(frozen=True, slots=True)
class Viewport:
    """Active browser viewport dimensions and scroll offset."""

    width: int = 1280
    height: int = 720
    scroll_x: float = 0.0
    scroll_y: float = 0.0

    def as_bounding_box(self) -> BoundingBox:
        """Return the visible rectangle in document coordinates."""
        return BoundingBox(
            x=self.scroll_x,
            y=self.scroll_y,
            width=float(self.width),
            height=float(self.height),
        )


@dataclass(frozen=True, slots=True)
class ElementInfo:
    """Lightweight representation of a DOM element for actions and reporting."""

    element_id: str
    tag: str
    text: str = ""
    role: str | None = None
    name: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    bounds: BoundingBox | None = None
    visible: bool = True
    enabled: bool = True
    frame_path: tuple[str, ...] = ()

    @property
    def is_interactable(self) -> bool:
        return self.visible and self.enabled

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PageState:
    """Snapshot of a browser page at a point in time."""

    url: str
    title: str = ""
    html: str = ""
    viewport: Viewport = field(default_factory=Viewport)
    frame_urls: dict[str, str] = field(default_factory=dict)
    captured_at: datetime = field(default_factory=utc_now)
    snapshot_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["captured_at"] = self.captured_at.isoformat()
        return data


@dataclass(frozen=True, slots=True)
class Action:
    """A single executable browser automation step."""

    action_type: ActionType
    target: str | None = None
    value: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    timeout_ms: int = 15_000
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type.value,
            "target": self.target,
            "value": self.value,
            "options": dict(self.options),
            "timeout_ms": self.timeout_ms,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class ActionResult:
    """Outcome produced after attempting an ``Action``."""

    action: Action
    success: bool
    duration_ms: float = 0.0
    error: str | None = None
    extracted_data: Any = None
    page_url_after: str | None = None
    timestamp: datetime = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.to_dict(),
            "success": self.success,
            "duration_ms": round(self.duration_ms, 3),
            "error": self.error,
            "extracted_data": self.extracted_data,
            "page_url_after": self.page_url_after,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass(slots=True)
class Task:
    """Mutable automation task tracking planned actions and step history."""

    task_id: str
    goal: str
    start_url: str | None = None
    max_steps: int = 50
    status: TaskStatus = TaskStatus.PENDING
    planned_actions: list[Action] = field(default_factory=list)
    history: list[ActionResult] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def start(self) -> None:
        self.status = TaskStatus.RUNNING
        self.updated_at = utc_now()

    def record_result(self, result: ActionResult) -> None:
        self.history.append(result)
        self.updated_at = utc_now()

    def complete(self, success: bool = True) -> None:
        self.status = TaskStatus.SUCCEEDED if success else TaskStatus.FAILED
        self.updated_at = utc_now()

    def cancel(self) -> None:
        self.status = TaskStatus.CANCELLED
        self.updated_at = utc_now()

    @property
    def step_count(self) -> int:
        return len(self.history)

    @property
    def remaining_steps(self) -> int:
        return max(0, self.max_steps - self.step_count)

    @property
    def success_rate(self) -> float:
        if not self.history:
            return 0.0
        succeeded = sum(1 for item in self.history if item.success)
        return succeeded / len(self.history)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "start_url": self.start_url,
            "max_steps": self.max_steps,
            "status": self.status.value,
            "planned_actions": [action.to_dict() for action in self.planned_actions],
            "history": [item.to_dict() for item in self.history],
            "metadata": dict(self.metadata),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
