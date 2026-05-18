@echo off
chcp 65001 > nul
title rcaptcha - Validasi Config
echo ===============================================
echo  rcaptcha - Validasi Config
echo ===============================================
echo.

if not exist "rcaptcha.client.yml" (
    echo [GAGAL] File rcaptcha.client.yml tidak ditemukan.
    echo Jalankan 2-Inisialisasi-Project.bat dulu.
    echo.
    pause
    exit /b 1
)

"%~dp0rcaptcha.exe" validate rcaptcha.client.yml
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
    echo [OK] Config valid. Siap dipakai.
) else (
    echo [GAGAL] Config tidak valid. Perbaiki dulu file rcaptcha.client.yml.
)
echo.
pause
