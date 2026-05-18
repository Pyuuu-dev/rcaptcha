"""Base class for captcha detectors."""

from __future__ import annotations

from abc import ABC, abstractmethod

from rcaptcha.core.browser import PageLike
from rcaptcha.core.types import CaptchaInfo, CaptchaType


class BaseDetector(ABC):
    """A detector inspects a page and returns any captchas it can recognize.

    Detectors must be:
    - Pure: no side effects, no network IO beyond reading page state.
    - Cheap: detection runs on every page in a test suite.
    - Conservative: prefer false negatives over false positives. The
      strategy registry will only act on what we report.
    """

    type: CaptchaType
    """The captcha type this detector recognizes."""

    @abstractmethod
    def detect(self, page: PageLike) -> list[CaptchaInfo]:
        """Return zero or more detected captchas."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(type={self.type.value})"
