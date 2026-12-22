@echo off
setlocal EnableExtensions
title EVAS — Deterministic Simulation Mode [SIMULATED]
color 0B

set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"

if not defined EVAS_BASE_URL set "EVAS_BASE_URL=http://127.0.0.1:8000"

echo ======================================================================
echo    EVAS Deterministic Simulation Runner [SIMULATED DATA ONLY]
echo    Target: %EVAS_BASE_URL%
echo ======================================================================

cd /d "%~dp0backend"
%PYTHON_EXE% simulate.py
pause

