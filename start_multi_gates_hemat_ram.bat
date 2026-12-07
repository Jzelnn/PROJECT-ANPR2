@echo off
title ANPR Multi-Gate Engine (Hemat RAM - 1 Proses Shared Model)
cd /d "%~dp0"

echo =======================================================================
echo   ANPR Multi-Gate Engine - Mode HEMAT RAM (1 Proses Shared AI Models)
echo =======================================================================
echo Melayani 2 gerbang sekaligus dalam 1 proses Python (hemat 45-50%% RAM):
echo  - Gate Masuk  (IN)  : Port 5000 ^<--^> IP Camera 1 (192.168.110.64:554)
echo  - Gate Keluar (OUT) : Port 5001 ^<--^> IP Camera 2 (192.168.110.8:554)
echo  - Dashboard Monitor : Port 5050
echo  - Clean Log: ON ^| Adaptive Idle CPU Saver: ON
echo =======================================================================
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
set ANPR_LOG_VERBOSE=0
set ANPR_ADAPTIVE_IDLE=1
set ANPR_IMG_SIZE=640
set ANPR_VEHICLE_STREAM_IMGSZ=640

if exist "config\cameras.yaml" (
    "%PYTHON_EXE%" backend\app.py --config config\cameras.yaml
) else (
    "%PYTHON_EXE%" backend\app.py
)

echo.
echo [INFO] Server ANPR berhenti. Tekan tombol apa saja untuk menutup jendela...
pause
