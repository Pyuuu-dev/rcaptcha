"""Tests for the slider detector and solver geometry helpers."""

from __future__ import annotations

from rcaptcha.core.browser import StaticHtmlPage
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.detectors.slider import SliderCaptchaDetector
from rcaptcha.solvers.slider_solver import (
    SliderSolver,
    _human_drag_offsets,
    find_gap_x,
    make_synthetic_slider,
)

# ---------- detector ----------


def test_slider_detector_finds_container(slider_page: StaticHtmlPage) -> None:
    found = SliderCaptchaDetector().detect(slider_page)
    assert len(found) == 1
    info = found[0]
    assert info.type is CaptchaType.SLIDER
    assert info.selector == "#slider-cap"
    assert info.metadata["handle_selector"] == "#slide-btn"


def test_slider_detector_no_false_positive() -> None:
    page = StaticHtmlPage("<html><body><div class='card'>nope</div></body></html>")
    assert SliderCaptchaDetector().detect(page) == []


def test_slider_detector_recognizes_geetest_style() -> None:
    page = StaticHtmlPage(
        """
        <html><body>
        <div class='geetest_box'>
          <div class='geetest_slider_btn handler'></div>
        </div>
        </body></html>
        """
    )
    found = SliderCaptchaDetector().detect(page)
    assert any(info.type is CaptchaType.SLIDER for info in found)


# ---------- find_gap_x ----------


def test_find_gap_x_recovers_planted_gap() -> None:
    # Plant the gap at x=200 and assert the detector locates one of its edges.
    # The fallback Canny heuristic finds the strongest vertical edge column,
    # which corresponds to either the left or right side of the 40-px wide gap.
    img = make_synthetic_slider(width=320, height=160, gap_x=200)
    found = find_gap_x(img)
    assert 195 <= found <= 245, f"found={found}, expected within gap [200, 240]"


def test_find_gap_x_handles_different_positions() -> None:
    gap_w = 40  # synthetic gap width
    for true_x in (60, 120, 240):
        img = make_synthetic_slider(width=320, height=160, gap_x=true_x)
        got = find_gap_x(img)
        # Locator may pick the left or right edge of the planted gap.
        assert true_x - 5 <= got <= true_x + gap_w + 5, f"got {got} for gap@{true_x}"


def test_find_gap_x_invalid_image_raises() -> None:
    import pytest

    with pytest.raises(ValueError):
        find_gap_x(b"not-an-image")


# ---------- drag offsets ----------


def test_drag_offsets_sum_to_target_distance() -> None:
    distance = 150
    offsets = _human_drag_offsets(distance, steps=20)
    assert len(offsets) == 20
    total = sum(dx for dx, _ in offsets)
    assert abs(total - distance) < 1.0


def test_drag_offsets_zero_distance() -> None:
    assert _human_drag_offsets(0) == []


# ---------- solver dry-run ----------


class _FakeCtx:
    def __init__(self) -> None:
        self.dry_run = True
        self.page = None
        self.config = None


def test_slider_solver_dry_run() -> None:
    info = CaptchaInfo(
        type=CaptchaType.SLIDER,
        selector="#slider-cap",
        metadata={"handle_selector": "#slide-btn"},
    )
    result = SliderSolver().solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success
    assert result.value == "<dry-run>"


def test_slider_solver_missing_handle() -> None:
    info = CaptchaInfo(
        type=CaptchaType.SLIDER,
        selector="#slider-cap",
        metadata={},
    )
    result = SliderSolver().solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert not result.success
    assert "handle_selector" in (result.reason or "")
