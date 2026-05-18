"""End-to-end tests with a real Chromium browser.

These tests serve fixture HTML over a local HTTP server and exercise the
full RCaptcha pipeline: detect via Playwright, solve via MathSolver +
test-key injectors, then assert that the page state changed accordingly.

Marked as ``integration`` so unit-test runs can skip them quickly.
"""

from __future__ import annotations

import http.server
import socket
import socketserver
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from rcaptcha import RCaptcha
from rcaptcha.core.browser import PlaywrightPage
from rcaptcha.core.config import ClientConfig
from rcaptcha.core.types import CaptchaType

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _SilentHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@pytest.fixture(scope="module")
def fixture_server() -> Iterator[str]:
    """Spin up a tiny HTTP server that serves tests/fixtures/."""
    port = _free_port()
    handler = lambda *args, **kwargs: _SilentHandler(  # noqa: E731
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
    """Single Playwright + Chromium for the whole module."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


def _config_for(host_port: str) -> ClientConfig:
    host = host_port.replace("http://", "").split(":")[0]
    return ClientConfig(
        client="integration-test",
        allowed_domains=[host, "127.0.0.1"],
    )


@pytest.mark.integration
def test_e2e_math_solve_fills_input(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        page.goto(f"{fixture_server}/math_id_plus.html", wait_until="domcontentloaded")
        pw_page = PlaywrightPage(page)

        infos = rc.detect(pw_page)
        types = [info.type for info in infos]
        assert CaptchaType.MATH in types

        result = rc.solve_all(pw_page, infos)
        assert result.success, [(s.info.type, s.reason) for s in result.failed]

        # The solver should have filled #captcha with "15".
        value = page.eval_on_selector("#captcha", "el => el.value")
        assert value == "15"
    finally:
        page.close()


@pytest.mark.integration
def test_e2e_recaptcha_v2_token_injection(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        # Use domcontentloaded; fixture references external recaptcha script.
        page.goto(f"{fixture_server}/recaptcha_v2.html", wait_until="domcontentloaded")
        pw_page = PlaywrightPage(page)
        infos = rc.detect(pw_page)
        v2 = [i for i in infos if i.type is CaptchaType.RECAPTCHA_V2]
        assert v2, "expected reCAPTCHA v2 detection"

        result = rc.solve_all(pw_page, infos)
        assert result.success

        token = page.eval_on_selector(
            'textarea[name="g-recaptcha-response"]',
            "el => el.value",
        )
        assert token, "test-key injector should have set a non-empty token"
    finally:
        page.close()


@pytest.mark.integration
def test_e2e_turnstile_token_injection(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        page.goto(f"{fixture_server}/turnstile.html", wait_until="domcontentloaded")
        pw_page = PlaywrightPage(page)
        infos = rc.detect(pw_page)
        ts = [i for i in infos if i.type is CaptchaType.TURNSTILE]
        assert ts

        result = rc.solve_all(pw_page, infos)
        assert result.success

        token = page.eval_on_selector(
            '[name="cf-turnstile-response"]',
            "el => el.value",
        )
        assert token
    finally:
        page.close()


@pytest.mark.integration
def test_e2e_dry_run_does_not_fill(
    fixture_server: str,
    browser_factory,  # type: ignore[no-untyped-def]
) -> None:
    cfg = _config_for(fixture_server)
    rc = RCaptcha(cfg)
    page = browser_factory.new_page()
    try:
        page.goto(f"{fixture_server}/math_id_plus.html", wait_until="domcontentloaded")
        pw_page = PlaywrightPage(page)
        infos = rc.detect(pw_page)
        result = rc.solve_all(pw_page, infos, dry_run=True)
        assert result.success

        value = page.eval_on_selector("#captcha", "el => el.value")
        assert value == "", "dry-run should NOT fill the form"
    finally:
        page.close()
