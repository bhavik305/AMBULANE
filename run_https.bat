@echo off
setlocal EnableExtensions
title EVAS — Dual HTTP + HTTPS Server
color 0B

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

cd /d "%~dp0backend"
%PYTHON_EXE% run_https.py
pause
