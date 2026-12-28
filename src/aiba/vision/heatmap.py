"""Temporal UI change heatmap accumulator, hotspot extractor, and renderer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .base import BoundingBox, ColorSpace, Frame
from .screenshot_diff import diff_frames


@dataclass(frozen=True, slots=True)
class Hotspot:
    """High-activity rectangular region extracted from a change heatmap."""

    box: BoundingBox
    peak_intensity: float
    mean_intensity: float


@dataclass(frozen=True, slots=True)
class HeatmapGrid:
    """Coarse floating-point activity matrix mapped onto frame coordinates."""

    cols: int
    rows: int
    frame_width: int
    frame_height: int
    values: tuple[float, ...]
    sample_count: int = 1

    def __post_init__(self) -> None:
        if self.cols <= 0 or self.rows <= 0:
            raise ValueError("Grid dimensions must be positive")
        if len(self.values) != self.cols * self.rows:
            raise ValueError("values length does not match cols * rows")

    def get(self, col: int, row: int) -> float:
        """Return heat value at grid cell ``(col, row)``."""
        return self.values[row * self.cols + col]

    def max_value(self) -> float:
        """Maximum intensity stored in the grid."""
        return max(self.values) if self.values else 0.0

    def normalized(self) -> HeatmapGrid:
        """Scale all cell values into ``[0.0, 1.0]`` relative to the peak value."""
        peak = self.max_value()
        if peak <= 0.0:
            return self
        return HeatmapGrid(
            cols=self.cols,
            rows=self.rows,
            frame_width=self.frame_width,
            frame_height=self.frame_height,
            values=tuple(v / peak for v in self.values),
            sample_count=self.sample_count,
        )

    def cell_box(self, col: int, row: int) -> BoundingBox:
        """Map grid cell ``(col, row)`` back to pixel coordinates."""
        x1 = int(col * self.frame_width / self.cols)
        y1 = int(row * self.frame_height / self.rows)
        x2 = int((col + 1) * self.frame_width / self.cols)
        y2 = int((row + 1) * self.frame_height / self.rows)
        return BoundingBox(x1, y1, max(1, x2 - x1), max(1, y2 - y1)).clip(
            self.frame_width, self.frame_height
        )

    def to_ascii(self, chars: str = " .:-=+*#%@") -> str:
        """Render a compact ASCII preview of the normalized heatmap."""
        norm = self.normalized()
        levels = len(chars) - 1
        lines: list[str] = []
        for r in range(norm.rows):
            row_chars = []
            for c in range(norm.cols):
                idx = min(levels, int(round(norm.get(c, r) * levels)))
                row_chars.append(chars[idx])
            lines.append("".join(row_chars))
        return "\n".join(lines)


def _heat_color(value: float) -> tuple[int, int, int]:
    """Map normalized intensity ``[0, 1]`` to a blue -> cyan -> yellow -> red ramp."""
    v = max(0.0, min(1.0, value))
    if v < 0.25:
        t = v / 0.25
        return (0, int(120 * t), int(120 + 135 * t))
    if v < 0.5:
        t = (v - 0.25) / 0.25
        return (0, int(120 + 135 * t), int(255 * (1.0 - t)))
    if v < 0.75:
        t = (v - 0.5) / 0.25
        return (int(255 * t), 255, 0)
    t = (v - 0.75) / 0.25
    return (255, int(255 * (1.0 - t)), 0)


def accumulate_heatmap(
    frames: Sequence[Frame],
    *,
    cell_size: int = 16,
    channel_tolerance: int = 8,
    decay: float = 1.0,
) -> HeatmapGrid:
    """Accumulate consecutive frame changes into a :class:`HeatmapGrid`."""
    if len(frames) < 2:
        raise ValueError("At least two frames are required to compute a change heatmap")
    if cell_size <= 0:
        raise ValueError("cell_size must be positive")
    if not (0.0 < decay <= 1.0):
        raise ValueError("decay must be in (0, 1]")

    width, height = frames[0].width, frames[0].height
    cols = max(1, (width + cell_size - 1) // cell_size)
    rows = max(1, (height + cell_size - 1) // cell_size)
    accum = [0.0] * (cols * rows)

    for idx in range(1, len(frames)):
        prev_f = frames[idx - 1]
        curr_f = frames[idx]
        if decay < 1.0:
            for k in range(len(accum)):
                accum[k] *= decay
        diff = diff_frames(prev_f, curr_f, channel_tolerance=channel_tolerance)
        mask = diff.changed_mask
        for r in range(rows):
            y1 = r * cell_size
            y2 = min(height, y1 + cell_size)
            for c in range(cols):
                x1 = c * cell_size
                x2 = min(width, x1 + cell_size)
                hits = 0
                total = (y2 - y1) * (x2 - x1)
                for y in range(y1, y2):
                    base = y * width
                    for x in range(x1, x2):
                        if mask[base + x]:
                            hits += 1
                if total > 0:
                    accum[r * cols + c] += hits / total

    return HeatmapGrid(
        cols=cols,
        rows=rows,
        frame_width=width,
        frame_height=height,
        values=tuple(accum),
        sample_count=len(frames) - 1,
    )


def extract_hotspots(
    grid: HeatmapGrid,
    threshold: float = 0.5,
) -> list[Hotspot]:
    """Extract connected clusters of heatmap cells exceeding ``threshold``."""
    norm = grid.normalized()
    visited = [[False] * norm.cols for _ in range(norm.rows)]
    hotspots: list[Hotspot] = []

    for r in range(norm.rows):
        for c in range(norm.cols):
            if visited[r][c] or norm.get(c, r) < threshold:
                continue
            stack = [(c, r)]
            visited[r][c] = True
            min_c = max_c = c
            min_r = max_r = r
            peak = 0.0
            total = 0.0
            count = 0

            while stack:
                cc, cr = stack.pop()
                val = norm.get(cc, cr)
                peak = max(peak, val)
                total += val
                count += 1
                min_c = min(min_c, cc)
                max_c = max(max_c, cc)
                min_r = min(min_r, cr)
                max_r = max(max_r, cr)
                for nc, nr in ((cc - 1, cr), (cc + 1, cr), (cc, cr - 1), (cc, cr + 1)):
                    if 0 <= nc < norm.cols and 0 <= nr < norm.rows:
                        if not visited[nr][nc] and norm.get(nc, nr) >= threshold:
                            visited[nr][nc] = True
                            stack.append((nc, nr))

            tl = norm.cell_box(min_c, min_r)
            br = norm.cell_box(max_c, max_r)
            box = BoundingBox.from_xyxy(tl.x, tl.y, br.x2, br.y2)
            hotspots.append(
                Hotspot(box=box, peak_intensity=peak, mean_intensity=total / count)
            )

    hotspots.sort(key=lambda h: h.peak_intensity, reverse=True)
    return hotspots


def render_heatmap_frame(grid: HeatmapGrid) -> Frame:
    """Render a standalone RGB visualization matching ``grid`` frame dimensions."""
    norm = grid.normalized()
    w, h = norm.frame_width, norm.frame_height
    buf = bytearray(w * h * 3)
    for y in range(h):
        r = min(norm.rows - 1, int(y * norm.rows / h))
        for x in range(w):
            c = min(norm.cols - 1, int(x * norm.cols / w))
            cr, cg, cb = _heat_color(norm.get(c, r))
            idx = (y * w + x) * 3
            buf[idx] = cr
            buf[idx + 1] = cg
            buf[idx + 2] = cb
    return Frame(width=w, height=h, pixels=bytes(buf), color_space=ColorSpace.RGB)


def overlay_heatmap(base: Frame, grid: HeatmapGrid, alpha: float = 0.5) -> Frame:
    """Alpha-blend a normalized change heatmap over ``base``."""
    if not (0.0 <= alpha <= 1.0):
        raise ValueError("alpha must be in [0, 1]")
    if base.width != grid.frame_width or base.height != grid.frame_height:
        raise ValueError("Heatmap dimensions must match base frame")
    norm = grid.normalized()
    w, h = base.width, base.height
    src = base.pixels
    ch = base.channels
    out = bytearray(w * h * 3)

    for y in range(h):
        r = min(norm.rows - 1, int(y * norm.rows / h))
        for x in range(w):
            c = min(norm.cols - 1, int(x * norm.cols / w))
            intensity = norm.get(c, r)
            idx = y * w + x
            s_idx = idx * ch
            if base.color_space is ColorSpace.GRAY:
                br = bg = bb = src[s_idx]
            else:
                br, bg, bb = src[s_idx], src[s_idx + 1], src[s_idx + 2]
            blend = alpha * intensity
            inv = 1.0 - blend
            hr, hg, hb = _heat_color(intensity)
            o_idx = idx * 3
            out[o_idx] = int(br * inv + hr * blend)
            out[o_idx + 1] = int(bg * inv + hg * blend)
            out[o_idx + 2] = int(bb * inv + hb * blend)

    return Frame(
        width=w,
        height=h,
        pixels=bytes(out),
        color_space=ColorSpace.RGB,
        metadata=base.metadata,
    )
