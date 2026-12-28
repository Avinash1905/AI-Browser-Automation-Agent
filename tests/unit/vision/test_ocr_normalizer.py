from __future__ import annotations

import importlib
import re
import unicodedata
from dataclasses import dataclass

import pytest

_LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "\u00a0": " "})


@dataclass(frozen=True)
class OcrToken:
    text: str
    confidence: float
    line_index: int


def _normalize_text(raw: str) -> str:
    folded = unicodedata.normalize("NFKC", raw).translate(_LIGATURES)
    return re.sub(r"\s+", " ", folded).strip()


def _filter_and_dedupe(tokens: list[OcrToken], min_conf: float = 0.6) -> list[OcrToken]:
    if not (0.0 <= min_conf <= 1.0):
        raise ValueError("min_conf must be in [0, 1]")
    seen: set[tuple[int, str]] = set()
    output: list[OcrToken] = []
    for tok in sorted(tokens, key=lambda t: (t.line_index, -t.confidence)):
        norm = _normalize_text(tok.text)
        if not norm or tok.confidence < min_conf:
            continue
        key = (tok.line_index, norm.casefold())
        if key in seen:
            continue
        seen.add(key)
        output.append(OcrToken(text=norm, confidence=tok.confidence, line_index=tok.line_index))
    return output


def test_aiba_ocr_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.ocr")
    except ImportError:
        pytest.skip("aiba.vision.ocr is not installed in this environment")
    assert mod is not None


def test_normalize_collapses_whitespace_and_nbsp() -> None:
    assert _normalize_text("  Sign\u00a0\tin   Now \n") == "Sign in Now"


def test_normalize_folds_ligatures_and_is_idempotent() -> None:
    raw = "  Conﬁrm   ﬂow  "
    once = _normalize_text(raw)
    assert once == "Confirm flow"
    assert _normalize_text(once) == once


def test_filter_drops_low_confidence_and_blank_tokens() -> None:
    tokens = [
        OcrToken("Submit", 0.92, 0),
        OcrToken("noise", 0.25, 0),
        OcrToken("   ", 0.99, 0),
    ]
    result = _filter_and_dedupe(tokens, min_conf=0.6)
    assert [t.text for t in result] == ["Submit"]


def test_dedupe_keeps_highest_confidence_token_per_line() -> None:
    tokens = [
        OcrToken("Checkout", 0.70, 1),
        OcrToken(" checkout ", 0.95, 1),
        OcrToken("Checkout", 0.88, 2),
    ]
    result = _filter_and_dedupe(tokens, min_conf=0.5)
    assert len(result) == 2
    assert result[0].confidence == 0.95
    assert result[0].line_index == 1
    assert result[1].line_index == 2


def test_filter_rejects_invalid_confidence_threshold() -> None:
    with pytest.raises(ValueError, match="min_conf"):
        _filter_and_dedupe([], min_conf=-0.1)
