@echo off
cd /d "%~dp0"
python -m ax206_dashboard ui
if errorlevel 1 (
  echo.
  echo The studio did not start.
  pause
)
