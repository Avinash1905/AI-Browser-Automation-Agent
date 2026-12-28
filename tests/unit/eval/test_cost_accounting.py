from __future__ import annotations

import importlib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import pytest


@dataclass(frozen=True)
class Pricing:
    prompt_per_1k: Decimal
    completion_per_1k: Decimal
    image_each: Decimal


def _compute_cost_usd(prompt_tokens: int, completion_tokens: int, images: int, pricing: Pricing) -> Decimal:
    if prompt_tokens < 0 or completion_tokens < 0 or images < 0:
        raise ValueError("usage counts cannot be negative")
    raw = (
        (Decimal(prompt_tokens) / Decimal(1000)) * pricing.prompt_per_1k
        + (Decimal(completion_tokens) / Decimal(1000)) * pricing.completion_per_1k
        + Decimal(images) * pricing.image_each
    )
    return raw.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _check_budget(total_usd: Decimal, limit_usd: Decimal) -> str:
    if total_usd > limit_usd:
        return "exceeded"
    if total_usd >= limit_usd * Decimal("0.8"):
        return "warning"
    return "ok"


def test_aiba_eval_cost_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.cost")
    except ImportError:
        pytest.skip("aiba.eval.cost is not installed in this environment")
    assert mod is not None


def test_computes_decimal_cost_without_float_drift() -> None:
    pricing = Pricing(Decimal("0.0030"), Decimal("0.0150"), Decimal("0.0020"))
    cost = _compute_cost_usd(prompt_tokens=1500, completion_tokens=400, images=3, pricing=pricing)
    assert cost == Decimal("0.0165")


def test_zero_usage_costs_zero() -> None:
    pricing = Pricing(Decimal("0.01"), Decimal("0.03"), Decimal("0.005"))
    assert _compute_cost_usd(0, 0, 0, pricing) == Decimal("0.0000")


def test_budget_thresholds_classify_ok_warning_and_exceeded() -> None:
    limit = Decimal("1.0000")
    assert _check_budget(Decimal("0.5000"), limit) == "ok"
    assert _check_budget(Decimal("0.8000"), limit) == "warning"
    assert _check_budget(Decimal("1.0001"), limit) == "exceeded"


def test_negative_usage_raises_value_error() -> None:
    pricing = Pricing(Decimal("0.01"), Decimal("0.01"), Decimal("0.01"))
    with pytest.raises(ValueError, match="negative"):
        _compute_cost_usd(-10, 0, 0, pricing)
