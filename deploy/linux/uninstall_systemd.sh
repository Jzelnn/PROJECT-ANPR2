#!/usr/bin/env bash
# ==============================================================================
# Uninstaller Service systemd ANPR Engine untuk Linux
# ==============================================================================
# Penggunaan:
#   sudo bash deploy/linux/uninstall_systemd.sh [terminal_1 terminal_2 | cameras]
# ==============================================================================
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "[ERROR] Jalankan uninstaller dengan sudo."
    exit 1
fi

INSTANCES=("$@")
if [ "${#INSTANCES[@]}" -eq 0 ]; then
    INSTANCES=("terminal_1" "terminal_2" "cameras")
fi

for inst in "${INSTANCES[@]}"; do
    svc="anpr@${inst%.yaml}.service"
    if systemctl list-unit-files | grep -q "^anpr@\.service"; then
        systemctl disable --now "${svc}" 2>/dev/null || true
        echo "[OK] Dihentikan & dinonaktifkan: ${svc}"
    fi
done

if [ -f "/etc/systemd/system/anpr@.service" ]; then
    rm -f "/etc/systemd/system/anpr@.service"
    echo "[OK] Dihapus: /etc/systemd/system/anpr@.service"
fi

systemctl daemon-reload
systemctl reset-failed 2>/dev/null || true
echo "[SELESAI] Seluruh service systemd ANPR telah dibersihkan."
