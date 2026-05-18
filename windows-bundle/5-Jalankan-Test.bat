@echo off
chcp 65001 > nul
title rcaptcha - Jalankan Test Scenario
echo ===============================================
echo  rcaptcha - Jalankan Test Scenario
echo ===============================================
echo.

if not exist "rcaptcha.client.yml" (
    echo [GAGAL] File rcaptcha.client.yml tidak ditemukan.
    echo Jalankan 2-Inisialisasi-Project.bat dulu.
    echo.
    pause
    exit /b 1
)

if "%~1"=="" (
    echo Cara pakai:
    echo   - Drag file scenario .yml ke icon ini, ATAU
    echo   - Ketik path file scenario di bawah.
    echo.
    set /p FILE="Path file scenario YAML: "
) else (
    set FILE=%~1
)

if "%FILE%"=="" (
    echo [GAGAL] File scenario tidak ditentukan.
    pause
    exit /b 1
)

if not exist "%FILE%" (
    echo [GAGAL] File "%FILE%" tidak ditemukan.
    pause
    exit /b 1
)

echo.
echo Menjalankan: %FILE%
echo.

if not exist "reports" mkdir reports

"%~dp0rcaptcha.exe" test-run "%FILE%" --junit reports\junit.xml --json reports\hasil.json
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
    echo [OK] Semua skenario berhasil.
) else (
    echo [INFO] Ada skenario yang gagal. Lihat detail di atas.
)
echo Laporan disimpan di folder: reports\
echo.
pause
