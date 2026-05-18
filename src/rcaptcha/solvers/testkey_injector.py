"""Test sitekey injectors for vendor captchas.

These solvers do **not** attempt to defeat real captchas. They assume the
target page is running in a *test environment* configured with a vendor's
public test sitekey (or the client's own staging sitekey). When that is
the case, the captcha challenge always returns a passing token, and we
just need to make sure the form has a token to submit.

Strategy per vendor:

- **reCAPTCHA v2**: Override the rendered ``<textarea name="g-recaptcha-response">``
  with the test token. If the widget hasn't rendered yet, create the textarea.
- **reCAPTCHA v3**: Run ``grecaptcha.execute(testkey, {action})`` to obtain a
  fresh token, then deposit it into the form's hidden input.
- **hCaptcha**: Override ``<textarea name="h-captcha-response">``.
- **Cloudflare Turnstile**: Override ``<input name="cf-turnstile-response">``.

If the target site is *not* in test mode, these solvers will still inject
a token but the server will reject it on submit. That is the correct
behavior — rcaptcha never tries to forge production captcha proofs.
"""

from __future__ import annotations

import time

from rcaptcha.core.errors import InjectionFailedError
from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha
from rcaptcha.solvers.base import BaseSolver, SolveContext

# A 'token' that is recognizable as test-mode. The vendor test sitekeys
# accept any non-empty string — these strings are useful in audit logs.
# (S105 disabled: these are documented test fixtures, not credentials.)
_TEST_TOKEN_RECAPTCHA_V2 = "rcaptcha-test-token-recaptcha-v2"  # noqa: S105
_TEST_TOKEN_HCAPTCHA = "10000000-aaaa-bbbb-cccc-000000000001"  # noqa: S105
_TEST_TOKEN_TURNSTILE = "XXXX.DUMMY.TOKEN.XXXX"  # noqa: S105


class _BaseTestKeyInjector(BaseSolver):
    """Shared scaffolding for vendor test-key injectors."""

    field_name: str
    """The hidden form field that holds the captcha response token."""

    def _inject_token(self, ctx: SolveContext, token: str) -> None:
        """Set or create a hidden field with ``name=self.field_name``.

        Tries multiple strategies because the field may be a textarea
        (reCAPTCHA / hCaptcha) or an input (Turnstile), and may or may
        not exist before injection.
        """
        script = """
        ({fieldName, token}) => {
            // 1. Update existing field if present.
            const existing = document.querySelector(
                `[name="${fieldName}"]`
            );
            if (existing) {
                existing.value = token;
                existing.dispatchEvent(new Event('input', { bubbles: true }));
                existing.dispatchEvent(new Event('change', { bubbles: true }));
                return { strategy: 'updated' };
            }
            // 2. Create a hidden textarea inside the first form on the page.
            const form = document.querySelector('form');
            if (!form) {
                return { strategy: 'no-form' };
            }
            const ta = document.createElement('textarea');
            ta.name = fieldName;
            ta.style.display = 'none';
            ta.value = token;
            form.appendChild(ta);
            return { strategy: 'created' };
        }
        """
        result = ctx.page.evaluate(script, {"fieldName": self.field_name, "token": token})
        if isinstance(result, dict) and result.get("strategy") == "no-form":
            raise InjectionFailedError(
                f"No <form> found on page; cannot inject {self.field_name!r}"
            )


class ReCaptchaV2TestKeyInjector(_BaseTestKeyInjector):
    type = CaptchaType.RECAPTCHA_V2
    field_name = "g-recaptcha-response"

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        token = _TEST_TOKEN_RECAPTCHA_V2
        if ctx.dry_run:
            return SolvedCaptcha(
                info=info,
                success=True,
                token=token,
                duration_ms=_elapsed_ms(start),
            )
        try:
            self._inject_token(ctx, token)
        except InjectionFailedError as e:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=str(e),
                duration_ms=_elapsed_ms(start),
            )
        return SolvedCaptcha(
            info=info,
            success=True,
            token=token,
            duration_ms=_elapsed_ms(start),
        )


class ReCaptchaV3TestKeyInjector(_BaseTestKeyInjector):
    """For reCAPTCHA v3, asking for a real token via ``grecaptcha.execute``
    works against the public test sitekey because Google issues a passing
    score for it. If ``grecaptcha`` isn't loaded we fall back to writing
    a sentinel token into the conventional hidden input.
    """

    type = CaptchaType.RECAPTCHA_V3
    field_name = "g-recaptcha-response"

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        sitekey = ctx.config.testkeys.recaptcha_v3
        action = info.metadata.get("action") or "submit"
        token: str | None = None

        if not ctx.dry_run:
            execute_script = """
            async ({sitekey, action}) => {
                if (typeof grecaptcha === 'undefined' || !grecaptcha.execute) {
                    return null;
                }
                await new Promise((resolve) => grecaptcha.ready(resolve));
                return await grecaptcha.execute(sitekey, { action });
            }
            """
            try:
                token = ctx.page.evaluate(execute_script, {"sitekey": sitekey, "action": action})
            except Exception as e:  # noqa: BLE001
                return SolvedCaptcha(
                    info=info,
                    success=False,
                    reason=f"grecaptcha.execute failed: {e}",
                    duration_ms=_elapsed_ms(start),
                )

        if not token:
            token = "rcaptcha-test-token-recaptcha-v3"  # noqa: S105

        if not ctx.dry_run:
            try:
                self._inject_token(ctx, token)
            except InjectionFailedError as e:
                return SolvedCaptcha(
                    info=info,
                    success=False,
                    reason=str(e),
                    duration_ms=_elapsed_ms(start),
                )

        return SolvedCaptcha(
            info=info,
            success=True,
            token=token,
            duration_ms=_elapsed_ms(start),
        )


class HCaptchaTestKeyInjector(_BaseTestKeyInjector):
    type = CaptchaType.HCAPTCHA
    field_name = "h-captcha-response"

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        token = _TEST_TOKEN_HCAPTCHA
        if ctx.dry_run:
            return SolvedCaptcha(
                info=info, success=True, token=token, duration_ms=_elapsed_ms(start)
            )
        try:
            self._inject_token(ctx, token)
        except InjectionFailedError as e:
            return SolvedCaptcha(
                info=info, success=False, reason=str(e), duration_ms=_elapsed_ms(start)
            )
        return SolvedCaptcha(info=info, success=True, token=token, duration_ms=_elapsed_ms(start))


class TurnstileTestKeyInjector(_BaseTestKeyInjector):
    type = CaptchaType.TURNSTILE
    field_name = "cf-turnstile-response"

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        token = _TEST_TOKEN_TURNSTILE
        if ctx.dry_run:
            return SolvedCaptcha(
                info=info, success=True, token=token, duration_ms=_elapsed_ms(start)
            )
        try:
            self._inject_token(ctx, token)
        except InjectionFailedError as e:
            return SolvedCaptcha(
                info=info, success=False, reason=str(e), duration_ms=_elapsed_ms(start)
            )
        return SolvedCaptcha(info=info, success=True, token=token, duration_ms=_elapsed_ms(start))


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
