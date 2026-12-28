"""Workflow parameterization and deterministic replay runner."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Any, Callable, Mapping, Protocol

from .recorder import WorkflowDefinition, WorkflowStep

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class MissingParameterError(KeyError):
    """Raised when a required ``{{param}}`` placeholder has no bound value."""


class StepExecutor(Protocol):
    """Adapter executing a single materialized :class:`WorkflowStep`."""

    def execute(self, step: WorkflowStep, context: dict[str, Any]) -> Any:
        """Execute ``step`` and return any extracted output value."""


@dataclass(frozen=True, slots=True)
class StepExecution:
    """Recorded execution trace for one workflow step."""

    step_id: str
    action: str
    success: bool
    attempts: int
    duration_s: float
    output: Any = None
    error: str | None = None


@dataclass(slots=True)
class ReplayReport:
    """Aggregate result of replaying a complete :class:`WorkflowDefinition`."""

    workflow_name: str
    succeeded: bool
    executions: list[StepExecution] = field(default_factory=list)
    total_duration_s: float = 0.0
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def failed_step(self) -> StepExecution | None:
        """Return the first failed step trace, if any."""
        for execution in self.executions:
            if not execution.success:
                return execution
        return None


def extract_placeholders(workflow: WorkflowDefinition) -> set[str]:
    """Return every ``{{name}}`` placeholder referenced across workflow steps."""
    names: set[str] = set()
    for step in workflow.steps:
        names.update(_PLACEHOLDER_RE.findall(step.target))
        names.update(_PLACEHOLDER_RE.findall(step.value))
        names.update(_PLACEHOLDER_RE.findall(step.description))
    return names


def _interpolate(template: str, params: Mapping[str, str], strict: bool) -> str:
    """Substitute ``{{param}}`` tokens using ``params``."""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in params:
            return str(params[key])
        if strict:
            raise MissingParameterError(f"Missing workflow parameter: {key}")
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, template)


def render_workflow(
    workflow: WorkflowDefinition,
    params: Mapping[str, str] | None = None,
    *,
    strict: bool = True,
) -> WorkflowDefinition:
    """Return a materialized copy of ``workflow`` with placeholders resolved."""
    merged: dict[str, str] = dict(workflow.parameters)
    if params:
        for k, v in params.items():
            merged[k] = str(v)

    rendered_steps: list[WorkflowStep] = []
    for step in workflow.steps:
        rendered_meta = {
            k: _interpolate(v, merged, strict=strict) if isinstance(v, str) else v
            for k, v in step.metadata.items()
        }
        rendered_steps.append(
            WorkflowStep(
                step_id=step.step_id,
                action=step.action,
                target=_interpolate(step.target, merged, strict=strict),
                value=_interpolate(step.value, merged, strict=strict),
                timeout_s=step.timeout_s,
                retries=step.retries,
                description=_interpolate(step.description, merged, strict=strict),
                metadata=rendered_meta,
            )
        )

    return WorkflowDefinition(
        name=workflow.name,
        version=workflow.version,
        description=workflow.description,
        parameters=merged,
        steps=rendered_steps,
        tags=workflow.tags,
        created_at=workflow.created_at,
    )


class WorkflowReplayer:
    """Replays parameterized workflows sequentially with retry and stop policies."""

    def __init__(
        self,
        executor: StepExecutor,
        *,
        stop_on_failure: bool = True,
        on_step: Callable[[StepExecution], None] | None = None,
        retry_backoff_s: float = 0.0,
    ) -> None:
        self.executor = executor
        self.stop_on_failure = stop_on_failure
        self.on_step = on_step
        self.retry_backoff_s = max(0.0, retry_backoff_s)

    def replay(
        self,
        workflow: WorkflowDefinition,
        params: Mapping[str, str] | None = None,
        *,
        strict_params: bool = True,
        initial_context: dict[str, Any] | None = None,
    ) -> ReplayReport:
        """Render and execute all steps in ``workflow``."""
        materialized = render_workflow(workflow, params, strict=strict_params)
        context: dict[str, Any] = dict(initial_context) if initial_context else {}
        executions: list[StepExecution] = []
        run_start = time.monotonic()
        all_ok = True

        for step in materialized.steps:
            step_start = time.monotonic()
            attempts = 0
            last_error: str | None = None
            output: Any = None
            succeeded = False

            while attempts <= step.retries:
                attempts += 1
                try:
                    output = self.executor.execute(step, context)
                    succeeded = True
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001 - capture executor errors in trace
                    last_error = f"{type(exc).__name__}: {exc}"
                    if attempts <= step.retries and self.retry_backoff_s > 0.0:
                        time.sleep(self.retry_backoff_s * attempts)

            duration = time.monotonic() - step_start
            trace = StepExecution(
                step_id=step.step_id,
                action=step.action.value,
                success=succeeded,
                attempts=attempts,
                duration_s=duration,
                output=output,
                error=last_error,
            )
            executions.append(trace)
            if self.on_step is not None:
                self.on_step(trace)

            if succeeded:
                context[step.step_id] = output
            else:
                all_ok = False
                if self.stop_on_failure:
                    break

        return ReplayReport(
            workflow_name=materialized.name,
            succeeded=all_ok,
            executions=executions,
            total_duration_s=time.monotonic() - run_start,
            context=context,
        )
