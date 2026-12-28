"""Pixel-buffer differencing and perceptual hashing for screenshot comparison."""

from __future__ import annotations

from dataclasses import dataclass
import math

from .base import BoundingBox, ColorSpace, Frame, compute_box_union


@dataclass(frozen=True, slots=True)
class PerceptualHash:
    """Compact bit-packed perceptual hash of a :class:`Frame`."""

    algorithm: str
    bits: int
    bit_count: int

    def hamming_distance(self, other: PerceptualHash) -> int:
        """Compute bit-level Hamming distance to another compatible hash."""
        if self.algorithm != other.algorithm or self.bit_count != other.bit_count:
            raise ValueError("Cannot compare hashes with different algorithm or size")
        return (self.bits ^ other.bits).bit_count()

    def similarity(self, other: PerceptualHash) -> float:
        """Return similarity score in ``[0.0, 1.0]`` where 1.0 is identical."""
        dist = self.hamming_distance(other)
        return 1.0 - (dist / self.bit_count)

    def to_hex(self) -> str:
        """Encode the hash integer as a zero-padded hexadecimal string."""
        width = (self.bit_count + 3) // 4
        return f"{self.bits:0{width}x}"


@dataclass(frozen=True, slots=True)
class DiffResult:
    """Summary of visual differences between two aligned frames."""

    changed_pixels: int
    total_pixels: int
    change_ratio: float
    mean_abs_error: float
    rmse: float
    hash_distance: int
    hash_similarity: float
    diff_box: BoundingBox | None
    changed_mask: bytes

    @property
    def is_identical(self) -> bool:
        """Return ``True`` if no pixels exceeded the comparison tolerance."""
        return self.changed_pixels == 0


def _downsample_gray(frame: Frame, target_w: int, target_h: int) -> list[float]:
    """Box-filter a frame into a ``target_w x target_h`` grayscale float grid."""
    gray = frame.to_grayscale()
    src = gray.pixels
    sw, sh = gray.width, gray.height
    out: list[float] = []
    for ty in range(target_h):
        y0 = int(ty * sh / target_h)
        y1 = max(y0 + 1, int((ty + 1) * sh / target_h))
        y1 = min(sh, y1)
        for tx in range(target_w):
            x0 = int(tx * sw / target_w)
            x1 = max(x0 + 1, int((tx + 1) * sw / target_w))
            x1 = min(sw, x1)
            total = 0
            count = 0
            for y in range(y0, y1):
                row_offset = y * sw
                for x in range(x0, x1):
                    total += src[row_offset + x]
                    count += 1
            out.append(total / count if count else 0.0)
    return out


def compute_ahash(frame: Frame, hash_size: int = 8) -> PerceptualHash:
    """Compute an average perceptual hash (aHash) of ``hash_size x hash_size`` bits."""
    if hash_size < 2:
        raise ValueError("hash_size must be at least 2")
    grid = _downsample_gray(frame, hash_size, hash_size)
    mean_val = sum(grid) / len(grid)
    bits = 0
    for val in grid:
        bits = (bits << 1) | (1 if val >= mean_val else 0)
    return PerceptualHash(algorithm="ahash", bits=bits, bit_count=hash_size * hash_size)


def compute_dhash(frame: Frame, hash_size: int = 8) -> PerceptualHash:
    """Compute a horizontal gradient difference hash (dHash)."""
    if hash_size < 2:
        raise ValueError("hash_size must be at least 2")
    width = hash_size + 1
    grid = _downsample_gray(frame, width, hash_size)
    bits = 0
    for y in range(hash_size):
        row = y * width
        for x in range(hash_size):
            bits = (bits << 1) | (1 if grid[row + x] < grid[row + x + 1] else 0)
    return PerceptualHash(algorithm="dhash", bits=bits, bit_count=hash_size * hash_size)


def extract_diff_blocks(
    changed_mask: bytes,
    width: int,
    height: int,
    block_size: int = 16,
) -> list[BoundingBox]:
    """Group non-zero pixels in ``changed_mask`` into coarse grid bounding boxes."""
    if len(changed_mask) != width * height:
        raise ValueError("changed_mask length does not match frame dimensions")
    if block_size <= 0:
        raise ValueError("block_size must be positive")
    boxes: list[BoundingBox] = []
    for by in range(0, height, block_size):
        bh = min(block_size, height - by)
        for bx in range(0, width, block_size):
            bw = min(block_size, width - bx)
            hit = False
            for y in range(by, by + bh):
                row_start = y * width + bx
                if any(changed_mask[row_start : row_start + bw]):
                    hit = True
                    break
            if hit:
                boxes.append(BoundingBox(bx, by, bw, bh))
    return boxes


