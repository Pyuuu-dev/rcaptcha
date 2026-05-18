"""Cloudflare Turnstile detector.

Recognizes the standard Turnstile widget:

    <div class="cf-turnstile" data-sitekey="..."></div>

or its rendered iframe pointing at challenges.cloudflare.com.
"""

from __future__ import annotations

from bs4 import Tag

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector


def _soup(page: PageLike) -> Tag:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")  # type: ignore[return-value]


class TurnstileDetector(BaseDetector):
    type = CaptchaType.TURNSTILE

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        results: list[CaptchaInfo] = []

        for node in soup.select(".cf-turnstile, [data-cf-turnstile-sitekey]"):
            if not isinstance(node, Tag):
                continue
            sitekey = node.get("data-sitekey") or node.get("data-cf-turnstile-sitekey")
            if not isinstance(sitekey, str) or not sitekey:
                continue
            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector=".cf-turnstile",
                    metadata={
                        "sitekey": sitekey,
                        "callback": node.get("data-callback"),
                        "action": node.get("data-action"),
                    },
                    confidence=0.98,
                )
            )

        if not results:
            for iframe in soup.find_all("iframe"):
                if not isinstance(iframe, Tag):
                    continue
                src = iframe.get("src")
                if isinstance(src, str) and "challenges.cloudflare.com" in src:
                    results.append(
                        CaptchaInfo(
                            type=self.type,
                            selector='iframe[src*="challenges.cloudflare.com"]',
                            metadata={},
                            confidence=0.8,
                        )
                    )
                    break

        return results
