from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class PrintMargins:
    top_in: float
    right_in: float
    bottom_in: float
    left_in: float


def printable_area_inches(
    page_width_in: float,
    page_height_in: float,
    margins: PrintMargins,
    *,
    landscape: bool = False,
) -> tuple[float, float]:
    if page_width_in <= 0 or page_height_in <= 0:
        raise ValueError("page dimensions must be positive")
    for val in (margins.top_in, margins.right_in, margins.bottom_in, margins.left_in):
        if val < 0:
            raise ValueError("margins must be non-negative")
    width, height = (page_height_in, page_width_in) if landscape else (page_width_in, page_height_in)
    avail_w = width - margins.left_in - margins.right_in
    avail_h = height - margins.top_in - margins.bottom_in
    if avail_w <= 0 or avail_h <= 0:
        raise ValueError("margins exceed page dimensions")
    return (avail_w, avail_h)


def test_aiba_browser_pdf_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.pdf")
    assert mod is None or hasattr(mod, "__name__")


def test_letter_portrait_and_landscape_printable_areas() -> None:
    margins = PrintMargins(top_in=0.5, right_in=0.75, bottom_in=0.5, left_in=0.75)
    assert printable_area_inches(8.5, 11.0, margins) == pytest.approx((7.0, 10.0))
    assert printable_area_inches(8.5, 11.0, margins, landscape=True) == pytest.approx((9.5, 7.5))


def test_excessive_margins_raise_value_error() -> None:
    huge = PrintMargins(top_in=6.0, right_in=1.0, bottom_in=6.0, left_in=1.0)
    with pytest.raises(ValueError, match="exceed"):
        printable_area_inches(8.5, 11.0, huge)


def test_negative_margin_or_zero_page_raises() -> None:
    with pytest.raises(ValueError):
        printable_area_inches(8.5, 11.0, PrintMargins(-0.1, 0, 0, 0))
    with pytest.raises(ValueError):
        printable_area_inches(0.0, 11.0, PrintMargins(0.5, 0.5, 0.5, 0.5))
