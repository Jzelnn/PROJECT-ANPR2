#!/usr/bin/env bash
# ==============================================================================
# Installer Auto-Start & Auto-Respawn ANPR Engine untuk Linux (systemd)
# Target OS: Ubuntu / Debian / Raspberry Pi OS (Server Parkour Linux)
# ==============================================================================
# Penggunaan:
#   1. Preview saja (tanpa memasang ke OS):
#        bash deploy/linux/install_systemd.sh --dry-run terminal_1 terminal_2
#
#   2. Pasang & aktifkan 2 terminal terpisah (Port 5000 & 5001):
#        sudo bash deploy/linux/install_systemd.sh terminal_1 terminal_2
#
#   3. Pasang & aktifkan mode 1 proses hemat RAM (config/cameras.yaml):
#        sudo bash deploy/linux/install_systemd.sh cameras
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
TEMPLATE_FILE="${SCRIPT_DIR}/anpr@.service"
TARGET_UNIT="/etc/systemd/system/anpr@.service"

DRY_RUN=0
INSTANCES=()

for arg in "$@"; do
    case "$arg" in
        --dry-run)
            DRY_RUN=1
            ;;
        -h|--help)
            echo "Penggunaan:"
            echo "  sudo bash deploy/linux/install_systemd.sh [--dry-run] <nama_config_1> [nama_config_2 ...]"
            echo ""
            echo "Contoh:"
            echo "  sudo bash deploy/linux/install_systemd.sh terminal_1 terminal_2"
            echo "  sudo bash deploy/linux/install_systemd.sh cameras"
            echo "  bash deploy/linux/install_systemd.sh --dry-run terminal_1"
            exit 0
            ;;
        *)
            INSTANCES+=("${arg%.yaml}")
            ;;
    esac
done

if [ "${#INSTANCES[@]}" -eq 0 ]; then
    INSTANCES=("terminal_1" "terminal_2")
fi

# Deteksi user non-root pemilik proyek
RUN_USER="${SUDO_USER:-$(whoami)}"

# Deteksi Python virtual environment terlebih dahulu, fallback ke python3 sistem
if [ -x "${APP_DIR}/.venv/bin/python" ]; then
    PYTHON_BIN="${APP_DIR}/.venv/bin/python"
elif [ -x "${APP_DIR}/venv/bin/python" ]; then
    PYTHON_BIN="${APP_DIR}/venv/bin/python"
else
    PYTHON_BIN="$(command -v python3 || echo /usr/bin/python3)"
fi

if [ ! -f "${TEMPLATE_FILE}" ]; then
    echo "[ERROR] Template tidak ditemukan: ${TEMPLATE_FILE}"
    exit 1
fi

# Validasi semua file config YAML yang diminta ada
for inst in "${INSTANCES[@]}"; do
    cfg_file="${APP_DIR}/config/${inst}.yaml"
    if [ ! -f "${cfg_file}" ]; then
        echo "[ERROR] File konfigurasi tidak ditemukan: ${cfg_file}"
        exit 1
    fi
done

echo "========================================================"
echo "  ANPR Linux systemd Installer (Auto-Start & Respawn)"
echo "========================================================"
echo "  APP_DIR    : ${APP_DIR}"
echo "  RUN_USER   : ${RUN_USER}"
echo "  PYTHON_BIN : ${PYTHON_BIN}"
echo "  INSTANCES  : ${INSTANCES[*]}"
echo "========================================================"

# Render unit file dari template
RENDERED_UNIT="$(sed \
    -e "s|__APP_DIR__|${APP_DIR}|g" \
    -e "s|__RUN_USER__|${RUN_USER}|g" \
    -e "s|__PYTHON_BIN__|${PYTHON_BIN}|g" \
    "${TEMPLATE_FILE}")"

if [ "${DRY_RUN}" -eq 1 ]; then
    echo ""
    echo "[DRY-RUN] Preview isi ${TARGET_UNIT} (tidak ada perubahan ke OS):"
    echo "--------------------------------------------------------"
    echo "${RENDERED_UNIT}"
    echo "--------------------------------------------------------"
    echo "[DRY-RUN] Perintah yang akan dijalankan saat instalasi nyata:"
    echo "  systemctl daemon-reload"
    for inst in "${INSTANCES[@]}"; do
        echo "  systemctl enable --now anpr@${inst}.service"
    done
    exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "[ERROR] Jalankan installer dengan sudo (atau gunakan --dry-run untuk preview)."
    exit 1
fi

echo "${RENDERED_UNIT}" > "${TARGET_UNIT}"
chmod 644 "${TARGET_UNIT}"
echo "[OK] Unit template terpasang di ${TARGET_UNIT}"

systemctl daemon-reload

for inst in "${INSTANCES[@]}"; do
    svc="anpr@${inst}.service"
    systemctl enable --now "${svc}"
    echo "[OK] Service aktif & terdaftar auto-start on boot: ${svc}"
done

echo ""
echo "========================================================"
echo "  INSTALASI SELESAI - PERINTAH MONITORING"
echo "========================================================"
for inst in "${INSTANCES[@]}"; do
    echo "  Cek status : sudo systemctl status anpr@${inst}"
    echo "  Live log   : sudo journalctl -u anpr@${inst} -f"
    echo "  Restart    : sudo systemctl restart anpr@${inst}"
done
echo "========================================================"
