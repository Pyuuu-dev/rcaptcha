"""Paid captcha-solver adapters.

These wrap third-party services such as 2Captcha and CapMonster. They
exist as **adapters**: rcaptcha owns the integration code, but the
client supplies the API key and accepts the third-party vendor's terms
of service. rcaptcha never embeds vendor credentials.

When ``mode: adapter`` is set in the client config, the
``RCaptcha.solve_all`` pipeline routes vendor captchas (reCAPTCHA v2/v3,
hCaptcha, Turnstile) to the configured adapter instead of injecting
test-mode tokens. Math, OCR, and slider captchas still use built-in
solvers.
"""

from rcaptcha.adapters.base import (
    AdapterError,
    AdapterRequest,
    AdapterResponse,
    BaseAdapter,
)
from rcaptcha.adapters.capmonster import CapMonsterAdapter
from rcaptcha.adapters.factory import build_adapter
from rcaptcha.adapters.twocaptcha import TwoCaptchaAdapter

__all__ = [
    "AdapterError",
    "AdapterRequest",
    "AdapterResponse",
    "BaseAdapter",
    "CapMonsterAdapter",
    "TwoCaptchaAdapter",
    "build_adapter",
]
