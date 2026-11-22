"""
Konfigurasi path proyek ANPR Parking (OS-Agnostic: Windows & Linux).

Semua lokasi file (model, dashboard, output) diatur di sini, relatif terhadap root proyek,
sehingga backend bisa dijalankan dari folder mana pun dan di OS apa pun.
Setiap path model bisa dioverride lewat environment variable.
"""
from pathlib import Path
import os

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
BASE_DIR = PROJECT_ROOT

# ------------------------------------------------------------
# Model
# ------------------------------------------------------------
MODELS_DIR = PROJECT_ROOT / "models"

# Deteksi kendaraan Indonesia (Bus, Mobil, Motor, Pickup, Truck)
VEHICLE_MODEL_PATH = str(Path(os.environ.get("ANPR_VEHICLE_MODEL", str(MODELS_DIR / "vehicle" / "best.pt"))))
# Deteksi plat nomor + petunjuk sub-tipe bodi (PRKING-ANPR, multi-kelas)
PLATE_MODEL_PATH = str(Path(os.environ.get("ANPR_PLATE_MODEL", str(MODELS_DIR / "plate" / "best.pt"))))
# Detektor plat 1 kelas: fallback untuk plat gelap/kuning/militer bila detektor utama miss
PLATE_LEGACY_MODEL_PATH = str(Path(os.environ.get("ANPR_PLATE_LEGACY_MODEL", str(MODELS_DIR / "plate" / "legacy.pt"))))
# Klasifikasi tipe bodi (Sedan, SUV, MPV, Hatchback, ...)
BODY_TYPE_MODEL_PATH = str(Path(os.environ.get("ANPR_BODY_TYPE_MODEL", str(MODELS_DIR / "body_type" / "best.pt"))))
# Pengenalan karakter plat (0-9, A-Z)
CHARACTER_MODEL_PATH = str(Path(os.environ.get("ANPR_CHARACTER_MODEL", str(MODELS_DIR / "character" / "best.pt"))))

# ------------------------------------------------------------
# Frontend
# ------------------------------------------------------------
FRONTEND_DIR = str(PROJECT_ROOT / "frontend")
DASHBOARD_FILE = "parkir-anpr-dashboard.html"

# ------------------------------------------------------------
# Output runtime
# ------------------------------------------------------------
OUTPUT_DIR = PROJECT_ROOT / "output"
SCREENSHOTS_DIR = str(OUTPUT_DIR / "screenshots")      # snapshot Entry History (URL: /captures/<file>)
RESULTS_DIR = str(OUTPUT_DIR / "results")
LOGS_DIR = str(OUTPUT_DIR / "logs")
DEBUG_CROPS_DIR = str(Path(RESULTS_DIR) / "debug_plates")      # crop plat debug (ANPR_DEBUG_CROPS=1)
TEMP_UPLOAD_PATH = str(Path(RESULTS_DIR) / "temp_upload.jpg")  # frame sementara dari RPi / CCTV snapshot

# ------------------------------------------------------------
# Data uji & Benchmark
# ------------------------------------------------------------
TEST_DIR = PROJECT_ROOT / "test"
TEST_VIDEOS_DIR = str(TEST_DIR / "videos")
UPLOADED_VIDEO_PATH = str(Path(TEST_VIDEOS_DIR) / "uploaded_test_video.mp4")   # video dari fitur Upload Video
DATA_DIR = PROJECT_ROOT / "data"
PLATES_TEST_DIR = str(DATA_DIR / "plates_test")

# ------------------------------------------------------------
# OCR Engine Configuration
# Pilihan: 'paddle' (default x86-64) | 'yolo_char' (default ARM64 / Pi 4)
# Dapat diatur via environment variable ANPR_OCR_ENGINE
# ------------------------------------------------------------
_is_arm = os.environ.get("OPENBLAS_CORETYPE", "").upper().startswith("ARM") or os.environ.get("ANPR_PURE_ARM") == "1"
DEFAULT_OCR_ENGINE = "yolo_char" if _is_arm else "paddle"
OCR_ENGINE = os.environ.get("ANPR_OCR_ENGINE", DEFAULT_OCR_ENGINE).lower().strip()
if os.environ.get("DISABLE_PADDLE") == "1":
    OCR_ENGINE = "yolo_char"

