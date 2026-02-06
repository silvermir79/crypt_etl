@echo off
setlocal
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_all_singleurl.ps1

echo.
echo If nothing opens automatically, copy the printed PLATFORM URL into your browser.
echo.
pause
