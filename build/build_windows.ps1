# Build rcaptcha.exe with PyInstaller.
#
# Run from the project root in PowerShell:
#
#     .\build\build_windows.ps1
#
# Output: dist\rcaptcha\rcaptcha.exe + dist\rcaptcha\_internal\
#
# Pass -Clean to wipe build/dist folders before rebuilding.

[CmdletBinding()]
param(
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'

# Detect project root (this script is in <root>\build).
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "==> rcaptcha Windows build" -ForegroundColor Cyan
Write-Host "    project root: $ProjectRoot"

# ---------------------------------------------------------------------------
# Sanity checks
# ---------------------------------------------------------------------------

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Error "python not found on PATH. Install Python 3.11+ from python.org."
}

$pyVersion = & python -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
if ($pyVersion -notmatch '^3\.(11|12|13)$') {
    Write-Warning "Detected Python $pyVersion. rcaptcha is tested with 3.11. Continue at your own risk."
}

if (-not (Test-Path 'pyproject.toml')) {
    Write-Error "pyproject.toml not found in $ProjectRoot. Are you in the right folder?"
}

# ---------------------------------------------------------------------------
# Optional clean
# ---------------------------------------------------------------------------

if ($Clean) {
    Write-Host "==> cleaning build/ and dist/ folders" -ForegroundColor Yellow
    foreach ($p in @('build-tmp', 'dist')) {
        if (Test-Path $p) { Remove-Item -Recurse -Force $p }
    }
}

# ---------------------------------------------------------------------------
# Verify PyInstaller is importable
# ---------------------------------------------------------------------------

& python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller is not installed. Run: pip install -e `".[dev,windows]`""
}

# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

Write-Host "==> running PyInstaller" -ForegroundColor Cyan
& python -m PyInstaller `
    'build\rcaptcha.spec' `
    --noconfirm `
    --clean `
    --workpath 'build-tmp' `
    --distpath 'dist'

if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller failed (exit $LASTEXITCODE). Check the output above."
}

# ---------------------------------------------------------------------------
# Smoke test the built .exe
# ---------------------------------------------------------------------------

$exePath = 'dist\rcaptcha\rcaptcha.exe'
if (-not (Test-Path $exePath)) {
    Write-Error "Build appears to have failed: $exePath not found."
}

Write-Host "==> smoke test: $exePath --help" -ForegroundColor Cyan
& $exePath --help | Select-Object -First 25

Write-Host ""
Write-Host "==> Build OK." -ForegroundColor Green
Write-Host "    Output: $((Get-Item $exePath).Directory.FullName)"
Write-Host "    Next:   .\build\package_windows.ps1"
