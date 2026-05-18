"""Image OCR solver — OpenCV preprocessing + Tesseract.

Workflow:

1. Take a screenshot of the captcha image element via Playwright.
2. Pre-process with OpenCV: grayscale, denoise, adaptive threshold.
3. Run Tesseract with character whitelist suited for typical text/number
   captchas (alphanumerics, no punctuation).
4. Strip whitespace; if confidence is too low or empty, retry with a
   different preprocessing pass.
5. Fill the answer into the associated input (unless dry_run).

Public utilities ``preprocess_image`` and ``ocr_image`` are exposed for
unit tests so we can verify the OCR path against generated PIL images
without needing a browser.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass

import cv2
import numpy as np
import pytesseract
from PIL import Image

from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha
from rcaptcha.solvers.base import BaseSolver, SolveContext

# Tesseract config: single line, character whitelist for alnum captchas.
_TESS_CONFIG_DEFAULT = (
    "--psm 7 "  # treat the image as a single line of text
    "-c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
)
_TESS_CONFIG_DIGITS = "--psm 7 -c tessedit_char_whitelist=0123456789"


@dataclass(frozen=True)
class OCRAttempt:
    text: str
    confidence: float  # 0..100
    config: str


def preprocess_image(
    img_bytes: bytes,
    *,
    upscale: int = 2,
    invert: bool = False,
) -> np.ndarray:
    """Standard preprocessing for captcha images.

    Returns a 2D ``uint8`` numpy array suitable for Tesseract.
    """
    pil = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(pil)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    # Upscale to give Tesseract more pixels to chew on.
    if upscale > 1:
        gray = cv2.resize(
            gray,
            (gray.shape[1] * upscale, gray.shape[0] * upscale),
            interpolation=cv2.INTER_CUBIC,
        )

    # Denoise.
    gray = cv2.bilateralFilter(gray, d=5, sigmaColor=50, sigmaSpace=50)

    # Adaptive threshold handles uneven backgrounds better than Otsu for noisy captchas.
    thresh = cv2.adaptiveThreshold(
        gray,
        maxValue=255,
        adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        thresholdType=cv2.THRESH_BINARY,
        blockSize=31,
        C=10,
    )

    if invert:
        thresh = cv2.bitwise_not(thresh)

    # Light morphological opening to remove specks.
    kernel = np.ones((2, 2), np.uint8)
    cleaned = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)

    return cleaned  # type: ignore[no-any-return]


def ocr_image(
    img_bytes: bytes,
    *,
    config: str = _TESS_CONFIG_DEFAULT,
    invert: bool = False,
    upscale: int = 2,
) -> OCRAttempt:
    """Run a single OCR attempt and return text + average confidence."""
    processed = preprocess_image(img_bytes, upscale=upscale, invert=invert)

    data = pytesseract.image_to_data(
        processed,
        config=config,
        output_type=pytesseract.Output.DICT,
    )

    words = [w for w in data.get("text", []) if isinstance(w, str) and w.strip()]
    confs_raw = data.get("conf", [])
    confs = [float(c) for c in confs_raw if _is_number(c) and float(c) >= 0]

    text = "".join(words).strip()
    avg = sum(confs) / len(confs) if confs else 0.0
    return OCRAttempt(text=text, confidence=avg, config=config)


def _is_number(value: object) -> bool:
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return False
        return True
    return False


def solve_image_bytes(
    img_bytes: bytes,
    *,
    digits_only: bool = False,
    min_confidence: float = 60.0,
) -> OCRAttempt:
    """Try a few preprocessing strategies and return the best attempt."""
    base_config = _TESS_CONFIG_DIGITS if digits_only else _TESS_CONFIG_DEFAULT
    attempts: list[OCRAttempt] = []
    for invert in (False, True):
        for upscale in (2, 3):
            try:
                attempt = ocr_image(
                    img_bytes,
                    config=base_config,
                    invert=invert,
                    upscale=upscale,
                )
            except Exception:  # noqa: BLE001, S112 — try the next preprocessing pass
                continue
            attempts.append(attempt)
            if attempt.text and attempt.confidence >= min_confidence:
                return attempt
    if not attempts:
        return OCRAttempt(text="", confidence=0.0, config=base_config)
    # Return the best attempt by (has-text, confidence) score.
    return max(
        attempts,
        key=lambda a: (1 if a.text else 0, a.confidence, len(a.text)),
    )


class ImageOCRSolver(BaseSolver):
    type = CaptchaType.IMAGE_OCR

    def __init__(self, *, min_confidence: float = 60.0) -> None:
        self.min_confidence = min_confidence

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        image_selector = info.metadata.get("image_selector")
        if not isinstance(image_selector, str) or not image_selector:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason="missing 'image_selector' in detector metadata",
                duration_ms=_elapsed_ms(start),
            )

        digits_only = bool(info.metadata.get("digits_only", False))

        if ctx.dry_run:
            return SolvedCaptcha(
                info=info,
                success=True,
                value="<dry-run>",
                duration_ms=_elapsed_ms(start),
            )

        try:
            element = ctx.page.raw.locator(image_selector).first
            img_bytes = element.screenshot()
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"failed to screenshot {image_selector!r}: {e}",
                duration_ms=_elapsed_ms(start),
            )

        attempt = solve_image_bytes(
            img_bytes,
            digits_only=digits_only,
            min_confidence=self.min_confidence,
        )

        if not attempt.text:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"OCR produced no text (best confidence={attempt.confidence:.1f})",
                duration_ms=_elapsed_ms(start),
            )

        try:
            ctx.page.raw.fill(info.selector, attempt.text)
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                value=attempt.text,
                reason=f"failed to fill {info.selector!r}: {e}",
                duration_ms=_elapsed_ms(start),
            )

        return SolvedCaptcha(
            info=info,
            success=True,
            value=attempt.text,
            duration_ms=_elapsed_ms(start),
        )


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