for _d in (SCREENSHOTS_DIR, RESULTS_DIR, LOGS_DIR, TEST_VIDEOS_DIR, DEBUG_CROPS_DIR, PLATES_TEST_DIR):
    Path(_d).mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------
# Kamera & Multi-Gate Configuration
# ------------------------------------------------------------
CONFIG_DIR = PROJECT_ROOT / "config"
CAMERAS_CONFIG_PATH = CONFIG_DIR / "cameras.yaml"
CAMERAS_LOCAL_CONFIG_PATH = CONFIG_DIR / "cameras.local.yaml"


def _expand_env_vars(text: str) -> str:
    """Substitusi variabel lingkungan ${VAR} atau ${VAR:-default} dalam string YAML."""
    import re
    def _repl(match):
        var_expr = match.group(1)
        if ":-" in var_expr:
            var_name, def_val = var_expr.split(":-", 1)
            return os.environ.get(var_name.strip(), def_val.strip())
        return os.environ.get(var_expr.strip(), "")
    return re.sub(r"\$\{([^}]+)\}", _repl, text)


def load_cameras_config():
    """Memuat konfigurasi multi-gate dari config/cameras.local.yaml atau config/cameras.yaml."""
    import yaml
    target_path = CAMERAS_LOCAL_CONFIG_PATH if CAMERAS_LOCAL_CONFIG_PATH.is_file() else CAMERAS_CONFIG_PATH
    if target_path.is_file():
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                content = _expand_env_vars(f.read())
                data = yaml.safe_load(content) or {}
                if data.get("gates"):
                    # Pastikan default port & allowed_ips ada
                    gates = data["gates"]
                    if "IN" in gates and "port" not in gates["IN"]:
                        gates["IN"]["port"] = int(os.environ.get("ANPR_GATE_IN_PORT", "5000"))
                    if "OUT" in gates and "port" not in gates["OUT"]:
                        gates["OUT"]["port"] = int(os.environ.get("ANPR_GATE_OUT_PORT", "5001"))
                    if "settings" not in data:
                        data["settings"] = {}
                    if "dashboard_port" not in data["settings"]:
                        data["settings"]["dashboard_port"] = int(os.environ.get("ANPR_DASHBOARD_PORT", "5050"))
                    return data
        except Exception as e:
            print(f"[WARN] Gagal membaca {target_path}: {e}")

    # Fallback konfigurasi default
    cctv_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip() or "test/videos/test_car.mp4"
    return {
        "gates": {
            "IN": {
                "name": "Gate Masuk",
                "port": int(os.environ.get("ANPR_GATE_IN_PORT", "5000")),
                "allowed_ips": [ip.strip() for ip in os.environ.get("ANPR_ALLOWED_IPS_IN", "").split(",") if ip.strip()],
                "source": os.environ.get("ANPR_GATE_IN_SOURCE", cctv_url),
                "roi": [0.10, 0.15, 0.90, 0.95],
                "fps_limit": 25,
                "auto_reconnect": True,
                "min_confidence": 0.70
            },
            "OUT": {
                "name": "Gate Keluar",
                "port": int(os.environ.get("ANPR_GATE_OUT_PORT", "5001")),
                "allowed_ips": [ip.strip() for ip in os.environ.get("ANPR_ALLOWED_IPS_OUT", "").split(",") if ip.strip()],
                "source": os.environ.get("ANPR_GATE_OUT_SOURCE", cctv_url),
                "roi": [0.10, 0.15, 0.90, 0.95],
                "fps_limit": 25,
                "auto_reconnect": True,
                "min_confidence": 0.70
            }
        },
        "settings": {
            "worker_mode": "thread",
            "dashboard_port": int(os.environ.get("ANPR_DASHBOARD_PORT", "5050")),
            "inference_lock": True,
            "compact_plate": True,
            "auto_start_all": True
        }
    }


def require_file(path, what):
    """Gagal dengan pesan jelas bila file model tidak ada (daripada error ultralytics yang membingungkan)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"{what} tidak ditemukan: {p}  (lihat README.md bagian 'Model')")
    return str(p)
