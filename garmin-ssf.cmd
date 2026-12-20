@echo off
setlocal

set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"

if not exist "%PY%" (
    echo ERROR: Virtual environment not found: %PY%
    echo Create it with:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -e .
    exit /b 1
)

"%PY%" -m garmin_ssf %*
exit /b %ERRORLEVEL%
