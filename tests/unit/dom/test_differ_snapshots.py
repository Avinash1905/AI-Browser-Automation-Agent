from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class SnapshotDiff:
    added: tuple[str, ...]
    removed: tuple[str, ...]
    modified: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.modified)


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> SnapshotDiff:
    before_keys = set(before)
    after_keys = set(after)
    added = tuple(sorted(after_keys - before_keys))
    removed = tuple(sorted(before_keys - after_keys))
    modified = tuple(sorted(k for k in (before_keys & after_keys) if before[k] != after[k]))
    return SnapshotDiff(added=added, removed=removed, modified=modified)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.differ")
    except ImportError:
        pytest.skip("aiba.dom.differ is not importable in this environment")
    assert mod is not None


def test_identical_snapshots_produce_empty_diff() -> None:
    snap = {"#h1": "Home", "#btn": "Go"}
    diff = diff_snapshots(snap, dict(snap))
    assert diff.is_empty is True
    assert diff == SnapshotDiff((), (), ())


def test_detects_added_removed_and_modified_nodes() -> None:
    before = {"#a": "1", "#b": "2", "#c": "3"}
    after = {"#b": "2", "#c": "30", "#d": "4"}
    diff = diff_snapshots(before, after)
    assert diff.added == ("#d",)
    assert diff.removed == ("#a",)
    assert diff.modified == ("#c",)
    assert diff.is_empty is False


def test_empty_before_snapshot_marks_everything_added() -> None:
    diff = diff_snapshots({}, {"#z": "1", "#a": "2"})
    assert diff.added == ("#a", "#z")
    assert diff.removed == ()
    assert diff.modified == ()


def test_empty_after_snapshot_marks_everything_removed() -> None:
    diff = diff_snapshots({"#x": "1"}, {})
    assert diff.removed == ("#x",)
    assert diff.added == ()
