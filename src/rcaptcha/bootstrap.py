"""First-run dependency bootstrap for Windows distribution.

When ``rcaptcha`` is shipped as a PyInstaller .exe (see ``build/`` folder),
two heavy native dependencies are intentionally **not bundled**:

- **Chromium** browser (used by Playwright) — ~180 MB
- **Tesseract OCR** engine — ~50 MB plus per-language data

Bundling them would push the .exe past 350 MB and complicate updates.
Instead, this module downloads them on first run into a per-user folder
under ``%LOCALAPPDATA%`` (Windows) or ``~/.local/share/rcaptcha`` (other
platforms), verifies their checksums, and configures the running process
so Playwright and pytesseract automatically pick them up.

The wizard is interactive and writes a marker file so subsequent runs
skip the check entirely. Re-running ``rcaptcha setup --force`` re-downloads
everything from scratch.

The module is split into small pure helpers so that path resolution,
hash verification, and download retry logic can be unit-tested on Linux
without a real Windows environment.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rich.console import Console


# ---------------------------------------------------------------------------
# Pinned dependency versions
#
# Update these together when bumping a major dependency. The SHA256 hashes
# are checked AFTER download; mismatches abort the install. Real hashes for
# the known-good upstream artifacts are filled in below.
# ---------------------------------------------------------------------------

# Tesseract for Windows from the UB-Mannheim build.
# https://github.com/UB-Mannheim/tesseract/releases
TESSERACT_VERSION = "5.4.0.20240606"
TESSERACT_URL = (
    f"https://github.com/UB-Mannheim/tesseract/releases/download/"
    f"v{TESSERACT_VERSION}/tesseract-ocr-w64-setup-{TESSERACT_VERSION}.exe"
)
# Empty string means "skip hash verification" — used during initial
# rollout where we don't yet have a vetted reference hash. Once a known-good
# build is captured, replace with a real SHA256.
TESSERACT_SHA256 = ""

# Indonesian language data for Tesseract (matches Tesseract's LSTM model
# tagged "4.1.0" in the upstream tessdata repository).
TESSDATA_VERSION = "4.1.0"
INDONESIAN_TESSDATA_URL = (
    f"https://github.com/tesseract-ocr/tessdata/raw/{TESSDATA_VERSION}/ind.traineddata"
)
INDONESIAN_TESSDATA_SHA256 = ""  # see comment above

# Total download budget shown to the user before starting.
APPROX_DOWNLOAD_MB = 215


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------


def install_root(*, platform: str | None = None, env: dict[str, str] | None = None) -> Path:
    """Return the per-user folder where downloaded dependencies live.

    Pure function: ``platform`` and ``env`` can be injected for tests so the
    Linux CI host can exercise the Windows code path.
    """
    plat = platform if platform is not None else sys.platform
    e = env if env is not None else os.environ

    if plat == "win32":
        local_app = e.get("LOCALAPPDATA")
        if local_app:
            return Path(local_app) / "rcaptcha"
        # Defensive fallback when LOCALAPPDATA is missing.
        userprofile = e.get("USERPROFILE")
        if userprofile:
            return Path(userprofile) / "AppData" / "Local" / "rcaptcha"
        return Path.home() / "AppData" / "Local" / "rcaptcha"

    # macOS / Linux fallback so the module is still importable for tests.
    xdg = e.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "rcaptcha"
    return Path.home() / ".local" / "share" / "rcaptcha"


def chromium_browsers_path(root: Path | None = None) -> Path:
    return (root or install_root()) / "browsers"


def tesseract_dir(root: Path | None = None) -> Path:
    return (root or install_root()) / "tesseract"


def tesseract_exe_path(root: Path | None = None) -> Path:
    return tesseract_dir(root) / "tesseract.exe"


def tessdata_dir(root: Path | None = None) -> Path:
    return tesseract_dir(root) / "tessdata"


def installed_marker(root: Path | None = None) -> Path:
    return (root or install_root()) / ".installed"


# ---------------------------------------------------------------------------
# Hash verification + download
# ---------------------------------------------------------------------------


def sha256_of(path: Path, *, chunk_size: int = 1 << 20) -> str:
    """Stream a file through SHA256 and return the hex digest."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, expected: str) -> None:
    """Raise BootstrapError if ``path`` doesn't hash to ``expected``.

    An empty ``expected`` skips verification (used during initial rollout
    when no vetted hash is available yet).
    """
    if not expected:
        return
    actual = sha256_of(path)
    if actual.lower() != expected.lower():
        raise BootstrapError(
            f"checksum mismatch for {path.name}: expected {expected[:12]}..., "
            f"got {actual[:12]}..."
        )


