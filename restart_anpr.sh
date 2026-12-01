#!/bin/bash
# ========================================================
# Skrip Restart Sistem ANPR (Linux / Raspberry Pi OS)
# ========================================================
echo "========================================================"
echo "          RESTARTING ANPR PARKING SYSTEM...             "
echo "========================================================"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 1. Cek apakah berjalan sebagai systemd service
if systemctl is-active --quiet anpr.service 2>/dev/null; then
    echo "[1/3] Mendeteksi service 'anpr.service' aktif."
    echo "[2/3] Merestart service via systemctl..."
    sudo systemctl restart anpr.service
    sleep 2
    if systemctl is-active --quiet anpr.service; then
        echo "[3/3] BERHASIL! Service anpr.service telah aktif kembali."
        sudo systemctl status anpr.service --no-pager -n 5
        exit 0
    else
        echo "[WARN] Gagal restart via systemctl, beralih ke restart proses manual..."
    fi
fi

# 2. Hentikan proses python yang sedang mengikat port 5000, 5001, atau 5050
echo "[1/3] Menghentikan proses ANPR lama..."
fuser -k 5000/tcp 2>/dev/null || true
fuser -k 5001/tcp 2>/dev/null || true
fuser -k 5050/tcp 2>/dev/null || true
pkill -f "python.*backend/app.py" 2>/dev/null || true
sleep 1

# 3. Jalankan kembali backend ANPR
echo "[2/3] Port jaringan telah bersih."
echo "[3/3] Menjalankan kembali server ANPR..."
if [ -f "./start_backend.sh" ]; then
    chmod +x ./start_backend.sh
    exec ./start_backend.sh
else
    exec python3 backend/app.py
fi
