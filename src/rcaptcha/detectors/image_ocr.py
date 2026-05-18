"""Image OCR captcha detector.

Recognizes the common pattern of a captcha rendered as an ``<img>`` tag
backed by a server route (e.g. Laravel `mews/captcha`, Django
`captcha`, Code Igniter shield, etc.), accompanied by a sibling
``<input>`` where the user types what they see.

We look for image elements whose ``src`` or ``alt`` hints at a captcha,
plus a nearby text input. The actual pixel decoding happens in
``ImageOCRSolver``; the detector just records what it found.
"""

from __future__ import annotations

import re

from bs4 import Tag

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector

# URL or alt text hints that strongly suggest a captcha image.
_IMG_HINTS = re.compile(
    r"(captcha|securimage|kcaptcha|verifycode|verify[_-]?code|verifycode\.php)",
    re.IGNORECASE,
)

# Inputs whose name/id usually corresponds to the captcha answer.
_INPUT_NAME_HINTS = re.compile(r"(captcha|verify|code|securimage)", re.IGNORECASE)


def _soup(page: PageLike) -> Tag:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")  # type: ignore[return-value]


def _selector_for(node: Tag) -> str:
    nid = node.get("id")
    if isinstance(nid, str) and nid:
        return f"#{nid}"
    name = node.get("name")
    if isinstance(name, str) and name:
        return f'{node.name}[name="{name}"]'
    return node.name


class ImageOCRDetector(BaseDetector):
    type = CaptchaType.IMAGE_OCR

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        results: list[CaptchaInfo] = []

        for img in soup.find_all("img"):
            if not isinstance(img, Tag):
                continue
            src = img.get("src") or ""
            alt = img.get("alt") or ""
            klass = " ".join(img.get("class") or [])
            ident = img.get("id") or ""
            haystack = " ".join(v if isinstance(v, str) else "" for v in (src, alt, klass, ident))
            if not _IMG_HINTS.search(haystack):
                continue

            target_input = self._find_target_input(soup, img)
            if target_input is None:
                continue

            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector=_selector_for(target_input),
                    metadata={
                        "image_selector": _selector_for(img),
                        "image_src": src if isinstance(src, str) else None,
                        "image_alt": alt if isinstance(alt, str) else None,
                        "input_name": target_input.get("name"),
                    },
                    confidence=0.85,
                )
            )

        return results

    @staticmethod
    def _find_target_input(soup: Tag, img: Tag) -> Tag | None:
        # Look for a text input nearby with hinted name/id.
        for inp in soup.find_all("input"):
            if not isinstance(inp, Tag):
                continue
            type_attr = inp.get("type", "text")
            if type_attr in ("hidden", "submit", "button", "checkbox", "radio"):
                continue
            name = inp.get("name") or ""
            ident = inp.get("id") or ""
            if _INPUT_NAME_HINTS.search(f"{name} {ident}"):
                return inp
        # Fallback: first text input after the image element in document order.
        return img.find_next("input")
