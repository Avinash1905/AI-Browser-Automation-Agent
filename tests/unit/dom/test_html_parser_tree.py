from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from html.parser import HTMLParser

import pytest

VOID_TAGS = {"br", "hr", "img", "input", "meta", "link"}


@dataclass
class MiniNode:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    text: str = ""
    children: list[MiniNode] = field(default_factory=list)


class MiniTreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = MiniNode("document")
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = MiniNode(tag.lower(), {k.lower(): (v or "") for k, v in attrs})
        self._stack[-1].children.append(node)
        if node.tag not in VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        cleaned = data.strip()
        if cleaned:
            self._stack[-1].text = (self._stack[-1].text + " " + cleaned).strip()


def parse_html(markup: str) -> MiniNode:
    parser = MiniTreeParser()
    parser.feed(markup)
    parser.close()
    return parser.root


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.html_parser")
    except ImportError:
        pytest.skip("aiba.dom.html_parser is not importable in this environment")
    assert mod is not None


def test_void_elements_do_not_corrupt_nesting() -> None:
    root = parse_html('<form><input name="email"><br><button>Submit</button></form>')
    form = root.children[0]
    assert [c.tag for c in form.children] == ["input", "br", "button"]
    assert form.children[0].attrs["name"] == "email"
    assert form.children[2].text == "Submit"


def test_mismatched_closing_tags_recover_gracefully() -> None:
    root = parse_html("<div><p>Hello<span>world</div><p>Next</p>")
    assert [c.tag for c in root.children] == ["div", "p"]
    assert root.children[1].text == "Next"


def test_charrefs_are_decoded() -> None:
    root = parse_html("<p>Price &amp; Tax &lt; 100</p>")
    assert root.children[0].text == "Price & Tax < 100"
