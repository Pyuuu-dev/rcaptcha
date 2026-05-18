"""Adapter base types.

An adapter receives a normalized ``AdapterRequest`` describing a
captcha challenge and returns an ``AdapterResponse`` carrying the token
to inject into the page. Concrete providers (2Captcha, CapMonster, …)
inherit ``BaseAdapter`` and implement vendor-specific HTTP calls.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from rcaptcha.core.types import CaptchaType


class AdapterError(Exception):
    """Base class for adapter failures (network, balance, timeout, …)."""


class AdapterAuthError(AdapterError):
    """API key is missing or rejected by the provider."""


class AdapterTimeoutError(AdapterError):
    """The provider didn't return a solution within the timeout window."""


class AdapterUnsupportedError(AdapterError):
    """The captcha type isn't supported by this adapter."""


@dataclass(frozen=True)
class AdapterRequest:
    """Normalized request fed to an adapter."""

    type: CaptchaType
    page_url: str
    sitekey: str | None = None
    action: str | None = None
    """Used by reCAPTCHA v3 (``action`` parameter)."""
    min_score: float | None = None
    """Used by reCAPTCHA v3 (minimum acceptable score)."""
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AdapterResponse:
    """Result returned by an adapter."""

    token: str
    provider: str
    cost_usd: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class BaseAdapter(ABC):
    """Common interface for all paid solver adapters."""

    name: str
    """Stable provider identifier, e.g. ``"2captcha"``."""

    @abstractmethod
    def solve(self, request: AdapterRequest) -> AdapterResponse:
        """Submit a captcha challenge and return the response token."""

    @abstractmethod
    def ping(self) -> dict[str, Any]:
        """Health check — typically returns the account balance."""

    def supports(self, type_: CaptchaType) -> bool:
        return type_ in {
            CaptchaType.RECAPTCHA_V2,
            CaptchaType.RECAPTCHA_V3,
            CaptchaType.HCAPTCHA,
            CaptchaType.TURNSTILE,
        }
