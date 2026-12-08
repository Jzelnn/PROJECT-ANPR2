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


def _load_dotenv_file(env_path: Path):
    """Memuat variabel dari file .env lokal (jika ada) tanpa menimpa env sistem yang sudah diset."""
    if not env_path.is_file():
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception:
        pass


_load_dotenv_file(PROJECT_ROOT / ".env")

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

# Ultralytics settings fix agar tidak bentrok dengan permission roaming/sandbox
_ultralytics_cfg = PROJECT_ROOT / "scratch" / "appdata"
try:
    _ultralytics_cfg.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(_ultralytics_cfg))
except Exception:
    pass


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


def _resolve_yaml_camera_source(cam_info, primary_dict, fallback_dict=None, default_source=""):
    """Menentukan URL stream kamera dari `source:` eksplisit atau kolom terstruktur (`ip`, `username`, `password`, `channel`, `rtsp_port`)."""
    cam_info = cam_info if isinstance(cam_info, dict) else {}
    primary_dict = primary_dict if isinstance(primary_dict, dict) else {}
    fallback_dict = fallback_dict if isinstance(fallback_dict, dict) else {}

    explicit_source = cam_info.get("source")
    if explicit_source in (None, ""):
        explicit_source = primary_dict.get("source")
    if explicit_source in (None, ""):
        explicit_source = fallback_dict.get("source")
    if explicit_source not in (None, ""):
        return explicit_source

    cam_ip = (
        cam_info.get("ip")
        or cam_info.get("camera_ip")
        or primary_dict.get("camera_ip")
        or primary_dict.get("ip")
        or fallback_dict.get("camera_ip")
        or fallback_dict.get("ip")
    )
    if cam_ip is not None and str(cam_ip).strip():
        ip_str = str(cam_ip).strip()
        if "username" in cam_info:
            raw_user = cam_info.get("username")
        elif "username" in primary_dict:
            raw_user = primary_dict.get("username")
        elif "camera_user" in primary_dict:
            raw_user = primary_dict.get("camera_user")
        elif "username" in fallback_dict:
            raw_user = fallback_dict.get("username")
        else:
            raw_user = fallback_dict.get("camera_user", "admin")
        user_str = "" if raw_user is None else str(raw_user).strip()

        if "password" in cam_info:
            raw_pwd = cam_info.get("password")
        elif "password" in primary_dict:
            raw_pwd = primary_dict.get("password")
        elif "camera_password" in primary_dict:
            raw_pwd = primary_dict.get("camera_password")
        elif "password" in fallback_dict:
            raw_pwd = fallback_dict.get("password")
        else:
            raw_pwd = fallback_dict.get("camera_password", "")
        pwd_str = "" if raw_pwd is None else str(raw_pwd).strip()

        raw_rtsp_port = (
            cam_info.get("rtsp_port")
            or cam_info.get("port")
            or primary_dict.get("rtsp_port")
            or fallback_dict.get("rtsp_port")
            or 554
        )
        rtsp_port = int(raw_rtsp_port)

        raw_channel = (
            cam_info.get("channel")
            or primary_dict.get("channel")
            or primary_dict.get("stream_channel")
            or fallback_dict.get("channel")
            or "101"
        )
        channel_str = str(raw_channel).strip()
        raw_path = (
            cam_info.get("path")
            or cam_info.get("stream_path")
            or primary_dict.get("stream_path")
            or f"/Streaming/Channels/{channel_str}"
        )
        stream_path = str(raw_path).strip()
        if not stream_path.startswith("/"):
            stream_path = "/" + stream_path

        if user_str and pwd_str:
            auth_part = f"{user_str}:{pwd_str}@"
        elif user_str:
            auth_part = f"{user_str}@"
        else:
            auth_part = ""
        return f"rtsp://{auth_part}{ip_str}:{rtsp_port}{stream_path}"

    return default_source


