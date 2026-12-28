"""Shared pytest fixtures for the ``aiba`` test suite."""

from __future__ import annotations

import pytest

from aiba.api.app import InMemoryStore
from aiba.core.config import Settings, load_settings


@pytest.fixture()
def default_settings() -> Settings:
    """Return validated default ``Settings`` loaded from an empty env."""
    return load_settings(env={})


@pytest.fixture()
def memory_store() -> InMemoryStore:
    """Return a clean in-memory API state store."""
    return InMemoryStore()


@pytest.fixture()
def sample_html() -> str:
    """Return a compact representative HTML document with form, table, and links."""
    return """<!doctype html>
<html>
  <head><title>AIBA Demo Store</title></head>
  <body>
    <header><h1>Catalog</h1><nav><a href="/home">Home</a><a href="/cart">Cart</a></nav></header>
    <main>
      <form id="search-form">
        <input id="q" name="search" aria-label="Search products" type="search" />
        <button id="submit-search" data-testid="search-submit" type="submit">Go</button>
      </form>
      <table id="products">
        <tr><th>Item</th><th>Price</th></tr>
        <tr><td>Keyboard</td><td>$79</td></tr>
        <tr><td>Mouse</td><td>$45</td></tr>
      </table>
    </main>
  </body>
</html>
"""
