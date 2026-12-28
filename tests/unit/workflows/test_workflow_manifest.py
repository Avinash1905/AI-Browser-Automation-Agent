from __future__ import annotations

import importlib
import json
import re
from typing import Any

import pytest

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_KNOWN_CAPS = frozenset({"browser", "vision", "network", "storage", "approval"})


def _validate_manifest(manifest: dict[str, Any]) -> None:
    version = str(manifest.get("version", ""))
    if not _SEMVER_RE.match(version):
        raise ValueError(f"invalid semver version: {version}")
    caps = manifest.get("capabilities", [])
    unknown = set(caps) - _KNOWN_CAPS
    if unknown:
        raise ValueError(f"unsupported capabilities: {sorted(unknown)}")
    steps = manifest.get("steps", [])
    if not steps:
        raise ValueError("manifest must declare at least one step")
    ids = [s.get("id") for s in steps]
    if any(not isinstance(i, str) or not i for i in ids):
        raise ValueError("every step must have a non-empty string id")
    if len(set(ids)) != len(ids):
        raise ValueError("step ids must be unique")


def test_aiba_manifest_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.manifest")
    except ImportError:
        pytest.skip("aiba.workflows.manifest is not installed in this environment")
    assert mod is not None


def test_valid_manifest_roundtrips_json() -> None:
    manifest = {
        "name": "checkout-smoke",
        "version": "1.2.0",
        "capabilities": ["browser", "vision"],
        "steps": [{"id": "open"}, {"id": "buy"}],
    }
    _validate_manifest(manifest)
    restored = json.loads(json.dumps(manifest))
    assert restored == manifest


def test_invalid_semver_is_rejected() -> None:
    manifest = {"version": "v1.2", "capabilities": ["browser"], "steps": [{"id": "s1"}]}
    with pytest.raises(ValueError, match="semver"):
        _validate_manifest(manifest)


def test_unknown_capability_is_rejected() -> None:
    manifest = {"version": "1.0.0", "capabilities": ["kernel_exec"], "steps": [{"id": "s1"}]}
    with pytest.raises(ValueError, match="unsupported capabilities"):
        _validate_manifest(manifest)


def test_duplicate_step_ids_are_rejected() -> None:
    manifest = {"version": "1.0.0", "capabilities": [], "steps": [{"id": "dup"}, {"id": "dup"}]}
    with pytest.raises(ValueError, match="unique"):
        _validate_manifest(manifest)


def test_empty_steps_list_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one step"):
        _validate_manifest({"version": "0.1.0", "capabilities": [], "steps": []})
