"""DOM, text, attribute, title, and URL assertion helpers."""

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
from aiba.browser.base import BrowserDriver, BrowserError


class AssertionType(str, enum.Enum):
    URL_EQUALS = "url_equals"
    URL_CONTAINS = "url_contains"
    URL_MATCHES = "url_matches"
    TITLE_EQUALS = "title_equals"
    TITLE_CONTAINS = "title_contains"
    ELEMENT_EXISTS = "element_exists"
    ELEMENT_MISSING = "element_missing"
    ELEMENT_VISIBLE = "element_visible"
    ELEMENT_HIDDEN = "element_hidden"
    ELEMENT_COUNT = "element_count"
    TEXT_EQUALS = "text_equals"
    TEXT_CONTAINS = "text_contains"
    ATTR_EQUALS = "attr_equals"


class AssertionFailure(BrowserError):
    """Raised when a strict browser assertion does not hold."""

    def __init__(self, check: AssertionOutcome) -> None:
        super().__init__(
            check.message,
            code="ASSERTION_FAILED",
            details=check.to_dict(),
        )
        self.outcome = check


@dataclass(slots=True)
class AssertionOutcome:
    """Result of evaluating a single DOM or URL assertion."""

    assertion_type: AssertionType
    passed: bool
    message: str
    expected: Any = None
    actual: Any = None
    selector: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "assertion": self.assertion_type.value,
            "passed": self.passed,
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
            "selector": self.selector,
        }


async def evaluate_assertion(
    driver: BrowserDriver,
    assertion_type: AssertionType,
    *,
    expected: Any = None,
    selector: str | None = None,
    attribute: str | None = None,
    negate: bool = False,
) -> AssertionOutcome:
    """Evaluate a single assertion against ``driver`` and return an outcome."""
    actual: Any = None
    raw_passed = False

    if assertion_type == AssertionType.URL_EQUALS:
        actual = await driver.current_url()
        raw_passed = actual == str(expected)
    elif assertion_type == AssertionType.URL_CONTAINS:
        actual = await driver.current_url()
        raw_passed = str(expected) in actual
    elif assertion_type == AssertionType.URL_MATCHES:
        actual = await driver.current_url()
        raw_passed = re.search(str(expected), actual) is not None
    elif assertion_type == AssertionType.TITLE_EQUALS:
        actual = await driver.title()
        raw_passed = actual == str(expected)
    elif assertion_type == AssertionType.TITLE_CONTAINS:
        actual = await driver.title()
        raw_passed = str(expected) in actual
    else:
        if not selector:
            raise ActionValidationError(f"Assertion '{assertion_type.value}' requires a selector.")
        if assertion_type == AssertionType.ELEMENT_EXISTS:
            el = await driver.query_selector(selector)
            actual = el is not None
            raw_passed = actual
        elif assertion_type == AssertionType.ELEMENT_MISSING:
            el = await driver.query_selector(selector)
            actual = el is None
            raw_passed = actual
        elif assertion_type == AssertionType.ELEMENT_VISIBLE:
            el = await driver.query_selector(selector)
            actual = bool(el is not None and el.visible)
            raw_passed = actual
        elif assertion_type == AssertionType.ELEMENT_HIDDEN:
            el = await driver.query_selector(selector)
            actual = bool(el is None or not el.visible)
            raw_passed = actual
        elif assertion_type == AssertionType.ELEMENT_COUNT:
            actual = len(await driver.query_selector_all(selector))
            raw_passed = actual == int(expected)
        elif assertion_type == AssertionType.TEXT_EQUALS:
            el = await driver.query_selector(selector)
            actual = el.text if el is not None else None
            raw_passed = actual == str(expected)
        elif assertion_type == AssertionType.TEXT_CONTAINS:
            el = await driver.query_selector(selector)
            actual = el.text if el is not None else None
            raw_passed = actual is not None and str(expected) in actual
        elif assertion_type == AssertionType.ATTR_EQUALS:
            if not attribute:
                raise ActionValidationError("Assertion 'attr_equals' requires an 'attribute' name.")
            el = await driver.query_selector(selector)
            actual = el.get_attr(attribute) if el is not None else None
            raw_passed = actual == str(expected)

    passed = (not raw_passed) if negate else raw_passed
    qualifier = "NOT " if negate else ""
    target = f" on '{selector}'" if selector else ""
    status_word = "passed" if passed else "failed"
    message = (
        f"Assertion {qualifier}{assertion_type.value}{target} {status_word} "
        f"(expected={expected!r}, actual={actual!r})"
    )
    return AssertionOutcome(
        assertion_type=assertion_type,
        passed=passed,
        message=message,
        expected=expected,
        actual=actual,
        selector=selector,
    )


@dataclass(slots=True)
class AssertionSuite:
    """Runs multiple assertions and collects a consolidated pass/fail report."""

    outcomes: list[AssertionOutcome] = field(default_factory=list)

    async def check(
        self,
        driver: BrowserDriver,
        assertion_type: AssertionType,
        *,
        expected: Any = None,
        selector: str | None = None,
        attribute: str | None = None,
        negate: bool = False,
        strict: bool = False,
    ) -> AssertionOutcome:
        outcome = await evaluate_assertion(
            driver,
            assertion_type,
            expected=expected,
            selector=selector,
            attribute=attribute,
            negate=negate,
        )
        self.outcomes.append(outcome)
        if strict and not outcome.passed:
            raise AssertionFailure(outcome)
        return outcome

    @property
    def all_passed(self) -> bool:
        return all(o.passed for o in self.outcomes)

    def failed(self) -> list[AssertionOutcome]:
        return [o for o in self.outcomes if not o.passed]

    def summary(self) -> dict[str, Any]:
        return {
            "total": len(self.outcomes),
            "passed": sum(1 for o in self.outcomes if o.passed),
            "failed": sum(1 for o in self.outcomes if not o.passed),
            "all_passed": self.all_passed,
            "outcomes": [o.to_dict() for o in self.outcomes],
        }


class AssertHandler:
    """Action handler evaluating DOM/URL assertions from declarative specs."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_type = str(spec.require_param("assertion")).lower()
        try:
            atype = AssertionType(raw_type)
        except ValueError as exc:
            raise ActionValidationError(f"Unsupported assertion type: {raw_type!r}") from exc

        outcome = await evaluate_assertion(
            ctx.driver,
            atype,
            expected=spec.params.get("expected"),
            selector=spec.selector,
            attribute=spec.params.get("attribute"),
            negate=bool(spec.params.get("negate", False)),
        )
        if not outcome.passed:
            raise AssertionFailure(outcome)
        return ActionResult.success(spec, data=outcome.to_dict())


def make_assertion_handlers() -> dict[ActionKind, Any]:
    """Return mapping of assertion :class:`ActionKind` values to handlers."""
    return {ActionKind.ASSERT: AssertHandler()}
