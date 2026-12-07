@echo off
setlocal EnableExtensions

rem ============================================================================
rem Installer Auto-Start & Auto-Respawn ANPR Engine untuk Windows (Task Scheduler)
rem Jalankan sebagai Administrator (Klik Kanan -> Run as administrator)
rem ============================================================================

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "APP_DIR=%%~fI"
set "WATCHDOG_BAT=%APP_DIR%\deploy\windows\anpr_watchdog.bat"

if not exist "%WATCHDOG_BAT%" (
    echo [ERROR] File watchdog tidak ditemukan: "%WATCHDOG_BAT%"
    pause
    exit /b 1
)

rem Cek hak akses Administrator
net session >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Skrip ini membutuhkan hak Administrator.
    echo         Silakan klik kanan file ini lalu pilih "Run as administrator".
    pause
    exit /b 1
)

echo ============================================================================
echo   ANPR Windows Auto-Start ^& Auto-Respawn Installer (Task Scheduler)
echo ============================================================================
echo   Folder Proyek : %APP_DIR%
echo.
echo   Pilih mode deployment 24/7:
echo     [1] Mode Hemat RAM (1 Proses Multi-Gate: config\cameras.yaml) - Rekomendasi PC 8GB
echo     [2] Mode Multi-Terminal Terpisah (Terminal 1 :5000 ^& Terminal 2 :5001)
echo     [0] Batal / Keluar
echo ============================================================================
set /p "MODE_CHOICE=Masukkan pilihan (1/2/0): "

if "%MODE_CHOICE%"=="0" (
    echo Dibatalkan oleh pengguna.
    pause
    exit /b 0
)

if "%MODE_CHOICE%"=="1" (
    echo.
    echo Mendaftarkan Task Scheduler: ANPR_MultiGate_HematRAM ...
    schtasks /Create /TN "ANPR_MultiGate_HematRAM" /TR "\"%WATCHDOG_BAT%\" config\cameras.yaml" /SC ONSTART /RU SYSTEM /RL HIGHEST /F
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Gagal mendaftarkan Task Scheduler.
        pause
        exit /b 1
    )
    echo [OK] Task "ANPR_MultiGate_HematRAM" terdaftar (auto-start saat PC boot ^& auto-respawn).
    echo      Untuk mulai sekarang tanpa reboot: schtasks /Run /TN "ANPR_MultiGate_HematRAM"
) else if "%MODE_CHOICE%"=="2" (
    echo.
    echo Mendaftarkan Task Scheduler: ANPR_Terminal_1 dan ANPR_Terminal_2 ...
    schtasks /Create /TN "ANPR_Terminal_1" /TR "\"%WATCHDOG_BAT%\" config\terminal_1.yaml" /SC ONSTART /RU SYSTEM /RL HIGHEST /F
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Gagal mendaftarkan ANPR_Terminal_1.
        pause
        exit /b 1
    )
    schtasks /Create /TN "ANPR_Terminal_2" /TR "\"%WATCHDOG_BAT%\" config\terminal_2.yaml" /SC ONSTART /RU SYSTEM /RL HIGHEST /F
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Gagal mendaftarkan ANPR_Terminal_2.
        pause
        exit /b 1
    )
    echo [OK] Task "ANPR_Terminal_1" ^& "ANPR_Terminal_2" terdaftar (auto-start saat PC boot ^& auto-respawn).
    echo      Untuk mulai sekarang tanpa reboot:
    echo        schtasks /Run /TN "ANPR_Terminal_1"
    echo        schtasks /Run /TN "ANPR_Terminal_2"
) else (
    echo Pilihan tidak valid.
    pause
    exit /b 1
)

echo.
echo [TIPS] Pastikan juga di Windows Settings -^> Power ^& Sleep:
echo        "Put my device to sleep" = Never
echo ============================================================================
pause
