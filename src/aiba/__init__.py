"""AI Browser Automation Agent (``aiba``).

A pure standard-library Python 3.10+ toolkit providing typed domain models,
resilience primitives, DOM parsing, accessibility tree construction, selector
generation, self-healing locators, diffing, and token-budget serialization.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "PACKAGE_NAME",
    "PackageInfo",
    "__version__",
    "get_package_info",
]

PACKAGE_NAME: str = "aiba"
__version__: str = "0.1.0"


@dataclass(frozen=True, slots=True)
class PackageInfo:
    """Immutable metadata describing the installed ``aiba`` distribution."""

    name: str
    version: str
    description: str
    min_python: str = "3.10"

    def format_banner(self) -> str:
        """Return a single-line identifier suitable for logs or CLI output."""
        return f"{self.name} v{self.version} (Python >= {self.min_python})"


def get_package_info() -> PackageInfo:
    """Return structured metadata for the ``aiba`` package."""
    return PackageInfo(
        name=PACKAGE_NAME,
        version=__version__,
        description="AI Browser Automation Agent",
        min_python="3.10",
    )
