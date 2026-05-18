"""Tests for the audit log reader and audit/adapter CLI subcommands."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from rcaptcha.adapters.factory import build_adapter
from rcaptcha.cli import app
from rcaptcha.core.audit import parse_since, read_audit_log
from rcaptcha.core.config import AdapterConfig

runner = CliRunner()


# =========================================================================
# audit log reader / parse_since
# =========================================================================


def test_parse_since_relative_units() -> None:
    now = datetime.now(UTC)
    parsed = parse_since("2h")
    delta = now - parsed
    assert timedelta(hours=1, minutes=59) < delta < timedelta(hours=2, minutes=1)


def test_parse_since_iso() -> None:
    iso = "2026-01-01T00:00:00+00:00"
    assert parse_since(iso) == datetime.fromisoformat(iso)


def test_parse_since_invalid() -> None:
    with pytest.raises(ValueError):
        parse_since("forever")


def test_read_audit_log_skips_garbage(tmp_path: Path) -> None:
    p = tmp_path / "a.jsonl"
    p.write_text(
        '{"ts":"x","event":"detect"}\nnot-json\n\n{"event":"solve"}\n',
        encoding="utf-8",
    )
    records = list(read_audit_log(p))
    assert len(records) == 2
    assert records[0]["event"] == "detect"
    assert records[1]["event"] == "solve"


def test_read_audit_log_missing_file_returns_empty(tmp_path: Path) -> None:
    assert list(read_audit_log(tmp_path / "missing.jsonl")) == []


# =========================================================================
# audit CLI
# =========================================================================


def _make_log(tmp_path: Path) -> Path:
    p = tmp_path / "audit.jsonl"
    now = datetime.now(UTC)
    rows = [
        {
            "ts": (now - timedelta(days=2)).isoformat(),
            "client": "old",
            "event": "detect",
            "type": "math",
            "url": "x",
            "success": True,
        },
        {
            "ts": (now - timedelta(minutes=10)).isoformat(),
            "client": "current",
            "event": "detect",
            "type": "math",
            "url": "x",
        },
        {
            "ts": (now - timedelta(minutes=5)).isoformat(),
            "client": "current",
            "event": "solve",
            "type": "math",
            "url": "x",
            "success": True,
        },
        {
            "ts": (now - timedelta(minutes=2)).isoformat(),
            "client": "current",
            "event": "solve",
            "type": "recaptcha_v2",
            "url": "y",
            "success": False,
        },
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return p


def test_audit_tail_filters_by_event(tmp_path: Path) -> None:
    log = _make_log(tmp_path)
    result = runner.invoke(app, ["audit", "tail", "--log", str(log), "--event", "solve"])
    assert result.exit_code == 0, result.output
    assert "detect" not in result.output  # event column shouldn't show 'detect'
    # We expect 2 'solve' rows.
    assert result.output.count("solve") >= 2


def test_audit_tail_filters_by_client(tmp_path: Path) -> None:
    log = _make_log(tmp_path)
    result = runner.invoke(app, ["audit", "tail", "--log", str(log), "--client", "current"])
    assert result.exit_code == 0
    assert "current" in result.output
    assert "old" not in result.output


def test_audit_tail_filters_by_since(tmp_path: Path) -> None:
    log = _make_log(tmp_path)
    result = runner.invoke(app, ["audit", "tail", "--log", str(log), "--since", "1h"])
    assert result.exit_code == 0
    assert "old" not in result.output


def test_audit_tail_json_output(tmp_path: Path) -> None:
    log = _make_log(tmp_path)
    result = runner.invoke(app, ["audit", "tail", "--log", str(log), "--json"])
    assert result.exit_code == 0
    # The Rich JSON output should still parse cleanly.
    data = json.loads(result.output)
    assert isinstance(data, list)
    assert len(data) >= 1


def test_audit_summary(tmp_path: Path) -> None:
    log = _make_log(tmp_path)
    result = runner.invoke(app, ["audit", "summary", "--log", str(log)])
    assert result.exit_code == 0, result.output
    assert "detect" in result.output
    assert "solve" in result.output


def test_audit_tail_missing_file(tmp_path: Path) -> None:
    result = runner.invoke(app, ["audit", "tail", "--log", str(tmp_path / "nope.jsonl")])
    assert result.exit_code == 1


# =========================================================================
# adapter ping CLI
# =========================================================================


def _write_adapter_config(tmp_path: Path, *, provider: str, env: str) -> Path:
    p = tmp_path / "rcaptcha.client.yml"
    p.write_text(
        f"""
client: t
mode: adapter
allowed_domains: ["example.local"]
adapter:
  provider: {provider}
  api_key_env: {env}
""",
        encoding="utf-8",
    )
    return p


def test_cli_adapter_ping_uses_factory_then_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Inject a fake adapter into the factory and check the CLI prints balance."""
    cfg_path = _write_adapter_config(tmp_path, provider="2captcha", env="MY_KEY")
    monkeypatch.setenv("MY_KEY", "secret")

    # Patch httpx so the real adapter doesn't actually hit 2captcha.com.
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="9.99"))

    real_build = build_adapter

    def patched_build(config: AdapterConfig):
        from rcaptcha.adapters.twocaptcha import TwoCaptchaAdapter

        if config.provider == "2captcha":
            return TwoCaptchaAdapter(
                "secret",
                client=httpx.Client(transport=transport),
                poll_interval=0.0,
            )
        return real_build(config)

    monkeypatch.setattr("rcaptcha.cli.build_adapter", patched_build)

    result = runner.invoke(app, ["adapter", "ping", "--config", str(cfg_path)])
    assert result.exit_code == 0, result.output
    assert "2captcha" in result.output
    assert "9.99" in result.output


def test_cli_adapter_ping_no_provider_configured(tmp_path: Path) -> None:
    cfg_path = tmp_path / "rcaptcha.client.yml"
    cfg_path.write_text(
        "client: t\nallowed_domains: ['example.local']\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["adapter", "ping", "--config", str(cfg_path)])
    assert result.exit_code == 2
