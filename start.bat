@echo off
rem ClipForge Studio - start everything and open http://localhost:3000
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1"
if errorlevel 1 (
  echo.
  echo Startup failed - see the messages above.
  pause
  exit /b 1
)
timeout /t 6 >nul
