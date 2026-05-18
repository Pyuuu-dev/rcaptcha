"""Client configuration model and YAML loader.

The config file describes per-client settings:

- which domains rcaptcha is authorized to operate against
- which test sitekeys to inject for vendor captchas
- whether (and how) to use a paid adapter (2Captcha / CapMonster)
- audit log destination

A config file is required for every client engagement. This is a deliberate
safety mechanism: without a config, rcaptcha refuses to touch any URL.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from rcaptcha.core.errors import ConfigError, DomainNotAllowedError

# Public test sitekeys documented by each vendor. These tokens are
# guaranteed to always pass verification and are intended for testing.
DEFAULT_TEST_KEYS = {
    # https://developers.google.com/recaptcha/docs/faq
    "recaptcha_v2": "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI",
    "recaptcha_v3": "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI",
    # https://docs.hcaptcha.com/#integration-testing-test-keys
    "hcaptcha": "10000000-ffff-ffff-ffff-000000000001",
    # https://developers.cloudflare.com/turnstile/troubleshooting/testing/
    "turnstile": "1x00000000000000000000AA",
}


class TestKeysConfig(BaseModel):
    """Test sitekeys to inject in test mode.

    Defaults are the vendors' official test keys, which always succeed.
    A client may override these with their own keys configured in their
    staging environment.
    """

    recaptcha_v2: str = DEFAULT_TEST_KEYS["recaptcha_v2"]
    recaptcha_v3: str = DEFAULT_TEST_KEYS["recaptcha_v3"]
    hcaptcha: str = DEFAULT_TEST_KEYS["hcaptcha"]
    turnstile: str = DEFAULT_TEST_KEYS["turnstile"]


class DetectorToggle(BaseModel):
    enabled: bool = True


class DetectorsConfig(BaseModel):
    math: DetectorToggle = Field(default_factory=DetectorToggle)
    recaptcha_v2: DetectorToggle = Field(default_factory=DetectorToggle)
    recaptcha_v3: DetectorToggle = Field(default_factory=DetectorToggle)
    hcaptcha: DetectorToggle = Field(default_factory=DetectorToggle)
    turnstile: DetectorToggle = Field(default_factory=DetectorToggle)
    image_ocr: DetectorToggle = Field(default_factory=DetectorToggle)
    slider: DetectorToggle = Field(default_factory=DetectorToggle)


class AdapterConfig(BaseModel):
    """Optional paid captcha-solver adapter.

    Off by default. When enabled, the *client* supplies the API key and
    accepts the third-party vendor's terms. rcaptcha is just a client.
    """

    provider: Literal["2captcha", "capmonster"] | None = None
    api_key_env: str | None = None
    timeout_seconds: int = 120


class AuditConfig(BaseModel):
    log_file: str = "rcaptcha-audit.jsonl"
    redact_inputs: bool = True


class ClientConfig(BaseModel):
    """Top-level client config."""

    client: str
    mode: Literal["staging", "testkey", "adapter"] = "staging"
    allowed_domains: list[str] = Field(default_factory=list)
    testkeys: TestKeysConfig = Field(default_factory=TestKeysConfig)
    detectors: DetectorsConfig = Field(default_factory=DetectorsConfig)
    adapter: AdapterConfig = Field(default_factory=AdapterConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)

    @field_validator("allowed_domains")
    @classmethod
    def _no_empty_domain(cls, v: list[str]) -> list[str]:
        cleaned = [d.strip() for d in v if d and d.strip()]
        if not cleaned:
            raise ValueError(
                "allowed_domains must list at least one domain (use '*' only "
                "if you really mean every host, which is strongly discouraged)"
            )
        return cleaned

    def is_url_allowed(self, url: str) -> bool:
        """Check whether a URL is authorized by the allowlist."""
        host = urlparse(url).hostname
        if not host:
            return False
        return any(fnmatch.fnmatch(host, pattern) for pattern in self.allowed_domains)

    def assert_url_allowed(self, url: str) -> None:
        """Raise DomainNotAllowedError if the URL is not authorized."""
        if not self.is_url_allowed(url):
            raise DomainNotAllowedError(
                f"URL {url!r} is not in allowed_domains for client "
                f"{self.client!r}. Update the config first."
            )


def load_config(path: str | Path) -> ClientConfig:
    """Load and validate a client config from a YAML file."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError(f"Config root must be a mapping in {p}")
    try:
        return ClientConfig.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(f"Invalid config in {p}:\n{e}") from e


SAMPLE_CONFIG_TEMPLATE = """\
# rcaptcha client config
# Generated by `rcaptcha init`

client: "{client}"
mode: "staging"   # staging | testkey | adapter

# Domains rcaptcha is authorized to operate against.
# Wildcards (fnmatch) are allowed: "*.client-staging.local"
allowed_domains:
  - "localhost"
  - "127.0.0.1"
  - "*.{client}.local"

# Vendor test sitekeys. Defaults are the public test keys that always pass.
# Override only if your client uses their own staging sitekey.
testkeys:
  recaptcha_v2: "{recaptcha_v2}"
  recaptcha_v3: "{recaptcha_v3}"
  hcaptcha:     "{hcaptcha}"
  turnstile:    "{turnstile}"

detectors:
  math:        {{enabled: true}}
  recaptcha_v2: {{enabled: true}}
  recaptcha_v3: {{enabled: true}}
  hcaptcha:    {{enabled: true}}
  turnstile:   {{enabled: true}}
  image_ocr:   {{enabled: true}}
  slider:      {{enabled: true}}

adapter:
  provider: null            # "2captcha" | "capmonster" | null
  api_key_env: null
  timeout_seconds: 120

audit:
  log_file: "rcaptcha-audit.jsonl"
  redact_inputs: true
"""


def render_sample_config(client: str) -> str:
    """Render a sample config string for a new client."""
    return SAMPLE_CONFIG_TEMPLATE.format(
        client=client,
        recaptcha_v2=DEFAULT_TEST_KEYS["recaptcha_v2"],
        recaptcha_v3=DEFAULT_TEST_KEYS["recaptcha_v3"],
        hcaptcha=DEFAULT_TEST_KEYS["hcaptcha"],
        turnstile=DEFAULT_TEST_KEYS["turnstile"],
    )
