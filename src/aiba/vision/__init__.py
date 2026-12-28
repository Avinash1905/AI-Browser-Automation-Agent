"""Core vision primitives and schemas for browser screenshot analysis."""

from .base import (
    BoundingBox,
    ColorSpace,
    Frame,
    FrameMetadata,
    NormalizedBox,
    VisualElement,
    compute_box_union,
    non_max_suppression,
)

__all__ = [
    "BoundingBox",
    "ColorSpace",
    "Frame",
    "FrameMetadata",
    "NormalizedBox",
    "VisualElement",
    "compute_box_union",
    "non_max_suppression",
]
