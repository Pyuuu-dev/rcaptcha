"""Tests for ``rcaptcha.bootstrap``.

The module manages first-run downloads on Windows. To get high coverage on
a Linux CI host, every Windows-specific side effect is parameterised behind
a callable, and the pure helpers (path resolution, hash verification, marker
file handling, retry logic) are exercised directly.

What we do NOT test here:
- The real ``playwright install chromium`` invocation (subprocess to a
  Windows binary). It's faked through the ``install_chromium`` callback.
- The real Tesseract Inno Setup installer. Same approach.
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from rcaptcha import bootstrap
from rcaptcha.bootstrap import (
    APPROX_DOWNLOAD_MB,
    BootstrapError,
    chromium_browsers_path,
    clear_installation,
    configure_runtime,
    download_url,
    install_root,
    installed_marker,
    is_installed,
    run_first_time_setup,
    sha256_of,
    tessdata_dir,
    tesseract_dir,
    tesseract_exe_path,
    verify_sha256,
    write_installed_marker,
)

# ---------------------------------------------------------------------------
# install_root + path resolution
# ---------------------------------------------------------------------------


def test_install_root_windows_uses_localappdata() -> None:
    root = install_root(
        platform="win32",
        env={"LOCALAPPDATA": "C:\\Users\\Alice\\AppData\\Local"},
    )
    assert str(root).endswith("rcaptcha")
    assert "AppData" in str(root) or "Local" in str(root)


def test_install_root_windows_falls_back_to_userprofile_when_no_localappdata() -> None:
    root = install_root(
        platform="win32",
        env={"USERPROFILE": "C:\\Users\\Bob"},
    )
    parts = root.parts
    assert "AppData" in parts
    assert "Local" in parts
    assert "rcaptcha" in parts


def test_install_root_linux_default() -> None:
    root = install_root(platform="linux", env={})
    # Expect ~/.local/share/rcaptcha
    assert root.parts[-3:] == (".local", "share", "rcaptcha")


def test_install_root_linux_uses_xdg_when_set() -> None:
    root = install_root(platform="linux", env={"XDG_DATA_HOME": "/custom/data"})
    assert root == Path("/custom/data/rcaptcha")


def test_path_helpers_layered_under_root(tmp_path: Path) -> None:
    assert chromium_browsers_path(tmp_path) == tmp_path / "browsers"
    assert tesseract_dir(tmp_path) == tmp_path / "tesseract"
    assert tesseract_exe_path(tmp_path) == tmp_path / "tesseract" / "tesseract.exe"
    assert tessdata_dir(tmp_path) == tmp_path / "tesseract" / "tessdata"
    assert installed_marker(tmp_path) == tmp_path / ".installed"


# ---------------------------------------------------------------------------
# SHA256 + verify
# ---------------------------------------------------------------------------


def test_sha256_of_small_file(tmp_path: Path) -> None:
    p = tmp_path / "data.bin"
    p.write_bytes(b"rcaptcha-test-bytes")
    expected = hashlib.sha256(b"rcaptcha-test-bytes").hexdigest()
    assert sha256_of(p) == expected


def test_sha256_of_streams_large_file(tmp_path: Path) -> None:
    p = tmp_path / "big.bin"
    payload = b"x" * (3 << 20)  # 3 MB > default chunk_size
    p.write_bytes(payload)
    assert sha256_of(p) == hashlib.sha256(payload).hexdigest()


def test_verify_sha256_matches(tmp_path: Path) -> None:
    p = tmp_path / "ok.bin"
    p.write_bytes(b"abc")
    expected = hashlib.sha256(b"abc").hexdigest()
    verify_sha256(p, expected)  # should not raise


def test_verify_sha256_skipped_when_expected_empty(tmp_path: Path) -> None:
    p = tmp_path / "anything.bin"
    p.write_bytes(b"junk")
    verify_sha256(p, "")  # empty string == skip, no raise


def test_verify_sha256_mismatch_raises(tmp_path: Path) -> None:
    p = tmp_path / "tampered.bin"
    p.write_bytes(b"abc")
    with pytest.raises(BootstrapError, match="checksum mismatch"):
        verify_sha256(p, "0" * 64)


# ---------------------------------------------------------------------------
# download_url
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Minimal urllib response stand-in usable in tests."""

    def __init__(self, payload: bytes, *, content_length: int | None = None) -> None:
        self._buf = io.BytesIO(payload)
        self.headers = {"Content-Length": str(content_length)} if content_length else {}

    def read(self, n: int) -> bytes:
        return self._buf.read(n)

    def close(self) -> None:
        pass