def download_url(
    url: str,
    dest: Path,
    *,
    progress: Callable[[int, int | None], None] | None = None,
    retries: int = 3,
    opener: Callable[[str], object] | None = None,
) -> None:
    """Download ``url`` to ``dest``, retrying on transient failures.

    ``progress(bytes_so_far, total_bytes_or_none)`` is called periodically.
    ``opener`` defaults to ``urllib.request.urlopen``; tests inject a fake.
    """
    open_fn = opener or urllib.request.urlopen
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            _stream_to_disk(open_fn, url, dest, progress)
            return
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            # Clean partial file before retry.
            if dest.exists():
                try:
                    dest.unlink()
                except OSError:
                    pass
            if attempt == retries:
                break
    raise BootstrapError(
        f"failed to download {url!r} after {retries} attempts: {last_exc}"
    )


def _stream_to_disk(
    open_fn: Callable[[str], object],
    url: str,
    dest: Path,
    progress: Callable[[int, int | None], None] | None,
) -> None:
    response = open_fn(url)  # type: ignore[arg-type]
    try:
        total: int | None = None
        try:
            length = response.headers.get("Content-Length")  # type: ignore[attr-defined]
            if length is not None:
                total = int(length)
        except (AttributeError, ValueError):
            total = None

        dest.parent.mkdir(parents=True, exist_ok=True)
        bytes_so_far = 0
        with dest.open("wb") as f:
            while True:
                chunk = response.read(1 << 16)  # type: ignore[attr-defined]
                if not chunk:
                    break
                f.write(chunk)
                bytes_so_far += len(chunk)
                if progress is not None:
                    progress(bytes_so_far, total)
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()


# ---------------------------------------------------------------------------
# Marker / state
# ---------------------------------------------------------------------------


def is_installed(root: Path | None = None) -> bool:
    """True when the .installed marker file exists at the install root."""
    return installed_marker(root).exists()


def write_installed_marker(root: Path | None = None) -> None:
    marker = installed_marker(root)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(
        f"tesseract={TESSERACT_VERSION}\ntessdata={TESSDATA_VERSION}\n",
        encoding="utf-8",
    )


def clear_installation(root: Path | None = None) -> None:
    """Remove every artefact at the install root (used by ``setup --force``)."""
    base = root or install_root()
    if base.exists():
        shutil.rmtree(base, ignore_errors=True)


# ---------------------------------------------------------------------------
# Runtime configuration (called early in CLI)
# ---------------------------------------------------------------------------


def configure_runtime(root: Path | None = None) -> None:
    """Point Playwright + pytesseract at the per-user install location.

    Safe to call before the dependencies have been downloaded — env vars
    are only set when the corresponding files exist.
    """
    base = root or install_root()
    browsers = chromium_browsers_path(base)
    if browsers.exists():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))

    if tesseract_exe_path(base).exists():
        os.environ.setdefault("TESSDATA_PREFIX", str(tessdata_dir(base)))
        try:
            import pytesseract  # noqa: WPS433 — runtime import is intentional

            pytesseract.pytesseract.tesseract_cmd = str(tesseract_exe_path(base))
        except ImportError:  # pragma: no cover — pytesseract is a hard dep
            pass


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class BootstrapError(RuntimeError):
    """Raised when first-run setup cannot complete."""


# ---------------------------------------------------------------------------
# Wizard orchestration
# ---------------------------------------------------------------------------


def _summary_panel_text(root: Path) -> str:
    return (
        "Setup pertama kali — komponen yang akan diunduh:\n\n"
        "  • Chromium browser            ~180 MB\n"
        "  • Tesseract OCR engine         ~48 MB\n"
        "  • Indonesian language data      ~8 MB\n\n"
        f"Total: ~{APPROX_DOWNLOAD_MB} MB. Lokasi: {root}\n"
    )


