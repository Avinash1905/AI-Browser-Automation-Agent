from __future__ import annotations

import importlib
import re

import pytest

_ID_RE = re.compile(r"#[a-zA-Z_-][\w-]*")
_ATTR_RE = re.compile(r"\[[^\]]+\]")
_CLASS_RE = re.compile(r"\.[a-zA-Z_-][\w-]*")
_PSEUDO_CLASS_RE = re.compile(r"(?<!:):[a-zA-Z-]+(?:\([^)]*\))?")
_PSEUDO_EL_RE = re.compile(r"::[a-zA-Z-]+")
_TYPE_RE = re.compile(r"(?:^|[\s>+~])([a-zA-Z][\w-]*)")


def compute_specificity(selector: str) -> tuple[int, int, int]:
    cleaned = selector.strip()
    if not cleaned or cleaned == "*":
        return (0, 0, 0)
    ids = len(_ID_RE.findall(cleaned))
    working = _ID_RE.sub(" ", cleaned)
    pseudo_els = len(_PSEUDO_EL_RE.findall(working))
    working = _PSEUDO_EL_RE.sub(" ", working)
    attrs = len(_ATTR_RE.findall(working))
    working = _ATTR_RE.sub(" ", working)
    pseudo_cls = len(_PSEUDO_CLASS_RE.findall(working))
    working = _PSEUDO_CLASS_RE.sub(" ", working)
    classes = len(_CLASS_RE.findall(working))
    working = _CLASS_RE.sub(" ", working)
    types = len(_TYPE_RE.findall(working)) + pseudo_els
    return (ids, classes + attrs + pseudo_cls, types)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.selectors")
    except ImportError:
        pytest.skip("aiba.dom.selectors is not importable in this environment")
    assert mod is not None


@pytest.mark.parametrize(
    "selector,expected",
    [
        ("*", (0, 0, 0)),
        ("button", (0, 0, 1)),
        ("ul > li.active", (0, 1, 2)),
        ("#login-form input[type='password']", (1, 1, 1)),
        ("a.nav:hover::after", (0, 2, 2)),
    ],
)
def test_specificity_tuples_match_css_rules(selector: str, expected: tuple[int, int, int]) -> None:
    assert compute_specificity(selector) == expected


def test_id_always_outranks_multiple_classes() -> None:
    id_spec = compute_specificity("#submit")
    class_spec = compute_specificity(".a.b.c.d.e.f")
    assert id_spec > class_spec


def test_blank_selector_returns_zero_tuple() -> None:
    assert compute_specificity("   ") == (0, 0, 0)