def load_cameras_config():
    """
    Memuat konfigurasi ANPR:
    1. Single Terminal Mode (1 Binary Multi-Config, misal terminal_1.yaml -> Port 5000 -> IP Cam 1)
    2. Multi-Gate Mode (Mode 1 proses multi-port, misal Port 5000 IN & Port 5001 OUT)
    Mendukung CLI argumen (--config / -c), env ANPR_CONFIG_FILE, atau fallback.
    """
    import yaml
    import sys
    from pathlib import Path

    custom_config = None
    for i, arg in enumerate(sys.argv):
        # Hindari bentrok dengan flag 'python -c <code>'
        if arg == "-c" and i == 0:
            continue
        if arg in ("--config",) or (arg == "-c" and i > 0 and sys.argv[0] != "-c"):
            if i + 1 < len(sys.argv):
                custom_config = Path(sys.argv[i + 1])
                break
        elif arg.startswith("--config="):
            custom_config = Path(arg.split("=", 1)[1])
            break

    if not custom_config and os.environ.get("ANPR_CONFIG_FILE"):
        custom_config = Path(os.environ["ANPR_CONFIG_FILE"].strip())

    if custom_config:
        local_override = (
            custom_config.with_name(f"{custom_config.stem}.local{custom_config.suffix}")
            if not custom_config.name.endswith(".local.yaml")
            else None
        )
        if local_override is not None and local_override.is_file():
            target_path = local_override
            print(f"[CONFIG] Memuat override lokal dari: {target_path}")
        elif custom_config.is_file():
            target_path = custom_config
            print(f"[CONFIG] Memuat konfigurasi kustom dari: {target_path}")
        else:
            print(f"[WARN] File konfigurasi kustom tidak ditemukan: {custom_config}. Menggunakan fallback.")
            target_path = CAMERAS_LOCAL_CONFIG_PATH if CAMERAS_LOCAL_CONFIG_PATH.is_file() else CAMERAS_CONFIG_PATH
    else:
        target_path = CAMERAS_LOCAL_CONFIG_PATH if CAMERAS_LOCAL_CONFIG_PATH.is_file() else CAMERAS_CONFIG_PATH

    if target_path.is_file():
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                content = _expand_env_vars(f.read())
                data = yaml.safe_load(content) or {}

                # 1. Kasus konfigurasi direct Single Terminal / Single Gate
                # Format:
                # terminal_id: TERMINAL_1
                # port: 5000
                # camera: { ip: ..., username: ..., password: ... } (atau source: rtsp://...)
                is_single_terminal = (
                    "terminal_id" in data or
                    "terminal" in data or
                    ("port" in data and "gates" not in data) or
                    ("gate_id" in data and "gates" not in data)
                )

                if is_single_terminal:
                    term_data = data.get("terminal") if isinstance(data.get("terminal"), dict) else data
                    tid = str(
                        term_data.get("terminal_id") or
                        term_data.get("id") or
                        term_data.get("gate_id") or
                        data.get("terminal_id") or
                        data.get("gate_id") or
                        "TERMINAL_1"
                    ).upper().strip()

                    name = term_data.get("name") or data.get("name") or f"Terminal {tid}"
                    port = int(
                        term_data.get("port") or
                        data.get("port") or
                        os.environ.get("ANPR_PORT", "8081")
                    )
                    host = term_data.get("host") or term_data.get("bind_host") or data.get("host") or data.get("bind_host") or os.environ.get("ANPR_BIND_HOST", "0.0.0.0")

                    cam_info = term_data.get("camera") if isinstance(term_data.get("camera"), dict) else (
                        data.get("camera") if isinstance(data.get("camera"), dict) else {}
                    )
                    fallback_env_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip() or "test/videos/test_car.mp4"
                    source = _resolve_yaml_camera_source(
                        cam_info,
                        term_data,
                        data,
                        default_source=fallback_env_url,
                    )
                    roi = cam_info.get("roi") or term_data.get("roi") or data.get("roi") or [0.10, 0.15, 0.90, 0.95]
                    fps_limit = cam_info.get("fps_limit") or term_data.get("fps_limit") or data.get("fps_limit") or 25
                    auto_reconnect = cam_info.get("auto_reconnect", term_data.get("auto_reconnect", data.get("auto_reconnect", True)))
                    min_conf = cam_info.get("min_confidence") or term_data.get("min_confidence") or data.get("min_confidence") or 0.70

                    raw_ips = term_data.get("allowed_ips") or data.get("allowed_ips") or ["*"]
                    if isinstance(raw_ips, str):
                        allowed_ips = [ip.strip() for ip in raw_ips.split(",") if ip.strip()]
                    else:
                        allowed_ips = list(raw_ips)

                    settings = data.get("settings") or {}
                    settings.setdefault("dashboard_port", port)
                    settings.setdefault("worker_mode", "thread")
                    settings.setdefault("inference_lock", True)
                    settings.setdefault("compact_plate", True)
                    settings.setdefault("auto_start_all", True)
                    if "housekeeping" in data:
                        settings["housekeeping"] = data["housekeeping"]
                    elif "housekeeping" in term_data:
                        settings["housekeeping"] = term_data["housekeeping"]

                    # Opsi A: Folder penyimpanan foto per terminal
                    raw_cap_dir = data.get("capture_dir") or term_data.get("capture_dir")
                    if raw_cap_dir:
                        capture_dir = raw_cap_dir if os.path.isabs(raw_cap_dir) else os.path.join(PROJECT_ROOT, raw_cap_dir)
                    else:
                        capture_dir = os.path.join(SCREENSHOTS_DIR, tid.lower())

                    return {
                        "mode": "single_terminal",
                        "terminal_id": tid,
                        "port": port,
                        "host": host,
                        "capture_dir": capture_dir,
                        "gates": {
                            tid: {
                                "name": name,
                                "port": port,
                                "allowed_ips": allowed_ips,
                                "source": source,
                                "roi": roi,
                                "fps_limit": fps_limit,
                                "auto_reconnect": auto_reconnect,
                                "min_confidence": min_conf,
                                "capture_dir": capture_dir
                            }
                        },
                        "settings": settings,
                        "logging": data.get("logging") or term_data.get("logging") or {},
                        "housekeeping": data.get("housekeeping") or term_data.get("housekeeping") or {}
                    }

                # 2. Kasus format multi-gate (gates: ...)
                if data.get("gates"):
                    gates = data["gates"]
                    mode = "single_terminal" if len(gates) == 1 else "multi_gate"

                    # Normalisasi per gate
                    first_gid = list(gates.keys())[0] if gates else "IN"
                    first_port = 5000
                    for gid, ginfo in gates.items():
                        if not isinstance(ginfo, dict):
                            continue
                        g_cam = ginfo.get("camera") if isinstance(ginfo.get("camera"), dict) else {}
                        ginfo["source"] = _resolve_yaml_camera_source(
                            g_cam,
                            ginfo,
                            default_source="test/videos/test_car.mp4",
                        )
                        if "port" not in ginfo:
                            if gid.upper() == "IN":
                                ginfo["port"] = int(os.environ.get("ANPR_GATE_IN_PORT", "5000"))
                            elif gid.upper() == "OUT":
                                ginfo["port"] = int(os.environ.get("ANPR_GATE_OUT_PORT", "5001"))
                            else:
                                ginfo["port"] = int(os.environ.get("ANPR_PORT", "8081"))
                        if gid == first_gid:
                            first_port = ginfo["port"]

                    if "settings" not in data:
                        data["settings"] = {}
                    if "dashboard_port" not in data["settings"]:
                        if mode == "single_terminal":
                            data["settings"]["dashboard_port"] = first_port
                        else:
                            data["settings"]["dashboard_port"] = int(os.environ.get("ANPR_DASHBOARD_PORT", "5050"))

                    data["mode"] = mode
                    data["terminal_id"] = str(first_gid).upper()
                    data["port"] = first_port
                    data["host"] = data.get("host") or data.get("bind_host") or os.environ.get("ANPR_BIND_HOST", "0.0.0.0")
                    data["capture_dir"] = SCREENSHOTS_DIR
                    return data
        except Exception as e:
            print(f"[WARN] Gagal membaca {target_path}: {e}")

    # Fallback konfigurasi default
    cctv_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip() or "test/videos/test_car.mp4"
    rtsp_user_in = os.environ.get("RTSP_USER_IN", "admin")
    rtsp_pass_in = os.environ.get("RTSP_PASS_IN", "CHANGE_ME")
    rtsp_user_out = os.environ.get("RTSP_USER_OUT", "userserver")
    rtsp_pass_out = os.environ.get("RTSP_PASS_OUT", "CHANGE_ME")
    return {
        "mode": "multi_gate",
        "terminal_id": "IN",
        "port": int(os.environ.get("ANPR_GATE_IN_PORT", "5000")),
        "host": os.environ.get("ANPR_BIND_HOST", "0.0.0.0"),
        "gates": {
            "IN": {
                "name": "Gate Masuk",
                "port": int(os.environ.get("ANPR_GATE_IN_PORT", "5000")),
                "allowed_ips": [ip.strip() for ip in os.environ.get("ANPR_ALLOWED_IPS_IN", "").split(",") if ip.strip()] or ["*"],
                "source": f"rtsp://{rtsp_user_in}:{rtsp_pass_in}@192.168.110.64:554/Streaming/Channels/101",
                "roi": [0.10, 0.15, 0.90, 0.95],
                "fps_limit": 25,
                "auto_reconnect": True,
                "min_confidence": 0.70
            },
            "OUT": {
                "name": "Gate Keluar",
                "port": int(os.environ.get("ANPR_GATE_OUT_PORT", "5001")),
                "allowed_ips": [ip.strip() for ip in os.environ.get("ANPR_ALLOWED_IPS_OUT", "").split(",") if ip.strip()] or ["*"],
                "source": f"rtsp://{rtsp_user_out}:{rtsp_pass_out}@192.168.110.8:554/Streaming/Channels/101",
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
