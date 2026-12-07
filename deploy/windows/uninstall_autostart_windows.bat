@echo off
setlocal EnableExtensions

rem ============================================================================
rem Uninstaller Auto-Start ANPR Engine untuk Windows (Task Scheduler)
rem Jalankan sebagai Administrator (Klik Kanan -> Run as administrator)
rem ============================================================================

net session >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Skrip ini membutuhkan hak Administrator.
    echo         Silakan klik kanan file ini lalu pilih "Run as administrator".
    pause
    exit /b 1
)

echo Menghentikan dan menghapus seluruh Task Scheduler ANPR...

for %%T in (ANPR_MultiGate_HematRAM ANPR_Terminal_1 ANPR_Terminal_2) do (
    schtasks /Query /TN "%%T" >nul 2>&1
    if not errorlevel 1 (
        schtasks /End /TN "%%T" >nul 2>&1
        schtasks /Delete /TN "%%T" /F
        echo [OK] Dihapus: %%T
    )
)

echo.
echo [SELESAI] Seluruh jadwal auto-start ANPR telah dihapus dari Task Scheduler.
pause
