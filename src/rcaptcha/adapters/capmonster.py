"""CapMonster Cloud HTTP adapter.

API reference: https://zennolab.atlassian.net/wiki/spaces/APIS/

Submission flow (JSON API):

1. POST ``/createTask`` with ``{clientKey, task: {...}}``.
2. Receive ``{"errorId": 0, "taskId": <int>}``.
3. POST ``/getTaskResult`` with ``{clientKey, taskId}`` until
   ``status == "ready"`` or until the configured timeout elapses.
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

_DEFAULT_BASE_URL = "https://api.capmonster.cloud"

_TASK_TYPE = {
    CaptchaType.RECAPTCHA_V2: "RecaptchaV2TaskProxyless",
    CaptchaType.RECAPTCHA_V3: "RecaptchaV3TaskProxyless",
    CaptchaType.HCAPTCHA: "HCaptchaTaskProxyless",
    CaptchaType.TURNSTILE: "TurnstileTaskProxyless",
}

_TOKEN_FIELD = {
    CaptchaType.RECAPTCHA_V2: "gRecaptchaResponse",
    CaptchaType.RECAPTCHA_V3: "gRecaptchaResponse",
    CaptchaType.HCAPTCHA: "gRecaptchaResponse",
    CaptchaType.TURNSTILE: "token",
}


class CapMonsterAdapter(BaseAdapter):
    name = "capmonster"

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
            raise AdapterAuthError("CapMonster API key is empty")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._poll_interval = poll_interval
        self._timeout = timeout_seconds
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=30.0)

    # ----- public API -----

    def solve(self, request: AdapterRequest) -> AdapterResponse:
        if request.type not in _TASK_TYPE:
            raise AdapterUnsupportedError(
                f"CapMonster adapter does not support {request.type.value!r}"
            )
        if not request.sitekey:
            raise AdapterError(f"sitekey is required for {request.type.value!r}")

        task_id = self._create_task(request)
        result = self._poll_result(task_id)
        token_field = _TOKEN_FIELD[request.type]
        token = result.get("solution", {}).get(token_field)
        if not isinstance(token, str) or not token:
            raise AdapterError(
                f"CapMonster response missing token field {token_field!r}: {result!r}"
            )
        return AdapterResponse(
            token=token,
            provider=self.name,
            cost_usd=_safe_float(result.get("cost")),
            raw={"taskId": task_id},
        )

    def ping(self) -> dict[str, Any]:
        resp = self._client.post(
            f"{self._base_url}/getBalance",
            json={"clientKey": self._api_key},
        )
        body = _ensure_json(resp)
        if body.get("errorId"):
            raise self._error(body)
        balance = _safe_float(body.get("balance"))
        return {"provider": self.name, "balance_usd": balance}

    # ----- internals -----

    def _create_task(self, request: AdapterRequest) -> int:
        task: dict[str, Any] = {
            "type": _TASK_TYPE[request.type],
            "websiteURL": request.page_url,
            "websiteKey": request.sitekey,
        }
        if request.type is CaptchaType.RECAPTCHA_V3:
            if request.action:
                task["pageAction"] = request.action
            if request.min_score is not None:
                task["minScore"] = request.min_score
        for k, v in request.extras.items():
            task[k] = v

        resp = self._client.post(
            f"{self._base_url}/createTask",
            json={"clientKey": self._api_key, "task": task},
        )
        body = _ensure_json(resp)
        if body.get("errorId"):
            raise self._error(body)
        task_id = body.get("taskId")
        if not isinstance(task_id, int):
            raise AdapterError(f"createTask returned no taskId: {body!r}")
        return task_id

    def _poll_result(self, task_id: int) -> dict[str, Any]:
        deadline = time.monotonic() + self._timeout
        while time.monotonic() < deadline:
            resp = self._client.post(
                f"{self._base_url}/getTaskResult",
                json={"clientKey": self._api_key, "taskId": task_id},
            )
            body = _ensure_json(resp)
            if body.get("errorId"):
                raise self._error(body)
            status = body.get("status")
            if status == "ready":
                return body
            if status == "processing":
                time.sleep(self._poll_interval)
                continue
            raise AdapterError(f"unexpected status from CapMonster: {status!r}")
        raise AdapterTimeoutError(f"CapMonster did not return a token within {self._timeout}s")

    @staticmethod
    def _error(body: dict[str, Any]) -> AdapterError:
        code = body.get("errorCode") or "ERROR"
        desc = body.get("errorDescription") or ""
        msg = f"{code}: {desc}".strip(": ")
        if code in {"ERROR_KEY_DOES_NOT_EXIST", "ERROR_INVALID_TASK_DATA"}:
            return AdapterAuthError(msg)
        return AdapterError(msg)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> CapMonsterAdapter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _ensure_json(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError as e:
        raise AdapterError(f"non-JSON response: {resp.text!r}") from e
    if not isinstance(data, dict):
        raise AdapterError(f"unexpected JSON shape: {data!r}")
    return data


def _safe_float(v: object) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None
