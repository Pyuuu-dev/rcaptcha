"""Slider / puzzle captcha solver.

Strategy:

1. Screenshot the captcha container (background) and the puzzle-piece image.
2. Use template matching (or an absolute diff) to find the X offset of
   the gap on the background.
3. Compute the drag distance from the handle's current position.
4. Simulate a human-like drag using a Bezier-flavored curve with small
   jitter and easing, via Playwright's mouse API.

This is a best-effort solver. It works against typical SVG/PNG slider
captchas where the gap is visually distinct (Aliyun NC-style, JD/yiweiyun
clones, Laravel slider widgets). It will not defeat services that
employ behavior analysis (Geetest v3+, modern hCaptcha-slider).

For deterministic unit tests, ``find_gap_x`` is exposed as a pure
function so we can verify the geometry without a browser.
"""

from __future__ import annotations

import io
import math
import random
import time

import cv2
import numpy as np
from PIL import Image

from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha
from rcaptcha.solvers.base import BaseSolver, SolveContext


def find_gap_x(
    background: bytes,
    puzzle: bytes | None = None,
    *,
    edge_threshold: int = 80,
) -> int:
    """Find the x-coordinate (in pixels) of the gap on the slider background.

    If ``puzzle`` is provided, runs cv2.matchTemplate. Otherwise, falls
    back to a Canny-edge column-sum heuristic which works for backgrounds
    where the gap is the dominant vertical edge.
    """
    bg = cv2.imdecode(np.frombuffer(background, np.uint8), cv2.IMREAD_GRAYSCALE)
    if bg is None:
        raise ValueError("could not decode background image")

    if puzzle is not None:
        pz = cv2.imdecode(np.frombuffer(puzzle, np.uint8), cv2.IMREAD_GRAYSCALE)
        if pz is None:
            raise ValueError("could not decode puzzle image")
        # Edge-based template match is far more robust than raw pixel match.
        bg_edges = cv2.Canny(bg, 100, 200)
        pz_edges = cv2.Canny(pz, 100, 200)
        result = cv2.matchTemplate(bg_edges, pz_edges, cv2.TM_CCOEFF_NORMED)
        _, _, _, max_loc = cv2.minMaxLoc(result)
        return int(max_loc[0])

    # Fallback: pick the column with the strongest vertical edge response.
    edges = cv2.Canny(bg, edge_threshold, edge_threshold * 2)
    col_sums = edges.sum(axis=0)
    return int(np.argmax(col_sums))


def _human_drag_offsets(distance: int, *, steps: int = 30) -> list[tuple[float, float]]:
    """Generate a sequence of incremental (dx, dy) offsets that look human.

    Uses an ease-out curve with mild jitter on the y-axis.
    """
    offsets: list[tuple[float, float]] = []
    if distance <= 0 or steps <= 0:
        return offsets

    rng = random.Random(0xC4FE_BABE)  # noqa: S311 — non-crypto, drag jitter only
    last_x = 0.0
    for i in range(1, steps + 1):
        # Ease-out: fast at the start, slow to a stop.
        t = i / steps
        eased = 1 - (1 - t) ** 3
        x = distance * eased
        dx = x - last_x
        last_x = x
        dy = rng.uniform(-1.0, 1.0)
        offsets.append((dx, dy))
    return offsets


class SliderSolver(BaseSolver):
    type = CaptchaType.SLIDER

    def __init__(self, *, x_correction: int = -6) -> None:
        # Most puzzle widgets render the puzzle piece slightly offset to
        # the left of the gap. A small leftward correction usually helps.
        self.x_correction = x_correction

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        handle_selector = info.metadata.get("handle_selector")
        container_selector = info.selector

        if not isinstance(handle_selector, str) or not handle_selector:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason="missing 'handle_selector' in detector metadata",
                duration_ms=_elapsed_ms(start),
            )

        if ctx.dry_run:
            return SolvedCaptcha(
                info=info,
                success=True,
                value="<dry-run>",
                duration_ms=_elapsed_ms(start),
            )

        try:
            container = ctx.page.raw.locator(container_selector).first
            bg_bytes = container.screenshot()
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"failed to screenshot container {container_selector!r}: {e}",
                duration_ms=_elapsed_ms(start),
            )

        try:
            gap_x = find_gap_x(bg_bytes)
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"could not locate gap: {e}",
                duration_ms=_elapsed_ms(start),
            )

        # Translate gap_x (in screenshot coordinates) to drag distance.
        # We approximate by dragging the handle by ``gap_x + x_correction``
        # pixels to the right.
        distance = max(0, gap_x + self.x_correction)

        try:
            handle = ctx.page.raw.locator(handle_selector).first
            box = handle.bounding_box()
            if not box:
                raise RuntimeError(f"handle {handle_selector!r} has no bounding box")
            start_x = box["x"] + box["width"] / 2
            start_y = box["y"] + box["height"] / 2

            mouse = ctx.page.raw.mouse
            mouse.move(start_x, start_y)
            mouse.down()
            cur_x, cur_y = start_x, start_y
            for dx, dy in _human_drag_offsets(distance, steps=30):
                cur_x += dx
                cur_y += dy
                mouse.move(cur_x, cur_y, steps=1)
            mouse.up()
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"drag simulation failed: {e}",
                duration_ms=_elapsed_ms(start),
            )

        return SolvedCaptcha(
            info=info,
            success=True,
            value=str(distance),
            duration_ms=_elapsed_ms(start),
        )


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


# ---- Helpers for test fixtures (generate synthetic slider images) ----


def make_synthetic_slider(width: int = 320, height: int = 160, gap_x: int = 200) -> bytes:
    """Generate a PNG of a slider-puzzle background with a gap at ``gap_x``.

    Used by tests to assert that ``find_gap_x`` recovers the planted gap.
    """
    img = Image.new("RGB", (width, height), color=(180, 180, 220))
    arr = np.array(img)
    # Add some sin-stripe texture so the gap stands out as a sharp edge.
    for x in range(width):
        v = 30 * math.sin(x / 8.0)
        arr[:, x, 0] = np.clip(arr[:, x, 0] + v, 0, 255)
    # Cut a 40x40 dark square at gap_x to simulate the gap.
    gap_w = 40
    gap_h = 40
    y0 = (height - gap_h) // 2
    arr[y0 : y0 + gap_h, gap_x : gap_x + gap_w] = (20, 20, 20)
    out = Image.fromarray(arr.astype(np.uint8))
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return buf.getvalue()
