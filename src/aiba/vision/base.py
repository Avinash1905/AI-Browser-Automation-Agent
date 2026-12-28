"""Core frame, pixel buffer, and bounding-box schema definitions.

All vision modules in ``aiba.vision`` operate on the immutable geometry and
byte-backed frame structures defined here using only the Python standard
library.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import time
from typing import Iterable, Sequence


class ColorSpace(str, Enum):
    """Supported raw pixel encodings for :class:`Frame`."""

    RGB = "RGB"
    RGBA = "RGBA"
    GRAY = "GRAY"

    @property
    def channels(self) -> int:
        """Return the number of bytes per pixel for this color space."""
        if self is ColorSpace.RGBA:
            return 4
        if self is ColorSpace.RGB:
            return 3
        return 1


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Axis-aligned integer pixel rectangle in ``[x, x+width) x [y, y+height)``."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError(
                f"BoundingBox dimensions must be non-negative, got {self.width}x{self.height}"
            )

    @property
    def x2(self) -> int:
        """Exclusive right edge coordinate."""
        return self.x + self.width

    @property
    def y2(self) -> int:
        """Exclusive bottom edge coordinate."""
        return self.y + self.height

    @property
    def area(self) -> int:
        """Area in square pixels."""
        return self.width * self.height

    @property
    def center(self) -> tuple[float, float]:
        """Center point ``(cx, cy)`` in pixel coordinates."""
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)

    def is_empty(self) -> bool:
        """Return ``True`` when the box has zero area."""
        return self.width == 0 or self.height == 0

    def contains_point(self, px: float, py: float) -> bool:
        """Check whether point ``(px, py)`` lies within this box."""
        return self.x <= px < self.x2 and self.y <= py < self.y2

    def contains_box(self, other: BoundingBox) -> bool:
        """Return ``True`` if ``other`` lies completely inside this box."""
        return (
            other.x >= self.x
            and other.y >= self.y
            and other.x2 <= self.x2
            and other.y2 <= self.y2
        )

    def intersection(self, other: BoundingBox) -> BoundingBox | None:
        """Return the overlapping rectangle, or ``None`` if disjoint."""
        ix1 = max(self.x, other.x)
        iy1 = max(self.y, other.y)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return None
        return BoundingBox(ix1, iy1, ix2 - ix1, iy2 - iy1)

    def iou(self, other: BoundingBox) -> float:
        """Compute Intersection over Union with ``other``."""
        inter = self.intersection(other)
        if inter is None:
            return 0.0
        inter_area = inter.area
        union_area = self.area + other.area - inter_area
        return 0.0 if union_area <= 0 else inter_area / union_area

    def clip(self, max_width: int, max_height: int) -> BoundingBox:
        """Clamp this box to fit within ``[0, max_width) x [0, max_height)``."""
        nx1 = max(0, min(max_width, self.x))
        ny1 = max(0, min(max_height, self.y))
        nx2 = max(nx1, min(max_width, self.x2))
        ny2 = max(ny1, min(max_height, self.y2))
        return BoundingBox(nx1, ny1, nx2 - nx1, ny2 - ny1)

    def expand(self, padding: int) -> BoundingBox:
        """Expand (or shrink if negative) each edge by ``padding`` pixels."""
        nx = self.x - padding
        ny = self.y - padding
        nw = max(0, self.width + 2 * padding)
        nh = max(0, self.height + 2 * padding)
        return BoundingBox(nx, ny, nw, nh)

    def to_normalized(self, frame_width: int, frame_height: int) -> NormalizedBox:
        """Convert pixel coordinates into ``[0, 1]`` normalized coordinates."""
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("Frame dimensions must be positive for normalization")
        return NormalizedBox(
            x=self.x / frame_width,
            y=self.y / frame_height,
            width=self.width / frame_width,
            height=self.height / frame_height,
        )

    def to_dict(self) -> dict[str, int]:
        """Serialize to a plain JSON-compatible dictionary."""
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}

    @classmethod
    def from_xyxy(cls, x1: int, y1: int, x2: int, y2: int) -> BoundingBox:
        """Construct a box from top-left and bottom-right coordinates."""
        if x2 < x1 or y2 < y1:
            raise ValueError(f"Invalid xyxy corners: ({x1}, {y1}, {x2}, {y2})")
        return cls(x1, y1, x2 - x1, y2 - y1)

    @classmethod
    def from_dict(cls, data: dict[str, int]) -> BoundingBox:
        """Deserialize from a dictionary containing ``x, y, width, height``."""
        return cls(
            x=int(data["x"]),
            y=int(data["y"]),
            width=int(data["width"]),
            height=int(data["height"]),
        )


@dataclass(frozen=True, slots=True)
class NormalizedBox:
    """Resolution-independent rectangle with coordinates typically in ``[0, 1]``."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if self.width < 0.0 or self.height < 0.0:
            raise ValueError("NormalizedBox width and height must be non-negative")

    def to_pixels(self, frame_width: int, frame_height: int) -> BoundingBox:
        """Scale normalized coordinates to integer pixels clamped to frame bounds."""
        x1 = int(round(self.x * frame_width))
        y1 = int(round(self.y * frame_height))
        x2 = int(round((self.x + self.width) * frame_width))
        y2 = int(round((self.y + self.height) * frame_height))
        return BoundingBox(x1, y1, max(0, x2 - x1), max(0, y2 - y1)).clip(
            frame_width, frame_height
        )


