"""Tests for scenario loader, templating, and reporters.

Runner integration is exercised in tests/integration via Playwright.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rcaptcha.core.errors import ConfigError
from rcaptcha.reporters.json_report import JsonReporter
from rcaptcha.reporters.junit import JUnitReporter
from rcaptcha.scenario.engine import (
    ScenarioResult,
    StepResult,
    load_scenario,
    render_template,
)


def _write(tmp_path: Path, content: str, name: str = "scenario.yml") -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


# ---------- loader ----------


def test_load_scenario_minimal(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
name: "Login"
target: "https://example.local/login"
steps:
  - action: goto
    url: "{{ target }}"
  - action: assert_url
    contains: "/login"
""",
    )
    scenario = load_scenario(p)
    assert scenario.name == "Login"
    assert scenario.target == "https://example.local/login"
    assert len(scenario.steps) == 2
    assert scenario.steps[0].action == "goto"


def test_load_scenario_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_scenario(tmp_path / "nope.yml")


def test_load_scenario_bad_yaml(tmp_path: Path) -> None:
    p = _write(tmp_path, "name: x\n  bad : : indent")
    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_scenario(p)


def test_load_scenario_missing_required(tmp_path: Path) -> None:
    p = _write(tmp_path, "name: x\n")  # no target
    with pytest.raises(ConfigError):
        load_scenario(p)


# ---------- templating ----------


def test_render_template_substitutes_simple() -> None:
    out = render_template("hello {{ target }}", {"target": "world"})
    assert out == "hello world"


def test_render_template_handles_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MY_USER", "alice")
    out = render_template("user={{ env.MY_USER }}", {})
    assert out == "user=alice"


def test_render_template_missing_var_returns_empty() -> None:
    assert render_template("x={{ nope }}", {}) == "x="


# ---------- reporters ----------


def _sample_results() -> list[ScenarioResult]:
    return [
        ScenarioResult(
            name="ok-scenario",
            target="https://example.local/login",
            success=True,
            duration_ms=120,
            steps=[
                StepResult(0, "goto", True, 50, detail="navigated"),
                StepResult(1, "assert_url", True, 70, detail="url ok"),
            ],
        ),
        ScenarioResult(
            name="fail-scenario",
            target="https://example.local/dashboard",
            success=False,
            duration_ms=200,
            steps=[
                StepResult(0, "goto", True, 80),
                StepResult(1, "click", False, 120, error="ElementNotFound: #x"),
            ],
        ),
    ]


def test_junit_reporter_renders_valid_xml() -> None:
    xml = JUnitReporter().render(_sample_results())
    assert xml.startswith("<?xml")
    assert 'tests="2"' in xml
    assert 'failures="1"' in xml
    assert "ok-scenario" in xml
    assert "fail-scenario" in xml
    assert "ElementNotFound" in xml


def test_junit_reporter_writes_file(tmp_path: Path) -> None:
    out = tmp_path / "report.xml"
    JUnitReporter().write(_sample_results(), out)
    assert out.exists()
    assert "<testsuites" in out.read_text()


def test_json_reporter_round_trips(tmp_path: Path) -> None:
    import json

    out = tmp_path / "report.json"
    JsonReporter().write(_sample_results(), out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data["scenarios"]) == 2
    assert data["scenarios"][0]["success"] is True
    assert data["scenarios"][1]["steps"][1]["error"].startswith("ElementNotFound")
