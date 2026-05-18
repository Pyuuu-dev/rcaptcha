"""Slider/puzzle captcha detector.

Recognizes the common slider-puzzle widget where the user must drag a
puzzle piece onto a target gap. Typical DOM markers:

- A container with class containing ``slider-captcha`` / ``slide-verify``
  / ``geetest`` / ``nc_wrapper`` (Aliyun-style).
- A draggable handle (often class ``handler`` / ``slide-btn``).
- A canvas or two layered images: the background and a foreground puzzle.

This detector reports what it finds; the solver does the heavy lifting
(image diff + drag simulation) in ``SliderSolver``.
"""

from __future__ import annotations

import re

from bs4 import Tag

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector

_CONTAINER_CLASS_RE = re.compile(
    r"(slider[- _]?captcha|slide[- _]?verify|slidecaptcha|slide[- _]?puzzle|"
    r"nc[-_]wrapper|geetest|drag[-_]?verify)",
    re.IGNORECASE,
)
_HANDLE_CLASS_RE = re.compile(
    r"(slider[- _]?handle|slider[- _]?btn|slide[- _]?btn|handler|drag[- _]?btn|"
    r"slide[- _]?bar)",
    re.IGNORECASE,
)


def _soup(page: PageLike) -> Tag:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")  # type: ignore[return-value]


def _selector(node: Tag) -> str:
    nid = node.get("id")
    if isinstance(nid, str) and nid:
        return f"#{nid}"
    classes = node.get("class") or []
    if classes:
        return f"{node.name}.{classes[0]}"
    return node.name


class SliderCaptchaDetector(BaseDetector):
    type = CaptchaType.SLIDER

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = _soup(page)
        results: list[CaptchaInfo] = []
        seen: set[str] = set()

        for node in soup.find_all(True):
            if not isinstance(node, Tag):
                continue
            classes = node.get("class") or []
            class_str = " ".join(classes) if isinstance(classes, list) else str(classes)
            if not _CONTAINER_CLASS_RE.search(class_str):
                continue

            container_sel = _selector(node)
            if container_sel in seen:
                continue
            seen.add(container_sel)

            handle = self._find_handle(node)
            track_canvas = node.find("canvas")
            puzzle_img = node.find("img")

            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector=container_sel,
                    metadata={
                        "handle_selector": _selector(handle) if handle else None,
                        "has_canvas": track_canvas is not None,
                        "has_image": puzzle_img is not None,
                    },
                    confidence=0.8 if handle else 0.6,
                )
            )

        return results

    @staticmethod
    def _find_handle(container: Tag) -> Tag | None:
        for child in container.find_all(True):
            if not isinstance(child, Tag):
                continue
            classes = child.get("class") or []
            class_str = " ".join(classes) if isinstance(classes, list) else str(classes)
            if _HANDLE_CLASS_RE.search(class_str):
                return child
        return None
