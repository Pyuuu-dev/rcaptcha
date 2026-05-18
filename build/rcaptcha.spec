# PyInstaller spec for the rcaptcha Windows build.
#
# Run this from the project root on a Windows machine that has Python
# 3.11+ and the [windows] extras installed:
#
#     pip install -e ".[dev,windows]"
#     pyinstaller build/rcaptcha.spec --clean --noconfirm
#
# Output: dist/rcaptcha/rcaptcha.exe + dist/rcaptcha/_internal/...
#
# The build does NOT bundle Chromium or Tesseract — those are downloaded
# on first run by ``rcaptcha.bootstrap``. See docs/panduan-windows.md.

# ruff: noqa
# type: ignore
from __future__ import annotations

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None


# ---------------------------------------------------------------------------
# Collect every binary, data file, and hidden import from packages whose
# import paths PyInstaller cannot fully discover by itself.
# ---------------------------------------------------------------------------

datas: list = []
binaries: list = []
hiddenimports: list = []

for pkg in (
    "cv2",
    "numpy",
    "PIL",
    "lxml",
    "pydantic",
    "pydantic_core",
    "playwright",
    "structlog",
    "rich",
    "typer",
    "click",
    "yaml",
    "httpx",
    "httpcore",
    "h11",
    "anyio",
    "pytesseract",
):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:  # noqa: BLE001 — best-effort hook collection
        # Older PyInstaller versions sometimes raise for optional deps;
        # fall back to whatever it can find by analysis.
        pass

# Make sure every rcaptcha submodule ends up in the bundle even if it
# isn't directly imported from cli.py at module load time. Typer
# discovers commands via inspection, but adapters/scenario engines etc.
# are imported lazily and need explicit hidden imports.
hiddenimports += collect_submodules("rcaptcha")


# ---------------------------------------------------------------------------
# Analyze the entry point.
# ---------------------------------------------------------------------------

a = Analysis(
    [str(Path("src") / "rcaptcha" / "cli.py")],
    pathex=[str(Path("src").resolve())],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Test infrastructure — large and unused at runtime.
        "pytest",
        "_pytest",
        "hypothesis",
        "mypy",
        "ruff",
        # Tk is sometimes pulled by Pillow/numpy hooks but we never need a GUI.
        "tkinter",
    ],
    cipher=block_cipher,
    noarchive=False,
)


pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)


exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="rcaptcha",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version="build/version_info.txt",
)


coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="rcaptcha",
)
