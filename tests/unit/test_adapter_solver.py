"""Tests for the adapter factory and adapter-backed solver."""

from __future__ import annotations

import pytest

from rcaptcha.adapters.base import (
    AdapterAuthError,
    AdapterError,
    AdapterRequest,
    AdapterResponse,
    BaseAdapter,
)
from rcaptcha.adapters.factory import build_adapter
from rcaptcha.core.config import AdapterConfig, ClientConfig
from rcaptcha.core.errors import ConfigError
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.solvers.adapter_solver import AdapterSolver

# =========================================================================
# factory
# =========================================================================


def test_build_adapter_returns_none_when_no_provider() -> None:
    assert build_adapter(AdapterConfig(provider=None)) is None


def test_build_adapter_requires_api_key_env() -> None:
    with pytest.raises(ConfigError, match="api_key_env"):
        build_adapter(AdapterConfig(provider="2captcha", api_key_env=None))


def test_build_adapter_rejects_missing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MY_2CAPTCHA_KEY", raising=False)
    with pytest.raises(AdapterAuthError):
        build_adapter(AdapterConfig(provider="2captcha", api_key_env="MY_2CAPTCHA_KEY"))


def test_build_adapter_returns_2captcha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MY_2CAPTCHA_KEY", "secret")
    adapter = build_adapter(AdapterConfig(provider="2captcha", api_key_env="MY_2CAPTCHA_KEY"))
    assert adapter is not None
    assert adapter.name == "2captcha"
    adapter.close()  # type: ignore[attr-defined]


def test_build_adapter_returns_capmonster(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CM_KEY", "secret")
    adapter = build_adapter(AdapterConfig(provider="capmonster", api_key_env="CM_KEY"))
    assert adapter is not None
    assert adapter.name == "capmonster"
    adapter.close()  # type: ignore[attr-defined]


# =========================================================================
# AdapterSolver
# =========================================================================


class _FakeAdapter(BaseAdapter):
    name = "fake"

    def __init__(self, *, raises: AdapterError | None = None) -> None:
        self.requests: list[AdapterRequest] = []
        self._raises = raises

    def solve(self, request: AdapterRequest) -> AdapterResponse:
        self.requests.append(request)
        if self._raises is not None:
            raise self._raises
        return AdapterResponse(token="REAL-TOKEN", provider=self.name)

    def ping(self) -> dict:
        return {"provider": self.name}


class _FakePage:
    """Mimics rcaptcha.core.browser.PlaywrightPage for tests."""

    def __init__(self) -> None:
        self.evaluated: list[tuple[str, dict]] = []

    def url(self) -> str:
        return "https://example.local/login"

    def evaluate(self, script: str, arg: dict) -> dict:
        self.evaluated.append((script, arg))
        return {"strategy": "updated"}


def _ctx(adapter_should_be_used: bool, dry_run: bool = False):
    from rcaptcha.solvers.base import SolveContext

    cfg = ClientConfig(client="t", allowed_domains=["example.local"])
    return SolveContext(page=_FakePage(), config=cfg, dry_run=dry_run)  # type: ignore[arg-type]


def test_adapter_solver_dry_run_returns_token_placeholder() -> None:
    adapter = _FakeAdapter()
    solver = AdapterSolver(CaptchaType.RECAPTCHA_V2, adapter)
    info = CaptchaInfo(
        type=CaptchaType.RECAPTCHA_V2,
        selector="div.g-recaptcha",
        metadata={"sitekey": "key"},
    )
    result = solver.solve(info, _ctx(False, dry_run=True))
    assert result.success
    assert result.token == "<dry-run>"
    assert adapter.requests == []  # no real call in dry-run


def test_adapter_solver_calls_adapter_and_injects_token() -> None:
    adapter = _FakeAdapter()
    solver = AdapterSolver(CaptchaType.HCAPTCHA, adapter)
    info = CaptchaInfo(
        type=CaptchaType.HCAPTCHA,
        selector=".h-captcha",
        metadata={"sitekey": "HCAP"},
    )
    ctx = _ctx(True)
    result = solver.solve(info, ctx)
    assert result.success
    assert result.token == "REAL-TOKEN"
    assert adapter.requests[0].type is CaptchaType.HCAPTCHA
    assert adapter.requests[0].sitekey == "HCAP"
    assert ctx.page.evaluated  # type: ignore[attr-defined]


def test_adapter_solver_missing_sitekey() -> None:
    adapter = _FakeAdapter()
    solver = AdapterSolver(CaptchaType.RECAPTCHA_V2, adapter)
    info = CaptchaInfo(
        type=CaptchaType.RECAPTCHA_V2,
        selector="div.g-recaptcha",
        metadata={},
    )
    result = solver.solve(info, _ctx(True))
    assert not result.success
    assert "sitekey" in (result.reason or "")


def test_adapter_solver_propagates_adapter_error() -> None:
    adapter = _FakeAdapter(raises=AdapterError("bad key"))
    solver = AdapterSolver(CaptchaType.TURNSTILE, adapter)
    info = CaptchaInfo(
        type=CaptchaType.TURNSTILE,
        selector=".cf-turnstile",
        metadata={"sitekey": "ts"},
    )
    result = solver.solve(info, _ctx(True))
    assert not result.success
    assert "bad key" in (result.reason or "")


def test_facade_installs_adapter_solvers_in_adapter_mode() -> None:
    from rcaptcha.facade import RCaptcha

    cfg = ClientConfig(
        client="t",
        mode="adapter",
        allowed_domains=["example.local"],
        adapter=AdapterConfig(provider="2captcha", api_key_env="X"),
    )
    adapter = _FakeAdapter()
    rc = RCaptcha(cfg, adapter=adapter)
    # The vendor solvers in the registry should now be AdapterSolvers
    # (not test-key injectors).
    for vendor in (
        CaptchaType.RECAPTCHA_V2,
        CaptchaType.RECAPTCHA_V3,
        CaptchaType.HCAPTCHA,
        CaptchaType.TURNSTILE,
    ):
        solver = rc.registry.get(vendor)
        assert isinstance(solver, AdapterSolver), f"{vendor.value} not adapter-backed"
