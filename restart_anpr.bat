@echo off
title Restarting ANPR Multi-Camera Parking Engine
color 0E
echo ========================================================
echo        RESTARTING ANPR MULTI-CAMERA SYSTEM...
echo ========================================================
cd /d "%~dp0"

echo [1/3] Memeriksa dan membersihkan proses pada port 5000, 5001, 5050...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :5000 ^| findstr LISTENING') do (
    echo Menghentikan PID %%a pada port 5000...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :5001 ^| findstr LISTENING') do (
    echo Menghentikan PID %%a pada port 5001...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :5050 ^| findstr LISTENING') do (
    echo Menghentikan PID %%a pada port 5050...
    taskkill /F /PID %%a >nul 2>&1
)

timeout /t 1 /nobreak >nul
echo [2/3] Port telah dibersihkan.
echo [3/3] Menyalakan kembali ANPR Multi-Gate Engine...
echo ========================================================
echo.
call start_anpr.bat
