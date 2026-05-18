"""Tests for the public ``RCaptcha`` facade against StaticHtmlPage fixtures."""

from __future__ import annotations

import pytest

from rcaptcha import RCaptcha
from rcaptcha.core.browser import StaticHtmlPage
from rcaptcha.core.config import ClientConfig
from rcaptcha.core.errors import DomainNotAllowedError
from rcaptcha.core.types import CaptchaType


def test_facade_detect_math(client_config: ClientConfig, math_page: StaticHtmlPage) -> None:
    rc = RCaptcha(client_config)
    found = rc.detect(math_page)
    types = [info.type for info in found]
    assert CaptchaType.MATH in types


def test_facade_detect_returns_none_for_irrelevant_page(
    client_config: ClientConfig,
) -> None:
    rc = RCaptcha(client_config)
    found = rc.detect(
        StaticHtmlPage(
            "<html><body><h1>About us</h1></body></html>",
            url="http://test.local/about",
        )
    )
    assert found == []


def test_facade_blocks_disallowed_domain(client_config: ClientConfig) -> None:
    rc = RCaptcha(client_config)
    with pytest.raises(DomainNotAllowedError):
        rc.detect(
            StaticHtmlPage(
                "<html></html>",
                url="https://attacker.example.com/page",
            )
        )


def test_facade_skips_disabled_detectors(
    math_page: StaticHtmlPage,
) -> None:
    cfg = ClientConfig(
        client="t",
        allowed_domains=["test.local"],
    )
    cfg.detectors.math.enabled = False

    rc = RCaptcha(cfg)
    found = rc.detect(math_page)
    assert all(info.type is not CaptchaType.MATH for info in found)


def test_facade_audit_log_written(
    tmp_path,  # type: ignore[no-untyped-def]
    math_page: StaticHtmlPage,
) -> None:
    cfg = ClientConfig(
        client="t",
        allowed_domains=["test.local"],
    )
    cfg.audit.log_file = str(tmp_path / "audit.jsonl")

    rc = RCaptcha(cfg)
    rc.detect(math_page)

    log = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert log, "audit log was not written"
    assert any('"event": "detect"' in line for line in log)