def _normalize_pair(before: Frame, after: Frame) -> tuple[bytes, bytes, int]:
    """Return comparable raw byte buffers and channel count for two frames."""
    if before.width != after.width or before.height != after.height:
        raise ValueError(
            f"Frame size mismatch: {before.width}x{before.height} vs {after.width}x{after.height}"
        )
    if before.color_space is after.color_space:
        return before.pixels, after.pixels, before.channels
    gb = before.to_grayscale()
    ga = after.to_grayscale()
    return gb.pixels, ga.pixels, 1


def diff_frames(
    before: Frame,
    after: Frame,
    channel_tolerance: int = 8,
    hash_size: int = 8,
) -> DiffResult:
    """Compare two same-sized frames at pixel and perceptual-hash granularity."""
    if channel_tolerance < 0:
        raise ValueError("channel_tolerance must be non-negative")
    buf_a, buf_b, channels = _normalize_pair(before, after)
    total_pixels = before.width * before.height
    mask = bytearray(total_pixels)

    changed = 0
    sum_abs = 0
    sum_sq = 0
    min_x, min_y = before.width, before.height
    max_x, max_y = -1, -1

    for idx in range(total_pixels):
        base = idx * channels
        max_delta = 0
        for ch in range(channels):
            d = abs(buf_a[base + ch] - buf_b[base + ch])
            sum_abs += d
            sum_sq += d * d
            if d > max_delta:
                max_delta = d
        if max_delta > channel_tolerance:
            mask[idx] = 255
            changed += 1
            y, x = divmod(idx, before.width)
            if x < min_x:
                min_x = x
            if y < min_y:
                min_y = y
            if x > max_x:
                max_x = x
            if y > max_y:
                max_y = y

    total_samples = total_pixels * channels
    mae = sum_abs / total_samples
    rmse = math.sqrt(sum_sq / total_samples)
    diff_box = (
        BoundingBox.from_xyxy(min_x, min_y, max_x + 1, max_y + 1) if changed else None
    )

    ha = compute_dhash(before, hash_size=hash_size)
    hb = compute_dhash(after, hash_size=hash_size)
    return DiffResult(
        changed_pixels=changed,
        total_pixels=total_pixels,
        change_ratio=changed / total_pixels,
        mean_abs_error=mae,
        rmse=rmse,
        hash_distance=ha.hamming_distance(hb),
        hash_similarity=ha.similarity(hb),
        diff_box=diff_box,
        changed_mask=bytes(mask),
    )


def render_diff_overlay(
    after: Frame,
    diff: DiffResult,
    highlight: tuple[int, int, int] = (255, 48, 48),
    alpha: float = 0.65,
) -> Frame:
    """Blend changed pixels onto an RGB copy of ``after`` for visual inspection."""
    if not (0.0 <= alpha <= 1.0):
        raise ValueError("alpha must be within [0, 1]")
    total = after.width * after.height
    out = bytearray(total * 3)
    src = after.pixels
    c = after.channels
    hr, hg, hb = highlight
    inv = 1.0 - alpha

    for i in range(total):
        s_idx = i * c
        if after.color_space is ColorSpace.GRAY:
            r = g = b = src[s_idx]
        else:
            r, g, b = src[s_idx], src[s_idx + 1], src[s_idx + 2]
        o_idx = i * 3
        if diff.changed_mask[i]:
            out[o_idx] = int(r * inv + hr * alpha)
            out[o_idx + 1] = int(g * inv + hg * alpha)
            out[o_idx + 2] = int(b * inv + hb * alpha)
        else:
            out[o_idx] = r
            out[o_idx + 1] = g
            out[o_idx + 2] = b

    return Frame(
        width=after.width,
        height=after.height,
        pixels=bytes(out),
        color_space=ColorSpace.RGB,
        metadata=after.metadata,
    )


def merge_changed_region(diff: DiffResult, width: int, height: int) -> BoundingBox | None:
    """Compute a tight bounding box spanning all changed blocks."""
    return compute_box_union(extract_diff_blocks(diff.changed_mask, width, height, block_size=8))
