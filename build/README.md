# Windows build artifacts

This folder contains everything needed to turn the `rcaptcha` Python
package into a self-contained `rcaptcha.exe` for Windows.

## Files

| File | Purpose |
|---|---|
| `rcaptcha.spec` | PyInstaller spec (entry point + collect_all + hidden imports) |
| `version_info.txt` | Windows .exe version metadata (FileVersion, CompanyName, ...) |
| `build_windows.ps1` | PowerShell wrapper that runs PyInstaller |
| `package_windows.ps1` | Wraps the build folder into a distributable ZIP |
| `BUILD-WINDOWS.md` | Step-by-step build instructions |

The spec deliberately excludes Chromium and Tesseract from the bundle —
those are downloaded on first run by `rcaptcha.bootstrap`.

## Quickstart

On a Windows machine with Python 3.11+:

```powershell
git clone https://github.com/Pyuuu-dev/rcaptcha.git
cd rcaptcha

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -e ".[dev,windows]"

.\build\build_windows.ps1
.\build\package_windows.ps1
```

Output: `dist\rcaptcha-0.3.0-windows.zip` (~120 MB).

See `BUILD-WINDOWS.md` for the full step-by-step guide.
