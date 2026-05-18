"""YAML-driven test scenarios for rcaptcha.

A *scenario* describes a sequence of browser actions plus assertions,
written in plain YAML. The ``rcaptcha test-run`` CLI command loads one
or more scenarios, executes them via Playwright, and emits a result
that can be rendered as a Rich table or a JUnit XML report.

Scenario shape::

    name: "Login flow"
    target: "https://staging.client.local/login"
    timeout_ms: 30000
    steps:
      - action: goto
        url: "{{ target }}"
      - action: detect_captcha
        expect_types: [math]
      - action: fill
        selector: "#email"
        value: "{{ env.TEST_EMAIL }}"
      - action: solve_captcha
        auto: true
      - action: click
        selector: "button[type=submit]"
      - action: assert_url
        contains: "/dashboard"

Templating: ``{{ target }}`` references the scenario's ``target`` value;
``{{ env.NAME }}`` reads from ``os.environ`` (returns empty if missing).
"""

from rcaptcha.scenario.engine import (
    ScenarioFile,
    ScenarioResult,
    ScenarioRunner,
    ScenarioStep,
    StepResult,
    load_scenario,
)

__all__ = [
    "ScenarioFile",
    "ScenarioResult",
    "ScenarioRunner",
    "ScenarioStep",
    "StepResult",
    "load_scenario",
]
