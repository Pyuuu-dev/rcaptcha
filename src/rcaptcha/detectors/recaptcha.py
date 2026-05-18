"""reCAPTCHA v2 and v3 detectors.

We look for the standard widget markers documented by Google:

- v2 ("I'm not a robot"): a ``div.g-recaptcha`` with ``data-sitekey``,
  or an injected ``<iframe src="https://www.google.com/recaptcha/...">``.
- v3 (score-based, invisible): a script tag pointing at
  ``recaptcha/api.js?render=<sitekey>``.
"""

from __future__ import annotations

import re

from bs4 import Tag

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector

_V3_RENDER_RE = re.compile(r"recaptcha/api\.js\?(?:[^\"']*&)?render=([^&\"'\s]+)")


def _soup(page: PageLike) -> Tag:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")  # type: ignore[return-value]


class ReCaptchaV2Detector(BaseDetector):
    type = CaptchaType.RECAPTCHA_V2

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        results: list[CaptchaInfo] = []

        for node in soup.select("div.g-recaptcha, .g-recaptcha[data-sitekey]"):
            if not isinstance(node, Tag):
                continue
            sitekey = node.get("data-sitekey")
            if not isinstance(sitekey, str) or not sitekey:
                continue
            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector="div.g-recaptcha",
                    metadata={
                        "sitekey": sitekey,
                        "size": node.get("data-size", "normal"),
                        "callback": node.get("data-callback"),
                    },
                    confidence=0.98,
                )
            )

        # Fallback: detect iframe injected by api.js
        if not results:
            for iframe in soup.find_all("iframe"):
                if not isinstance(iframe, Tag):
                    continue
                src = iframe.get("src")
                if isinstance(src, str) and "recaptcha/api2/anchor" in src:
                    results.append(
                        CaptchaInfo(
                            type=self.type,
                            selector='iframe[src*="recaptcha/api2/anchor"]',
                            metadata={"sitekey": _sitekey_from_iframe_src(src)},
                            confidence=0.85,
                        )
                    )
                    break

        return results


class ReCaptchaV3Detector(BaseDetector):
    type = CaptchaType.RECAPTCHA_V3

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        for script in soup.find_all("script"):
            if not isinstance(script, Tag):
                continue
            src = script.get("src")
            if not isinstance(src, str):
                continue
            match = _V3_RENDER_RE.search(src)
            if match:
                return [
                    CaptchaInfo(
                        type=self.type,
                        selector='script[src*="recaptcha/api.js"]',
                        metadata={"sitekey": match.group(1)},
                        confidence=0.97,
                    )
                ]
        return []


def _sitekey_from_iframe_src(src: str) -> str | None:
    match = re.search(r"[?&]k=([^&]+)", src)
    return match.group(1) if match else None
