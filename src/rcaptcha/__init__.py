"""rcaptcha — Captcha detector & test-mode bypass library for authorized QA automation."""

from rcaptcha.core.types import (
    CaptchaInfo,
    CaptchaType,
    SolvedCaptcha,
    SolveResult,
)
from rcaptcha.facade import RCaptcha

__version__ = "0.3.0"
__all__ = [
    "CaptchaInfo",
    "CaptchaType",
    "RCaptcha",
    "SolveResult",
    "SolvedCaptcha",
    "__version__",
]
