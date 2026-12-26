@echo off
title Pensionwise Python Server
echo ============================================
echo   Starting Pensionwise Python Backend...
echo ============================================
where python >nul 2>&1
if %errorlevel%==0 (
  python "%~dp0backend\server.py"
) else (
  where py >nul 2>&1
  if %errorlevel%==0 (
    py -3 "%~dp0backend\server.py"
  ) else (
    echo [ERROR] Python 3 is not installed or not in PATH.
    echo Install Python 3 from https://www.python.org/downloads/
    echo Note: You can still open index.html directly in offline mode!
    pause
  )
)