@dataclass(frozen=True, slots=True)
class FrameMetadata:
    """Capture provenance attached to a rendered browser :class:`Frame`."""

    url: str = ""
    viewport_scale: float = 1.0
    captured_at: float = field(default_factory=time.time)
    scroll_x: int = 0
    scroll_y: int = 0
    tag: str = ""


@dataclass(slots=True)
class Frame:
    """Raw row-major pixel buffer paired with dimensions and color space."""

    width: int
    height: int
    pixels: bytes
    color_space: ColorSpace = ColorSpace.RGB
    metadata: FrameMetadata = field(default_factory=FrameMetadata)

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(
                f"Frame dimensions must be positive, got {self.width}x{self.height}"
            )
        expected = self.width * self.height * self.color_space.channels
        if len(self.pixels) != expected:
            raise ValueError(
                f"Pixel buffer length {len(self.pixels)} does not match expected {expected}"
            )

    @property
    def channels(self) -> int:
        """Number of color channels per pixel."""
        return self.color_space.channels

    @property
    def bounds(self) -> BoundingBox:
        """Bounding box covering the full frame."""
        return BoundingBox(0, 0, self.width, self.height)

    def get_pixel(self, x: int, y: int) -> tuple[int, ...]:
        """Return the channel tuple at ``(x, y)``."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError(f"Pixel ({x}, {y}) out of bounds for {self.width}x{self.height}")
        c = self.channels
        idx = (y * self.width + x) * c
        return tuple(self.pixels[idx : idx + c])

    def to_grayscale(self) -> Frame:
        """Convert the frame to single-channel BT.601 luminance."""
        if self.color_space is ColorSpace.GRAY:
            return self
        c = self.channels
        buf = bytearray(self.width * self.height)
        raw = self.pixels
        for i in range(self.width * self.height):
            base = i * c
            r, g, b = raw[base], raw[base + 1], raw[base + 2]
            buf[i] = (77 * r + 150 * g + 29 * b) >> 8
        return Frame(
            width=self.width,
            height=self.height,
            pixels=bytes(buf),
            color_space=ColorSpace.GRAY,
            metadata=self.metadata,
        )

    def digest(self) -> str:
        """Return a stable SHA-256 hex digest of dimensions, encoding, and pixels."""
        hasher = hashlib.sha256()
        hasher.update(f"{self.width}x{self.height}:{self.color_space.value}:".encode("ascii"))
        hasher.update(self.pixels)
        return hasher.hexdigest()

    @classmethod
    def solid(
        cls,
        width: int,
        height: int,
        color: tuple[int, ...],
        color_space: ColorSpace = ColorSpace.RGB,
        metadata: FrameMetadata | None = None,
    ) -> Frame:
        """Create a uniform-color frame for synthetic tests or blank canvases."""
        if len(color) != color_space.channels:
            raise ValueError(
                f"Expected {color_space.channels} channels for {color_space.value}, got {len(color)}"
            )
        return cls(
            width=width,
            height=height,
            pixels=bytes(color) * (width * height),
            color_space=color_space,
            metadata=metadata or FrameMetadata(),
        )


@dataclass(frozen=True, slots=True)
class VisualElement:
    """Detected or annotated UI element grounded to a :class:`BoundingBox`."""

    element_id: int
    box: BoundingBox
    label: str = "element"
    confidence: float = 1.0
    text: str = ""
    attributes: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be within [0, 1], got {self.confidence}")


def compute_box_union(boxes: Iterable[BoundingBox]) -> BoundingBox | None:
    """Return the smallest bounding box enclosing every box in ``boxes``."""
    iterator = iter(boxes)
    first = next(iterator, None)
    if first is None:
        return None
    min_x, min_y = first.x, first.y
    max_x, max_y = first.x2, first.y2
    for box in iterator:
        if box.x < min_x:
            min_x = box.x
        if box.y < min_y:
            min_y = box.y
        if box.x2 > max_x:
            max_x = box.x2
        if box.y2 > max_y:
            max_y = box.y2
    return BoundingBox.from_xyxy(min_x, min_y, max_x, max_y)


def non_max_suppression(
    elements: Sequence[VisualElement],
    iou_threshold: float = 0.5,
) -> list[VisualElement]:
    """Suppress lower-confidence overlapping elements above ``iou_threshold``."""
    if not (0.0 <= iou_threshold <= 1.0):
        raise ValueError("iou_threshold must be within [0, 1]")
    ranked = sorted(elements, key=lambda el: el.confidence, reverse=True)
    kept: list[VisualElement] = []
    for candidate in ranked:
        if all(candidate.box.iou(prev.box) <= iou_threshold for prev in kept):
            kept.append(candidate)
    return kept
