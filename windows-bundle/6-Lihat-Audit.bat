@echo off
chcp 65001 > nul
title rcaptcha - Lihat Audit Log
echo ===============================================
echo  rcaptcha - Lihat Audit Log
echo ===============================================
echo.

if not exist "rcaptcha-audit.jsonl" (
    echo [INFO] Belum ada audit log di folder ini.
    echo File rcaptcha-audit.jsonl baru muncul setelah Anda menjalankan
    echo detect / solve / test-run minimal sekali.
    echo.
    pause
    exit /b 0
)

echo === RINGKASAN ===
"%~dp0rcaptcha.exe" audit summary
echo.
echo === 20 ENTRI TERAKHIR ===
"%~dp0rcaptcha.exe" audit tail --limit 20
echo.
pause
