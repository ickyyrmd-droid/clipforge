@echo off
rem ClipForge Studio - install / repair dependencies and build the UI.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
pause