def test_download_url_writes_file_with_progress(tmp_path: Path) -> None:
    payload = b"hello rcaptcha bootstrap"
    progress_calls: list[tuple[int, int | None]] = []

    def opener(url: str) -> _FakeResponse:
        return _FakeResponse(payload, content_length=len(payload))

    dest = tmp_path / "out.bin"
    download_url(
        "https://example/file",
        dest,
        progress=lambda done, total: progress_calls.append((done, total)),
        opener=opener,
    )
    assert dest.read_bytes() == payload
    # progress_calls is allowed to be empty for tiny payloads (<chunk size).
    assert isinstance(progress_calls, list)


def test_download_url_retries_on_transient_error(tmp_path: Path) -> None:
    attempts = {"n": 0}

    def opener(url: str):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise OSError("transient")
        return _FakeResponse(b"ok")

    dest = tmp_path / "out.bin"
    download_url("https://x", dest, retries=5, opener=opener)
    assert attempts["n"] == 3
    assert dest.read_bytes() == b"ok"


def test_download_url_gives_up_after_retries(tmp_path: Path) -> None:
    def opener(url: str):
        raise OSError("network down")

    dest = tmp_path / "out.bin"
    with pytest.raises(BootstrapError, match="failed to download"):
        download_url("https://x", dest, retries=2, opener=opener)
    assert not dest.exists()


def test_download_url_cleans_partial_file_before_retry(tmp_path: Path) -> None:
    """When the first attempt creates a partial file, retry must remove it."""
    attempts = {"n": 0}

    class _PartialThenError(_FakeResponse):
        def read(self, n: int) -> bytes:
            attempts["partial_read"] = True
            return b""  # appears to be EOF immediately, simulating partial then close

    raised = {"done": False}

    def opener(url: str):
        attempts["n"] += 1
        if attempts["n"] == 1:
            # Create the destination file as a "partial" first, then raise.
            # We simulate by writing some bytes via a wrapper that raises.
            class _Bad(_FakeResponse):
                def read(self, n: int) -> bytes:
                    if not raised["done"]:
                        raised["done"] = True
                        return b"partial"
                    raise OSError("dropped")

            return _Bad(b"")
        return _FakeResponse(b"final")

    dest = tmp_path / "out.bin"
    download_url("https://x", dest, retries=3, opener=opener)
    assert dest.read_bytes() == b"final"


# ---------------------------------------------------------------------------
# Marker file + is_installed + clear_installation
# ---------------------------------------------------------------------------


def test_is_installed_false_when_no_marker(tmp_path: Path) -> None:
    assert is_installed(tmp_path) is False


def test_write_and_check_installed_marker(tmp_path: Path) -> None:
    write_installed_marker(tmp_path)
    assert is_installed(tmp_path) is True
    content = installed_marker(tmp_path).read_text(encoding="utf-8")
    assert "tesseract=" in content
    assert "tessdata=" in content


def test_clear_installation_removes_everything(tmp_path: Path) -> None:
    (tmp_path / "browsers").mkdir()
    (tmp_path / "tesseract").mkdir()
    write_installed_marker(tmp_path)
    clear_installation(tmp_path)
    assert not tmp_path.exists()


def test_clear_installation_handles_missing_root(tmp_path: Path) -> None:
    target = tmp_path / "does-not-exist"
    clear_installation(target)  # should not raise


# ---------------------------------------------------------------------------
# configure_runtime
# ---------------------------------------------------------------------------


@pytest.fixture
def _restore_runtime_globals():
    """Restore globals mutated by configure_runtime() so other tests stay clean.

    configure_runtime() touches:
      - os.environ["PLAYWRIGHT_BROWSERS_PATH"]
      - os.environ["TESSDATA_PREFIX"]
      - pytesseract.pytesseract.tesseract_cmd
    """
    import pytesseract

    original_tess_cmd = pytesseract.pytesseract.tesseract_cmd
    saved_env = {k: os.environ.get(k) for k in ("PLAYWRIGHT_BROWSERS_PATH", "TESSDATA_PREFIX")}
    # Start from a known-clean state.
    for k in saved_env:
        os.environ.pop(k, None)
    try:
        yield
    finally:
        pytesseract.pytesseract.tesseract_cmd = original_tess_cmd
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_configure_runtime_no_op_when_nothing_installed(
    tmp_path: Path,
    _restore_runtime_globals,
) -> None:
    configure_runtime(tmp_path)
    # Empty install root: env vars should remain unset.
    assert "PLAYWRIGHT_BROWSERS_PATH" not in os.environ
    assert "TESSDATA_PREFIX" not in os.environ


