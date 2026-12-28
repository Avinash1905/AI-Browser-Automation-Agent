"""Readability-style article and main-content extractor in pure stdlib Python."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from aiba.extraction.base import BaseExtractor, DocumentInput, ExtractedRecord

_SPACE_RE = re.compile(r"\s+")
_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source"}
)
_BOILERPLATE_TAGS = frozenset(
    {"script", "style", "noscript", "nav", "footer", "aside", "form", "svg", "iframe"}
)
_BLOCK_TAGS = frozenset({"article", "main", "section", "div", "body"})
_TEXT_TAGS = frozenset({"p", "li", "blockquote", "pre"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4"})
_NOISE_CLASS_RE = re.compile(
    r"\b(?:nav|menu|sidebar|footer|header|comment|cookie|banner|promo|advert|share)\b",
    re.IGNORECASE,
)


def _clean_text(text: str) -> str:
    return _SPACE_RE.sub(" ", text).strip()


@dataclass(slots=True)
class _Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_Node] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)

    def raw_text(self) -> str:
        parts = list(self.texts)
        for child in self.children:
            parts.append(child.raw_text())
        return _clean_text(" ".join(parts))

    def link_text_length(self) -> int:
        total = 0
        if self.tag == "a":
            total += len(self.raw_text())
        for child in self.children:
            total += child.link_text_length()
        return total

    def iter_all(self) -> list[_Node]:
        found: list[_Node] = []
        for child in self.children:
            found.append(child)
            found.extend(child.iter_all())
        return found


class _CleanDOMBuilder(HTMLParser):
    """Builds a DOM tree skipping boilerplate/script tags and capturing page title."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node(tag="document")
        self._stack: list[_Node] = [self.root]
        self._skip_depth: int = 0
        self._in_title: bool = False
        self.title_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = True
            return
        if self._skip_depth > 0:
            if t not in _VOID_TAGS:
                self._skip_depth += 1
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        hint = f"{attr_map.get('id', '')} {attr_map.get('class', '')}"
        if t in _BOILERPLATE_TAGS or (t in {"div", "section"} and _NOISE_CLASS_RE.search(hint)):
            if t not in _VOID_TAGS:
                self._skip_depth = 1
            return

        node = _Node(tag=t, attrs=attr_map)
        self._stack[-1].children.append(node)
        if t not in _VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
            return
        if self._skip_depth > 0:
            self._skip_depth -= 1
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth == 0:
            self._stack[-1].texts.append(data)


@dataclass(frozen=True, slots=True)
class ArticleContent:
    """Extracted clean article payload."""

    title: str
    text: str
    paragraphs: tuple[str, ...]
    headings: tuple[str, ...]
    word_count: int
    reading_time_minutes: int
    link_density: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize article fields to a plain dictionary."""
        return {
            "title": self.title,
            "text": self.text,
            "paragraphs": list(self.paragraphs),
            "headings": list(self.headings),
            "word_count": self.word_count,
            "reading_time_minutes": self.reading_time_minutes,
            "link_density": round(self.link_density, 3),
        }


def _score_container(node: _Node) -> float:
    descendants = node.iter_all()
    paragraphs = [n.raw_text() for n in descendants if n.tag in _TEXT_TAGS]
    prose = " ".join(p for p in paragraphs if len(p) >= 20)
    full_text = prose if prose else node.raw_text()
    length = len(full_text)
    if length < 40:
        return 0.0

    link_len = node.link_text_length()
    link_density = min(1.0, link_len / max(1, len(node.raw_text())))
    commas = full_text.count(",") + full_text.count(".")
    bonus = 0.0
    if node.tag == "article":
        bonus += 150.0
    elif node.tag == "main":
        bonus += 120.0
    elif node.tag == "section":
        bonus += 30.0
    if node.attrs.get("role", "").lower() == "main":
        bonus += 120.0

    raw_score = length + (commas * 10.0) + bonus
    return raw_score * max(0.1, 1.0 - link_density)


def extract_article(html: str, *, words_per_minute: int = 200) -> ArticleContent:
    """Extract the dominant readable article body from raw HTML."""
    builder = _CleanDOMBuilder()
    builder.feed(html)
    builder.close()

    candidates = [n for n in builder.root.iter_all() if n.tag in _BLOCK_TAGS]
    best_node = builder.root
    best_score = 0.0
    for candidate in candidates:
        score = _score_container(candidate)
        if score > best_score:
            best_score = score
            best_node = candidate

    paragraphs: list[str] = []
    headings: list[str] = []
    for node in best_node.iter_all():
        if node.tag in _HEADING_TAGS:
            text = node.raw_text()
            if text and text not in headings:
                headings.append(text)
        elif node.tag in _TEXT_TAGS:
            text = node.raw_text()
            if len(text) >= 15 and text not in paragraphs:
                paragraphs.append(text)

    if not paragraphs:
        fallback_text = best_node.raw_text()
        if fallback_text:
            paragraphs = [fallback_text]

    body_text = "\n\n".join(paragraphs)
    words = body_text.split()
    word_count = len(words)
    reading_time = max(1, math.ceil(word_count / max(1, words_per_minute))) if word_count else 0

    full_len = max(1, len(best_node.raw_text()))
    link_density = min(1.0, best_node.link_text_length() / full_len)
    title = _clean_text("".join(builder.title_parts)) or (headings[0] if headings else "")

    return ArticleContent(
        title=title,
        text=body_text,
        paragraphs=tuple(paragraphs),
        headings=tuple(headings),
        word_count=word_count,
        reading_time_minutes=reading_time,
        link_density=link_density,
    )


class ArticleExtractor(BaseExtractor):
    """Extractor yielding a single clean :class:`ArticleContent` record per document."""

    name = "article_extractor"

    def __init__(self, *, min_words: int = 10, words_per_minute: int = 200) -> None:
        super().__init__()
        self.min_words = min_words
        self.words_per_minute = words_per_minute

    def _extract_records(
        self, document: DocumentInput, warnings: list[str]
    ) -> list[ExtractedRecord]:
        article = extract_article(document.content, words_per_minute=self.words_per_minute)
        if article.word_count < self.min_words:
            warnings.append(
                f"Extracted article has only {article.word_count} words (< {self.min_words})"
            )
            return []
        return [
            ExtractedRecord(
                data=article.to_dict(),
                source_url=document.url,
                extractor=self.name,
                metadata={"word_count": article.word_count},
            )
        ]
