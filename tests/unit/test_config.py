"""Tests for ClientConfig / load_config / domain whitelist."""

from __future__ import annotations

from pathlib import Path

import pytest

from rcaptcha.core.config import (
    DEFAULT_TEST_KEYS,
    ClientConfig,
    load_config,
    render_sample_config,
)
from rcaptcha.core.errors import ConfigError, DomainNotAllowedError


def _write(tmp_path: Path, content: str, name: str = "rcaptcha.yml") -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_load_minimal_config(tmp_path: Path) -> None:
    cfg_path = _write(
        tmp_path,
        """
client: my-client
allowed_domains:
  - "example.local"
""",
    )
    cfg = load_config(cfg_path)
    assert cfg.client == "my-client"
    assert cfg.allowed_domains == ["example.local"]
    # Defaults applied:
    assert cfg.testkeys.recaptcha_v2 == DEFAULT_TEST_KEYS["recaptcha_v2"]
    assert cfg.detectors.math.enabled is True
    # As of M2 OCR + slider are on by default; clients can disable per their config.
    assert cfg.detectors.image_ocr.enabled is True
    assert cfg.detectors.slider.enabled is True


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yml")


def test_load_invalid_yaml_raises(tmp_path: Path) -> None:
    p = _write(tmp_path, "client: foo\n  bad: : indent")
    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_config(p)


def test_load_missing_client_field(tmp_path: Path) -> None:
    p = _write(tmp_path, "allowed_domains:\n  - example.local\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_empty_allowed_domains_rejected(tmp_path: Path) -> None:
    p = _write(tmp_path, "client: x\nallowed_domains: []\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_url_allowlist_exact() -> None:
    cfg = ClientConfig(client="x", allowed_domains=["example.local"])
    assert cfg.is_url_allowed("https://example.local/login") is True
    assert cfg.is_url_allowed("https://other.local/login") is False


def test_url_allowlist_wildcard() -> None:
    cfg = ClientConfig(client="x", allowed_domains=["*.client.local"])
    assert cfg.is_url_allowed("https://staging.client.local/login") is True
    assert cfg.is_url_allowed("https://client.local/login") is False
    assert cfg.is_url_allowed("https://attacker.com/login") is False


def test_assert_url_allowed_raises() -> None:
    cfg = ClientConfig(client="x", allowed_domains=["safe.local"])
    cfg.assert_url_allowed("https://safe.local/page")
    with pytest.raises(DomainNotAllowedError):
        cfg.assert_url_allowed("https://evil.com/page")


def test_assert_url_allowed_rejects_unparseable() -> None:
    cfg = ClientConfig(client="x", allowed_domains=["safe.local"])
    with pytest.raises(DomainNotAllowedError):
        cfg.assert_url_allowed("not-a-url")


def test_render_sample_config_is_valid_yaml(tmp_path: Path) -> None:
    rendered = render_sample_config("acme")
    p = _write(tmp_path, rendered)
    cfg = load_config(p)
    assert cfg.client == "acme"
    assert "localhost" in cfg.allowed_domains
