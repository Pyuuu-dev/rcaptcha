"""Build the right adapter for a client config."""

from __future__ import annotations

import os

from rcaptcha.adapters.base import AdapterAuthError, BaseAdapter
from rcaptcha.adapters.capmonster import CapMonsterAdapter
from rcaptcha.adapters.twocaptcha import TwoCaptchaAdapter
from rcaptcha.core.config import AdapterConfig
from rcaptcha.core.errors import ConfigError


def build_adapter(config: AdapterConfig) -> BaseAdapter | None:
    """Instantiate the configured adapter, or ``None`` if none is set.

    The API key is read from ``os.environ[<api_key_env>]`` so secrets
    never need to live in the YAML config.
    """
    if config.provider is None:
        return None
    if not config.api_key_env:
        raise ConfigError(
            f"adapter.provider is {config.provider!r} but adapter.api_key_env is unset"
        )
    api_key = os.environ.get(config.api_key_env, "").strip()
    if not api_key:
        raise AdapterAuthError(f"environment variable {config.api_key_env!r} is empty or unset")

    if config.provider == "2captcha":
        return TwoCaptchaAdapter(api_key, timeout_seconds=config.timeout_seconds)
    if config.provider == "capmonster":
        return CapMonsterAdapter(api_key, timeout_seconds=config.timeout_seconds)

    raise ConfigError(f"unknown adapter provider: {config.provider!r}")
