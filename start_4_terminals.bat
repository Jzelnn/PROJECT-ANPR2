@echo off
title ANPR 4-Terminal Launcher (Port 5000-5003)
cd /d "%~dp0"

echo =======================================================================
echo   ANPR Multi-Terminal Launcher - 4 KAMERA (1 Binary Multi Config)
echo =======================================================================
echo Menjalankan 4 instance ANPR dari satu direktori kode/binary:
echo  - Terminal 1 : Port 5000 ^<--^> config\terminal_1.yaml
echo  - Terminal 2 : Port 5001 ^<--^> config\terminal_2.yaml
echo  - Terminal 3 : Port 5002 ^<--^> config\terminal_3.yaml
echo  - Terminal 4 : Port 5003 ^<--^> config\terminal_4.yaml
echo.
echo [PERINGATAN HARDWARE] Direkomendasikan PC min. 16-32 GB RAM + GPU NVIDIA.
echo                       (PC 8 GB CPU-only maksimal untuk 1-2 kamera saja)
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
set ANPR_IDLE_POLL_SEC=0.50
set ANPR_STREAM_FRAME_SKIP=2
set ANPR_TORCH_THREADS=2
set OPENCV_NUM_THREADS=1
set ANPR_IMG_SIZE=640
set ANPR_VEHICLE_STREAM_IMGSZ=640

echo Memulai Terminal 1 (Port 5000)...
start "ANPR - Terminal 1 (Port 5000)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_1.yaml"
timeout /t 2 /nobreak >nul

echo Memulai Terminal 2 (Port 5001)...
start "ANPR - Terminal 2 (Port 5001)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_2.yaml"
timeout /t 2 /nobreak >nul

echo Memulai Terminal 3 (Port 5002)...
start "ANPR - Terminal 3 (Port 5002)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_3.yaml"
timeout /t 2 /nobreak >nul

echo Memulai Terminal 4 (Port 5003)...
start "ANPR - Terminal 4 (Port 5003)" cmd /k ""%PYTHON_EXE%" backend\app.py --config config\terminal_4.yaml"

echo.
echo Keempat instance Terminal 1 s/d 4 telah diluncurkan di jendela terpisah.
echo Anda dapat menutup jendela launcher ini.
pause
