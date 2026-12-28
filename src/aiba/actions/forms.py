"""Semantic form filler and client-side field validator."""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)
from aiba.browser.base import ElementNotFoundError

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


class FieldType(str, enum.Enum):
    TEXT = "text"
    EMAIL = "email"
    PASSWORD = "password"
    NUMBER = "number"
    URL = "url"
    SELECT = "select"
    CHECKBOX = "checkbox"
    TEXTAREA = "textarea"


@dataclass(slots=True)
class FormFieldSpec:
    """Declarative specification and validation rules for a form input."""

    selector: str
    value: Any
    field_type: FieldType = FieldType.TEXT
    label: str = ""
    required: bool = True
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    sensitive: bool = False

    @property
    def display_name(self) -> str:
        return self.label or self.selector


@dataclass(slots=True)
class FieldValidationIssue:
    """Describes a validation failure on a single form field."""

    selector: str
    label: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"selector": self.selector, "label": self.label, "message": self.message}


class FormValidator:
    """Validates a collection of :class:`FormFieldSpec` values prior to filling."""

    @staticmethod
    def validate_field(spec: FormFieldSpec) -> list[FieldValidationIssue]:
        issues: list[FieldValidationIssue] = []
        val = spec.value

        def add(msg: str) -> None:
            issues.append(FieldValidationIssue(selector=spec.selector, label=spec.display_name, message=msg))

        if spec.field_type == FieldType.CHECKBOX:
            if not isinstance(val, bool):
                add("Checkbox value must be a boolean.")
            return issues

        text = "" if val is None else str(val)
        if spec.required and not text.strip():
            add("Required field cannot be empty.")
            return issues
        if not text:
            return issues

        if spec.min_length is not None and len(text) < spec.min_length:
            add(f"Length {len(text)} is shorter than minimum {spec.min_length}.")
        if spec.max_length is not None and len(text) > spec.max_length:
            add(f"Length {len(text)} exceeds maximum {spec.max_length}.")
        if spec.field_type == FieldType.EMAIL and not _EMAIL_RE.match(text):
            add("Value is not a valid email address.")
        if spec.field_type == FieldType.URL and not _URL_RE.match(text):
            add("Value is not a valid HTTP/HTTPS URL.")
        if spec.field_type == FieldType.NUMBER:
            try:
                float(text)
            except ValueError:
                add("Value must be numeric.")
        if spec.pattern is not None and re.search(spec.pattern, text) is None:
            add(f"Value does not match pattern '{spec.pattern}'.")
        return issues

    @classmethod
    def validate_all(cls, fields: list[FormFieldSpec]) -> list[FieldValidationIssue]:
        issues: list[FieldValidationIssue] = []
        for field_spec in fields:
            issues.extend(cls.validate_field(field_spec))
        return issues


@dataclass(slots=True)
class FormFillReport:
    """Summary of a completed form-fill operation."""

    filled: list[str] = field(default_factory=list)
    redacted_fields: list[str] = field(default_factory=list)
    submitted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "filled": list(self.filled),
            "filled_count": len(self.filled),
            "redacted_fields": list(self.redacted_fields),
            "submitted": self.submitted,
        }


class SemanticFormFiller:
    """Validates and populates structured form fields against a browser driver."""

    def __init__(self, validator: FormValidator | None = None) -> None:
        self.validator = validator or FormValidator()

    async def fill_form(
        self,
        fields: list[FormFieldSpec],
        ctx: ActionContext,
        *,
        submit_selector: str | None = None,
        timeout_ms: int | None = None,
    ) -> FormFillReport:
        issues = self.validator.validate_all(fields)
        if issues:
            joined = "; ".join(f"{i.label}: {i.message}" for i in issues)
            raise ActionValidationError(f"Form validation failed: {joined}")

        report = FormFillReport()
        for field_spec in fields:
            element = await ctx.driver.query_selector(field_spec.selector)
            if element is None:
                raise ElementNotFoundError(field_spec.selector, timeout_ms=timeout_ms)

            if field_spec.field_type == FieldType.CHECKBOX:
                await ctx.driver.evaluate(
                    "({selector, checked}) => { "
                    "const el = document.querySelector(selector); if (!el) return false; "
                    "el.checked = checked; el.dispatchEvent(new Event('change', {bubbles: true})); return true; }",
                    {"selector": field_spec.selector, "checked": bool(field_spec.value)},
                )
            elif field_spec.field_type == FieldType.SELECT:
                await ctx.driver.evaluate(
                    "({selector, value}) => { "
                    "const el = document.querySelector(selector); if (!el) return false; "
                    "el.value = value; el.dispatchEvent(new Event('change', {bubbles: true})); return true; }",
                    {"selector": field_spec.selector, "value": str(field_spec.value)},
                )
            else:
                await ctx.driver.fill(field_spec.selector, str(field_spec.value), timeout_ms=timeout_ms)

            report.filled.append(field_spec.selector)
            if field_spec.sensitive or field_spec.field_type == FieldType.PASSWORD:
                report.redacted_fields.append(field_spec.selector)

        if submit_selector is not None:
            await ctx.driver.click(submit_selector, timeout_ms=timeout_ms)
            report.submitted = True
        return report


def _parse_field_specs(raw_fields: Any) -> list[FormFieldSpec]:
    if not isinstance(raw_fields, list) or not raw_fields:
        raise ActionValidationError("Parameter 'fields' must be a non-empty list.")
    parsed: list[FormFieldSpec] = []
    for item in raw_fields:
        if isinstance(item, FormFieldSpec):
            parsed.append(item)
            continue
        if not isinstance(item, dict) or "selector" not in item:
            raise ActionValidationError("Each form field must be a dict containing 'selector'.")
        raw_type = str(item.get("field_type", "text")).lower()
        try:
            ftype = FieldType(raw_type)
        except ValueError as exc:
            raise ActionValidationError(f"Unsupported field_type: {raw_type!r}") from exc
        parsed.append(
            FormFieldSpec(
                selector=str(item["selector"]),
                value=item.get("value", ""),
                field_type=ftype,
                label=str(item.get("label", "")),
                required=bool(item.get("required", True)),
                min_length=int(item["min_length"]) if item.get("min_length") is not None else None,
                max_length=int(item["max_length"]) if item.get("max_length") is not None else None,
                pattern=str(item["pattern"]) if item.get("pattern") is not None else None,
                sensitive=bool(item.get("sensitive", ftype == FieldType.PASSWORD)),
            )
        )
    return parsed


class FillFormHandler:
    """Action handler executing validated semantic form fills."""

    def __init__(self, filler: SemanticFormFiller | None = None) -> None:
        self.filler = filler or SemanticFormFiller()

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        fields = _parse_field_specs(spec.require_param("fields"))
        submit_selector = spec.params.get("submit_selector")
        report = await self.filler.fill_form(
            fields,
            ctx,
            submit_selector=str(submit_selector) if submit_selector else None,
            timeout_ms=ctx.resolve_timeout(spec),
        )
        return ActionResult.success(spec, data=report.to_dict())


def make_form_handlers() -> dict[ActionKind, Any]:
    """Return mapping of form :class:`ActionKind` values to handlers."""
    return {ActionKind.FILL_FORM: FillFormHandler()}
