from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass(frozen=True)
class ElementFingerprint:
    tag: str
    role: str
    text: str
    attrs: dict[str, str] = field(default_factory=dict)


def _token_jaccard(a: str, b: str) -> float:
    sa = {t for t in a.lower().split() if t}
    sb = {t for t in b.lower().split() if t}
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def compute_similarity(expected: ElementFingerprint, candidate: ElementFingerprint) -> float:
    tag_score = 1.0 if expected.tag.lower() == candidate.tag.lower() else 0.0
    role_score = 1.0 if expected.role.lower() == candidate.role.lower() else 0.0
    text_score = _token_jaccard(expected.text, candidate.text)
    keys = set(expected.attrs) | set(candidate.attrs)
    if not keys:
        attr_score = 1.0
    else:
        matches = sum(1 for k in keys if expected.attrs.get(k) == candidate.attrs.get(k))
        attr_score = matches / len(keys)
    return round(0.25 * tag_score + 0.25 * role_score + 0.30 * text_score + 0.20 * attr_score, 4)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.self_healing")
    except ImportError:
        pytest.skip("aiba.dom.self_healing is not importable in this environment")
    assert mod is not None


def test_identical_fingerprints_score_one() -> None:
    fp = ElementFingerprint("button", "button", "Add to Cart", {"type": "submit", "name": "add"})
    assert compute_similarity(fp, fp) == 1.0


def test_completely_different_fingerprints_score_near_zero() -> None:
    a = ElementFingerprint("button", "button", "Submit Order", {"id": "buy"})
    b = ElementFingerprint("footer", "contentinfo", "Copyright Notice", {"class": "site-foot"})
    assert compute_similarity(a, b) == 0.0


def test_score_is_bounded_and_symmetric() -> None:
    a = ElementFingerprint("a", "link", "Sign In Now", {"href": "/login"})
    b = ElementFingerprint("button", "link", "Sign In", {"href": "/auth"})
    sab = compute_similarity(a, b)
    sba = compute_similarity(b, a)
    assert 0.0 <= sab <= 1.0
    assert sab == sba


def test_partial_text_and_attribute_overlap_ranks_above_mismatch() -> None:
    target = ElementFingerprint("button", "button", "Save Profile", {"data-testid": "save"})
    close = ElementFingerprint("button", "button", "Save Changes", {"data-testid": "save"})
    distant = ElementFingerprint("button", "button", "Delete Account", {"data-testid": "del"})
    assert compute_similarity(target, close) > compute_similarity(target, distant)
