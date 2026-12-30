@echo off
setlocal
cd /d "%~dp0"
rem Jarvis starts the headless Strata model and search through dev:tauri.
call npm run tauri dev
pause
