from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Tile:
    x: int
    y: int
    width: int
    height: int


def _compute_tiles(img_w: int, img_h: int, tile_size: int, overlap: int) -> list[Tile]:
    if img_w <= 0 or img_h <= 0 or tile_size <= 0:
        raise ValueError("image and tile dimensions must be positive")
    if overlap < 0 or overlap >= tile_size:
        raise ValueError("overlap must satisfy 0 <= overlap < tile_size")
    step = tile_size - overlap

    def _axis_starts(length: int) -> list[int]:
        if length <= tile_size:
            return [0]
        starts = list(range(0, length - tile_size + 1, step))
        if starts[-1] + tile_size < length:
            starts.append(length - tile_size)
        return starts

    tiles: list[Tile] = []
    for y in _axis_starts(img_h):
        for x in _axis_starts(img_w):
            tiles.append(Tile(x=x, y=y, width=min(tile_size, img_w), height=min(tile_size, img_h)))
    return tiles


def test_aiba_tiler_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.tiler")
    except ImportError:
        pytest.skip("aiba.vision.tiler is not installed in this environment")
    assert mod is not None


def test_small_image_produces_single_tile() -> None:
    tiles = _compute_tiles(640, 480, tile_size=1024, overlap=64)
    assert tiles == [Tile(0, 0, 640, 480)]


def test_tiles_cover_every_pixel_coordinate() -> None:
    w, h = 1000, 750
    tiles = _compute_tiles(w, h, tile_size=400, overlap=50)
    for px in (0, 399, 400, 700, 999):
        for py in (0, 350, 749):
            assert any(t.x <= px < t.x + t.width and t.y <= py < t.y + t.height for t in tiles)


def test_tiles_stay_inside_image_bounds() -> None:
    w, h = 1280, 720
    for tile in _compute_tiles(w, h, tile_size=512, overlap=64):
        assert tile.x >= 0 and tile.y >= 0
        assert tile.x + tile.width <= w
        assert tile.y + tile.height <= h
        assert tile.width > 0 and tile.height > 0


def test_zero_overlap_on_exact_multiple_produces_non_overlapping_grid() -> None:
    tiles = _compute_tiles(800, 400, tile_size=400, overlap=0)
    assert tiles == [Tile(0, 0, 400, 400), Tile(400, 0, 400, 400)]


def test_invalid_overlap_raises_value_error() -> None:
    with pytest.raises(ValueError, match="overlap"):
        _compute_tiles(1000, 1000, tile_size=256, overlap=256)
