"""Detectors discover captchas on a page."""

from rcaptcha.detectors.base import BaseDetector
from rcaptcha.detectors.hcaptcha import HCaptchaDetector
from rcaptcha.detectors.image_ocr import ImageOCRDetector
from rcaptcha.detectors.math_text import MathCaptchaDetector
from rcaptcha.detectors.recaptcha import ReCaptchaV2Detector, ReCaptchaV3Detector
from rcaptcha.detectors.slider import SliderCaptchaDetector
from rcaptcha.detectors.turnstile import TurnstileDetector

__all__ = [
    "BaseDetector",
    "HCaptchaDetector",
    "ImageOCRDetector",
    "MathCaptchaDetector",
    "ReCaptchaV2Detector",
    "ReCaptchaV3Detector",
    "SliderCaptchaDetector",
    "TurnstileDetector",
    "default_detectors",
]


def default_detectors() -> list[BaseDetector]:
    """Return the full set of detectors shipped with rcaptcha."""
    return [
        MathCaptchaDetector(),
        ReCaptchaV2Detector(),
        ReCaptchaV3Detector(),
        HCaptchaDetector(),
        TurnstileDetector(),
        ImageOCRDetector(),
        SliderCaptchaDetector(),
    ]