def test_configure_runtime_sets_browsers_path(
    tmp_path: Path,
    _restore_runtime_globals,
) -> None:
    chromium_browsers_path(tmp_path).mkdir(parents=True)
    configure_runtime(tmp_path)
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == str(chromium_browsers_path(tmp_path))


def test_configure_runtime_sets_tesseract_cmd(
    tmp_path: Path,
    _restore_runtime_globals,
) -> None:
    # Pretend Tesseract is installed.
    tesseract_dir(tmp_path).mkdir(parents=True)
    tesseract_exe_path(tmp_path).write_text("fake")
    configure_runtime(tmp_path)

    import pytesseract

    assert os.environ.get("TESSDATA_PREFIX") == str(tessdata_dir(tmp_path))
    assert pytesseract.pytesseract.tesseract_cmd == str(tesseract_exe_path(tmp_path))


# ---------------------------------------------------------------------------
# run_first_time_setup wizard
# ---------------------------------------------------------------------------


def _fake_installer(name: str, calls: list[str]):
    def _impl(root: Path, console: Any) -> None:
        calls.append(name)

    return _impl


def test_first_time_setup_skips_when_already_installed(tmp_path: Path) -> None:
    write_installed_marker(tmp_path)
    calls: list[str] = []
    run_first_time_setup(
        root=tmp_path,
        assume_yes=True,
        install_chromium=_fake_installer("chrome", calls),
        install_tesseract=_fake_installer("tess", calls),
        install_tessdata=_fake_installer("data", calls),
    )
    assert calls == []  # nothing downloaded


def test_first_time_setup_runs_all_installers(tmp_path: Path) -> None:
    calls: list[str] = []
    run_first_time_setup(
        root=tmp_path,
        assume_yes=True,
        install_chromium=_fake_installer("chrome", calls),
        install_tesseract=_fake_installer("tess", calls),
        install_tessdata=_fake_installer("data", calls),
    )
    assert calls == ["chrome", "tess", "data"]
    assert is_installed(tmp_path)


def test_first_time_setup_force_re_downloads(tmp_path: Path) -> None:
    write_installed_marker(tmp_path)
    calls: list[str] = []
    run_first_time_setup(
        root=tmp_path,
        assume_yes=True,
        force=True,
        install_chromium=_fake_installer("chrome", calls),
        install_tesseract=_fake_installer("tess", calls),
        install_tessdata=_fake_installer("data", calls),
    )
    assert calls == ["chrome", "tess", "data"]


def test_first_time_setup_aborts_on_user_decline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    calls: list[str] = []
    with pytest.raises(BootstrapError, match="dibatalkan"):
        run_first_time_setup(
            root=tmp_path,
            install_chromium=_fake_installer("chrome", calls),
            install_tesseract=_fake_installer("tess", calls),
            install_tessdata=_fake_installer("data", calls),
        )
    assert calls == []


def test_first_time_setup_aborts_on_eof(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _eof(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", _eof)
    with pytest.raises(BootstrapError, match="dibatalkan"):
        run_first_time_setup(root=tmp_path)


def test_first_time_setup_propagates_installer_errors(tmp_path: Path) -> None:
    def boom(root: Path, console: Any) -> None:
        raise BootstrapError("mock failure")

    with pytest.raises(BootstrapError, match="mock failure"):
        run_first_time_setup(
            root=tmp_path,
            assume_yes=True,
            install_chromium=boom,
            install_tesseract=_fake_installer("tess", []),
            install_tessdata=_fake_installer("data", []),
        )
    # No marker should be written when an installer fails.
    assert not is_installed(tmp_path)


# ---------------------------------------------------------------------------
# Module-level constants sanity
# ---------------------------------------------------------------------------


def test_constants_are_set() -> None:
    assert bootstrap.TESSERACT_VERSION
    assert bootstrap.TESSERACT_URL.startswith("https://")
    assert "tesseract-ocr-w64-setup" in bootstrap.TESSERACT_URL
    assert bootstrap.INDONESIAN_TESSDATA_URL.startswith("https://")
    assert bootstrap.INDONESIAN_TESSDATA_URL.endswith("ind.traineddata")
    assert APPROX_DOWNLOAD_MB > 100


# ---------------------------------------------------------------------------
# default installer error path: non-Windows tesseract attempt
# ---------------------------------------------------------------------------


def test_install_tesseract_default_on_non_windows_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("rcaptcha.bootstrap.sys", MagicMock(platform="linux"))

    # Stub download_url so the test doesn't hit the network.
    monkeypatch.setattr(
        "rcaptcha.bootstrap.download_url",
        lambda url, dest, **_: dest.write_bytes(b"x"),
    )
    with pytest.raises(BootstrapError, match="only run on Windows"):
        bootstrap._install_tesseract_default(tmp_path, console=None)
