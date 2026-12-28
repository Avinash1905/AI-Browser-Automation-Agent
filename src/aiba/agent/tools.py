"""Validated, risk-classified tool registry for browser automation agents."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ToolRiskLevel(str, Enum):
    """Risk classification governing approval and sandboxing decisions."""

    READ_ONLY = "read_only"
    INTERACTIVE = "interactive"
    MUTATING = "mutating"
    DESTRUCTIVE = "destructive"


class ToolNotFoundError(KeyError):
    """Raised when invoking an unregistered tool name."""


class ToolValidationError(ValueError):
    """Raised when invocation arguments violate a tool's parameter schema."""


_TYPE_MAP: dict[str, tuple[type[Any], ...]] = {
    "str": (str,),
    "int": (int,),
    "float": (int, float),
    "bool": (bool,),
    "list": (list,),
    "dict": (dict,),
}


@dataclass(frozen=True, slots=True)
class ToolParameter:
    """Schema specification for a single tool parameter."""

    name: str
    param_type: str
    description: str
    required: bool = True
    default: Any = None
    choices: tuple[Any, ...] = ()
    min_value: float | None = None
    max_value: float | None = None

    def validate(self, value: Any) -> Any:
        """Validate a single argument value and raise on mismatch."""
        expected = _TYPE_MAP.get(self.param_type)
        if expected is None:
            raise ToolValidationError(f"Unsupported param_type: {self.param_type}")
        if self.param_type in {"int", "float"} and isinstance(value, bool):
            raise ToolValidationError(f"Parameter {self.name!r} expects {self.param_type}, got bool")
        if not isinstance(value, expected):
            raise ToolValidationError(
                f"Parameter {self.name!r} expects {self.param_type}, got {type(value).__name__}"
            )
        if self.choices and value not in self.choices:
            raise ToolValidationError(
                f"Parameter {self.name!r} must be one of {self.choices}, got {value!r}"
            )
        if self.param_type in {"int", "float"}:
            if self.min_value is not None and value < self.min_value:
                raise ToolValidationError(
                    f"Parameter {self.name!r} must be >= {self.min_value}, got {value}"
                )
            if self.max_value is not None and value > self.max_value:
                raise ToolValidationError(
                    f"Parameter {self.name!r} must be <= {self.max_value}, got {value}"
                )
        return value

    def to_json_schema(self) -> dict[str, Any]:
        """Export a JSON-schema-compatible field definition."""
        json_type = {
            "str": "string",
            "int": "integer",
            "float": "number",
            "bool": "boolean",
            "list": "array",
            "dict": "object",
        }.get(self.param_type, "string")
        schema: dict[str, Any] = {"type": json_type, "description": self.description}
        if self.choices:
            schema["enum"] = list(self.choices)
        if self.min_value is not None:
            schema["minimum"] = self.min_value
        if self.max_value is not None:
            schema["maximum"] = self.max_value
        if not self.required and self.default is not None:
            schema["default"] = self.default
        return schema


