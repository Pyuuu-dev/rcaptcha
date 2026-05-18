@echo off
chcp 65001 > nul
title rcaptcha - Inisialisasi Project
echo ===============================================
echo  rcaptcha - Inisialisasi Project
echo ===============================================
echo.

set /p NAMA_KLIEN="Masukkan nama klien (contoh: acme-staging): "

if "%NAMA_KLIEN%"=="" (
    echo [GAGAL] Nama klien tidak boleh kosong.
    pause
    exit /b 1
)

"%~dp0rcaptcha.exe" init --client "%NAMA_KLIEN%"
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
    echo [OK] File rcaptcha.client.yml sudah dibuat.
    echo.
    echo LANGKAH BERIKUTNYA:
    echo   1. Buka file rcaptcha.client.yml dengan Notepad.
    echo   2. Edit bagian "allowed_domains" sesuai domain klien.
    echo   3. Simpan, lalu jalankan 3-Validasi-Config.bat
) else (
    echo [GAGAL] Inisialisasi gagal dengan exit code %RC%.
)
echo.
pause
