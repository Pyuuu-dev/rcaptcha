@echo off
chcp 65001 > nul
title rcaptcha - Deteksi Captcha
echo ===============================================
echo  rcaptcha - Deteksi Captcha
echo ===============================================
echo.

if not exist "rcaptcha.client.yml" (
    echo [GAGAL] File rcaptcha.client.yml tidak ditemukan.
    echo Jalankan 2-Inisialisasi-Project.bat dulu.
    echo.
    pause
    exit /b 1
)

set /p URL="Masukkan URL halaman yang mau dicek: "

if "%URL%"=="" (
    echo [GAGAL] URL tidak boleh kosong.
    pause
    exit /b 1
)

echo.
"%~dp0rcaptcha.exe" detect "%URL%"
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 3 (
    echo.
    echo [INFO] URL tidak ada di allowed_domains.
    echo Edit rcaptcha.client.yml dan tambahkan domain tersebut dulu.
)
echo.
pause
