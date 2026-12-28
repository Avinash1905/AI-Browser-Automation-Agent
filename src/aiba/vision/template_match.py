"""Pure-stdlib sliding-window visual template matching for UI localization."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Sequence

from .base import BoundingBox, ColorSpace, Frame, VisualElement, non_max_suppression


class MatchMetric(str, Enum):
    """Similarity scoring metric for template matching."""

    NCC = "ncc"
    SAD = "sad"


@dataclass(frozen=True, slots=True)
class TemplateMatch:
    """Single candidate detection of a template inside a haystack frame."""

    box: BoundingBox
    score: float
    metric: MatchMetric
    scale: float = 1.0

    def to_visual_element(self, element_id: int, label: str = "template") -> VisualElement:
        """Convert this match into a :class:`VisualElement`."""
        return VisualElement(
            element_id=element_id,
            box=self.box,
            label=label,
            confidence=max(0.0, min(1.0, self.score)),
            attributes={"metric": self.metric.value, "scale": f"{self.scale:.3f}"},
        )


def _resize_gray_nearest(frame: Frame, new_w: int, new_h: int) -> Frame:
    """Nearest-neighbor resize for a grayscale frame."""
    gray = frame.to_grayscale()
    src = gray.pixels
    sw, sh = gray.width, gray.height
    out = bytearray(new_w * new_h)
    for y in range(new_h):
        sy = min(sh - 1, int(y * sh / new_h))
        src_row = sy * sw
        dst_row = y * new_w
        for x in range(new_w):
            sx = min(sw - 1, int(x * sw / new_w))
            out[dst_row + x] = src[src_row + sx]
    return Frame(
        width=new_w,
        height=new_h,
        pixels=bytes(out),
        color_space=ColorSpace.GRAY,
        metadata=frame.metadata,
    )


def _score_sad(
    hay_px: bytes,
    hay_w: int,
    tpl_px: bytes,
    tpl_w: int,
    tpl_h: int,
    ox: int,
    oy: int,
) -> float:
    """Normalized inverse Sum of Absolute Differences in ``[0, 1]``."""
    total_abs = 0
    for ty in range(tpl_h):
        h_row = (oy + ty) * hay_w + ox
        t_row = ty * tpl_w
        for tx in range(tpl_w):
            total_abs += abs(hay_px[h_row + tx] - tpl_px[t_row + tx])
    max_diff = tpl_w * tpl_h * 255
    return 1.0 - (total_abs / max_diff)


def _prepare_ncc_template(tpl_px: bytes) -> tuple[list[float], float]:
    """Center template intensities and compute their L2 norm."""
    n = len(tpl_px)
    mean = sum(tpl_px) / n
    centered = [float(p) - mean for p in tpl_px]
    norm = math.sqrt(sum(v * v for v in centered))
    return centered, norm


def _score_ncc(
    hay_px: bytes,
    hay_w: int,
    tpl_centered: list[float],
    tpl_norm: float,
    tpl_w: int,
    tpl_h: int,
    ox: int,
    oy: int,
) -> float:
    """Normalized cross-correlation clamped to ``[0.0, 1.0]``."""
    if tpl_norm == 0.0:
        # Constant template fallback: compare inverse SAD against first pixel.
        return 0.0
    n = tpl_w * tpl_h
    patch_sum = 0
    for ty in range(tpl_h):
        h_row = (oy + ty) * hay_w + ox
        for tx in range(tpl_w):
            patch_sum += hay_px[h_row + tx]
    patch_mean = patch_sum / n

    dot = 0.0
    patch_sq = 0.0
    k = 0
    for ty in range(tpl_h):
        h_row = (oy + ty) * hay_w + ox
        for tx in range(tpl_w):
            dv = hay_px[h_row + tx] - patch_mean
            dot += dv * tpl_centered[k]
            patch_sq += dv * dv
            k += 1
    patch_norm = math.sqrt(patch_sq)
    if patch_norm == 0.0:
        return 0.0
    corr = dot / (patch_norm * tpl_norm)
    return max(0.0, min(1.0, corr))


def match_template(
    haystack: Frame,
    template: Frame,
    *,
    metric: MatchMetric = MatchMetric.NCC,
    threshold: float = 0.8,
    stride: int = 1,
    nms_iou: float = 0.3,
    search_region: BoundingBox | None = None,
    scale: float = 1.0,
) -> list[TemplateMatch]:
    """Scan ``haystack`` for occurrences of ``template`` above ``threshold``."""
    if stride <= 0:
        raise ValueError("stride must be positive")
    if not (0.0 <= threshold <= 1.0):
        raise ValueError("threshold must be in [0, 1]")
    if template.width > haystack.width or template.height > haystack.height:
        return []

    hay_gray = haystack.to_grayscale()
    tpl_gray = template.to_grayscale()
    hay_px = hay_gray.pixels
    tpl_px = tpl_gray.pixels
    tw, th = tpl_gray.width, tpl_gray.height

    region = (
        search_region.clip(hay_gray.width, hay_gray.height)
        if search_region is not None
        else hay_gray.bounds
    )
    max_x = region.x2 - tw
    max_y = region.y2 - th
    if max_x < region.x or max_y < region.y:
        return []

    tpl_centered: list[float] = []
    tpl_norm = 0.0
    effective_metric = metric
    if metric is MatchMetric.NCC:
        tpl_centered, tpl_norm = _prepare_ncc_template(tpl_px)
        if tpl_norm == 0.0:
            effective_metric = MatchMetric.SAD

    candidates: list[TemplateMatch] = []
    for y in range(region.y, max_y + 1, stride):
        for x in range(region.x, max_x + 1, stride):
            if effective_metric is MatchMetric.NCC:
                score = _score_ncc(hay_px, hay_gray.width, tpl_centered, tpl_norm, tw, th, x, y)
            else:
                score = _score_sad(hay_px, hay_gray.width, tpl_px, tw, th, x, y)
            if score >= threshold:
                candidates.append(
                    TemplateMatch(
                        box=BoundingBox(x, y, tw, th),
                        score=score,
                        metric=effective_metric,
                        scale=scale,
                    )
                )

    if not candidates:
        return []
    elements = [m.to_visual_element(i) for i, m in enumerate(candidates)]
    kept = non_max_suppression(elements, iou_threshold=nms_iou)
    kept_ids = {el.element_id for el in kept}
    return sorted(
        (m for i, m in enumerate(candidates) if i in kept_ids),
        key=lambda m: m.score,
        reverse=True,
    )


def find_best_match(
    haystack: Frame,
    template: Frame,
    *,
    metric: MatchMetric = MatchMetric.NCC,
    threshold: float = 0.7,
    stride: int = 1,
) -> TemplateMatch | None:
    """Return the highest-scoring template match or ``None`` if below threshold."""
    matches = match_template(
        haystack,
        template,
        metric=metric,
        threshold=threshold,
        stride=stride,
    )
    return matches[0] if matches else None


def match_multi_scale(
    haystack: Frame,
    template: Frame,
    scales: Sequence[float] = (0.75, 1.0, 1.25),
    *,
    metric: MatchMetric = MatchMetric.NCC,
    threshold: float = 0.8,
    stride: int = 2,
    nms_iou: float = 0.3,
) -> list[TemplateMatch]:
    """Run template matching across multiple scale factors and merge via NMS."""
    all_matches: list[TemplateMatch] = []
    for scale in scales:
        if scale <= 0.0:
            raise ValueError(f"Scale must be positive, got {scale}")
        nw = max(1, int(round(template.width * scale)))
        nh = max(1, int(round(template.height * scale)))
        if nw > haystack.width or nh > haystack.height:
            continue
        scaled = template if scale == 1.0 else _resize_gray_nearest(template, nw, nh)
        all_matches.extend(
            match_template(
                haystack,
                scaled,
                metric=metric,
                threshold=threshold,
                stride=stride,
                nms_iou=nms_iou,
                scale=scale,
            )
        )
    if not all_matches:
        return []
    elements = [m.to_visual_element(i) for i, m in enumerate(all_matches)]
    kept = non_max_suppression(elements, iou_threshold=nms_iou)
    kept_ids = {el.element_id for el in kept}
    return sorted(
        (m for i, m in enumerate(all_matches) if i in kept_ids),
        key=lambda m: m.score,
        reverse=True,
    )
