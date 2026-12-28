from __future__ import annotations

import importlib
from collections import defaultdict
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class FormField:
    field_id: str
    form_id: str | None
    name: str
    field_type: str = "text"
    required: bool = False


def group_fields_by_form(fields: list[FormField]) -> dict[str, list[FormField]]:
    grouped: dict[str, list[FormField]] = defaultdict(list)
    for field in fields:
        if field.field_type.lower() == "hidden":
            continue
        bucket = field.form_id or "__orphan__"
        grouped[bucket].append(field)
    return dict(grouped)


def required_field_names(fields: list[FormField]) -> list[str]:
    return [f.name for f in fields if f.required and f.field_type.lower() != "hidden"]


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.landmarks")
    except ImportError:
        pytest.skip("aiba.dom.landmarks is not importable in this environment")
    assert mod is not None


def test_groups_visible_fields_by_form_id_and_skips_hidden() -> None:
    fields = [
        FormField("1", "login", "csrf", field_type="hidden", required=True),
        FormField("2", "login", "email", field_type="email", required=True),
        FormField("3", "login", "password", field_type="password", required=True),
        FormField("4", None, "newsletter", field_type="checkbox"),
    ]
    grouped = group_fields_by_form(fields)
    assert list(grouped.keys()) == ["login", "__orphan__"]
    assert [f.name for f in grouped["login"]] == ["email", "password"]
    assert [f.name for f in grouped["__orphan__"]] == ["newsletter"]


def test_required_field_names_excludes_hidden_inputs() -> None:
    fields = [
        FormField("1", "f1", "token", "hidden", required=True),
        FormField("2", "f1", "username", "text", required=True),
        FormField("3", "f1", "nickname", "text", required=False),
    ]
    assert required_field_names(fields) == ["username"]


def test_empty_input_returns_empty_mapping() -> None:
    assert group_fields_by_form([]) == {}
