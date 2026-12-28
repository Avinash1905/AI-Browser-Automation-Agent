"""Set-of-Mark (SoM) numeric overlay renderer for multimodal browser agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .base import BoundingBox, ColorSpace, Frame, VisualElement

# Compact 3x5 bitmap glyphs for digits 0-9 used in mark badges.
_DIGIT_FONT: dict[str, tuple[str, ...]] = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "001", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
}

_DEFAULT_PALETTE: tuple[tuple[int, int, int], ...] = (
    (220, 38, 38),
    (37, 99, 235),
    (22, 163, 74),
    (217, 119, 6),
    (124, 58, 237),
    (13, 148, 136),
)


@dataclass(frozen=True, slots=True)
class MarkStyle:
    """Visual styling options for Set-of-Mark bounding boxes and badges."""

    border_thickness: int = 2
    font_scale: int = 1
    badge_padding: int = 2
    text_color: tuple[int, int, int] = (255, 255, 255)
    palette: tuple[tuple[int, int, int], ...] = _DEFAULT_PALETTE
    min_box_area: int = 4

    def __post_init__(self) -> None:
        if self.border_thickness < 1:
            raise ValueError("border_thickness must be >= 1")
        if self.font_scale < 1:
            raise ValueError("font_scale must be >= 1")
        if not self.palette:
            raise ValueError("palette must contain at least one RGB color")


@dataclass(frozen=True, slots=True)
class AnnotatedMark:
    """Mapping between a rendered numeric mark ID and its source element."""

    mark_id: int
    element: VisualElement
    badge_box: BoundingBox
    color: tuple[int, int, int]


@dataclass(slots=True)
class SomAnnotationResult:
    """Annotated RGB frame paired with its mark-to-element legend."""

    frame: Frame
    marks: list[AnnotatedMark] = field(default_factory=list)

    def resolve_mark(self, mark_id: int) -> VisualElement | None:
        """Look up the :class:`VisualElement` associated with ``mark_id``."""
        for mark in self.marks:
            if mark.mark_id == mark_id:
                return mark.element
        return None

    def format_legend(self) -> str:
        """Render a concise plain-text legend for LLM prompt context."""
        lines: list[str] = []
        for mark in self.marks:
            b = mark.element.box
            snippet = f' "{mark.element.text}"' if mark.element.text else ""
            lines.append(
                f"[{mark.mark_id}] {mark.element.label}{snippet} "
                f"@ ({b.x},{b.y},{b.width}x{b.height})"
            )
        return "\n".join(lines)


def _to_rgb_buffer(frame: Frame) -> bytearray:
    """Convert any supported frame into a mutable RGB byte buffer."""
    total = frame.width * frame.height
    buf = bytearray(total * 3)
    src = frame.pixels
    c = frame.channels
    if frame.color_space is ColorSpace.RGB:
        buf[:] = src
    elif frame.color_space is ColorSpace.RGBA:
        for i in range(total):
            s = i * 4
            d = i * 3
            buf[d] = src[s]
            buf[d + 1] = src[s + 1]
            buf[d + 2] = src[s + 2]
    else:
        for i in range(total):
            v = src[i]
            d = i * 3
            buf[d] = v
            buf[d + 1] = v
            buf[d + 2] = v
    return buf


def _set_pixel(buf: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int]) -> None:
    if 0 <= x < width and 0 <= y < height:
        idx = (y * width + x) * 3
        buf[idx] = color[0]
        buf[idx + 1] = color[1]
        buf[idx + 2] = color[2]


def _fill_rect(
    buf: bytearray,
    width: int,
    height: int,
    box: BoundingBox,
    color: tuple[int, int, int],
) -> None:
    clipped = box.clip(width, height)
    if clipped.is_empty():
        return
    row = bytes(color) * clipped.width
    row_len = len(row)
    for y in range(clipped.y, clipped.y2):
        idx = (y * width + clipped.x) * 3
        buf[idx : idx + row_len] = row


def _draw_rect_outline(
    buf: bytearray,
    width: int,
    height: int,
    box: BoundingBox,
    color: tuple[int, int, int],
    thickness: int,
) -> None:
    t = max(1, thickness)
    _fill_rect(buf, width, height, BoundingBox(box.x, box.y, box.width, t), color)
    _fill_rect(
        buf,
        width,
        height,
        BoundingBox(box.x, max(box.y, box.y2 - t), box.width, t),
        color,
    )
    _fill_rect(buf, width, height, BoundingBox(box.x, box.y, t, box.height), color)
    _fill_rect(
        buf,
        width,
        height,
        BoundingBox(max(box.x, box.x2 - t), box.y, t, box.height),
        color,
    )


def _draw_digits(
    buf: bytearray,
    width: int,
    height: int,
    text: str,
    origin_x: int,
    origin_y: int,
    scale: int,
    color: tuple[int, int, int],
) -> None:
    cursor_x = origin_x
    for ch in text:
        glyph = _DIGIT_FONT.get(ch)
        if glyph is None:
            cursor_x += 4 * scale
            continue
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    for sy in range(scale):
                        for sx in range(scale):
                            _set_pixel(
                                buf,
                                width,
                                height,
                                cursor_x + gx * scale + sx,
                                origin_y + gy * scale + sy,
                                color,
                            )
        cursor_x += 4 * scale


def _compute_badge_box(
    box: BoundingBox,
    label: str,
    style: MarkStyle,
    frame_w: int,
    frame_h: int,
) -> BoundingBox:
    scale = style.font_scale
    text_w = max(0, (len(label) * 4 - 1) * scale)
    text_h = 5 * scale
    bw = text_w + 2 * style.badge_padding
    bh = text_h + 2 * style.badge_padding
    bx = max(0, min(frame_w - bw, box.x))
    by = box.y - bh if box.y >= bh else max(0, min(frame_h - bh, box.y))
    return BoundingBox(bx, by, min(bw, frame_w), min(bh, frame_h))


def annotate_som(
    frame: Frame,
    elements: Sequence[VisualElement],
    style: MarkStyle | None = None,
    start_index: int = 1,
) -> SomAnnotationResult:
    """Draw numbered Set-of-Mark overlays onto a copy of ``frame``."""
    cfg = style or MarkStyle()
    buf = _to_rgb_buffer(frame)
    marks: list[AnnotatedMark] = []
    mark_id = start_index

    for el in elements:
        clipped = el.box.clip(frame.width, frame.height)
        if clipped.area < cfg.min_box_area:
            continue
        color = cfg.palette[(mark_id - start_index) % len(cfg.palette)]
        _draw_rect_outline(buf, frame.width, frame.height, clipped, color, cfg.border_thickness)

        label = str(mark_id)
        badge = _compute_badge_box(clipped, label, cfg, frame.width, frame.height)
        _fill_rect(buf, frame.width, frame.height, badge, color)
        _draw_digits(
            buf,
            frame.width,
            frame.height,
            label,
            badge.x + cfg.badge_padding,
            badge.y + cfg.badge_padding,
            cfg.font_scale,
            cfg.text_color,
        )
        marks.append(AnnotatedMark(mark_id=mark_id, element=el, badge_box=badge, color=color))
        mark_id += 1

    annotated = Frame(
        width=frame.width,
        height=frame.height,
        pixels=bytes(buf),
        color_space=ColorSpace.RGB,
        metadata=frame.metadata,
    )
    return SomAnnotationResult(frame=annotated, marks=marks)
