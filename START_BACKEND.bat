@echo off
setlocal EnableExtensions
title EVAS — Backend Server
color 0A

if not defined HOST set HOST=0.0.0.0
if not defined PORT set PORT=8000

set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"

where %PYTHON_EXE% >nul 2>&1
if %errorlevel% neq 0 (
    where py >nul 2>&1
    if %errorlevel% equ 0 (
        set "PYTHON_EXE=py -3"
    ) else (
        echo [ERROR] Python not found in PATH or .venv.
        pause
        exit /b 1
    )
)

echo ======================================================================
echo    EVAS v2.0 — FastAPI + WebSocket Backend Server
echo ======================================================================
echo  Bind       : %HOST%:%PORT%
echo  Dashboard  : http://localhost:%PORT%/
echo  Map Test   : http://localhost:%PORT%/map-test
echo  Ambulance  : http://localhost:%PORT%/ambulance
echo  Docs       : http://localhost:%PORT%/docs
echo  Diagnostics: http://localhost:%PORT%/api/diagnostics

set "WIFI_IP="
for /f "tokens=*" %%i in ('powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceAlias -like '*Wi-Fi*' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress)" 2^>nul') do set "WIFI_IP=%%i"
if defined WIFI_IP echo  LAN Phone  : http://%WIFI_IP%:%PORT%/
echo ======================================================================

netstat -ano | findstr ":%PORT% " | findstr "LISTENING" >nul 2>&1
if %errorlevel% equ 0 (
    echo [WARN] Port %PORT% is already in use. Stop the existing server first.
    pause
    exit /b 1
)

cd /d "%~dp0backend"
%PYTHON_EXE% -m uvicorn main:app --host %HOST% --port %PORT%
pause

