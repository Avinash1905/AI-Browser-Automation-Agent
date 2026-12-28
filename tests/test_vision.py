"""Tests for visual differencing, perceptual hashing, SoM suppression, and cropping."""

from __future__ import annotations

from aiba.vision.base import BoundingBox, ColorSpace, Frame, VisualElement, non_max_suppression
from aiba.vision.cropping import crop_frame, mask_regions, paste_frame, tile_frame
from aiba.vision.screenshot_diff import (
    compute_ahash,
    compute_dhash,
    diff_frames,
    merge_changed_region,
    render_diff_overlay,
)


def test_frame_and_bounding_box_operations() -> None:
    frame = Frame.solid(16, 16, (10, 20, 30), ColorSpace.RGB)
    assert frame.get_pixel(0, 0) == (10, 20, 30)
    gray = frame.to_grayscale()
    assert gray.color_space is ColorSpace.GRAY
    assert len(frame.digest()) == 64

    a = BoundingBox(0, 0, 10, 10)
    b = BoundingBox(5, 0, 10, 10)
    assert a.intersection(b) == BoundingBox(5, 0, 5, 10)
    assert round(a.iou(b), 4) == 0.3333


def test_non_max_suppression_for_som_elements() -> None:
    elements = [
        VisualElement(element_id=1, box=BoundingBox(0, 0, 20, 20), label="btn", confidence=0.95),
        VisualElement(element_id=2, box=BoundingBox(1, 1, 20, 20), label="btn", confidence=0.60),
        VisualElement(element_id=3, box=BoundingBox(40, 40, 15, 15), label="input", confidence=0.80),
    ]
    kept = non_max_suppression(elements, iou_threshold=0.5)
    assert [el.element_id for el in kept] == [1, 3]


def test_screenshot_diff_and_perceptual_hashes() -> None:
    base = Frame.solid(32, 32, (20, 20, 20), ColorSpace.RGB)
    patch = Frame.solid(8, 8, (240, 40, 40), ColorSpace.RGB)
    after = paste_frame(base, patch, 4, 4)

    same = diff_frames(base, base)
    assert same.is_identical is True
    assert same.hash_similarity == 1.0

    changed = diff_frames(base, after, channel_tolerance=5)
    assert changed.changed_pixels == 64
    assert changed.diff_box == BoundingBox(4, 4, 8, 8)
    assert merge_changed_region(changed, 32, 32) is not None

    overlay = render_diff_overlay(after, changed, alpha=0.5)
    assert overlay.color_space is ColorSpace.RGB

    assert compute_ahash(base).similarity(compute_ahash(base)) == 1.0
    assert compute_dhash(base).similarity(compute_dhash(base)) == 1.0


def test_crop_mask_and_tile_frame() -> None:
    base = Frame.solid(32, 32, (100, 100, 100), ColorSpace.RGB)
    cropped = crop_frame(base, BoundingBox(8, 8, 10, 10))
    assert (cropped.width, cropped.height) == (10, 10)

    masked = mask_regions(base, [BoundingBox(0, 0, 4, 4)], default_fill=(0, 0, 0))
    assert masked.get_pixel(0, 0) == (0, 0, 0)
    assert masked.get_pixel(10, 10) == (100, 100, 100)

    tiles = tile_frame(base, tile_width=16, tile_height=16, overlap=0)
    assert len(tiles) == 4
