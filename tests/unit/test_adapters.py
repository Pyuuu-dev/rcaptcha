"""Tests for the 2Captcha and CapMonster adapters.

We use ``httpx.MockTransport`` to inject deterministic responses so
the tests never touch real provider endpoints and never need an API key.
"""

from __future__ import annotations

import httpx
import pytest

from rcaptcha.adapters.base import (
    AdapterAuthError,
    AdapterError,
    AdapterRequest,
    AdapterTimeoutError,
    AdapterUnsupportedError,
)
from rcaptcha.adapters.capmonster import CapMonsterAdapter
from rcaptcha.adapters.twocaptcha import TwoCaptchaAdapter
from rcaptcha.core.types import CaptchaType

# =========================================================================
# 2Captcha
# =========================================================================


def _twocaptcha_handler_factory(responses: list[httpx.Response]):
    """Return a transport handler that yields the given responses in order."""
    iter_responses = iter(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            return next(iter_responses)
        except StopIteration:
            return httpx.Response(500, text="no more mock responses")

    return httpx.MockTransport(handler)


def _twocaptcha(responses: list[httpx.Response], **kwargs) -> TwoCaptchaAdapter:
    transport = _twocaptcha_handler_factory(responses)
    client = httpx.Client(transport=transport)
    return TwoCaptchaAdapter("test-key", client=client, poll_interval=0.0, **kwargs)


def test_2captcha_solve_recaptcha_v2_returns_token() -> None:
    adapter = _twocaptcha(
        [
            httpx.Response(200, text="OK|CAP123"),
            httpx.Response(200, text="OK|TOKEN_VALUE"),
        ]
    )
    response = adapter.solve(
        AdapterRequest(
            type=CaptchaType.RECAPTCHA_V2,
            page_url="https://example.local/login",
            sitekey="6Lc-EXAMPLE",
        )
    )
    assert response.token == "TOKEN_VALUE"
    assert response.provider == "2captcha"
    assert response.raw["id"] == "CAP123"


def test_2captcha_solve_polls_until_ready() -> None:
    adapter = _twocaptcha(
        [
            httpx.Response(200, text="OK|999"),
            httpx.Response(200, text="CAPCHA_NOT_READY"),
            httpx.Response(200, text="CAPCHA_NOT_READY"),
            httpx.Response(200, text="OK|FINALTOKEN"),
        ]
    )
    response = adapter.solve(
        AdapterRequest(
            type=CaptchaType.HCAPTCHA,
            page_url="https://example.local/login",
            sitekey="HCAP-XYZ",
        )
    )
    assert response.token == "FINALTOKEN"


def test_2captcha_solve_recaptcha_v3_includes_action() -> None:
    transport_calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        transport_calls.append(request)
        if "/in.php" in str(request.url):
            return httpx.Response(200, text="OK|42")
        return httpx.Response(200, text="OK|TOK")

    adapter = TwoCaptchaAdapter(
        "k",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        poll_interval=0.0,
    )
    adapter.solve(
        AdapterRequest(
            type=CaptchaType.RECAPTCHA_V3,
            page_url="https://example.local/x",
            sitekey="6Lc-V3",
            action="login",
            min_score=0.5,
        )
    )
    body = transport_calls[0].content.decode()
    assert "version=v3" in body
    assert "action=login" in body
    assert "min_score=0.5" in body


def test_2captcha_solve_rejects_unknown_type() -> None:
    adapter = _twocaptcha([])
    with pytest.raises(AdapterUnsupportedError):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.MATH,
                page_url="https://example.local/x",
                sitekey="x",
            )
        )


def test_2captcha_solve_requires_sitekey() -> None:
    adapter = _twocaptcha([])
    with pytest.raises(AdapterError, match="sitekey is required"):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.RECAPTCHA_V2,
                page_url="https://example.local/x",
                sitekey=None,
            )
        )


def test_2captcha_submit_error_is_auth_error() -> None:
    adapter = _twocaptcha([httpx.Response(200, text="ERROR_KEY_DOES_NOT_EXIST")])
    with pytest.raises(AdapterAuthError):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.RECAPTCHA_V2,
                page_url="https://example.local/x",
                sitekey="x",
            )
        )


def test_2captcha_solve_times_out() -> None:
    # Provide an effectively endless stream of NOT_READY so timing — not
    # exhaustion — drives the failure path.
    submitted = {"done": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if not submitted["done"]:
            submitted["done"] = True
            return httpx.Response(200, text="OK|1")
        return httpx.Response(200, text="CAPCHA_NOT_READY")

    adapter = TwoCaptchaAdapter(
        "k",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        poll_interval=0.05,
        timeout_seconds=0,
    )
    with pytest.raises(AdapterTimeoutError):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.RECAPTCHA_V2,
                page_url="https://example.local/x",
                sitekey="x",
            )
        )


