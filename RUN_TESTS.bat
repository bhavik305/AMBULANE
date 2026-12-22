@echo off
setlocal EnableExtensions
title EVAS — Automated Test Suite
color 0E

set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"

echo ======================================================================
echo    EVAS Automated Verification Suite (Backend + AI + Map + JS)
echo ======================================================================

cd /d "%~dp0"
%PYTHON_EXE% -m pytest backend/tests/test_evas_rebuild.py backend/test_master_audit_suite.py backend/test_step4_validation.py backend/test_step5_route_engine.py backend/test_step6_matching_engine.py backend/test_step8_lane_detection.py backend/test_phone_camera_road_service.py backend/test_evas_full_integration.py::test_frontend_dom_ids_and_no_google_maps -v
if %errorlevel% neq 0 (
    echo [FAIL] Pytest suite reported failures.
    pause
    exit /b 1
)

where node >nul 2>&1
if %errorlevel% equ 0 (
    echo.
    echo [CHECK] Validating JavaScript syntax...
    node --check frontend/js/map_engine.js
    if %errorlevel% neq 0 exit /b 1
    node --check frontend/app.js
    if %errorlevel% neq 0 exit /b 1
    node --check frontend/ambulance/ambulance.js
    if %errorlevel% neq 0 exit /b 1
    echo [PASS] JavaScript syntax clean.
)

echo.
echo [PASS] All automated software tests succeeded!
pause

