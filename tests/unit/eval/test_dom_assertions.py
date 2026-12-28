from __future__ import annotations

import importlib
import re
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class DomSnapshot:
    url: str
    text: str
    attrs: dict[str, str]


def _evaluate_assertion(snap: DomSnapshot, kind: str, target: str, negate: bool = False) -> bool:
    if kind == "url_contains":
        matched = target in snap.url
    elif kind == "text_contains":
        matched = target.casefold() in snap.text.casefold()
    elif kind == "text_regex":
        matched = re.search(target, snap.text) is not None
    elif kind == "attr_equals":
        key, sep, val = target.partition("=")
        if not sep:
            raise ValueError("attr_equals target must use key=value format")
        matched = snap.attrs.get(key) == val
    else:
        raise ValueError(f"unsupported assertion kind: {kind}")
    return (not matched) if negate else matched


def test_aiba_eval_assertions_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.assertions")
    except ImportError:
        pytest.skip("aiba.eval.assertions is not installed in this environment")
    assert mod is not None


def test_url_and_case_insensitive_text_assertions() -> None:
    snap = DomSnapshot("https://shop.test/order/42", "Order Confirmed!", {"data-status": "paid"})
    assert _evaluate_assertion(snap, "url_contains", "/order/42")
    assert _evaluate_assertion(snap, "text_contains", "order confirmed")


def test_regex_and_attr_equals_assertions() -> None:
    snap = DomSnapshot("https://shop.test/done", "Total: $19.99", {"aria-live": "polite"})
    assert _evaluate_assertion(snap, "text_regex", r"\$\d+\.\d{2}")
    assert _evaluate_assertion(snap, "attr_equals", "aria-live=polite")
    assert not _evaluate_assertion(snap, "attr_equals", "aria-live=assertive")


def test_negation_is_exact_boolean_inverse() -> None:
    snap = DomSnapshot("https://shop.test", "Welcome", {})
    for target in ("Welcome", "Error"):
        pos = _evaluate_assertion(snap, "text_contains", target, negate=False)
        neg = _evaluate_assertion(snap, "text_contains", target, negate=True)
        assert neg is (not pos)


def test_invalid_assertion_kind_or_attr_format_raises() -> None:
    snap = DomSnapshot("https://shop.test", "", {})
    with pytest.raises(ValueError, match="unsupported"):
        _evaluate_assertion(snap, "xpath_magic", "//div")
    with pytest.raises(ValueError, match="key=value"):
        _evaluate_assertion(snap, "attr_equals", "missing_equals")