ToolHandler = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Registered tool definition including schema, risk level, and handler."""

    name: str
    description: str
    parameters: tuple[ToolParameter, ...]
    handler: ToolHandler
    risk: ToolRiskLevel = ToolRiskLevel.INTERACTIVE
    tags: tuple[str, ...] = ()

    def validate_arguments(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        """Validate ``raw_args``, reject unknowns, and populate defaults."""
        known = {p.name: p for p in self.parameters}
        unknown = sorted(set(raw_args) - set(known))
        if unknown:
            raise ToolValidationError(
                f"Unknown arguments for tool {self.name!r}: {', '.join(unknown)}"
            )
        resolved: dict[str, Any] = {}
        for param in self.parameters:
            if param.name in raw_args:
                resolved[param.name] = param.validate(raw_args[param.name])
            elif param.required:
                raise ToolValidationError(
                    f"Missing required argument {param.name!r} for tool {self.name!r}"
                )
            else:
                resolved[param.name] = param.default
        return resolved

    def to_schema(self) -> dict[str, Any]:
        """Export an LLM-friendly tool declaration."""
        return {
            "name": self.name,
            "description": self.description,
            "risk": self.risk.value,
            "parameters": {
                "type": "object",
                "properties": {p.name: p.to_json_schema() for p in self.parameters},
                "required": [p.name for p in self.parameters if p.required],
            },
        }


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    """Structured result emitted by :meth:`ToolRegistry.invoke`."""

    tool_name: str
    success: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0
    risk: ToolRiskLevel = ToolRiskLevel.INTERACTIVE
    timestamp: float = field(default_factory=time.time)


class ToolRegistry:
    """Safe central registry enforcing schema validation and audit logging."""

    def __init__(self, *, allow_mutating: bool = True) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._audit_log: list[ToolExecutionResult] = []
        self.allow_mutating = allow_mutating

    def register(self, spec: ToolSpec, *, replace: bool = False) -> None:
        """Register a tool specification."""
        if not spec.name or not spec.name.replace("_", "").isalnum():
            raise ValueError(f"Invalid tool name: {spec.name!r}")
        if spec.name in self._tools and not replace:
            raise ValueError(f"Tool already registered: {spec.name!r}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        """Return the tool spec for ``name`` or raise :class:`ToolNotFoundError`."""
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolNotFoundError(f"Tool not registered: {name!r}") from exc

    def list_tools(
        self,
        *,
        max_risk: ToolRiskLevel | None = None,
        tag: str | None = None,
    ) -> list[ToolSpec]:
        """List registered tools filtered by maximum risk level and/or tag."""
        order = {
            ToolRiskLevel.READ_ONLY: 0,
            ToolRiskLevel.INTERACTIVE: 1,
            ToolRiskLevel.MUTATING: 2,
            ToolRiskLevel.DESTRUCTIVE: 3,
        }
        result: list[ToolSpec] = []
        for spec in self._tools.values():
            if max_risk is not None and order[spec.risk] > order[max_risk]:
                continue
            if tag is not None and tag not in spec.tags:
                continue
            result.append(spec)
        return sorted(result, key=lambda s: s.name)

    def export_schemas(self, *, max_risk: ToolRiskLevel | None = None) -> list[dict[str, Any]]:
        """Return JSON schemas for all eligible tools."""
        return [spec.to_schema() for spec in self.list_tools(max_risk=max_risk)]

    def invoke(self, name: str, arguments: dict[str, Any] | None = None) -> ToolExecutionResult:
        """Validate arguments and safely execute a registered tool."""
        spec = self.get(name)
        if not self.allow_mutating and spec.risk in {
            ToolRiskLevel.MUTATING,
            ToolRiskLevel.DESTRUCTIVE,
        }:
            blocked = ToolExecutionResult(
                tool_name=name,
                success=False,
                error=f"Tool {name!r} blocked by read-only registry policy",
                risk=spec.risk,
            )
            self._audit_log.append(blocked)
            return blocked

        started = time.perf_counter()
        try:
            validated = spec.validate_arguments(dict(arguments or {}))
            output = spec.handler(**validated)
            result = ToolExecutionResult(
                tool_name=name,
                success=True,
                output=output,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                risk=spec.risk,
            )
        except Exception as exc:
            result = ToolExecutionResult(
                tool_name=name,
                success=False,
                error=f"{type(exc).__name__}: {exc}",
                duration_ms=(time.perf_counter() - started) * 1000.0,
                risk=spec.risk,
            )
        self._audit_log.append(result)
        return result

    @property
    def audit_log(self) -> tuple[ToolExecutionResult, ...]:
        """Return immutable audit records of all invocations."""
        return tuple(self._audit_log)


def register_default_browser_tools(
    registry: ToolRegistry,
    handlers: dict[str, ToolHandler],
) -> list[str]:
    """Register standard browser automation tool specs for provided handlers."""
    definitions: list[tuple[str, str, tuple[ToolParameter, ...], ToolRiskLevel, tuple[str, ...]]] = [
        (
            "navigate",
            "Navigate the active browser tab to an HTTP(S) URL.",
            (ToolParameter("url", "str", "Destination URL"),),
            ToolRiskLevel.INTERACTIVE,
            ("browser", "navigation"),
        ),
        (
            "click",
            "Click an element identified by selector or element ID.",
            (ToolParameter("selector", "str", "CSS selector or element ID"),),
            ToolRiskLevel.INTERACTIVE,
            ("browser", "dom"),
        ),
        (
            "type_text",
            "Type text into an input element.",
            (
                ToolParameter("selector", "str", "Target input selector"),
                ToolParameter("text", "str", "Text to type"),
                ToolParameter("clear", "bool", "Clear existing text first", required=False, default=True),
            ),
            ToolRiskLevel.MUTATING,
            ("browser", "form"),
        ),
        (
            "extract_text",
            "Read visible text from the page or a selector.",
            (
                ToolParameter("selector", "str", "Optional CSS selector", required=False, default="body"),
            ),
            ToolRiskLevel.READ_ONLY,
            ("browser", "extraction"),
        ),
    ]
    registered: list[str] = []
    for name, description, parameters, risk, tags in definitions:
        if name in handlers:
            registry.register(
                ToolSpec(
                    name=name,
                    description=description,
                    parameters=parameters,
                    handler=handlers[name],
                    risk=risk,
                    tags=tags,
                ),
                replace=True,
            )
            registered.append(name)
    return registered
