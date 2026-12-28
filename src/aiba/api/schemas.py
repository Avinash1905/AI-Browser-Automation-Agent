"""API request/response schemas with Pydantic v2 and stdlib fallbacks."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, TypeVar

try:  # pragma: no cover - optional dependency
    from pydantic import BaseModel, ConfigDict, Field

    PYDANTIC_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    PYDANTIC_AVAILABLE = False
    BaseModel = None  # type: ignore[assignment,misc]
    ConfigDict = None  # type: ignore[assignment,misc]
    Field = None  # type: ignore[assignment,misc]

T = TypeVar("T", bound="_FallbackBase")


class _FallbackBase:
    """Minimal Pydantic-compatible serialization mixin for stdlib-only usage."""

    def model_dump(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[call-overload]

    def model_dump_json(self) -> str:
        return json.dumps(self.model_dump())

    @classmethod
    def model_validate(cls: type[T], data: dict[str, Any]) -> T:
        if not isinstance(data, dict):
            raise ValueError(f"Expected dict payload for {cls.__name__}.")
        return cls(**data)  # type: ignore[arg-type]


if PYDANTIC_AVAILABLE:  # pragma: no cover - optional pydantic path

    class ErrorDetail(BaseModel):  # type: ignore[misc,no-redef]
        code: str
        message: str
        details: dict[str, Any] = Field(default_factory=dict)

    class ErrorResponse(BaseModel):  # type: ignore[misc,no-redef]
        error: ErrorDetail
        request_id: str | None = None

    class HealthResponse(BaseModel):  # type: ignore[misc,no-redef]
        status: str = "ok"
        service: str = "aiba"
        version: str = "0.1.0"
        fastapi_available: bool = True

    class BrowserSessionCreateRequest(BaseModel):  # type: ignore[misc,no-redef]
        model_config = ConfigDict(extra="forbid")
        browser_type: Literal["chromium", "firefox", "webkit"] = "chromium"
        headless: bool = True
        viewport_width: int = Field(default=1280, gt=0, le=7680)
        viewport_height: int = Field(default=720, gt=0, le=4320)
        start_url: str | None = None
        locale: str = "en-US"
        metadata: dict[str, Any] = Field(default_factory=dict)

    class BrowserSessionResponse(BaseModel):  # type: ignore[misc,no-redef]
        session_id: str
        status: str
        browser_type: str
        headless: bool
        viewport_width: int
        viewport_height: int
        current_url: str | None = None
        title: str = ""
        created_at: str
        updated_at: str
        metadata: dict[str, Any] = Field(default_factory=dict)

    class NavigateRequest(BaseModel):  # type: ignore[misc,no-redef]
        url: str = Field(min_length=1)
        wait_until: Literal["commit", "domcontentloaded", "load", "networkidle"] = "load"
        timeout_ms: int = Field(default=30_000, gt=0, le=180_000)

    class ActionStepSchema(BaseModel):  # type: ignore[misc,no-redef]
        action_type: str
        target: str | None = None
        value: str | None = None
        options: dict[str, Any] = Field(default_factory=dict)
        description: str = ""

    class TaskCreateRequest(BaseModel):  # type: ignore[misc,no-redef]
        goal: str = Field(min_length=1)
        session_id: str | None = None
        start_url: str | None = None
        max_steps: int = Field(default=50, gt=0, le=500)
        require_approval_for_high_risk: bool = True
        planned_actions: list[ActionStepSchema] = Field(default_factory=list)
        metadata: dict[str, Any] = Field(default_factory=dict)

    class TaskStepTrace(BaseModel):  # type: ignore[misc,no-redef]
        step_index: int
        action_type: str
        target: str | None = None
        status: str
        duration_ms: float = 0.0
        healed: bool = False
        error: str | None = None
        timestamp: str

    class TaskResponse(BaseModel):  # type: ignore[misc,no-redef]
        task_id: str
        goal: str
        session_id: str | None = None
        start_url: str | None = None
        status: str
        max_steps: int
        step_count: int = 0
        requires_approval: bool = False
        error: str | None = None
        created_at: str
        updated_at: str
        metadata: dict[str, Any] = Field(default_factory=dict)

    class WorkflowStepSchema(BaseModel):  # type: ignore[misc,no-redef]
        name: str = Field(min_length=1)
        action_type: str
        target: str | None = None
        value: str | None = None
        timeout_ms: int = Field(default=15_000, gt=0)
        continue_on_error: bool = False

    class WorkflowCreateRequest(BaseModel):  # type: ignore[misc,no-redef]
        name: str = Field(min_length=1)
        description: str = ""
        steps: list[WorkflowStepSchema] = Field(default_factory=list)
        tags: list[str] = Field(default_factory=list)

    class WorkflowRunRequest(BaseModel):  # type: ignore[misc,no-redef]
        session_id: str | None = None
        variables: dict[str, Any] = Field(default_factory=dict)
        dry_run: bool = False

    class WorkflowResponse(BaseModel):  # type: ignore[misc,no-redef]
        workflow_id: str
        name: str
        description: str = ""
        steps: list[WorkflowStepSchema] = Field(default_factory=list)
        tags: list[str] = Field(default_factory=list)
        created_at: str
        updated_at: str

    class WorkflowRunResponse(BaseModel):  # type: ignore[misc,no-redef]
        run_id: str
        workflow_id: str
        session_id: str | None = None
        status: str
        dry_run: bool = False
        completed_steps: int = 0
        total_steps: int = 0
        outputs: dict[str, Any] = Field(default_factory=dict)
        started_at: str
        finished_at: str | None = None

    class ExtractionRequest(BaseModel):  # type: ignore[misc,no-redef]
        html: str | None = None
        url: str | None = None
        mode: Literal["tables", "links", "headings", "auto"] = "auto"
        css_scope: str | None = None
        max_rows: int = Field(default=200, gt=0, le=10_000)

    class ExtractionResponse(BaseModel):  # type: ignore[misc,no-redef]
        job_id: str
        status: str
        mode: str
        url: str | None = None
        tables: list[dict[str, Any]] = Field(default_factory=list)
        links: list[dict[str, str]] = Field(default_factory=list)
        headings: list[dict[str, Any]] = Field(default_factory=list)
        item_count: int = 0
        created_at: str

    class ApprovalDecisionRequest(BaseModel):  # type: ignore[misc,no-redef]
        decision: Literal["approved", "rejected"]
        reviewer: str = "operator"
        comment: str = ""

    class ApprovalItemResponse(BaseModel):  # type: ignore[misc,no-redef]
        approval_id: str
        task_id: str
        action_type: str
        target: str | None = None
        risk_level: Literal["low", "medium", "high", "critical"] = "high"
        reason: str
        status: Literal["pending", "approved", "rejected"] = "pending"
        reviewer: str | None = None
        comment: str = ""
        created_at: str
        decided_at: str | None = None

    class LocatorHealthSchema(BaseModel):  # type: ignore[misc,no-redef]
        selector: str
        hit_count: int = 0
        heal_count: int = 0
        failure_count: int = 0
        avg_confidence: float = 1.0
        last_healed_to: str | None = None

    class ListResponse(BaseModel):  # type: ignore[misc,no-redef]
        items: list[dict[str, Any]] = Field(default_factory=list)
        total: int = 0

else:  # pragma: no cover - default stdlib path

    @dataclass(slots=True)
    class ErrorDetail(_FallbackBase):
        code: str
        message: str
        details: dict[str, Any] = field(default_factory=dict)

    @dataclass(slots=True)
    class ErrorResponse(_FallbackBase):
        error: ErrorDetail
        request_id: str | None = None

    @dataclass(slots=True)
    class HealthResponse(_FallbackBase):
        status: str = "ok"
        service: str = "aiba"
        version: str = "0.1.0"
        fastapi_available: bool = False

    @dataclass(slots=True)
    class BrowserSessionCreateRequest(_FallbackBase):
        browser_type: str = "chromium"
        headless: bool = True
        viewport_width: int = 1280
        viewport_height: int = 720
        start_url: str | None = None
        locale: str = "en-US"
        metadata: dict[str, Any] = field(default_factory=dict)

        def __post_init__(self) -> None:
            if self.browser_type not in {"chromium", "firefox", "webkit"}:
                raise ValueError(f"Unsupported browser_type: {self.browser_type!r}")
            if self.viewport_width <= 0 or self.viewport_height <= 0:
                raise ValueError("Viewport dimensions must be positive.")

    @dataclass(slots=True)
    class BrowserSessionResponse(_FallbackBase):
        session_id: str
        status: str
        browser_type: str
        headless: bool
        viewport_width: int
        viewport_height: int
        created_at: str
        updated_at: str
        current_url: str | None = None
        title: str = ""
        metadata: dict[str, Any] = field(default_factory=dict)

    @dataclass(slots=True)
    class NavigateRequest(_FallbackBase):
        url: str
        wait_until: str = "load"
        timeout_ms: int = 30_000

        def __post_init__(self) -> None:
            if not self.url.strip():
                raise ValueError("url must be non-empty.")

    @dataclass(slots=True)
    class ActionStepSchema(_FallbackBase):
        action_type: str
        target: str | None = None
        value: str | None = None
        options: dict[str, Any] = field(default_factory=dict)
        description: str = ""

    @dataclass(slots=True)
    class TaskCreateRequest(_FallbackBase):
        goal: str
        session_id: str | None = None
        start_url: str | None = None
        max_steps: int = 50
        require_approval_for_high_risk: bool = True
        planned_actions: list[dict[str, Any]] = field(default_factory=list)
        metadata: dict[str, Any] = field(default_factory=dict)

        def __post_init__(self) -> None:
            if not self.goal.strip():
                raise ValueError("goal must be non-empty.")
            if self.max_steps <= 0:
                raise ValueError("max_steps must be positive.")

    @dataclass(slots=True)
    class TaskStepTrace(_FallbackBase):
        step_index: int
        action_type: str
        status: str
        timestamp: str
        target: str | None = None
        duration_ms: float = 0.0
        healed: bool = False
        error: str | None = None

    @dataclass(slots=True)
    class TaskResponse(_FallbackBase):
        task_id: str
        goal: str
        status: str
        max_steps: int
        created_at: str
        updated_at: str
        session_id: str | None = None
        start_url: str | None = None
        step_count: int = 0
        requires_approval: bool = False
        error: str | None = None
        metadata: dict[str, Any] = field(default_factory=dict)

    @dataclass(slots=True)
    class WorkflowStepSchema(_FallbackBase):
        name: str
        action_type: str
        target: str | None = None
        value: str | None = None
        timeout_ms: int = 15_000
        continue_on_error: bool = False

    @dataclass(slots=True)
    class WorkflowCreateRequest(_FallbackBase):
        name: str
        description: str = ""
        steps: list[dict[str, Any]] = field(default_factory=list)
        tags: list[str] = field(default_factory=list)

        def __post_init__(self) -> None:
            if not self.name.strip():
                raise ValueError("name must be non-empty.")

    @dataclass(slots=True)
    class WorkflowRunRequest(_FallbackBase):
        session_id: str | None = None
        variables: dict[str, Any] = field(default_factory=dict)
        dry_run: bool = False

    @dataclass(slots=True)
    class WorkflowResponse(_FallbackBase):
        workflow_id: str
        name: str
        created_at: str
        updated_at: str
        description: str = ""
        steps: list[dict[str, Any]] = field(default_factory=list)
        tags: list[str] = field(default_factory=list)

    @dataclass(slots=True)
    class WorkflowRunResponse(_FallbackBase):
        run_id: str
        workflow_id: str
        status: str
        started_at: str
        session_id: str | None = None
        dry_run: bool = False
        completed_steps: int = 0
        total_steps: int = 0
        outputs: dict[str, Any] = field(default_factory=dict)
        finished_at: str | None = None

    @dataclass(slots=True)
    class ExtractionRequest(_FallbackBase):
        html: str | None = None
        url: str | None = None
        mode: str = "auto"
        css_scope: str | None = None
        max_rows: int = 200

    @dataclass(slots=True)
    class ExtractionResponse(_FallbackBase):
        job_id: str
        status: str
        mode: str
        created_at: str
        url: str | None = None
        tables: list[dict[str, Any]] = field(default_factory=list)
        links: list[dict[str, str]] = field(default_factory=list)
        headings: list[dict[str, Any]] = field(default_factory=list)
        item_count: int = 0

    @dataclass(slots=True)
    class ApprovalDecisionRequest(_FallbackBase):
        decision: str
        reviewer: str = "operator"
        comment: str = ""

        def __post_init__(self) -> None:
            if self.decision not in {"approved", "rejected"}:
                raise ValueError("decision must be 'approved' or 'rejected'.")

    @dataclass(slots=True)
    class ApprovalItemResponse(_FallbackBase):
        approval_id: str
        task_id: str
        action_type: str
        reason: str
        created_at: str
        target: str | None = None
        risk_level: str = "high"
        status: str = "pending"
        reviewer: str | None = None
        comment: str = ""
        decided_at: str | None = None

    @dataclass(slots=True)
    class LocatorHealthSchema(_FallbackBase):
        selector: str
        hit_count: int = 0
        heal_count: int = 0
        failure_count: int = 0
        avg_confidence: float = 1.0
        last_healed_to: str | None = None

    @dataclass(slots=True)
    class ListResponse(_FallbackBase):
        items: list[dict[str, Any]] = field(default_factory=list)
        total: int = 0


__all__ = [
    "PYDANTIC_AVAILABLE",
    "ActionStepSchema",
    "ApprovalDecisionRequest",
    "ApprovalItemResponse",
    "BrowserSessionCreateRequest",
    "BrowserSessionResponse",
    "ErrorDetail",
    "ErrorResponse",
    "ExtractionRequest",
    "ExtractionResponse",
    "HealthResponse",
    "ListResponse",
    "LocatorHealthSchema",
    "NavigateRequest",
    "TaskCreateRequest",
    "TaskResponse",
    "TaskStepTrace",
    "WorkflowCreateRequest",
    "WorkflowResponse",
    "WorkflowRunRequest",
    "WorkflowRunResponse",
    "WorkflowStepSchema",
]
