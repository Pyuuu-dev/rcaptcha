"""2Captcha HTTP adapter.

API reference: https://2captcha.com/2captcha-api

Submission flow (legacy ``in.php`` / ``res.php`` API, still supported):

1. POST to ``https://2captcha.com/in.php`` with the captcha challenge.
2. Receive a captcha id ``OK|<id>``.
3. Poll ``https://2captcha.com/res.php?action=get&id=<id>`` until
   ``OK|<token>`` is returned, or ``CAPCHA_NOT_READY`` while waiting.

This adapter never stores or echoes the API key. The key is supplied at
construction time by ``factory.build_adapter`` reading
``os.environ[<api_key_env>]`` from the client config.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from rcaptcha.adapters.base import (
    AdapterAuthError,
    AdapterError,
    AdapterRequest,
    AdapterResponse,
    AdapterTimeoutError,
    AdapterUnsupportedError,
    BaseAdapter,
)
from rcaptcha.core.types import CaptchaType

_DEFAULT_BASE_URL = "https://2captcha.com"

# 2Captcha "method" parameter per captcha type.
_METHOD = {
    CaptchaType.RECAPTCHA_V2: "userrecaptcha",
    CaptchaType.RECAPTCHA_V3: "userrecaptcha",
    CaptchaType.HCAPTCHA: "hcaptcha",
    CaptchaType.TURNSTILE: "turnstile",
}


class TwoCaptchaAdapter(BaseAdapter):
    name = "2captcha"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = _DEFAULT_BASE_URL,
        poll_interval: float = 5.0,
        timeout_seconds: int = 120,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise AdapterAuthError("2Captcha API key is empty")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._poll_interval = poll_interval
        self._timeout = timeout_seconds
        # Reuse a client if one is injected (tests do this); otherwise build one.
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=30.0)

    # ----- public API -----

    def solve(self, request: AdapterRequest) -> AdapterResponse:
        if request.type not in _METHOD:
            raise AdapterUnsupportedError(
                f"2Captcha adapter does not support {request.type.value!r}"
            )
        if not request.sitekey:
            raise AdapterError(f"sitekey is required for {request.type.value!r}")

        captcha_id = self._submit(request)
        token = self._poll(captcha_id)
        return AdapterResponse(
            token=token,
            provider=self.name,
            raw={"id": captcha_id},
        )

    def ping(self) -> dict[str, Any]:
        """Return the account balance reported by 2Captcha."""
        params = {"key": self._api_key, "action": "getbalance"}
        resp = self._client.get(f"{self._base_url}/res.php", params=params)
        body = resp.text.strip()
        if body.startswith("ERROR_"):
            raise self._error_from_code(body)
        try:
            balance = float(body)
        except ValueError as e:
            raise AdapterError(f"unexpected balance response: {body!r}") from e
        return {"provider": self.name, "balance_usd": balance}

    # ----- internals -----

    def _submit(self, request: AdapterRequest) -> str:
        sitekey_field = "googlekey" if request.type.value.startswith("recaptcha") else "sitekey"
        params: dict[str, str] = {
            "key": self._api_key,
            "method": _METHOD[request.type],
            sitekey_field: request.sitekey or "",
            "pageurl": request.page_url,
            "json": "0",
        }
        if request.type is CaptchaType.RECAPTCHA_V3:
            params["version"] = "v3"
            if request.action:
                params["action"] = request.action
            if request.min_score is not None:
                params["min_score"] = str(request.min_score)
        # Pass through any vendor-specific extras (e.g., enterprise: 1).
        for k, v in request.extras.items():
            params[k] = str(v)

        resp = self._client.post(f"{self._base_url}/in.php", data=params)
        body = resp.text.strip()
        if body.startswith("ERROR_"):
            raise self._error_from_code(body)
        if not body.startswith("OK|"):
            raise AdapterError(f"unexpected submit response: {body!r}")
        return body[3:]

    def _poll(self, captcha_id: str) -> str:
        deadline = time.monotonic() + self._timeout
        params = {
            "key": self._api_key,
            "action": "get",
            "id": captcha_id,
            "json": "0",
        }
        while time.monotonic() < deadline:
            resp = self._client.get(f"{self._base_url}/res.php", params=params)
            body = resp.text.strip()
            if body == "CAPCHA_NOT_READY":
                time.sleep(self._poll_interval)
                continue
            if body.startswith("ERROR_"):
                raise self._error_from_code(body)
            if body.startswith("OK|"):
                return body[3:]
            raise AdapterError(f"unexpected poll response: {body!r}")
        raise AdapterTimeoutError(f"2Captcha did not return a token within {self._timeout}s")

    @staticmethod
    def _error_from_code(body: str) -> AdapterError:
        if body in {"ERROR_KEY_DOES_NOT_EXIST", "ERROR_WRONG_USER_KEY"}:
            return AdapterAuthError(body)
        return AdapterError(body)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> TwoCaptchaAdapter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
