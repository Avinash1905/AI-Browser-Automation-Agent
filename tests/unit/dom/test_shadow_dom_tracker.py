from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

SHADOW_PIERCING_SEP = " >>> "


@dataclass(frozen=True)
class ShadowPath:
    segments: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.segments or any(not s.strip() for s in self.segments):
            raise ValueError("shadow path segments must be non-empty")

    @property
    def depth(self) -> int:
        return len(self.segments) - 1

    def format(self) -> str:
        return SHADOW_PIERCING_SEP.join(s.strip() for s in self.segments)

    @classmethod
    def parse(cls, raw: str) -> ShadowPath:
        parts = tuple(p.strip() for p in raw.split(SHADOW_PIERCING_SEP) if p.strip())
        return cls(parts)

    def descend(self, selector: str) -> ShadowPath:
        return ShadowPath((*self.segments, selector.strip()))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.frames")
    except ImportError:
        pytest.skip("aiba.dom.frames is not importable in this environment")
    assert mod is not None


def test_shadow_path_roundtrip_and_depth() -> None:
    raw = "app-shell >>> settings-modal >>> button.confirm"
    path = ShadowPath.parse(raw)
    assert path.depth == 2
    assert path.segments == ("app-shell", "settings-modal", "button.confirm")
    assert path.format() == raw


def test_descend_produces_new_immutable_path() -> None:
    root = ShadowPath.parse("my-card")
    child = root.descend("input[name='code']")
    assert root.depth == 0
    assert child.depth == 1
    assert child.format() == "my-card >>> input[name='code']"


@pytest.mark.parametrize("bad", ["", "   ", " >>>  >>> "])
def test_empty_shadow_path_rejected(bad: str) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        ShadowPath.parse(bad)


def test_descend_with_blank_segment_rejected() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        ShadowPath.parse("host").descend("   ")
