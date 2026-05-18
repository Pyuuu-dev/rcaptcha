"""Integration tests for M2 features: OCR solving and scenario runner."""

from __future__ import annotations

import http.server
import io
import socket
import socketserver
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from rcaptcha import RCaptcha
from rcaptcha.core.browser import PlaywrightPage
from rcaptcha.core.config import ClientConfig
from rcaptcha.core.types import CaptchaType
from rcaptcha.scenario.engine import ScenarioFile, ScenarioRunner, ScenarioStep

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"
CAPTCHA_TEXT = "ABCDEF"


def _captcha_png(text: str = CAPTCHA_TEXT) -> bytes:
    img = Image.new("RGB", (220, 80), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            44,
        )
    except OSError:
        font = ImageFont.load_default()
    draw.text((20, 12), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _OCRHandler(http.server.SimpleHTTPRequestHandler):
    """Static fixtures + a synthesized /captcha.png route."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/captcha.png":
            png = _captcha_png()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            self.wfile.write(png)
            return
        super().do_GET()


@pytest.fixture(scope="module")
def fixture_server() -> Iterator[str]:
    port = _free_port()
    handler = lambda *args, **kwargs: _OCRHandler(  # noqa: E731
        *args, directory=str(FIXTURES_DIR), **kwargs
    )
    with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            httpd.shutdown()


@pytest.fixture(scope="module")
def browser_factory():  # type: ignore[no-untyped-def]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


def _config_for(host_port: str) -> ClientConfig:
    host = host_port.replace("http://", "").split(":")[0]
    return ClientConfig(
        client="m2-integration",
        allowed_domains=[host, "127.0.0.1"],
    )


# ---------- OCR end-to-end ----------


@pytest.mark.integration
def test_e2e_ocr_solver_fills_input(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        page.goto(f"{fixture_server}/image_ocr.html", wait_until="domcontentloaded")
        # Wait for the dynamic captcha image to load.
        page.wait_for_selector("#captcha-img")
        pw_page = PlaywrightPage(page)

        infos = rc.detect(pw_page)
        ocr = [i for i in infos if i.type is CaptchaType.IMAGE_OCR]
        assert ocr, "expected image OCR detection"

        result = rc.solve_all(pw_page, ocr)
        assert result.success, [(s.info.type, s.reason) for s in result.failed]

        value = page.eval_on_selector("#captcha", "el => el.value")
        # Tesseract is fuzzy; require at least 4/6 chars match.
        overlap = sum(c in value for c in CAPTCHA_TEXT)
        assert overlap >= 4, f"OCR returned {value!r}"
    finally:
        page.close()


# ---------- Scenario runner ----------


@pytest.mark.integration
def test_scenario_runner_executes_math_login_flow(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        scenario = ScenarioFile(
            name="Math captcha smoke",
            target=f"{fixture_server}/math_id_plus.html",
            timeout_ms=15_000,
            steps=[
                ScenarioStep(action="goto", url="{{ target }}", wait_until="domcontentloaded"),
                ScenarioStep(action="detect_captcha", expect_types=["math"]),
                ScenarioStep(action="solve_captcha"),
                ScenarioStep(action="assert_selector", selector="#captcha"),
            ],
        )
        runner = ScenarioRunner(rc, page)
        result = runner.run(scenario)
        assert result.success, [s.error for s in result.steps if s.error]
        assert all(s.success for s in result.steps)
        # Math solver should have filled the answer (15) into #captcha.
        value = page.eval_on_selector("#captcha", "el => el.value")
        assert value == "15"
    finally:
        page.close()


@pytest.mark.integration
def test_scenario_runner_reports_failed_step(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        scenario = ScenarioFile(
            name="Asserts wrong url",
            target=f"{fixture_server}/math_id_plus.html",
            timeout_ms=10_000,
            steps=[
                ScenarioStep(action="goto", url="{{ target }}", wait_until="domcontentloaded"),
                ScenarioStep(action="assert_url", contains="/this-does-not-exist"),
            ],
        )
        runner = ScenarioRunner(rc, page)
        result = runner.run(scenario)
        assert not result.success
        # First step ok, second step failed:
        assert result.steps[0].success
        assert not result.steps[1].success
        assert "does not contain" in (result.steps[1].error or "")
    finally:
        page.close()
