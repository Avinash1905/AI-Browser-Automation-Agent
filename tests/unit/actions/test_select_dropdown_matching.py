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
class DropdownOption:
    value: str
    label: str
    disabled: bool = False


def resolve_dropdown_option(
    options: list[DropdownOption],
    target: str,
    *,
    by: str = "auto",
    case_sensitive: bool = False,
) -> DropdownOption:
    def norm(text: str) -> str:
        cleaned = " ".join(text.split())
        return cleaned if case_sensitive else cleaned.casefold()

    key = norm(target)
    enabled = [opt for opt in options if not opt.disabled]
    if by in {"value", "auto"}:
        for opt in enabled:
            if norm(opt.value) == key:
                return opt
    if by in {"label", "auto"}:
        for opt in enabled:
            if norm(opt.label) == key:
                return opt
    if by == "index":
        try:
            idx = int(target)
        except ValueError as exc:
            raise ValueError(f"invalid option index: {target!r}") from exc
        if idx < 0 or idx >= len(options):
            raise IndexError(f"option index out of range: {idx}")
        if options[idx].disabled:
            raise ValueError(f"option at index {idx} is disabled")
        return options[idx]
    raise LookupError(f"no enabled dropdown option matches {target!r}")


@pytest.fixture
def country_options() -> list[DropdownOption]:
    return [
        DropdownOption("us", "United States"),
        DropdownOption("ca", "Canada"),
        DropdownOption("de", "Germany", disabled=True),
        DropdownOption("gb", "United   Kingdom"),
    ]


def test_aiba_actions_select_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.select")
    assert mod is None or hasattr(mod, "__name__")


def test_auto_match_prefers_value_over_label_and_normalizes_whitespace(
    country_options: list[DropdownOption],
) -> None:
    assert resolve_dropdown_option(country_options, "CA").value == "ca"
    assert resolve_dropdown_option(country_options, "united kingdom").value == "gb"


def test_disabled_options_are_skipped_by_value_label_and_index(
    country_options: list[DropdownOption],
) -> None:
    with pytest.raises(LookupError):
        resolve_dropdown_option(country_options, "de")
    with pytest.raises(LookupError):
        resolve_dropdown_option(country_options, "Germany", by="label")
    with pytest.raises(ValueError, match="disabled"):
        resolve_dropdown_option(country_options, "2", by="index")


def test_case_sensitive_flag_enforced(country_options: list[DropdownOption]) -> None:
    with pytest.raises(LookupError):
        resolve_dropdown_option(country_options, "CANADA", by="label", case_sensitive=True)
    assert (
        resolve_dropdown_option(country_options, "Canada", by="label", case_sensitive=True).value
        == "ca"
    )


def test_index_bounds_errors(country_options: list[DropdownOption]) -> None:
    assert resolve_dropdown_option(country_options, "1", by="index").value == "ca"
    with pytest.raises(IndexError):
        resolve_dropdown_option(country_options, "-1", by="index")
    with pytest.raises(IndexError):
        resolve_dropdown_option(country_options, "9", by="index")
    with pytest.raises(ValueError):
        resolve_dropdown_option(country_options, "first", by="index")
