# Building rcaptcha.exe on Windows — step-by-step

Audience: developer who wants to build the Windows distribution
locally, either to test changes before pushing or to produce an
ad-hoc release.

For end-user installation instructions (non-technical users),
see [`docs/panduan-windows.md`](../docs/panduan-windows.md).

---

## Prerequisites

| Tool | Install with |
|---|---|
| Windows 10/11, 64-bit | — |
| Python 3.11.x | `winget install Python.Python.3.11` or python.org installer (tick "Add to PATH") |
| Git | `winget install Git.Git` |
| PowerShell 5.1+ | bundled with Windows |
| Free disk space | at least 3 GB during build |
| Internet | required for `pip install` and the runtime first-run setup |

Verify:

```powershell
python --version       # Python 3.11.x
git --version
$PSVersionTable.PSVersion
```

---

## Step 1 — Clone the repo

```powershell
cd C:\dev
git clone https://github.com/Pyuuu-dev/rcaptcha.git
cd rcaptcha
```

---

## Step 2 — Create a virtualenv

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell refuses the activate script with "running scripts is
disabled":

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

…then re-run the activate command.

After activation your prompt should be prefixed with `(.venv)`.

---

## Step 3 — Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -e ".[dev,windows]"
```

Wheels for `lxml`, `numpy`, `opencv-python-headless`, `pydantic-core`
are all pre-built on PyPI — no Visual C++ toolchain needed.

---

## Step 4 — Smoke test the package before bundling

```powershell
rcaptcha --help
rcaptcha init --client smoke-test
rcaptcha validate rcaptcha.client.yml
```

Now download Chromium + Tesseract into `%LOCALAPPDATA%\rcaptcha\`
and verify they work:

```powershell
rcaptcha setup --yes
rcaptcha detect https://puskesmas.ldctesting.my.id/login
```

Expected output: a Rich table listing one detected `math` captcha.

If anything fails here, fix it before bundling. PyInstaller cannot
rescue a broken Python package.

---

## Step 5 — Build rcaptcha.exe

```powershell
.\build\build_windows.ps1
```

What happens (~3-5 minutes the first time):

1. The script verifies Python and PyInstaller are reachable.
2. Runs `python -m PyInstaller build\rcaptcha.spec --clean`.
3. Smoke-tests the produced `.exe` by invoking `--help`.

Output goes to `dist\rcaptcha\`:

```
dist\rcaptcha\
  rcaptcha.exe
  _internal\          (PyInstaller-bundled Python + libs)
```

Pass `-Clean` to wipe `build-tmp\` and `dist\` before rebuilding:

```powershell
.\build\build_windows.ps1 -Clean
```

### Common build issues

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError` at runtime | Add the missing module to `hiddenimports` in `build/rcaptcha.spec`, rebuild |
| `lxml.etree` ImportError | `collect_all('lxml')` is in the spec; ensure `pip install -e ".[dev,windows]"` finished cleanly |
| `cv2` cannot find DLL | `collect_all('cv2')` is in the spec |
| .exe size > 250 MB | Test deps slipped in; check `excludes` block |
| Antivirus deletes .exe | Add `dist\` and `build-tmp\` to AV exclusions during development |

---

## Step 6 — Test the built .exe directly

```powershell
cd dist\rcaptcha
.\rcaptcha.exe --help
.\rcaptcha.exe init --client built-exe-test
.\rcaptcha.exe validate rcaptcha.client.yml
.\rcaptcha.exe detect https://puskesmas.ldctesting.my.id/login
```

The `.exe` should behave exactly like the `pip install -e` version,
just with ~2-3 seconds slower startup (PyInstaller bootloader cost).

Return to the project root before packaging:

```powershell
cd ..\..\
```

---

## Step 7 — Package the distributable ZIP

```powershell
.\build\package_windows.ps1
```

Or with an explicit version label:

```powershell
.\build\package_windows.ps1 -Version 0.3.0
```

What it does:

1. Copies `windows-bundle\` (batch wrappers + BACA-DULU.txt) into
   `dist\rcaptcha\`.
2. Copies `scenarios\` (sample scenarios) into
   `dist\rcaptcha\scenarios\`.
3. Copies `docs\panduan-windows.md` into
   `dist\rcaptcha\docs\`.
4. Compresses the result into
   `dist\rcaptcha-<version>-windows.zip`.

Final ZIP layout:

```
rcaptcha-0.3.0-windows.zip
└── rcaptcha\
    ├── rcaptcha.exe
    ├── _internal\...
    ├── BACA-DULU.txt
    ├── 1-Setup.bat
    ├── 2-Inisialisasi-Project.bat
    ├── 3-Validasi-Config.bat
    ├── 4-Deteksi-Captcha.bat
    ├── 5-Jalankan-Test.bat
    ├── 6-Lihat-Audit.bat
    ├── scenarios\puskesmas_smoke.yml
    └── docs\panduan-windows.md
```

Approximate size: 120 MB.

---

## Step 8 — Verify the packaged ZIP works on a clean machine

Best done on a Windows VM that does **not** have your dev venv:

1. Copy `rcaptcha-0.3.0-windows.zip` to `C:\Users\Tester\Desktop\`.
2. Right-click → Extract All.
3. Open the extracted `rcaptcha\` folder.
4. Read `BACA-DULU.txt`.
5. Double-click `1-Setup.bat` and wait for it to finish.
6. Double-click `2-Inisialisasi-Project.bat`, enter a client name.
7. Edit `rcaptcha.client.yml` (Notepad), update `allowed_domains`.
8. Drag `scenarios\puskesmas_smoke.yml` onto `5-Jalankan-Test.bat`.
9. Open `reports\junit.xml` to confirm a JUnit XML was generated.

Items to watch for:

- SmartScreen warning on first .exe run — expected; user clicks
  "More info" → "Run anyway".
- Antivirus prompts — whitelist the folder if needed.
- Encoding glitches in the cmd window — the batch files set
  `chcp 65001`; if the cmd font is `Raster`, change to Consolas.

---

## Step 9 — Optional: tag a release

When ready to publish:

```powershell
git tag v0.3.0
git push origin v0.3.0
```

The `release-windows.yml` workflow on GitHub Actions will:

1. Spin up a `windows-latest` runner.
2. Repeat steps 3-7 above.
3. Upload the ZIP as a workflow artifact.
4. Attach the ZIP to the GitHub Release for tag `v0.3.0` with
   auto-generated release notes.

You can also trigger an ad-hoc dev build via Actions →
"Build Windows release" → "Run workflow" with a custom version
label. The artifact stays on the workflow run page (no Release
attachment).

---

## Quick reference

```powershell
# Full clean build + package
.\build\build_windows.ps1 -Clean
.\build\package_windows.ps1

# Iterating on Python code (skip rebuild of unchanged modules)
.\build\build_windows.ps1
.\build\package_windows.ps1

# Testing changes to bootstrap.py without rebuilding
pytest tests\unit\test_bootstrap.py
```
