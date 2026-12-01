@echo off
title ANPR Multi-Terminal Launcher
cd /d "%~dp0"

echo ========================================================
echo   ANPR Multi-Terminal Launcher (1 Binary Multi Config)
echo ========================================================
echo Menjalankan 2 instance ANPR dari satu direktori kode/binary:
echo  - Terminal 1 : Port 5000 ^<--^> IP Camera 1 (192.168.110.64:554)
echo  - Terminal 2 : Port 5001 ^<--^> IP Camera 2 (192.168.110.8:554)
echo ========================================================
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

echo Memulai Terminal 1 (Port 5000)...
start "ANPR - Terminal 1 (Port 5000)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_1.yaml"
timeout /t 3 /nobreak >nul

echo Memulai Terminal 2 (Port 5001)...
start "ANPR - Terminal 2 (Port 5001)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_2.yaml"

echo.
echo Instance Terminal 1 ^& 2 telah diluncurkan di jendela terpisah.
echo Anda dapat menutup jendela launcher ini.
pause
