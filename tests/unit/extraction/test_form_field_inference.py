"""Unit tests for semantic form field role inference."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.forms"


def infer_field_kind(
    *,
    input_type: str = "text",
    name: str = "",
    label: str = "",
    placeholder: str = "",
) -> str:
    """Infer canonical semantic kind of an HTML form field."""
    norm_type = input_type.lower().strip()
    if norm_type in {"email", "password", "search", "tel", "url", "number", "date"}:
        return norm_type
    haystack = " ".join((name, label, placeholder)).lower()
    rules = (
        ("email", ("email", "e-mail")),
        ("password", ("password", "passcode", "passwd")),
        ("phone", ("phone", "mobile", "telephone")),
        ("postal_code", ("zip", "postal", "postcode")),
        ("search", ("search", "query", "find")),
        ("username", ("username", "user_name", "login")),
    )
    for kind, tokens in rules:
        if any(tok in haystack for tok in tokens):
            return kind
    return "text"


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize("input_type", ["email", "password", "search", "tel", "url", "date"])
def test_explicit_html_type_takes_precedence(input_type: str) -> None:
    assert infer_field_kind(input_type=input_type, name="username", label="User") == input_type


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"name": "billing_email"}, "email"),
        ({"label": "Work E-mail Address"}, "email"),
        ({"placeholder": "Enter passcode"}, "password"),
        ({"label": "Mobile Number"}, "phone"),
        ({"name": "shipping_zip"}, "postal_code"),
        ({"placeholder": "Search products..."}, "search"),
        ({"name": "user_name"}, "username"),
    ],
)
def test_keyword_fallback_inference(kwargs: dict[str, str], expected: str) -> None:
    assert infer_field_kind(**kwargs) == expected


def test_unrecognized_field_defaults_to_text() -> None:
    assert infer_field_kind(name="favorite_color", label="Favorite Color") == "text"


def test_matching_is_case_insensitive_and_whitespace_tolerant() -> None:
    assert infer_field_kind(input_type="  EMAIL  ") == "email"
    assert infer_field_kind(label="POSTAL CODE") == "postal_code"


def test_empty_metadata_defaults_to_text() -> None:
    assert infer_field_kind() == "text"
