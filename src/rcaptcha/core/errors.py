"""Custom exceptions raised by rcaptcha."""

from __future__ import annotations


class RCaptchaError(Exception):
    """Base class for all rcaptcha exceptions."""


class ConfigError(RCaptchaError):
    """Raised when a client config is invalid or missing required fields."""


class DomainNotAllowedError(RCaptchaError):
    """Raised when a target URL is not in the client's allowlist.

    This is a hard safety net: rcaptcha refuses to operate against
    domains the client has not explicitly authorized.
    """


class UnparseableCaptchaError(RCaptchaError):
    """Raised when a detected captcha cannot be parsed by its solver."""


class UnsafeExpressionError(RCaptchaError):
    """Raised when a math expression contains disallowed AST nodes."""


class InjectionFailedError(RCaptchaError):
    """Raised when a vendor test-key token cannot be injected into the page."""


class NoSolverError(RCaptchaError):
    """Raised when no solver is registered for a detected captcha type."""
