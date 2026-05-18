"""Shared dataclasses and enums used across rcaptcha.

These are the shapes returned by detectors and solvers. They are intentionally
plain (dataclasses + Pydantic) so they serialize cleanly into audit logs and
JSON reports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class CaptchaType(str, Enum):  # noqa: UP042 — str+Enum is intentional for JSON-friendly logging
    """Enumeration of captcha types supported by rcaptcha."""

    MATH = "math"
    RECAPTCHA_V2 = "recaptcha_v2"
    RECAPTCHA_V3 = "recaptcha_v3"
    HCAPTCHA = "hcaptcha"
    TURNSTILE = "turnstile"
    IMAGE_OCR = "image_ocr"  # M2
    SLIDER = "slider"  # M2
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CaptchaInfo:
    """A captcha detected on a page.

    Attributes
    ----------
    type:
        Which captcha was detected.
    selector:
        Best-effort CSS selector that locates the captcha element.
    metadata:
        Detector-specific extras. Examples:
        - ``{"expression": "7 + 8"}`` for math captcha
        - ``{"sitekey": "6Lc..."}`` for reCAPTCHA / hCaptcha / Turnstile
        - ``{"image_url": "/captcha.png"}`` for image OCR
    confidence:
        Detector confidence, 0.0..1.0. Used by the strategy registry to
        choose the most likely solver when multiple detectors match.
    """

    type: CaptchaType
    selector: str
    metadata: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "selector": self.selector,
            "metadata": self.metadata,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class SolvedCaptcha:
    """Outcome of solving a single captcha."""

    info: CaptchaInfo
    success: bool
    value: str | None = None
    """The literal value filled into the form, when applicable (math/OCR)."""
    token: str | None = None
    """The challenge token injected into the page, when applicable (reCAPTCHA family)."""
    reason: str | None = None
    """Failure reason for diagnostics. None when success is True."""
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.info.type.value,
            "selector": self.info.selector,
            "success": self.success,
            "value": self.value,
            "token": self.token,
            "reason": self.reason,
            "duration_ms": self.duration_ms,
        }


@dataclass
class SolveResult:
    """Aggregate result of solving every captcha detected on a page."""

    solved: list[SolvedCaptcha] = field(default_factory=list)
    failed: list[SolvedCaptcha] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def success(self) -> bool:
        return not self.failed and bool(self.solved)

    def append(self, item: SolvedCaptcha) -> None:
        if item.success:
            self.solved.append(item)
        else:
            self.failed.append(item)

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat(),
            "success": self.success,
            "solved": [s.to_dict() for s in self.solved],
            "failed": [f.to_dict() for f in self.failed],
        }