def test_2captcha_ping_returns_balance() -> None:
    adapter = _twocaptcha([httpx.Response(200, text="12.345")])
    info = adapter.ping()
    assert info["provider"] == "2captcha"
    assert info["balance_usd"] == pytest.approx(12.345)


def test_2captcha_ping_auth_error() -> None:
    adapter = _twocaptcha([httpx.Response(200, text="ERROR_WRONG_USER_KEY")])
    with pytest.raises(AdapterAuthError):
        adapter.ping()


def test_2captcha_empty_key_rejected() -> None:
    with pytest.raises(AdapterAuthError):
        TwoCaptchaAdapter("")


# =========================================================================
# CapMonster
# =========================================================================


def _capmonster(responses: list[httpx.Response]) -> CapMonsterAdapter:
    iter_responses = iter(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            return next(iter_responses)
        except StopIteration:
            return httpx.Response(500, json={"errorId": 1, "errorCode": "EOF"})

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    return CapMonsterAdapter("test-key", client=client, poll_interval=0.0)


def test_capmonster_solve_recaptcha_v2() -> None:
    adapter = _capmonster(
        [
            httpx.Response(200, json={"errorId": 0, "taskId": 12}),
            httpx.Response(
                200,
                json={
                    "errorId": 0,
                    "status": "ready",
                    "solution": {"gRecaptchaResponse": "GREEN-TOKEN"},
                    "cost": "0.0008",
                },
            ),
        ]
    )
    response = adapter.solve(
        AdapterRequest(
            type=CaptchaType.RECAPTCHA_V2,
            page_url="https://example.local/login",
            sitekey="6Lc-X",
        )
    )
    assert response.token == "GREEN-TOKEN"
    assert response.provider == "capmonster"
    assert response.cost_usd == pytest.approx(0.0008)


def test_capmonster_solve_turnstile_uses_token_field() -> None:
    adapter = _capmonster(
        [
            httpx.Response(200, json={"errorId": 0, "taskId": 1}),
            httpx.Response(
                200,
                json={
                    "errorId": 0,
                    "status": "ready",
                    "solution": {"token": "TURNSTILE-TOKEN"},
                },
            ),
        ]
    )
    response = adapter.solve(
        AdapterRequest(
            type=CaptchaType.TURNSTILE,
            page_url="https://example.local/x",
            sitekey="0x4AA",
        )
    )
    assert response.token == "TURNSTILE-TOKEN"


def test_capmonster_solve_polls_processing() -> None:
    adapter = _capmonster(
        [
            httpx.Response(200, json={"errorId": 0, "taskId": 7}),
            httpx.Response(200, json={"errorId": 0, "status": "processing"}),
            httpx.Response(200, json={"errorId": 0, "status": "processing"}),
            httpx.Response(
                200,
                json={
                    "errorId": 0,
                    "status": "ready",
                    "solution": {"gRecaptchaResponse": "OK"},
                },
            ),
        ]
    )
    response = adapter.solve(
        AdapterRequest(
            type=CaptchaType.HCAPTCHA,
            page_url="https://example.local/x",
            sitekey="hc",
        )
    )
    assert response.token == "OK"


def test_capmonster_handles_error_id_at_create() -> None:
    adapter = _capmonster(
        [
            httpx.Response(
                200,
                json={
                    "errorId": 1,
                    "errorCode": "ERROR_KEY_DOES_NOT_EXIST",
                    "errorDescription": "bad key",
                },
            )
        ]
    )
    with pytest.raises(AdapterAuthError):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.RECAPTCHA_V2,
                page_url="https://example.local/x",
                sitekey="x",
            )
        )


def test_capmonster_ping_returns_balance() -> None:
    adapter = _capmonster([httpx.Response(200, json={"errorId": 0, "balance": 4.20})])
    info = adapter.ping()
    assert info["provider"] == "capmonster"
    assert info["balance_usd"] == pytest.approx(4.20)


def test_capmonster_solve_unsupported_type() -> None:
    adapter = _capmonster([])
    with pytest.raises(AdapterUnsupportedError):
        adapter.solve(
            AdapterRequest(
                type=CaptchaType.MATH,
                page_url="https://example.local/x",
                sitekey="x",
            )
        )
