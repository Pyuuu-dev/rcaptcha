"""Tests for individual detectors against HTML fixtures."""

from __future__ import annotations

from rcaptcha.core.browser import StaticHtmlPage
from rcaptcha.core.types import CaptchaType
from rcaptcha.detectors.hcaptcha import HCaptchaDetector
from rcaptcha.detectors.math_text import MathCaptchaDetector
from rcaptcha.detectors.recaptcha import ReCaptchaV2Detector, ReCaptchaV3Detector
from rcaptcha.detectors.turnstile import TurnstileDetector

# ---------- math ----------


def test_math_detector_finds_id_plus(math_page: StaticHtmlPage) -> None:
    detector = MathCaptchaDetector()
    found = detector.detect(math_page)
    assert len(found) == 1
    info = found[0]
    assert info.type is CaptchaType.MATH
    assert info.selector == "#captcha"
    assert info.metadata["expression"].replace(" ", "") == "7+8"
    assert info.confidence >= 0.9


def test_math_detector_finds_en_minus(math_en_page: StaticHtmlPage) -> None:
    detector = MathCaptchaDetector()
    found = detector.detect(math_en_page)
    assert len(found) == 1
    info = found[0]
    assert info.selector == "#cap"
    assert info.metadata["expression"].replace(" ", "") == "12-5"


def test_math_detector_no_false_positive_on_blank() -> None:
    page = StaticHtmlPage("<html><body><p>hello</p></body></html>")
    assert MathCaptchaDetector().detect(page) == []


def test_math_detector_no_match_when_input_missing() -> None:
    """Label has expression but no associated input — should not match."""
    page = StaticHtmlPage("<html><body><label>What is 1 + 2 ?</label></body></html>")
    assert MathCaptchaDetector().detect(page) == []


# ---------- reCAPTCHA v2 / v3 ----------


def test_recaptcha_v2_detector(recaptcha_v2_page: StaticHtmlPage) -> None:
    found = ReCaptchaV2Detector().detect(recaptcha_v2_page)
    assert len(found) == 1
    assert found[0].type is CaptchaType.RECAPTCHA_V2
    assert found[0].metadata["sitekey"].startswith("6Lc")


def test_recaptcha_v3_detector(recaptcha_v3_page: StaticHtmlPage) -> None:
    found = ReCaptchaV3Detector().detect(recaptcha_v3_page)
    assert len(found) == 1
    assert found[0].type is CaptchaType.RECAPTCHA_V3
    assert found[0].metadata["sitekey"] == "6LcV3ExampleSiteKey1234567890abcde"


def test_recaptcha_v2_no_match_on_v3_page(recaptcha_v3_page: StaticHtmlPage) -> None:
    assert ReCaptchaV2Detector().detect(recaptcha_v3_page) == []


def test_recaptcha_v3_no_match_on_v2_page(recaptcha_v2_page: StaticHtmlPage) -> None:
    assert ReCaptchaV3Detector().detect(recaptcha_v2_page) == []


# ---------- hCaptcha ----------


def test_hcaptcha_detector(hcaptcha_page: StaticHtmlPage) -> None:
    found = HCaptchaDetector().detect(hcaptcha_page)
    assert len(found) == 1
    assert found[0].type is CaptchaType.HCAPTCHA
    assert found[0].metadata["sitekey"] == "HCAPTCHA-EXAMPLE-SITEKEY-12345"


def test_hcaptcha_no_match_on_other_pages(recaptcha_v2_page: StaticHtmlPage) -> None:
    assert HCaptchaDetector().detect(recaptcha_v2_page) == []


# ---------- Turnstile ----------


def test_turnstile_detector(turnstile_page: StaticHtmlPage) -> None:
    found = TurnstileDetector().detect(turnstile_page)
    assert len(found) == 1
    assert found[0].type is CaptchaType.TURNSTILE
    assert found[0].metadata["sitekey"] == "0x4AAAAAAAExampleSiteKey"


def test_turnstile_no_match_on_other_pages(hcaptcha_page: StaticHtmlPage) -> None:
    assert TurnstileDetector().detect(hcaptcha_page) == []