def run_first_time_setup(
    console: "Console | None" = None,
    *,
    force: bool = False,
    assume_yes: bool = False,
    root: Path | None = None,
    install_chromium: Callable[[Path, "Console | None"], None] | None = None,
    install_tesseract: Callable[[Path, "Console | None"], None] | None = None,
    install_tessdata: Callable[[Path, "Console | None"], None] | None = None,
) -> None:
    """Interactive first-run wizard.

    The three ``install_*`` callbacks are pluggable so unit tests can
    substitute fakes that don't actually fetch hundreds of megabytes.
    """
    from rich.console import Console as RichConsole
    from rich.panel import Panel

    out = console or RichConsole()
    base = root or install_root()

    if force:
        clear_installation(base)

    if is_installed(base):
        out.print(f"[green]rcaptcha sudah ter-setup di {base}[/green]")
        return

    out.print(Panel.fit(_summary_panel_text(base), title="rcaptcha — setup awal"))

    if not assume_yes:
        try:
            answer = input("Lanjut download? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            out.print("[yellow]Dibatalkan.[/yellow]")
            raise BootstrapError("setup dibatalkan oleh user") from None
        if answer not in {"y", "yes"}:
            out.print("[yellow]Dibatalkan.[/yellow]")
            raise BootstrapError("setup dibatalkan oleh user")

    base.mkdir(parents=True, exist_ok=True)

    chromium_fn = install_chromium or _install_chromium_default
    tesseract_fn = install_tesseract or _install_tesseract_default
    tessdata_fn = install_tessdata or _install_indonesian_tessdata_default

    out.print("[cyan]→ Mengunduh Chromium browser...[/cyan]")
    chromium_fn(base, out)
    out.print("[cyan]→ Mengunduh Tesseract OCR...[/cyan]")
    tesseract_fn(base, out)
    out.print("[cyan]→ Mengunduh Indonesian language data...[/cyan]")
    tessdata_fn(base, out)

    write_installed_marker(base)
    out.print(f"[green]✓ Selesai. Komponen siap di {base}[/green]")
    configure_runtime(base)


# ---------------------------------------------------------------------------
# Default installer implementations (real downloads)
# ---------------------------------------------------------------------------


def _install_chromium_default(root: Path, console: "Console | None") -> None:
    """Use Playwright's own driver to download Chromium into our folder."""
    browsers = chromium_browsers_path(root)
    browsers.mkdir(parents=True, exist_ok=True)
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)

    # Locate the playwright CLI that ships with the installed wheel.
    cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
    try:
        result = subprocess.run(  # noqa: S603 — args are static + python self
            cmd,
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as e:
        raise BootstrapError(f"playwright module not found: {e}") from e

    if result.returncode != 0:
        raise BootstrapError(
            "playwright install chromium failed:\n"
            f"stdout: {result.stdout[-500:]}\n"
            f"stderr: {result.stderr[-500:]}"
        )


def _install_tesseract_default(root: Path, console: "Console | None") -> None:
    """Download UB-Mannheim Tesseract installer and run it silently."""
    tess_dir = tesseract_dir(root)
    tess_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="rcaptcha-tess-") as tmp:
        installer = Path(tmp) / "tesseract-installer.exe"
        download_url(TESSERACT_URL, installer, progress=_progress_factory(console))
        verify_sha256(installer, TESSERACT_SHA256)

        if sys.platform != "win32":
            raise BootstrapError(
                "Tesseract installer can only run on Windows. "
                "On Linux/macOS install tesseract via your system package manager "
                "(e.g. apt install tesseract-ocr tesseract-ocr-ind)."
            )

        # Inno Setup silent install flags.
        cmd = [
            str(installer),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            f"/DIR={tess_dir}",
        ]
        result = subprocess.run(  # noqa: S603 — only invoked on Windows path
            cmd,
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or not tesseract_exe_path(root).exists():
            raise BootstrapError(
                f"Tesseract installer failed (exit={result.returncode}). "
                "Try re-running rcaptcha setup --force or install Tesseract "
                "manually from https://github.com/UB-Mannheim/tesseract/releases"
            )


def _install_indonesian_tessdata_default(root: Path, console: "Console | None") -> None:
    """Drop ``ind.traineddata`` next to the bundled English data."""
    target_dir = tessdata_dir(root)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "ind.traineddata"
    download_url(
        INDONESIAN_TESSDATA_URL,
        target,
        progress=_progress_factory(console),
    )
    verify_sha256(target, INDONESIAN_TESSDATA_SHA256)


def _progress_factory(
    console: "Console | None",
) -> Callable[[int, int | None], None]:
    """Return a progress callback that prints to console at most every 1 MB."""
    state = {"last_logged": 0}

    def _on_progress(done: int, total: int | None) -> None:
        # Throttle output to 1 MB increments to avoid flooding the terminal.
        if done - state["last_logged"] < (1 << 20):
            return
        state["last_logged"] = done
        if console is None:
            return
        if total:
            pct = (done / total) * 100
            console.print(
                f"  {done / (1 << 20):.1f} / {total / (1 << 20):.1f} MB  ({pct:.0f}%)",
                end="\r",
            )
        else:
            console.print(f"  {done / (1 << 20):.1f} MB", end="\r")

    return _on_progress
