"""Vendor-captcha solver that delegates to a paid adapter (2Captcha / CapMonster).

Used when the client config sets ``mode: adapter``. The adapter receives
the captcha challenge, returns a real solution token, and the solver
deposits it into the page's hidden response field — same plumbing used
by the test-key injectors, just with a real token.
"""

from __future__ import annotations

import time

from rcaptcha.adapters.base import (
    AdapterError,
    AdapterRequest,
    BaseAdapter,
)
from rcaptcha.core.errors import InjectionFailedError
from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha
from rcaptcha.solvers.base import BaseSolver, SolveContext

_FIELD_NAME = {
    CaptchaType.RECAPTCHA_V2: "g-recaptcha-response",
    CaptchaType.RECAPTCHA_V3: "g-recaptcha-response",
    CaptchaType.HCAPTCHA: "h-captcha-response",
    CaptchaType.TURNSTILE: "cf-turnstile-response",
}

_INJECT_SCRIPT = """
({fieldName, token}) => {
    const existing = document.querySelector(`[name="${fieldName}"]`);
    if (existing) {
        existing.value = token;
        existing.dispatchEvent(new Event('input', { bubbles: true }));
        existing.dispatchEvent(new Event('change', { bubbles: true }));
        return { strategy: 'updated' };
    }
    const form = document.querySelector('form');
    if (!form) return { strategy: 'no-form' };
    const ta = document.createElement('textarea');
    ta.name = fieldName;
    ta.style.display = 'none';
    ta.value = token;
    form.appendChild(ta);
    return { strategy: 'created' };
}
"""


class AdapterSolver(BaseSolver):
    """Adapter-backed solver for a single vendor captcha type."""

    def __init__(self, type_: CaptchaType, adapter: BaseAdapter) -> None:
        self.type = type_
        self._adapter = adapter

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        sitekey = info.metadata.get("sitekey")
        if not isinstance(sitekey, str) or not sitekey:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason="missing 'sitekey' in detector metadata",
                duration_ms=_elapsed_ms(start),
            )

        if ctx.dry_run:
            return SolvedCaptcha(
                info=info,
                success=True,
                token="<dry-run>",  # noqa: S106 — sentinel, not a credential
                duration_ms=_elapsed_ms(start),
            )

        request = AdapterRequest(
            type=self.type,
            page_url=ctx.page.url(),
            sitekey=sitekey,
            action=info.metadata.get("action") or info.metadata.get("data-action"),
        )
        try:
            response = self._adapter.solve(request)
        except AdapterError as e:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=f"{self._adapter.name}: {e}",
                duration_ms=_elapsed_ms(start),
            )

        try:
            field_name = _FIELD_NAME[self.type]
            result = ctx.page.evaluate(
                _INJECT_SCRIPT, {"fieldName": field_name, "token": response.token}
            )
            if isinstance(result, dict) and result.get("strategy") == "no-form":
                raise InjectionFailedError(f"no <form> on page for {field_name!r}")
        except InjectionFailedError as e:
            return SolvedCaptcha(
                info=info,
                success=False,
                token=response.token,
                reason=str(e),
                duration_ms=_elapsed_ms(start),
            )
        except Exception as e:  # noqa: BLE001
            return SolvedCaptcha(
                info=info,
                success=False,
                token=response.token,
                reason=f"token injection failed: {e}",
                duration_ms=_elapsed_ms(start),
            )

        return SolvedCaptcha(
            info=info,
            success=True,
            token=response.token,
            duration_ms=_elapsed_ms(start),
        )


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
