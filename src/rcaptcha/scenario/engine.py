"""Scenario file loader, model, and runner."""

from __future__ import annotations

import contextlib
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rcaptcha.core.errors import ConfigError
from rcaptcha.core.types import CaptchaType


class ScenarioStep(BaseModel):
    """A single step in a scenario.

    Steps are validated as a permissive ``BaseModel`` so unknown action
    types fail at runtime in the runner with a helpful error rather than
    being silently dropped at parse time.
    """

    model_config = ConfigDict(extra="allow")

    action: str


class ScenarioFile(BaseModel):
    name: str
    target: str
    timeout_ms: int = 30_000
    steps: list[ScenarioStep] = Field(default_factory=list)


@dataclass
class StepResult:
    index: int
    action: str
    success: bool
    duration_ms: int
    detail: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "action": self.action,
            "success": self.success,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
            "error": self.error,
        }


@dataclass
class ScenarioResult:
    name: str
    target: str
    success: bool
    duration_ms: int
    steps: list[StepResult] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "target": self.target,
            "success": self.success,
            "duration_ms": self.duration_ms,
            "started_at": self.started_at.isoformat(),
            "steps": [s.to_dict() for s in self.steps],
        }


def load_scenario(path: str | Path) -> ScenarioFile:
    """Load and validate a scenario YAML file."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Scenario file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError(f"Scenario root must be a mapping in {p}")
    try:
        return ScenarioFile.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(f"Invalid scenario in {p}:\n{e}") from e


# ---------------------------------------------------------------------------
# Templating
# ---------------------------------------------------------------------------

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z_][\w\.]*)\s*\}\}")


def render_template(value: str, ctx: dict[str, Any]) -> str:
    """Substitute ``{{ var }}`` and ``{{ env.NAME }}`` references."""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key.startswith("env."):
            return os.environ.get(key[4:], "")
        # walk dotted keys against ctx
        parts = key.split(".")
        node: Any = ctx
        for part in parts:
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return ""
        return str(node)

    return _TEMPLATE_RE.sub(_replace, value)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


class ScenarioRunner:
    """Execute a scenario against a Playwright Page using an RCaptcha facade."""

    def __init__(self, rcaptcha, page) -> None:  # type: ignore[no-untyped-def]
        self.rcaptcha = rcaptcha
        self.page = page

    def run(self, scenario: ScenarioFile) -> ScenarioResult:
        started = time.monotonic()
        ctx = {"target": scenario.target}
        steps: list[StepResult] = []
        ok = True
        # Cache of detected captchas across steps.
        last_detection: list = []

        # Best-effort timeout config; some Page implementations may not support it.
        with contextlib.suppress(Exception):
            self.page.set_default_timeout(scenario.timeout_ms)

        for i, step in enumerate(scenario.steps):
            step_start = time.monotonic()
            try:
                detail, last_detection = self._run_step(step, ctx, last_detection)
                step_result = StepResult(
                    index=i,
                    action=step.action,
                    success=True,
                    duration_ms=_elapsed_ms(step_start),
                    detail=detail,
                )
            except Exception as e:  # noqa: BLE001
                step_result = StepResult(
                    index=i,
                    action=step.action,
                    success=False,
                    duration_ms=_elapsed_ms(step_start),
                    error=f"{type(e).__name__}: {e}",
                )
                ok = False
            steps.append(step_result)
            if not step_result.success:
                break

        return ScenarioResult(
            name=scenario.name,
            target=scenario.target,
            success=ok,
            duration_ms=_elapsed_ms(started),
            steps=steps,
        )

    # ---- step dispatch ----

    def _run_step(
        self,
        step: ScenarioStep,
        ctx: dict[str, Any],
        last_detection: list,
    ) -> tuple[str | None, list]:
        action = step.action
        data = step.model_dump()

        def s(key: str, default: str = "") -> str:
            value = data.get(key, default)
            if value is None:
                return ""
            return render_template(str(value), ctx)

        if action == "goto":
            url = s("url") or ctx.get("target", "")
            wait_until = s("wait_until", "domcontentloaded") or "domcontentloaded"
            self.page.goto(url, wait_until=wait_until)
            return f"navigated to {url}", last_detection

        if action == "fill":
            self.page.fill(s("selector"), s("value"))
            return None, last_detection

        if action == "click":
            self.page.click(s("selector"))
            return None, last_detection

        if action == "wait_for_selector":
            timeout = data.get("timeout_ms")
            self.page.wait_for_selector(
                s("selector"),
                timeout=int(timeout) if timeout is not None else None,
            )
            return None, last_detection

        if action == "wait_ms":
            ms = int(data.get("ms", 0))
            self.page.wait_for_timeout(ms)
            return f"waited {ms}ms", last_detection

        if action == "detect_captcha":
            from rcaptcha.core.browser import PlaywrightPage

            pw_page = PlaywrightPage(self.page)
            detected = self.rcaptcha.detect(pw_page)
            expect_types = data.get("expect_types") or []
            if expect_types:
                got = {info.type.value for info in detected}
                expected = {t if isinstance(t, str) else CaptchaType(t).value for t in expect_types}
                missing = expected - got
                if missing:
                    raise AssertionError(
                        f"expected captcha types {sorted(expected)} but detected {sorted(got)}"
                    )
            return f"detected {len(detected)} captcha(s)", detected

        if action == "solve_captcha":
            from rcaptcha.core.browser import PlaywrightPage

            pw_page = PlaywrightPage(self.page)
            infos = last_detection or self.rcaptcha.detect(pw_page)
            dry_run = bool(data.get("dry_run", False))
            result = self.rcaptcha.solve_all(pw_page, infos, dry_run=dry_run)
            if not result.success and result.failed:
                reasons = "; ".join(f.reason or "unknown" for f in result.failed)
                raise AssertionError(f"captcha solve failed: {reasons}")
            return f"solved {len(result.solved)} captcha(s)", []

        if action == "assert_url":
            current = self.page.url
            contains = data.get("contains")
            equals = data.get("equals")
            if contains and contains not in current:
                raise AssertionError(f"URL {current!r} does not contain {contains!r}")
            if equals and current != equals:
                raise AssertionError(f"URL {current!r} != {equals!r}")
            return f"url={current}", last_detection

        if action == "assert_selector":
            self.page.wait_for_selector(s("selector"), state="attached")
            return None, last_detection

        if action == "screenshot":
            target_path = s("path", "screenshot.png") or "screenshot.png"
            self.page.screenshot(path=target_path)
            return f"saved {target_path}", last_detection

        raise ValueError(f"unknown scenario action: {action!r}")


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
