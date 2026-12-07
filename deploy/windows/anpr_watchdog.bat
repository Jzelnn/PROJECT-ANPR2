@echo off
setlocal EnableExtensions

rem ============================================================================
rem ANPR Engine Auto-Respawn Watchdog untuk Windows (24/7 Set-and-Forget)
rem Penggunaan:
rem   deploy\windows\anpr_watchdog.bat config\terminal_1.yaml
rem   deploy\windows\anpr_watchdog.bat config\terminal_2.yaml
rem   deploy\windows\anpr_watchdog.bat config\cameras.yaml
rem ============================================================================

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "APP_DIR=%%~fI"
cd /d "%APP_DIR%"

set "CONFIG_REL=%~1"
if "%CONFIG_REL%"=="" set "CONFIG_REL=config\cameras.yaml"

title ANPR Watchdog [%CONFIG_REL%]

rem Deteksi executable Python (prioritas venv lokal, lalu Python 3.10 / 3.9 sistem)
set "PYTHON_EXE=python"
if exist "%APP_DIR%\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%APP_DIR%\.venv\Scripts\python.exe"
) else if exist "%APP_DIR%\venv\Scripts\python.exe" (
    set "PYTHON_EXE=%APP_DIR%\venv\Scripts\python.exe"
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
)

if not exist "%APP_DIR%\%CONFIG_REL%" (
    echo [WATCHDOG ERROR] File konfigurasi tidak ditemukan: "%APP_DIR%\%CONFIG_REL%"
    exit /b 1
)

rem Variabel lingkungan produksi (sama dengan launcher stabil)
set "PYTHONUNBUFFERED=1"
set "ANPR_BIND_HOST=0.0.0.0"
set "ANPR_AUTH_DISABLED=1"
set "ANPR_LOG_VERBOSE=0"
set "ANPR_ADAPTIVE_IDLE=1"
set "ANPR_IDLE_POLL_SEC=0.50"
set "ANPR_STREAM_FRAME_SKIP=2"
set "ANPR_TORCH_THREADS=2"
set "OPENCV_NUM_THREADS=1"
set "ANPR_IMG_SIZE=640"
set "ANPR_VEHICLE_STREAM_IMGSZ=640"

set "RESTART_COUNT=0"

echo ============================================================================
echo   ANPR Engine Watchdog (Auto-Respawn 24/7)
echo ============================================================================
echo   Folder App : %APP_DIR%
echo   Python     : %PYTHON_EXE%
echo   Config     : %CONFIG_REL%
echo ============================================================================

:RESPAWN_LOOP
set /a RESTART_COUNT+=1
echo [%DATE% %TIME%] [WATCHDOG] Menjalankan ANPR Engine (start #%RESTART_COUNT%)...
"%PYTHON_EXE%" "%APP_DIR%\backend\app.py" --config "%APP_DIR%\%CONFIG_REL%"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo [%DATE% %TIME%] [WATCHDOG WARN] ANPR Engine berhenti (exit code=%EXIT_CODE%).
echo [%DATE% %TIME%] [WATCHDOG] Respawn otomatis dalam 5 detik... (Tekan Ctrl+C untuk stop permanen)
timeout /t 5 /nobreak >nul
goto RESPAWN_LOOP
