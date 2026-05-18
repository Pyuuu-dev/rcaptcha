"""hCaptcha detector.

Recognizes the standard hCaptcha widget marker:

    <div class="h-captcha" data-sitekey="..."></div>

or a deferred iframe injection from hcaptcha.com/captcha.
"""

from __future__ import annotations

import re

from bs4 import Tag

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector


def _soup(page: PageLike) -> Tag:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")  # type: ignore[return-value]


class HCaptchaDetector(BaseDetector):
    type = CaptchaType.HCAPTCHA

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        results: list[CaptchaInfo] = []

        for node in soup.select(".h-captcha, [data-hcaptcha-widget-id]"):
            if not isinstance(node, Tag):
                continue
            sitekey = node.get("data-sitekey")
            if not isinstance(sitekey, str) or not sitekey:
                continue
            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector=".h-captcha",
                    metadata={"sitekey": sitekey},
                    confidence=0.98,
                )
            )

        if not results:
            for iframe in soup.find_all("iframe"):
                if not isinstance(iframe, Tag):
                    continue
                src = iframe.get("src")
                if isinstance(src, str) and "hcaptcha.com/captcha" in src:
                    sitekey_match = re.search(r"[?&]sitekey=([^&]+)", src)
                    results.append(
                        CaptchaInfo(
                            type=self.type,
                            selector='iframe[src*="hcaptcha.com"]',
                            metadata={"sitekey": sitekey_match.group(1) if sitekey_match else None},
                            confidence=0.85,
                        )
                    )
                    break

        return results
