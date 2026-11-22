@echo off
title ANPR Multi-Camera Parking Engine
cd /d "%~dp0"
echo ========================================================
echo   ANPR Multi-Camera Parking Engine (Windows)
echo ========================================================
echo [1/3] Menyiapkan environment variable...
if "%ANPR_BIND_HOST%"=="" set ANPR_BIND_HOST=0.0.0.0
if "%ANPR_PENDING_WAIT_SEC%"=="" set ANPR_PENDING_WAIT_SEC=0.85
if "%ANPR_GATE_FRAME_MAX_AGE_MS%"=="" set ANPR_GATE_FRAME_MAX_AGE_MS=600

echo [2/3] Memeriksa instalasi Python...
if exist ".venv\Scripts\python.exe" (
    set PYTHON_EXE=".venv\Scripts\python.exe"
    echo Menggunakan Virtualenv Proyek: .venv
) else if exist "venv\Scripts\python.exe" (
    set PYTHON_EXE="venv\Scripts\python.exe"
    echo Menggunakan Virtualenv Proyek: venv
) else if exist "%LOCALAPPDATA%\Programs\Python\Python39\python.exe" (
    set PYTHON_EXE="%LOCALAPPDATA%\Programs\Python\Python39\python.exe"
    echo Ditemukan Python 3.9 di: %LOCALAPPDATA%\Programs\Python\Python39\python.exe
) else if exist "%ProgramFiles%\Python39\python.exe" (
    set PYTHON_EXE="%ProgramFiles%\Python39\python.exe"
    echo Ditemukan Python 3.9 di: %ProgramFiles%\Python39\python.exe
) else (
    set PYTHON_EXE=python
    echo Menggunakan Python default PATH...
)

echo [3/3] Menjalankan Server Multi-Gate Backend ANPR...
echo Listener Gate Masuk (IN)  : http://localhost:5000/get_plate
echo Listener Gate Keluar (OUT): http://localhost:5001/get_plate
echo Dashboard Monitoring      : http://localhost:5050
echo Tekan Ctrl+C untuk menghentikan server.
echo ========================================================
echo.
%PYTHON_EXE% backend\app.py
if errorlevel 1 (
    echo.
    echo [ERROR] Terjadi kesalahan saat menjalankan backend.
    pause
)
