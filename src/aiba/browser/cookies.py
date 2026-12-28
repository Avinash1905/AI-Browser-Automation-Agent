"""Cookie jar and browser storage state persistence manager."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse


@dataclass(slots=True)
class Cookie:
    """Represents a single browser cookie."""

    name: str
    value: str
    domain: str
    path: str = "/"
    expires: float | None = None
    http_only: bool = False
    secure: bool = False
    same_site: Literal["Strict", "Lax", "None"] = "Lax"

    def is_expired(self, now: float | None = None) -> bool:
        if self.expires is None:
            return False
        current = time.time() if now is None else now
        return self.expires <= current

    def normalized_domain(self) -> str:
        return self.domain.lstrip(".").lower()

    def matches_url(self, url: str, *, now: float | None = None) -> bool:
        if self.is_expired(now=now):
            return False
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower()
        req_path = parsed.path or "/"

        if self.secure and scheme != "https":
            return False

        cookie_domain = self.normalized_domain()
        if not host or not cookie_domain:
            return False
        if self.domain.startswith("."):
            if host != cookie_domain and not host.endswith("." + cookie_domain):
                return False
        elif host != cookie_domain:
            return False

        if self.path == "/":
            return True
        if req_path == self.path:
            return True
        prefix = self.path if self.path.endswith("/") else self.path + "/"
        return req_path.startswith(prefix)

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.normalized_domain(), self.path, self.name)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "domain": self.domain,
            "path": self.path,
            "expires": self.expires,
            "httpOnly": self.http_only,
            "secure": self.secure,
            "sameSite": self.same_site,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Cookie:
        same_site = str(data.get("sameSite", data.get("same_site", "Lax")))
        if same_site not in ("Strict", "Lax", "None"):
            same_site = "Lax"
        return cls(
            name=str(data["name"]),
            value=str(data.get("value", "")),
            domain=str(data["domain"]),
            path=str(data.get("path", "/")),
            expires=float(data["expires"]) if data.get("expires") is not None else None,
            http_only=bool(data.get("httpOnly", data.get("http_only", False))),
            secure=bool(data.get("secure", False)),
            same_site=same_site,  # type: ignore[arg-type]
        )


class CookieJar:
    """In-memory cookie store supporting URL matching and expiry pruning."""

    def __init__(self, cookies: list[Cookie] | None = None) -> None:
        self._cookies: dict[tuple[str, str, str], Cookie] = {}
        if cookies:
            for cookie in cookies:
                self.set(cookie)

    def __len__(self) -> int:
        return len(self._cookies)

    def set(self, cookie: Cookie) -> None:
        if not cookie.name:
            raise ValueError("Cookie name must be non-empty.")
        if not cookie.domain:
            raise ValueError("Cookie domain must be non-empty.")
        if cookie.is_expired():
            self._cookies.pop(cookie.key, None)
            return
        self._cookies[cookie.key] = cookie

    def get(self, name: str, domain: str, path: str = "/") -> Cookie | None:
        key = (domain.lstrip(".").lower(), path, name)
        cookie = self._cookies.get(key)
        if cookie is not None and cookie.is_expired():
            self._cookies.pop(key, None)
            return None
        return cookie

    def delete(self, name: str, domain: str, path: str = "/") -> bool:
        key = (domain.lstrip(".").lower(), path, name)
        return self._cookies.pop(key, None) is not None

    def clear_domain(self, domain: str) -> int:
        target = domain.lstrip(".").lower()
        to_remove = [
            key
            for key in self._cookies
            if key[0] == target or key[0].endswith("." + target)
        ]
        for key in to_remove:
            self._cookies.pop(key, None)
        return len(to_remove)

    def prune_expired(self, *, now: float | None = None) -> int:
        current = time.time() if now is None else now
        expired_keys = [key for key, c in self._cookies.items() if c.is_expired(now=current)]
        for key in expired_keys:
            self._cookies.pop(key, None)
        return len(expired_keys)

    def for_url(self, url: str, *, now: float | None = None) -> list[Cookie]:
        matched = [c for c in self._cookies.values() if c.matches_url(url, now=now)]
        matched.sort(key=lambda c: (-len(c.path), c.name))
        return matched

    def header_for_url(self, url: str, *, now: float | None = None) -> str:
        return "; ".join(f"{c.name}={c.value}" for c in self.for_url(url, now=now))

    def all(self) -> list[Cookie]:
        return list(self._cookies.values())

    def to_list(self) -> list[dict[str, Any]]:
        return [c.to_dict() for c in self._cookies.values()]


@dataclass(slots=True)
class StorageState:
    """Combined cookies, localStorage, and sessionStorage snapshot."""

    cookies: CookieJar = field(default_factory=CookieJar)
    local_storage: dict[str, dict[str, str]] = field(default_factory=dict)
    session_storage: dict[str, dict[str, str]] = field(default_factory=dict)

    def set_local(self, origin: str, key: str, value: str) -> None:
        self.local_storage.setdefault(origin.rstrip("/"), {})[key] = value

    def get_local(self, origin: str, key: str, default: str | None = None) -> str | None:
        return self.local_storage.get(origin.rstrip("/"), {}).get(key, default)

    def set_session(self, origin: str, key: str, value: str) -> None:
        self.session_storage.setdefault(origin.rstrip("/"), {})[key] = value

    def clear_origin(self, origin: str) -> None:
        normalized = origin.rstrip("/")
        self.local_storage.pop(normalized, None)
        self.session_storage.pop(normalized, None)
        host = urlparse(normalized).hostname
        if host:
            self.cookies.clear_domain(host)

    def to_dict(self) -> dict[str, Any]:
        origins = sorted(set(self.local_storage) | set(self.session_storage))
        return {
            "cookies": self.cookies.to_list(),
            "origins": [
                {
                    "origin": origin,
                    "localStorage": [
                        {"name": k, "value": v} for k, v in self.local_storage.get(origin, {}).items()
                    ],
                    "sessionStorage": [
                        {"name": k, "value": v} for k, v in self.session_storage.get(origin, {}).items()
                    ],
                }
                for origin in origins
            ],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> StorageState:
        state = cls()
        for raw_cookie in payload.get("cookies", []):
            state.cookies.set(Cookie.from_dict(raw_cookie))
        for origin_entry in payload.get("origins", []):
            origin = str(origin_entry["origin"]).rstrip("/")
            for item in origin_entry.get("localStorage", []):
                state.set_local(origin, str(item["name"]), str(item["value"]))
            for item in origin_entry.get("sessionStorage", []):
                state.set_session(origin, str(item["name"]), str(item["value"]))
        return state

    def save_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
        return target

    @classmethod
    def load_json(cls, path: str | Path) -> StorageState:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(raw)

    def redacted_summary(self) -> dict[str, Any]:
        return {
            "cookie_count": len(self.cookies),
            "cookie_domains": sorted({c.normalized_domain() for c in self.cookies.all()}),
            "local_storage_origins": sorted(self.local_storage),
            "session_storage_origins": sorted(self.session_storage),
        }
