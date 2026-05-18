"""JUnit XML reporter for scenario results.

Compatible with the schema commonly understood by CI systems (GitLab,
Jenkins, GitHub Actions). Each scenario maps to a ``<testcase>`` and
each scenario step is rendered into the testcase's body for diagnostics.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET  # noqa: S405 — local writes only

from rcaptcha.scenario.engine import ScenarioResult


class JUnitReporter:
    """Render a list of ``ScenarioResult``s into JUnit XML."""

    def __init__(self, *, suite_name: str = "rcaptcha") -> None:
        self.suite_name = suite_name

    def render(self, results: list[ScenarioResult]) -> str:
        tests = len(results)
        failures = sum(1 for r in results if not r.success)
        total_time = sum(r.duration_ms for r in results) / 1000.0

        suites = ET.Element(
            "testsuites",
            attrib={
                "name": self.suite_name,
                "tests": str(tests),
                "failures": str(failures),
                "time": f"{total_time:.3f}",
            },
        )
        suite = ET.SubElement(
            suites,
            "testsuite",
            attrib={
                "name": self.suite_name,
                "tests": str(tests),
                "failures": str(failures),
                "time": f"{total_time:.3f}",
            },
        )

        for r in results:
            case = ET.SubElement(
                suite,
                "testcase",
                attrib={
                    "name": r.name,
                    "classname": _classname_from_target(r.target),
                    "time": f"{r.duration_ms / 1000.0:.3f}",
                },
            )
            log = "\n".join(
                f"[{s.index}] {s.action}: "
                + (
                    f"OK ({s.duration_ms}ms){' — ' + s.detail if s.detail else ''}"
                    if s.success
                    else f"FAIL ({s.duration_ms}ms) — {s.error}"
                )
                for s in r.steps
            )
            if not r.success:
                failing = next((s for s in r.steps if not s.success), None)
                msg = failing.error if failing else "scenario failed"
                fail = ET.SubElement(
                    case,
                    "failure",
                    attrib={"message": msg or "scenario failed"},
                )
                fail.text = log
            else:
                system_out = ET.SubElement(case, "system-out")
                system_out.text = log

        ET.indent(suites, space="  ")
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suites, encoding="unicode")

    def write(self, results: list[ScenarioResult], path: str | Path) -> None:
        Path(path).write_text(self.render(results), encoding="utf-8")


def _classname_from_target(target: str) -> str:
    """Derive a stable classname from a URL for test reporting."""
    # Strip scheme then sanitize.
    cleaned = target.split("://", 1)[-1]
    return cleaned.replace("/", ".").replace(":", "_") or "rcaptcha"
