# Package the dist\rcaptcha folder into a distributable ZIP.
#
# Layout produced inside the ZIP:
#
#     rcaptcha\
#       rcaptcha.exe
#       _internal\...                 (PyInstaller bundle)
#       BACA-DULU.txt                 (Bahasa Indonesia quickstart)
#       1-Setup.bat
#       2-Inisialisasi-Project.bat
#       3-Validasi-Config.bat
#       4-Deteksi-Captcha.bat
#       5-Jalankan-Test.bat
#       6-Lihat-Audit.bat
#       scenarios\
#         puskesmas_smoke.yml
#       docs\
#         panduan-windows.md
#
# Run AFTER build_windows.ps1.

[CmdletBinding()]
param(
    [string]$Version = '0.3.0'
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$bundleSrc = 'windows-bundle'
$distRoot = 'dist'
$payload = Join-Path $distRoot 'rcaptcha'
$zipPath = Join-Path $distRoot "rcaptcha-$Version-windows.zip"

Write-Host "==> rcaptcha Windows packaging (v$Version)" -ForegroundColor Cyan

if (-not (Test-Path $payload)) {
    Write-Error "$payload not found. Run .\build\build_windows.ps1 first."
}

if (-not (Test-Path $bundleSrc)) {
    Write-Error "$bundleSrc folder not found. The repo is missing the user-facing batch files."
}

# ---------------------------------------------------------------------------
# Copy batch wrappers + docs + sample scenario into the dist payload
# ---------------------------------------------------------------------------

Write-Host "==> copying user-facing files from $bundleSrc\ into $payload\" -ForegroundColor Cyan
Copy-Item -Path "$bundleSrc\*" -Destination $payload -Recurse -Force

# Always ship a fresh copy of the sample scenario alongside the .exe.
$samplesSrc = 'scenarios'
$samplesDst = Join-Path $payload 'scenarios'
if (Test-Path $samplesSrc) {
    if (-not (Test-Path $samplesDst)) { New-Item -ItemType Directory -Path $samplesDst | Out-Null }
    Copy-Item -Path "$samplesSrc\*" -Destination $samplesDst -Recurse -Force
}

# Always ship the Windows user guide.
$docsDst = Join-Path $payload 'docs'
if (-not (Test-Path $docsDst)) { New-Item -ItemType Directory -Path $docsDst | Out-Null }
$panduan = 'docs\panduan-windows.md'
if (Test-Path $panduan) {
    Copy-Item -Path $panduan -Destination $docsDst -Force
}

# ---------------------------------------------------------------------------
# Compress
# ---------------------------------------------------------------------------

if (Test-Path $zipPath) { Remove-Item -Force $zipPath }

Write-Host "==> compressing to $zipPath" -ForegroundColor Cyan
Compress-Archive -Path "$payload\*" -DestinationPath $zipPath -Force

$zipSizeMb = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)

Write-Host ""
Write-Host "==> Package OK." -ForegroundColor Green
Write-Host "    File: $zipPath"
Write-Host "    Size: $zipSizeMb MB"
Write-Host ""
Write-Host "User instructions:"
Write-Host "  1. Extract the ZIP to any folder."
Write-Host "  2. Open the extracted rcaptcha\ folder."
Write-Host "  3. Read BACA-DULU.txt and double-click 1-Setup.bat."
