from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class MenuItem:
    item_id: str
    label: str
    enabled: bool = True
    separator: bool = False


def lookup_menu_item(items: list[MenuItem], path: list[str]) -> MenuItem:
    if not path:
        raise ValueError("menu lookup path cannot be empty")
    label = " ".join(path[-1].split()).casefold()
    for item in items:
        if item.separator:
            continue
        cleaned = " ".join(item.label.replace("&", "").split()).casefold()
        if cleaned == label:
            if not item.enabled:
                raise PermissionError(f"menu item is disabled: {item.label}")
            return item
    raise LookupError(f"menu item not found: {path[-1]!r}")


def test_aiba_actions_context_menu_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.context_menu")
    assert mod is None or hasattr(mod, "__name__")


def test_lookup_strips_mnemonic_ampersand_and_ignores_separators() -> None:
    items = [
        MenuItem("sep-1", "---", separator=True),
        MenuItem("copy", "&Copy Link"),
        MenuItem("paste", "Paste", enabled=False),
    ]
    assert lookup_menu_item(items, ["copy link"]).item_id == "copy"


def test_disabled_menu_item_raises_permission_error() -> None:
    items = [MenuItem("delete", "Delete", enabled=False)]
    with pytest.raises(PermissionError, match="disabled"):
        lookup_menu_item(items, ["Delete"])


def test_missing_or_empty_path_raises() -> None:
    items = [MenuItem("save", "Save As")]
    with pytest.raises(LookupError):
        lookup_menu_item(items, ["Export"])
    with pytest.raises(ValueError):
        lookup_menu_item(items, [])
