@echo off
title ANPR Engine - Single Binary Multi-Config
cd /d "%~dp0"

set "CONFIG_FILE=%~1"
if "%CONFIG_FILE%"=="" set "CONFIG_FILE=config\terminal_1.yaml"

echo ========================================================
echo   ANPR Engine - Single Terminal Launcher
echo ========================================================
echo Konfigurasi Target: %CONFIG_FILE%
echo.

set "PYTHON_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0venv\Scripts\python.exe"
) else if exist "%ProgramFiles%\Python310\python.exe" (
    set "PYTHON_EXE=%ProgramFiles%\Python310\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python39\python.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python39\python.exe"
) else if exist "%ProgramFiles%\Python39\python.exe" (
    set "PYTHON_EXE=%ProgramFiles%\Python39\python.exe"
) else if exist "C:\Python310\python.exe" (
    set "PYTHON_EXE=C:\Python310\python.exe"
) else if exist "C:\Python39\python.exe" (
    set "PYTHON_EXE=C:\Python39\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo Menggunakan Python: "%PYTHON_EXE%"
echo.

set ANPR_BIND_HOST=0.0.0.0
set ANPR_AUTH_DISABLED=1
set ANPR_IMG_SIZE=640
set ANPR_VEHICLE_STREAM_IMGSZ=640

"%PYTHON_EXE%" backend\app.py --config "%CONFIG_FILE%"
if errorlevel 1 (
    echo.
    echo [ERROR] Server ANPR berhenti dengan error.
    pause
)
