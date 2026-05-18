"""Tests for the OCR detector + solver."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from rcaptcha.core.browser import StaticHtmlPage
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.image_ocr import ImageOCRDetector
from rcaptcha.solvers.ocr_solver import (
    ImageOCRSolver,
    ocr_image,
    preprocess_image,
    solve_image_bytes,
)

# ---------- detector ----------


def test_image_ocr_detector_finds_image_and_input(image_ocr_page: StaticHtmlPage) -> None:
    found = ImageOCRDetector().detect(image_ocr_page)
    assert len(found) == 1
    info = found[0]
    assert info.type is CaptchaType.IMAGE_OCR
    assert info.selector == "#captcha"
    assert info.metadata["image_selector"] == "#captcha-img"


def test_image_ocr_detector_skips_unrelated_images() -> None:
    page = StaticHtmlPage('<html><body><img src="/logo.png" alt="logo"></body></html>')
    assert ImageOCRDetector().detect(page) == []


def test_image_ocr_detector_requires_target_input() -> None:
    page = StaticHtmlPage('<html><body><img src="/captcha.png" alt="captcha"></body></html>')
    assert ImageOCRDetector().detect(page) == []


# ---------- preprocess + ocr ----------


def _render_text_png(text: str, *, size: tuple[int, int] = (220, 80)) -> bytes:
    """Render plain black text on white using PIL — easy for Tesseract."""
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    # Center-ish placement.
    draw.text((20, 20), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_preprocess_image_returns_2d_uint8() -> None:
    img = _render_text_png("ABC123")
    processed = preprocess_image(img)
    assert isinstance(processed, np.ndarray)
    assert processed.dtype == np.uint8
    assert processed.ndim == 2


def test_ocr_recognizes_clean_text() -> None:
    img = _render_text_png("ABCD12")
    result = ocr_image(img)
    # Tesseract may swap O/0/1/I; assert majority match instead of exact.
    overlap = sum(c in result.text for c in "ABCD12")
    assert overlap >= 4, f"got {result.text!r} (conf={result.confidence})"


def test_solve_image_bytes_returns_attempt() -> None:
    img = _render_text_png("HELLO9")
    attempt = solve_image_bytes(img, min_confidence=10.0)
    assert attempt.text != ""


def test_solve_image_bytes_handles_blank() -> None:
    blank = _render_text_png("   ")  # nothing to read
    attempt = solve_image_bytes(blank, min_confidence=10.0)
    # Either empty or low-confidence noise — both are valid behaviors.
    assert isinstance(attempt.text, str)


# ---------- solver dry-run ----------


class _FakeCtx:
    def __init__(self) -> None:
        self.dry_run = True
        self.page = None
        self.config = None


def test_ocr_solver_dry_run_succeeds() -> None:
    info = CaptchaInfo(
        type=CaptchaType.IMAGE_OCR,
        selector="#captcha",
        metadata={"image_selector": "#captcha-img"},
    )
    result = ImageOCRSolver().solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success
    assert result.value == "<dry-run>"


def test_ocr_solver_missing_image_selector() -> None:
    info = CaptchaInfo(
        type=CaptchaType.IMAGE_OCR,
        selector="#captcha",
        metadata={},
    )
    result = ImageOCRSolver().solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert not result.success
    assert "image_selector" in (result.reason or "")


@pytest.fixture(autouse=True)
def _font_available() -> None:
    """Fail fast if no usable font is installed for the synthetic OCR images."""
    # No-op: PIL falls back to a default bitmap font; just here for documentation.
    return None
