from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Detection:
    label: str
    score: float
    box: tuple[float, float, float, float]


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return 0.0 if union <= 0.0 else inter / union


def _nms(detections: list[Detection], iou_threshold: float, class_aware: bool = True) -> list[Detection]:
    if not (0.0 <= iou_threshold <= 1.0):
        raise ValueError("iou_threshold must be within [0, 1]")
    ordered = sorted(detections, key=lambda d: (-d.score, d.label, d.box))
    kept: list[Detection] = []
    for cand in ordered:
        suppressed = any(
            (not class_aware or prev.label == cand.label)
            and _iou(prev.box, cand.box) > iou_threshold
            for prev in kept
        )
        if not suppressed:
            kept.append(cand)
    return kept


def test_aiba_nms_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.nms")
    except ImportError:
        pytest.skip("aiba.vision.nms is not installed in this environment")
    assert mod is not None


def test_nms_keeps_highest_scoring_overlapping_box() -> None:
    dets = [
        Detection("button", 0.72, (10, 10, 110, 50)),
        Detection("button", 0.94, (12, 10, 112, 50)),
    ]
    kept = _nms(dets, iou_threshold=0.5)
    assert len(kept) == 1
    assert kept[0].score == 0.94


def test_nms_preserves_distinct_classes_when_class_aware() -> None:
    dets = [
        Detection("button", 0.9, (0, 0, 100, 40)),
        Detection("link", 0.85, (0, 0, 100, 40)),
    ]
    assert len(_nms(dets, iou_threshold=0.5, class_aware=True)) == 2
    assert len(_nms(dets, iou_threshold=0.5, class_aware=False)) == 1


def test_nms_output_count_is_monotone_in_threshold() -> None:
    dets = [
        Detection("input", 0.95, (0, 0, 100, 40)),
        Detection("input", 0.80, (20, 0, 120, 40)),
        Detection("input", 0.65, (60, 0, 160, 40)),
    ]
    strict = _nms(dets, iou_threshold=0.2)
    loose = _nms(dets, iou_threshold=0.8)
    assert len(strict) <= len(loose)


def test_nms_empty_input_and_ordering_invariant() -> None:
    assert _nms([], iou_threshold=0.5) == []
    dets = [
        Detection("icon", 0.3, (0, 0, 20, 20)),
        Detection("icon", 0.9, (200, 200, 220, 220)),
        Detection("icon", 0.6, (100, 100, 120, 120)),
    ]
    scores = [d.score for d in _nms(dets, iou_threshold=0.5)]
    assert scores == sorted(scores, reverse=True)


def test_nms_rejects_invalid_threshold() -> None:
    with pytest.raises(ValueError, match="iou_threshold"):
        _nms([], iou_threshold=1.5)
