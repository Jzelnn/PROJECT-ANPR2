#!/usr/bin/env bash
# ========================================================
# ANPR Multi-Terminal Launcher (1 Binary Multi Config)
# Platform: Linux / Ubuntu / Debian
# ========================================================

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BASE_DIR"

echo "========================================================"
echo "  ANPR Multi-Terminal Launcher (Linux Background)"
echo "========================================================"

PYTHON_EXE="python3"
if [ -f "$BASE_DIR/.venv/bin/python3" ]; then
    PYTHON_EXE="$BASE_DIR/.venv/bin/python3"
elif [ -f "$BASE_DIR/venv/bin/python3" ]; then
    PYTHON_EXE="$BASE_DIR/venv/bin/python3"
fi

mkdir -p "$BASE_DIR/output/logs"

echo "Menjalankan Terminal 1 (Port 8081 -> IP Cam 1)..."
nohup "$PYTHON_EXE" backend/app.py --config config/terminal_1.yaml > "$BASE_DIR/output/logs/terminal_1.log" 2>&1 &
PID_T1=$!
echo "Terminal 1 PID: $PID_T1 (Log: output/logs/terminal_1.log)"

sleep 2

echo "Menjalankan Terminal 2 (Port 8082 -> IP Cam 2)..."
nohup "$PYTHON_EXE" backend/app.py --config config/terminal_2.yaml > "$BASE_DIR/output/logs/terminal_2.log" 2>&1 &
PID_T2=$!
echo "Terminal 2 PID: $PID_T2 (Log: output/logs/terminal_2.log)"

echo "Semua terminal aktif di latar belakang."
echo "Untuk mematikan: kill $PID_T1 $PID_T2"
