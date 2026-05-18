"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from rcaptcha.core.browser import StaticHtmlPage
from rcaptcha.core.config import ClientConfig

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _load_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


@pytest.fixture
def fixture_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def math_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("math_id_plus.html"),
        url="http://test.local/login",
    )


@pytest.fixture
def math_en_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("math_en_minus.html"),
        url="http://test.local/contact",
    )


@pytest.fixture
def recaptcha_v2_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("recaptcha_v2.html"),
        url="http://test.local/v2",
    )


@pytest.fixture
def recaptcha_v3_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("recaptcha_v3.html"),
        url="http://test.local/v3",
    )


@pytest.fixture
def hcaptcha_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("hcaptcha.html"),
        url="http://test.local/h",
    )


@pytest.fixture
def turnstile_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("turnstile.html"),
        url="http://test.local/turnstile",
    )


@pytest.fixture
def image_ocr_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("image_ocr.html"),
        url="http://test.local/ocr",
    )


@pytest.fixture
def slider_page() -> StaticHtmlPage:
    return StaticHtmlPage(
        _load_fixture("slider.html"),
        url="http://test.local/slider",
    )


@pytest.fixture
def client_config() -> ClientConfig:
    return ClientConfig(
        client="test-client",
        allowed_domains=["test.local", "*.test.local"],
    )
