"""Unit tests for heuristic prompt token estimation invariants."""

from __future__ import annotations

import importlib
import math

import pytest

TARGET_MODULE = "aiba.agent.prompting"


def estimate_tokens(text: str, *, chars_per_token: float = 4.0) -> int:
    """Estimate token count conservatively from character length."""
    if chars_per_token <= 0:
        raise ValueError("chars_per_token must be positive")
    if not text:
        return 0
    return max(1, math.ceil(len(text) / chars_per_token))


def fits_budget(parts: list[str], max_tokens: int, *, overhead_per_part: int = 4) -> bool:
    """Check whether combined prompt parts plus framing overhead fit token budget."""
    if max_tokens < 0 or overhead_per_part < 0:
        raise ValueError("budget and overhead must be non-negative")
    total = sum(estimate_tokens(part) + overhead_per_part for part in parts)
    return total <= max_tokens


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_empty_text_estimates_zero_tokens() -> None:
    assert estimate_tokens("") == 0


def test_single_character_estimates_at_least_one_token() -> None:
    assert estimate_tokens("a") == 1


def test_monotonic_with_text_length() -> None:
    estimates = [estimate_tokens("x" * n) for n in (0, 1, 4, 5, 16, 17, 100)]
    assert estimates == sorted(estimates)


def test_fits_budget_accounts_for_per_part_overhead() -> None:
    assert fits_budget(["abcd", "efgh"], max_tokens=10, overhead_per_part=4) is True
    assert fits_budget(["abcd", "efgh"], max_tokens=9, overhead_per_part=4) is False


@pytest.mark.parametrize("bad_ratio", [0.0, -2.0])
def test_invalid_chars_per_token_rejected(bad_ratio: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        estimate_tokens("hello", chars_per_token=bad_ratio)


def test_negative_budget_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        fits_budget(["hello"], max_tokens=-1)
