@echo off
cd /d "%~dp0"
python -m ax206_dashboard.browser_launch %*
if errorlevel 1 (
  echo.
  echo Browser Studio did not open. Desktop Studio is available with:
  echo   python -m ax206_dashboard ui
  if "%~1"=="" pause
  exit /b 1
)
