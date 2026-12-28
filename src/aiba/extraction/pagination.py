"""Pagination link discovery and bounded page/cursor crawler."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qsl, urlencode, urldefrag, urljoin, urlparse, urlunparse

_NEXT_TEXT_RE = re.compile(r"^(?:next|next page|older|load more|more|›|»|→)$", re.IGNORECASE)


def canonicalize_url(url: str) -> str:
    """Normalize a URL by removing fragments and sorting query parameters."""
    clean, _ = urldefrag(url.strip())
    parsed = urlparse(clean)
    query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)))
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    return urlunparse((scheme, netloc, path, "", query, ""))


def increment_page_param(url: str, param: str = "page") -> str:
    """Return a URL with numeric query parameter ``param`` incremented by 1."""
    parsed = urlparse(url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    try:
        current = int(params.get(param, "1"))
    except ValueError:
        current = 1
    params[param] = str(current + 1)
    return urlunparse(parsed._replace(query=urlencode(sorted(params.items())), fragment=""))


class _NextLinkParser(HTMLParser):
    """Finds candidate next-page URLs inside ``<link>`` and ``<a>`` tags."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.rel_next: str | None = None
        self.aria_next: str | None = None
        self.text_next: str | None = None
        self._current_href: str | None = None
        self._current_text: list[str] = []

    def _resolve(self, href: str) -> str | None:
        raw = href.strip()
        if not raw or raw.startswith(("#", "javascript:", "mailto:")):
            return None
        return urljoin(self.base_url, raw)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        rel_tokens = set(attr_map.get("rel", "").lower().split())
        href = attr_map.get("href", "")

        if t == "link" and "next" in rel_tokens and href and self.rel_next is None:
            self.rel_next = self._resolve(href)
        elif t == "a" and href:
            resolved = self._resolve(href)
            if not resolved:
                return
            if "next" in rel_tokens and self.rel_next is None:
                self.rel_next = resolved
            aria = attr_map.get("aria-label", "").strip()
            if self.aria_next is None and _NEXT_TEXT_RE.match(aria):
                self.aria_next = resolved
            self._current_href = resolved
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            label = " ".join("".join(self._current_text).split())
            if self.text_next is None and _NEXT_TEXT_RE.match(label):
                self.text_next = self._current_href
            self._current_href = None
            self._current_text = []


def find_next_page_url(html: str, current_url: str) -> str | None:
    """Locate the highest-confidence next-page link inside ``html``."""
    parser = _NextLinkParser(current_url)
    parser.feed(html)
    parser.close()
    return parser.rel_next or parser.aria_next or parser.text_next


@dataclass(frozen=True, slots=True)
class PaginationConfig:
    """Safety and stop conditions governing multi-page crawling."""

    max_pages: int = 10
    max_items: int = 500
    same_origin_only: bool = True
    stop_on_empty: bool = True
    page_param_fallback: str | None = None


@dataclass(frozen=True, slots=True)
class PageBatch:
    """Outcome of fetching and extracting a single page or cursor batch."""

    url: str
    page_number: int
    items: list[dict[str, Any]]
    next_url: str | None = None
    next_cursor: str | None = None


@dataclass(slots=True)
class CrawlReport:
    """Aggregate report returned by :class:`PaginationCrawler`."""

    items: list[dict[str, Any]] = field(default_factory=list)
    visited_urls: list[str] = field(default_factory=list)
    pages_fetched: int = 0
    stop_reason: str = "completed"
    errors: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        """Return summary counters for the crawl."""
        return {
            "pages_fetched": self.pages_fetched,
            "item_count": len(self.items),
            "visited_count": len(self.visited_urls),
            "stop_reason": self.stop_reason,
            "error_count": len(self.errors),
        }


class PaginationCrawler:
    """Traverses paginated HTML pages or cursor-based feeds within configured limits."""

    def __init__(self, config: PaginationConfig | None = None) -> None:
        self.config = config or PaginationConfig()

    def _same_origin(self, start_url: str, candidate_url: str) -> bool:
        a = urlparse(start_url)
        b = urlparse(candidate_url)
        return (a.scheme.lower(), a.netloc.lower()) == (b.scheme.lower(), b.netloc.lower())

    def crawl_html(
        self,
        start_url: str,
        fetch_page: Callable[[str], str],
        extract_items: Callable[[str, str], list[dict[str, Any]]],
    ) -> CrawlReport:
        """Follow next-page links starting at ``start_url`` until a stop condition fires."""
        report = CrawlReport()
        visited: set[str] = set()
        current_url: str | None = start_url

        while current_url is not None:
            if report.pages_fetched >= self.config.max_pages:
                report.stop_reason = f"max_pages:{self.config.max_pages}"
                break
            canon = canonicalize_url(current_url)
            if canon in visited:
                report.stop_reason = "cycle_detected"
                break
            if self.config.same_origin_only and not self._same_origin(start_url, current_url):
                report.stop_reason = "cross_origin_blocked"
                break

            visited.add(canon)
            report.visited_urls.append(current_url)
            try:
                html = fetch_page(current_url)
            except Exception as exc:
                report.errors.append(f"{current_url}: {exc}")
                report.stop_reason = "fetch_error"
                break

            report.pages_fetched += 1
            items = extract_items(html, current_url)
            if not items and self.config.stop_on_empty:
                report.stop_reason = "empty_page"
                break

            remaining = self.config.max_items - len(report.items)
            report.items.extend(items[:remaining])
            if len(report.items) >= self.config.max_items:
                report.stop_reason = f"max_items:{self.config.max_items}"
                break

            next_url = find_next_page_url(html, current_url)
            if next_url is None and self.config.page_param_fallback:
                next_url = increment_page_param(current_url, self.config.page_param_fallback)
            current_url = next_url
        else:
            report.stop_reason = "no_next_link"

        return report

    def crawl_cursors(
        self,
        fetch_batch: Callable[[str | None], tuple[list[dict[str, Any]], str | None]],
        *,
        initial_cursor: str | None = None,
    ) -> CrawlReport:
        """Iterate a cursor-paginated data source safely."""
        report = CrawlReport()
        seen_cursors: set[str] = set()
        cursor: str | None = initial_cursor

        while True:
            if report.pages_fetched >= self.config.max_pages:
                report.stop_reason = f"max_pages:{self.config.max_pages}"
                break
            if cursor is not None:
                if cursor in seen_cursors:
                    report.stop_reason = "cursor_cycle"
                    break
                seen_cursors.add(cursor)

            try:
                items, next_cursor = fetch_batch(cursor)
            except Exception as exc:
                report.errors.append(f"cursor={cursor}: {exc}")
                report.stop_reason = "fetch_error"
                break

            report.pages_fetched += 1
            if not items and self.config.stop_on_empty:
                report.stop_reason = "empty_batch"
                break

            remaining = self.config.max_items - len(report.items)
            report.items.extend(items[:remaining])
            if len(report.items) >= self.config.max_items:
                report.stop_reason = f"max_items:{self.config.max_items}"
                break

            if not next_cursor:
                report.stop_reason = "exhausted"
                break
            cursor = next_cursor

        return report
