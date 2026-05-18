"""rcaptcha CLI.

Subcommands:

- ``rcaptcha init --client NAME``    — generate a sample config
- ``rcaptcha detect URL``            — detect captchas on a URL (read-only)
- ``rcaptcha solve URL --dry-run``   — detect + solve, optionally without submit
- ``rcaptcha validate PATH``         — validate a config file
- ``rcaptcha test-run SCENARIO...``  — run YAML scenarios end-to-end
- ``rcaptcha adapter ping``          — health check the configured adapter
- ``rcaptcha audit ...``             — inspect the JSONL audit log
- ``rcaptcha setup``                 — first-run download of Chromium + Tesseract
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from rcaptcha import bootstrap
from rcaptcha.adapters.base import AdapterError
from rcaptcha.adapters.factory import build_adapter
from rcaptcha.core.audit import parse_since, read_audit_log
from rcaptcha.core.browser import PlaywrightPage, StaticHtmlPage
from rcaptcha.core.config import (
    ClientConfig,
    load_config,
    render_sample_config,
)
from rcaptcha.core.errors import ConfigError, DomainNotAllowedError
from rcaptcha.core.types import CaptchaInfo, SolveResult
from rcaptcha.facade import RCaptcha
from rcaptcha.reporters.json_report import JsonReporter
from rcaptcha.reporters.junit import JUnitReporter
from rcaptcha.scenario.engine import (
    ScenarioFile,
    ScenarioResult,
    ScenarioRunner,
    load_scenario,
)

# Configure pytesseract / Playwright early so subcommands picked up
# the user-local install (see rcaptcha.bootstrap). No-op when nothing
# has been installed yet.
bootstrap.configure_runtime()

app = typer.Typer(
    name="rcaptcha",
    help="Captcha detector & test-mode bypass for authorized QA automation.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
err_console = Console(stderr=True, style="red")


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


@app.command()
def init(
    client: Annotated[str, typer.Option("--client", "-c", help="Client name slug")],
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Where to write the config file")
    ] = Path("rcaptcha.client.yml"),
    force: Annotated[bool, typer.Option(help="Overwrite output if it exists")] = False,
) -> None:
    """Generate a sample client config file."""
    if output.exists() and not force:
        err_console.print(f"Refusing to overwrite existing {output}. Use --force to override.")
        raise typer.Exit(code=2)

    output.write_text(render_sample_config(client), encoding="utf-8")
    console.print(
        Panel.fit(
            f"[green]Wrote sample config to[/green] [bold]{output}[/bold]\n"
            f"Edit [bold]allowed_domains[/bold] before running detect/solve.",
            title="rcaptcha init",
        )
    )


# ---------------------------------------------------------------------------
# setup
# ---------------------------------------------------------------------------


@app.command()
def setup(
    force: Annotated[
        bool,
        typer.Option(
            "--force", help="Re-download Chromium + Tesseract even if already installed"
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes", "-y", help="Skip the confirmation prompt (for unattended installs)"
        ),
    ] = False,
) -> None:
    """First-run download of Chromium + Tesseract OCR + Indonesian language data.

    Downloads run into a per-user folder (``%LOCALAPPDATA%\\rcaptcha`` on
    Windows). Subsequent rcaptcha runs auto-detect the install — no need
    to call this command again unless you upgrade rcaptcha or pass --force.
    """
    try:
        bootstrap.run_first_time_setup(console, force=force, assume_yes=yes)
    except bootstrap.BootstrapError as e:
        err_console.print(f"[red]setup failed:[/red] {e}")
        raise typer.Exit(code=1) from e


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------


@app.command()
def validate(
    path: Annotated[Path, typer.Argument(help="Path to client config")],
) -> None:
    """Validate a client config file."""
    try:
        cfg = load_config(path)
    except ConfigError as e:
        err_console.print(str(e))
        raise typer.Exit(code=1) from e

    table = Table(title=f"Config OK — {cfg.client}")
    table.add_column("Field", style="cyan")
    table.add_column("Value")
    table.add_row("mode", cfg.mode)
    table.add_row("allowed_domains", ", ".join(cfg.allowed_domains))
    table.add_row(
        "detectors enabled",
        ", ".join(
            name
            for name, t in (
                ("math", cfg.detectors.math),
                ("recaptcha_v2", cfg.detectors.recaptcha_v2),
                ("recaptcha_v3", cfg.detectors.recaptcha_v3),
                ("hcaptcha", cfg.detectors.hcaptcha),
                ("turnstile", cfg.detectors.turnstile),
                ("image_ocr", cfg.detectors.image_ocr),
                ("slider", cfg.detectors.slider),
            )
            if t.enabled
        ),
    )
    table.add_row("adapter", cfg.adapter.provider or "(none)")
    table.add_row("audit log", cfg.audit.log_file)
    console.print(table)


# ---------------------------------------------------------------------------
# detect
# ---------------------------------------------------------------------------


@app.command()
def detect(
    url: Annotated[str, typer.Argument(help="URL to inspect")],
    config_path: Annotated[
        Path,
        typer.Option("--config", "-C", help="Client config file"),
    ] = Path("rcaptcha.client.yml"),
    json_out: Annotated[bool, typer.Option("--json", help="Emit JSON instead of a table")] = False,
    headed: Annotated[bool, typer.Option(help="Run browser in headed mode")] = False,
    timeout: Annotated[int, typer.Option(help="Page load timeout (ms)")] = 30_000,
) -> None:
    """Detect captchas on a URL using a real browser."""
    cfg = _load_config_or_exit(config_path)
    try:
        cfg.assert_url_allowed(url)
    except DomainNotAllowedError as e:
        err_console.print(str(e))
        raise typer.Exit(code=3) from e

    detected = _detect_with_browser(cfg, url, headed=headed, timeout=timeout)

    if json_out:
        console.print_json(data=[i.to_dict() for i in detected])
        return

    if not detected:
        console.print(Panel.fit(f"No captcha detected on {url}", title="rcaptcha detect"))
        return

    table = Table(title=f"Detected captchas on {url}")
    table.add_column("Type", style="cyan")
    table.add_column("Selector")
    table.add_column("Confidence", justify="right")
    table.add_column("Metadata")
    for info in detected:
        table.add_row(
            info.type.value,
            info.selector,
            f"{info.confidence:.2f}",
            json.dumps(info.metadata, ensure_ascii=False),
        )
    console.print(table)


# ---------------------------------------------------------------------------
# solve
# ---------------------------------------------------------------------------


@app.command()
def solve(
    url: Annotated[str, typer.Argument(help="URL to solve captchas on")],
    config_path: Annotated[Path, typer.Option("--config", "-C", help="Client config file")] = Path(
        "rcaptcha.client.yml"
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Don't fill or submit the form")
    ] = False,
    headed: Annotated[bool, typer.Option(help="Run browser in headed mode")] = False,
    timeout: Annotated[int, typer.Option(help="Page load timeout (ms)")] = 30_000,
    json_out: Annotated[bool, typer.Option("--json", help="Emit JSON result")] = False,
) -> None:
    """Detect and solve captchas on a URL (does not submit forms)."""
    cfg = _load_config_or_exit(config_path)
    try:
        cfg.assert_url_allowed(url)
    except DomainNotAllowedError as e:
        err_console.print(str(e))
        raise typer.Exit(code=3) from e

    result = _solve_with_browser(cfg, url, dry_run=dry_run, headed=headed, timeout=timeout)

    if json_out:
        console.print_json(data=result.to_dict())
        return

    table = Table(title=f"Solve result — {url}")
    table.add_column("Type", style="cyan")
    table.add_column("Selector")
    table.add_column("Status")
    table.add_column("Value/Token")
    table.add_column("Reason")
    table.add_column("ms", justify="right")
    for s in [*result.solved, *result.failed]:
        table.add_row(
            s.info.type.value,
            s.info.selector,
            "[green]ok[/green]" if s.success else "[red]fail[/red]",
            (s.value or s.token or "")[:60],
            s.reason or "",
            str(s.duration_ms),
        )
    console.print(table)
    if not result.success and result.failed:
        raise typer.Exit(code=4)


# ---------------------------------------------------------------------------
# test-run
# ---------------------------------------------------------------------------


@app.command("test-run")
def test_run(
    scenarios: Annotated[
        list[Path],
        typer.Argument(
            help="One or more scenario YAML files",
            exists=True,
            dir_okay=False,
            readable=True,
        ),
    ],
    config_path: Annotated[Path, typer.Option("--config", "-C", help="Client config file")] = Path(
        "rcaptcha.client.yml"
    ),
    headed: Annotated[bool, typer.Option(help="Run browser in headed mode")] = False,
    junit: Annotated[
        Path | None,
        typer.Option("--junit", help="Write JUnit XML report to this path"),
    ] = None,
    json_out: Annotated[
        Path | None,
        typer.Option("--json", help="Write JSON report to this path"),
    ] = None,
) -> None:
    """Run one or more YAML scenarios end-to-end via Playwright."""
    cfg = _load_config_or_exit(config_path)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        err_console.print(
            "Playwright is not installed. Run: pip install playwright "
            "&& playwright install chromium"
        )
        raise typer.Exit(code=5) from e

    loaded: list[ScenarioFile] = []
    for path in scenarios:
        try:
            loaded.append(load_scenario(path))
        except ConfigError as e:
            err_console.print(str(e))
            raise typer.Exit(code=1) from e

    results: list[ScenarioResult] = []
    rc = RCaptcha(cfg)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        try:
            for scenario in loaded:
                # Allowlist guard up front.
                try:
                    cfg.assert_url_allowed(scenario.target)
                except DomainNotAllowedError as e:
                    err_console.print(f"[scenario {scenario.name}] {e}")
                    raise typer.Exit(code=3) from e

                page = browser.new_page()
                runner = ScenarioRunner(rc, page)
                try:
                    results.append(runner.run(scenario))
                finally:
                    page.close()
        finally:
            browser.close()

    # Render to terminal.
    table = Table(title="Scenario results")
    table.add_column("Scenario", style="cyan")
    table.add_column("Target")
    table.add_column("Status")
    table.add_column("Steps", justify="right")
    table.add_column("ms", justify="right")
    for r in results:
        steps_summary = f"{sum(1 for s in r.steps if s.success)}/{len(r.steps)}"
        table.add_row(
            r.name,
            r.target,
            "[green]ok[/green]" if r.success else "[red]fail[/red]",
            steps_summary,
            str(r.duration_ms),
        )
    console.print(table)

    # Per-scenario step trace for failures.
    for r in results:
        if r.success:
            continue
        console.print(f"\n[red]Scenario failed:[/red] {r.name}")
        for s in r.steps:
            status = "[green]ok[/green]" if s.success else "[red]fail[/red]"
            line = f"  {s.index:2d} {status} {s.action} ({s.duration_ms}ms)"
            if s.detail:
                line += f" — {s.detail}"
            if s.error:
                line += f" — [red]{s.error}[/red]"
            console.print(line)

    # Optional report files.
    if junit is not None:
        JUnitReporter().write(results, junit)
        console.print(f"[dim]wrote JUnit report to {junit}[/dim]")
    if json_out is not None:
        JsonReporter().write(results, json_out)
        console.print(f"[dim]wrote JSON report to {json_out}[/dim]")

    if any(not r.success for r in results):
        raise typer.Exit(code=4)


# ---------------------------------------------------------------------------
# adapter subcommand group
# ---------------------------------------------------------------------------

adapter_app = typer.Typer(
    name="adapter",
    help="Manage paid captcha-solver adapters (2Captcha, CapMonster).",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(adapter_app, name="adapter")


@adapter_app.command("ping")
def adapter_ping(
    config_path: Annotated[Path, typer.Option("--config", "-C", help="Client config file")] = Path(
        "rcaptcha.client.yml"
    ),
) -> None:
    """Check the configured adapter's connectivity and balance."""
    cfg = _load_config_or_exit(config_path)
    if cfg.adapter.provider is None:
        err_console.print(
            "No adapter configured. Set [bold]adapter.provider[/bold] in your config."
        )
        raise typer.Exit(code=2)

    try:
        adapter = build_adapter(cfg.adapter)
    except (ConfigError, AdapterError) as e:
        err_console.print(str(e))
        raise typer.Exit(code=1) from e

    if adapter is None:  # defensive
        err_console.print("adapter could not be built")
        raise typer.Exit(code=1)

    try:
        info = adapter.ping()
    except AdapterError as e:
        err_console.print(f"[red]{cfg.adapter.provider} ping failed:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        close = getattr(adapter, "close", None)
        if callable(close):
            close()

    table = Table(title=f"Adapter ping — {cfg.adapter.provider}")
    table.add_column("Field", style="cyan")
    table.add_column("Value")
    for k, v in info.items():
        table.add_row(k, str(v))
    console.print(table)


# ---------------------------------------------------------------------------
# audit subcommand group
# ---------------------------------------------------------------------------

audit_app = typer.Typer(
    name="audit",
    help="Inspect the JSONL audit log produced by rcaptcha.",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(audit_app, name="audit")


@audit_app.command("tail")
def audit_tail(
    log_file: Annotated[Path, typer.Option("--log", help="Path to the audit JSONL file")] = Path(
        "rcaptcha-audit.jsonl"
    ),
    since: Annotated[
        str | None,
        typer.Option(
            "--since",
            help="Filter records since N units ago (e.g. 1h, 30m, 2d) or ISO-8601",
        ),
    ] = None,
    client: Annotated[str | None, typer.Option("--client", help="Filter by client name")] = None,
    event: Annotated[
        str | None, typer.Option("--event", help="Filter by event type (detect|solve|...)")
    ] = None,
    limit: Annotated[int, typer.Option(help="Show at most N records")] = 50,
    json_out: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Show recent audit log entries with optional filters."""
    if not log_file.exists():
        err_console.print(f"audit log not found: {log_file}")
        raise typer.Exit(code=1)

    cutoff: datetime | None = None
    if since:
        try:
            cutoff = parse_since(since)
        except ValueError as e:
            err_console.print(str(e))
            raise typer.Exit(code=2) from e

    records = []
    for record in read_audit_log(log_file):
        if client and record.get("client") != client:
            continue
        if event and record.get("event") != event:
            continue
        if cutoff is not None:
            ts_raw = record.get("ts")
            if isinstance(ts_raw, str):
                try:
                    ts = datetime.fromisoformat(ts_raw)
                except ValueError:
                    continue
                if ts < cutoff:
                    continue
        records.append(record)

    records = records[-limit:]

    if json_out:
        console.print_json(data=records)
        return

    if not records:
        console.print(Panel.fit("No matching records.", title="rcaptcha audit"))
        return

    table = Table(title=f"audit ({len(records)} record(s))")
    table.add_column("ts", style="dim")
    table.add_column("client", style="cyan")
    table.add_column("event")
    table.add_column("type")
    table.add_column("url")
    table.add_column("status")
    for r in records:
        success = r.get("success")
        status = (
            "[green]ok[/green]"
            if success is True
            else "[red]fail[/red]"
            if success is False
            else ""
        )
        table.add_row(
            str(r.get("ts", ""))[:19],
            str(r.get("client", "")),
            str(r.get("event", "")),
            str(r.get("type", "")),
            str(r.get("url", ""))[:80],
            status,
        )
    console.print(table)


@audit_app.command("summary")
def audit_summary(
    log_file: Annotated[Path, typer.Option("--log", help="Path to the audit JSONL file")] = Path(
        "rcaptcha-audit.jsonl"
    ),
    since: Annotated[str | None, typer.Option("--since", help="Same syntax as audit tail")] = None,
) -> None:
    """Aggregate counts by event/type/client."""
    if not log_file.exists():
        err_console.print(f"audit log not found: {log_file}")
        raise typer.Exit(code=1)

    cutoff: datetime | None = None
    if since:
        try:
            cutoff = parse_since(since)
        except ValueError as e:
            err_console.print(str(e))
            raise typer.Exit(code=2) from e

    by_event: Counter[str] = Counter()
    by_type: Counter[str] = Counter()
    by_client: Counter[str] = Counter()
    successes = 0
    failures = 0

    for record in read_audit_log(log_file):
        if cutoff is not None:
            ts_raw = record.get("ts")
            if isinstance(ts_raw, str):
                try:
                    ts = datetime.fromisoformat(ts_raw)
                except ValueError:
                    continue
                if ts < cutoff:
                    continue
        by_event[str(record.get("event", "unknown"))] += 1
        if record.get("type"):
            by_type[str(record.get("type"))] += 1
        if record.get("client"):
            by_client[str(record.get("client"))] += 1
        if record.get("success") is True:
            successes += 1
        elif record.get("success") is False:
            failures += 1

    table = Table(title="audit summary")
    table.add_column("Group", style="cyan")
    table.add_column("Key")
    table.add_column("Count", justify="right")

    for event_name, count in by_event.most_common():
        table.add_row("event", event_name, str(count))
    for type_name, count in by_type.most_common():
        table.add_row("type", type_name, str(count))
    for client_name, count in by_client.most_common():
        table.add_row("client", client_name, str(count))
    table.add_row("solve", "success", str(successes))
    table.add_row("solve", "failure", str(failures))
    console.print(table)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _load_config_or_exit(path: Path) -> ClientConfig:
    try:
        return load_config(path)
    except ConfigError as e:
        err_console.print(str(e))
        err_console.print("Hint: run [bold]rcaptcha init --client NAME[/bold] first.")
        raise typer.Exit(code=1) from e


def _detect_with_browser(
    cfg: ClientConfig, url: str, *, headed: bool, timeout: int
) -> list[CaptchaInfo]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        err_console.print(
            "Playwright is not installed. Run: pip install playwright "
            "&& playwright install chromium"
        )
        raise typer.Exit(code=5) from e

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        try:
            page = browser.new_page()
            page.set_default_timeout(timeout)
            page.goto(url, wait_until="domcontentloaded")
            # Use a static snapshot for detection (no navigation, no flake).
            snapshot = StaticHtmlPage(page.content(), url=url)
            rc = RCaptcha(cfg)
            return rc.detect(snapshot)
        finally:
            browser.close()


def _solve_with_browser(
    cfg: ClientConfig, url: str, *, dry_run: bool, headed: bool, timeout: int
) -> SolveResult:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        err_console.print(
            "Playwright is not installed. Run: pip install playwright "
            "&& playwright install chromium"
        )
        raise typer.Exit(code=5) from e

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        try:
            page = browser.new_page()
            page.set_default_timeout(timeout)
            page.goto(url, wait_until="domcontentloaded")
            rc = RCaptcha(cfg)
            pw_page = PlaywrightPage(page)
            infos = rc.detect(pw_page)
            return rc.solve_all(pw_page, infos, dry_run=dry_run)
        finally:
            browser.close()


def main() -> None:  # pragma: no cover
    try:
        app()
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":  # pragma: no cover
    main()
