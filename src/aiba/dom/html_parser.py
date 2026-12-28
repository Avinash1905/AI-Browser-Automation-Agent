"""Pure standard-library HTML tree parser and visible-text extractor."""

from __future__ import annotations

from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser

from aiba.core.exceptions import DomParseError
from aiba.core.utils import normalize_whitespace
from aiba.dom.base import IGNORED_CONTENT_TAGS, VOID_TAGS, DomDocument, DomNode, DomParser, NodeType

_BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)


@dataclass(frozen=True, slots=True)
class ExtractedLink:
    """Hyperlink extracted from an anchor element."""

    href: str
    text: str
    node_id: str


class _TreeBuilder(HTMLParser):
    """Internal ``HTMLParser`` adapter constructing a ``DomNode`` tree."""

    def __init__(self, *, max_depth: int = 64, keep_comments: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.max_depth = max_depth
        self.keep_comments = keep_comments
        self._counter = 0
        self.root = DomNode(node_id="n0", node_type=NodeType.DOCUMENT, tag="#document")
        self._stack: list[DomNode] = [self.root]
        self.truncated_nodes = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"n{self._counter}"

    def _current(self) -> DomNode:
        return self._stack[-1]

    def _make_element(self, tag: str, attrs: list[tuple[str, str | None]]) -> DomNode:
        attr_map: dict[str, str] = {}
        for key, value in attrs:
            norm_key = key.lower()
            attr_map[norm_key] = "" if value is None else value
        enabled = "disabled" not in attr_map and attr_map.get("aria-disabled", "").lower() != "true"
        visible = "hidden" not in attr_map and attr_map.get("aria-hidden", "").lower() != "true"
        return DomNode(
            node_id=self._next_id(),
            node_type=NodeType.ELEMENT,
            tag=tag.lower(),
            attributes=attr_map,
            visible=visible,
            enabled=enabled,
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        norm_tag = tag.lower()
        if len(self._stack) > self.max_depth:
            self.truncated_nodes += 1
            return
        node = self._make_element(norm_tag, attrs)
        self._current().append_child(node)
        if norm_tag not in VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if len(self._stack) > self.max_depth:
            self.truncated_nodes += 1
            return
        node = self._make_element(tag.lower(), attrs)
        self._current().append_child(node)

    def handle_endtag(self, tag: str) -> None:
        norm_tag = tag.lower()
        if norm_tag in VOID_TAGS:
            return
        # Unwind stack to nearest matching open tag to tolerate malformed HTML.
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == norm_tag:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if not data:
            return
        parent = self._current()
        if parent.tag in IGNORED_CONTENT_TAGS:
            return
        normalized = normalize_whitespace(data)
        if not normalized:
            return
        text_node = DomNode(
            node_id=self._next_id(),
            node_type=NodeType.TEXT,
            tag="#text",
            text=normalized,
        )
        parent.append_child(text_node)

    def handle_comment(self, data: str) -> None:
        if not self.keep_comments:
            return
        comment_node = DomNode(
            node_id=self._next_id(),
            node_type=NodeType.COMMENT,
            tag="#comment",
            text=data.strip(),
        )
        self._current().append_child(comment_node)


class HtmlDomParser(DomParser):
    """Parse raw HTML strings into navigable ``DomDocument`` trees."""

    def __init__(self, *, max_depth: int = 64, keep_comments: bool = False) -> None:
        if max_depth <= 0:
            raise ValueError("max_depth must be positive.")
        self.max_depth = max_depth
        self.keep_comments = keep_comments

    def parse(self, source: str, *, url: str = "") -> DomDocument:
        """Parse an HTML string into a ``DomDocument`` with title and node index."""
        if not isinstance(source, str):
            raise DomParseError("HTML source must be a string.")
        builder = _TreeBuilder(max_depth=self.max_depth, keep_comments=self.keep_comments)
        try:
            builder.feed(source)
            builder.close()
        except Exception as exc:
            raise DomParseError("Failed to parse HTML document.", cause=exc) from exc

        title_node = builder.root.find_first(lambda node: node.is_element and node.tag == "title")
        title = title_node.text_content() if title_node is not None else ""
        doc = DomDocument(root=builder.root, url=url, title=title)
        doc.rebuild_index()
        return doc


def extract_visible_text(node: DomNode, *, include_hidden: bool = False) -> str:
    """Extract readable text inserting newlines across block-level elements."""
    lines: list[str] = []
    buffer: list[str] = []

    def _flush() -> None:
        if buffer:
            line = normalize_whitespace(" ".join(buffer))
            if line:
                lines.append(line)
            buffer.clear()

    def _walk(current: DomNode) -> None:
        if not include_hidden and current.is_hidden:
            return
        if current.is_element and current.tag in IGNORED_CONTENT_TAGS:
            return
        if current.is_text:
            buffer.append(unescape(current.text))
            return
        is_block = current.is_element and current.tag in _BLOCK_TAGS
        if is_block:
            _flush()
        for child in current.children:
            _walk(child)
        if current.shadow_root is not None:
            _walk(current.shadow_root)
        if is_block:
            _flush()

    _walk(node)
    _flush()
    return "\n".join(lines)


def extract_links(root: DomNode) -> list[ExtractedLink]:
    """Return all anchor links with non-empty ``href`` attributes."""
    links: list[ExtractedLink] = []
    for node in root.iter_elements():
        if node.tag == "a":
            href = node.attributes.get("href", "").strip()
            if href:
                links.append(ExtractedLink(href=href, text=node.text_content(), node_id=node.node_id))
    return links


def extract_meta_tags(root: DomNode) -> dict[str, str]:
    """Collect ``<meta name=... content=...>`` and OpenGraph properties."""
    meta: dict[str, str] = {}
    for node in root.iter_elements():
        if node.tag != "meta":
            continue
        key = node.attributes.get("name") or node.attributes.get("property")
        content = node.attributes.get("content")
        if key and content is not None:
            meta[key.lower()] = content
    return meta
