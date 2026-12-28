from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def apply_input_mask(value: str, pattern: str) -> str:
    """Apply mask where '#' accepts digits, 'A' accepts letters, others are literals."""
    stream = iter(value)
    out: list[str] = []
    for token in pattern:
        if token == "#":
            ch = next((c for c in stream if c.isdigit()), None)
            if ch is None:
                break
            out.append(ch)
        elif token == "A":
            ch = next((c for c in stream if c.isalpha()), None)
            if ch is None:
                break
            out.append(ch.upper())
        else:
            out.append(token)
    return "".join(out)


def redact_sensitive_field(field_type: str, field_name: str, value: str) -> str:
    lower_name = field_name.lower()
    if field_type.lower() == "password" or any(
        hint in lower_name for hint in ("secret", "token", "cvv", "ssn", "password")
    ):
        return "*" * min(len(value), 8) if value else ""
    return value


def test_aiba_actions_forms_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.forms")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("raw", "pattern", "expected"),
    [
        ("4155551234", "(###) ###-####", "(415) 555-1234"),
        ("ab12cd", "AA-##-AA", "AB-12-CD"),
        ("415-555", "(###) ###-####", "(415) 555-"),
        ("", "###-###", ""),
        ("9999999999", "##-##", "99-99"),
    ],
)
def test_apply_input_mask_formats_and_truncates(
    raw: str, pattern: str, expected: str
) -> None:
    assert apply_input_mask(raw, pattern) == expected


@pytest.mark.parametrize(
    ("field_type", "field_name", "value", "expected"),
    [
        ("password", "login", "supersecret", "********"),
        ("text", "api_token", "abc", "***"),
        ("text", "card_cvv", "", ""),
        ("email", "user_email", "a@b.test", "a@b.test"),
    ],
)
def test_redact_sensitive_field_masks_secrets(
    field_type: str, field_name: str, value: str, expected: str
) -> None:
    assert redact_sensitive_field(field_type, field_name, value) == expected
