@echo off
setlocal
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_all_singleurl.ps1
endlocal
