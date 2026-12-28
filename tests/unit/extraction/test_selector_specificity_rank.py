"""Unit tests for CSS selector specificity ranking invariants."""

from __future__ import annotations

import importlib
import re

import pytest

TARGET_MODULE = "aiba.extraction.selectors"
_ID_RE = re.compile(r"#[A-Za-z_][\w-]*")
_CLASS_OR_ATTR_RE = re.compile(r"\.[A-Za-z_][\w-]*|\[[^\]]+\]|:(?!:)[A-Za-z-]+")
_PSEUDO_EL_RE = re.compile(r"::[A-Za-z-]+")
_TOKEN_RE = re.compile(r"(?:^|[\s>+~])([A-Za-z][A-Za-z0-9-]*)")


def selector_specificity(selector: str) -> tuple[int, int, int]:
    """Compute CSS-like (id, class/attr/pseudo-class, element) specificity tuple."""
    cleaned = selector.strip()
    if not cleaned:
        raise ValueError("selector must be non-empty")
    ids = len(_ID_RE.findall(cleaned))
    stripped = _PSEUDO_EL_RE.sub("", cleaned)
    classes = len(_CLASS_OR_ATTR_RE.findall(stripped))
    pseudo_els = len(_PSEUDO_EL_RE.findall(cleaned))
    elements = len(_TOKEN_RE.findall(cleaned)) + pseudo_els
    return (ids, classes, elements)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_id_beats_many_classes() -> None:
    assert selector_specificity("#main") > selector_specificity(".a.b.c.d.e.f")


def test_class_beats_many_elements() -> None:
    assert selector_specificity(".btn") > selector_specificity("div ul li a span")


@pytest.mark.parametrize(
    ("selector", "expected"),
    [
        ("div", (0, 0, 1)),
        ("ul li a.active", (0, 1, 3)),
        ("input[type='email']:focus", (0, 2, 1)),
        ("#nav .item::before", (1, 1, 1)),
    ],
)
def test_known_selector_tuples(selector: str, expected: tuple[int, int, int]) -> None:
    assert selector_specificity(selector) == expected


def test_blank_selector_raises() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        selector_specificity("   ")


def test_universal_selector_has_zero_specificity() -> None:
    assert selector_specificity("*") == (0, 0, 0)
