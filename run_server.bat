@echo off
setlocal EnableExtensions
title Lane-Aware EVAS Server
color 0A

:: -----------------------------------------------------------------------
:: Lane-Aware Intelligent Emergency Vehicle Alert System (EVAS / AMBULANE)
:: run_server.bat — single-file startup using the active Python environment
:: -----------------------------------------------------------------------

if not defined HOST set HOST=0.0.0.0
if not defined PORT set PORT=8000

:: Prefer active virtual environment / PATH python (no machine-specific path)
set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"

where %PYTHON_EXE% >nul 2>&1
if %errorlevel% neq 0 (
    where py >nul 2>&1
    if %errorlevel% equ 0 (
        set "PYTHON_EXE=py -3"
    ) else (
        echo [ERROR] Python executable not found in PATH or .venv.
        echo         Install Python 3.10+ or activate your virtual environment.
        pause
        exit /b 1
    )
)

echo ======================================================================
echo    Lane-Aware Intelligent Emergency Vehicle Alert System (EVAS)
echo ======================================================================
echo  Python : %PYTHON_EXE%
echo  Bind   : %HOST%:%PORT%
echo  Local  : http://localhost:%PORT%/
echo  Docs   : http://localhost:%PORT%/docs

set "WIFI_IP="
for /f "tokens=*" %%i in ('powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceAlias -like '*Wi-Fi*' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress)" 2^>nul') do set "WIFI_IP=%%i"
if defined WIFI_IP (
    echo  LAN    : http://%WIFI_IP%:%PORT%/
    echo  Amb UI : http://%WIFI_IP%:%PORT%/ambulance
) else (
    echo  LAN    : Run 'ipconfig' to find your IPv4 address, then use http://^<ip^>:%PORT%/
)
echo ======================================================================

netstat -ano | findstr ":%PORT% " | findstr "LISTENING" >nul 2>&1
if %errorlevel% equ 0 (
    echo [WARN] Port %PORT% is already in use. Stop the existing process first:
    echo        netstat -ano ^| findstr ":%PORT%"
    echo        taskkill /PID ^<pid^> /F
    echo.
    pause
    exit /b 1
)

echo.
echo  Starting server (no --reload to avoid WinError 10013 on Windows).
echo  Press Ctrl+C to stop.
echo ======================================================================
echo.

cd /d "%~dp0backend"
%PYTHON_EXE% -m uvicorn main:app --host %HOST% --port %PORT%

pause
