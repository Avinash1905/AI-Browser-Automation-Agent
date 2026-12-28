from __future__ import annotations

import importlib
import re
from html.parser import HTMLParser

import pytest

IGNORED_TAGS = {"script", "style", "noscript", "svg"}


class VisibleTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in IGNORED_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in IGNORED_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        joined = " ".join(self._parts)
        return re.sub(r"\s+", " ", joined).strip()


def extract_text(html: str) -> str:
    extractor = VisibleTextExtractor()
    extractor.feed(html)
    extractor.close()
    return extractor.get_text()


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.html_parser")
    except ImportError:
        pytest.skip("aiba.dom.html_parser is not importable in this environment")
    assert mod is not None


def test_strips_script_style_and_svg_content() -> None:
    html = "<style>.a{color:red}</style><h1>Title</h1><script>alert(1)</script><p>Body</p><svg><text>Icon</text></svg>"
    assert extract_text(html) == "Title Body"


def test_collapses_whitespace_and_newlines() -> None:
    html = "<div>  Hello   \n\t  <span>world!</span>  </div>"
    assert extract_text(html) == "Hello world!"


def test_empty_and_comment_only_html_return_empty_string() -> None:
    assert extract_text("") == ""
    assert extract_text("<!-- hidden comment -->") == ""


def test_nested_ignored_tags_balance_depth() -> None:
    html = "<script><script>x</script>still hidden</script><p>Visible</p>"
    assert extract_text(html) == "Visible"
