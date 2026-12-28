"""Region cropping, padding, masking, compositing, and tiling utilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .base import BoundingBox, Frame


@dataclass(frozen=True, slots=True)
class TileSlice:
    """Sub-frame paired with its origin rectangle inside the parent frame."""

    box: BoundingBox
    frame: Frame


@dataclass(frozen=True, slots=True)
class MaskSpec:
    """Rectangular redaction or ignore-region mask specification."""

    box: BoundingBox
    fill: tuple[int, ...] = (0, 0, 0)
    reason: str = ""


def _validate_fill(frame: Frame, fill: tuple[int, ...]) -> bytes:
    """Normalize a fill tuple to match ``frame.channels``."""
    if len(fill) == frame.channels:
        return bytes(fill)
    if len(fill) == 1:
        return bytes([fill[0]] * frame.channels)
    if frame.channels == 4 and len(fill) == 3:
        return bytes((*fill, 255))
    raise ValueError(
        f"Fill color length {len(fill)} incompatible with {frame.color_space.value}"
    )


def crop_frame(frame: Frame, box: BoundingBox) -> Frame:
    """Extract the clipped rectangular sub-region defined by ``box``."""
    clipped = box.clip(frame.width, frame.height)
    if clipped.is_empty():
        raise ValueError(f"Crop box {box} does not overlap frame {frame.width}x{frame.height}")
    c = frame.channels
    row_bytes = clipped.width * c
    src = frame.pixels
    out = bytearray(clipped.height * row_bytes)
    for dy in range(clipped.height):
        src_start = ((clipped.y + dy) * frame.width + clipped.x) * c
        dst_start = dy * row_bytes
        out[dst_start : dst_start + row_bytes] = src[src_start : src_start + row_bytes]
    return Frame(
        width=clipped.width,
        height=clipped.height,
        pixels=bytes(out),
        color_space=frame.color_space,
        metadata=frame.metadata,
    )


def crop_with_padding(
    frame: Frame,
    box: BoundingBox,
    padding: int = 0,
    fill: tuple[int, ...] = (0, 0, 0),
) -> Frame:
    """Crop ``box`` expanded by ``padding``, filling out-of-bounds pixels with ``fill``."""
    if padding < 0:
        raise ValueError("padding must be non-negative")
    expanded = box.expand(padding)
    if expanded.is_empty():
        raise ValueError("Target padded crop box has zero area")
    fill_px = _validate_fill(frame, fill)
    c = frame.channels
    out = bytearray(fill_px * (expanded.width * expanded.height))

    overlap = expanded.intersection(frame.bounds)
    if overlap is not None:
        src = frame.pixels
        copy_len = overlap.width * c
        for y in range(overlap.y, overlap.y2):
            src_start = (y * frame.width + overlap.x) * c
            dst_x = overlap.x - expanded.x
            dst_y = y - expanded.y
            dst_start = (dst_y * expanded.width + dst_x) * c
            out[dst_start : dst_start + copy_len] = src[src_start : src_start + copy_len]

    return Frame(
        width=expanded.width,
        height=expanded.height,
        pixels=bytes(out),
        color_space=frame.color_space,
        metadata=frame.metadata,
    )


def mask_regions(
    frame: Frame,
    regions: Iterable[BoundingBox | MaskSpec],
    default_fill: tuple[int, ...] = (0, 0, 0),
) -> Frame:
    """Return a copy of ``frame`` with each specified region filled solidly."""
    out = bytearray(frame.pixels)
    c = frame.channels
    default_bytes = _validate_fill(frame, default_fill)

    for region in regions:
        if isinstance(region, MaskSpec):
            box = region.box
            fill_bytes = _validate_fill(frame, region.fill)
        else:
            box = region
            fill_bytes = default_bytes
        clipped = box.clip(frame.width, frame.height)
        if clipped.is_empty():
            continue
        row_fill = fill_bytes * clipped.width
        row_len = len(row_fill)
        for y in range(clipped.y, clipped.y2):
            start = (y * frame.width + clipped.x) * c
            out[start : start + row_len] = row_fill

    return Frame(
        width=frame.width,
        height=frame.height,
        pixels=bytes(out),
        color_space=frame.color_space,
        metadata=frame.metadata,
    )


def apply_binary_mask(
    frame: Frame,
    mask: bytes,
    fill: tuple[int, ...] = (0, 0, 0),
    invert: bool = False,
) -> Frame:
    """Zero/fill pixels according to a per-pixel binary mask buffer."""
    expected = frame.width * frame.height
    if len(mask) != expected:
        raise ValueError(f"Mask length {len(mask)} does not match pixel count {expected}")
    fill_bytes = _validate_fill(frame, fill)
    c = frame.channels
    out = bytearray(frame.pixels)
    for idx in range(expected):
        masked = mask[idx] != 0
        if invert:
            masked = not masked
        if masked:
            start = idx * c
            out[start : start + c] = fill_bytes
    return Frame(
        width=frame.width,
        height=frame.height,
        pixels=bytes(out),
        color_space=frame.color_space,
        metadata=frame.metadata,
    )


def paste_frame(base: Frame, patch: Frame, x: int, y: int) -> Frame:
    """Composite ``patch`` onto a copy of ``base`` at top-left offset ``(x, y)``."""
    if base.color_space is not patch.color_space:
        raise ValueError("Cannot paste frames with different color spaces")
    out = bytearray(base.pixels)
    c = base.channels
    target = BoundingBox(x, y, patch.width, patch.height)
    overlap = target.intersection(base.bounds)
    if overlap is not None:
        copy_len = overlap.width * c
        for oy in range(overlap.y, overlap.y2):
            px_start = ((oy - y) * patch.width + (overlap.x - x)) * c
            bx_start = (oy * base.width + overlap.x) * c
            out[bx_start : bx_start + copy_len] = patch.pixels[px_start : px_start + copy_len]
    return Frame(
        width=base.width,
        height=base.height,
        pixels=bytes(out),
        color_space=base.color_space,
        metadata=base.metadata,
    )


def create_region_mask(
    width: int,
    height: int,
    regions: Sequence[BoundingBox],
) -> bytes:
    """Build a binary byte mask with ``255`` inside any box in ``regions``."""
    if width <= 0 or height <= 0:
        raise ValueError("Mask dimensions must be positive")
    mask = bytearray(width * height)
    for box in regions:
        clipped = box.clip(width, height)
        if clipped.is_empty():
            continue
        row_ones = b"\xff" * clipped.width
        for y in range(clipped.y, clipped.y2):
            start = y * width + clipped.x
            mask[start : start + clipped.width] = row_ones
    return bytes(mask)


def tile_frame(
    frame: Frame,
    tile_width: int,
    tile_height: int,
    overlap: int = 0,
) -> list[TileSlice]:
    """Slice ``frame`` into a grid of overlapping :class:`TileSlice` tiles."""
    if tile_width <= 0 or tile_height <= 0:
        raise ValueError("Tile dimensions must be positive")
    if overlap < 0 or overlap >= min(tile_width, tile_height):
        raise ValueError("overlap must be in [0, min(tile_width, tile_height))")

    step_x = tile_width - overlap
    step_y = tile_height - overlap
    slices: list[TileSlice] = []
    y = 0
    while y < frame.height:
        x = 0
        bh = min(tile_height, frame.height - y)
        while x < frame.width:
            bw = min(tile_width, frame.width - x)
            box = BoundingBox(x, y, bw, bh)
            slices.append(TileSlice(box=box, frame=crop_frame(frame, box)))
            if x + bw >= frame.width:
                break
            x += step_x
        if y + bh >= frame.height:
            break
        y += step_y
    return slices
