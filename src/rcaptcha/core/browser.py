"""Page abstractions used by detectors and solvers.

We intentionally support two backends:

- A live Playwright ``Page`` (used in real test runs and CLI ``solve``).
- A static HTML string (used by ``detect`` for fast offline analysis and
  by unit tests that exercise detectors against fixture files).

Both are wrapped in a tiny ``PageLike`` protocol so detectors only need
to know how to read HTML and run light DOM queries.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from bs4 import BeautifulSoup

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page


@runtime_checkable
class PageLike(Protocol):
    """Minimal interface a detector needs from a page."""

    def html(self) -> str: ...

    def url(self) -> str: ...


class StaticHtmlPage:
    """A frozen HTML page, used for offline detection and tests."""

    def __init__(self, html: str, url: str = "about:blank") -> None:
        self._html = html
        self._url = url
        self._soup: BeautifulSoup | None = None

    def html(self) -> str:
        return self._html

    def url(self) -> str:
        return self._url

    def soup(self) -> BeautifulSoup:
        if self._soup is None:
            self._soup = BeautifulSoup(self._html, "lxml")
        return self._soup


class PlaywrightPage:
    """Adapter around a Playwright ``Page`` to look like ``PageLike``.

    We avoid importing playwright at module import time to keep tests fast
    and to allow detectors to run without a browser installed.
    """

    def __init__(self, page: Page) -> None:
        self._page = page

    @property
    def raw(self) -> Page:
        return self._page

    def html(self) -> str:
        return self._page.content()

    def url(self) -> str:
        return self._page.url

    def soup(self) -> BeautifulSoup:
        return BeautifulSoup(self._page.content(), "lxml")

    def evaluate(self, script: str, arg: Any = None) -> Any:
        return self._page.evaluate(script, arg)
