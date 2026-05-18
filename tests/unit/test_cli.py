"""Tests for the Typer CLI."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from rcaptcha.cli import app

runner = CliRunner()


def test_init_writes_sample_config(tmp_path: Path) -> None:
    out = tmp_path / "rcaptcha.client.yml"
    result = runner.invoke(app, ["init", "--client", "acme", "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    assert 'client: "acme"' in content
    assert "allowed_domains" in content


def test_init_refuses_to_overwrite(tmp_path: Path) -> None:
    out = tmp_path / "exists.yml"
    out.write_text("client: existing\nallowed_domains: ['x']\n")
    result = runner.invoke(app, ["init", "--client", "acme", "--output", str(out)])
    assert result.exit_code == 2
    combined = result.output + (result.stderr if hasattr(result, "stderr") else "")
    assert "Refusing to overwrite" in combined


def test_validate_ok(tmp_path: Path) -> None:
    cfg = tmp_path / "c.yml"
    cfg.write_text(
        "client: testc\nallowed_domains: ['example.local']\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["validate", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "testc" in result.output


def test_validate_bad(tmp_path: Path) -> None:
    cfg = tmp_path / "bad.yml"
    cfg.write_text("client: testc\nallowed_domains: []\n", encoding="utf-8")
    result = runner.invoke(app, ["validate", str(cfg)])
    assert result.exit_code != 0


def test_help_runs() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "rcaptcha" in result.output.lower()


# ---------------------------------------------------------------------------
# setup subcommand
# ---------------------------------------------------------------------------


def test_setup_help_lists_flags() -> None:
    result = runner.invoke(app, ["setup", "--help"])
    assert result.exit_code == 0
    assert "--force" in result.output
    assert "--yes" in result.output


def test_setup_invokes_bootstrap_wizard(monkeypatch) -> None:
    captured = {"called_with": None}

    def fake_wizard(console, *, force, assume_yes):
        captured["called_with"] = {"force": force, "assume_yes": assume_yes}

    monkeypatch.setattr("rcaptcha.cli.bootstrap.run_first_time_setup", fake_wizard)
    result = runner.invoke(app, ["setup", "--yes"])
    assert result.exit_code == 0
    assert captured["called_with"] == {"force": False, "assume_yes": True}


def test_setup_force_flag_propagates(monkeypatch) -> None:
    captured = {"called_with": None}

    def fake_wizard(console, *, force, assume_yes):
        captured["called_with"] = {"force": force, "assume_yes": assume_yes}

    monkeypatch.setattr("rcaptcha.cli.bootstrap.run_first_time_setup", fake_wizard)
    result = runner.invoke(app, ["setup", "--force", "--yes"])
    assert result.exit_code == 0
    assert captured["called_with"] == {"force": True, "assume_yes": True}


def test_setup_reports_bootstrap_error(monkeypatch) -> None:
    from rcaptcha.bootstrap import BootstrapError

    def fake_wizard(console, *, force, assume_yes):
        raise BootstrapError("download failed")

    monkeypatch.setattr("rcaptcha.cli.bootstrap.run_first_time_setup", fake_wizard)
    result = runner.invoke(app, ["setup", "--yes"])
    assert result.exit_code == 1
