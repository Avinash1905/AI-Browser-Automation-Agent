"""Repeating list and card scraper built on pure-stdlib HTML tree parsing."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from aiba.extraction.base import BaseExtractor, DocumentInput, ExtractedRecord

_SPACE_RE = re.compile(r"\s+")
_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source"}
)
_IGNORED_TAGS = frozenset({"script", "style", "noscript", "svg"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})


def _normalize_text(text: str) -> str:
    return _SPACE_RE.sub(" ", text).strip()


@dataclass(slots=True)
class _DOMNode:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_DOMNode] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)

    @property
    def classes(self) -> tuple[str, ...]:
        raw = self.attrs.get("class", "")
        return tuple(sorted(part for part in raw.split() if part))

    def signature(self) -> tuple[str, tuple[str, ...]]:
        return (self.tag, self.classes)

    def full_text(self) -> str:
        if self.tag in _IGNORED_TAGS:
            return ""
        parts: list[str] = list(self.texts)
        for child in self.children:
            text = child.full_text()
            if text:
                parts.append(text)
        return _normalize_text(" ".join(parts))

    def iter_descendants(self) -> list[_DOMNode]:
        found: list[_DOMNode] = []
        for child in self.children:
            if child.tag in _IGNORED_TAGS:
                continue
            found.append(child)
            found.extend(child.iter_descendants())
        return found


class _DOMBuilder(HTMLParser):
    """Minimal HTML tree builder ignoring void and script/style elements."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _DOMNode(tag="document")
        self._stack: list[_DOMNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        node = _DOMNode(tag=t, attrs={k.lower(): (v or "") for k, v in attrs})
        self._stack[-1].children.append(node)
        if t not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        node = _DOMNode(tag=t, attrs={k.lower(): (v or "") for k, v in attrs})
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._stack[-1].tag not in _IGNORED_TAGS:
            self._stack[-1].texts.append(data)


@dataclass(frozen=True, slots=True)
class CardItem:
    """Structured representation of a single scraped list or card element."""

    title: str
    text: str
    url: str | None = None
    image_url: str | None = None
    tag: str = ""
    classes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Convert item fields into a plain dictionary."""
        return {
            "title": self.title,
            "text": self.text,
            "url": self.url,
            "image_url": self.image_url,
            "tag": self.tag,
            "classes": list(self.classes),
        }


@dataclass(frozen=True, slots=True)
class ListGroup:
    """Cluster of repeating sibling elements sharing a structural signature."""

    signature: str
    container_tag: str
    items: tuple[CardItem, ...]

    @property
    def score(self) -> float:
        """Heuristic quality score favoring rich, repeated card/list groups."""
        count = len(self.items)
        with_links = sum(1 for item in self.items if item.url)
        with_titles = sum(1 for item in self.items if item.title)
        avg_len = sum(len(item.text) for item in self.items) / max(1, count)
        length_bonus = min(avg_len / 80.0, 2.0)
        return count + (with_links * 0.5) + (with_titles * 0.5) + length_bonus


def _node_to_card(node: _DOMNode, base_url: str) -> CardItem | None:
    text = node.full_text()
    if not text:
        return None
    descendants = node.iter_descendants()

    title = ""
    for child in descendants:
        if child.tag in _HEADING_TAGS:
            candidate = child.full_text()
            if candidate:
                title = candidate
                break

    link: str | None = None
    if node.tag == "a" and node.attrs.get("href"):
        link = urljoin(base_url, node.attrs["href"]) if base_url else node.attrs["href"]
    else:
        for child in descendants:
            if child.tag == "a" and child.attrs.get("href"):
                href = child.attrs["href"].strip()
                if href and not href.startswith("javascript:"):
                    link = urljoin(base_url, href) if base_url else href
                    if not title:
                        title = child.full_text()
                    break

    if not title:
        title = text[:80]

    image_url: str | None = None
    for child in descendants:
        if child.tag == "img" and child.attrs.get("src"):
            src = child.attrs["src"].strip()
            image_url = urljoin(base_url, src) if base_url else src
            break

    return CardItem(
        title=title,
        text=text,
        url=link,
        image_url=image_url,
        tag=node.tag,
        classes=node.classes,
    )


def find_repeating_groups(
    html: str,
    *,
    base_url: str = "",
    min_items: int = 2,
    min_text_length: int = 8,
) -> list[ListGroup]:
    """Discover repeating sibling card/list groups sorted by heuristic score."""
    builder = _DOMBuilder()
    builder.feed(html)
    builder.close()

    groups: list[ListGroup] = []
    containers = [builder.root] + builder.root.iter_descendants()
    for container in containers:
        if container.tag in _IGNORED_TAGS:
            continue
        by_sig: dict[tuple[str, tuple[str, ...]], list[_DOMNode]] = defaultdict(list)
        for child in container.children:
            if child.tag in _IGNORED_TAGS or child.tag in _VOID_TAGS:
                continue
            by_sig[child.signature()].append(child)

        for (tag, classes), nodes in by_sig.items():
            if len(nodes) < min_items:
                continue
            items: list[CardItem] = []
            for node in nodes:
                card = _node_to_card(node, base_url)
                if card is not None and len(card.text) >= min_text_length:
                    items.append(card)
            if len(items) >= min_items:
                sig_label = f"{tag}.{'.'.join(classes)}" if classes else tag
                groups.append(
                    ListGroup(
                        signature=sig_label,
                        container_tag=container.tag,
                        items=tuple(items),
                    )
                )

    groups.sort(key=lambda g: g.score, reverse=True)
    return groups


class ListCardExtractor(BaseExtractor):
    """Extractor surfacing items from the highest-scoring repeating list or card group."""

    name = "list_card_extractor"

    def __init__(
        self,
        *,
        min_items: int = 2,
        min_text_length: int = 8,
        signature_filter: str | None = None,
        all_groups: bool = False,
    ) -> None:
        super().__init__()
        self.min_items = min_items
        self.min_text_length = min_text_length
        self.signature_filter = signature_filter
        self.all_groups = all_groups

    def _extract_records(
        self, document: DocumentInput, warnings: list[str]
    ) -> list[ExtractedRecord]:
        groups = find_repeating_groups(
            document.content,
            base_url=document.url,
            min_items=self.min_items,
            min_text_length=self.min_text_length,
        )
        if self.signature_filter:
            groups = [g for g in groups if self.signature_filter in g.signature]

        if not groups:
            warnings.append("No repeating list or card groups detected")
            return []

        selected = groups if self.all_groups else groups[:1]
        records: list[ExtractedRecord] = []
        for group in selected:
            for idx, item in enumerate(group.items):
                records.append(
                    ExtractedRecord(
                        data=item.to_dict(),
                        source_url=document.url,
                        extractor=self.name,
                        metadata={
                            "group_signature": group.signature,
                            "container_tag": group.container_tag,
                            "group_score": round(group.score, 2),
                            "item_index": idx,
                        },
                    )
                )
        return records
