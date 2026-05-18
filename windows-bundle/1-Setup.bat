@echo off
chcp 65001 > nul
title rcaptcha - Setup Awal
echo ===============================================
echo  rcaptcha - Setup Awal
echo ===============================================
echo.
echo Akan mendownload komponen yang dibutuhkan:
echo   - Chromium browser   (~180 MB)
echo   - Tesseract OCR      (~48 MB)
echo   - Indonesian data    (~8 MB)
echo.
echo Total: ~215 MB. Butuh koneksi internet aktif.
echo.

"%~dp0rcaptcha.exe" setup --yes
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
    echo [OK] Setup berhasil. Anda bisa lanjut ke 2-Inisialisasi-Project.bat
) else (
    echo [GAGAL] Setup gagal dengan exit code %RC%.
    echo Cek koneksi internet, lalu jalankan ulang file ini.
)
echo.
pause
