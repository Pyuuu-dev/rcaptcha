"""Math captcha detector.

Recognizes the very common "What is X + Y?" / "Berapa hasil dari X + Y?"
pattern used by many Laravel and PHP applications. The label that contains
the expression usually points at an ``<input>`` via ``for=``/``id=``.

Example DOM (from puskesmas.ldctesting.my.id/login):

    <label for="captcha">
        Verifikasi: Berapa hasil dari <span>7 + 8</span> ?
    </label>
    <input id="captcha" name="captcha" type="number" required>
"""

from __future__ import annotations

import re

from bs4 import Tag

from rcaptcha.core.browser import PageLike, StaticHtmlPage
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.base import BaseDetector

# Match: number, operator, number. Operators include common Indonesian
# typography (× for multiply, − for minus).
_EXPRESSION_RE = re.compile(
    r"(?P<lhs>-?\d{1,4})\s*(?P<op>[+\-*/x×−])\s*(?P<rhs>-?\d{1,4})",
    re.IGNORECASE,
)

# Phrases in label text that hint a math captcha. Both Indonesian and English.
_LABEL_HINTS = (
    "berapa hasil",
    "hasil dari",
    "verifikasi",
    "captcha",
    "what is",
    "result of",
    "solve",
)


class MathCaptchaDetector(BaseDetector):
    type = CaptchaType.MATH

    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        soup = page.soup() if isinstance(page, StaticHtmlPage) else _soup_from_pagelike(page)
        results: list[CaptchaInfo] = []

        # Strategy 1: scan <label> elements for an expression.
        for label in soup.find_all("label"):
            if not isinstance(label, Tag):
                continue
            text = label.get_text(" ", strip=True)
            if not text:
                continue
            match = _EXPRESSION_RE.search(text)
            if not match:
                continue
            lower = text.lower()
            hint = any(h in lower for h in _LABEL_HINTS)

            target_input = self._target_input_for_label(soup, label)
            if target_input is None:
                # Without a target input we can't fill the answer.
                continue

            selector = self._selector_for_input(target_input)
            lhs, op, rhs = match.group("lhs"), match.group("op"), match.group("rhs")
            results.append(
                CaptchaInfo(
                    type=self.type,
                    selector=selector,
                    metadata={
                        "expression": f"{lhs} {op} {rhs}",
                        "raw_label": text,
                        "input_name": target_input.get("name"),
                    },
                    confidence=0.95 if hint else 0.7,
                )
            )

        return _dedupe(results)

    @staticmethod
    def _target_input_for_label(soup: object, label: Tag) -> Tag | None:
        # Prefer explicit `for=` association.
        for_attr = label.get("for")
        if isinstance(for_attr, str) and for_attr:
            target = label.find_parent().find(id=for_attr) if label.find_parent() else None
            if target is None and hasattr(soup, "find"):
                target = soup.find(id=for_attr)  # type: ignore[attr-defined]
            if isinstance(target, Tag):
                return target

        # Fallback: look for a nested input first, then the next sibling input.
        nested = label.find("input")
        if isinstance(nested, Tag):
            return nested

        sibling = label.find_next("input")
        return sibling if isinstance(sibling, Tag) else None

    @staticmethod
    def _selector_for_input(node: Tag) -> str:
        node_id = node.get("id")
        if isinstance(node_id, str) and node_id:
            return f"#{node_id}"
        name = node.get("name")
        if isinstance(name, str) and name:
            return f'input[name="{name}"]'
        return "input"


def _soup_from_pagelike(page: PageLike) -> object:
    from bs4 import BeautifulSoup

    return BeautifulSoup(page.html(), "lxml")


def _dedupe(items: list[CaptchaInfo]) -> list[CaptchaInfo]:
    seen: set[tuple[str, str]] = set()
    unique: list[CaptchaInfo] = []
    for item in items:
        key = (item.type.value, item.selector)
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
