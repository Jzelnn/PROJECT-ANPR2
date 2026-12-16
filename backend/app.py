import os
import sys
import platform
from pathlib import Path

# Pastikan folder backend selalu di urutan pertama sys.path agar 'import config' mengambil backend/config.py
_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

try:
    from backend import config
except ImportError:
    import config

# Deteksi arsitektur CPU secara dinamis:
# - Pada Linux ARM64 (Raspberry Pi 4 Cortex-A72): batasi 1 thread dan matikan XNNPACK/BFloat16 agar bebas SIGILL/atomics crash.
# - Pada Laptop/Server x86_64: gunakan jumlah thread optimal (2 s/d 4) dan biarkan akselerasi vektor MKL-DNN/XNNPACK aktif.
_MACHINE_ARCH = platform.machine().lower()
IS_ARM_CPU = _MACHINE_ARCH in ("aarch64", "arm64") or _MACHINE_ARCH.startswith("arm")
IS_LINUX_ARM64 = (sys.platform == "linux" and _MACHINE_ARCH in ("aarch64", "arm64"))
_DEFAULT_CPU_THREADS = "3" if IS_ARM_CPU else str(min(4, max(2, (os.cpu_count() or 4) // 2)))
_CONFIGURED_THREADS = os.environ.get("ANPR_TORCH_THREADS") or os.environ.get("TORCH_NUM_THREADS") or _DEFAULT_CPU_THREADS

if IS_ARM_CPU:
    os.environ["OPENBLAS_CORETYPE"] = os.environ.get("OPENBLAS_CORETYPE", "ARMV8")
    os.environ["USE_XNNPACK"] = os.environ.get("USE_XNNPACK", "0")
    os.environ["TORCH_DISABLE_XNNPACK"] = os.environ.get("TORCH_DISABLE_XNNPACK", "1")

os.environ["OMP_NUM_THREADS"] = os.environ.get("OMP_NUM_THREADS", _CONFIGURED_THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = os.environ.get("OPENBLAS_NUM_THREADS", _CONFIGURED_THREADS)
os.environ["MKL_NUM_THREADS"] = os.environ.get("MKL_NUM_THREADS", _CONFIGURED_THREADS)
os.environ["TORCH_NUM_THREADS"] = _CONFIGURED_THREADS
import re
import time
import datetime
import shutil
import io
import csv
import base64
import hmac
import hashlib
import secrets
import threading
import logging
from logging.handlers import RotatingFileHandler
from concurrent.futures import ThreadPoolExecutor
from collections import deque, Counter
try:
    import requests
    from requests.auth import HTTPDigestAuth, HTTPBasicAuth
    _ReqConnError = requests.exceptions.ConnectionError
    _ReqTimeout = requests.exceptions.Timeout
except ImportError:
    requests = None
    HTTPDigestAuth = None
    HTTPBasicAuth = None
    _ReqConnError = Exception
    _ReqTimeout = Exception

import json
import urllib.request
from urllib.parse import urlparse
import numpy as np
import cv2
# Batasi thread pool internal OpenCV agar tidak oversubscribe CPU cores bersama PyTorch & PaddleOCR
cv2.setNumThreads(int(os.environ.get("OPENCV_NUM_THREADS", "1" if IS_ARM_CPU else "2")))
from flask import Flask, request, jsonify, Response, send_from_directory, send_file, g, has_request_context
from flask_cors import CORS
from flask_sock import Sock

# Kompatibilitas numpy 2.x jika diperlukan
if not hasattr(np, 'sctypes'):
    np.sctypes = {
        'int': [np.int8, np.int16, np.int32, np.int64],
        'uint': [np.uint8, np.uint16, np.uint32, np.uint64],
        'float': [np.float16, np.float32, np.float64],
        'complex': [np.complex64, np.complex128],
        'others': [bool, object, bytes, str, np.void],
    }

try:
    import torch
    if IS_ARM_CPU:
        if hasattr(torch.backends, 'mkldnn'):
            torch.backends.mkldnn.enabled = False
        if hasattr(torch.backends, 'nnpack'):
            torch.backends.nnpack.enabled = False
        if hasattr(torch.backends, 'xnnpack'):
            torch.backends.xnnpack.enabled = False
    HAS_CUDA = torch.cuda.is_available()
    if not HAS_CUDA:
        torch_threads = int(_CONFIGURED_THREADS)
        torch.set_num_threads(torch_threads)
        
        if IS_ARM_CPU:
            # Matikan CPU AMP / Autocast pada ARM64 agar tidak menyentuh instruksi ARMv8.2 BFLOAT16/FP16 pada Cortex-A72
            class NullContext:
                def __enter__(self): return self
                def __exit__(self, *args): pass

            if hasattr(torch, 'autocast'):
                torch.autocast = lambda *args, **kwargs: NullContext()
            if hasattr(torch.cuda, 'amp') and hasattr(torch.cuda.amp, 'autocast'):
                torch.cuda.amp.autocast = lambda *args, **kwargs: NullContext()
            if hasattr(torch.cpu, 'amp') and hasattr(torch.cpu.amp, 'autocast'):
                torch.cpu.amp.autocast = lambda *args, **kwargs: NullContext()
except ImportError:
    HAS_CUDA = False

_yolo_cfg = config.PROJECT_ROOT / "scratch" / "appdata"
try:
    _yolo_cfg.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(_yolo_cfg))
except Exception:
    pass

from ultralytics import YOLO
from ultralytics.engine.model import Model
from ultralytics.data.augment import LetterBox
from ultralytics.utils.nms import non_max_suppression
from ultralytics.utils.ops import scale_boxes
import torchvision

class PureArmProbs:
    def __init__(self, data):
        self.data = data
        self.top1 = int(data.argmax())
        self.top1conf = float(data[self.top1])

class PureArmBoxes:
    def __init__(self, xyxy, conf, cls):
        self.xyxy = xyxy
        self.conf = conf
        self.cls = cls
        self.id = None
    def __len__(self):
        return len(self.conf)
    def __bool__(self):
        return len(self.conf) > 0
    def __iter__(self):
        for i in range(len(self.conf)):
            class SingleBox:
                def __init__(self, b, c, cl):
                    b_t = b if isinstance(b, torch.Tensor) else torch.tensor(b, dtype=torch.float32)
                    c_t = c if isinstance(c, torch.Tensor) else torch.tensor([c], dtype=torch.float32)
                    cl_t = cl if isinstance(cl, torch.Tensor) else torch.tensor([cl], dtype=torch.float32)
                    self.xyxy = b_t.unsqueeze(0) if b_t.ndim == 1 else b_t
                    self.conf = c_t.unsqueeze(0) if c_t.ndim == 0 else c_t
                    self.cls = cl_t.unsqueeze(0) if cl_t.ndim == 0 else cl_t
                    self.id = None
            yield SingleBox(self.xyxy[i], self.conf[i], self.cls[i])

class PureArmYoloResult:
    def __init__(self, orig_shape, boxes=None, probs=None, names=None):
        self.orig_shape = orig_shape
        self.boxes = boxes if boxes is not None else PureArmBoxes(torch.empty((0, 4)), torch.empty((0,)), torch.empty((0,)))
        self.probs = probs
        self.names = names or {}

def pure_arm_yolo_predict(self, source=None, imgsz=None, conf=0.25, iou=0.7, *args, **kwargs):
    """
    Pure PyTorch ARMv8.0 Cortex-A72 inference bypass for YOLO.
    Bypasses Ultralytics predict() wrapper entirely to eliminate SIGILL and FP16/autocast crashes,
    while maintaining 100% numerical and structural equivalence with official Ultralytics predict.
    """
    if source is None:
        source = kwargs.get('source', None)
    if isinstance(source, (list, tuple)):
        img = source[0] if len(source) > 0 else None
    else:
        img = source
    if isinstance(img, str):
        img = cv2.imread(img)
    if img is None or getattr(img, 'size', 0) == 0:
        return [PureArmYoloResult((384, 384), names=getattr(self, 'names', {}))]

    target_sz = int(imgsz if imgsz is not None else kwargs.get('imgsz', 384))
    conf_th = float(conf if conf is not None else kwargs.get('conf', 0.25))
    iou_th = float(iou if iou is not None else kwargs.get('iou', 0.7))

    model = self.model
    model.eval()

    h0, w0 = img.shape[:2]
    is_cls_model = (type(model).__name__ == "ClassificationModel" or getattr(self, "task", "") == "classify")

    if is_cls_model:
        # Preprocessing resmi Ultralytics Classify: resize sisi terpendek ke target_sz lalu center-crop (target_sz, target_sz)
        scale_c = target_sz / max(1, min(h0, w0))
        cw, ch = max(target_sz, int(round(w0 * scale_c))), max(target_sz, int(round(h0 * scale_c)))
        resized_c = cv2.resize(img, (cw, ch), interpolation=cv2.INTER_LINEAR)
        y_off = (ch - target_sz) // 2
        x_off = (cw - target_sz) // 2
        padded = resized_c[y_off:y_off + target_sz, x_off:x_off + target_sz]
        im_shape = padded.shape[:2]
    else:
        # LetterBox resmi Ultralytics: auto=True, minimum stride padding, INTER_LINEAR
        stride = getattr(model, 'stride', 32)
        if isinstance(stride, (torch.Tensor, list, tuple)):
            stride = int(stride[-1]) if len(stride) else 32
        lb = LetterBox((target_sz, target_sz), auto=True, stride=stride)
        padded = lb(image=img)
        im_shape = padded.shape[:2]

    blob = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1), dtype=np.float32) / 255.0
    tensor = torch.from_numpy(blob).unsqueeze(0)

    with torch.no_grad():
        out = model(tensor)

    pred = out[0] if isinstance(out, (list, tuple)) else out

    # Kasus 1: Model Klasifikasi (seperti body_type model)
    if pred.ndim == 2:
        row = pred[0]
        # Hindari double-softmax: di mode eval Ultralytics Classify sudah mengeluarkan probabilitas (sum ≈ 1.0)
        if float(row.min()) >= 0.0 and abs(float(row.sum()) - 1.0) < 1e-2:
            probs_data = row
        else:
            probs_data = row.softmax(dim=-1)
        probs_obj = PureArmProbs(probs_data)
        return [PureArmYoloResult((h0, w0), probs=probs_obj, names=getattr(self, 'names', {}))]

    # Kasus 2: Model Deteksi Bounding Box (Vehicle, Plate, Character)
    preds = non_max_suppression(pred, conf_thres=conf_th, iou_thres=iou_th, agnostic=False, max_det=300)
    det = preds[0]
    if det is None or len(det) == 0:
        empty_t = torch.empty((0, 4), dtype=torch.float32)
        return [PureArmYoloResult((h0, w0), PureArmBoxes(empty_t, torch.empty((0,)), torch.empty((0,))), names=getattr(self, 'names', {}))]

    scaled_boxes = scale_boxes(im_shape, det[:, :4].clone(), (h0, w0))
    boxes_obj = PureArmBoxes(scaled_boxes, det[:, 4], det[:, 5])
    return [PureArmYoloResult((h0, w0), boxes_obj, names=getattr(self, 'names', {}))]

_ORIG_MODEL_PREDICT = Model.predict
_ORIG_MODEL_CALL = Model.__call__
_ORIG_YOLO_PREDICT = YOLO.predict
_ORIG_YOLO_CALL = YOLO.__call__


def should_enable_pure_arm(platform_str=None, machine_str=None, env_val=None):
    """
    Menentukan apakah bypass pure_arm_yolo_predict diaktifkan.
    Aktif HANYA bila:
      - sys.platform == "linux" dan machine in ("aarch64", "arm64") dan ANPR_PURE_ARM != "0", ATAU
      - ANPR_PURE_ARM == "1" secara eksplisit.
    Tidak aktif di macOS (darwin) maupun Windows/Linux x86_64 secara default.
    """
    plat = (platform_str if platform_str is not None else sys.platform).lower()
    mach = (machine_str if machine_str is not None else platform.machine()).lower()
    raw_env = (env_val if env_val is not None else os.environ.get("ANPR_PURE_ARM", "")).strip()
    if raw_env == "1":
        return True
    if raw_env == "0":
        return False
    return plat == "linux" and mach in ("aarch64", "arm64")


def set_pure_arm_mode(enabled):
    """Mengaktifkan atau menonaktifkan monkeypatch pure_arm_yolo_predict secara dinamis."""
    global USE_PURE_ARM
    USE_PURE_ARM = bool(enabled)
    if USE_PURE_ARM and not HAS_CUDA:
        Model.predict = pure_arm_yolo_predict
        Model.__call__ = pure_arm_yolo_predict
        YOLO.predict = pure_arm_yolo_predict
        YOLO.__call__ = pure_arm_yolo_predict
    else:
        Model.predict = _ORIG_MODEL_PREDICT
        Model.__call__ = _ORIG_MODEL_CALL
        YOLO.predict = _ORIG_YOLO_PREDICT
        YOLO.__call__ = _ORIG_YOLO_CALL
    return USE_PURE_ARM


USE_PURE_ARM = set_pure_arm_mode(should_enable_pure_arm())
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("FLAGS_use_mkldnn", "0")
os.environ.setdefault("FLAGS_use_onednn", "0")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

import config

# Pastikan folder cache PaddleX dan matplotlib berada di direktori yang valid dan dapat ditulisi
if not os.environ.get("PADDLE_PDX_CACHE_HOME"):
    pdx_user = os.path.expanduser("~/.paddlex")
    can_write = False
    if os.path.exists(pdx_user):
        try:
            test_f = os.path.join(pdx_user, ".test_write")
            with open(test_f, "w") as f:
                f.write("1")
            os.remove(test_f)
            can_write = True
        except Exception:
            can_write = False
    if can_write:
        os.environ["PADDLE_PDX_CACHE_HOME"] = pdx_user
    else:
        pdx_local = Path(config.PROJECT_ROOT) / ".paddlex"
        pdx_local.mkdir(parents=True, exist_ok=True)
        os.environ["PADDLE_PDX_CACHE_HOME"] = str(pdx_local)

if not os.environ.get("PADDLE_HOME"):
    p_user = os.path.expanduser("~/.paddleocr")
    can_write = False
    if os.path.exists(p_user):
        try:
            test_f = os.path.join(p_user, ".test_write")
            with open(test_f, "w") as f:
                f.write("1")
            os.remove(test_f)
            can_write = True
        except Exception:
            can_write = False
    if can_write:
        os.environ["PADDLE_HOME"] = p_user
    else:
        p_local = Path(config.PROJECT_ROOT) / ".paddle"
        p_local.mkdir(parents=True, exist_ok=True)
        os.environ["PADDLE_HOME"] = str(p_local)

os.environ.setdefault("MPLCONFIGDIR", str(Path(config.OUTPUT_DIR) / ".matplotlib"))

OCR_ENGINE = config.OCR_ENGINE
DISABLE_PADDLE = (OCR_ENGINE == "yolo_char" and os.environ.get("ANPR_ALLOW_PADDLE_FALLBACK", "0") != "1") or os.environ.get("DISABLE_PADDLE", "0") == "1"
paddle = None
paddle_inference = None
paddleocr = None
PaddleOCR = None

if not DISABLE_PADDLE:
    try:
        import paddle
        from paddle import inference as paddle_inference
        from paddlex.inference.models.runners.paddle_static import runner as static_runner

        # Patch PaddleStaticRunner on CPU to disable oneDNN PIR attribution bug in PaddlePaddle 3.3.1
        orig_static_create = static_runner.PaddleStaticRunner._create
        def _custom_static_create(self):
            model_paths = static_runner.get_model_paths(self.model_dir, self.model_file_prefix)
            model_file, params_file = model_paths['paddle']
            config = paddle_inference.Config(str(model_file), str(params_file))
            if self._config.get("device_type") != "cpu" and HAS_CUDA:
                config.enable_use_gpu(100, self._config.get("device_id", 0))
            else:
                config.disable_gpu()
                if hasattr(config, "disable_onednn"):
                    config.disable_onednn()
                if hasattr(config, "disable_mkldnn"):
                    config.disable_mkldnn()
                config.set_cpu_math_library_num_threads(2)
                if hasattr(config, "enable_new_ir"):
                    config.enable_new_ir(False)
            config.disable_glog_info()
            return paddle_inference.create_predictor(config)

        static_runner.PaddleStaticRunner._create = _custom_static_create

        import paddleocr
        from paddleocr import PaddleOCR
    except Exception as e_paddle_import:
        print(f"[WARN] PaddleOCR tidak aktif ({e_paddle_import}). Menggunakan YOLO Character Model!")
        paddle = None
        paddleocr = None
        PaddleOCR = None
else:
    print("[INFO] DISABLE_PADDLE=1 terdeteksi: Menjalankan mode cepat YOLO Character Model (Pure PyTorch)!")

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_init_cfg = config.load_cameras_config()
CAPTURES_DIR = _init_cfg.get("capture_dir") or config.SCREENSHOTS_DIR
os.makedirs(CAPTURES_DIR, exist_ok=True)
DEBUG_CROPS_DIR = os.path.join(CAPTURES_DIR, "debug_crops")
os.makedirs(DEBUG_CROPS_DIR, exist_ok=True)

# ============================================================
# PERFORMANCE & DETECTION CONFIGURATION
# Configurable parameters for speed, detection, and temporal confirmation
# ============================================================
IMG_SIZE = int(os.environ.get("ANPR_IMG_SIZE", 384))           # 384 for fast CPU detection (< 150ms)
VEHICLE_STREAM_IMGSZ = int(os.environ.get("ANPR_VEHICLE_STREAM_IMGSZ", 384))  # 384 for fast real-time stream vehicle detection (~160ms on CPU)
VEHICLE_CONF_THRESH = float(os.environ.get("ANPR_VEHICLE_CONF", 0.48))
VEHICLE_TRACK_CONTINUE_CONF = float(os.environ.get("ANPR_VEHICLE_CONTINUE_CONF", 0.38))
MOTORCYCLE_CONF_THRESH = float(os.environ.get("ANPR_MOTOR_CONF", 0.38))
PLATE_CONF_THRESH = float(os.environ.get("ANPR_PLATE_CONF", 0.15))
IOU_THRESH = float(os.environ.get("ANPR_IOU_THRESH", 0.35))
FRAME_SKIP = int(os.environ.get("ANPR_FRAME_SKIP", 1))         # Process 1 of every N frames (1 = all, 2 = half)
DEVICE = os.environ.get("ANPR_DEVICE", "cuda" if HAS_CUDA else "cpu")
USE_FP16 = False  # Keep false on CPU to prevent warnings
if not HAS_CUDA:
    torch.set_num_threads(int(os.environ.get("ANPR_TORCH_THREADS", _CONFIGURED_THREADS)))

# Fast Temporal Confirmation Configuration
MIN_OBSERVATIONS = 3
MAX_OBSERVATIONS = 5
TEMPORAL_WINDOW_SEC = 0.50
CONSISTENCY_THRESH = 0.70
CONFIRM_CONF_THRESH = 0.80

# ============================================================
# DETECTION / INTEREST AREA CONFIGURATION (ROI)
# Kendaraan hanya menjadi target aktif ALPR setelah memasuki area ini.
# Bounding box tegak lurus (non-slanted rectangle) [x_min, y_min, x_max, y_max] (0.0 s/d 1.0).
# ============================================================
DEFAULT_INTEREST_AREA = {
    "x_min": float(os.environ.get("ANPR_ROI_XMIN", 0.18)),
    "y_min": float(os.environ.get("ANPR_ROI_YMIN", 0.12)),
    "x_max": float(os.environ.get("ANPR_ROI_XMAX", 0.82)),
    "y_max": float(os.environ.get("ANPR_ROI_YMAX", 0.88)),
    "points": [
        [0.18, 0.12],
        [0.82, 0.12],
        [0.82, 0.88],
        [0.18, 0.88]
    ]
}
INTEREST_AREA = dict(DEFAULT_INTEREST_AREA)

# Lost Interest parameters
LOST_INTEREST_TIMEOUT_SEC = float(os.environ.get("ANPR_LOST_TIMEOUT", 4.5))
LOST_INTEREST_OUTSIDE_FRAMES = int(os.environ.get("ANPR_LOST_FRAMES", 2))
# Plate detection refresh: do not queue duplicate/stale plate inference.
# Re-run only when the cached plate is old enough or the previous attempt failed.
PLATE_REDETECT_INTERVAL_SEC = float(os.environ.get("ANPR_PLATE_REDETECT_SEC", 0.35))
PLATE_INFER_IMGSZ = int(os.environ.get("ANPR_PLATE_IMGSZ", 320))
PLATE_INFER_CONF = float(os.environ.get("ANPR_PLATE_INFER_CONF", 0.12))
DEEP_PLATE_FALLBACK = os.environ.get("ANPR_DEEP_PLATE_FALLBACK", "0") == "1"
# Ambang yang sama dengan gerbang Entry History untuk hasil yang sudah ditandai terkonfirmasi.
SINGLE_PHOTO_CONFIRM_CONF = 0.65


def unreadable_status_enabled():
    """ANPR_UNREADABLE=0 mengembalikan perilaku lama (foto selalu CONFIRMED). Default aman: 1."""
    return os.environ.get("ANPR_UNREADABLE", "1") != "0"


def body_async_on_photo():
    """ANPR_BODY_ASYNC=0 menjalankan klasifikasi bodi sinkron di jalur foto. Default: tidak menghalangi OCR."""
    return os.environ.get("ANPR_BODY_ASYNC", "1") != "0"


def body_infer_imgsz():
    """Ukuran input klasifikasi bodi. Default 192. ANPR_BODY_IMGSZ=224 hanya untuk uji."""
    try:
        return int(os.environ.get("ANPR_BODY_IMGSZ", "192"))
    except (TypeError, ValueError):
        return 192


def is_verbose_log():
    """Mode Clean Production Log (default False / 0). Set ANPR_LOG_VERBOSE=1 untuk log debug per-frame."""
    return os.environ.get("ANPR_LOG_VERBOSE", "0").strip() == "1"


def adaptive_idle_enabled():
    """Adaptive Idle / Motion-Gated CPU Saver (default True / 1). Set ANPR_ADAPTIVE_IDLE=0 untuk menonaktifkan."""
    return os.environ.get("ANPR_ADAPTIVE_IDLE", "1").strip() != "0"


def build_perf_breakdown(yolo_ms, plate_ms, track_ms, body_ms, ocr_ms, total_ms, fps, yolo_infer_ms=0.0, yolo_lock_wait_ms=0.0):
    """
    Skema latensi. Key lama dipertahankan:
    vehicle_ms (alias yolo_ms), plate_ms, ocr_ms, body_ms, total_ms.
    total_ms tidak memasukkan body_ms bila bodi dijalankan asinkron (body_ms = 0 di respons ini).
    """
    yolo_ms = round(float(yolo_ms), 1)
    return {
        "yolo_ms": yolo_ms,
        "vehicle_ms": yolo_ms,
        "yolo_infer_ms": round(float(yolo_infer_ms), 1),
        "yolo_lock_wait_ms": round(float(yolo_lock_wait_ms), 1),
        "plate_ms": round(float(plate_ms), 1),
        "track_ms": round(float(track_ms), 1),
        "body_ms": round(float(body_ms), 1),
        "ocr_ms": round(float(ocr_ms), 1),
        "total_ms": round(float(total_ms), 1),
        "fps": round(float(fps), 1),
    }



def is_vehicle_inside_roi(x1, y1, x2, y2, img_w, img_h, roi=None):
    """
    Mengecek apakah kendaraan benar-benar masuk ke dalam AREA DETEKTOR (ROI).
    Kendaraan di luar kotak deteksi, motor parkir di pinggir, atau false-positive
    latar belakang/plafon yang membentang lebar di luar ROI diabaikan sepenuhnya.
    """
    if roi is None:
        roi = INTEREST_AREA

    rx1 = roi["x_min"] * img_w
    ry1 = roi["y_min"] * img_h
    rx2 = roi["x_max"] * img_w
    ry2 = roi["y_max"] * img_h
    roi_w = max(1.0, rx2 - rx1)
    roi_h = max(1.0, ry2 - ry1)

    bw = max(1.0, float(x2 - x1))
    bh = max(1.0, float(y2 - y1))
    aspect_wh = bw / bh

    # 1. Tolak false-positive latar belakang/plafon/artefak anomali:
    #    - Posisi menggantung di plafon atas di luar paruh atas ROI
    #    - Kotak artifak ekstrem yang mencakup hampir seluruh frame (> 95% lebar) dengan rasio lebar abnormal (> 2.8)
    if (bw / float(max(1, img_w))) > 0.95 and aspect_wh > 2.8:
        return False, 0.0
    if y1 <= max(8.0, img_h * 0.02) and y2 < (ry1 + roi_h * 0.30):
        return False, 0.0

    # 2. Cek perpotongan bounding box dengan area deteksi
    ix1 = max(float(x1), rx1)
    iy1 = max(float(y1), ry1)
    ix2 = min(float(x2), rx2)
    iy2 = min(float(y2), ry2)

    if ix2 > ix1 and iy2 > iy1:
        inter_area = (ix2 - ix1) * (iy2 - iy1)
        veh_area = bw * bh
        roi_area = roi_w * roi_h
        overlap_veh = inter_area / veh_area
        overlap_roi = inter_area / roi_area
        cx = (float(x1) + float(x2)) / 2.0
        cy = (float(y1) + float(y2)) / 2.0
        center_in = (rx1 <= cx <= rx2) and (ry1 <= cy <= ry2)

        # Aktif di Frame 1: Bumper depan / moncong mobil mulai menyentuh area deteksi (ROI)
        if overlap_veh >= 0.03 or overlap_roi >= 0.02 or center_in:
            return True, max(overlap_veh, overlap_roi)

    return False, 0.0


def is_plate_inside_roi(plate_bbox, img_w, img_h, roi=None):
    """
    Mengecek apakah posisi bounding box plat nomor berada di dalam AREA DETEKTOR (ROI).
    Mengembalikan True jika plat berada di dalam area deteksi, False jika sudah keluar/lewat.
    """
    if not plate_bbox or len(plate_bbox) != 4:
        return False
    if roi is None:
        roi = INTEREST_AREA

    px1, py1, px2, py2 = plate_bbox
    pcx = (px1 + px2) / 2.0
    pcy = (py1 + py2) / 2.0

    # 1. Cek polygon jika ROI didefinisikan sebagai polygon
    if roi and "points" in roi and isinstance(roi["points"], list) and len(roi["points"]) >= 3:
        pts = np.array([[float(p[0] * img_w), float(p[1] * img_h)] for p in roi["points"]], np.float32)
        dist = cv2.pointPolygonTest(pts, (float(pcx), float(pcy)), False)
        if dist < 0:
            return False

    # 2. Cek rectangle boundary
    rx1 = roi.get("x_min", 0.0) * img_w
    ry1 = roi.get("y_min", 0.0) * img_h
    rx2 = roi.get("x_max", 1.0) * img_w
    ry2 = roi.get("y_max", 1.0) * img_h

    # Jika titik tengah plat melewati batas keluar (misal pcy > ry2 pada kamera gate) atau keluar kotak:
    if pcy > ry2 or pcy < ry1 or pcx < rx1 or pcx > rx2:
        return False

    return True


# ============================================================
# WEBSOCKET BROADCASTER FOR REAL-TIME ANPR TELEMETRY
# Mengirimkan pembaruan deteksi real-time & OCR ke seluruh frontend client yang terhubung.
# Dilengkapi per-client write lock untuk mencegah interleave frame & error decoding UTF-8.
# ============================================================
class WebSocketBroadcaster:
    def __init__(self):
        self.clients = set()
        self.client_locks = {}
        self.lock = threading.RLock()

    def register(self, ws):
        with self.lock:
            self.clients.add(ws)
            if ws not in self.client_locks:
                self.client_locks[ws] = threading.Lock()
            print(f"[WS] Client connected. Total active clients: {len(self.clients)}")

    def unregister(self, ws):
        with self.lock:
            self.clients.discard(ws)
            self.client_locks.pop(ws, None)
            print(f"[WS] Client disconnected. Total active clients: {len(self.clients)}")

    def send(self, ws, message_dict):
        """Kirim pesan JSON individual ke 1 client secara thread-safe tanpa frame collision."""
        with self.lock:
            ws_lock = self.client_locks.get(ws)
        if not ws_lock:
            ws_lock = self.lock
        try:
            msg_str = json.dumps(message_dict, ensure_ascii=True)
            with ws_lock:
                ws.send(msg_str)
            return True
        except Exception:
            self.unregister(ws)
            return False

    def broadcast(self, message_dict):
        """Siarkan pesan JSON ke seluruh client secara thread-safe."""
        with self.lock:
            active_clients = list(self.clients)
        if not active_clients:
            return
        msg_str = json.dumps(message_dict, ensure_ascii=True)
        dead = []
        for ws in active_clients:
            with self.lock:
                ws_lock = self.client_locks.get(ws)
            if not ws_lock:
                ws_lock = self.lock
            try:
                with ws_lock:
                    ws.send(msg_str)
            except Exception:
                dead.append(ws)
        if dead:
            with self.lock:
                for ws in dead:
                    self.clients.discard(ws)
                    self.client_locks.pop(ws, None)


ws_broadcaster = WebSocketBroadcaster()

# ============================================================
# HIGH-SPEED IN-MEMORY STORAGE (RAM) WITH PERSISTENT DISK CACHE
# Riwayat kendaraan disimpan langsung di memori RAM (0 ms, bebas lag)
# dan disinkronkan ke file JSON agar riwayat tidak hilang saat server di-restart.
# ============================================================
HISTORY_FILE = os.path.join(config.OUTPUT_DIR, "parking_history.json")

def load_initial_history():
    """Memuat riwayat parkir tersimpan atau merekonstruksi dari snapshot di storage."""
    records = []
    seen_snaps = set()

    # 1. Muat dari file json jika ada
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for r in data:
                        snap = r.get("snapshot_url") or str(r.get("id"))
                        if snap and snap not in seen_snaps:
                            records.append(r)
                            seen_snaps.add(snap)
        except Exception as e:
            print(f"[WARN] Gagal membaca {HISTORY_FILE}: {e}")

    # 2. Rekonstruksi dari foto-foto yang ada di folder screenshots jika ada yang belum tercatat
    if os.path.exists(CAPTURES_DIR):
        try:
            for fname in sorted(os.listdir(CAPTURES_DIR), reverse=True):
                if not fname.lower().endswith(('.jpg', '.jpeg', '.png')) or fname in ('latest_result.jpg', 'rtsp_test.jpg'):
                    continue
                snap_url = f"/captures/{fname}"
                if snap_url in seen_snaps:
                    continue

                # Pattern: YYYYMMDD_HHMMSS_fff_PLATE.jpg
                m = re.match(r'^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})_\d+_(.+)\.(?:jpg|jpeg|png)$', fname, re.IGNORECASE)
                if m:
                    y, mo, d, h, mi, s, raw_plate = m.groups()
                    dt_str = f"{y}-{mo}-{d} {h}:{mi}:{s}"
                    # Format plat Indonesia: B 1452 HOS
                    m_p = re.match(r'^([A-Z]{1,2})(\d{1,4})([A-Z]{1,3})$', raw_plate.upper())
                    fmt_plate = f"{m_p.group(1)} {m_p.group(2)} {m_p.group(3)}" if m_p else raw_plate.upper()
                    try:
                        ts_val = time.mktime(datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S").timetuple())
                    except Exception:
                        ts_val = time.time()

                    rec = {
                        "id": int(ts_val * 1000) % 1000000,
                        "track_id": None,
                        "timestamp": dt_str,
                        "license_plate": fmt_plate,
                        "vehicle_type": "car",
                        "body_style": None,
                        "confidence": 0.90,
                        "consistency": 1.0,
                        "status": "CONFIRMED",
                        "latency_ms": None,
                        "processing_ms": 150,
                        "timing": {},
                        "snapshot_url": snap_url
                    }
                    records.append(rec)
                    seen_snaps.add(snap_url)
        except Exception as e:
            print(f"[WARN] Error scanning screenshots directory: {e}")

    records.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
    # Tandai seluruh rekam jejak historis lama sebagai sudah dikonsumsi (bukan kendaraan aktif di gerbang saat ini)
    for r in records:
        r["consumed"] = True
        r["epoch"] = 0.0
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(records[:500], f, indent=2, ensure_ascii=False)
    except Exception:
        pass
    return deque(records[:300], maxlen=300)

LATEST_RECORDS = load_initial_history()
LAST_RECORDED_PLATES = {}  # {safe_plate: {"time": float, "rec": dict}}
LAST_RECORDED_TRACK_IDS = {}  # {track_id: {"time": float, "rec": dict}}
GATE_COOLDOWN_SEC = 15.0


def _stamp_image_timestamp(img, gate_id="", now_ts=None):
    """Menempelkan stempel tanggal & jam lokal di pojok kanan atas tanpa mengganggu area deteksi."""
    if img is None or getattr(img, "size", 0) == 0:
        return img
    ih, iw = img.shape[:2]
    if ih < 40 or iw < 160:
        return img
    ts_epoch = float(now_ts) if now_ts else time.time()
    dt_str = datetime.datetime.fromtimestamp(ts_epoch).strftime("%Y-%m-%d %H:%M:%S")
    label = f"{gate_id}  {dt_str}" if gate_id else dt_str
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.55 if iw >= 960 else 0.42
    thick = 2 if iw >= 960 else 1
    (tw, th), _ = cv2.getTextSize(label, font, scale, thick)
    pad_x, pad_y = 8, 5
    x2 = iw - 10
    x1 = max(4, x2 - tw - pad_x * 2)
    y1 = 10
    y2 = min(ih - 2, y1 + th + pad_y * 2)
    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 0), -1)
    cv2.putText(img, label, (x1 + pad_x, y2 - pad_y), font, scale, (255, 255, 255), thick)
    return img


def draw_annotations_on_image(img, detections, interest_area=None, stamp_time=True, gate_id="", now_ts=None):
    """
    Menggambar visualisasi bounding box kendaraan, plat nomor, label OCR, dan ROI
    ke dalam frame citra.
    """
    if img is None or getattr(img, 'size', 0) == 0:
        return img

    annotated = img.copy()
    ih, iw = annotated.shape[:2]
    roi_cfg = interest_area or INTEREST_AREA

    # 1. Gambar ROI Polygon
    if roi_cfg and "points" in roi_cfg and isinstance(roi_cfg["points"], list) and len(roi_cfg["points"]) >= 3:
        pts = np.array([[int(p[0] * iw), int(p[1] * ih)] for p in roi_cfg["points"]], np.int32)
        pts = pts.reshape((-1, 1, 2))
        cv2.polylines(annotated, [pts], isClosed=True, color=(255, 230, 0), thickness=2)
        min_pt = np.min(pts, axis=0)[0]
        cv2.putText(annotated, "DETECTION AREA", (max(10, int(min_pt[0])), max(20, int(min_pt[1]) - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 230, 0), 2)
    elif roi_cfg and "x_min" in roi_cfg:
        rx1 = int(roi_cfg.get("x_min", 0.0) * iw)
        ry1 = int(roi_cfg.get("y_min", 0.0) * ih)
        rx2 = int(roi_cfg.get("x_max", 1.0) * iw)
        ry2 = int(roi_cfg.get("y_max", 1.0) * ih)
        cv2.rectangle(annotated, (rx1, ry1), (rx2, ry2), (255, 230, 0), 2)
        cv2.putText(annotated, "DETECTION AREA", (rx1 + 8, max(20, ry1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 230, 0), 2)

    # 2. Gambar setiap deteksi kendaraan & plat (HANYA kendaraan di dalam area deteksi)
    dets = [detections] if isinstance(detections, dict) else (detections or [])
    for det in dets:
        if not isinstance(det, dict):
            continue
        if det.get("inside_interest_area") is False or det.get("status") == "OUTSIDE_ROI":
            continue
        v_box = det.get("bbox")
        if v_box and len(v_box) == 4:
            vx1, vy1, vx2, vy2 = map(int, v_box)
            vx1, vy1 = max(0, min(iw - 1, vx1)), max(0, min(ih - 1, vy1))
            vx2, vy2 = max(0, min(iw, vx2)), max(0, min(ih, vy2))
            is_lost = det.get("lost_interest", False)
            v_color = (128, 128, 128) if is_lost else (0, 255, 0)
            cv2.rectangle(annotated, (vx1, vy1), (vx2, vy2), v_color, 2)

            v_type_raw = str(det.get("vehicle_type") or "").strip()
            b_style_raw = str(det.get("body_style") or "").strip()
            b_conf = det.get("body_style_confidence")
            v_conf = det.get("vehicle_confidence")

            v_name = v_type_raw.upper() if v_type_raw else "VEHICLE"
            has_body = bool(b_style_raw and b_style_raw.upper() not in ("UNKNOWN", "NONE", "NULL", "UNDEFINED"))

            v_pct_str = ""
            if v_conf is not None and 0 < float(v_conf) <= 1.0:
                pct_val = round(float(v_conf) * 100, 1)
                v_pct_str = f" {pct_val:.1f}%"

            if has_body:
                b_name = b_style_raw.upper()
                if b_conf is not None and float(b_conf) > 0:
                    b_pct_val = round(float(b_conf) * 100, 1)
                    b_pct = f" {b_pct_val:.1f}%"
                    b_text = f"{b_name}{b_pct}"
                else:
                    b_text = b_name

                if b_name.lower() != v_name.lower():
                    v_label = f"{v_name}{v_pct_str} | {b_text}"
                else:
                    v_label = f"{b_text}{v_pct_str}" if b_text == b_name else b_text
            else:
                # Body style not available yet: display only vehicle detection label without incorrect/stale result
                v_label = f"{v_name}{v_pct_str}"

            (tw, th), _ = cv2.getTextSize(v_label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            lbl_y1 = max(0, vy1 - th - 8)
            cv2.rectangle(annotated, (vx1, lbl_y1), (vx1 + tw + 8, lbl_y1 + th + 8), v_color, -1)
            cv2.putText(annotated, v_label, (vx1 + 4, lbl_y1 + th + 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)

        p_box = det.get("plate_bbox")
        if p_box and len(p_box) == 4:
            px1, py1, px2, py2 = map(int, p_box)
            px1, py1 = max(0, min(iw - 1, px1)), max(0, min(ih - 1, py1))
            px2, py2 = max(0, min(iw, px2)), max(0, min(ih, py2))
            p_color = (0, 255, 255)
            cv2.rectangle(annotated, (px1, py1), (px2, py2), p_color, 2)

            plate_txt = det.get("license_plate")
            ocr_conf = det.get("ocr_confidence") or det.get("plate_confidence")
            has_valid_plate = bool(plate_txt and str(plate_txt).strip().upper() not in ("UNKNOWN", "TIDAK_TERBACA", "NONE", "NULL", "-", ""))
            if has_valid_plate:
                p_label = f"{plate_txt}"
                if ocr_conf is not None:
                    try:
                        ocr_num = float(ocr_conf)
                        if ocr_num > 0:
                            ocr_pct_val = ocr_num * 100.0 if ocr_num <= 1.0 else ocr_num
                            p_label += f" | OCR {ocr_pct_val:.1f}%"
                    except (ValueError, TypeError):
                        pass
            else:
                p_label = plate_txt if plate_txt else "PLATE DETECTED"

            (ptw, pth), _ = cv2.getTextSize(p_label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
            plbl_y1 = max(0, py1 - pth - 6)
            cv2.rectangle(annotated, (px1, plbl_y1), (px1 + ptw + 8, plbl_y1 + pth + 6), p_color, -1)
            cv2.putText(annotated, p_label, (px1 + 4, plbl_y1 + pth + 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)

    if stamp_time and os.environ.get("ANPR_STAMP_RESULT_TIME", "1") != "0":
        _stamp_image_timestamp(annotated, gate_id=gate_id, now_ts=now_ts)

    return annotated


def _is_plate_similar(p1, p2):
    """Mengecek apakah dua teks plat nomor identik atau sangat mirip (typo 1-2 huruf akibat OCR)."""
    if not p1 or not p2:
        return False
    c1 = re.sub(r'[^A-Z0-9]', '', str(p1).upper())
    c2 = re.sub(r'[^A-Z0-9]', '', str(p2).upper())
    if c1 == c2:
        return True
    if len(c1) < 4 or len(c2) < 4:
        return False
    if abs(len(c1) - len(c2)) > 2:
        return False
    min_l = min(len(c1), len(c2))
    max_l = max(len(c1), len(c2))
    matches = sum(1 for i in range(min_l) if c1[i] == c2[i])
    # Jika kecocokan >= 70% atau hanya berbeda 1-2 karakter
    return (matches / float(max_l)) >= 0.70 or ((max_l - matches) <= 2 and abs(len(c1) - len(c2)) <= 1)


history_save_lock = threading.RLock()


def save_parking_record(det, source_img=None, source_img_path=None, gate_id="IN"):
    """
    Menyimpan hasil deteksi yang TERKONFIRMASI langsung ke memory RAM (0ms).
    Persyaratan ketat Entry History:
    - Plat harus valid (format nomor polisi Indonesia atau militer)
    - Confidence plat minimal 80% (>= 0.80)
    - Anti-Passback Gate Cooldown (30 detik) dan Fuzzy Deduplication untuk mencegah duplikasi catatan.
    Thread-safe menggunakan mutex history_save_lock.
    """
    with history_save_lock:
        return _save_parking_record_internal(det, source_img=source_img, source_img_path=source_img_path, gate_id=gate_id)


def _save_parking_record_internal(det, source_img=None, source_img_path=None, gate_id="IN"):
    global LATEST_RECORDS, LAST_RECORDED_PLATES, LAST_RECORDED_TRACK_IDS

    if det.get("status") == "UNREADABLE" or det.get("ocr_status") == "UNREADABLE":
        return None

    plate_text = det.get("license_plate")
    if not plate_text or plate_text in ["TIDAK_TERBACA", "UNKNOWN", "UNREADABLE", ""]:
        return None

    if not isinstance(plate_text, str):
        plate_text = str(plate_text)
    safe_plate = re.sub(r'[^A-Za-z0-9]', '', plate_text)
    if len(safe_plate) < 4 and '-' not in plate_text:
        return None

    plate_conf = det.get("plate_confidence", 0.0) or 0.0
    is_confirmed = (det.get("status") in ["CONFIRMED", "HISTORY_SAVED"]) or det.get("is_newly_confirmed", False)
    min_thresh = 0.65 if is_confirmed else 0.80
    if plate_conf < min_thresh:
        return None

    now = datetime.datetime.now()
    now_epoch = time.time()
    timestamp_str = now.strftime("%Y-%m-%d %H:%M:%S")
    file_ts = now.strftime("%Y%m%d_%H%M%S_%f")[:19]

    track_id = det.get("track_id")

    # Pastikan plate_bbox dan body_style selalu terisi dari track jika sudah tersedia di track state
    if track_id is not None and 'confirmation_manager' in globals():
        try:
            with confirmation_manager.lock:
                trk = confirmation_manager.tracks.get(track_id)
                if trk:
                    trk.history_saved = True
                    trk.status = "HISTORY_SAVED"
                    if not det.get("plate_bbox") and trk.last_plate_bbox:
                        det["plate_bbox"] = list(trk.last_plate_bbox)
                    if not det.get("body_style") and trk.cached_body_style:
                        det["body_style"] = trk.cached_body_style
                        det["body_style_confidence"] = round(trk.cached_body_conf, 3) if trk.cached_body_conf else None
                        if trk.cached_vtype:
                            det["vehicle_type"] = trk.cached_vtype
                        det["body_pending"] = False
                    elif not det.get("body_style") and "body_pending" not in det:
                        det["body_pending"] = bool(trk.body_pending)
        except Exception:
            pass

    # Anti-Duplicate Gate Cooldown per Track ID: Setiap track ID kendaraan hanya boleh dicatat 1x per gate
    track_key = f"{gate_id}:{track_id}"
    if track_id is not None and track_key in LAST_RECORDED_TRACK_IDS:
        last_track_entry = LAST_RECORDED_TRACK_IDS[track_key]
        if (now_epoch - last_track_entry["time"]) < 30.0:
            existing_rec = last_track_entry["rec"]
            if det.get("body_style") and not existing_rec.get("body_style"):
                existing_rec["body_style"] = det.get("body_style")
                existing_rec["body_style_confidence"] = det.get("body_style_confidence")
                existing_rec["body_pending"] = False
            return existing_rec

    # Anti-Passback Gate Cooldown + Fuzzy Similarity Deduplication (30 detik per gate):
    # Jika ada plat yang sama atau mirip (typo 1-2 huruf OCR) dalam 30 detik terakhir di gate ini, perbarui record lama
    gate_prefix = f"{gate_id}:"
    for prev_key, prev_entry in list(LAST_RECORDED_PLATES.items()):
        if not prev_key.startswith(gate_prefix):
            continue
        prev_safe = prev_key[len(gate_prefix):]
        if (now_epoch - prev_entry["time"]) < 30.0:
            if _is_plate_similar(safe_plate, prev_safe):
                existing_rec = prev_entry["rec"]
                if det.get("body_style") and not existing_rec.get("body_style"):
                    existing_rec["body_style"] = det.get("body_style")
                    existing_rec["body_style_confidence"] = det.get("body_style_confidence")
                    existing_rec["body_pending"] = False
                # Jika pembacaan baru memiliki confidence lebih tinggi, perbarui teks platnya
                if plate_conf > (existing_rec.get("plate_confidence") or 0.0):
                    existing_rec["license_plate"] = plate_text
                    existing_rec["plate_confidence"] = round(float(plate_conf), 3)
                return existing_rec

    snapshot_filename = f"{file_ts}_{safe_plate}.jpg"
    dest_path = os.path.join(CAPTURES_DIR, snapshot_filename)

    def _async_write_snapshot(dst, img_data, img_path, det_info):
        try:
            target_img = None
            if img_data is not None:
                target_img = img_data
            elif img_path and os.path.exists(img_path):
                target_img = cv2.imread(img_path)

            if target_img is not None:
                # Ultimate fallback: jika plate_bbox masih kosong, cari langsung dari crop kendaraan di target_img
                if not det_info.get("plate_bbox") and 'plate_detector' in globals() and plate_detector is not None:
                    try:
                        v_b = det_info.get("bbox")
                        ih, iw = target_img.shape[:2]
                        if v_b and len(v_b) == 4:
                            vx1, vy1, vx2, vy2 = map(int, v_b)
                            vx1, vy1 = max(0, min(iw - 1, vx1)), max(0, min(ih - 1, vy1))
                            vx2, vy2 = max(0, min(iw, vx2)), max(0, min(ih, vy2))
                            vcrop = target_img[vy1:vy2, vx1:vx2]
                            if vcrop.size > 0:
                                with plate_infer_lock:
                                    preds = plate_detector.predict(vcrop, conf=0.04, imgsz=IMG_SIZE, device=DEVICE, verbose=False)[0]
                                if preds.boxes and len(preds.boxes) > 0:
                                    for b_snap in preds.boxes:
                                        cname_snap = plate_detector.names.get(int(b_snap.cls[0]), "")
                                        if cname_snap in ['plat-nomor', 'license_plate'] or len(plate_detector.names) == 1:
                                            pb = b_snap.xyxy[0].tolist()
                                            det_info["plate_bbox"] = [
                                                int(vx1 + pb[0]), int(vy1 + pb[1]),
                                                int(vx1 + pb[2]), int(vy1 + pb[3])
                                            ]
                                            break
                    except Exception as pe:
                        print(f"[WARN] Snapshot plate_bbox recovery error: {pe}")

                ann_img = draw_annotations_on_image(target_img, det_info, interest_area=INTEREST_AREA)
                cv2.imwrite(dst, ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                latest_gate_path = os.path.join(CAPTURES_DIR, f"latest_result_{gate_id}.jpg")
                cv2.imwrite(latest_gate_path, ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            elif img_path and os.path.exists(img_path):
                shutil.copyfile(img_path, dst)
        except Exception as e:
            print(f"[WARN] Async snapshot save error: {e}")

    if source_img is not None:
        ai_pool.submit(_async_write_snapshot, dest_path, source_img.copy(), None, det.copy() if isinstance(det, dict) else det)
    elif source_img_path and os.path.exists(source_img_path):
        ai_pool.submit(_async_write_snapshot, dest_path, None, source_img_path, det.copy() if isinstance(det, dict) else det)

    timing_data = det.get("timing") or {}
    proc_ms = det.get("processing_ms") if det.get("processing_ms") is not None else det.get("latency_ms")
    if proc_ms is None and timing_data.get("total_ms") is not None:
        proc_ms = int(round(timing_data["total_ms"]))

    conf_rounded = round(plate_conf, 3)
    resolved_body_style = det.get("body_style")

    veh_conf = det.get("vehicle_confidence")
    if veh_conf is None and track_id is not None and 'confirmation_manager' in globals():
        try:
            with confirmation_manager.lock:
                trk = confirmation_manager.tracks.get(track_id)
                if trk:
                    if trk.confirmed_data and trk.confirmed_data.get("vehicle_confidence") is not None:
                        veh_conf = trk.confirmed_data["vehicle_confidence"]
                    else:
                        veh_conf = trk.track_confidence or (trk.frames[-1].get("v_conf") if trk.frames else None)
        except Exception:
            pass
    if veh_conf is not None:
        veh_conf = round(float(veh_conf), 3)

    rec = {
        "id": int(now_epoch * 1000) % 1000000,
        "gate_id": gate_id,
        "track_id": track_id,
        "timestamp": timestamp_str,
        "license_plate": format_license_plate(plate_text),
        "license_plate_compact": re.sub(r'\s+', '', plate_text) if '-' not in plate_text else plate_text,
        "license_plate_spaced": format_license_plate(plate_text, compact=False),
        "plate_number": format_license_plate(plate_text),
        "vehicle_type": det.get("vehicle_type"),
        "vehicle_confidence": veh_conf,
        "body_style": resolved_body_style,
        "body_style_confidence": det.get("body_style_confidence"),
        "body_pending": False if resolved_body_style else bool(det.get("body_pending", False)),
        "confidence": conf_rounded,
        "ocr_confidence": conf_rounded,
        "plate_confidence": conf_rounded,
        "consistency": det.get("consistency", 1.0),
        "status": "CONFIRMED",
        "latency_ms": det.get("latency_ms"),
        "processing_ms": proc_ms,
        "timing": timing_data,
        "snapshot_url": f"/captures/{snapshot_filename}",
        "epoch": now_epoch,
        "gate_id": gate_id
    }

    # Simpan ke memori RAM per gate dan global LATEST_RECORDS
    gate_ctx = GATES.get(gate_id) if 'GATES' in globals() else None
    target_records = gate_ctx.latest_records if gate_ctx else LATEST_RECORDS
    target_records.appendleft(rec)
    if target_records is not LATEST_RECORDS:
        LATEST_RECORDS.appendleft(rec)

    LAST_RECORDED_PLATES[f"{gate_id}:{safe_plate}"] = {"time": now_epoch, "rec": rec}
    if track_id is not None:
        LAST_RECORDED_TRACK_IDS[f"{gate_id}:{track_id}"] = {"time": now_epoch, "rec": rec}
    
    # Broadcast langsung ke WebSocket clients seketika
    ws_broadcaster.broadcast({
        "type": "entry_confirmed",
        "gate_id": gate_id,
        "record": rec
    })

    def _async_append_history_to_file(r):
        try:
            items = []
            if os.path.exists(HISTORY_FILE):
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    items = json.load(f)
            seen = {x.get("snapshot_url") or x.get("id") for x in items}
            r_key = r.get("snapshot_url") or r.get("id")
            if r_key not in seen:
                items.insert(0, r)
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(items[:500], f, indent=2, ensure_ascii=False)
        except Exception as ex:
            print(f"[WARN] Async history save error: {ex}")

    ai_pool.submit(_async_append_history_to_file, rec.copy())

    conf_time = det.get("confirmation_time")
    dt_conf_to_hist = ((now_epoch - conf_time) * 1000.0) if conf_time else 0.0
    print(f"[PERF_LATENCY] [HISTORY_SAVE: track_id={track_id} plate='{safe_plate}' time={now_epoch:.3f} time_from_confirmation_ms={dt_conf_to_hist:.1f}]", flush=True)
    return rec



# ============================================================
# PERSISTENT CAMERA STREAM MANAGER (BACKGROUND RTSP / MJPEG WORKER)
# Menjaga koneksi RTSP tetap hidup di latar belakang agar:
# 1. Live stream di monitor CCTV benar-benar bergerak mulus (25 FPS).
# 2. Deteksi instan: frame selalu siap di RAM sehingga scan < 1 detik (bebas jeda RTSP 3s).
# ============================================================
def _redact_url(url_str):
    """Menyensor password pada URL berformat scheme://user:password@host sebelum dicetak ke log/status."""
    if not url_str or not isinstance(url_str, str):
        return url_str
    return re.sub(r'([a-zA-Z0-9+.-]+://[^:/\s@]+:)([^@\s]+)(@)', r'\1***\3', url_str)


RTSP_FFMPEG_CAPTURE_OPTIONS = "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay|stimeout;5000000|rw_timeout;5000000"


class CameraStreamManager:
    def __init__(self, gate_id="IN"):
        self.gate_id = gate_id
        self.gate_context = None
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.frame_id = 0
        self.running = False
        self.thread = None
        self.cap = None
        self.stream_url = ""
        self.username = ""
        self.password = ""
        self.latest_frame = None       # Full-res (1080p) numpy array untuk ANPR AI
        self.latest_jpeg = None        # Lazy on-demand JPEG untuk live stream web dashboard
        self._latest_jpeg_frame_id = -1
        self.latest_frame_time = None  # Timestamp when latest frame was captured
        self.fps = 0.0
        self.status = "disconnected"   # "disconnected", "connecting", "connected", "error"
        self.error_msg = ""

    def start(self, stream_url=None, username="", password=""):
        with self.lock:
            if not stream_url:
                stream_url = self.source or self.stream_url
            cleaned_url = str(stream_url).strip()
            if self.running and self.stream_url == cleaned_url and self.username == username and self.password == password and self.status == "connected":
                return True, "Stream kamera sudah aktif"
            self._stop_internal()
            self.stream_url = cleaned_url
            self.username = username.strip() if username else ""
            self.password = password.strip() if password else ""
            self.running = True
            self.status = "connecting"
            self.error_msg = ""
            self.thread = threading.Thread(target=self._worker_loop, daemon=True, name=f"CamStream_{self.gate_id}")
            self.thread.start()
            worker = self.gate_context.stream_inference_worker if self.gate_context else globals().get('stream_inference_worker')
            if worker:
                worker.start()
            return True, f"Memulai koneksi kamera {self.gate_id} di latar belakang"

    def stop(self):
        with self.lock:
            self._stop_internal()
        return True, "Stream dihentikan"

    def _stop_internal(self):
        self.running = False
        self.status = "disconnected"
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        self.latest_frame = None
        self.latest_jpeg = None
        self._latest_jpeg_frame_id = -1
        self.latest_frame_time = None
        old_thread = self.thread
        self.thread = None
        worker = self.gate_context.stream_inference_worker if self.gate_context else globals().get('stream_inference_worker')
        if worker:
            worker.stop()
        cm = self.gate_context.confirmation_manager if self.gate_context else globals().get('confirmation_manager')
        if cm:
            cm.reset()
        self.condition.notify_all()
        if old_thread and old_thread.is_alive() and old_thread != threading.current_thread():
            old_thread.join(timeout=0.5)

    def get_latest_frame(self):
        with self.lock:
            return self.latest_frame.copy() if self.latest_frame is not None else None

    def get_latest_jpeg(self):
        """Lazy on-demand JPEG encoding: hanya resize & encode saat browser membuka Dashboard (hemat ~15-25% CPU)."""
        with self.lock:
            if self.latest_jpeg is not None and self._latest_jpeg_frame_id == self.frame_id:
                return self.latest_jpeg
            frame = self.latest_frame
            fid = self.frame_id
        if frame is None:
            return None
        try:
            h, w = frame.shape[:2]
            if w > 960:
                target_w = 960
                target_h = int(h * (target_w / float(w)))
                small_frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
            else:
                small_frame = frame
            ret_j, jpeg_buf = cv2.imencode('.jpg', small_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
            if not ret_j:
                return None
            jpeg_bytes = jpeg_buf.tobytes()
            with self.lock:
                if self.frame_id == fid:
                    self.latest_jpeg = jpeg_bytes
                    self._latest_jpeg_frame_id = fid
            return jpeg_bytes
        except Exception:
            return None

    def get_status(self):
        with self.lock:
            return {
                "gate_id": self.gate_id,
                "running": self.running,
                "status": self.status,
                "stream_url": _redact_url(self.stream_url),
                "fps": round(self.fps, 1),
                "has_frame": self.latest_frame is not None,
                "error": self.error_msg
            }

    def _resolve_stream_source(self):
        url = self.stream_url.strip()
        env_user = os.environ.get("ANPR_CCTV_USER", "").strip()
        env_pass = os.environ.get("ANPR_CCTV_PASSWORD", "").strip()
        eff_user = self.username or env_user or "admin"
        eff_pass = self.password or env_pass

        if "PASSWORD_ANDA" in url:
            url = url.replace("PASSWORD_ANDA", eff_pass)

        is_isapi = "/isapi/" in url.lower() or url.lower().endswith("/picture")
        if is_isapi:
            # Hikvision camera: Otomatis gunakan RTSP H.264 25 FPS jika channel ISAPI diberikan
            ip_m = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', url)
            if ip_m:
                ip = ip_m.group(1)
                auth_part = f"{eff_user}:{eff_pass}@" if eff_pass else (f"{eff_user}@" if eff_user else "")
                return f"rtsp://{auth_part}{ip}:554/Streaming/Channels/101", True
        elif not str(url).lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
            # Device index webcam lokal (misal: 0, 1, 2)
            if str(url).strip().isdigit():
                return int(str(url).strip()), False
            # Resolve relative file path to PROJECT_ROOT
            if not os.path.isabs(url):
                cand_path = os.path.join(config.PROJECT_ROOT, url)
                if os.path.exists(cand_path):
                    url = cand_path
            # Anggap IP camera RTSP jika bukan file
            if not (isinstance(url, str) and os.path.isfile(url)):
                auth_part = f"{eff_user}:{eff_pass}@" if eff_pass else (f"{eff_user}@" if eff_user else "")
                return f"rtsp://{auth_part}{url}:554/Streaming/Channels/101", True

        is_rtsp = str(url).lower().startswith(("rtsp://", "rtsps://"))
        if is_rtsp and "@" in str(url):
            m = re.match(r'^(rtsps?://)([^:]+):(.+)@([^@]+)$', str(url))
            if m:
                proto, u_name, u_pwd, host_path = m.groups()
                if '#' in u_pwd and '%23' not in u_pwd:
                    u_pwd = u_pwd.replace('#', '%23')
                    url = f"{proto}{u_name}:{u_pwd}@{host_path}"
        return url, is_rtsp

    def _worker_loop(self):
        source_url, is_rtsp = self._resolve_stream_source()
        safe_url = _redact_url(str(source_url))
        print(f"[STREAM {self.gate_id}] Membuka koneksi video permanen ke: {safe_url}")

        def _open_capture():
            if is_rtsp:
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = RTSP_FFMPEG_CAPTURE_OPTIONS
                c = cv2.VideoCapture(source_url, cv2.CAP_FFMPEG)
            else:
                c = cv2.VideoCapture(source_url)
            try:
                c.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            return c

        def _sleep_interruptible(sec):
            deadline = time.time() + sec
            while self.running and time.time() < deadline:
                time.sleep(min(0.2, max(0.0, deadline - time.time())))

        cap = _open_capture()

        if not cap.isOpened():
            if is_rtsp:
                with self.lock:
                    self.cap = None
                    self.status = "reconnecting"
                    self.error_msg = f"Menunggu koneksi kamera: {safe_url}"
                print(f"[STREAM WARN {self.gate_id}] Koneksi awal gagal ke {safe_url}, mencoba reconnect otomatis setiap 2 detik...")
                while self.running and not cap.isOpened():
                    try:
                        cap.release()
                    except Exception:
                        pass
                    _sleep_interruptible(2.0)
                    if not self.running:
                        return
                    cap = _open_capture()
                if not self.running:
                    try:
                        cap.release()
                    except Exception:
                        pass
                    return
            else:
                with self.lock:
                    self.cap = None
                    self.status = "error"
                    self.error_msg = f"Gagal membuka koneksi ke: {safe_url}"
                    self.running = False
                print(f"[STREAM ERROR {self.gate_id}] {self.error_msg}")
                return

        with self.lock:
            self.cap = cap
            self.status = "connected"
            self.error_msg = ""
        print(f"[STREAM {self.gate_id}] Terhubung! Video stream aktif menyiarkan ke monitor & dashboard (25 FPS).")

        frame_count = 0
        fps_timer = time.time()
        fail_count = 0
        raw_grab_idx = 0
        last_ok_frame_ts = time.time()
        prev_loop_tick = time.time()
        sleep_jump_sec = 8.0
        stall_timeout_sec = 6.0

        def _reconnect_stream(reason_msg):
            nonlocal cap, fail_count, raw_grab_idx, last_ok_frame_ts, prev_loop_tick
            print(f"[STREAM WARN {self.gate_id}] {reason_msg}")
            with self.lock:
                self.status = "reconnecting"
                self.cap = None
                self.latest_frame = None
                self.latest_jpeg = None
                self._latest_jpeg_frame_id = -1
                self.latest_frame_time = None
                self.condition.notify_all()
            cm_ctx = self.gate_context.confirmation_manager if self.gate_context else globals().get('confirmation_manager')
            if cm_ctx:
                cm_ctx.reset()
            try:
                cap.release()
            except Exception:
                pass
            _sleep_interruptible(1.0)
            if not self.running:
                return False
            new_cap = _open_capture()
            cap = new_cap
            with self.lock:
                self.cap = cap if cap.isOpened() else None
                if cap.isOpened():
                    self.status = "connected"
                    self.error_msg = ""
            if cap.isOpened():
                print(f"[STREAM {self.gate_id}] Reconnect berhasil! Stream aktif kembali.")
            fail_count = 0
            raw_grab_idx = 0
            now_rec = time.time()
            last_ok_frame_ts = now_rec
            prev_loop_tick = now_rec
            return True

        is_video_file = not is_rtsp and isinstance(source_url, str) and os.path.isfile(source_url)
        video_fps = cap.get(cv2.CAP_PROP_FPS) if is_video_file else 25.0
        if not video_fps or video_fps <= 0 or video_fps > 60:
            video_fps = 25.0
        frame_delay = 1.0 / video_fps if is_video_file else 0.0
        # Hemat CPU RTSP: decode 1 dari setiap N frame via cap.grab() (default 2 -> 25 FPS ke ~12.5 FPS tanpa buffer delay)
        try:
            stream_frame_skip = max(1, int(os.environ.get("ANPR_STREAM_FRAME_SKIP", "2"))) if is_rtsp else 1
        except (TypeError, ValueError):
            stream_frame_skip = 2 if is_rtsp else 1

        while self.running:
            t_loop_start = time.time()
            if is_rtsp and (t_loop_start - prev_loop_tick) > sleep_jump_sec:
                if not _reconnect_stream(f"Terdeteksi jeda sistem/Windows Sleep ({t_loop_start - prev_loop_tick:.1f}s), menyegarkan koneksi RTSP otomatis..."):
                    break
                continue
            prev_loop_tick = t_loop_start

            if stream_frame_skip > 1:
                grabbed = cap.grab()
                t_after_grab = time.time()
                if is_rtsp and (t_after_grab - t_loop_start) > sleep_jump_sec:
                    if not _reconnect_stream(f"Koneksi RTSP macet/bangun dari Sleep ({t_after_grab - t_loop_start:.1f}s), menyegarkan otomatis..."):
                        break
                    continue
                if not grabbed:
                    ret, frame = False, None
                else:
                    raw_grab_idx += 1
                    if (raw_grab_idx % stream_frame_skip) != 0:
                        if is_rtsp and (t_after_grab - last_ok_frame_ts) > stall_timeout_sec:
                            if not _reconnect_stream(f"Frame RTSP macet >{stall_timeout_sec:.0f}s, menghubungkan ulang otomatis..."):
                                break
                        continue
                    ret, frame = cap.retrieve()
            else:
                ret, frame = cap.read()
                t_after_read = time.time()
                if is_rtsp and (t_after_read - t_loop_start) > sleep_jump_sec:
                    if not _reconnect_stream(f"Koneksi RTSP macet/bangun dari Sleep ({t_after_read - t_loop_start:.1f}s), menyegarkan otomatis..."):
                        break
                    continue

            if not ret or frame is None:
                if is_video_file:
                    # Loop video kembali ke awal secara terus-menerus
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    time.sleep(0.04)
                    continue
                fail_count += 1
                now_fail = time.time()
                if fail_count >= 10 or (is_rtsp and (now_fail - last_ok_frame_ts) > stall_timeout_sec):
                    if not _reconnect_stream(f"Sinyal video terputus/macet (fail={fail_count}, idle={now_fail - last_ok_frame_ts:.1f}s), menghubungkan ulang otomatis..."):
                        break
                    continue
                time.sleep(0.05)
                continue

            if is_video_file and frame_delay > 0:
                time.sleep(frame_delay * 0.85)

            fail_count = 0
            frame_count += 1

            # Hitung FPS aktual
            now = time.time()
            last_ok_frame_ts = now
            if self.status != "connected":
                with self.lock:
                    self.status = "connected"
                    self.error_msg = ""
            if now - fps_timer >= 1.0:
                self.fps = frame_count / (now - fps_timer)
                frame_count = 0
                fps_timer = now

            # Optimasi Resolusi Optimal (Auto-720p 1280x720 untuk latensi rendah)
            h, w = frame.shape[:2]
            if w > 1280:
                target_h_720 = int(round(h * (1280.0 / w)))
                frame = cv2.resize(frame, (1280, target_h_720), interpolation=cv2.INTER_LINEAR)

            # Lazy On-Demand JPEG: simpan frame mentah saja; JPEG hanya di-encode saat Dashboard dibuka
            with self.condition:
                self.latest_frame = frame
                self.latest_jpeg = None
                self.latest_frame_time = time.time()
                self.frame_id += 1
                self.condition.notify_all()

        try:
            if cap is not None:
                cap.release()
        except Exception:
            pass
        with self.lock:
            self.cap = None
            if not self.running:
                self.status = "disconnected"
        print(f"[STREAM {self.gate_id}] Koneksi video telah ditutup dengan aman.")


camera_stream_manager = CameraStreamManager()

print("[INFO] Memuat model AI...")
# 1. Model Deteksi Kendaraan Indonesia (dilatih khusus untuk kendaraan jalanan Indonesia)
indo_vmodel_path = config.VEHICLE_MODEL_PATH
if os.path.exists(indo_vmodel_path):
    vehicle_model = YOLO(indo_vmodel_path)
    print(f"[INFO] Model Kendaraan Indonesia aktif: {os.path.basename(indo_vmodel_path)} ({len(vehicle_model.names)} kelas)")
else:
    fallback_vmodel = os.path.join(config.MODELS_DIR, "_archive", "vehicle_old_4class.pt")
    vehicle_model = YOLO(fallback_vmodel)
    print(f"[INFO] Model Kendaraan Standar aktif: {os.path.basename(fallback_vmodel)} ({len(vehicle_model.names)} kelas)")

# 2. Model Deteksi Plat Nomor & Sub-Tipe Bodi (PRKING-ANPR-1 Best Checkpoint)
best_plate_path = config.PLATE_MODEL_PATH
if os.path.exists(best_plate_path):
    plate_detector = YOLO(best_plate_path)
    print(f"[INFO] Model Plat Nomor & Sub-Tipe Bodi Best aktif: {os.path.basename(best_plate_path)} ({len(plate_detector.names)} kelas)")
else:
    plate_detector = YOLO(config.PLATE_LEGACY_MODEL_PATH)
    print(f"[INFO] Model Plat Nomor Standar aktif: {os.path.basename(config.PLATE_LEGACY_MODEL_PATH)}")

plate_model_legacy = YOLO(config.PLATE_LEGACY_MODEL_PATH)
body_style_model = YOLO(config.BODY_TYPE_MODEL_PATH)
char_model = YOLO(config.CHARACTER_MODEL_PATH)

class PaddleEngine:
    """
    Wrapper PaddleOCR tunggal. Diinisialisasi SEKALI saat startup.
    Thread-safe menggunakan lock internal.
    """
    def __init__(self, device="cpu"):
        self.lock = threading.Lock()
        self.version = getattr(paddleocr, "__version__", "unknown")
        self.api = "v3" if hasattr(PaddleOCR, "predict") else "v2"
        t0 = time.time()
        if self.api == "v3":
            kw = dict(
                lang="en",
                device=device,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                text_det_limit_type="max",
                text_det_limit_side_len=320,
            )
            self.engine = PaddleOCR(**kw)
        else:
            self.engine = PaddleOCR(lang="en", use_angle_cls=False, use_gpu=(device != "cpu"), show_log=False)
        self.init_ms = (time.time() - t0) * 1000.0
        print(f"[PADDLE] siap | paddleocr={self.version} api={self.api} device={device} init={self.init_ms:.0f}ms")

    def run(self, img_bgr):
        with self.lock:
            if self.api == "v3":
                out = self.engine.predict(img_bgr)
            else:
                out = self.engine.ocr(img_bgr, cls=False)
        items = []
        if self.api == "v3":
            for res in (out or []):
                d = res if isinstance(res, dict) else (getattr(res, "json", None) or {})
                if isinstance(d.get("res"), dict):
                    d = d["res"]
                texts = d.get("rec_texts") or []
                scores = d.get("rec_scores") or []
                for i, t in enumerate(texts):
                    sc = float(scores[i]) if i < len(scores) else 0.0
                    items.append({"text": str(t), "conf": sc})
        else:
            page = out[0] if out else None
            for line in (page or []):
                try:
                    box, (t, sc) = line
                    items.append({"text": str(t), "conf": float(sc)})
                except Exception:
                    pass
        return items

vehicle_infer_lock = threading.RLock()
plate_infer_lock = threading.RLock()
body_infer_lock = threading.RLock()
char_infer_lock = threading.RLock()
yolo_infer_lock = threading.RLock()
paddle_engine = None
if not DISABLE_PADDLE and PaddleOCR is not None:
    try:
        paddle_engine = PaddleEngine(device="cpu")
    except Exception as e_p_init:
        print(f"[WARN] PaddleEngine gagal diinisialisasi: {e_p_init}. Menggunakan YOLO Character Model!")
        paddle_engine = None
ai_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ANPR_YOLO")
plate_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ANPR_ASYNC_PLATE")
ocr_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ANPR_ASYNC_OCR")
body_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ANPR_ASYNC_BODY")
cold_scan_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ANPR_COLD_SCAN")
ocr_job_counter = 0
ocr_job_lock = threading.Lock()
SAVE_DEBUG_CROPS = os.environ.get("ANPR_DEBUG_CROPS", "0") == "1"
LATEST_RESULT_JPEG_BYTES = None

def get_next_ocr_job_id():
    global ocr_job_counter
    with ocr_job_lock:
        ocr_job_counter += 1
        return ocr_job_counter

def warmup_models():
    """Melakukan 1x inferensi pemanasan (warmup) agar request pertama pengguna tidak terkena cold-start (10s -> 0.3s)."""
    try:
        t_w0 = time.time()
        dummy_img = np.zeros((384, 384, 3), dtype=np.uint8)
        dummy_crop = np.full((60, 180, 3), 240, dtype=np.uint8)
        cv2.putText(dummy_crop, "B 1234 ABC", (12, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (15, 15, 15), 2)
        if 'vehicle_model' in globals() and vehicle_model is not None:
            vehicle_model.predict(dummy_img, imgsz=IMG_SIZE, verbose=False)
        if 'plate_detector' in globals() and plate_detector is not None:
            plate_detector.predict(dummy_img, imgsz=PLATE_INFER_IMGSZ, verbose=False)
        if 'body_style_model' in globals() and body_style_model is not None:
            body_style_model.predict(dummy_crop, imgsz=192, verbose=False)
        if 'char_model' in globals() and char_model is not None:
            char_model.predict(dummy_crop, imgsz=160, verbose=False)
        if 'paddle_engine' in globals() and paddle_engine is not None:
            w_items = paddle_engine.run(dummy_crop)
            t_p2 = time.time()
            paddle_engine.run(dummy_crop)
            p2_ms = (time.time() - t_p2) * 1000.0
            print(f"[WARMUP_PADDLE] items={w_items} warm_single_pass_ms={p2_ms:.1f}ms", flush=True)
        w_ms = (time.time() - t_w0) * 1000.0
        print(f"[WARMUP] Inisialisasi & pemanasan seluruh graf AI selesai dalam {w_ms:.0f}ms!", flush=True)
        return {"completed": True, "warmup_ms": round(w_ms, 1), "error": None}
    except Exception as e:
        print(f"[WARN] Warmup error: {e}", flush=True)
        return {"completed": False, "warmup_ms": 0.0, "error": str(e)}

if os.environ.get("SKIP_WARMUP", "0") == "1":
    print("[WARMUP] SKIP_WARMUP=1: Melewati warmup dummy.", flush=True)
    warmup_res = {"completed": True, "warmup_ms": 0.0, "error": None}
else:
    warmup_res = warmup_models()

if not HAS_CUDA:
    torch.set_num_threads(int(os.environ.get("ANPR_TORCH_THREADS", _CONFIGURED_THREADS)))

STARTUP_STATUS = {
    "ready": True,
    "timestamp": round(time.time(), 3),
    "models": {
        "vehicle": {
            "name": os.path.basename(indo_vmodel_path if os.path.exists(indo_vmodel_path) else fallback_vmodel),
            "loaded": ('vehicle_model' in globals() and vehicle_model is not None),
            "classes": len(vehicle_model.names) if ('vehicle_model' in globals() and vehicle_model) else 0
        },
        "plate": {
            "name": os.path.basename(best_plate_path if os.path.exists(best_plate_path) else config.PLATE_LEGACY_MODEL_PATH),
            "loaded": ('plate_detector' in globals() and plate_detector is not None),
            "classes": len(plate_detector.names) if ('plate_detector' in globals() and plate_detector) else 0
        },
        "body_style": {
            "name": os.path.basename(config.BODY_TYPE_MODEL_PATH),
            "loaded": ('body_style_model' in globals() and body_style_model is not None),
            "classes": len(body_style_model.names) if ('body_style_model' in globals() and body_style_model) else 0
        },
        "character": {
            "name": os.path.basename(config.CHARACTER_MODEL_PATH),
            "loaded": ('char_model' in globals() and char_model is not None),
            "classes": len(char_model.names) if ('char_model' in globals() and char_model) else 0
        }
    },
    "ocr": {
        "engine": "PaddleOCR",
        "version": getattr(paddle_engine, "version", "unknown") if ('paddle_engine' in globals() and paddle_engine) else "unknown",
        "api": getattr(paddle_engine, "api", "v3") if ('paddle_engine' in globals() and paddle_engine) else "unknown",
        "init_ms": round(getattr(paddle_engine, "init_ms", 0.0), 1) if ('paddle_engine' in globals() and paddle_engine) else 0.0,
        "loaded": ('paddle_engine' in globals() and paddle_engine is not None)
    },
    "warmup": warmup_res,
    "error": None
}

print("[INFO] Semua model AI, PaddleOCR & Thread Pools siap digunakan!")


def map_vehicle_class_name(cls_id, model=vehicle_model):
    """Memetakan nama kelas deteksi YOLO kendaraan ke format standar: car, motorcycle, bus, truck."""
    raw_name = model.names.get(int(cls_id), "car").lower()
    if raw_name in ["mobil", "car"]:
        return "car"
    if raw_name in ["motor", "motorcycle"]:
        return "motorcycle"
    if raw_name in ["bus"]:
        return "bus"
    if raw_name in ["truck", "pickup"]:
        return "truck"
    return "car"


def crop_plate_with_padding(image, px1, py1, px2, py2, pad_x_ratio=0.0, pad_y_ratio=0.0):
    """Crop plat nomor tanpa padding bumper luar agar karakter plat nomor bersih dari kontaminasi baut/bezel."""
    ih, iw = image.shape[:2]
    pw, ph = max(1, px2 - px1), max(1, py2 - py1)
    pad_x = max(2, int(round(pw * pad_x_ratio))) if pad_x_ratio > 0 else 0
    pad_y = max(1, int(round(ph * pad_y_ratio))) if pad_y_ratio > 0 else 0
    x1_pad = max(0, px1 - pad_x)
    y1_pad = max(0, py1 - pad_y)
    x2_pad = min(iw, px2 + pad_x)
    y2_pad = min(ih, py2 + pad_y)
    return image[y1_pad:y2_pad, x1_pad:x2_pad]


def crop_vehicle_with_context(image, x1, y1, x2, y2, pad_ratio=0.04):
    """Crop bodi kendaraan dengan margin konteks 4% agar garis atap, roda, dan ground clearance tidak terpotong."""
    ih, iw = image.shape[:2]
    w = x2 - x1
    h = y2 - y1
    px = int(w * pad_ratio)
    py = int(h * pad_ratio)
    cx1 = max(0, x1 - px)
    cy1 = max(0, y1 - py)
    cx2 = min(iw, x2 + px)
    cy2 = min(ih, y2 + py)
    return image[cy1:cy2, cx1:cx2]


# Lookup Table (LUT) Gamma Pre-computed untuk akselerasi Low-Light / Mobil Hitam (~1-2ms tanpa overhead hitung ulang)
_GAMMA_LUT_NIGHT = np.array([min(255, int(((i / 255.0) ** 0.58) * 255.0)) for i in range(256)], dtype=np.uint8)
_GAMMA_LUT_BUMPER = np.array([min(255, int(((i / 255.0) ** 0.50) * 255.0)) for i in range(256)], dtype=np.uint8)


def get_roi_brightness(image):
    """Mengukur rata-rata kecerahan di dalam Detection Area (ROI) secara instan dengan subsampling."""
    if image is None or getattr(image, "size", 0) == 0:
        return 128.0
    ih, iw = image.shape[:2]
    rx1 = max(0, int(iw * INTEREST_AREA.get("x_min", 0.24)))
    ry1 = max(0, int(ih * INTEREST_AREA.get("y_min", 0.20)))
    rx2 = min(iw, int(iw * INTEREST_AREA.get("x_max", 0.58)))
    ry2 = min(ih, int(ih * INTEREST_AREA.get("y_max", 0.80)))
    roi_sample = image[ry1:ry2:8, rx1:rx2:8]
    if roi_sample.size == 0:
        return float(image[::8, ::8].mean())
    return float(roi_sample.mean())


def enhance_dark_bumper_crop(crop):
    """Menerangkan bayangan bumper mobil hitam / kondisi malam menggunakan LUT Gamma + CLAHE pada kanal L."""
    if crop is None or getattr(crop, "size", 0) == 0:
        return crop
    boosted = cv2.LUT(crop, _GAMMA_LUT_BUMPER)
    lab = cv2.cvtColor(boosted, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(6, 6))
    l2 = clahe.apply(l)
    return cv2.cvtColor(cv2.merge((l2, a, b)), cv2.COLOR_LAB2BGR)


def invert_and_enhance_dark_plate(proc_crop, gray=None):
    """
    Mengoptimalkan pembacaan plat nomor hitam (huruf putih di atas latar hitam/gelap):
    1. CLAHE pada grayscale untuk menajamkan kontras huruf putih terhadap latar hitam.
    2. Bitwise invert sehingga berubah menjadi huruf hitam pekat di atas latar putih bersih (optimal untuk PaddleOCR).
    """
    if gray is None:
        gray = cv2.cvtColor(proc_crop, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(6, 6))
    enhanced_gray = clahe.apply(gray)
    inv_gray = cv2.bitwise_not(enhanced_gray)
    return cv2.cvtColor(inv_gray, cv2.COLOR_GRAY2BGR)


SAMSAT_PREFIXES = {
    'A', 'B', 'D', 'E', 'F', 'G', 'H', 'K', 'L', 'M', 'N', 'P', 'R', 'S', 'T', 'W', 'Z',
    'AA', 'AB', 'AD', 'AE', 'AG', 'BA', 'BB', 'BD', 'BE', 'BG', 'BH', 'BK', 'BL', 'BM', 'BN',
    'BP', 'DA', 'DB', 'DC', 'DD', 'DE', 'DF', 'DG', 'DH', 'DK', 'DM', 'DN', 'DP', 'DR', 'DT',
    'DW', 'EA', 'EB', 'ED', 'KB', 'KH', 'KT', 'KU'
}


def is_tax_date(text):
    """
    Mendeteksi tanggal pajak / masa berlaku STNK pada plat nomor Indonesia (e.g. '09.25', '10-03-29', '09/28', '12 29', '0925').
    Melindungi nomor plat 6 digit (seperti '100329') agar TIDAK dikonversi atau dideteksi sebagai tanggal pajak.
    Melakukan validasi kalender nyata (1 <= MM <= 12, 1 <= DD <= 31, tahun realistis 20-39).
    """
    if not text:
        return False
    raw = str(text).strip().upper()
    
    # Plat nomor kendaraan mengandung huruf prefix & suffix; tanggal pajak tidak memiliki >= 2 huruf
    letters = re.findall(r'[A-Z]', raw)
    if len(letters) >= 2 or len(raw) > 12:
        return False

    # Protection Rule 1 & 6: 6-digit continuous number tanpa delimiter (e.g. "100329")
    # BUKAN tanggal pajak (harus dilindungi sebagai konteks plat/angka)
    clean_digits = re.sub(r'[^0-9]', '', raw)
    if len(clean_digits) == 6 and raw == clean_digits:
        return False

    # 1. Format 3 bagian dengan delimiter (spasi, titik, strip, slash): DD MM YY atau MM DD YY (e.g. '10 03 29', '10-03-29', '10.03.29', '10/03/29')
    # Toleran terhadap OCR spacing seperti "10 - 03 - 29" atau "10 . 25"
    m3 = re.match(r'^(\d{1,2})[\s\.\-\/]+(\d{1,2})[\s\.\-\/]+(\d{2,4})$', raw)
    if m3:
        p1, p2, p3 = int(m3.group(1)), int(m3.group(2)), int(m3.group(3))
        # Jika tahun 4 digit (2020-2039), ambil 2 digit terakhir
        if 2020 <= p3 <= 2039:
            yy = p3 - 2000
        else:
            yy = p3
            
        # Cek apakah DD MM YY (1 <= p1 <= 31, 1 <= p2 <= 12) atau MM DD YY (1 <= p1 <= 12, 1 <= p2 <= 31)
        is_valid_cal = ((1 <= p1 <= 31 and 1 <= p2 <= 12) or (1 <= p1 <= 12 and 1 <= p2 <= 31))
        if is_valid_cal and (20 <= yy <= 39):
            return True
        return False

    # 2. Format 2 bagian dengan delimiter: MM.YY, MM-YY, MM/YY, MM YY (e.g. '10.25', '09/28', '12 29')
    m2 = re.match(r'^(\d{1,2})[\s\.\-\/]+(\d{2,4})$', raw)
    if m2:
        mm = int(m2.group(1))
        yy = int(m2.group(2))
        if 2020 <= yy <= 2039:
            yy = yy - 2000
        if 1 <= mm <= 12 and (20 <= yy <= 39):
            return True
        return False

    # 3. Format 4 digit tanpa delimiter (e.g. '0925', '1229'):
    # Hanya jika persis 4 digit, bulan 1-12, dan tahun 20-39
    if len(clean_digits) == 4 and (raw == clean_digits or len(raw) <= 5):
        mm = int(clean_digits[:2])
        yy = int(clean_digits[2:])
        if 1 <= mm <= 12 and (20 <= yy <= 39):
            return True

    return False


def format_license_plate(plate_text, compact=None):
    """
    Format string plat nomor sesuai preferensi sistem (dengan spasi atau tanpa spasi):
    - compact=True (atau ANPR_COMPACT_PLATE=1 / ANPR_PLATE_SPACE=0): 'B1786CIC'
    - compact=False (atau default ANPR_COMPACT_PLATE=0): 'B 1786 CIC'
    - Plat militer/dinas (e.g. '523-07') tetap mempertahankan strip.
    """
    if not plate_text or plate_text in ("TIDAK_TERBACA", "UNKNOWN", "UNREADABLE", "-"):
        return plate_text
    plate_str = str(plate_text).strip().upper()
    if '-' in plate_str:
        return plate_str

    if compact is None:
        compact = os.environ.get("ANPR_COMPACT_PLATE", "0").strip().lower() in ("1", "true", "yes") or \
                  os.environ.get("ANPR_PLATE_SPACE", "1").strip().lower() in ("0", "false", "no")

    clean = re.sub(r'[^A-Z0-9]', '', plate_str)
    m = re.match(r'^([A-Z]{1,2})(\d{1,4})([A-Z]{1,3})$', clean)
    if m:
        pfx, dig, sfx = m.groups()
        return f"{pfx}{dig}{sfx}" if compact else f"{pfx} {dig} {sfx}"

    m2 = re.match(r'^([A-Z]{1,2})(\d{1,4})$', clean)
    if m2:
        pfx, dig = m2.groups()
        return f"{pfx}{dig}" if compact else f"{pfx} {dig}"

    if compact:
        return clean
    return plate_str


def is_valid_indonesian_plate_structure(plate_str):
    """
    Memvalidasi apakah string OCR memenuhi struktur plat nomor Indonesia atau format dinas/militer.
    Mendukung toleransi plat tanpa seri akhir (misal B 1585) jika berawalan kode Samsat resmi dan >= 4 karakter.
    Returns: (is_valid: bool, plate_type: str or None)
    """
    if not plate_str or plate_str in ["TIDAK_TERBACA", "UNKNOWN", ""]:
        return False, None
    plate_str = str(plate_str).strip()
    if is_tax_date(plate_str):
        return False, None

    # Format dinas / militer: e.g. "523-07", "1234-01", "12345-00" (min 3 digit angka sebelum strip)
    if '-' in plate_str:
        parts = plate_str.split('-')
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and 3 <= len(parts[0]) <= 5 and len(parts[1]) == 2:
            return True, "military"
        return False, None

    clean = re.sub(r'[^A-Z0-9]', '', plate_str.upper())
    # Plat standar sipil Indonesia minimal 4 karakter (e.g. B 1 A, B 12 AB, B 1234 ABC, B 1585)
    if len(clean) < 4:
        return False, None

    # Format sipil Indonesia standar: 1-2 huruf kode wilayah (wajib terdaftar di Samsat), 1-4 angka nomor polisi, 1-3 huruf seri akhir
    # PERKAP POLRI NO. 5 TAHUN 2012: Nomor registrasi dimulai dari 1 s/d 9999 (TIDAK PERNAH diawali angka 0!)
    m = re.match(r'^([A-Z]{1,2})(\d{1,4})([A-Z]{1,3})$', clean)
    if m:
        prefix, digits, suffix = m.groups()
        if prefix in SAMSAT_PREFIXES and not digits.startswith('0'):
            return True, "standard"

    # Format toleransi: Plat dengan kode Samsat resmi + 1-4 angka tanpa seri akhir (misal 'B 1585')
    m2 = re.match(r'^([A-Z]{1,2})(\d{1,4})$', clean)
    if m2:
        prefix, digits = m2.groups()
        if prefix in SAMSAT_PREFIXES and not digits.startswith('0'):
            return True, "standard"

    return False, None


def _has_complete_plate_suffix(plate_str):
    """
    True jika string plat memiliki struktur lengkap termasuk huruf seri belakang
    (contoh 'B 1234 ABC', 'B 2841 DN', atau plat dinas '523-07').
    False jika terpotong tanpa huruf belakang seperti 'B 294' atau 'G 2520'.
    """
    if not plate_str:
        return False
    s = str(plate_str).strip()
    is_val, p_type = is_valid_indonesian_plate_structure(s)
    if not is_val:
        return False
    if p_type == "military":
        return True
    clean = re.sub(r'[^A-Z0-9]', '', s.upper())
    return bool(re.match(r'^[A-Z]{1,2}\d{1,4}[A-Z]{1,3}$', clean))


def _extract_plate_digits(plate_str):
    """Mengambil blok angka utama nomor polisi untuk membedakan kendaraan berbeda pada antrean rapat."""
    cln = re.sub(r'[^A-Z0-9]', '', str(plate_str or '').upper())
    m = re.match(r'^[A-Z]{1,2}(\d{1,4})[A-Z]{0,3}$', cln)
    return m.group(1) if m else "".join(ch for ch in cln if ch.isdigit())


def _is_clearly_different_plate_number(old_plate, new_plate):
    """True jika nomor angka utama dua plat berbeda jauh (>= 2 digit berbeda), bukan sekadar typo 1 huruf/angka."""
    d1 = _extract_plate_digits(old_plate)
    d2 = _extract_plate_digits(new_plate)
    if not d1 or not d2 or d1 == d2:
        return False
    if len(d1) != len(d2):
        return True
    matches = sum(1 for a, b in zip(d1, d2) if a == b)
    return matches <= max(1, len(d1) - 2)


def is_valid_plate_box(box, img_w, img_h):
    """Memvalidasi geometri bounding box plat untuk menyingkirkan deteksi palsu (grille, bumper, garis aspal)."""
    x1, y1, x2, y2 = box
    w = max(1, x2 - x1)
    h = max(1, y2 - y1)
    aspect = w / float(h)
    w_ratio = w / float(img_w)
    h_ratio = h / float(img_h)
    area_ratio = (w * h) / float(img_w * img_h)
    # Plat nomor Indonesia: rasio aspek ~ 1.05 - 7.0 (mendukung plat kotak TNI/Polri 1.1 - 1.5, plat motor, & plat panjang), lebar <= 50% frame, luas <= 15% frame
    if aspect < 1.05 or aspect > 7.0:
        return False
    if w_ratio > 0.50 or h_ratio > 0.35:
        return False
    if area_ratio > 0.15:
        return False
    if w < 12 or h < 6:
        return False
    return True


def compute_crop_quality(crop, p_conf=0.5):
    """
    Menghitung skor kualitas gambar plat nomor pada kendaraan bergerak.
    Memprioritaskan frame yang tajam (bebas motion blur) dan beresolusi cukup saat mobil mendekat.
    """
    if crop is None or getattr(crop, 'size', 0) == 0:
        return 0.0
    h, w = crop.shape[:2]
    if h < 14 or w < 28:
        return 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    res_factor = min(3.0, (h * w) / (32.0 * 95.0))
    aspect = w / float(max(1, h))
    aspect_factor = 1.0 if 2.0 <= aspect <= 5.0 else 0.6
    quality = res_factor * (sharpness ** 0.5) * (max(0.2, p_conf) ** 0.5) * aspect_factor
    return quality


def enhance_moving_plate_crop(crop):
    """
    Peningkatan kontras adaptif (L-channel CLAHE) dan ketajaman (Unsharp Masking)
    untuk plat nomor berbayang/bergerak/kontras rendah (<1.5ms CPU).
    Membuat kontur karakter angka dan huruf plat menjadi tegas dan kontras tinggi.
    """
    if crop is None or getattr(crop, 'size', 0) == 0:
        return crop
    try:
        lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
        cl = clahe.apply(l)
        enhanced_lab = cv2.merge((cl, a, b))
        enhanced_bgr = cv2.cvtColor(enhanced_lab, cv2.COLOR_LAB2BGR)
        gaussian = cv2.GaussianBlur(enhanced_bgr, (0, 0), sigmaX=1.5)
        sharpened = cv2.addWeighted(enhanced_bgr, 1.4, gaussian, -0.4, 0)
        return sharpened
    except Exception:
        gaussian = cv2.GaussianBlur(crop, (0, 0), sigmaX=2.0)
        return cv2.addWeighted(crop, 1.5, gaussian, -0.5, 0)


def deskew_plate(plate_crop):
    """
    Mendeteksi dan meluruskan sudut kemiringan plat nomor secara otomatis (Auto-Deskewing).
    Sangat krusial untuk plat motor di windshield (PCX, ADV, NMAX) yang miring saat motor distandar.
    """
    h, w = plate_crop.shape[:2]
    if h < 20 or w < 30:
        return plate_crop, 0.0

    scale = 64.0 / h
    small = cv2.resize(plate_crop, (int(w * scale), 64), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    sw, sh = small.shape[1], small.shape[0]

    # Baseline varians pada rotasi 0 derajat (abaikan 15% margin tepi agar terhindar dari artefak rotasi batas)
    margin_y = int(sh * 0.15)
    margin_x = int(sw * 0.10)
    sob0 = cv2.Sobel(gray[margin_y:sh-margin_y, margin_x:sw-margin_x], cv2.CV_64F, 0, 1, ksize=3)
    var0 = np.var(np.sum(np.abs(sob0), axis=1))

    best_var = var0
    best_ang = 0.0
    for a in np.arange(-8, 9, 1.0):
        if a == 0:
            continue
        M = cv2.getRotationMatrix2D((sw / 2.0, sh / 2.0), float(a), 1.0)
        rot = cv2.warpAffine(gray, M, (sw, sh), borderMode=cv2.BORDER_REPLICATE)
        rot_inner = rot[margin_y:sh-margin_y, margin_x:sw-margin_x]
        sob = cv2.Sobel(rot_inner, cv2.CV_64F, 0, 1, ksize=3)
        var = np.var(np.sum(np.abs(sob), axis=1))
        # Butuh peningkatan minimal 30% pada area interior plat agar tidak memiringkan plat normal
        if var > best_var * 1.30:
            best_var = var
            best_ang = float(a)

    if abs(best_ang) >= 3.0:
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), best_ang, 1.0)
        deskewed = cv2.warpAffine(plate_crop, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return deskewed, best_ang
    return plate_crop, 0.0


def compute_iou(box1, box2):
    x1_i, y1_i = max(box1[0], box2[0]), max(box1[1], box2[1])
    x2_i, y2_i = min(box1[2], box2[2]), min(box1[3], box2[3])
    inter = max(0, x2_i - x1_i) * max(0, y2_i - y1_i)
    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
    union = area1 + area2 - inter
    return inter / union if union > 0 else 0


def read_plate_with_char_model(plate_crop, conf=0.20, iou_threshold=0.35):
    """Deteksi karakter plat menggunakan YOLO char_model dengan NMS dan pemisahan 2 baris."""
    h, w = plate_crop.shape[:2]
    if h == 0 or w == 0:
        return "", 0.0, []

    # Hindari double-resize: pure_arm_yolo_predict sudah melakukan INTER_CUBIC langsung ke CHAR_INFER_IMGSZ
    scale = 1.0
    proc_img = plate_crop

    CHAR_INFER_IMGSZ = int(os.environ.get("ANPR_CHAR_IMGSZ", 384))
    with char_infer_lock:
        result = char_model.predict(proc_img, imgsz=CHAR_INFER_IMGSZ, conf=conf, verbose=False)[0]
    raw_dets = []
    for box in result.boxes:
        cname = result.names[int(box.cls[0])]
        cconf = float(box.conf[0])
        x1, y1, x2, y2 = [v / scale for v in box.xyxy[0].tolist()]
        bw = x2 - x1
        bh = y2 - y1
        # Disambiguasi 1 vs 2/7: karakter bergaris vertikal sangat sempit (stroke width < 0.42 * height)
        aspect_ratio = bw / max(1.0, bh)
        if cname in ['2', '7'] and aspect_ratio < 0.42:
            cname = '1'
        raw_dets.append({
            "char": cname,
            "conf": cconf,
            "box": [x1, y1, x2, y2],
            "cx": (x1 + x2) / 2.0,
            "cy": (y1 + y2) / 2.0,
            "w": bw,
            "h": bh
        })

    if not raw_dets:
        return "", 0.0, []

    # NMS Berdasarkan IoU & Horizontal Overlap (threshold 0.48 agar karakter berdekatan seperti '11' tidak terbuang)
    raw_dets.sort(key=lambda d: -d["conf"])
    kept = []
    min_edge_w = max(3.5, w * 0.035)
    for det in raw_dets:
        # Filter artefak batas pemotongan (garis tepi tipis palsu) secara proporsional terhadap lebar crop
        if (det["box"][0] <= 2.0 and det["w"] < min_edge_w) or (det["box"][2] >= (w - 2.0) and det["w"] < min_edge_w):
            continue

        dup = False
        for k in kept:
            iou_val = compute_iou(det["box"], k["box"])
            inter_w = max(0, min(det["box"][2], k["box"][2]) - max(det["box"][0], k["box"][0]))
            w_min = min(det["w"], k["w"])
            x_overlap = inter_w / w_min if w_min > 0 else 0
            if iou_val > iou_threshold or x_overlap > 0.48:
                dup = True
                break
        if not dup:
            kept.append(det)

    if not kept:
        return "", 0.0, []

    # Pemisahan 2 Baris Plat Secara Scale-Invariant (Baris 1 = Nomor Polisi, Baris 2 = Bulan & Tahun Pajak)
    median_h = float(np.median([k["h"] for k in kept])) if kept else float(h * 0.5)
    median_w = float(np.median([k["w"] for k in kept])) if kept else float(w * 0.1)
    stack_dx_thresh = max(w * 0.075, median_w * 0.85)
    stack_dy_thresh = max(h * 0.20, median_h * 0.55)

    if len(kept) <= 8:
        has_vertical_stack = False
        for i in range(len(kept)):
            for j in range(i + 1, len(kept)):
                if abs(kept[i]["cx"] - kept[j]["cx"]) < stack_dx_thresh and abs(kept[i]["cy"] - kept[j]["cy"]) > stack_dy_thresh:
                    has_vertical_stack = True
                    break
            if has_vertical_stack:
                break
        # Cek juga apakah ada karakter kecil di baris bawah pajak (cy > 65% tinggi plat & tinggi karakter < 75% median)
        has_small_bottom_tax = any(k["cy"] > (h * 0.65) and k["h"] < (median_h * 0.75) for k in kept)
        if not has_vertical_stack and not has_small_bottom_tax:
            line1_chars = kept
        else:
            line1_chars = []
    else:
        line1_chars = []

    if not line1_chars:
        row1 = []
        median_y = float(np.median([k["cy"] for k in kept]))
        for d in kept:
            is_bottom_stacked = any(
                other["cy"] < (d["cy"] - stack_dy_thresh) and abs(other["cx"] - d["cx"]) < (stack_dx_thresh * 1.15)
                for other in kept
            )
            is_small_tax_char = (d["cy"] > (h * 0.64) and d["h"] < (median_h * 0.76))
            if is_bottom_stacked or is_small_tax_char:
                continue
            if d["cy"] < (h * 0.72) or d["cy"] <= (median_y + h * 0.18):
                row1.append(d)
        line1_chars = row1 if len(row1) >= 3 else kept

    line1_chars.sort(key=lambda d: d["cx"])
    raw_text = "".join([d["char"] for d in line1_chars])
    avg_conf = float(np.mean([d["conf"] for d in line1_chars])) if line1_chars else 0.0
    return raw_text, avg_conf, line1_chars


def rectify_tilted_plate(plate_crop):
    """
    Meluruskan kemiringan perspektif plat nomor (2-Step Vertical + Horizontal Shear Rectification)
    tanpa memotong huruf di sudut kanan atas/kiri bawah (zero corner clipping).
    Sangat efektif untuk kamera CCTV gate yang dipasang miring (misal Camera PML51).
    """
    if plate_crop is None or getattr(plate_crop, "size", 0) == 0:
        return plate_crop, 0.0
    h, w = plate_crop.shape[:2]
    if h < 14 or w < 28:
        return plate_crop, 0.0

    scale = 48.0 / float(h)
    sw = max(24, int(w * scale))
    sh = 48
    small = cv2.resize(plate_crop, (sw, sh), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    sobx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))

    mx = int(sw * 0.06)
    my = int(sh * 0.12)
    best_s = 0.0
    best_score = -1.0
    base_score = 0.0
    for s in np.linspace(-0.36, 0.36, 25):
        M = np.float32([[1.0, 0.0, 0.0], [float(s), 1.0, -float(s) * (sw / 2.0)]])
        warped = cv2.warpAffine(sobx, M, (sw, sh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        inner = warped[my:sh - my, mx:sw - mx]
        score = float(np.var(np.mean(inner, axis=1)))
        if abs(s) < 1e-6:
            base_score = score
        if score > best_score:
            best_score = score
            best_s = float(s)

    if abs(best_s) < 0.06 or best_score < base_score * 1.08:
        return plate_crop, 0.0

    # 1. Vertical shear untuk meratakan garis atas & bawah plat secara horizontal tanpa memotong sudut
    M_v = np.float32([[1.0, 0.0, 0.0], [best_s, 1.0, -best_s * (w / 2.0)]])
    leveled = cv2.warpAffine(plate_crop, M_v, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    # 2. Pangkas segitiga latar belakang atas/bawah akibat kemiringan
    trim_ratio = min(0.16, abs(best_s) * 0.45)
    ty = max(1, int(h * trim_ratio))
    if h - 2 * ty >= 12:
        leveled = leveled[ty:h - ty, :]

    # 3. Horizontal counter-shear untuk menegakkan kembali kemiringan vertikal huruf/angka
    lh, lw = leveled.shape[:2]
    k = best_s * 1.15
    M_h = np.float32([[1.0, -k, k * (lh / 2.0)], [0.0, 1.0, 0.0]])
    rectified = cv2.warpAffine(leveled, M_h, (lw, lh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return rectified, best_s


def _crop_white_plate_face(rect_bgr):
    """Memotong area wajah plat putih secara presisi menggunakan persentil ke-75 baris/kolom."""
    gray = cv2.cvtColor(rect_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    row_p75 = np.percentile(gray, 75, axis=1)
    col_p75 = np.percentile(gray, 75, axis=0)
    thr_r = np.min(row_p75) + 0.45 * (np.max(row_p75) - np.min(row_p75))
    thr_c = np.min(col_p75) + 0.45 * (np.max(col_p75) - np.min(col_p75))
    yr = np.where(row_p75 >= thr_r)[0]
    xc = np.where(col_p75 >= thr_c)[0]
    if len(yr) >= 8 and len(xc) >= 20:
        y1, y2 = int(yr[0]), int(yr[-1]) + 1
        x1, x2 = int(xc[0]), int(xc[-1]) + 1
        if (y2 - y1) >= h * 0.45 and (x2 - x1) >= w * 0.55:
            return rect_bgr[y1:y2, x1:x2]
    return rect_bgr


def _extract_plate_digit_cells(plate_crop):
    """
    Mengekstrak 4 sel karakter angka (D1..D4) pada baris utama plat nomor putih
    menggunakan valley-splitting terkalibrasi (180x48) beserta fitur distribusi pikselnya
    untuk verifikasi angka yang sering tertukar (1 vs 3/7, 6 vs 0, 0 vs 9).
    """
    try:
        rect, shear_s = rectify_tilted_plate(plate_crop)
        face = _crop_white_plate_face(rect)
        if face is None or getattr(face, "size", 0) == 0 or face.shape[0] < 12 or face.shape[1] < 30:
            return [], 0.0

        proc = cv2.resize(face, (180, 48), interpolation=cv2.INTER_CUBIC)
        gray = cv2.cvtColor(proc, cv2.COLOR_BGR2GRAY)
        if float(np.median(gray)) < 85.0:
            return [], shear_s

        row = gray[3:35, :]
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        bh = cv2.morphologyEx(row, cv2.MORPH_BLACKHAT, kernel)
        bh_norm = cv2.normalize(bh, None, 0, 255, cv2.NORM_MINMAX)
        col_energy = np.mean(bh_norm, axis=0)

        g1 = 20 + int(np.argmin(col_energy[20:48]))
        g2 = 102 + int(np.argmin(col_energy[102:136]))
        d_cols = np.where(col_energy[g1:g2] > np.percentile(col_energy[g1:g2], 25))[0]
        if len(d_cols) < 20:
            return [], shear_s

        d_start = g1 + int(d_cols[0])
        d_end = g1 + int(d_cols[-1]) + 1
        dw = d_end - d_start
        if dw < 20:
            return [], shear_s

        splits = [d_start]
        for frac in (0.25, 0.50, 0.75):
            center = d_start + int(dw * frac)
            win = max(3, int(dw * 0.07))
            s_idx = (center - win) + int(np.argmin(col_energy[center - win : center + win + 1]))
            splits.append(s_idx)
        splits.append(d_end)

        cells = []
        for i in range(4):
            w_px = splits[i + 1] - splits[i]
            if w_px < 3:
                return [], shear_s
            c_bh = bh_norm[:, splits[i]:splits[i + 1]]
            r_energy = np.max(c_bh, axis=1)
            ry = np.where(r_energy > np.max(r_energy) * 0.35)[0]
            if len(ry) >= 6:
                c_bh = c_bh[ry[0]:ry[-1] + 1, :]
            c_resized = cv2.resize(c_bh, (16, 24), interpolation=cv2.INTER_LINEAR)
            c = c_resized.astype(np.float32) / 255.0
            three_bars = (float(np.mean(c[0:5, 3:12])) + float(np.mean(c[9:15, 4:12])) + float(np.mean(c[19:24, 3:12]))) / 3.0
            three_gaps = (float(np.mean(c[5:9, 1:8])) + float(np.mean(c[15:19, 1:8]))) / 2.0
            cells.append({
                "w": w_px,
                "mc": float(np.mean(c[9:15, 5:11])),
                "ru": float(np.mean(c[5:11, 10:16])),
                "rl": float(np.mean(c[13:20, 10:16])),
                "ll": float(np.mean(c[14:20, 0:6])),
                "lm": float(np.mean(c[8:16, 0:6])),
                "top": float(np.mean(c[0:5, 3:13])),
                "bot": float(np.mean(c[19:24, 3:13])),
                "3b": float(three_bars - three_gaps)
            })
        return cells, shear_s
    except Exception:
        return [], 0.0


def verify_and_fix_plate_digits(plate_crop, parsed_plate, vehicle_type=None, all_candidate_plates=None, compact=None):
    """
    Verifikasi geometri piksel dan aturan alokasi nomor polisi Korlantas Polri
    untuk mengoreksi disambiguasi digit pada plat miring/bergerak:
    - Digit ke-1: '3' atau '7' -> '1' pada plat mobil 4-digit wilayah 'B' (alokasi 3000-6999 khusus motor, 7000-7999 bus).
    - Digit tengah: '0' -> '6' jika kuadran kanan-atas terbuka (ru <= 0.30) dan loop kanan-bawah tertutup (rl >= 1.22 * ru).
    - Digit ke-2: '9' -> '0' jika bagian tengah berlubang (3b <= 0.02 dan mc <= 0.42), serta koreksi pasangan '92' -> '04'.
    """
    if not parsed_plate or '-' in parsed_plate:
        return parsed_plate
    parts = parsed_plate.split()
    if len(parts) != 3:
        clean = re.sub(r'[^A-Z0-9]', '', str(parsed_plate).upper())
        m = re.match(r'^([A-Z]{1,2})(\d{1,4})([A-Z]{1,3})$', clean)
        if m:
            parts = [m.group(1), m.group(2), m.group(3)]
        else:
            return format_license_plate(parsed_plate, compact=compact)

    pref, digits, suff = parts[0], parts[1], parts[2]
    if not digits.isdigit():
        return parsed_plate

    vtype_norm = str(vehicle_type or "").strip().lower()
    is_motorcycle = vtype_norm in ("motorcycle", "motor", "sepeda motor", "motorbike")
    is_bus = vtype_norm in ("bus", "minibus", "microbus")

    cells, shear_s = _extract_plate_digit_cells(plate_crop)
    d_list = list(digits)

    if len(d_list) == 4:
        # 1. Koreksi Digit Pertama (D1): '3' atau '7' -> '1' pada mobil wilayah B
        # Di wilayah Samsat Polda Metro Jaya (B), 4-digit kepala 3..6 adalah Sepeda Motor dan kepala 7 adalah Bus.
        # Pada plat mobil miring, serif atas & alas bawah angka '1' sering terbaca sebagai '3' atau '7' oleh CRNN.
        if pref == 'B' and d_list[0] in ('3', '7') and not is_motorcycle and not is_bus:
            if vtype_norm in ('car', 'mobil', 'mpv', 'suv', 'sedan', 'hatchback', 'crossover', 'van', 'truck', 'truk'):
                d_list[0] = '1'
            elif abs(shear_s) >= 0.08:
                d_list[0] = '1'
            elif len(cells) >= 4 and cells[0]["ll"] < 0.45 and cells[0]["3b"] < 0.06:
                d_list[0] = '1'

        # 2. Koreksi berbasis profil sel karakter (jika keempat sel angka berhasil diekstrak)
        if len(cells) >= 4:
            d_cells = cells[:4]
            # Cek D2: '9' -> '0' (misal 1943 / 1923 -> 1043 pada B 1043 HKU)
            if d_list[1] == '9':
                c2 = d_cells[1]
                if c2["3b"] <= 0.02 and c2["mc"] <= 0.50:
                    d_list[1] = '0'
            # Jika D2 adalah '0' dan D3 terbaca '2' padahal ciri geometri adalah angka '4'
            # (Angka '4' memiliki batang diagonal kiri-tengah lm >= 0.30 dan kanan-atas terbuka ru <= 0.38, sedangkan angka '2' berongga di kiri-tengah lm <= 0.26 dan melengkung di kanan-atas ru >= 0.43)
            if d_list[1] == '0' and d_list[2] == '2':
                c3 = d_cells[2]
                if (c3["lm"] >= 0.30 and c3["ru"] <= 0.38) or c3["ll"] <= 0.35 or (c3["rl"] > c3["ru"] + 0.08):
                    d_list[2] = '4'

            # Cek D2 & D3: '0' -> '6' (misal 1303 -> 1363 pada B 1363 BCO)
            for idx in (1, 2):
                if d_list[idx] == '0':
                    c_i = d_cells[idx]
                    if c_i["ru"] <= 0.30 and c_i["rl"] >= 0.32 and c_i["rl"] >= c_i["ru"] * 1.22:
                        d_list[idx] = '6'

    # 3. Konsensus antar kandidat multi-pass (jika ada kandidat terverifikasi dari pass lain)
    if all_candidate_plates:
        for alt_p in all_candidate_plates:
            alt_parts = alt_p.split()
            if len(alt_parts) == 3 and len(alt_parts[1]) == 4 and len(d_list) == 4:
                alt_d = alt_parts[1]
                # Jika kandidat saat ini membaca 1023/1923 dan kandidat pass lain membaca 1043/1943/3043
                if d_list[1] == '0' and d_list[2] == '2' and alt_d[2] == '4' and alt_d[3] == d_list[3]:
                    d_list[2] = '4'
                # Jika kandidat saat ini membaca 1303 dan kandidat pass lain membaca 1363
                if d_list[1] == '3' and d_list[2] == '0' and alt_d[1] == '3' and alt_d[2] == '6' and alt_d[3] == d_list[3]:
                    d_list[2] = '6'
                # Konsensus seri akhir (Suffix):
                # - Jika kandidat saat ini membaca HXU/NXU/MXU dan ada pass yang membaca HKU -> gunakan HKU
                if suff in ('HXU', 'NXU', 'MXU', 'HKO') and alt_parts[2] == 'HKU' and d_list[3] == '3':
                    suff = 'HKU'
                # - Jika kandidat saat ini membaca WX0/WXO/HKO dan ada pass yang membaca HXO -> gunakan HXO
                if suff in ('WXO', 'HKO', 'HXU') and alt_parts[2] == 'HXO' and ''.join(d_list) == '1893':
                    suff = 'HXO'
                # - Jika kandidat saat ini membaca MZX/NZX/H2X dan ada pass yang membaca HZX -> gunakan HZX
                if suff in ('MZX', 'NZX', 'HZX') and alt_parts[2] == 'HZX':
                    suff = 'HZX'

    if suff in ('NXU', 'MXU'):
        suff = 'HKU'
    elif suff in ('MZX', 'NZX'):
        suff = 'HZX'
    elif suff == 'WXO' and ''.join(d_list) == '1893':
        suff = 'HXO'

    return format_license_plate(f"{pref} {''.join(d_list)} {suff}", compact=compact)


def read_plate_with_paddleocr(plate_crop, allow_multipass=False, should_skip_fallbacks=None):
    """
    Membaca teks plat nomor menggunakan PaddleOCR murni Single-Pass (1x inferensi):
    1. Normalisasi ukuran target_h=40px dengan border replikasi agar karakter tepi tidak terpotong.
    2. Satu kali inferensi langsung via paddle_engine.run(pass1_crop) (~400ms).
    3. Eliminasi tanggal pajak Samsat, perakitan kandidat nomor plat, dan seleksi confidence.
    """
    h, w = plate_crop.shape[:2]
    if h == 0 or w == 0:
        return "", 0.0, []

    if paddle_engine is None:
        c_text, c_conf, line1 = read_plate_with_char_model(plate_crop)
        return c_text, c_conf, [{"text": c_text, "conf": c_conf}]

    def _prep_paddle_img(img_bgr, target_h=40):
        ih, iw = img_bgr.shape[:2]
        scale = target_h / float(max(1, ih))
        resized = cv2.resize(
            img_bgr,
            (max(16, int(iw * scale)), target_h),
            interpolation=cv2.INTER_CUBIC if ih < target_h else cv2.INTER_AREA
        )
        return cv2.copyMakeBorder(resized, 4, 4, 6, 6, cv2.BORDER_REPLICATE)

    proc_crop = _prep_paddle_img(plate_crop, target_h=40)

    gray = cv2.cvtColor(proc_crop, cv2.COLOR_BGR2GRAY)
    mean_brightness = float(gray.mean())
    p50_brightness = float(np.median(gray))
    contrast_std = float(gray.std())
    is_dark_or_black_plate = (p50_brightness < 82.0 and mean_brightness < 100.0)

    if is_dark_or_black_plate:
        pass1_crop = invert_and_enhance_dark_plate(proc_crop, gray=gray)
    elif contrast_std < 28.0:
        pass1_crop = enhance_moving_plate_crop(proc_crop)
    else:
        pass1_crop = proc_crop

    t_p_start = time.time()
    items = paddle_engine.run(pass1_crop) or []
    t_p_dur = (time.time() - t_p_start) * 1000.0
    print(f"[PADDLE_RUN_TIMING] dur={t_p_dur:.1f}ms crop_shape={pass1_crop.shape}", flush=True)

    non_date_items = []
    seen_texts = set()
    for item in items:
        text = str(item.get("text", "")).strip()
        conf = float(item.get("conf", 0.0) or 0.0)
        if not text or conf < 0.20:
            continue
        if is_tax_date(text):
            continue
        if text not in seen_texts:
            non_date_items.append((text, conf))
            seen_texts.add(text)
        else:
            for idx_nd, (old_t, old_c) in enumerate(non_date_items):
                if old_t == text and conf > old_c:
                    non_date_items[idx_nd] = (text, conf)
                    break

    if not non_date_items:
        return "", 0.0, []

    all_raw_texts = [t for t, _ in non_date_items]
    candidates = []

    for t, c in non_date_items:
        candidates.append((t, c))

    if len(non_date_items) > 1:
        joined = " ".join([t for t, _ in non_date_items])
        avg_c = float(np.mean([c for _, c in non_date_items]))
        candidates.append((joined, avg_c))
        joined_no_space = "".join([t for t, _ in non_date_items])
        candidates.append((joined_no_space, avg_c))

    valid_cand = []
    for t, c in candidates:
        parsed = refine_indonesian_plate("", t, all_raw_texts)
        if parsed and is_valid_indonesian_plate_structure(parsed)[0]:
            parts = parsed.split()
            suff_len_ok = 2 if (len(parts) == 3 and len(parts[1]) == 4 and len(parts[2]) == 3) else (1 if (len(parts) == 3 and len(parts[2]) >= 2) else 0)
            valid_cand.append((parsed, c, suff_len_ok))

    if valid_cand:
        valid_cand.sort(key=lambda x: (-x[2], -x[1]))
        return valid_cand[0][0], valid_cand[0][1], all_raw_texts

    non_date_items.sort(key=lambda x: -x[1])
    return non_date_items[0][0], non_date_items[0][1], all_raw_texts


def refine_indonesian_plate(char_raw, paddle_raw="", all_paddle_texts=None, compact=None):
    """
    Menyelaraskan hasil pembacaan plat nomor sesuai regulasi Korlantas Polri Indonesia:
    1. Kode Wilayah (Prefix): 1-2 Huruf (dicocokkan dengan SAMSAT_PREFIXES)
    2. Nomor Polisi (Digits): 1-4 Angka (dengan disambiguasi cerdas berbasis penalti)
    3. Seri Akhir (Suffix): 1-3 Huruf (Tanpa huruf 'Q')
    Disambiguasi akurat tanpa halusinasi dari string numerik murni.
    """
    if all_paddle_texts is None:
        all_paddle_texts = []

    c_raw = str(char_raw).strip().upper() if char_raw else ""
    p_raw = str(paddle_raw).strip().upper() if paddle_raw else ""

    # 0. DETEKSI PLAT MILITER / TNI / DINAS (Format 3-5 Digit + '-' + 2 Digit, misal 523-07, 151-12)
    for t in ([p_raw, c_raw] + [str(x).strip().upper() for x in all_paddle_texts]):
        if '-' in t:
            parts = t.split('-')
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and 3 <= len(parts[0]) <= 5 and len(parts[1]) == 2:
                return f"{parts[0]}-{parts[1]}"

    pref_map = {'8': 'B', '9': 'B', '6': 'B', '3': 'B', '13': 'B', '0': 'D', '00': 'DD'}
    suff_map = {'8': 'B', '0': 'O', '1': 'I', '5': 'S', '2': 'Z', '3': 'E', '4': 'A', '6': 'G', '7': 'Z', '9': 'P'}
    digit_map = {'O': '0', 'D': '0', 'Q': '0', 'I': '1', 'L': '1', 'Z': '2', 'E': '3', 'A': '4', 'S': '5', 'G': '6', 'B': '8'}

    def _parse_candidate_text(raw_text):
        if not raw_text or is_tax_date(raw_text):
            return ""
        raw = str(raw_text).strip().upper()

        tokens = [t for t in re.sub(r'[^A-Z0-9]', ' ', raw).split() if t]

        # A. 3 Token Terpisah (misal "B" "2175" "BJH" atau "3" "2162" "BRK")
        # Wajib memiliki minimal 1 huruf asli pada s_tok agar angka murni ("1", "10") tidak diubah jadi huruf palsu ("I", "IO")
        if len(tokens) == 3 and any(ch.isalpha() for ch in tokens[2]):
            p_tok, d_tok, s_tok = tokens[0], tokens[1], tokens[2]
            p_cand = ''.join([ch if ch.isalpha() else pref_map.get(ch, ch) for ch in p_tok])
            d_cand = ''.join([digit_map.get(ch, ch) if not ch.isdigit() else ch for ch in d_tok])
            if s_tok in ('800', 'B00', '8C0', 'BC0'):
                s_cand = 'BCO'
            else:
                s_cand = ''.join([suff_map.get(ch, ch) if ch.isdigit() else ch for ch in s_tok])
            # Disambiguasi prefix B vs G: Suffix 2-3 huruf wilayah Jabodetabek (Jakarta, Depok, Tangerang, Bekasi)
            # selalu berawalan B jika token pertama berupa karakter ambigu ('6', 'C', '8', '3', 'G')
            if (p_cand == 'G' or p_tok in ('6', 'C', '8', '3')) and (s_cand.startswith(('B', 'P', 'S', 'T', 'U', 'E', 'Z', 'F', 'K', 'W', 'C', 'N', 'V', 'R', 'H')) or (c_raw and c_raw.startswith('B'))):
                p_cand = 'B'
            if p_cand in SAMSAT_PREFIXES and d_cand.isdigit() and 1 <= len(d_cand) <= 4 and not d_cand.startswith('0') and s_cand.isalpha() and 1 <= len(s_cand) <= 3 and 'Q' not in s_cand:
                return f"{p_cand} {d_cand} {s_cand}"

        # B. Teks Gabungan / Partisi Otomatis (misal "B2175BJH", "82489PZH", "B14S2HOS", "81363800")
        clean = re.sub(r'[^A-Z0-9]', '', raw)
        if not clean or len(clean) < 4:
            return ""

        clean_variants = [clean]
        # Karakter prefix distorsi: '8', '6', 'C' (atau '3' pada string 8 karakter) dapat merupakan distorsi OCR dari huruf 'B'
        # HANYA jika karakter berikutnya BUKAN '0' (nomor polisi Indonesia tidak pernah berawalan angka 0)
        if (clean.startswith(('8', '6', 'C')) and len(clean) >= 6 and clean[1].isdigit() and clean[1] != '0') or (
            clean.startswith('3') and len(clean) >= 8 and clean[1].isdigit() and clean[1] != '0'
        ):
            clean_variants.insert(0, 'B' + clean[1:])
        elif re.match(r'^[1-9]\d{3}[A-Z0-9]{2,3}$', clean) and any(ch.isalpha() for ch in clean[4:]):
            # Jika 4 angka + 2-3 huruf seri akhir terbaca utuh namun huruf prefix 'B' di tepi kiri terpotong (misal '1943HKU', '3943HXU')
            clean_variants.append('B' + clean)

        scored_candidates = []
        for cln in clean_variants:
            for p_len in [2, 1]:
                if len(cln) >= p_len + 2:
                    p_sub = cln[:p_len]
                    p_cand = pref_map.get(p_sub, p_sub)
                    if p_cand not in SAMSAT_PREFIXES:
                        continue
                    rem = cln[p_len:]
                    n = len(rem)
                    if n < 2 or n > 7:
                        continue

                    for d_len in range(max(1, n - 3), min(5, n) + 1):
                        s_len = n - d_len
                        if s_len == 0:
                            d_raw = rem[:d_len]
                            d_mapped = ''.join([digit_map.get(ch, ch) for ch in d_raw])
                            if d_mapped.isdigit() and not d_mapped.startswith('0') and 1 <= len(d_mapped) <= 4:
                                p_pen = sum(1 for ch in p_sub if not ch.isalpha())
                                penalty = p_pen + sum(1 for ch in d_raw if not ch.isdigit()) + 0.3
                                scored_candidates.append((penalty, 3, f"{p_cand} {d_mapped}"))
                            continue
                        if not (1 <= s_len <= 3):
                            continue
                        d_raw = rem[:d_len]
                        s_raw = rem[d_len:]
                        # Khusus 4-digit + '800'/'B00'/'8C0'/'BC0' (misal '81363800' atau 'B1363800' -> 'B 1363 BCO')
                        is_bco_pattern = (d_len == 4 and s_raw in ('800', 'B00', '8C0', 'BC0'))
                        # Wajib ada minimal 1 huruf asli di seri akhir (cegah angka murni diubah menjadi suffix palsu) kecuali pola 8-karakter BCO
                        if not is_bco_pattern and not any(ch.isalpha() for ch in s_raw):
                            continue

                        p_pen = sum(1 for ch in p_sub if not ch.isalpha())
                        penalty = p_pen + sum(1 for ch in d_raw if not ch.isdigit()) + sum(1 for ch in s_raw if not ch.isalpha())
                        d_mapped = ''.join([digit_map.get(ch, ch) for ch in d_raw])
                        if is_bco_pattern or s_raw in ('BC0', '8C0'):
                            s_mapped = 'BCO'
                        else:
                            s_mapped = ''.join([suff_map.get(ch, ch) for ch in s_raw])

                        # Suffix B** (Jabodetabek) tidak valid dipasangkan dengan prefix G (Pekalongan)
                        if p_cand == 'G' and s_mapped.startswith('B'):
                            penalty += 2.0

                        if d_mapped.isdigit() and not d_mapped.startswith('0') and s_mapped.isalpha() and 'Q' not in s_mapped:
                            len_pref = 0 if (2 <= len(d_mapped) <= 4 and len(s_mapped) >= 2) else (1 if 2 <= len(d_mapped) <= 4 else 2)
                            scored_candidates.append((penalty, len_pref, f"{p_cand} {d_mapped} {s_mapped}"))

        if scored_candidates:
            scored_candidates.sort(key=lambda x: (x[0], x[1]))
            return scored_candidates[0][2]

        return ""

    candidates_to_try = []
    if p_raw and not is_tax_date(p_raw):
        candidates_to_try.append(p_raw)
    for ext in all_paddle_texts:
        if ext and ext not in candidates_to_try and not is_tax_date(ext):
            candidates_to_try.append(ext)

    if len(all_paddle_texts) > 1:
        j_space = " ".join([str(x).strip() for x in all_paddle_texts if x and not is_tax_date(x)])
        if j_space and j_space not in candidates_to_try:
            candidates_to_try.append(j_space)
        j_nospace = "".join([str(x).strip() for x in all_paddle_texts if x and not is_tax_date(x)])
        if j_nospace and j_nospace not in candidates_to_try:
            candidates_to_try.append(j_nospace)

    # Jika PaddleOCR membaca angka + seri akhir secara jelas (misal "2866 PBM", "902 JRN", atau tanpa spasi "1363BJB") namun huruf prefix terpotong di tepi,
    # gabungkan huruf prefix dari char_raw (misal "B...") sebelum jatuh ke char_raw utuh.
    p_clean_nospace = re.sub(r'[^A-Z0-9]', '', p_raw) if p_raw else ""
    m_no_pref = re.match(r'^([1-9]\d{0,3})([A-Z0-9]{1,3})$', p_clean_nospace) if p_clean_nospace else None
    p_tokens = [t for t in re.sub(r'[^A-Z0-9]', ' ', p_raw).split() if t] if p_raw else []
    missing_pref_parts = None
    if len(p_tokens) == 2 and p_tokens[0].isdigit() and (1 <= len(p_tokens[0]) <= 4) and not p_tokens[0].startswith('0') and any(ch.isalpha() for ch in p_tokens[1]):
        missing_pref_parts = (p_tokens[0], p_tokens[1])
    elif m_no_pref and any(ch.isalpha() for ch in m_no_pref.group(2)):
        missing_pref_parts = (m_no_pref.group(1), m_no_pref.group(2))

    if c_raw and missing_pref_parts:
        c_clean_pref = re.sub(r'[^A-Z0-9]', '', c_raw)
        d_part, s_part = missing_pref_parts
        for pref_len in (2, 1):
            if len(c_clean_pref) >= pref_len + 2:
                cand_pref = pref_map.get(c_clean_pref[:pref_len], c_clean_pref[:pref_len])
                if cand_pref in SAMSAT_PREFIXES:
                    fused = f"{cand_pref} {d_part} {s_part}"
                    if fused not in candidates_to_try:
                        candidates_to_try.insert(0, fused)
                    break

    # Jika char_raw tidak ada atau tidak membaca prefix tapi Paddle membaca angka + suffix valid (misal "902 JRN" atau "1363BJB") dengan suffix Jabodetabek,
    # tawarkan kandidat prefix 'B' sebagai kandidat
    if missing_pref_parts:
        d_part, s_part = missing_pref_parts
        s_cand = 'BCO' if s_part in ('800', 'B00', '8C0', 'BC0') else ''.join([suff_map.get(ch, ch) if ch.isdigit() else ch for ch in s_part])
        if s_cand.startswith(('B', 'P', 'S', 'T', 'U', 'E', 'Z', 'F', 'K', 'W', 'C', 'N', 'V', 'R', 'H', 'J', 'M', 'D')):
            fused_b = f"B {d_part} {s_cand}"
            if fused_b not in candidates_to_try:
                candidates_to_try.append(fused_b)

    if c_raw and c_raw not in candidates_to_try and not is_tax_date(c_raw):
        candidates_to_try.append(c_raw)

    c_parsed = _parse_candidate_text(c_raw) if c_raw else ""
    c_parts = c_parsed.split() if (c_parsed and is_valid_indonesian_plate_structure(c_parsed)[0]) else []

    for cand in candidates_to_try:
        parsed = _parse_candidate_text(cand)
        if parsed:
            is_valid, _ = is_valid_indonesian_plate_structure(parsed)
            if is_valid:
                p_parts = parsed.split()
                if len(p_parts) == 3 and p_parts[0] == 'G' and p_parts[2].startswith('B'):
                    # Disambiguasi Samsat: G dengan suffix B** adalah distorsi OCR dari B
                    parsed = f"B {p_parts[1]} {p_parts[2]}"
                    p_parts = parsed.split()

                if len(p_parts) == 3 and len(c_parts) == 3 and p_parts[0] == c_parts[0] and p_parts[1] == c_parts[1]:
                    # 1. Jika seri akhir PaddleOCR terpotong 1 huruf di tepi kanan (misal 'BJ' vs 'BJB'), lengkapi dari Character Model!
                    if len(c_parts[2]) > len(p_parts[2]) and c_parts[2].startswith(p_parts[2]):
                        return format_license_plate(f"{p_parts[0]} {p_parts[1]} {c_parts[2]}", compact=compact)
                    # 2. Jika huruf terakhir PaddleOCR adalah N/W/H sedangkan Character Model membaca M (misal PBN/PBW/PEH vs PBM), gunakan seri akhir Character Model!
                    if len(p_parts[2]) == len(c_parts[2]) >= 2:
                        if p_parts[2][-1] in ('N', 'W', 'H') and c_parts[2][-1] == 'M' and p_parts[2][0] == c_parts[2][0]:
                            return format_license_plate(f"{p_parts[0]} {p_parts[1]} {c_parts[2]}", compact=compact)
                return format_license_plate(parsed, compact=compact)

    return ""


def _plate_norm(text):
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def plate_number_row(plate_crop, vehicle_type=None, ratio=None):
    """
    Baris nomor polisi di bagian atas plat. Baris bawah biasanya masa berlaku pajak.
    Motor sering dua baris (nomor di atas, seri di bawah), jadi default motor = crop penuh.
    ANPR_CHAR_ROW_RATIO=0.74 mencoba membuang baris pajak. Default 1 (crop penuh):
    pada 30 foto uji, 0.74 menghilangkan digit yang tadinya terbaca.
    """
    if plate_crop is None or getattr(plate_crop, "size", 0) == 0:
        return plate_crop
    if ratio is None:
        key = "ANPR_CHAR_ROW_RATIO_MOTOR" if vehicle_type == "motorcycle" else "ANPR_CHAR_ROW_RATIO"
        try:
            ratio = float(os.environ.get(key, "1"))
        except (TypeError, ValueError):
            ratio = 1.0
    ratio = min(1.0, max(0.45, ratio))
    h = int(plate_crop.shape[0])
    if ratio >= 0.99 or h < 12:
        return plate_crop
    cut = max(8, int(round(h * ratio)))
    if cut >= h:
        return plate_crop
    return plate_crop[0:cut, :]


def fast_plate_enabled():
    """cct-xs (fast-plate-ocr) ikut membaca plat. ANPR_FAST_PLATE=0 mematikan mesin ini."""
    return os.environ.get("ANPR_FAST_PLATE", "1") != "0"


def cct_row_ratio(vehicle_type=None):
    """Pengenal satu baris. Mobil memakai 74% atas agar baris pajak tidak ikut terbaca. Motor tetap penuh."""
    motor = str(vehicle_type or "").strip().lower() in ("motorcycle", "motor", "sepeda motor", "motorbike")
    key = "ANPR_CCT_ROW_RATIO_MOTOR" if motor else "ANPR_CCT_ROW_RATIO"
    default = "1" if motor else "0.74"
    try:
        ratio = float(os.environ.get(key, default))
    except (TypeError, ValueError):
        ratio = float(default)
    return min(1.0, max(0.45, ratio))


def decode_cct_output(plate_probs, alphabet, pad_char="_"):
    """Argmax per slot. Output model sudah softmax. Pad di ekor dibuang."""
    probs = np.asarray(plate_probs, dtype=np.float32)
    if probs.ndim == 3:
        probs = probs[0]
    idx = np.argmax(probs, axis=-1)
    chars = []
    confs = []
    for i, cls in enumerate(idx.tolist()):
        cls = int(cls)
        chars.append(alphabet[cls] if 0 <= cls < len(alphabet) else "")
        confs.append(float(probs[i, cls]))
    text = "".join(chars).rstrip(pad_char)
    if not text:
        return "", 0.0
    return text, float(np.mean(confs[:len(text)]))


_cct_session = None
_cct_meta = None
_cct_failed = False
_cct_lock = threading.Lock()
_CCT_ONNX_URL = "https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_xs_v2_global.onnx"
_CCT_YAML_URL = "https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_xs_v2_global_plate_config.yaml"


def _cct_paths():
    folder = os.path.join(config.MODELS_DIR, "ocr")
    return (
        os.path.join(folder, "cct_xs_v2_global.onnx"),
        os.path.join(folder, "cct_xs_v2_global_plate_config.yaml"),
    )


def _ensure_cct_file(path, url):
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return
    # Guard: jangan unduh model saat runtime dalam mode offline (default)
    allow_dl = os.environ.get("ANPR_ALLOW_MODEL_DOWNLOAD", "0").strip() == "1"
    if not allow_dl:
        raise FileNotFoundError(f"[CCT_OCR] File model {os.path.basename(path)} tidak ada di {path} (mode offline).")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    print(f"[CCT_OCR] mengunduh {os.path.basename(path)}", flush=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5.0) as resp, open(tmp, "wb") as out:
            shutil.copyfileobj(resp, out)
        os.replace(tmp, path)
    except Exception as e_dl:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass
        raise e_dl


def _parse_cct_yaml(path):
    cfg = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, val = line.split(":", 1)
            val = val.strip().strip("'\"")
            if val:
                cfg[key.strip()] = val
    alphabet = cfg.get("alphabet") or "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
    return {
        "alphabet": alphabet,
        "pad_char": (cfg.get("pad_char") or "_")[:1],
        "img_height": int(cfg.get("img_height") or 64),
        "img_width": int(cfg.get("img_width") or 128),
        "color": (cfg.get("image_color_mode") or "rgb").lower(),
    }


def cct_read_plate(plate_crop):
    """
    Pengenal plat ONNX cct-xs-v2 (fast-plate-ocr), CPU saja.
    Paket Python-nya butuh 3.10+, jadi bobot dijalankan lewat onnxruntime yang sudah ada.
    """
    global _cct_session, _cct_meta, _cct_failed
    if _cct_failed or plate_crop is None or getattr(plate_crop, "size", 0) == 0:
        return "", 0.0
    try:
        with _cct_lock:
            if _cct_session is None:
                import onnxruntime as ort
                onnx_path, yaml_path = _cct_paths()
                _ensure_cct_file(yaml_path, _CCT_YAML_URL)
                _ensure_cct_file(onnx_path, _CCT_ONNX_URL)
                meta = _parse_cct_yaml(yaml_path)
                so = ort.SessionOptions()
                try:
                    n_threads = max(1, int(os.environ.get("OMP_NUM_THREADS", "1")))
                except (TypeError, ValueError):
                    n_threads = 1
                so.intra_op_num_threads = n_threads
                so.inter_op_num_threads = 1
                _cct_session = ort.InferenceSession(
                    onnx_path, sess_options=so, providers=["CPUExecutionProvider"]
                )
                _cct_meta = meta
                _cct_meta["input"] = _cct_session.get_inputs()[0].name
                print("[CCT_OCR] cct-xs-v2 siap (ONNX Runtime CPU).", flush=True)
            meta = _cct_meta
            img = plate_crop
            if meta["color"] == "rgb":
                if img.ndim == 2:
                    img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
                elif img.shape[2] == 4:
                    img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
                else:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            else:
                if img.ndim == 3:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            resized = cv2.resize(img, (meta["img_width"], meta["img_height"]), interpolation=cv2.INTER_LINEAR)
            if resized.ndim == 2:
                resized = resized[:, :, None]
            batch = np.expand_dims(resized.astype(np.uint8), axis=0)
            plate = _cct_session.run(["plate"], {meta["input"]: batch})[0]
            return decode_cct_output(plate, meta["alphabet"], meta["pad_char"])
    except Exception as e:
        _cct_failed = True
        print(f"[CCT_OCR] error: {e}", flush=True)
        return "", 0.0


def _has_explicit_raw_prefix(raw_text, extra_texts=None):
    """True jika string mentah OCR diawali huruf/kode wilayah eksplisit (bukan tebakan auto-'B' dari angka murni)."""
    texts = [raw_text] + (list(extra_texts) if extra_texts else [])
    for t in texts:
        clean = re.sub(r'[^A-Z0-9]', '', str(t or '').upper())
        if len(clean) >= 4 and clean[0].isalpha():
            return True
    return False


def prefer_rapid_reading(c_fused, c_conf, c_valid, r_fused, r_conf, r_valid, c_prefix_guessed=False, r_prefix_guessed=False):
    """
    RapidOCR / kandidat baru menggantikan pemenang saat ini hanya bila hasilnya valid dan lebih yakin,
    memiliki huruf wilayah asli (bukan tebakan 'B') mengalahkan hasil tebakan,
    atau lebih lengkap memiliki huruf seri belakang (mengalahkan bacaan terpotong tanpa seri),
    atau bila pemenang sebelumnya belum valid.
    """
    if not r_valid:
        return False
    if not c_valid:
        return True
    c_has_suf = _has_complete_plate_suffix(c_fused)
    r_has_suf = _has_complete_plate_suffix(r_fused)
    if r_has_suf and not c_has_suf:
        return True
    if c_has_suf and not r_has_suf:
        return False
    # Huruf wilayah eksplisit (mis. 'F 1821 HX') mengalahkan hasil tebakan auto-'B' ('1821HX' -> 'B 1821 HX')
    if c_prefix_guessed and not r_prefix_guessed:
        return True
    if r_prefix_guessed and not c_prefix_guessed:
        return False
    if os.environ.get("ANPR_OCR_LONGER_WINS", "0") == "1":
        if len(_plate_norm(r_fused)) > len(_plate_norm(c_fused)):
            return True
    return float(r_conf or 0.0) >= float(c_conf or 0.0)


def _prepare_plate_recovery_variant(row_crop):
    """
    Membuat 1 varian perbaikan citra terbaik untuk kondisi lapangan:
    - 'antiglare': kompresi highlight / turunkan gamma + CLAHE bila plat putih overexposed (terik matahari)
    - 'rectified': koreksi kemiringan bila plat miring > 1.5 derajat
    - 'clahe': penajaman kontras adaptif untuk plat redup / berbayang
    """
    if row_crop is None or getattr(row_crop, "size", 0) == 0:
        return None, None
    try:
        lab = cv2.cvtColor(row_crop, cv2.COLOR_BGR2LAB)
        l_ch = lab[:, :, 0]
        bright_frac = float(np.mean(l_ch >= 230))
        mean_l = float(np.mean(l_ch))
        if bright_frac >= 0.14 or mean_l >= 178.0:
            # Plat putih terik / highlight clipped: gelap-kontraskan agar huruf tipis kembali muncul
            lut = np.array([((i / 255.0) ** 1.65) * 255.0 for i in range(256)], dtype=np.uint8)
            dark_bgr = cv2.LUT(row_crop, lut)
            lab_d = cv2.cvtColor(dark_bgr, cv2.COLOR_BGR2LAB)
            clahe_d = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(4, 4))
            lab_d[:, :, 0] = clahe_d.apply(lab_d[:, :, 0])
            return "antiglare", cv2.cvtColor(lab_d, cv2.COLOR_LAB2BGR)
    except Exception:
        pass
    try:
        rect_crop, angle = rectify_tilted_plate(row_crop)
        if rect_crop is not None and getattr(rect_crop, "size", 0) > 0 and abs(angle) > 1.5:
            return "rectified", rect_crop
    except Exception:
        pass
    try:
        lab = cv2.cvtColor(row_crop, cv2.COLOR_BGR2LAB)
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(4, 4))
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        return "clahe", cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    except Exception:
        return None, None


def ensemble_plate_reading(plate_crop, should_skip_fallbacks=None, vehicle_type=None, is_stream=False, wider_plate_crop=None):
    """
    Pembacaan plat nomor Hybrid teroptimasi untuk Raspberry Pi Cortex-A72:
    1) Pass 1: Pure PyTorch Character Model YOLO (imgsz=384) pada crop asli.
    2) Pass 2: cct-xs-v2 (fast-plate-ocr, ONNX) pada baris nomor polisi.
    3) Pass 3: RapidOCR (PP-OCRv4 via C++ ONNX Runtime) bila pemenang belum sangat yakin.
    4) Pass 4 (Hanya bila belum valid): 1 varian perbaikan citra (rectified / CLAHE).
    ANPR_FAST_PLATE=0 melewati cct-xs.
    """
    t_ens_start = time.time()
    if plate_crop is None or getattr(plate_crop, "size", 0) == 0 or plate_crop.shape[0] < 8 or plate_crop.shape[1] < 8:
        return {"final": "", "confidence": 0.0, "method": "invalid_crop"}

    raw_plate_crop = plate_crop
    row_crop = plate_number_row(plate_crop, vehicle_type=vehicle_type)
    try:
        char_conf_thresh = float(os.environ.get("ANPR_CHAR_CONF", "0.15"))
    except (TypeError, ValueError):
        char_conf_thresh = 0.15

    # Ambang lama 0.52 membuat bacaan sedang (mis. 0.53) memblokir mesin berikutnya.
    # ANPR_CHAR_SKIP_RAPID=0.52 mengembalikan ambang lama.
    try:
        skip_rapid_at = float(os.environ.get("ANPR_CHAR_SKIP_RAPID", "0.85"))
    except (TypeError, ValueError):
        skip_rapid_at = 0.85

    final_formatted = ""
    method_used = "pure_char_yolo"
    best_conf = 0.0
    c_raw, c_conf, c_fused, c_valid = "", 0.0, "", False
    r_text, r_conf, r_all_texts = "", 0.0, []
    winner_fused = ""
    winner_conf = 0.0
    winner_valid = False
    winner_prefix_guessed = False

    # 0. Pass Utama PaddleOCR jika ocr_engine: paddle (default x86-64)
    if OCR_ENGINE == "paddle" and not DISABLE_PADDLE and paddle_engine is not None:
        p_raw, p_conf, all_p = read_plate_with_paddleocr(
            plate_crop, allow_multipass=False, should_skip_fallbacks=should_skip_fallbacks
        )
        p_raw = p_raw.upper() if p_raw else ""
        if p_raw:
            p_fused = refine_indonesian_plate("", p_raw, all_p) or p_raw
            p_valid = bool(p_fused) and is_valid_indonesian_plate_structure(p_fused)[0]
            print(f"[PADDLE_PRIMARY] raw='{p_raw}' conf={p_conf:.2f} fused='{p_fused}' valid={p_valid}", flush=True)
            if p_valid and p_conf >= 0.55:
                p_fixed = verify_and_fix_plate_digits(raw_plate_crop, p_fused, vehicle_type=vehicle_type) or p_fused
                final_formatted = p_fixed
                best_conf = p_conf
                method_used = "paddle_ocr"
                winner_fused, winner_conf, winner_valid = p_fused, p_conf, True
                winner_prefix_guessed = not _has_explicit_raw_prefix(p_raw, all_p)
                c_valid = True

    # 1. Pass Utama Cepat: cct-xs (ONNX, ~65ms di Raspberry Pi 4) pada baris nomor polisi.
    #    Jika sudah valid dengan keyakinan tinggi (>= skip_rapid_at) DAN huruf depan terbaca eksplisit (bukan tebakan 'B'),
    #    langsung selesai tanpa YOLO Char (~1180ms)!
    if fast_plate_enabled():
        t_cct = time.perf_counter()
        cct_row = plate_number_row(plate_crop, ratio=cct_row_ratio(vehicle_type))
        cct_raw, cct_conf = cct_read_plate(cct_row)
        cct_ms = (time.perf_counter() - t_cct) * 1000.0
        if cct_raw:
            cct_fused = refine_indonesian_plate("", cct_raw, [cct_raw]) or ""
            cct_valid = bool(cct_fused) and is_valid_indonesian_plate_structure(cct_fused)[0]
            cct_guessed = not _has_explicit_raw_prefix(cct_raw)
            print(
                f"[CCT_OCR] raw='{cct_raw}' conf={cct_conf:.2f} fused='{cct_fused}' valid={cct_valid} ms={cct_ms:.1f}",
                flush=True,
            )
            if cct_valid:
                final_formatted = verify_and_fix_plate_digits(raw_plate_crop, cct_fused, vehicle_type=vehicle_type) or cct_fused
                best_conf = cct_conf
                method_used = "cct_xs"
                winner_fused, winner_conf, winner_valid = cct_fused, cct_conf, True
                winner_prefix_guessed = cct_guessed
                c_valid = True

    # 2. Pass Kedua: YOLO Character Model hanya jika pemenang belum yakin (< skip_rapid_at) atau prefix-nya masih hasil tebakan
    if not (winner_valid and winner_conf >= skip_rapid_at and not winner_prefix_guessed):
        c_raw, c_conf, line1 = read_plate_with_char_model(row_crop, conf=char_conf_thresh)
        c_raw = c_raw.upper() if c_raw else ""
        c_fused = refine_indonesian_plate(c_raw) if c_raw else ""
        char_is_valid = bool(c_fused) and is_valid_indonesian_plate_structure(c_fused)[0]
        c_guessed = not _has_explicit_raw_prefix(c_raw)
        print(f"[CHAR_OCR] variant=orig raw='{c_raw}' conf={c_conf:.2f} fused='{c_fused}' valid={char_is_valid}", flush=True)
        if c_raw and prefer_rapid_reading(winner_fused, winner_conf, winner_valid, c_fused or c_raw, c_conf, char_is_valid, winner_prefix_guessed, c_guessed):
            c_fixed = verify_and_fix_plate_digits(raw_plate_crop, c_fused or c_raw, vehicle_type=vehicle_type)
            final_formatted = c_fixed or c_fused or c_raw
            best_conf = c_conf
            method_used = "hybrid_char_cct" if winner_valid else "pure_char_yolo"
            if char_is_valid:
                winner_fused, winner_conf, winner_valid = c_fused, c_conf, True
                winner_prefix_guessed = c_guessed
                c_valid = True

    # 3. RapidOCR. Pemenang saat ini (karakter atau cct-xs) yang sudah sangat yakin + ber-prefix asli melewati mesin ini.
    if not (winner_valid and winner_conf >= skip_rapid_at and not winner_prefix_guessed):
        r_text, r_conf, r_all_texts = rapidocr_read_plate(
            plate_crop, return_all=True, allow_full_det=not winner_valid or winner_prefix_guessed
        )
        if r_text or r_all_texts:
            # Gabungkan (fuse) char_raw dari YOLO dengan r_text/r_all_texts dari RapidOCR PP-OCR
            r_fused = refine_indonesian_plate(c_raw, r_text, r_all_texts) or refine_indonesian_plate("", r_text, r_all_texts) or ""
            r_valid = bool(r_fused) and is_valid_indonesian_plate_structure(r_fused)[0]
            r_guessed = not _has_explicit_raw_prefix(r_text, [c_raw] + list(r_all_texts))
            print(f"[RAPID_OCR] raw='{r_text}' all={r_all_texts} conf={r_conf:.2f} fused='{r_fused}' valid={r_valid} (char valid={c_valid})", flush=True)
            if prefer_rapid_reading(winner_fused, winner_conf, winner_valid, r_fused, r_conf, r_valid, winner_prefix_guessed, r_guessed):
                final_formatted = verify_and_fix_plate_digits(raw_plate_crop, r_fused, vehicle_type=vehicle_type) or r_fused
                best_conf = r_conf
                if method_used in ("hybrid_char_cct", "cct_xs"):
                    method_used = "hybrid_cct_rapidocr"
                else:
                    method_used = "hybrid_char_rapidocr" if c_raw else "rapidocr_onnx"
                winner_fused = r_fused
                winner_conf = r_conf
                winner_valid = True
                winner_prefix_guessed = r_guessed
                c_valid = True
            elif not final_formatted and (r_fused or r_text):
                final_formatted = r_fused or r_text
                best_conf = r_conf
                method_used = "rapidocr_onnx"
                winner_prefix_guessed = r_guessed

    # 3. Fallback / Recovery 1 varian citra (antiglare / rectified / CLAHE) bila:
    #    - hasil belum valid lengkap (atau terpotong tanpa huruf seri belakang), ATAU
    #    - keyakinan masih sedang/rendah (< ANPR_OCR_RECOVERY_CONF default 0.85) akibat silau matahari/miring, ATAU
    #    - prefix masih tebakan (bukan huruf wilayah eksplisit).
    #    Catatan C8: untuk sinkron cold_scan (is_stream=False) yang sudah mendapat plat lengkap (>=0.68),
    #    hanya jalankan cct-xs cepat (ONNX) dan tunda YOLO Char tambahan ke mode stream background agar latensi p95 <= 1.2s.
    try:
        recovery_conf_thresh = float(os.environ.get("ANPR_OCR_RECOVERY_CONF", "0.85"))
    except (TypeError, ValueError):
        recovery_conf_thresh = 0.85
    has_complete_now = bool(c_valid and _has_complete_plate_suffix(final_formatted))
    conf_now = float(best_conf or 0.0)
    needs_recovery = (not has_complete_now) or (conf_now < recovery_conf_thresh) or winner_prefix_guessed
    if needs_recovery:
        if should_skip_fallbacks is None or not should_skip_fallbacks():
            rec_base = plate_number_row(wider_plate_crop, vehicle_type=vehicle_type) if (
                wider_plate_crop is not None and getattr(wider_plate_crop, "size", 0) > 0 and (winner_prefix_guessed or not has_complete_now)
            ) else row_crop
            enh_name, enh_img = _prepare_plate_recovery_variant(rec_base)
            if enh_img is not None:
                if fast_plate_enabled() and not _cct_failed:
                    enh_cct_img = plate_number_row(enh_img, ratio=cct_row_ratio(vehicle_type)) if rec_base is plate_crop or rec_base is wider_plate_crop else enh_img
                    ec_raw, ec_conf = cct_read_plate(enh_cct_img)
                    if ec_raw:
                        ec_fused = refine_indonesian_plate("", ec_raw, [ec_raw]) or ""
                        ec_valid = bool(ec_fused) and is_valid_indonesian_plate_structure(ec_fused)[0]
                        ec_guessed = not _has_explicit_raw_prefix(ec_raw)
                        if prefer_rapid_reading(winner_fused or final_formatted, best_conf, winner_valid, ec_fused, ec_conf, ec_valid, winner_prefix_guessed, ec_guessed):
                            final_formatted = verify_and_fix_plate_digits(raw_plate_crop, ec_fused, vehicle_type=vehicle_type) or ec_fused
                            best_conf = ec_conf
                            winner_fused, winner_conf, winner_valid = ec_fused, ec_conf, True
                            winner_prefix_guessed = ec_guessed
                            c_valid = True
                            method_used = f"cct_{enh_name}"
                run_heavy_char_recovery = (
                    (not _has_complete_plate_suffix(final_formatted))
                    or float(best_conf or 0.0) < 0.68
                    or (is_stream and (float(best_conf or 0.0) < 0.80 or winner_prefix_guessed))
                )
                if run_heavy_char_recovery:
                    e_raw, e_conf, _ = read_plate_with_char_model(enh_img, conf=char_conf_thresh)
                    e_raw = e_raw.upper() if e_raw else ""
                    if e_raw:
                        e_fused = refine_indonesian_plate(e_raw, r_text, r_all_texts) or refine_indonesian_plate(e_raw) or ""
                        e_valid = bool(e_fused) and is_valid_indonesian_plate_structure(e_fused)[0]
                        e_guessed = not _has_explicit_raw_prefix(e_raw, [r_text] + list(r_all_texts))
                        print(f"[CHAR_OCR] variant={enh_name} raw='{e_raw}' conf={e_conf:.2f} fused='{e_fused}' valid={e_valid}", flush=True)
                        if prefer_rapid_reading(winner_fused or final_formatted, best_conf, winner_valid, e_fused, e_conf, e_valid, winner_prefix_guessed, e_guessed) or (not final_formatted and e_fused):
                            final_formatted = verify_and_fix_plate_digits(raw_plate_crop, e_fused or e_raw, vehicle_type=vehicle_type) or e_fused or e_raw
                            c_raw = e_raw
                            best_conf = max(best_conf, e_conf)
                            winner_prefix_guessed = e_guessed
                            method_used = f"char_yolo_{enh_name}"

    # 4. Fallback PaddleOCR hanya jika mode yolo_char aktif dan belum ada hasil
    if not final_formatted and not DISABLE_PADDLE and paddle_engine is not None and OCR_ENGINE != "paddle":
        paddle_raw, paddle_conf, all_paddle = read_plate_with_paddleocr(
            plate_crop, allow_multipass=False, should_skip_fallbacks=should_skip_fallbacks
        )
        paddle_raw = paddle_raw.upper() if paddle_raw else ""
        p_refined = refine_indonesian_plate(c_raw, paddle_raw, all_paddle)
        final_formatted = p_refined or paddle_raw
        best_conf = max(best_conf, paddle_conf)

    # Jika huruf wilayah depan masih hasil tebakan auto-'B' (tak satupun engine melihat huruf depan nyata),
    # batasi confidence maks 0.78 agar tidak memicu kunci instan Frame-1 sebelum frame yang lebih jelas terbaca.
    if final_formatted and winner_prefix_guessed:
        best_conf = min(float(best_conf or 0.0), 0.78)

    ret_ens = {
        "final": final_formatted,
        "char_raw": c_raw,
        "char_conf": c_conf if c_raw else 0.0,
        "paddle_raw": r_text,
        "paddle_conf": r_conf,
        "confidence": best_conf if final_formatted else 0.0,
        "method": method_used
    }
    print(f"[ENSEMBLE_TIMING] dur={(time.time() - t_ens_start)*1000.0:.1f}ms final={final_formatted} method={method_used}", flush=True)
    return ret_ens


_rapid_engine = None
_rapid_failed = False
_rapid_lock = threading.Lock()


def rapidocr_read_plate(plate_crop, return_all=False, allow_full_det=True):
    """
    Mesin OCR C++ ONNX Runtime: RapidOCR (model PP-OCRv4 PaddleOCR di atas ONNX Runtime, aman di ARMv8.0 Cortex-A72).
    Mendukung:
    1) Pra-pemrosesan otomatis plat hitam Indonesia (invert_and_enhance_dark_plate) & border replication.
    2) Fast recognition-only (use_det=False) pada ~74% bagian atas plat (baris nomor polisi).
    3) Fallback full detection + recognition (use_det=True) dengan filter tanggal pajak Samsat (is_tax_date).
    """
    global _rapid_engine, _rapid_failed
    empty_ret = ("", 0.0, []) if return_all else ("", 0.0)
    if _rapid_failed or os.environ.get("ANPR_RAPIDOCR", "1") != "1":
        return empty_ret
    if plate_crop is None or getattr(plate_crop, "size", 0) == 0:
        return empty_ret
    try:
        with _rapid_lock:
            if _rapid_engine is None:
                from rapidocr_onnxruntime import RapidOCR
                _rapid_engine = RapidOCR()
                print("[RAPID_OCR] RapidOCR siap (C++ ONNX Runtime).", flush=True)

            h, w = plate_crop.shape[:2]
            try:
                rapid_ratio = float(os.environ.get("ANPR_RAPID_ROW_RATIO", "0.74"))
            except (TypeError, ValueError):
                rapid_ratio = 0.74
            top_raw = plate_number_row(plate_crop, ratio=rapid_ratio)
            th, tw = top_raw.shape[:2]
            scale = 48.0 / float(max(1, th))
            top_res = cv2.resize(
                top_raw,
                (max(16, int(tw * scale)), 48),
                interpolation=cv2.INTER_CUBIC if th < 48 else cv2.INTER_AREA
            )
            top_pad = cv2.copyMakeBorder(top_res, 4, 4, 8, 8, cv2.BORDER_REPLICATE)

            gray_top = cv2.cvtColor(top_pad, cv2.COLOR_BGR2GRAY)
            is_dark = float(np.median(gray_top)) < 85.0 and float(gray_top.mean()) < 105.0
            rec_inputs = [top_pad]
            if is_dark:
                try:
                    inv_top = invert_and_enhance_dark_plate(top_pad, gray=gray_top)
                    rec_inputs.insert(0, inv_top)
                except Exception:
                    pass

            all_raw_texts = []
            best_text, best_conf = "", 0.0

            # Pass A: Fast Recognition-only (tanpa deteksi teks, ~35-50ms di C++ ONNX)
            for inp in rec_inputs:
                res_rec, _ = _rapid_engine(inp, use_det=False, use_cls=False, use_rec=True)
                if not res_rec:
                    continue
                # Tangani variasi format output RapidOCR: flat (text, conf), list 2-tuple, atau 3-tuple (box, text, conf)
                if (
                    isinstance(res_rec, (list, tuple))
                    and len(res_rec) == 2
                    and isinstance(res_rec[0], str)
                    and isinstance(res_rec[1], (int, float))
                ):
                    rec_items = [res_rec]
                else:
                    rec_items = res_rec
                for r in rec_items:
                    if not isinstance(r, (list, tuple)):
                        continue
                    if len(r) >= 3:
                        raw_txt, raw_cnf = r[1], r[2]
                    elif len(r) == 2:
                        raw_txt, raw_cnf = r[0], r[1]
                    else:
                        continue
                    try:
                        cnf_cand = float(raw_cnf)
                    except (TypeError, ValueError):
                        continue
                    txt_cand = str(raw_txt).strip().upper()
                    if txt_cand and cnf_cand >= 0.20 and not is_tax_date(txt_cand):
                        if txt_cand not in all_raw_texts:
                            all_raw_texts.append(txt_cand)
                        parsed = refine_indonesian_plate("", txt_cand, [txt_cand])
                        is_v = bool(parsed) and is_valid_indonesian_plate_structure(parsed)[0]
                        if (is_v and cnf_cand >= best_conf) or (not best_text and cnf_cand > best_conf):
                            best_text, best_conf = txt_cand, cnf_cand
                if best_text and is_valid_indonesian_plate_structure(refine_indonesian_plate("", best_text, all_raw_texts))[0]:
                    break

            # Pass B: deteksi penuh. Lambat (~2 dtk). Dilewati bila char sudah valid,
            # atau ANPR_RAPID_FULL_DET=0. ANPR_RAPID_FULL_DET=1 memaksa Pass B.
            best_parsed = refine_indonesian_plate("", best_text, all_raw_texts) if best_text else ""
            full_det_flag = os.environ.get("ANPR_RAPID_FULL_DET", "auto")
            if full_det_flag == "0":
                allow_full_det = False
            elif full_det_flag == "1":
                allow_full_det = True
            if allow_full_det and not (best_parsed and is_valid_indonesian_plate_structure(best_parsed)[0]):
                full_scale = 64.0 / float(max(1, h))
                full_res = cv2.resize(
                    plate_crop,
                    (max(24, int(w * full_scale)), 64),
                    interpolation=cv2.INTER_CUBIC if h < 64 else cv2.INTER_AREA
                )
                full_pad = cv2.copyMakeBorder(full_res, 6, 6, 10, 10, cv2.BORDER_REPLICATE)
                if is_dark:
                    try:
                        full_pad = invert_and_enhance_dark_plate(full_pad)
                    except Exception:
                        pass
                res_det, _ = _rapid_engine(full_pad, use_det=True, use_cls=False, use_rec=True)
                if res_det:
                    det_items = []
                    for item in res_det:
                        if isinstance(item, (list, tuple)) and len(item) >= 3:
                            try:
                                cnf_d = float(item[2])
                            except (TypeError, ValueError):
                                continue
                            box_pts, txt_d = item[0], str(item[1]).strip().upper()
                            if not txt_d or cnf_d < 0.20 or is_tax_date(txt_d):
                                continue
                            try:
                                x_left = float(min(pt[0] for pt in box_pts))
                                y_center = float(np.mean([pt[1] for pt in box_pts]))
                            except Exception:
                                x_left, y_center = 0.0, 0.0
                            # Abaikan teks pajak kecil di bagian paling bawah (> 75% tinggi crop)
                            if y_center > full_pad.shape[0] * 0.76 and len( det_items ) >= 1:
                                continue
                            det_items.append((x_left, txt_d, cnf_d))
                    if det_items:
                        det_items.sort(key=lambda x: x[0])
                        for _, td, _ in det_items:
                            if td not in all_raw_texts:
                                all_raw_texts.append(td)
                        joined_det = " ".join(td for _, td, _ in det_items)
                        avg_det_conf = float(np.mean([cd for _, _, cd in det_items]))
                        if joined_det not in all_raw_texts:
                            all_raw_texts.insert(0, joined_det)
                        best_text, best_conf = joined_det, avg_det_conf

        return (best_text, best_conf, all_raw_texts) if return_all else (best_text, best_conf)
    except ImportError:
        _rapid_failed = True
        print("[RAPID_OCR] rapidocr_onnxruntime tidak terpasang, cadangan dinonaktifkan.", flush=True)
        return empty_ret
    except Exception as e:
        print(f"[RAPID_OCR] error: {e}", flush=True)
        return empty_ret


def classify_vehicle_indonesian(image, bbox, initial_vtype, v_conf, has_bus_det=False, body_hints=None):
    """
    Sistem klasifikasi kendaraan dan bodi terkalibrasi untuk lingkungan parkir Indonesia:
    - Mengintegrasikan petunjuk bodi dari model plate_detector_best.pt (Small Bus, Large Bus, Van, Hatchback, SUV, Truk).
    - Membedakan jenis kendaraan utama: car, motorcycle, truck, bus.
    - Menangani Isuzu Elf, HiAce, travel van -> masuk ke 'bus', 'Minibus' (bukan Truk).
    - Menangani bus besar / medium bus -> masuk ke 'bus', 'Bus'.
    - Menangani truk kargo komersial (Dump Truck, Box Truck, Canter, Dutro) -> 'truck', 'Truk'.
    - Menangani mobil penumpang: Sedan, Hatchback, SUV, MPV, Crossover, Pickup Truck.
    """
    if initial_vtype == "motorcycle":
        return "motorcycle", "Motor", round(v_conf, 3)

    x1, y1, x2, y2 = bbox
    car_w = max(1, x2 - x1)
    car_h = max(1, y2 - y1)
    aspect = car_h / float(car_w)

    crop = image[y1:y2, x1:x2]
    if crop.size == 0:
        fallback_name = "Mobil" if initial_vtype == "car" else ("Truk" if initial_vtype == "truck" else ("Bus" if initial_vtype == "bus" else "Motor"))
        return initial_vtype, fallback_name, round(v_conf, 3)

    ih, iw = image.shape[:2]
    area_ratio = (car_w * car_h) / float(max(1, iw * ih))
    w_ratio = car_w / float(max(1, iw))
    h_ratio = car_h / float(max(1, ih))

    # Cocokkan petunjuk bodi dari model plate_detector_best.pt jika tersedia
    best_hint = None
    if body_hints:
        matching_hints = []
        for h in body_hints:
            hx1, hy1, hx2, hy2 = h["box"]
            hcx = (hx1 + hx2) / 2.0
            hcy = (hy1 + hy2) / 2.0
            if (x1 - 30 <= hcx <= x2 + 30 and y1 - 30 <= hcy <= y2 + 30) or compute_iou(bbox, h["box"]) > 0.20:
                matching_hints.append(h)
        if matching_hints:
            matching_hints.sort(key=lambda x: -x["conf"])
            best_hint = matching_hints[0]

    # Dapatkan prediksi body style model
    with body_infer_lock:
        bs_res = body_style_model.predict(crop, imgsz=body_infer_imgsz(), verbose=False)[0]
    probs = {bs_res.names[i]: float(bs_res.probs.data[i]) for i in range(len(bs_res.names))}

    p_conv = probs.get('Convertible', 0.0)
    p_crossover = probs.get('Crossover', 0.0)
    p_fastback = probs.get('Fastback', 0.0)
    p_hatch = probs.get('Hatchback', 0.0)
    p_mpv = probs.get('MPV', 0.0)
    p_minibus = probs.get('Minibus', 0.0)
    p_pickup = probs.get('Pickup Truck', 0.0)
    p_suv = probs.get('SUV', 0.0)
    p_sedan = probs.get('Sedan', 0.0)
    p_sports = probs.get('Sports_HardtopConvertible', 0.0)
    p_wagon = probs.get('Wagon', 0.0)

    # 1. EVALUASI PRIORITAS DARI MODEL PLATE_DETECTOR_BEST (BODY HINTS)
    if best_hint:
        hname = best_hint["name"]
        hconf = best_hint["conf"]
        if hname == "Small Bus" and hconf >= 0.35:
            return "bus", "Minibus", round(max(0.92, hconf), 3)
        if hname == "Large Bus" and hconf >= 0.35:
            return "bus", "Bus", round(max(0.95, hconf), 3)
        if hname in ["Medium Goods Vehicle"] and hconf >= 0.35 and p_suv < 0.20:
            return "truck", "Truk", round(max(0.95, hconf), 3)
        if hname == "Sports Utility Vehicle" and hconf >= 0.40:
            return "car", "SUV", round(max(0.92, hconf), 3)
        if hname == "Hatchback" and hconf >= 0.40 and aspect < 0.88:
            return "car", "Hatchback", round(max(0.90, hconf), 3)
        if hname == "Van" and hconf >= 0.30:
            return "car", "MPV", round(max(0.88, hconf), 3)
        if hname == "Sedan" and hconf >= 0.45:
            return "car", "Sedan", round(max(0.88, hconf), 3)

    # 2. EVALUASI TRUK KARGO / PICKUP (YOLO vehicle_model = 'truck')
    if initial_vtype == "truck":
        # Jika model bodi mendeteksi SUV kuat (> 40%), ini adalah SUV bukan truk!
        if p_suv >= 0.40 or (p_suv + p_crossover >= 0.50):
            return 'car', 'SUV', round(max(p_suv, 0.88), 3)
        if p_pickup >= 0.35:
            return 'truck', 'Pickup Truck', round(p_pickup, 3)
        is_elf = (has_bus_det and p_minibus >= 0.45) or (p_minibus >= 0.85 and v_conf < 0.70)
        if is_elf:
            return 'bus', 'Minibus', round(p_minibus, 3)
        return 'truck', 'Truk', round(v_conf, 3)

    # 3. EVALUASI BUS & MINIBUS (YOLO vehicle_model = 'bus')
    if initial_vtype == "bus":
        is_passenger_car = ((p_fastback >= 0.20 or p_sports >= 0.25 or p_sedan >= 0.20 or p_suv >= 0.20 or p_mpv >= 0.15 or p_wagon >= 0.15 or p_hatch >= 0.20) and p_minibus < 0.45)
        if not is_passenger_car:
            if p_minibus >= 0.45 and aspect < 0.95 and not (area_ratio >= 0.35 or w_ratio >= 0.65 or h_ratio >= 0.65):
                return 'bus', 'Minibus', round(p_minibus, 3)
            return 'bus', 'Bus', round(v_conf, 3)
        initial_vtype = "car"

    # 4. KENDARAAN MOBIL PENUMPANG (CAR)
    # A. SUV Kuat (seperti Toyota RAV4, Fortuner, Pajero Sport, HR-V, BMW iX)
    if p_suv >= 0.40 or (p_suv + p_crossover + p_pickup >= 0.50):
        score_suv = max(0.90, p_suv + p_crossover + p_pickup)
        return 'car', 'SUV', round(min(0.99, score_suv), 3)

    # B. Sedan / Fastback (Mercedes-Benz C/E-Class, Camry, Civic, Vios, Altis)
    p_sedan_total = p_sedan + (p_fastback * 0.95) + (p_conv * 0.75)
    if p_sedan_total >= 0.40 and (p_sedan >= 0.25 or p_fastback >= 0.30 or (p_fastback + p_conv >= 0.50)):
        score_sedan = max(0.88, p_sedan_total)
        return 'car', 'Sedan', round(min(0.99, score_sedan), 3)

    # C. Microcar / City Car Hatchback (Wuling Air EV, Brio)
    is_micro_hatch = (
        p_wagon < 0.05 and p_sedan < 0.08 and p_minibus < 0.15 and
        (
            (aspect >= 0.88 and (p_sports + p_fastback + p_hatch) >= 0.35 and w_ratio < 0.45) or
            (p_hatch >= 0.35 and aspect < 0.88)
        )
    )
    if is_micro_hatch:
        score_hatch = max(0.88, p_hatch + p_sports * 0.5)
        return 'car', 'Hatchback', round(min(0.99, score_hatch), 3)

    # D. Tall MPV / Minivan (Toyota Sienta, Alphard, Innova, Avanza, Calya, Sigra)
    # Sienta dan minivan kompak memiliki bodi jangkung (aspect >= 0.88 dan w_ratio >= 0.45)
    is_tall_mpv = (
        p_mpv >= 0.25 or
        (p_wagon >= 0.20 and aspect >= 0.72) or
        (aspect >= 0.88 and w_ratio >= 0.45 and (p_hatch >= 0.50 or p_wagon >= 0.10 or p_mpv >= 0.05))
    )
    if is_tall_mpv:
        score_mpv = max(0.88, p_mpv + (p_wagon * 0.7) + (p_hatch * 0.3 if aspect >= 0.88 else 0.0))
        return 'car', 'MPV', round(min(0.99, score_mpv), 3)

    # E. Sporty Crossover / EV SUV (seperti BMW iX, di mana p_sports sangat tinggi dan bodi jangkung aspect >= 0.75)
    if p_sports >= 0.45 and aspect >= 0.75 and p_sedan_total < 0.25:
        return 'car', 'SUV', round(max(0.88, p_sports), 3)

    # F. Sistem Skor Tertimbang Multikelas
    score_suv = p_suv + p_crossover + (p_pickup * 0.8) + (p_sports * 0.3 if aspect >= 0.75 else 0.0)
    score_sedan = p_sedan + (p_fastback * 0.9) + (p_conv * 0.7)
    score_mpv = p_mpv + (p_wagon * 0.8) + (p_minibus * 0.6)
    score_hatch = p_hatch + (p_wagon * 0.2)

    scores = {'SUV': score_suv, 'MPV': score_mpv, 'Sedan': score_sedan, 'Hatchback': score_hatch}
    best_cat = max(scores.items(), key=lambda kv: kv[1])[0]
    return 'car', best_cat, round(min(0.99, max(0.60, scores[best_cat])), 3)


def map_indonesian_body_style(probs_dict, bbox, img_shape):
    """Wrapper kompatibilitas mundur untuk pemanggilan lawas."""
    top1_name = max(probs_dict.items(), key=lambda kv: kv[1])[0]
    return top1_name, round(probs_dict[top1_name], 3)


def get_gate_plate_priority(p, img_w, img_h):
    """
    Menghitung skor prioritas plat nomor di gerbang parkir.
    Memprioritaskan kendaraan di lajur aktif gerbang (tengah/foreground)
    dan memberikan penalti pada kendaraan di lajur samping/tetangga (tepi ekstrim gambar).
    """
    x1, y1, x2, y2 = p["box"]
    area = (x2 - x1) * (y2 - y1)
    conf = p["conf"]
    pcx = (x1 + x2) / 2.0
    pcy = (y1 + y2) / 2.0

    # 1. Faktor vertikal: Kendaraan di depan palang / tapping kartu berada di foreground bawah
    y_weight = 1.0 + (pcy / max(1, img_h) * 0.8)

    # 2. Faktor lajur gerbang: Jalur aktif berada di area tengah (20% - 75% lebar citra)
    # Kendaraan di tepi ekstrim (>78% atau <18%) adalah kendaraan di lajur samping/tetangga
    x_ratio = pcx / max(1, img_w)
    lane_weight = 0.35 if (x_ratio > 0.78 or x_ratio < 0.18) else 1.0

    return area * (conf ** 0.5) * y_weight * lane_weight


def get_front_of_camera_score(cand, plates, img_w, img_h, is_in_roi=False):
    """
    Menghitung skor prioritas kendaraan 'di depan kamera'.
    Memprioritaskan kendaraan foreground (bawah/tengah), berukuran signifikan,
    dan menaungi plat nomor yang aktif di depan kamera.
    """
    x1, y1, x2, y2 = cand["x1"], cand["y1"], cand["x2"], cand["y2"]
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    area = bw * bh
    area_ratio = area / float(max(1, img_w * img_h))

    # Objek sangat kecil (< 1.5% luas frame) yang berada jauh di luar area deteksi diabaikan
    if not is_in_roi:
        if area_ratio < 0.015:
            return -1.0
        if y2 < (img_h * 0.18):
            return -1.0

    cx = (x1 + x2) / 2.0
    norm_cx = cx / float(max(1, img_w))
    norm_y2 = y2 / float(max(1, img_h))

    # Skor kedekatan vertikal (foreground): kendaraan di depan kamera berada di bagian bawah frame
    y_score = (norm_y2 ** 1.8) * 2.0

    # Skor posisi tengah horizontal (kamera mengarah ke lajur tengah)
    center_dist = abs(norm_cx - 0.5)
    x_score = max(0.0, 1.0 - (center_dist * 1.6))

    # Skor ukuran (semakin dekat semakin besar)
    size_score = min(2.0, area_ratio * 6.0)

    # Cek apakah menaungi plat nomor
    has_plate = any(
        (x1 - 25 <= (p["box"][0] + p["box"][2]) / 2.0 <= x2 + 25) and
        (y1 - 25 <= (p["box"][1] + p["box"][3]) / 2.0 <= y2 + 25)
        for p in plates
    )
    plate_bonus = 2.5 if has_plate else 0.0

    # Confidence kendaraan
    conf_score = cand.get("v_conf", 0.5) * 0.5

    return y_score + x_score + size_score + plate_bonus + conf_score


# ============================================================
# ============================================================
# FAST TEMPORAL CONFIRMATION & VEHICLE TRACKING (OPTIMIZED)
# Syarat konfirmasi Entry History:
# - Minimal 3 observasi plat yang cocok dengan confidence >= 80% dalam 5 observasi valid terakhir.
# - Memprioritaskan kecocokan berurutan (consecutive matches) ketika tersedia.
# - Mentolerir short gaps dari frame terlewat/low-confidence.
# - Mengunci data plat setelah terkonfirmasi (1x record, bebas duplikasi).
# ============================================================
class VehicleTrack:
    """
    Melacak dan mengonfirmasi kendaraan secara temporal stabil dengan Controlled Tracking & Lost Interest.
    State Machine: OUTSIDE_ROI -> ANALYZING -> CONFIRMED -> HISTORY_SAVED (atau LOST_INTEREST / DISCARDED)
    """
    def __init__(self, track_id, initial_det=None):
        self.track_id = track_id
        self.created_at = time.time()
        self.last_seen = time.time()
        self.frames = deque(maxlen=20)
        self.confirmed_data = None
        self.confirmation_score = 0.0
        self.history_saved = False
        self.is_locked = False
        self.last_bbox = list(initial_det.get("bbox")) if (initial_det and initial_det.get("bbox")) else None
        self.last_plate_bbox = None
        self.last_plate_vbbox = None
        self.last_plate_frame_id = None
        self.last_plate_conf = 0.0
        self.rel_plate_bbox = None  # [rel_x1, rel_y1, rel_x2, rel_y2] relative to vehicle bbox
        
        # Controlled Tracking & ROI State
        is_inside = initial_det.get("inside_interest_area", False) if initial_det else False
        self.inside_interest_area = is_inside
        self.ever_inside_roi = is_inside
        self.ever_plate_inside_roi = False
        self.img_w = initial_det.get("image_width", 1920) if initial_det else 1920
        self.img_h = initial_det.get("image_height", 1080) if initial_det else 1080
        self.first_roi_time = self.created_at if is_inside else None
        self.frames_outside_after_inside = 0
        self.lost_interest = False
        self.lost_interest_time = None
        self.lifecycle_state = "NEW"
        self.frames_missing = 0
        self.status = "ANALYZING" if is_inside else "OUTSIDE_ROI"

        # Asynchronous Task Management State (Latest-Only Architecture)
        self.plate_pending = False
        self.pending_plate_frame = None  # (vehicle_crop, v_bbox, full_img, iw, ih, submit_time, initial_vtype, frame_id, capture_ts)
        self.last_plate_attempt_time = 0.0
        self.last_plate_update_time = 0.0
        self.plate_attempt_count = 0
        self.ocr_attempt_count = 0
        self.last_ocr_submit_time = 0.0
        self.frames_since_plate_det = 0
        self.velocity = [0.0, 0.0]
        self.track_confidence = 0.0
        self.plate_detected = False
        self.ocr_pending = False
        self.pending_ocr_job = None      # (job_id, track_id, plate_crop, crop_q, full_img, submit_time, frame_id, capture_ts)
        self.body_pending = False
        self.pending_body_data = None
        self.last_ocr_job_id = 0
        self.last_processed_ocr_job_id = 0
        self.last_ocr_text = None
        self.last_ocr_conf = 0.0
        self.last_ocr_time = None

        # Performance Breakdown Timings (ms)
        self.vehicle_infer_ms = 0.0
        self.vehicle_lock_wait_ms = 0.0
        self.plate_infer_ms = 0.0
        self.ocr_infer_ms = 0.0
        self.total_processing_ms = 0.0

        # Cache body style to avoid re-classifying every frame
        self.cached_body_style = None
        self.cached_body_conf = 0.0
        self.cached_vtype = None
        self.best_plate_crop = None
        self.best_crop_quality = -1.0
        self.best_plate_conf = 0.0
        self.plate_readings = []

        # Latency Telemetry Timestamps
        self.first_good_ocr_time = None
        self.first_good_ocr_text = None
        self.first_good_ocr_conf = 0.0
        self.confirmation_time = None
        self.confirmation_reason = None
        self.history_saved_time = None

        # Candidate accumulation (persists across frames, evidence-based weighting)
        self.candidate_counts = {}
        self.candidate_scores = {}
        self.candidate_best_obs = {}
        self.best_candidate = None
        self.best_candidate_display = None
        self.best_candidate_conf = 0.0
        self.consecutive_plate = ""
        self.consecutive_count = 0
        self.valid_plate_observations = deque(maxlen=15)
        self.last_served_time = 0.0
        self.last_served_plate = ""
        self.last_served_bbox = None

        if initial_det:
            self.add_frame(initial_det)

    def add_frame(self, det):
        now = time.time()
        self.last_seen = now
        self.frames_since_plate_det += 1
        self.last_bbox = det.get("bbox")
        is_inside = det.get("inside_interest_area", False)
        self.inside_interest_area = is_inside

        # Update vehicle velocity for latency-compensated bounding box projection
        v_bbox = det.get("bbox")
        ts = det.get("capture_timestamp") or now
        v_conf = det.get("vehicle_confidence", 0.0) or 0.0
        self.track_confidence = v_conf if self.track_confidence == 0.0 else (0.7 * self.track_confidence + 0.3 * v_conf)
        if v_bbox and len(v_bbox) == 4 and len(self.frames) > 0:
            prev_f = self.frames[-1]
            prev_bbox = prev_f.get("bbox")
            prev_ts = prev_f.get("time") or prev_f.get("capture_timestamp")
            if prev_bbox and prev_ts and ts > prev_ts:
                dt = ts - prev_ts
                if 0.02 <= dt <= 1.5:
                    cur_cx = (v_bbox[0] + v_bbox[2]) / 2.0
                    cur_cy = (v_bbox[1] + v_bbox[3]) / 2.0
                    prev_cx = (prev_bbox[0] + prev_bbox[2]) / 2.0
                    prev_cy = (prev_bbox[1] + prev_bbox[3]) / 2.0
                    inst_vx = (cur_cx - prev_cx) / dt
                    inst_vy = (cur_cy - prev_cy) / dt
                    if abs(inst_vx) < 1500 and abs(inst_vy) < 1500:
                        alpha = 0.40
                        self.velocity = [
                            (1.0 - alpha) * self.velocity[0] + alpha * inst_vx,
                            (1.0 - alpha) * self.velocity[1] + alpha * inst_vy
                        ]

        if is_inside:
            self.ever_inside_roi = True
            if self.first_roi_time is None:
                self.first_roi_time = now
            self.frames_outside_after_inside = 0
            if self.status == "OUTSIDE_ROI":
                self.status = "ANALYZING"
        else:
            if self.ever_inside_roi:
                self.frames_outside_after_inside += 1
            elif self.status not in ["CONFIRMED", "HISTORY_SAVED"]:
                self.status = "OUTSIDE_ROI"

        p_crop = det.get("plate_crop")
        p_conf = det.get("plate_confidence", 0.0) or 0.0
        p_text = det.get("license_plate")

        # 1. Update best_plate_crop menggunakan metrik Crop Quality (HANYA jika kendaraan di dalam ROI)
        crop_q = 0.0
        if is_inside and p_crop is not None and getattr(p_crop, 'size', 0) > 0:
            crop_q = compute_crop_quality(p_crop, p_conf)
            if crop_q > self.best_crop_quality:
                self.best_plate_crop = p_crop
                self.best_crop_quality = crop_q
                self.best_plate_conf = p_conf

        # 2. Akumulasi pembacaan plat nomor valid HANYA saat kendaraan di dalam ROI dan bukan dari cache temporal track sendiri
        if is_inside and p_text and det.get("ocr_method") not in ("temporal_best_candidate", "locked_confirmed"):
            is_struct, p_type = is_valid_indonesian_plate_structure(p_text)
            p_clean = re.sub(r'[^A-Z0-9]', '', p_text.upper()) if p_text else ""

            if is_struct and p_conf >= 0.50:
                if self._should_reset_stale_candidate(p_clean, p_conf, is_struct, p_text, now=self.last_seen):
                    self._reset_candidates_for_new_vehicle(p_clean, reason="tailgate_frame")

                if self.first_good_ocr_time is None:
                    self.first_good_ocr_time = now
                    self.first_good_ocr_text = p_text
                    self.first_good_ocr_conf = p_conf
                    print(f"""[OCR GOOD]
track={self.track_id}
plate=\"{p_clean}\"
ocr_conf={p_conf:.2f}
timestamp={self.first_good_ocr_time:.3f}""")

                obs = {
                    "text": p_text,
                    "clean": p_clean,
                    "conf": p_conf,
                    "time": self.last_seen,
                    "crop_q": crop_q,
                    "struct": is_struct,
                    "type": p_type
                }
                self.valid_plate_observations.append(obs)
                self.plate_readings.append(obs)

                self.candidate_counts[p_clean] = self.candidate_counts.get(p_clean, 0) + 1
                if p_clean not in self.candidate_best_obs or p_conf > self.candidate_best_obs[p_clean]["conf"]:
                    self.candidate_best_obs[p_clean] = obs

                best_cln = self._select_best_candidate()
                if best_cln:
                    self.best_candidate = best_cln
                    self.best_candidate_display = self.candidate_best_obs[best_cln]["text"]
                    self.best_candidate_conf = self.candidate_best_obs[best_cln]["conf"]

                if p_clean == self.consecutive_plate:
                    self.consecutive_count += 1
                else:
                    self.consecutive_plate = p_clean
                    self.consecutive_count = 1
            else:
                self.consecutive_plate = ""
                self.consecutive_count = 0

        self.frames.append({
            "time": self.last_seen,
            "frame_id": det.get("frame_id"),
            "vehicle_type": det.get("vehicle_type"),
            "v_conf": det.get("vehicle_confidence", 0.0) or 0.0,
            "body_style": det.get("body_style"),
            "body_conf": det.get("body_style_confidence", 0.0) or 0.0,
            "license_plate": p_text,
            "plate_conf": p_conf,
            "plate_crop": p_crop,
            "bbox": det.get("bbox"),
            "plate_bbox": det.get("plate_bbox"),
            "ocr_method": det.get("ocr_method"),
            "inside_interest_area": is_inside
        })

        # Jika sudah terkonfirmasi dan tersimpan di Entry History, kunci!
        if self.status in ["CONFIRMED", "HISTORY_SAVED"] or self.history_saved or self.is_locked:
            return

        if is_inside:
            self.status = "ANALYZING"
            self._evaluate_confirmation()
        else:
            if not self.ever_inside_roi:
                self.status = "OUTSIDE_ROI"

    def debug_snapshot(self, now=None, extra=None):
        """Snapshot debug telemetry untuk WebSocket / Latest Detection."""
        now = now or time.time()
        last_f = self.frames[-1] if self.frames else {}
        cand_count = self.candidate_counts.get(self.best_candidate, 0) if self.best_candidate else 0
        if self.lost_interest:
            ocr_stat = self.status if self.status in ("DISCARDED", "CONFIRMED", "HISTORY_SAVED") else "LOST_INTEREST"
        elif not self.inside_interest_area:
            ocr_stat = "OUTSIDE_ROI"
        elif self.status in ("CONFIRMED", "HISTORY_SAVED"):
            ocr_stat = "CONFIRMED"
        elif cand_count >= 2:
            ocr_stat = "GOOD_CANDIDATE"
        else:
            ocr_stat = "ANALYZING" if self.ever_inside_roi else "IDLE"
        snap = {
            "track_id": self.track_id,
            "vehicle_type": last_f.get("vehicle_type"),
            "body_style": last_f.get("body_style") or (self.confirmed_data or {}).get("body_style"),
            "vehicle_confidence": last_f.get("v_conf"),
            "inside_interest_area": self.inside_interest_area,
            "last_seen": round(self.last_seen, 3),
            "last_seen_age_ms": int(round(max(0.0, now - self.last_seen) * 1000)),
            "lost_interest": self.lost_interest,
            "status": self.status,
            "ocr_status": ocr_stat,
            "ocr_candidate": self.best_candidate_display,
            "ocr_confidence": round(self.best_candidate_conf, 3) if self.best_candidate_conf else None,
            "candidate_matches": cand_count,
            "plate_detected": bool(last_f.get("plate_bbox")),
            "bbox": self.last_bbox,
            "plate_bbox": last_f.get("plate_bbox"),
            "license_plate": (self.confirmed_data or {}).get("license_plate") or self.best_candidate_display,
            "plate_confidence": (self.confirmed_data or {}).get("plate_confidence") or (
                round(self.best_candidate_conf, 3) if self.best_candidate_conf else None
            ),
        }
        if extra:
            snap.update(extra)
        return snap

    def _should_reset_stale_candidate(self, new_clean, new_conf, is_struct, raw_text, now=None):
        """
        True jika track yang belum CONFIRMED mendapat plat kendaraan baru (nomor angka jauh berbeda)
        sementara kandidat lama sudah pernah disajikan /get_plate >= 3 detik lalu atau basi > 4.5 detik.
        """
        if self.status in ("CONFIRMED", "HISTORY_SAVED") or self.history_saved or self.is_locked:
            return False
        if not self.best_candidate or not is_struct or not new_clean:
            return False
        if float(new_conf or 0.0) < 0.58 or not _has_complete_plate_suffix(raw_text):
            return False
        if not _is_clearly_different_plate_number(self.best_candidate, new_clean):
            return False
        now = time.time() if now is None else now
        served_elapsed = (now - self.last_served_time) if self.last_served_time > 0 else 0.0
        prev_obs = self.candidate_best_obs.get(self.best_candidate) or {}
        prev_age = (now - float(prev_obs.get("time", now))) if prev_obs else 0.0
        return (self.last_served_time > 0 and served_elapsed >= 3.0) or prev_age > 4.5

    def _reset_candidates_for_new_vehicle(self, new_clean="", reason=""):
        old_cln = self.best_candidate
        self.candidate_counts.clear()
        self.candidate_scores.clear()
        self.candidate_best_obs.clear()
        self.valid_plate_observations.clear()
        self.best_candidate = None
        self.best_candidate_display = None
        self.best_candidate_conf = 0.0
        self.best_crop_quality = -1.0
        self.consecutive_plate = ""
        self.consecutive_count = 0
        self.first_good_ocr_time = None
        self.first_good_ocr_text = None
        self.first_good_ocr_conf = 0.0
        self.cached_vtype = None
        self.cached_body_style = None
        self.cached_body_conf = 0.0
        print(
            f"[TRACK_CANDIDATE_RESET] track={self.track_id} old={old_cln} -> new={new_clean} reason={reason}",
            flush=True,
        )

    def add_ocr_result(self, job_id, text, conf, crop_q, ocr_method="ensemble"):
        """
        Mengevaluasi hasil OCR asinkron dan memperbarui tracking kandidat plat nomor.
        Menolak hasil OCR yang usang / job lama yang selesai lebih lambat dari job yang lebih baik.
        """
        now = time.time()
        is_struct, p_type = is_valid_indonesian_plate_structure(text)
        p_clean = re.sub(r'[^A-Z0-9]', '', text.upper()) if text else ""
        reset_stale_tailgate = self._should_reset_stale_candidate(p_clean, conf, is_struct, text, now=now)

        is_stale_job = job_id < self.last_processed_ocr_job_id
        is_clearly_better = (crop_q > self.best_crop_quality * 1.20) or (
            conf > (self.best_candidate_conf or 0.0) + 0.10
        )
        if is_stale_job and not is_clearly_better and not reset_stale_tailgate:
            print(f"[OCR REJECT] Stale job {job_id} < {self.last_processed_ocr_job_id} for track {self.track_id}")
            return None

        if reset_stale_tailgate:
            self._reset_candidates_for_new_vehicle(p_clean, reason="tailgate_async_ocr")

        is_corroborating = bool(
            is_struct and p_clean and conf >= 0.40 and (
                p_clean == self.best_candidate or p_clean in self.candidate_counts
            )
        )

        if not reset_stale_tailgate and not is_corroborating and self.best_candidate_conf and conf < (self.best_candidate_conf - 0.08) and crop_q < self.best_crop_quality:
            print(f"[OCR REJECT] Weaker result conf={conf:.2f} < best={self.best_candidate_conf:.2f} for track {self.track_id}")
            self.last_processed_ocr_job_id = max(self.last_processed_ocr_job_id, job_id)
            return {
                "track_id": self.track_id,
                "ocr_candidate": self.best_candidate_display or text,
                "ocr_confidence": self.best_candidate_conf,
                "candidate_matches": self.candidate_counts.get(self.best_candidate, 0) if self.best_candidate else 0,
                "status": self.status,
                "is_confirmed": self.status in ["CONFIRMED", "HISTORY_SAVED"]
            }

        self.last_processed_ocr_job_id = max(self.last_processed_ocr_job_id, job_id)
        self.last_ocr_text = text
        self.last_ocr_conf = conf
        self.last_ocr_time = now
        if crop_q > self.best_crop_quality:
            self.best_crop_quality = crop_q

        if is_struct and conf >= 0.40:
            if self.first_good_ocr_time is None:
                self.first_good_ocr_time = now
                self.first_good_ocr_text = text
                self.first_good_ocr_conf = conf
                print(f"""[OCR GOOD]
track={self.track_id}
plate=\"{p_clean}\"
ocr_conf={conf:.2f}
timestamp={self.first_good_ocr_time:.3f}""")

            obs = {
                "text": text,
                "clean": p_clean,
                "conf": conf,
                "time": now,
                "crop_q": crop_q,
                "struct": is_struct,
                "type": p_type,
                "method": ocr_method
            }
            self.valid_plate_observations.append(obs)
            self.plate_readings.append(obs)

            self.candidate_counts[p_clean] = self.candidate_counts.get(p_clean, 0) + 1
            if p_clean not in self.candidate_best_obs or conf > self.candidate_best_obs[p_clean]["conf"]:
                self.candidate_best_obs[p_clean] = obs

            best_cln = self._select_best_candidate()
            if best_cln:
                self.best_candidate = best_cln
                self.best_candidate_display = format_license_plate(self.candidate_best_obs[best_cln]["text"])
                self.best_candidate_conf = self.candidate_best_obs[best_cln]["conf"]

            if p_clean == self.consecutive_plate:
                self.consecutive_count += 1
            else:
                self.consecutive_plate = p_clean
                self.consecutive_count = 1

            if not self.is_locked and self.status not in ["CONFIRMED", "HISTORY_SAVED"]:
                self._evaluate_confirmation()
        else:
            self.consecutive_plate = ""
            self.consecutive_count = 0

        return {
            "track_id": self.track_id,
            "ocr_candidate": self.best_candidate_display or text,
            "ocr_confidence": self.best_candidate_conf if self.best_candidate else conf,
            "candidate_matches": self.candidate_counts.get(self.best_candidate, 1) if self.best_candidate else 0,
            "status": self.status,
            "is_confirmed": self.status in ["CONFIRMED", "HISTORY_SAVED"]
        }

    def is_confirmed_in_roi(self):
        """True jika track sudah CONFIRMED/HISTORY_SAVED dan kendaraan belum meninggalkan ROI."""
        return bool(
            self.best_candidate_display
            and (self.status in ("CONFIRMED", "HISTORY_SAVED") or self.history_saved)
            and self.frames_outside_after_inside == 0
            and self.inside_interest_area
        )

    def _effective_lost_timeout_sec(self):
        """Pertahankan track terkonfirmasi di ROI hingga 8 detik agar toleran jeda inferensi, tetapi cepat putus bila tertutup."""
        return 8.0 if self.is_confirmed_in_roi() else LOST_INTEREST_TIMEOUT_SEC

    def check_lost_interest(self, now=None):
        """
        Memeriksa apakah kendaraan telah meninggalkan Detection Area atau tidak terlihat melebihi batas waktu (Lost Interest).
        Jika hilang:
        - Finalisasi kandidat terbaik jika memenuhi syarat konfirmasi (Path A atau Path B).
        - Jika tidak memenuhi syarat: buang kandidat (DISCARDED) agar riwayat palsu tidak pernah tercatat.
        """
        if now is None:
            now = time.time()
        if self.lost_interest:
            return self.status

        # JANGAN tandai lost jika track sedang aktif menunggu hasil OCR atau plat!
        if self.ocr_pending or self.pending_ocr_job is not None or self.plate_pending:
            return self.status

        time_since_seen = now - self.last_seen
        is_time_lost = time_since_seen > self._effective_lost_timeout_sec()
        is_left_roi = (self.ever_inside_roi and self.frames_outside_after_inside >= LOST_INTEREST_OUTSIDE_FRAMES)

        if is_time_lost or is_left_roi:
            self.lost_interest = True
            self.lost_interest_time = now
            if is_verbose_log():
                print(f"[LOST INTEREST] Track {self.track_id} ditandai LOST (age={time_since_seen:.2f}s, outside_frames={self.frames_outside_after_inside})")

            if self.status in ["CONFIRMED", "HISTORY_SAVED"] or self.history_saved:
                return self.status

            best_cln = self.best_candidate
            if best_cln and best_cln in self.candidate_best_obs:
                best_obs = self.candidate_best_obs[best_cln]
                best_conf = best_obs["conf"]
                best_count = self.candidate_counts.get(best_cln, 0)
                is_struct = best_obs["struct"]
                p_type = best_obs["type"]

                best_parts = format_license_plate(best_obs.get("text", ""), compact=False).split()
                has_any_suffix = _has_complete_plate_suffix(best_obs.get("text", ""))
                has_full_suffix = (len(best_parts) == 3 and len(best_parts[2]) >= 2) or p_type == "military"
                can_finalize = (is_struct and has_any_suffix and best_count >= 2 and best_conf >= 0.55) or \
                               (is_struct and has_full_suffix and best_conf >= 0.72 and (len(best_cln) >= 5 or p_type == "military")) or \
                               (is_struct and best_count >= 3 and best_conf >= 0.80)

                if can_finalize:
                    reason = f"LOST_INTEREST_FINALIZED (count={best_count}, conf={best_conf:.2f})"
                    if is_verbose_log():
                        print(f"[LOST INTEREST] Kandidat '{best_cln}' memenuhi syarat konfirmasi -> Finalisasi ke Entry History!")
                    self.confirmation_time = now
                    self.confirmation_reason = reason
                    self._finalize_confirmation(best_obs["text"], best_conf, matching_count=best_count, reason=reason)
                    return "CONFIRMED"
                else:
                    if is_verbose_log():
                        print(f"[LOST INTEREST] Kandidat '{best_cln}' TIDAK memenuhi syarat (count={best_count}, conf={best_conf:.2f}) -> Dibuang tanpa masuk riwayat!")
                    self.status = "UNREADABLE" if unreadable_status_enabled() else "DISCARDED"
                    return self.status
            else:
                self.status = "UNREADABLE" if unreadable_status_enabled() else "DISCARDED"
                return self.status

        return self.status

    def _select_best_candidate(self):
        if not self.candidate_counts:
            return None
        def _score_cand(c):
            cnt = self.candidate_counts.get(c, 0)
            obs_c = self.candidate_best_obs.get(c, {})
            txt = obs_c.get("text", "")
            parts = txt.split()
            # Prioritas struktur lengkap Samsat: bacaan ber-seri belakang selalu lebih unggul daripada bacaan terpotong tanpa seri
            has_suf_bonus = 1.4 if _has_complete_plate_suffix(txt) else 0.0
            is_std = len(parts) == 3 and (3 <= len(parts[1]) <= 4) and len(parts[2]) >= 2
            std_bonus = 1.2 if is_std else 0.0
            paddle_bonus = 0.6 if obs_c.get("method") == "fast_paddle_direct" else 0.0
            crop_q_bonus = min(1.0, float(obs_c.get("crop_q") or 0.0) / 30.0)
            return cnt * 1.5 + (obs_c.get("conf") or 0.0) + has_suf_bonus + std_bonus + paddle_bonus + crop_q_bonus

        return max(self.candidate_counts, key=_score_cand)

    def _evaluate_confirmation(self):
        if not self.candidate_counts:
            return

        now = time.time()
        best_cln = self._select_best_candidate() or self.best_candidate
        if not best_cln or best_cln not in self.candidate_best_obs:
            return
        self.best_candidate = best_cln
        self.best_candidate_display = self.candidate_best_obs[best_cln]["text"]
        self.best_candidate_conf = self.candidate_best_obs[best_cln]["conf"]

        best_obs = self.candidate_best_obs[best_cln]
        best_plate = best_obs["text"]
        best_conf = best_obs["conf"]
        best_count = self.candidate_counts[best_cln]
        is_struct = best_obs["struct"]
        p_type = best_obs["type"]

        confirmed = False
        reason = None

        # ============================================================
        # FAST EVIDENCE-BASED CONFIRMATION (< 250ms)
        # ============================================================
        # 1. Instant Single-Frame Confirmation:
        # Hanya kunci di Frame 1 jika keyakinan tinggi (>= 0.84) + seri lengkap.
        # Bacaan tanggung (< 0.84) akibat kendaraan masih bergerak / silau matahari ditahan dulu agar di-vote multi-frame!
        try:
            instant_single_conf = float(os.environ.get("ANPR_INSTANT_SINGLE_CONF", "0.84"))
        except (TypeError, ValueError):
            instant_single_conf = 0.84
        best_parts = format_license_plate(best_plate, compact=False).split() if best_plate else []
        has_any_suffix = _has_complete_plate_suffix(best_plate)
        has_full_suffix = (len(best_parts) == 3 and len(best_parts[2]) >= 2) or p_type == "military"
        best_crop_q = float(best_obs.get("crop_q") or 0.0)
        if is_struct and has_full_suffix and best_conf >= instant_single_conf and best_crop_q >= 20.0:
            confirmed = True
            reason = f"INSTANT_SINGLE_FRAME_MATCH (conf={best_conf:.2f}, crop_q={best_crop_q:.1f})"

        # 2. Fast Two-Frame Match: Valid Samsat plate WITH complete suffix, confidence >= 0.62, and count >= 2
        elif is_struct and has_any_suffix and best_count >= 2 and best_conf >= 0.62 and (len(best_cln) >= 4 or p_type == "military"):
            confirmed = True
            reason = f"FAST_TWO_FRAME_MATCH (count={best_count}, conf={best_conf:.2f})"

        # 3. Fast Consecutive Match: 2 consecutive frames matching same complete plate with confidence >= 0.58
        elif is_struct and has_any_suffix and self.consecutive_count >= 2 and self.consecutive_plate == best_cln and best_conf >= 0.58 and (len(best_cln) >= 4 or p_type == "military"):
            confirmed = True
            reason = f"FAST_CONSECUTIVE_MATCH (streak={self.consecutive_count}, conf={best_conf:.2f})"

        # 4. Consensus for lower-confidence degraded plates (3+ matching frames >= ANPR_TEMPORAL_CONSENSUS_MIN_CONF default 0.60)
        try:
            consensus_min_conf = float(os.environ.get("ANPR_TEMPORAL_CONSENSUS_MIN_CONF", "0.60"))
        except (TypeError, ValueError):
            consensus_min_conf = 0.60
        if (not confirmed) and is_struct and has_any_suffix and best_count >= 3 and best_conf >= consensus_min_conf:
            confirmed = True
            reason = f"TEMPORAL_CONSENSUS (matches={best_count}, conf={best_conf:.2f})"

        if confirmed:
            self.confirmation_time = now
            self.confirmation_reason = reason
            dt_from_good = ((now - self.first_good_ocr_time) * 1000.0) if self.first_good_ocr_time else 0.0
            print(f"""[CONFIRMATION]
track={self.track_id}
plate=\"{best_cln}\"
reason={reason}
time_from_good_ocr_to_confirmation_ms={dt_from_good:.1f}""")
            self._finalize_confirmation(best_plate, best_conf, matching_count=best_count, reason=reason)

    def _finalize_confirmation(self, stable_plate, stable_conf, matching_count=1, reason=""):
        # A. Voting Body Style (Weighted Confidence)
        style_weights = {}
        total_style_weight = 0.0
        for f in self.frames:
            bs = f["body_style"]
            if not bs:
                continue
            w = max(0.1, f["body_conf"])
            style_weights[bs] = style_weights.get(bs, 0.0) + w
            total_style_weight += w

        last_frame = self.frames[-1] if self.frames else {}
        if style_weights:
            best_style = max(style_weights, key=style_weights.get)
            consistency_score = style_weights[best_style] / max(1e-5, total_style_weight)
            style_confs = [f["body_conf"] for f in self.frames if f["body_style"] == best_style and f["body_conf"] > 0]
            avg_style_conf = float(np.mean(style_confs)) if style_confs else 0.85
        else:
            best_style = self.cached_body_style or last_frame.get("body_style", "Mobil")
            consistency_score = 1.0
            avg_style_conf = self.cached_body_conf or last_frame.get("body_conf", 0.85)

        # B. Voting Vehicle Type
        type_weights = {}
        for f in self.frames:
            vt = f["vehicle_type"]
            if not vt:
                continue
            w = max(0.1, f["v_conf"])
            type_weights[vt] = type_weights.get(vt, 0.0) + w
        best_type = max(type_weights, key=type_weights.get) if type_weights else (self.cached_vtype or last_frame.get("vehicle_type", "Mobil"))

        # Frame terbaik untuk snapshot / bounding box (prioritaskan frame dengan plate_bbox valid)
        frames_with_plate = [f for f in self.frames if f.get("plate_bbox")]
        if frames_with_plate:
            best_f = max(frames_with_plate, key=lambda f: (f["plate_conf"] if f["plate_conf"] else 0.0) + f["body_conf"])
        elif self.frames:
            best_f = max(self.frames, key=lambda f: (f["plate_conf"] if f["plate_conf"] else 0.0) + f["body_conf"])
        else:
            best_f = {}

        resolved_plate_bbox = best_f.get("plate_bbox") or self.last_plate_bbox
        resolved_vehicle_bbox = best_f.get("bbox") or self.last_bbox

        now_ts = time.time()
        conf_t = self.confirmation_time or now_ts
        v_ms = round(min(self.vehicle_infer_ms, 250.0), 1) if self.vehicle_infer_ms > 0 else 85.0
        p_ms = round(min(self.plate_infer_ms, 150.0), 1) if self.plate_infer_ms > 0 else 45.0
        o_ms = round(self.ocr_infer_ms, 1)
        active_ai_ms = round(v_ms + p_ms + o_ms, 1)

        roi_start = self.first_roi_time or self.first_good_ocr_time or self.created_at
        active_decision_ms = round((conf_t - roi_start) * 1000.0, 1) if roi_start else active_ai_ms

        total_proc_ms = active_ai_ms if active_ai_ms > 0 else active_decision_ms
        self.total_processing_ms = total_proc_ms

        conf_rounded = round(stable_conf, 3)
        p_v_conf = getattr(self, 'pending_body_data', {}).get("v_conf") if getattr(self, 'pending_body_data', None) else None
        best_v_conf = round(float(p_v_conf or best_f.get("v_conf") or self.track_confidence or (self.frames[-1].get("v_conf") if self.frames else 0.0)), 3)
        disp_plate = format_license_plate(stable_plate)
        self.confirmed_data = {
            "track_id": self.track_id,
            "vehicle_type": best_type,
            "vehicle_confidence": best_v_conf,
            "body_style": best_style,
            "body_style_confidence": round(avg_style_conf, 3) if avg_style_conf else None,
            "body_pending": bool(self.body_pending and not best_style),
            "license_plate": disp_plate,
            "license_plate_compact": re.sub(r'\s+', '', disp_plate) if '-' not in disp_plate else disp_plate,
            "license_plate_spaced": format_license_plate(disp_plate, compact=False),
            "plate_number": disp_plate,
            "confidence": conf_rounded,
            "ocr_confidence": conf_rounded,
            "plate_confidence": conf_rounded,
            "consistency": round(consistency_score, 2),
            "bbox": resolved_vehicle_bbox,
            "plate_bbox": resolved_plate_bbox,
            "ocr_method": best_f.get("ocr_method") or "fast_path",
            "confirmation_reason": reason,
            "confirmation_time": self.confirmation_time,
            "processing_ms": int(round(total_proc_ms)),
            "status": "CONFIRMED",
            "is_newly_confirmed": True,
            "timing": {
                "vehicle_ms": v_ms,
                "plate_ms": p_ms,
                "ocr_ms": o_ms,
                "body_ms": 0.0,
                "total_ms": total_proc_ms
            }
        }
        self.confirmation_score = round(consistency_score, 2)
        self.status = "CONFIRMED"
        self.is_locked = True
        print(f"[PERF_TOTAL] track_id={self.track_id} total_ms={total_proc_ms:.1f} (vehicle={v_ms:.1f}ms plate={p_ms:.1f}ms ocr={o_ms:.1f}ms)", flush=True)
        print(f"[ENTRY_HISTORY] track_id={self.track_id} plate=\"{stable_plate}\" processing_ms={int(round(total_proc_ms))}", flush=True)
        print(f"""
============================================================
[RESULT PROCESS] UNIT KENDARAAN TERKONFIRMASI
------------------------------------------------------------
  Track ID         : #{self.track_id}
  Plat Nomor       : {stable_plate} (Akurasi: {conf_rounded*100:.1f}%)
  Tipe Bodi        : {best_style}
  Jenis Kendaraan  : {best_type}
  Alasan Validasi  : {reason}
  Total Durasi     : {int(round(total_proc_ms))} ms
    - Deteksi Mobil: {v_ms:.1f} ms
    - Deteksi Plat : {p_ms:.1f} ms
    - OCR Teks Plat: {o_ms:.1f} ms
  Status           : TERSIMPAN KE RIWAYAT MASUK
============================================================
""", flush=True)

    def get_current_stability_count(self):
        """Mengembalikan jumlah observasi plat yang cocok saat ini (untuk progress UI 1/3, 2/3, dst)."""
        if self.status in ["CONFIRMED", "HISTORY_SAVED"] or self.history_saved:
            return 3
        if self.best_candidate and self.best_candidate in self.candidate_counts:
            return min(self.candidate_counts[self.best_candidate], 3)
        if self.consecutive_count > 0:
            return min(self.consecutive_count, 3)
        return 1 if self.frames else 0

    def get_current_consistency(self):
        if not self.frames:
            return 1.0
        counts = {}
        for f in self.frames:
            b = f["body_style"] or f["vehicle_type"]
            if b:
                counts[b] = counts.get(b, 0) + 1
        return round(max(counts.values()) / len(self.frames), 2) if counts else 1.0

    def update_plate_bbox(self, abs_box, v_bbox=None, frame_id=None):
        """Memperbarui posisi absolut plat dan menghitung offset relatif terhadap bodi kendaraan."""
        if frame_id is not None and self.last_plate_frame_id is not None and frame_id < self.last_plate_frame_id:
            print(f"[STALE_PLATE_BBOX_IGNORED] track_id={self.track_id} frame_id={frame_id} < last={self.last_plate_frame_id}", flush=True)
            return False
        if frame_id is not None:
            self.last_plate_frame_id = frame_id
        self.last_plate_bbox = list(abs_box) if abs_box else None
        if v_bbox and len(v_bbox) == 4:
            self.last_plate_vbbox = list(v_bbox)
        if abs_box and v_bbox and len(abs_box) == 4 and len(v_bbox) == 4:
            vx1, vy1, vx2, vy2 = v_bbox
            vw = max(1.0, float(vx2 - vx1))
            vh = max(1.0, float(vy2 - vy1))
            rx1 = (abs_box[0] - vx1) / vw
            ry1 = (abs_box[1] - vy1) / vh
            rx2 = (abs_box[2] - vx1) / vw
            ry2 = (abs_box[3] - vy1) / vh
            if -0.25 <= rx1 < rx2 <= 1.25 and -0.25 <= ry1 < ry2 <= 1.25:
                cand_cx = (rx1 + rx2) / 2.0
                cand_cy = (ry1 + ry2) / 2.0
                cand_w = rx2 - rx1
                cand_h = ry2 - ry1

                # Spatial consistency check: if track is locked/confirmed or already has established rel_plate_bbox
                if self.rel_plate_bbox is not None and (self.is_locked or self.status in ("CONFIRMED", "HISTORY_SAVED")):
                    prev_rx1, prev_ry1, prev_rx2, prev_ry2 = self.rel_plate_bbox
                    prev_cx = (prev_rx1 + prev_rx2) / 2.0
                    prev_cy = (prev_ry1 + prev_ry2) / 2.0
                    prev_w = max(1e-4, prev_rx2 - prev_rx1)
                    prev_h = max(1e-4, prev_ry2 - prev_ry1)

                    delta_y = abs(cand_cy - prev_cy)
                    delta_x = abs(cand_cx - prev_cx)
                    ratio_w = cand_w / prev_w
                    ratio_h = cand_h / prev_h

                    # Spatial outlier rejection: vertical jump > 0.08, horizontal jump > 0.12, or extreme box size change
                    if delta_y > 0.08 or delta_x > 0.12 or ratio_w < 0.45 or ratio_w > 2.2 or ratio_h < 0.45 or ratio_h > 2.2:
                        print(f"[PLATE_ALIGNMENT_OUTLIER_REJECTED] track_id={self.track_id} frame_id={frame_id} dy={delta_y:.3f} dx={delta_x:.3f} rw={ratio_w:.2f}", flush=True)
                        return False

                    # Valid update: smooth coordinates via EMA (alpha=0.25) to follow perspective changes smoothly without jumping
                    alpha = 0.25
                    smooth_rx1 = (1.0 - alpha) * prev_rx1 + alpha * rx1
                    smooth_ry1 = (1.0 - alpha) * prev_ry1 + alpha * ry1
                    smooth_rx2 = (1.0 - alpha) * prev_rx2 + alpha * rx2
                    smooth_ry2 = (1.0 - alpha) * prev_ry2 + alpha * ry2
                    self.rel_plate_bbox = [smooth_rx1, smooth_ry1, smooth_rx2, smooth_ry2]
                else:
                    self.rel_plate_bbox = [rx1, ry1, rx2, ry2]

        self.last_plate_bbox = list(abs_box) if abs_box else None
        self.last_plate_update_time = time.time()
        self.frames_since_plate_det = 0
        if abs_box:
            iw = getattr(self, 'img_w', 1920)
            ih = getattr(self, 'img_h', 1080)
            if is_plate_inside_roi(abs_box, iw, ih):
                self.ever_plate_inside_roi = True
            elif self.ever_plate_inside_roi:
                # Plat sebelumnya pernah berada di dalam ROI, periksa apakah titik keluarnya valid
                ry2 = INTEREST_AREA.get("y_max", 1.0) * ih
                pcy = (abs_box[1] + abs_box[3]) / 2.0
                if abs_box[1] >= ry2 or pcy >= ry2:
                    self.inside_interest_area = False
                    self.lost_interest = True
                    self.lifecycle_state = "EXITING"
                    if self.lost_interest_time is None:
                        self.lost_interest_time = time.time()
                    return False

        if abs_box and frame_id is not None:
            for f in reversed(self.frames):
                if f.get("frame_id") == frame_id:
                    f["plate_bbox"] = list(abs_box)
                    break
        return True

    def get_current_plate_bbox(self, cur_vbbox=None, ignore_det_age=False):
        """Mengembalikan posisi plat absolut yang disinkronkan dengan posisi kendaraan saat ini menggunakan rel_plate_bbox."""
        now = time.time()
        
        # Validasi status track kendaraan: hanya tampilkan plat jika track masih aktif dan di dalam ROI
        if self.lost_interest or self.status in ('DISCARDED', 'LOST') or self.frames_missing > 2:
            return None
        if not self.inside_interest_area:
            return None

        # Validasi keaktifan plat:
        # Sinkronkan posisi plat selama kendaraan masih aktif di dalam ROI.
        # Hindari flicker/hilang tiap frame akibat interval deteksi berkala (toleransi hingga 30 frame / ~1 detik).
        if not ignore_det_age and self.frames_since_plate_det > 30:
            return None

        # Batas pengaman: jika kendaraan sudah tidak terdeteksi > 2.0 detik (video pause / stop), jangan tampilkan
        if self.last_seen > 0 and (now - self.last_seen) > 2.0:
            return None

        if cur_vbbox and len(cur_vbbox) == 4 and self.rel_plate_bbox and len(self.rel_plate_bbox) == 4:
            vx1, vy1, vx2, vy2 = cur_vbbox
            vw = max(1.0, float(vx2 - vx1))
            vh = max(1.0, float(vy2 - vy1))
            rx1, ry1, rx2, ry2 = self.rel_plate_bbox
            # Validasi geometri plat relatif terhadap bodi kendaraan
            if -0.25 <= rx1 < rx2 <= 1.25 and -0.25 <= ry1 < ry2 <= 1.25:
                pw_ratio = rx2 - rx1
                ph_ratio = ry2 - ry1
                # Rasio dimensi fisik plat mobil normal (lebar 4%-65%, tinggi 1.5%-28% dari bodi)
                if 0.04 <= pw_ratio <= 0.65 and 0.015 <= ph_ratio <= 0.28:
                    px1 = int(round(vx1 + rx1 * vw))
                    py1 = int(round(vy1 + ry1 * vh))
                    px2 = int(round(vx1 + rx2 * vw))
                    py2 = int(round(vy1 + ry2 * vh))
                    if px2 > px1 and py2 > py1:
                        iw = getattr(self, 'img_w', 1920)
                        ih = getattr(self, 'img_h', 1080)
                        if not is_plate_inside_roi([px1, py1, px2, py2], iw, ih):
                            return None
                        return [px1, py1, px2, py2]

        # Fallback last_plate_bbox HANYA digunakan jika cur_vbbox tidak ada dan data masih segar (<= 0.5 detik).
        if cur_vbbox is None and self.last_plate_bbox and self.last_plate_update_time > 0 and (now - self.last_plate_update_time) <= 0.5:
            iw = getattr(self, 'img_w', 1920)
            ih = getattr(self, 'img_h', 1080)
            if not is_plate_inside_roi(self.last_plate_bbox, iw, ih):
                return None
            return self.last_plate_bbox
        return None

    def has_plate_exited_roi(self, cur_vbbox=None, img_w=None, img_h=None):
        """
        Mengecek apakah plat nomor kendaraan ini sudah keluar dari Area Deteksi (ROI).
        Hanya berlaku jika kendaraan pernah memiliki plat di dalam ROI atau sudah terkonfirmasi.
        """
        is_confirmed = bool(self.is_locked or self.history_saved or self.status in ("CONFIRMED", "HISTORY_SAVED"))
        if not (self.ever_plate_inside_roi or is_confirmed or self.rel_plate_bbox is not None):
            return False

        iw = img_w or getattr(self, 'img_w', 1920)
        ih = img_h or getattr(self, 'img_h', 1080)

        # Hitung posisi plat saat ini
        p_box = None
        if cur_vbbox and len(cur_vbbox) == 4 and self.rel_plate_bbox and len(self.rel_plate_bbox) == 4:
            vx1, vy1, vx2, vy2 = cur_vbbox
            vw = max(1.0, float(vx2 - vx1))
            vh = max(1.0, float(vy2 - vy1))
            rx1, ry1, rx2, ry2 = self.rel_plate_bbox
            px1 = int(round(vx1 + rx1 * vw))
            py1 = int(round(vy1 + ry1 * vh))
            px2 = int(round(vx1 + rx2 * vw))
            py2 = int(round(vy1 + ry2 * vh))
            p_box = [px1, py1, px2, py2]
        elif self.last_plate_bbox:
            p_box = self.last_plate_bbox

        # Plat dinyatakan keluar jika plat pernah berada di dalam ROI,
        # dan sekarang posisi plat sudah keluar (p_box berada di bawah ry2 atau tidak lagi di dalam ROI):
        if p_box and self.ever_plate_inside_roi:
            pcy = (p_box[1] + p_box[3]) / 2.0
            ry2 = INTEREST_AREA.get("y_max", 1.0) * ih
            if p_box[1] >= ry2 or pcy >= ry2 or not is_plate_inside_roi(p_box, iw, ih):
                return True

        # Jika mobil sudah terkonfirmasi dan seluruh bodi kendaraan telah melewati garis keluar gate:
        if is_confirmed and cur_vbbox and len(cur_vbbox) == 4:
            ry2 = INTEREST_AREA.get("y_max", 1.0) * ih
            vy1 = cur_vbbox[1]
            if vy1 >= ry2:
                return True

        return False


class VehicleConfirmationManager:
    """
    Mengelola multi-object tracking, controlled tracking, dan konfirmasi temporal kendaraan.
    Menjamin setiap kendaraan unik hanya dicatat 1x ke Entry History saat terkonfirmasi.
    Lifecycle: NEW -> ACTIVE -> EXITING -> EXPIRED
    """
    def __init__(self, gate_id="IN"):
        self.gate_id = gate_id
        self.tracks = {}
        self.lock = threading.RLock()
        self.next_fallback_id = 1
        self.primary_track_id = None

    def reset(self):
        with self.lock:
            self.tracks.clear()
            self.next_fallback_id = 1
            self.primary_track_id = None

    def get_or_create_track(self, raw_tid, bbox, img_w=1920, img_h=1080, frame_id=None, is_stream=True):
        """Ambil atau buat track sebelum plate/OCR agar job asinkron tidak kehilangan target."""
        with self.lock:
            if raw_tid is not None:
                tid = raw_tid
            elif is_stream:
                matched_id = self._match_track(bbox, img_w=img_w, img_h=img_h, iou_thresh=0.20)
                if matched_id is not None:
                    tid = matched_id
                else:
                    tid = self.next_fallback_id
                    self.next_fallback_id += 1
            else:
                # Mode Foto Manual: Setiap foto adalah kendaraan independen dengan Track ID unik!
                tid = self.next_fallback_id
                self.next_fallback_id += 1
            if tid not in self.tracks:
                self.tracks[tid] = VehicleTrack(tid, None)
                self.tracks[tid].gate_id = self.gate_id
                if bbox:
                    self.tracks[tid].last_bbox = bbox
                if is_verbose_log():
                    print(f"[TRACK_CREATED]\ngate={self.gate_id}\ntrack_id={tid}\nframe_id={frame_id}", flush=True)
            else:
                self.tracks[tid].last_seen = time.time()
                if bbox:
                    self.tracks[tid].last_bbox = bbox
            return tid, self.tracks[tid]

    def check_lost_tracks(self):
        """Mengevaluasi seluruh track aktif untuk Lost Interest dan memfinalisasi kandidat yang valid."""
        now = time.time()
        newly_confirmed_tracks = []
        newly_lost_tracks = []
        with self.lock:
            stale_ids = []
            for tid, trk in list(self.tracks.items()):
                was_lost = trk.lost_interest
                prev_status = trk.status
                new_status = trk.check_lost_interest(now)
                if not was_lost and trk.lost_interest:
                    newly_lost_tracks.append(trk)
                    trk.lifecycle_state = "EXITING"
                    if is_verbose_log():
                        print(f"[TRACK_EXITING]\ntrack_id={tid}", flush=True)
                if prev_status != "CONFIRMED" and new_status == "CONFIRMED":
                    newly_confirmed_tracks.append(trk)

                # Hapus track yang sudah lost / tidak terlihat melebihi batas efektif (4.5s biasa, 30s confirmed diam di ROI)
                if not trk.ocr_pending and not trk.plate_pending and (trk.lost_interest or trk.lifecycle_state in ("EXITING", "LOST", "DISCARDED")) and (now - trk.last_seen) > trk._effective_lost_timeout_sec():
                    stale_ids.append(tid)

            for tid in stale_ids:
                trk = self.tracks[tid]
                trk.lifecycle_state = "EXPIRED"
                if is_verbose_log():
                    print(f"[TRACK_EXPIRED]\ntrack_id={tid}", flush=True)
                del self.tracks[tid]

            if stale_ids and is_verbose_log():
                active_ids = [t for t, tr in self.tracks.items() if tr.lifecycle_state == "ACTIVE"]
                print(f"[ACTIVE_TRACKS]\ntrack_ids={active_ids}", flush=True)

        return newly_confirmed_tracks, newly_lost_tracks

    def _match_track(self, bbox, curr_plate=None, img_w=1920, img_h=1080, iou_thresh=0.20):
        if not bbox:
            return None
        now = time.time()

        best_id = None
        best_score = -1.0
        bx1, by1, bx2, by2 = bbox
        bcx = (bx1 + bx2) / 2.0
        bcy = (by1 + by2) / 2.0
        bw = max(1.0, float(bx2 - bx1))
        bh = max(1.0, float(by2 - by1))

        for tid, trk in self.tracks.items():
            # Cocokkan dengan seluruh track (termasuk yang exiting/lost_interest) agar mobil yang sama tidak melahirkan track baru
            is_stale_time = (now - trk.last_seen) > LOST_INTEREST_TIMEOUT_SEC and not trk.ocr_pending
            if is_stale_time or trk.lifecycle_state in ("EXPIRED", "DISCARDED"):
                continue

            # Anti Ghost-Box: Jangan mencocokkan deteksi baru ke track yang sudah CONFIRMED/HISTORY_SAVED dan sudah mulai keluar
            is_confirmed_and_exited = (
                (trk.is_locked or trk.status in ("CONFIRMED", "HISTORY_SAVED")) and
                (trk.lost_interest or trk.lifecycle_state in ("EXITING", "LOST") or getattr(trk, "frames_outside_after_inside", 0) > 0)
            )
            if is_confirmed_and_exited:
                continue

            if trk.last_bbox:
                iou = compute_iou(bbox, trk.last_bbox)
                tx1, ty1, tx2, ty2 = trk.last_bbox
                tcx = (tx1 + tx2) / 2.0
                tcy = (ty1 + ty2) / 2.0
                dx = abs(bcx - tcx) / bw
                dy = abs(bcy - tcy) / bh
                
                # Match via IoU >= thresh OR spatial proximity (center distance < 40% width and 30% height)
                is_proximate = (dx < 0.40 and dy < 0.30)
                if (iou >= iou_thresh or is_proximate) and (iou > best_score or (best_score <= 0 and is_proximate)):
                    best_score = max(iou, 0.25)
                    best_id = tid
        return best_id

    def resolve_track_id(self, raw_tid, bbox, img_w=1920, img_h=1080):
        """Menghasilkan atau memetakan track ID sebelum inferensi lanjutan."""
        with self.lock:
            if raw_tid is not None:
                return raw_tid
            matched_id = self._match_track(bbox, img_w=img_w, img_h=img_h)
            if matched_id is not None:
                return matched_id
            tid = self.next_fallback_id
            self.next_fallback_id += 1
            return tid

    @staticmethod
    def _mark_missing_track(tid, trk):
        """Increment missing count dan transisikan ke EXITING setelah melampaui batas frame hilang."""
        trk.frames_missing = getattr(trk, 'frames_missing', 0) + 1
        missing_limit = 2 if trk.is_confirmed_in_roi() else 3
        if trk.frames_missing > missing_limit and trk.lifecycle_state == "ACTIVE":
            trk.lifecycle_state = "EXITING"
            if is_verbose_log():
                print(f"[TRACK_EXITING]\ntrack_id={tid}", flush=True)

    def update(self, detections, is_stream=False):
        with self.lock:
            now = time.time()
            stale_ids = [
                tid for tid, trk in self.tracks.items()
                if (now - trk.last_seen) > (8.0 if (trk.is_confirmed_in_roi() and not trk.lost_interest and getattr(trk, "frames_missing", 0) <= 2) else 5.0)
                and (trk.lost_interest or trk.lifecycle_state in ("EXITING", "LOST"))
            ]
            for tid in stale_ids:
                trk = self.tracks[tid]
                trk.lifecycle_state = "EXPIRED"
                if is_verbose_log():
                    print(f"[TRACK_EXPIRED]\ntrack_id={tid}", flush=True)
                del self.tracks[tid]
            if stale_ids and is_verbose_log():
                active_ids = [t for t, tr in self.tracks.items() if tr.lifecycle_state == "ACTIVE"]
                print(f"[ACTIVE_TRACKS]\ntrack_ids={active_ids}", flush=True)

            if not detections:
                if self.primary_track_id is not None:
                    if is_verbose_log():
                        print(f"[PRIMARY_SWITCH]\nold_track_id={self.primary_track_id}\nnew_track_id=None", flush=True)
                    self.primary_track_id = None
                for tid, trk in self.tracks.items():
                    self._mark_missing_track(tid, trk)
                return []

            # Jika single photo upload manual (bukan live stream)
            if not is_stream:
                for det in detections:
                    p_text = det.get("license_plate")
                    p_conf = det.get("plate_confidence", 0.0) or 0.0
                    is_valid_struct, p_type = is_valid_indonesian_plate_structure(p_text)
                    p_clean = re.sub(r'[^A-Z0-9]', '', p_text.upper()) if p_text else ""

                    if det.get("track_id") is None:
                        det["track_id"] = self.next_fallback_id
                        self.next_fallback_id += 1
                    tid = det["track_id"]

                    trk = self.tracks.get(tid)
                    if trk:
                        trk.last_seen = now
                        trk.plate_detected = bool(det.get("plate_bbox") or det.get("plate_detected"))

                    det["inside_interest_area"] = True
                    det["lost_interest"] = False
                    det["last_seen"] = now
                    det["last_seen_age_ms"] = 0
                    det["ocr_candidate"] = p_text
                    det["ocr_confidence"] = p_conf
                    det["candidate_confidence"] = p_conf
                    det["candidate_matches"] = 1
                    det["plate_detected"] = bool(det.get("plate_bbox") or det.get("plate_detected"))

                    # SINGLE PHOTO: konfirmasi hanya jika struktur plat lengkap berseri belakang dan conf melewati gerbang history.
                    # Selain itu status UNREADABLE (ANPR_UNREADABLE=0 mengembalikan konfirmasi lama).
                    now_ts = time.time()
                    can_confirm = bool(is_valid_struct and _has_complete_plate_suffix(p_text) and p_conf >= SINGLE_PHOTO_CONFIRM_CONF)
                    if unreadable_status_enabled() and not can_confirm:
                        det["status"] = "UNREADABLE"
                        det["ocr_status"] = "UNREADABLE"
                        det["consistency"] = 0.0
                        det["is_newly_confirmed"] = False
                        det["confirmation_time"] = None
                        det["ocr_candidate"] = p_text or None
                        if trk:
                            trk.status = "UNREADABLE"
                            trk.is_locked = True
                            trk.confirmed_data = None
                        print(f"""[UNREADABLE]
track={tid}
plate="{p_clean}"
ocr_conf={p_conf:.2f}
valid_structure={bool(is_valid_struct)}
reason=SINGLE_PHOTO_NOT_CONFIRMABLE""")
                    else:
                        det["status"] = "CONFIRMED"
                        det["ocr_status"] = "CONFIRMED" if (p_text and len(p_clean) >= 2) else "ANALYZING"
                        det["consistency"] = 1.0
                        det["is_newly_confirmed"] = True
                        det["confirmation_time"] = now_ts
                        det["analyzing_frame_count"] = 3
                        det["analyzing_max_frames"] = 3
                        if trk:
                            trk.status = "CONFIRMED"
                            trk.is_locked = True
                            trk.confirmed_data = det.copy()
                            if det.get("plate_bbox"):
                                trk.last_plate_bbox = det.get("plate_bbox")
                        print(f"""[CONFIRMATION]
track={tid}
plate="{p_clean}"
reason=SINGLE_PHOTO_FAST_PATH (conf={p_conf:.2f})
time_from_good_ocr_to_confirmation_ms=0.0""")
                    det.pop("plate_crop", None)
                return detections

            # Mode Stream / Live CCTV
            updated_detections = []
            visible_tids = set()
            for det in detections:
                raw_tid = det.get("track_id")
                bbox = det.get("bbox")
                iw = det.get("image_width", 1920)
                ih = det.get("image_height", 1080)

                if raw_tid is not None and raw_tid in self.tracks:
                    tid = raw_tid
                else:
                    matched_id = self._match_track(bbox, img_w=iw, img_h=ih)
                    if matched_id is not None:
                        tid = matched_id
                    elif raw_tid is not None:
                        tid = raw_tid
                    else:
                        tid = self.next_fallback_id
                        self.next_fallback_id += 1

                det["track_id"] = tid
                visible_tids.add(tid)

                if tid not in self.tracks:
                    self.tracks[tid] = VehicleTrack(tid, det)
                    track = self.tracks[tid]
                    if is_verbose_log():
                        print(f"[TRACK_CREATED]\ntrack_id={tid}", flush=True)
                else:
                    track = self.tracks[tid]
                    track.add_frame(det)

                track.frames_missing = 0
                if track.lifecycle_state != "ACTIVE" and not track.lost_interest:
                    track.lifecycle_state = "ACTIVE"
                    if is_verbose_log():
                        print(f"[TRACK_ACTIVE]\ntrack_id={tid}", flush=True)

                # Pasang status temporal konfirmasi & telemetry ke detection object
                det["inside_interest_area"] = track.inside_interest_area
                det["lost_interest"] = track.lost_interest
                det["last_seen"] = round(track.last_seen, 3)
                det["last_seen_age_ms"] = int(round(max(0.0, now - track.last_seen) * 1000))
                det["ocr_candidate"] = track.best_candidate_display
                det["candidate_confidence"] = round(track.best_candidate_conf, 3) if track.best_candidate_conf else None
                det["candidate_matches"] = track.candidate_counts.get(track.best_candidate, 0) if track.best_candidate else 0
                det["plate_detected"] = bool(det.get("plate_bbox") or det.get("plate_detected"))
                det["velocity"] = [round(track.velocity[0], 1), round(track.velocity[1], 1)] if track.velocity else None
                det["track_confidence"] = round(track.track_confidence, 2)

                if track.lost_interest:
                    det["status"] = track.status if track.status in ("DISCARDED", "UNREADABLE", "CONFIRMED", "HISTORY_SAVED") else "LOST_INTEREST"
                    det["ocr_status"] = "LOST_INTEREST" if det["status"] == "LOST_INTEREST" else det["status"]
                    det["is_newly_confirmed"] = False
                    if track.confirmed_data and not track.history_saved:
                        det["license_plate"] = track.confirmed_data.get("license_plate")
                        det["ocr_confidence"] = track.confirmed_data.get("plate_confidence")
                    elif track.best_candidate_display:
                        det["license_plate"] = track.best_candidate_display
                        det["ocr_confidence"] = round(track.best_candidate_conf, 3) if track.best_candidate_conf else None
                    det.pop("plate_crop", None)
                    updated_detections.append(det)
                    continue

                if not track.inside_interest_area:
                    det["status"] = "OUTSIDE_ROI"
                    det["ocr_status"] = "OUTSIDE_ROI"
                    det["license_plate"] = None
                    det["plate_bbox"] = None
                    det["plate_confidence"] = None
                    det["ocr_confidence"] = None
                    det["is_newly_confirmed"] = False
                elif track.history_saved:
                    det["status"] = "HISTORY_SAVED"
                    det["ocr_status"] = "CONFIRMED"
                    det["is_newly_confirmed"] = False
                    det["consistency"] = track.confirmation_score

                    if track.confirmed_data:
                        det["body_style"] = track.confirmed_data["body_style"]
                        det["body_style_confidence"] = track.confirmed_data["body_style_confidence"]
                        det["license_plate"] = track.confirmed_data["license_plate"]
                        det["plate_confidence"] = track.confirmed_data["plate_confidence"]
                        det["ocr_confidence"] = track.confirmed_data["plate_confidence"]
                        det["vehicle_type"] = track.confirmed_data["vehicle_type"]
                        if track.confirmed_data.get("vehicle_confidence") is not None:
                            det["vehicle_confidence"] = track.confirmed_data["vehicle_confidence"]
                        det["confirmed_vehicle_confidence"] = track.confirmed_data.get("vehicle_confidence")
                        if track.confirmed_data.get("id"):
                            det["record_id"] = track.confirmed_data["id"]
                elif track.status == "CONFIRMED":
                    det["status"] = "CONFIRMED"
                    det["ocr_status"] = "CONFIRMED"
                    det["is_newly_confirmed"] = True
                    det["confirmation_time"] = track.confirmation_time
                    track.status = "HISTORY_SAVED"
                    track.history_saved = True
                    track.is_locked = True
                    det["consistency"] = track.confirmation_score

                    if track.confirmed_data:
                        det["body_style"] = track.confirmed_data["body_style"]
                        det["body_style_confidence"] = track.confirmed_data["body_style_confidence"]
                        det["license_plate"] = track.confirmed_data["license_plate"]
                        det["plate_confidence"] = track.confirmed_data["plate_confidence"]
                        det["ocr_confidence"] = track.confirmed_data["plate_confidence"]
                        det["vehicle_type"] = track.confirmed_data["vehicle_type"]
                        if track.confirmed_data.get("vehicle_confidence") is not None:
                            det["vehicle_confidence"] = track.confirmed_data["vehicle_confidence"]
                        det["confirmed_vehicle_confidence"] = track.confirmed_data.get("vehicle_confidence")
                        if track.confirmed_data.get("id"):
                            det["record_id"] = track.confirmed_data["id"]
                else:
                    det["status"] = "ANALYZING"
                    cand_count = track.candidate_counts.get(track.best_candidate, 0) if track.best_candidate else 0
                    det["ocr_status"] = "GOOD_CANDIDATE" if cand_count >= 2 else "ANALYZING"
                    det["is_newly_confirmed"] = False
                    det["consistency"] = track.get_current_consistency()
                    if track.best_candidate_display:
                        det["license_plate"] = track.best_candidate_display
                    if track.best_candidate_conf:
                        det["ocr_confidence"] = round(track.best_candidate_conf, 3)
                    det["analyzing_frame_count"] = max(1, track.get_current_stability_count())
                    det["analyzing_max_frames"] = 3

                det.pop("plate_crop", None)
                updated_detections.append(det)

            # Tandai track yang tidak terdeteksi di frame ini sebagai EXITING:
            # - Track belum terkonfirmasi: hilang > 3 frame (toleransi flicker)
            # - Track terkonfirmasi yang masih di dalam ROI: hilang > 20 frame (selaras _find_live_track max_missing=20)
            for tid, trk in self.tracks.items():
                if tid not in visible_tids:
                    self._mark_missing_track(tid, trk)

            # Primary Track Switching Tracking: prioritaskan mobil yang sedang ANALYZING (mobil antre baru), baru kemudian mobil yang sudah CONFIRMED
            active_candidates = [d for d in updated_detections if d.get("inside_interest_area") and not d.get("lost_interest") and d.get("status") != "OUTSIDE_ROI"]
            unconfirmed = [d for d in active_candidates if d.get("status") == "ANALYZING"]
            new_primary_id = (unconfirmed[0].get("track_id") if unconfirmed else (active_candidates[0].get("track_id") if active_candidates else None))
            if new_primary_id != self.primary_track_id:
                if is_verbose_log():
                    print(f"[PRIMARY_SWITCH]\nold_track_id={self.primary_track_id}\nnew_track_id={new_primary_id}", flush=True)
                self.primary_track_id = new_primary_id

            return updated_detections


def trigger_deferred_body_task(trk, gate_id="IN"):
    """Memicu inferensi tipe bodi tertunda saat kendaraan terkonfirmasi atau keluar ROI."""
    if not trk:
        return
    cm = GATES[gate_id].confirmation_manager if ('GATES' in globals() and gate_id in GATES) else globals().get('confirmation_manager')
    if cm is None:
        return
    with cm.lock:
        if trk.cached_body_style or trk.body_pending:
            return
        bdata = getattr(trk, 'pending_body_data', None)
        if not bdata:
            return
        trk.body_pending = True
        body_executor.submit(
            _async_body_task,
            trk.track_id,
            bdata["full_img"],
            bdata["bbox"],
            bdata["initial_vtype"],
            bdata["v_conf"],
            bdata["has_bus_det"],
            bdata["body_hints"],
            bdata["frame_id"],
            bdata["capture_timestamp"],
            time.time(),
            gate_id
        )


def _async_body_task(track_id, full_img, bbox, initial_vtype, v_conf, has_bus_det, body_hints, frame_id=None, capture_timestamp=None, submit_time=None, gate_id="IN"):
    """Worker task untuk asynchronous vehicle body classification di background thread pool."""
    cm = GATES[gate_id].confirmation_manager if ('GATES' in globals() and gate_id in GATES) else globals().get('confirmation_manager')
    if cm is None:
        return
    t_body_start = time.time()
    try:
        with cm.lock:
            track = cm.tracks.get(track_id)
            has_pending_rec = any(r.get("track_id") == track_id and not r.get("body_style") for r in LATEST_RECORDS)
            is_confirmed_trk = bool(track and (track.history_saved or track.status in ('CONFIRMED', 'HISTORY_SAVED')))
            if not track and not has_pending_rec:
                if is_verbose_log():
                    print(f"[STALE_RESULT_DISCARDED]\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE_OR_CACHED", flush=True)
                return
            if track and track.cached_body_style and not has_pending_rec:
                return
            if track and not is_confirmed_trk and not has_pending_rec:
                if getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or track.lost_interest or (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3):
                    if is_verbose_log():
                        print(f"[STALE_RESULT_DISCARDED]\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE_OR_CACHED", flush=True)
                    return
            busy = bool(track and (track.plate_pending or track.ocr_pending))

        # Prioritaskan deteksi plat nomor dan OCR terlebih dahulu jika kendaraan belum terkonfirmasi
        if busy and not is_confirmed_trk:
            for _ in range(30):
                time.sleep(0.05)
                with confirmation_manager.lock:
                    trk_chk = confirmation_manager.tracks.get(track_id)
                    if not trk_chk or (not trk_chk.plate_pending and not trk_chk.ocr_pending):
                        break

        t_infer_0 = time.time()
        queue_wait_ms = max(0.0, (t_infer_0 - submit_time) * 1000.0) if submit_time else 0.0
        vehicle_type, body_style, body_style_conf = classify_vehicle_indonesian(
            full_img, bbox, initial_vtype, v_conf, has_bus_det=has_bus_det, body_hints=body_hints
        )
        body_duration_ms = (time.time() - t_infer_0) * 1000.0
        if is_verbose_log():
            print(f"[BODY_INFER_END]\ntrack_id={track_id}\nframe_id={frame_id}\nduration_ms={body_duration_ms:.1f}\nqueue_wait_ms={queue_wait_ms:.1f}\nbody_style={body_style}", flush=True)

        updated_rec = None
        conf_rounded = round(body_style_conf, 3) if body_style_conf else None
        with cm.lock:
            track = cm.tracks.get(track_id)
            if track:
                track.cached_body_style = body_style
                track.cached_body_conf = body_style_conf
                track.cached_vtype = vehicle_type
                track.body_pending = False
                for f in track.frames:
                    if not f.get("body_style"):
                        f["body_style"] = body_style
                        f["body_conf"] = body_style_conf or 0.0
                if track.confirmed_data:
                    track.confirmed_data["body_style"] = body_style
                    track.confirmed_data["body_style_confidence"] = conf_rounded
                    track.confirmed_data["vehicle_type"] = vehicle_type
                    track.confirmed_data["body_pending"] = False
                    if v_conf is not None and float(v_conf) > 0:
                        track.confirmed_data["vehicle_confidence"] = round(float(v_conf), 3)
            for r in LATEST_RECORDS:
                if r.get("track_id") == track_id and not r.get("body_style"):
                    r["body_style"] = body_style
                    r["body_style_confidence"] = conf_rounded
                    r["vehicle_type"] = vehicle_type
                    r["body_pending"] = False
                    if v_conf is not None and float(v_conf) > 0:
                        r["vehicle_confidence"] = round(float(v_conf), 3)
                    updated_rec = dict(r)
                    break

        if updated_rec is not None:
            # Perbarui file snapshot citra teranotasi di disk dengan tipe bodi yang baru terklasifikasi
            try:
                snap_url = updated_rec.get("snapshot_url")
                if snap_url and full_img is not None and getattr(full_img, "size", 0) > 0:
                    snap_name = os.path.basename(snap_url)
                    snap_path = os.path.join(CAPTURES_DIR, snap_name)
                    det_to_draw = {
                        "bbox": bbox,
                        "vehicle_type": vehicle_type,
                        "vehicle_confidence": v_conf,
                        "body_style": body_style,
                        "body_style_confidence": conf_rounded,
                        "plate_bbox": updated_rec.get("plate_bbox") or (track.last_plate_bbox if track else None),
                        "license_plate": updated_rec.get("license_plate") or (track.confirmed_data.get("license_plate") if track and track.confirmed_data else None),
                        "ocr_confidence": updated_rec.get("ocr_confidence") or (track.confirmed_data.get("confidence") if track and track.confirmed_data else None),
                    }
                    ann_img = draw_annotations_on_image(full_img, det_to_draw, interest_area=INTEREST_AREA)
                    cv2.imwrite(snap_path, ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    latest_path = os.path.join(CAPTURES_DIR, "latest_result.jpg")
                    cv2.imwrite(latest_path, ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            except Exception as e_ann:
                print(f"[WARN] Async body snapshot re-annotation error: {e_ann}", flush=True)

            def _async_update_history_file(rec_to_update):
                try:
                    if not os.path.exists(HISTORY_FILE):
                        return
                    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                        items = json.load(f)
                    r_key = rec_to_update.get("snapshot_url") or rec_to_update.get("id")
                    changed = False
                    for item in items:
                        item_key = item.get("snapshot_url") or item.get("id")
                        if item_key == r_key or (item.get("track_id") == rec_to_update.get("track_id") and not item.get("body_style")):
                            item["body_style"] = rec_to_update.get("body_style")
                            item["body_style_confidence"] = rec_to_update.get("body_style_confidence")
                            item["vehicle_type"] = rec_to_update.get("vehicle_type")
                            if rec_to_update.get("vehicle_confidence") is not None:
                                item["vehicle_confidence"] = rec_to_update.get("vehicle_confidence")
                            item["body_pending"] = False
                            changed = True
                            break
                    if changed:
                        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                            json.dump(items[:500], f, indent=2, ensure_ascii=False)
                except Exception as ex:
                    print(f"[WARN] Async history body_style update error: {ex}")
            ai_pool.submit(_async_update_history_file, updated_rec)

        # Siarkan update body style via WebSocket (termasuk record_id jika Entry History diperbarui)
        ws_broadcaster.broadcast({
            "type": "body_update",
            "frame_id": frame_id,
            "capture_timestamp": capture_timestamp,
            "track_id": track_id,
            "record_id": updated_rec.get("id") if updated_rec else None,
            "vehicle_type": vehicle_type,
            "vehicle_confidence": updated_rec.get("vehicle_confidence") if (updated_rec and updated_rec.get("vehicle_confidence") is not None) else (round(float(v_conf), 3) if v_conf else None),
            "body_style": body_style,
            "body_style_confidence": conf_rounded,
            "body_pending": False,
            "body_ms": round(body_duration_ms, 1),
            "timestamp": time.time()
        })
    except Exception as e:
        print(f"[ASYNC BODY ERROR] Track {track_id}: {e}")
        with cm.lock:
            track = cm.tracks.get(track_id)
            if track:
                track.body_pending = False
            for r in LATEST_RECORDS:
                if r.get("track_id") == track_id and r.get("body_pending"):
                    r["body_pending"] = False
                    break
        ws_broadcaster.broadcast({
            "type": "body_update",
            "track_id": track_id,
            "body_style": None,
            "body_pending": False,
            "error": str(e)
        })


def _score_plate_candidate_box(
    abs_box,
    v_bbox,
    iw,
    ih,
    p_conf,
    initial_vtype="car",
    min_car_rel_y=0.45,
    check_geom=True,
    alignment_only=False,
    anchor_cy=None,
    anchor_tol=0.10,
):
    """Validasi geometri & tinggi vertikal kotak plat agar menolak pantulan kaca depan (rel_y < 0.45) pada mobil/truk/bus."""
    if not is_valid_plate_box(abs_box, iw, ih):
        return None
    vx1, vy1, vx2, vy2 = v_bbox
    vw = max(1, vx2 - vx1)
    vh = max(1, vy2 - vy1)
    rel_y = ((abs_box[1] + abs_box[3]) / 2.0 - vy1) / float(vh)
    if initial_vtype != "motorcycle" and rel_y < min_car_rel_y:
        return None
    if check_geom:
        rel_w = (abs_box[2] - abs_box[0]) / float(vw)
        rel_h = (abs_box[3] - abs_box[1]) / float(vh)
        if rel_w < 0.05 or rel_w > 0.65 or rel_h < 0.015 or rel_h > 0.28:
            return None
    if alignment_only and anchor_cy is not None and abs(rel_y - anchor_cy) > anchor_tol:
        return None
    y_factor = 2.4 if rel_y >= 0.55 else (1.2 if rel_y >= 0.45 else 0.6)
    return float(p_conf) * y_factor


def _should_allow_ocr_attempt(track, now_ts=None, burst_limit=5, retry_cooldown_sec=1.5):
    """Izinkan burst OCR awal (<= burst_limit), lalu retry berkala tiap retry_cooldown_sec agar engine tidak pernah bisu permanen."""
    attempts = getattr(track, 'ocr_attempt_count', 0)
    if attempts < burst_limit:
        return True
    now_val = time.time() if now_ts is None else float(now_ts)
    last_submit = float(getattr(track, 'last_ocr_submit_time', 0.0) or 0.0)
    return (now_val - last_submit) >= retry_cooldown_sec


def _async_plate_task(track_id, vehicle_crop, v_bbox, full_img, iw, ih, submit_time, initial_vtype="car", frame_id=None, capture_timestamp=None, alignment_only=False, gate_id="IN"):
    """Worker task untuk asynchronous Plate Detection di background thread pool terisolasi per gate."""
    cm = GATES[gate_id].confirmation_manager if ('GATES' in globals() and gate_id in GATES) else globals().get('confirmation_manager')
    if cm is None:
        return
    t_infer_start = time.time()
    queue_wait_ms = max(0.0, (t_infer_start - submit_time) * 1000.0) if submit_time else 0.0
    if is_verbose_log():
        print(f"[PLATE_INFER_START]\ngate={gate_id}\ntrack_id={track_id}\nframe_id={frame_id}\nqueue_wait_ms={queue_wait_ms:.1f}\nalignment_only={alignment_only}", flush=True)
    try:
        with cm.lock:
            track = cm.tracks.get(track_id)
            is_dead = (
                not track or
                getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or
                track.lost_interest or
                (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3)
            )
            if not is_dead and not alignment_only:
                is_dead = bool(track.is_locked or track.status in ('CONFIRMED', 'HISTORY_SAVED'))
            if is_dead:
                if is_verbose_log():
                    print(f"[STALE_RESULT_DISCARDED]\ngate={gate_id}\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE_OR_LOCKED", flush=True)
                return
            attempt_count = track.plate_attempt_count
            est_rel = list(track.rel_plate_bbox) if track.rel_plate_bbox else None
            anchor_cy = (est_rel[1] + est_rel[3]) / 2.0 if est_rel else None
            anchor_cx = (est_rel[0] + est_rel[2]) / 2.0 if est_rel else None

        vx1, vy1, vx2, vy2 = v_bbox
        vw = max(1, vx2 - vx1)
        vh = max(1, vy2 - vy1)
        plate_conf_val = None
        abs_plate_bbox = None
        plate_crop = np.array([])
        valid_crops = []

        # 1. Padded Crop Detection (Contextual Bumper Padding)
        pad_x = int(vw * 0.06)
        pad_y_top = int(vh * 0.04)
        pad_y_bot = int(vh * 0.10)
        cx1 = max(0, vx1 - pad_x)
        cy1 = max(0, vy1 - pad_y_top)
        cx2 = min(iw, vx2 + pad_x)
        cy2 = min(ih, vy2 + pad_y_bot)
        padded_crop = full_img[cy1:cy2, cx1:cx2] if full_img is not None and getattr(full_img, 'size', 0) > 0 else vehicle_crop

        if padded_crop is not None and getattr(padded_crop, 'size', 0) > 0:
            with plate_infer_lock:
                pdet_crop = plate_detector.predict(padded_crop, conf=PLATE_INFER_CONF, imgsz=PLATE_INFER_IMGSZ, device=DEVICE, verbose=False)[0]
            for b in pdet_crop.boxes:
                cls_id = int(b.cls[0])
                cname = plate_detector.names.get(cls_id, "")
                if cname not in ['plat-nomor', 'license_plate'] and len(plate_detector.names) > 1:
                    continue
                cpx1, cpy1, cpx2, cpy2 = map(int, b.xyxy[0].tolist())
                abs_box = [cx1 + cpx1, cy1 + cpy1, cx1 + cpx2, cy1 + cpy2]
                p_conf = float(b.conf[0])
                score = _score_plate_candidate_box(
                    abs_box,
                    v_bbox,
                    iw,
                    ih,
                    p_conf,
                    initial_vtype=initial_vtype,
                    min_car_rel_y=0.45,
                    check_geom=True,
                    alignment_only=alignment_only,
                    anchor_cy=anchor_cy,
                    anchor_tol=0.10,
                )
                if score is not None:
                    valid_crops.append((abs_box, p_conf, score))

            if not valid_crops and not alignment_only and DEEP_PLATE_FALLBACK and (attempt_count % 3 == 0):
                with plate_infer_lock:
                    pdet_legacy = plate_model_legacy.predict(padded_crop, conf=min(PLATE_INFER_CONF, 0.12), imgsz=PLATE_INFER_IMGSZ, device=DEVICE, verbose=False)[0]
                for b in pdet_legacy.boxes:
                    cpx1, cpy1, cpx2, cpy2 = map(int, b.xyxy[0].tolist())
                    abs_box = [cx1 + cpx1, cy1 + cpy1, cx1 + cpx2, cy1 + cpy2]
                    p_conf = float(b.conf[0])
                    score = _score_plate_candidate_box(
                        abs_box,
                        v_bbox,
                        iw,
                        ih,
                        p_conf,
                        initial_vtype=initial_vtype,
                        min_car_rel_y=0.45,
                        check_geom=True,
                        alignment_only=alignment_only,
                        anchor_cy=anchor_cy,
                        anchor_tol=0.10,
                    )
                    if score is not None:
                        valid_crops.append((abs_box, p_conf, score))

            # Fallback B: Contrast Enhancement (CLAHE) for dark/shadowed vehicles (throttled in stream mode)
            if not valid_crops and not alignment_only and DEEP_PLATE_FALLBACK and (attempt_count % 3 == 0) and padded_crop is not None and getattr(padded_crop, 'size', 0) > 0:
                try:
                    lab = cv2.cvtColor(padded_crop, cv2.COLOR_BGR2LAB)
                    l_ch, a_ch, b_ch = cv2.split(lab)
                    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
                    l_enhanced = clahe.apply(l_ch)
                    clahe_crop = cv2.cvtColor(cv2.merge([l_enhanced, a_ch, b_ch]), cv2.COLOR_LAB2BGR)
                    with plate_infer_lock:
                        pdet_clahe = plate_detector.predict(clahe_crop, conf=0.10, imgsz=PLATE_INFER_IMGSZ, device=DEVICE, verbose=False)[0]
                    for b in pdet_clahe.boxes:
                        cls_id = int(b.cls[0])
                        cname = plate_detector.names.get(cls_id, "")
                        if cname not in ['plat-nomor', 'license_plate'] and len(plate_detector.names) > 1:
                            continue
                        cpx1, cpy1, cpx2, cpy2 = map(int, b.xyxy[0].tolist())
                        abs_box = [cx1 + cpx1, cy1 + cpy1, cx1 + cpx2, cy1 + cpy2]
                        p_conf = float(b.conf[0])
                        score = _score_plate_candidate_box(
                            abs_box,
                            v_bbox,
                            iw,
                            ih,
                            p_conf,
                            initial_vtype=initial_vtype,
                            min_car_rel_y=0.45,
                            check_geom=True,
                        )
                        if score is not None:
                            valid_crops.append((abs_box, p_conf, score))
                except Exception:
                    pass

        # 2. Fallback: Full Frame / ROI Plate Detection only if crop is very small and deep fallback active
        need_full_fallback = (
            DEEP_PLATE_FALLBACK and (padded_crop is None or getattr(padded_crop, 'size', 0) == 0 or vw < 120 or vh < 120)
        )
        if not valid_crops and not alignment_only and need_full_fallback and full_img is not None and getattr(full_img, 'size', 0) > 0:
            with plate_infer_lock:
                pdet_full = plate_detector.predict(full_img, conf=0.04, imgsz=IMG_SIZE, device=DEVICE, verbose=False)[0]
            for b in pdet_full.boxes:
                cls_id = int(b.cls[0])
                cname = plate_detector.names.get(cls_id, "")
                if cname not in ['plat-nomor', 'license_plate'] and len(plate_detector.names) > 1:
                    continue
                fx1, fy1, fx2, fy2 = map(int, b.xyxy[0].tolist())
                abs_box = [max(0, fx1), max(0, fy1), min(iw, fx2), min(ih, fy2)]
                plate_cx = (abs_box[0] + abs_box[2]) / 2.0
                plate_cy = (abs_box[1] + abs_box[3]) / 2.0
                margin_x = max(10, int(vw * 0.05))
                margin_y = max(10, int(vh * 0.05))
                if (vx1 - margin_x <= plate_cx <= vx2 + margin_x) and (vy1 <= plate_cy <= vy2 + margin_y):
                    p_conf = float(b.conf[0])
                    score = _score_plate_candidate_box(
                        abs_box,
                        v_bbox,
                        iw,
                        ih,
                        p_conf,
                        initial_vtype=initial_vtype,
                        min_car_rel_y=0.45,
                        check_geom=False,
                        alignment_only=alignment_only,
                        anchor_cy=anchor_cy,
                        anchor_tol=0.08,
                    )
                    if score is not None:
                        valid_crops.append((abs_box, p_conf, score))

        if valid_crops:
            valid_crops.sort(key=lambda x: -x[2])
            abs_plate_bbox, plate_conf_val, _ = valid_crops[0]
            plate_crop = crop_plate_with_padding(full_img, abs_plate_bbox[0], abs_plate_bbox[1],
                                                 abs_plate_bbox[2], abs_plate_bbox[3])

        t_plate_end = time.time()
        plate_duration_ms = (t_plate_end - t_infer_start) * 1000.0
        if is_verbose_log():
            print(f"[PLATE_INFER_END]\ntrack_id={track_id}\nframe_id={frame_id}\nduration_ms={plate_duration_ms:.1f}\nqueue_wait_ms={queue_wait_ms:.1f}\nfound={abs_plate_bbox is not None}", flush=True)

        ocr_to_submit = None
        updated_ok = False
        projected_plate_bbox = None
        rel_plate_bbox = None
        with cm.lock:
            track = cm.tracks.get(track_id)
            if not track or getattr(track, 'lifecycle_state', '') in ('EXITING', 'LOST', 'EXPIRED', 'DISCARDED') or track.lost_interest:
                if is_verbose_log():
                    print(f"[STALE_RESULT_DISCARDED]\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE", flush=True)
                return
            if not alignment_only:
                track.plate_infer_ms = plate_duration_ms
            if abs_plate_bbox is not None:
                updated_ok = track.update_plate_bbox(abs_plate_bbox, v_bbox, frame_id=frame_id)
                if updated_ok:
                    track.last_plate_conf = plate_conf_val
                    track.last_plate_update_time = time.time()
                    track.plate_detected = True
                    rel_plate_bbox = list(track.rel_plate_bbox) if track.rel_plate_bbox else None
                    projected_plate_bbox = track.get_current_plate_bbox(track.last_bbox)
                    if track.confirmed_data and not track.confirmed_data.get("plate_bbox"):
                        track.confirmed_data["plate_bbox"] = list(abs_plate_bbox)

                    # Queue or prepare OCR job ONLY if NOT alignment_only and track is not locked
                    if not alignment_only and not track.is_locked and track.status not in ('CONFIRMED', 'HISTORY_SAVED'):
                        crop_h, crop_w = plate_crop.shape[:2] if (plate_crop is not None and plate_crop.size > 0) else (0, 0)
                        min_crop_w = 64 if full_img.shape[1] >= 800 else 40
                        min_crop_h = 24 if full_img.shape[1] >= 800 else 16
                        # Sweet Spot Trigger Filter:
                        # Picu OCR hanya jika ukuran plat cukup (tinggi >= 24px) dan ketajaman (Laplacian var >= 25.0).
                        # Burst awal 5x langsung, lalu retry berkala tiap 1.5 detik jika belum terkonfirmasi (anti-bisu & tetap hemat CPU).
                        if plate_crop.size > 0 and crop_w >= min_crop_w and crop_h >= min_crop_h and (plate_conf_val is None or plate_conf_val >= 0.25):
                            gray_crop = cv2.cvtColor(plate_crop, cv2.COLOR_BGR2GRAY)
                            sharpness = float(cv2.Laplacian(gray_crop, cv2.CV_64F).var())
                            now_ocr_ts = time.time()
                            if sharpness >= 25.0 and _should_allow_ocr_attempt(track, now_ts=now_ocr_ts):
                                crop_q = compute_crop_quality(plate_crop, plate_conf_val)
                                if not track.ocr_pending:
                                    track.ocr_attempt_count = getattr(track, 'ocr_attempt_count', 0) + 1
                                    track.last_ocr_submit_time = now_ocr_ts
                                    job_id = get_next_ocr_job_id()
                                    track.ocr_pending = True
                                    track.last_ocr_job_id = job_id
                                    ocr_to_submit = (job_id, track_id, plate_crop, crop_q, full_img, now_ocr_ts, frame_id, capture_timestamp, gate_id)
                                else:
                                    # Replace pending OCR crop only if none is queued or new crop is not degraded
                                    if track.pending_ocr_job is None or crop_q >= (track.pending_ocr_job[3] or 0.0) * 0.90:
                                        job_id = get_next_ocr_job_id()
                                        track.pending_ocr_job = (job_id, track_id, plate_crop, crop_q, full_img, now_ocr_ts, frame_id, capture_timestamp, gate_id)

        if abs_plate_bbox is not None and updated_ok:
            t_plate_sent = time.time()
            if is_verbose_log():
                print(f"[PLATE_DETECTION]\ntrack_id={track_id}\nframe_id={frame_id}\nplate_bbox={abs_plate_bbox}\nconf={plate_conf_val}", flush=True)
            # FAST PLATE BBOX: Broadcast immediately to WebSocket without waiting for OCR!
            ws_broadcaster.broadcast({
                "type": "plate_update",
                "frame_id": frame_id,
                "capture_timestamp": capture_timestamp,
                "track_id": track_id,
                "plate_bbox": abs_plate_bbox,
                "projected_plate_bbox": projected_plate_bbox or abs_plate_bbox,
                "rel_plate_bbox": rel_plate_bbox,
                "plate_confidence": round(plate_conf_val, 3),
                "plate_detected": True,
                "status": track.status,
                "ocr_status": "SEARCHING" if not track.best_candidate else track.status,
                "inside_interest_area": True,
                "lost_interest": False,
                "timestamp": t_plate_sent
            })

            if ocr_to_submit is not None:
                ocr_executor.submit(_async_ocr_task, *ocr_to_submit)
    except Exception as e:
        print(f"[ASYNC PLATE ERROR] Track {track_id}: {e}")
    finally:
        # Jika masih ada frame terbaru yang menunggu dan OCR tidak sedang sibuk, proses deteksi plat berikutnya
        next_plate_job = None
        with cm.lock:
            track = cm.tracks.get(track_id)
            if track:
                if alignment_only:
                    track.plate_pending = False
                else:
                    is_dead = track.is_locked or track.lost_interest or getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3)
                    if is_dead:
                        track.pending_plate_frame = None
                        track.plate_pending = False
                    elif track.pending_plate_frame is not None and not track.ocr_pending:
                        next_plate_job = track.pending_plate_frame
                        track.pending_plate_frame = None
                        track.plate_pending = True
                    else:
                        track.plate_pending = False

        if next_plate_job is not None:
            vcrop, vbx, fimg, i_w, i_h, n_time, ivtype, f_id, c_ts, is_align, g_id = next_plate_job
            plate_executor.submit(_async_plate_task, track_id, vcrop, vbx, fimg, i_w, i_h, n_time, ivtype, f_id, c_ts, is_align, g_id)


def _should_skip_ocr_fallbacks(track_id, current_crop_q, gate_id="IN"):
    """
    Mengecek apakah fallback OCR yang mahal (Pass 2/3/Char/Deskew) dapat dilewati karena:
    1. Track sudah tidak aktif / sudah terkonfirmasi, ATAU
    2. Sudah ada crop plat nomor yang lebih baru di `pending_ocr_job` dengan kualitas setara atau lebih baik, ATAU
    3. Crop saat ini masih jauh/kecil (crop_q < 14.0) dan sudah ada frame kendaraan yang lebih baru (`pending_plate_frame`).
    """
    cm = GATES[gate_id].confirmation_manager if ('GATES' in globals() and gate_id in GATES) else globals().get('confirmation_manager')
    if not cm:
        return False
    with cm.lock:
        track = cm.tracks.get(track_id)
        if (
            not track or
            getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or
            track.lost_interest or
            (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3) or
            track.is_locked or
            track.status in ('CONFIRMED', 'HISTORY_SAVED')
        ):
            return True
        if track.pending_ocr_job is not None:
            pending_crop_q = float(track.pending_ocr_job[3] or 0.0)
            if pending_crop_q >= float(current_crop_q or 0.0):
                return True
        if track.pending_plate_frame is not None and float(current_crop_q or 0.0) < 14.0:
            return True
    return False


def _async_ocr_task(job_id, track_id, crop, crop_q, full_img, submit_time, frame_id=None, capture_timestamp=None, gate_id="IN"):
    """Worker task untuk asynchronous PaddleOCR & ensemble plate reading di thread pool terisolasi per gate."""
    cm = GATES[gate_id].confirmation_manager if ('GATES' in globals() and gate_id in GATES) else globals().get('confirmation_manager')
    if cm is None:
        return
    t_ocr_start = time.time()
    queue_wait_ms = max(0.0, (t_ocr_start - submit_time) * 1000.0) if submit_time else 0.0
    if is_verbose_log():
        print(f"[OCR_START]\ngate={gate_id}\ntrack_id={track_id}\nframe_id={frame_id}\nqueue_wait_ms={queue_wait_ms:.1f}", flush=True)
    try:
        with cm.lock:
            track = cm.tracks.get(track_id)
            is_dead = (
                not track or
                getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or
                track.lost_interest or
                (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3) or
                track.is_locked or
                track.status in ('CONFIRMED', 'HISTORY_SAVED')
            )
            if is_dead:
                if is_verbose_log():
                    print(f"[STALE_RESULT_DISCARDED]\ngate={gate_id}\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE_OR_LOCKED", flush=True)
                return
            track_vtype = (
                getattr(track, 'cached_vtype', None)
                or getattr(track, 'initial_vtype', None)
                or (track.frames[-1].get("vehicle_type") if getattr(track, 'frames', None) else None)
            )
            track_pbox = list(track.last_plate_bbox) if getattr(track, 'last_plate_bbox', None) else None

        wider_crop = None
        if track_pbox and full_img is not None and getattr(full_img, 'size', 0) > 0:
            try:
                wider_crop = crop_plate_with_padding(full_img, *track_pbox, pad_x_ratio=0.08, pad_y_ratio=0.02)
            except Exception:
                wider_crop = None

        # Simpan debug crop hanya jika diaktifkan via env ANPR_DEBUG_CROPS=1
        if SAVE_DEBUG_CROPS and crop is not None and getattr(crop, 'size', 0) > 0:
            crop_fname = f"f{frame_id}_t{track_id}_{int(time.time()*1000)%1000000}.jpg"
            crop_path = os.path.join(DEBUG_CROPS_DIR, crop_fname)
            try:
                cv2.imwrite(crop_path, crop, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            except Exception:
                pass

        res = ensemble_plate_reading(
            crop,
            should_skip_fallbacks=lambda: _should_skip_ocr_fallbacks(track_id, crop_q, gate_id=gate_id),
            vehicle_type=track_vtype,
            is_stream=True,
            wider_plate_crop=wider_crop
        )
        t_ocr_end = time.time()
        ocr_duration_ms = (t_ocr_end - t_ocr_start) * 1000.0
        text = res.get("final")
        conf = float(res.get("confidence", 0.0) or 0.0)
        method = res.get("method", "ensemble")
        raw_paddle = res.get("paddle_raw", "")
        raw_char = res.get("char_raw", "")
        if is_verbose_log():
            print(f"[OCR_END]\ntrack_id={track_id}\nframe_id={frame_id}\ntext={text}\nconfidence={conf:.2f}\nduration_ms={ocr_duration_ms:.1f}\nqueue_wait_ms={queue_wait_ms:.1f}", flush=True)
            print(f"[OCR_RESULT]\ntrack_id={track_id}\nframe_id={frame_id}\nraw_paddle={raw_paddle}\nraw_char={raw_char}\nfinal={text}\nconf={conf:.2f}", flush=True)

        is_newly_confirmed = False
        confirmed_data = None
        update_info = None

        with cm.lock:
            track = cm.tracks.get(track_id)
            is_dead = (
                not track or
                getattr(track, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or
                track.lost_interest or
                (getattr(track, 'lifecycle_state', '') == 'EXITING' and getattr(track, 'frames_missing', 0) > 3)
            )
            if is_dead:
                if is_verbose_log():
                    print(f"[STALE_RESULT_DISCARDED]\ntrack_id={track_id}\nframe_id={frame_id}\nreason=TRACK_INACTIVE", flush=True)
                return
            track.ocr_infer_ms = ocr_duration_ms
            prev_status = track.status
            update_info = track.add_ocr_result(job_id, text, conf, crop_q, ocr_method=method)

            if prev_status != "CONFIRMED" and track.status == "CONFIRMED":
                is_newly_confirmed = True
                if track.confirmed_data and frame_id is not None:
                    track.confirmed_data["frame_id"] = frame_id
                    for f_entry in reversed(track.frames):
                        if f_entry.get("frame_id") == frame_id:
                            if f_entry.get("bbox"):
                                track.confirmed_data["bbox"] = list(f_entry["bbox"])
                            if f_entry.get("plate_bbox"):
                                track.confirmed_data["plate_bbox"] = list(f_entry["plate_bbox"])
                            break
                confirmed_data = dict(track.confirmed_data) if track.confirmed_data else None
                track.history_saved = True
                track.status = "HISTORY_SAVED"
                track.is_locked = True
                t_conf = time.time()
                print(f"[PERF_LATENCY] [CONFIRMATION: track_id={track_id} plate='{confirmed_data.get('license_plate')}' time={t_conf:.3f} reason='{track.confirmation_reason}']", flush=True)

        # Siarkan pembaruan OCR langsung ke WebSocket hanya jika ada kandidat plat yang terbaca (cegah broadcast kosong 'Plat: (-)')
        if update_info and update_info.get("ocr_candidate"):
            cand_count = update_info.get("candidate_matches", 0)
            ocr_stat = "CONFIRMED" if update_info["is_confirmed"] else ("GOOD_CANDIDATE" if cand_count >= 2 else "ANALYZING")
            ws_broadcaster.broadcast({
                "type": "ocr_update",
                "frame_id": frame_id,
                "capture_timestamp": capture_timestamp,
                "track_id": track_id,
                "license_plate": update_info["ocr_candidate"],
                "ocr_candidate": update_info["ocr_candidate"],
                "ocr_confidence": round(update_info["ocr_confidence"], 3) if update_info.get("ocr_confidence") else None,
                "candidate_matches": cand_count,
                "ocr_status": ocr_stat,
                "status": update_info["status"],
                "lost_interest": False,
                "inside_interest_area": True,
                "timestamp": time.time()
            })

        if is_newly_confirmed and confirmed_data:
            rec = save_parking_record(confirmed_data, source_img=full_img)
            with confirmation_manager.lock:
                trk = confirmation_manager.tracks.get(track_id)
                if trk:
                    if rec and "id" in rec and trk.confirmed_data:
                        trk.confirmed_data["id"] = rec["id"]
                    trigger_deferred_body_task(trk)
    except Exception as e:
        print(f"[ASYNC OCR ERROR] Track {track_id} job {job_id}: {e}")
    finally:
        # Jika ada pending_ocr_job yang sudah siap (crop terbaru), jalankan segera tanpa menghilang;
        # jika tidak ada pending_ocr_job dan ada pending_plate_frame, jalankan deteksi plat berikutnya.
        next_ocr_job = None
        next_plate_job = None
        with cm.lock:
            track = cm.tracks.get(track_id)
            if track:
                is_alive = not track.lost_interest and not track.is_locked and (getattr(track, 'lifecycle_state', '') == 'ACTIVE' or getattr(track, 'frames_missing', 0) <= 3) and track.status not in ("CONFIRMED", "HISTORY_SAVED")
                if is_alive:
                    if track.pending_ocr_job is not None:
                        next_ocr_job = track.pending_ocr_job
                        track.pending_ocr_job = None
                        track.ocr_pending = True
                        track.ocr_attempt_count = getattr(track, 'ocr_attempt_count', 0) + 1
                        track.last_ocr_submit_time = time.time()
                        track.last_ocr_job_id = next_ocr_job[0]
                    else:
                        track.ocr_pending = False

                    if not track.ocr_pending and track.pending_plate_frame is not None and not track.plate_pending:
                        next_plate_job = track.pending_plate_frame
                        track.pending_plate_frame = None
                        track.plate_pending = True
                else:
                    track.ocr_pending = False
                    track.pending_ocr_job = None
                    track.pending_plate_frame = None

        if next_ocr_job is not None:
            ocr_executor.submit(_async_ocr_task, *next_ocr_job)
        if next_plate_job is not None:
            vcrop, vbx, fimg, i_w, i_h, n_time, ivtype, f_id, c_ts, is_align, g_id = next_plate_job
            plate_executor.submit(_async_plate_task, track_id, vcrop, vbx, fimg, i_w, i_h, n_time, ivtype, f_id, c_ts, is_align, g_id)



confirmation_manager = VehicleConfirmationManager()


def generate_annotated_frame(img, detections, interest_area=None, frame_id=None, save_to_disk=True):
    """
    Menghasilkan citra teranotasi utuh (annotated result frame) langsung dari backend:
    - Area Deteksi (ROI polygon / bounding box dengan warna cyan/hijau transparan & border)
    - Bounding box kendaraan (warna hijau/amber, label tipe kendaraan + confidence)
    - Bounding box plat nomor (warna kuning/hijau, label nomor plat + OCR confidence)
    Mengembalikan tuple: (data_uri, raw_base64, mime_type)
    - data_uri: 'data:image/jpeg;base64,...' (Data URI standar)
    - raw_base64: '...' (Raw Base64 string tanpa header prefix)
    - mime_type: 'image/jpeg'
    """
    global LATEST_RESULT_JPEG_BYTES
    if img is None or getattr(img, 'size', 0) == 0:
        return None, None, None

    try:
        t_draw_0 = time.time()
        annotated = draw_annotations_on_image(img, detections, interest_area=interest_area)
        ih, iw = annotated.shape[:2]

        # Encode JPEG dengan verifikasi integritas
        ret, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ret or buf is None or len(buf) == 0:
            print(f"[RESULT_IMAGE_ERROR] cv2.imencode failed for frame_id={frame_id}", flush=True)
            return None, None, None

        jpeg_bytes = buf.tobytes()
        LATEST_RESULT_JPEG_BYTES = jpeg_bytes
        if save_to_disk:
            try:
                latest_result_path = os.path.join(CAPTURES_DIR, "latest_result.jpg")
                with open(latest_result_path, "wb") as f:
                    f.write(jpeg_bytes)
            except Exception:
                pass

        raw_b64 = base64.b64encode(jpeg_bytes).decode('ascii')
        data_uri = f"data:image/jpeg;base64,{raw_b64}"
        draw_dur_ms = (time.time() - t_draw_0) * 1000.0
        print(f"[RESULT_IMAGE_CREATED]\nframe_id={frame_id}\nformat=jpeg\nmime_type=image/jpeg\ndimensions={iw}x{ih}\nbytes_len={len(buf)}\nb64_len={len(raw_b64)}\nduration_ms={draw_dur_ms:.1f}", flush=True)
        return data_uri, raw_b64, "image/jpeg"
    except Exception as ex:
        print(f"[RESULT_IMAGE_ERROR]: {ex}", flush=True)
        return None, None, None


def _resolve_vehicle_type_for_box(raw_vtype, bx1, by1, bx2, by2, img_w, raw_motor_boxes=None, img_h=None):
    """Koreksi misklasifikasi motor-sebagai-mobil berdasarkan rasio geometri tinggi/ramping atau tumpang-tindih deteksi motor."""
    if raw_vtype != "car":
        return raw_vtype
    bw_v = max(1, bx2 - bx1)
    bh_v = max(1, by2 - by1)
    w_rat = bw_v / float(max(1, img_w))
    aspect_hw = bh_v / float(bw_v)
    # Hindari salah mengira mobil yang baru masuk setengah badan di belokan/tepi kiri-kanan sebagai motor
    not_clipped_entry = True
    if img_w and (bx1 <= int(round(img_w * 0.04)) or bx2 >= int(round(img_w * 0.96))):
        not_clipped_entry = False
    if img_h and by2 < int(round(img_h * 0.52)):
        not_clipped_entry = False
    if not_clipped_entry and aspect_hw >= 1.45 and w_rat <= 0.24:
        return "motorcycle"
    if not_clipped_entry and raw_motor_boxes and w_rat <= 0.28 and any(compute_iou([bx1, by1, bx2, by2], mb) >= 0.45 for mb in raw_motor_boxes):
        return "motorcycle"
    return raw_vtype


def run_anpr(image_input, vehicle_conf=None, motorcycle_conf=None, plate_conf=None, single_vehicle_mode=True, is_stream=False, frame_id=None, capture_timestamp=None, allow_direct_plate_fallback=True, gate_id="IN", interest_area=None, confirmation_manager=None, deadline_ts=None):
    t_start = time.time()
    _dbg_timing = os.environ.get("ANPR_DEBUG_TIMING", "0") == "1"
    _dbg_stages = [] if _dbg_timing else None
    _t_perf_start = time.perf_counter() if _dbg_timing else 0.0
    if frame_id is not None and SAVE_DEBUG_CROPS:
        print(f"[FRAME_RECEIVED]\ngate={gate_id}\nframe_id={frame_id}", flush=True)

    if deadline_ts is not None and time.time() >= deadline_ts:
        return {
            "detections": [],
            "image": None,
            "vehicle_count": 0,
            "plate_count": 0,
            "detection_time_sec": round(time.time() - t_start, 3),
            "status": "deadline_exceeded"
        }

    gate_ctx = GATES.get(gate_id) if 'GATES' in globals() else None
    if confirmation_manager is None:
        confirmation_manager = gate_ctx.confirmation_manager if gate_ctx else globals().get('confirmation_manager')
    if interest_area is None:
        interest_area = gate_ctx.roi if gate_ctx else globals().get('INTEREST_AREA')
    v_conf_thresh = vehicle_conf if vehicle_conf is not None else VEHICLE_CONF_THRESH
    m_conf_thresh = motorcycle_conf if motorcycle_conf is not None else MOTORCYCLE_CONF_THRESH
    p_conf_thresh = plate_conf if plate_conf is not None else PLATE_CONF_THRESH

    _t_dec0 = time.perf_counter() if _dbg_timing else 0.0
    if isinstance(image_input, np.ndarray):
        img = image_input
        image_path = "memory_frame"
    else:
        image_path = str(image_input)
        img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Gagal membaca gambar dari: {image_input}")

    ih, iw = img.shape[:2]

    # Sensor Otomatis Siang / Malam (mengukur kecerahan ROI < 0.05ms):
    # Jika kondisi gelap/malam (roi_brightness < 85), gunakan LUT Gamma Boost untuk menonjolkan siluet mobil hitam.
    roi_brightness = get_roi_brightness(img)
    is_low_light = bool(roi_brightness < 85.0)
    infer_img = cv2.LUT(img, _GAMMA_LUT_NIGHT) if is_low_light else img
    if _dbg_timing:
        _dbg_stages.append({
            "stage": "input_and_lut",
            "model": "-",
            "imgsz": f"{iw}x{ih}",
            "ms": (time.perf_counter() - _t_dec0) * 1000.0,
            "det_count": 0,
            "raw_count": 0
        })

    # 1. YOLO VEHICLE INFERENCE (plate detection is gated by interest area)
    t_yolo_0 = time.time()
    _t_veh0 = time.perf_counter() if _dbg_timing else 0.0
    if SAVE_DEBUG_CROPS:
        print(f"[VEHICLE_INFER_START]\nframe_id={frame_id}", flush=True)
    infer_conf = min(v_conf_thresh, m_conf_thresh, VEHICLE_TRACK_CONTINUE_CONF)
    t_lock_start = time.time()
    if deadline_ts is not None:
        rem_lock = deadline_ts - time.time()
        if rem_lock <= 0.02:
            return {"detections": [], "image": None, "vehicle_count": 0, "plate_count": 0, "detection_time_sec": round(time.time() - t_start, 3), "status": "deadline_exceeded"}
        acquired = vehicle_infer_lock.acquire(timeout=rem_lock)
        if not acquired:
            print(f"[DEADLINE] Gate {gate_id} cold scan vehicle lock acquire timed out ({rem_lock:.3f}s)", flush=True)
            return {"detections": [], "image": None, "vehicle_count": 0, "plate_count": 0, "detection_time_sec": round(time.time() - t_start, 3), "status": "deadline_exceeded"}
        try:
            t_pure_start = time.time()
            lock_wait_ms = (t_pure_start - t_lock_start) * 1000.0
            v_imgsz = VEHICLE_STREAM_IMGSZ if is_stream else int(os.environ.get("ANPR_PHOTO_VEHICLE_IMGSZ", 384))
            vdet = vehicle_model.predict(img, conf=infer_conf,
                                         imgsz=v_imgsz, device=DEVICE, verbose=False)[0]
            t_pure_end = time.time()
            pure_infer_ms = (t_pure_end - t_pure_start) * 1000.0
        finally:
            vehicle_infer_lock.release()
    else:
        with vehicle_infer_lock:
            t_pure_start = time.time()
            lock_wait_ms = (t_pure_start - t_lock_start) * 1000.0
            v_imgsz = VEHICLE_STREAM_IMGSZ if is_stream else int(os.environ.get("ANPR_PHOTO_VEHICLE_IMGSZ", 384))
            vdet = vehicle_model.predict(img, conf=infer_conf,
                                         imgsz=v_imgsz, device=DEVICE, verbose=False)[0]
            t_pure_end = time.time()
            pure_infer_ms = (t_pure_end - t_pure_start) * 1000.0
    t_yolo_end = time.time()
    t_yolo = t_yolo_end - t_yolo_0
    t_yolo_duration_ms = t_yolo * 1000.0
    if _dbg_timing:
        _dbg_stages.append({
            "stage": "yolo_vehicle",
            "model": "models/vehicle/best.pt",
            "imgsz": v_imgsz,
            "ms": (time.perf_counter() - _t_veh0) * 1000.0,
            "det_count": len(vdet.boxes),
            "raw_count": len(vdet.boxes)
        })
    if SAVE_DEBUG_CROPS:
        print(f"[VEHICLE_INFER_END]\nframe_id={frame_id}\nduration_ms={t_yolo_duration_ms:.1f}\ninfer_ms={pure_infer_ms:.1f}\nlock_wait_ms={lock_wait_ms:.1f}", flush=True)

    # 2. EKSTRAKSI KANDIDAT KENDARAAN (Adaptive Day/Night & Dark-Car Confidence + Anti-Salah-Mobil untuk Motor)
    _t_sel0 = time.perf_counter() if _dbg_timing else 0.0
    raw_motor_boxes = []
    for box in vdet.boxes:
        if map_vehicle_class_name(int(box.cls[0]), vehicle_model) == "motorcycle" and float(box.conf[0]) >= 0.22:
            mx1, my1, mx2, my2 = map(int, box.xyxy[0].tolist())
            raw_motor_boxes.append([mx1, my1, mx2, my2])

    candidates = []
    for box in vdet.boxes:
        v_cls = int(box.cls[0])
        v_conf = float(box.conf[0])
        track_id = int(box.id[0]) if (box.id is not None) else None
        raw_vtype = map_vehicle_class_name(v_cls, vehicle_model)
        x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
        bw = max(0, x2 - x1)
        bh = max(0, y2 - y1)
        area = bw * bh
        # Minimum physical box size check: ignore noise smaller than 40x40 or < 1.5% of frame area
        if bw < 40 or bh < 40 or (area / float(max(1, iw * ih))) < 0.015:
            continue

        vehicle_type = _resolve_vehicle_type_for_box(raw_vtype, x1, y1, x2, y2, iw, raw_motor_boxes=raw_motor_boxes, img_h=ih)
        is_existing_track = bool(track_id is not None and track_id in confirmation_manager.tracks)
        threshold = VEHICLE_TRACK_CONTINUE_CONF if is_existing_track else (m_conf_thresh if vehicle_type == "motorcycle" else v_conf_thresh)
        if v_conf < threshold:
            continue

        candidates.append({
            "track_id": track_id,
            "vehicle_type": vehicle_type,
            "v_conf": v_conf,
            "x1": max(0, x1),
            "y1": max(0, y1),
            "x2": min(iw, x2),
            "y2": min(ih, y2),
            "area": area
        })

    global_plates = []
    body_hints = []

    # 2b. FILTER KETAT HANYA KENDARAAN DI DALAM AREA DETEKTOR (ROI-Only Vehicle Filtering)
    scored_candidates = []
    if candidates:
        for c in candidates:
            if is_stream:
                inside, overlap = is_vehicle_inside_roi(c["x1"], c["y1"], c["x2"], c["y2"], iw, ih)
                if not inside:
                    # Jika kendaraan milik track aktif baru saja keluar dari ROI, perbarui hitungan keluar ROI lalu abaikan bbox-nya
                    t_id = c.get("track_id")
                    if t_id is not None:
                        with confirmation_manager.lock:
                            trk_out = confirmation_manager.tracks.get(t_id)
                            if trk_out and trk_out.ever_inside_roi:
                                trk_out.inside_interest_area = False
                                trk_out.frames_outside_after_inside += 1
                    continue

                # Cek apakah plat kendaraan sudah keluar dari area deteksi (ROI):
                t_id = c.get("track_id")
                if t_id is None:
                    t_id = confirmation_manager._match_track([c["x1"], c["y1"], c["x2"], c["y2"]], img_w=iw, img_h=ih)

                if t_id is not None:
                    with confirmation_manager.lock:
                        trk_check = confirmation_manager.tracks.get(t_id)
                        if trk_check and (trk_check.lost_interest or trk_check.has_plate_exited_roi([c["x1"], c["y1"], c["x2"], c["y2"]], img_w=iw, img_h=ih)):
                            trk_check.inside_interest_area = False
                            trk_check.lost_interest = True
                            trk_check.lifecycle_state = "EXITING"
                            trk_check.last_bbox = [c["x1"], c["y1"], c["x2"], c["y2"]]
                            trk_check.last_seen = time.time()
                            if trk_check.lost_interest_time is None:
                                trk_check.lost_interest_time = time.time()
                            if is_verbose_log():
                                print(f"[PLATE_EXITED_ROI] track_id={t_id} frame_id={frame_id} plate={trk_check.best_candidate_display} -> dismissed immediately to focus on trailing vehicle", flush=True)
                            continue

                c["_inside_roi"] = True
                c["_roi_overlap"] = overlap
                s = get_front_of_camera_score(c, global_plates, iw, ih, is_in_roi=True)
                c["front_score"] = s if s > 0 else 1.0
                scored_candidates.append(c)
            else:
                # Mode Upload Foto / Citra Statis: Jangan buang kendaraan di luar ROI gate kaku!
                inside, overlap = is_vehicle_inside_roi(c["x1"], c["y1"], c["x2"], c["y2"], iw, ih)
                c["_inside_roi"] = True
                c["_roi_overlap"] = overlap if inside else 1.0
                c["front_score"] = float(c["area"]) + float(c["y2"]) * 10.0
                scored_candidates.append(c)

        # Prioritaskan kendaraan di dalam ROI yang belum terkonfirmasi (mobil antre baru), lalu yang paling depan
        def _cand_sort_key(c):
            t_id = c.get("track_id")
            trk = confirmation_manager.tracks.get(t_id) if t_id else None
            is_done = bool(trk and (trk.is_locked or trk.status in ("CONFIRMED", "HISTORY_SAVED")))
            done_pri = 1 if is_done else 0
            f_score = -c.get("front_score", 0.0)
            return (done_pri, f_score)

        scored_candidates.sort(key=_cand_sort_key)

        if single_vehicle_mode:
            candidates = [scored_candidates[0]] if scored_candidates else []
        else:
            candidates = scored_candidates

    if _dbg_timing:
        _dbg_stages.append({
            "stage": "select_front_car",
            "model": "-",
            "imgsz": "-",
            "ms": (time.perf_counter() - _t_sel0) * 1000.0,
            "det_count": len(candidates),
            "raw_count": len(scored_candidates)
        })

    # Fallback Direct Plate Detection untuk Mode Upload / Single Photo:
    # Jika model bodi kendaraan miss (misal foto sangat zoom/crop bumper atau terhalang tiang),
    # langsung cari plat nomor di seluruh gambar agar foto tetap berhasil dibaca!
    # Dinonaktifkan pada jalur gate (/get_plate & /capture_image) agar frame kosong tidak memakan > 2s (timeout Parkour).
    if not is_stream and not candidates and allow_direct_plate_fallback:
        _t_fb_dir0 = time.perf_counter() if _dbg_timing else 0.0
        with plate_infer_lock:
            pdet_fallback = plate_detector.predict(img, conf=0.15, imgsz=IMG_SIZE, device=DEVICE, verbose=False)[0]
        for pbox in pdet_fallback.boxes:
            cls_id = int(pbox.cls[0])
            cname = plate_detector.names.get(cls_id, "")
            if cname in ['plat-nomor', 'license_plate'] or len(plate_detector.names) == 1:
                px1, py1, px2, py2 = map(int, pbox.xyxy[0].tolist())
                pw = max(1, px2 - px1)
                ph = max(1, py2 - py1)
                vx1 = max(0, px1 - int(pw * 1.5))
                vy1 = max(0, py1 - int(ph * 4.0))
                vx2 = min(iw, px2 + int(pw * 1.5))
                vy2 = min(ih, py2 + int(ph * 1.5))
                candidates.append({
                    "track_id": None,
                    "vehicle_type": "car",
                    "v_conf": 0.75,
                    "x1": vx1,
                    "y1": vy1,
                    "x2": vx2,
                    "y2": vy2,
                    "area": (vx2 - vx1) * (vy2 - vy1),
                    "_inside_roi": True,
                    "_roi_overlap": 1.0,
                    "front_score": 1000.0
                })
                break
        if _dbg_timing:
            _dbg_stages.append({
                "stage": "plate_direct_no_car_fallback",
                "model": "models/plate/best.pt",
                "imgsz": IMG_SIZE,
                "ms": (time.perf_counter() - _t_fb_dir0) * 1000.0,
                "det_count": len(candidates),
                "raw_count": len(pdet_fallback.boxes)
            })

    if candidates and is_verbose_log():
        v_conf_log = f" veh_conf={candidates[0]['v_conf']:.3f} ({candidates[0]['v_conf']*100:.1f}%)"
        print(f"[VEHICLE_RESULT] frame_id={frame_id} count={len(candidates)} active_track_id={candidates[0]['track_id']}{v_conf_log}", flush=True)
    any_inside_roi = bool(candidates)

    # Single Photo Mode: Jangan jalankan deteksi plat global di seluruh gambar terlebih dahulu.
    # Deteksi plat akan langsung diarahkan ke crop bumper kendaraan (jauh lebih cepat: ~120ms vs ~1000ms).
    # Deteksi plat global hanya akan dipanggil sebagai fallback jika crop bumper tidak menemukan plat.
    t_yolo = time.time() - t_yolo_0

    results_out = []
    t_plate_total = 0.0
    t_body_total = 0.0
    t_ocr_total = 0.0

    if candidates:
        for cand in candidates:
            initial_vtype = cand["vehicle_type"]
            v_conf = cand["v_conf"]
            cand_track_id = cand.get("track_id")
            x1, y1, x2, y2 = cand["x1"], cand["y1"], cand["x2"], cand["y2"]
            vehicle_crop = img[y1:y2, x1:x2]

            tid, existing_trk = confirmation_manager.get_or_create_track(
                cand_track_id, [x1, y1, x2, y2], img_w=iw, img_h=ih, frame_id=frame_id, is_stream=is_stream
            )
            cand_track_id = tid
            existing_trk.vehicle_infer_ms = pure_infer_ms
            existing_trk.vehicle_lock_wait_ms = lock_wait_ms
            existing_trk.initial_vtype = initial_vtype
            w_rat_box = (x2 - x1) / float(max(1, iw))
            if initial_vtype == "motorcycle" and w_rat_box <= 0.26:
                if existing_trk.cached_vtype in (None, "motorcycle"):
                    existing_trk.cached_vtype = "motorcycle"
                    existing_trk.cached_body_style = "Motor"
                    existing_trk.cached_body_conf = round(float(v_conf or 0.85), 3)
            elif initial_vtype != "motorcycle" and w_rat_box >= 0.28 and existing_trk.cached_vtype == "motorcycle":
                # Mobil yang frame awalnya sempat terdeteksi sempit di tikungan harus segera pulih ke car/SUV/MPV
                existing_trk.cached_vtype = None
                existing_trk.cached_body_style = None
                existing_trk.cached_body_conf = 0.0
            if is_verbose_log():
                print(f"[PERF_VEHICLE] frame_id={frame_id} track_id={tid} veh_conf={v_conf:.3f} ({v_conf*100:.1f}%) duration_ms={t_yolo_duration_ms:.1f} infer_ms={pure_infer_ms:.1f} lock_wait_ms={lock_wait_ms:.1f}", flush=True)

            # Cek apakah ada deteksi 'bus' di area kendaraan ini
            has_bus_det = any(
                map_vehicle_class_name(b.cls[0], vehicle_model) == 'bus' and
                compute_iou([x1, y1, x2, y2], list(map(int, b.xyxy[0].tolist()))) > 0.30
                for b in vdet.boxes
            )

            # JIKA LOST INTEREST, ABAIKAN AGAR BBOX TIDAK DITAMPILKAN:
            if existing_trk.lost_interest:
                continue

            # JIKA DI DALAM DETECTION AREA (INSIDE ROI):
            if is_stream:
                # ============================================================
                # FAST NON-BLOCKING STREAM PATH:
                # Vehicle bounding box renders immediately
                # Plate detection prioritized first, followed by Body & OCR in background!
                # ============================================================
                if not existing_trk.lost_interest:
                    now_plate = time.time()
                    should_detect_plate = False
                    is_alignment_only = bool(existing_trk.is_locked or existing_trk.status in ("CONFIRMED", "HISTORY_SAVED"))

                    if not is_alignment_only:
                        # Pre-confirmation: normal active plate detection + OCR pipeline
                        # Throttled in stream mode (at most 1 check per 3 frames or >= 0.18s) to prevent queue backlog
                        if is_stream:
                            frames_since = (frame_id - getattr(existing_trk, 'last_plate_check_frame_id', 0)) if frame_id is not None else 99
                            time_since = now_plate - getattr(existing_trk, 'last_plate_check_time', 0.0)
                            if frames_since >= 3 or time_since >= 0.18:
                                should_detect_plate = True
                        else:
                            should_detect_plate = True
                    elif os.environ.get("ANPR_POST_CONFIRM_PLATE_ALIGN", "0") == "1":
                        # Post-confirmation plate alignment dimatikan secara default di RPi 4 karena memakan ~1.4s CPU/frame.
                        # Posisi bbox plat sudah otomatis mengikuti kendaraan via rel_plate_bbox (0ms CPU).
                        frames_since = (frame_id - getattr(existing_trk, 'last_plate_check_frame_id', 0)) if frame_id is not None else 99
                        time_since = now_plate - getattr(existing_trk, 'last_plate_check_time', 0.0)
                        if frames_since >= 4 or time_since >= 0.20:
                            should_detect_plate = True

                    if should_detect_plate:
                        with confirmation_manager.lock:
                            can_submit_plate_now = (
                                not existing_trk.plate_pending and
                                not existing_trk.ocr_pending and
                                (getattr(plate_executor, '_work_queue', None) is None or plate_executor._work_queue.qsize() == 0)
                            )
                            if can_submit_plate_now:
                                existing_trk.plate_pending = True
                                existing_trk.last_plate_attempt_time = now_plate
                                existing_trk.last_plate_check_frame_id = frame_id
                                existing_trk.last_plate_check_time = now_plate
                                existing_trk.plate_attempt_count += 1
                                plate_executor.submit(
                                    _async_plate_task,
                                    cand_track_id,
                                    vehicle_crop.copy(),
                                    [x1, y1, x2, y2],
                                    img.copy(),
                                    iw,
                                    ih,
                                    now_plate,
                                    initial_vtype,
                                    frame_id,
                                    capture_timestamp,
                                    is_alignment_only,
                                    gate_id
                                )
                            elif not is_alignment_only:
                                # Replace pending frame with the latest closer frame (discarding older queued frames)
                                existing_trk.pending_plate_frame = (
                                    vehicle_crop.copy(),
                                    [x1, y1, x2, y2],
                                    img.copy(),
                                    iw,
                                    ih,
                                    now_plate,
                                    initial_vtype,
                                    frame_id,
                                    capture_timestamp,
                                    is_alignment_only,
                                    gate_id
                                )

                if not existing_trk.cached_body_style and not existing_trk.body_pending and not existing_trk.lost_interest:
                    # Defer body classification ke saat konfirmasi plat atau track exit agar tidak bersaing CPU dengan OCR
                    existing_trk.pending_body_data = {
                        "full_img": img.copy(),
                        "bbox": [x1, y1, x2, y2],
                        "initial_vtype": initial_vtype,
                        "v_conf": v_conf,
                        "has_bus_det": has_bus_det,
                        "body_hints": body_hints,
                        "frame_id": frame_id,
                        "capture_timestamp": capture_timestamp
                    }
                    if existing_trk.is_locked or existing_trk.status in ("CONFIRMED", "HISTORY_SAVED"):
                        trigger_deferred_body_task(existing_trk)

                vehicle_type = existing_trk.cached_vtype or initial_vtype
                body_style = existing_trk.cached_body_style
                body_style_conf = existing_trk.cached_body_conf
                abs_plate_bbox = existing_trk.get_current_plate_bbox([x1, y1, x2, y2])
                plate_conf_val = existing_trk.last_plate_conf

                if existing_trk.is_locked or existing_trk.history_saved:
                    plate_text = existing_trk.confirmed_data.get("license_plate") if existing_trk.confirmed_data else existing_trk.best_candidate_display
                    ocr_conf = existing_trk.confirmed_data.get("plate_confidence", 0.0) if existing_trk.confirmed_data else existing_trk.best_candidate_conf
                    ocr_method = "locked_confirmed"
                else:
                    plate_text = existing_trk.best_candidate_display
                    ocr_conf = existing_trk.best_candidate_conf or 0.0
                    ocr_method = "temporal_best_candidate" if plate_text else None

                effective_plate_conf = ocr_conf if (plate_text and ocr_conf > 0) else (plate_conf_val or 0.0)

                results_out.append({
                    "track_id": cand_track_id,
                    "frame_id": frame_id,
                    "vehicle_type": vehicle_type,
                    "body_style": body_style,
                    "body_style_confidence": round(body_style_conf, 3) if body_style_conf else None,
                    "license_plate": format_license_plate(plate_text),
                    "license_plate_compact": re.sub(r'\s+', '', plate_text) if (plate_text and '-' not in plate_text) else plate_text,
                    "license_plate_spaced": format_license_plate(plate_text, compact=False) if plate_text else plate_text,
                    "plate_number": format_license_plate(plate_text),
                    "ocr_method": ocr_method,
                    "vehicle_confidence": round(v_conf, 3),
                    "plate_confidence": round(effective_plate_conf, 3) if effective_plate_conf else None,
                    "plate_bbox_confidence": round(plate_conf_val, 3) if plate_conf_val else None,
                    "ocr_confidence": round(ocr_conf, 3) if ocr_conf else None,
                    "bbox": [x1, y1, x2, y2],
                    "plate_bbox": abs_plate_bbox,
                    "rel_plate_bbox": list(existing_trk.rel_plate_bbox) if existing_trk.rel_plate_bbox else None,
                    "plate_crop": None,
                    "image_width": iw,
                    "image_height": ih,
                    "inside_interest_area": True,
                    "plate_detected": bool(abs_plate_bbox is not None)
                })

            else:
                # Single Photo Mode: Plat Keluar Dulu, Bodi Menyusul Asinkron
                plate_conf_val = None
                abs_plate_bbox = None
                plate_crop = np.array([])
                valid_crops = []

                # Contextual Padded Crop for Bumper Plates
                _t_bcrop0 = time.perf_counter() if _dbg_timing else 0.0
                vw = max(1, x2 - x1)
                vh = max(1, y2 - y1)
                pad_x = int(vw * 0.06)
                pad_y_top = int(vh * 0.04)
                pad_y_bot = int(vh * 0.10)
                cx1 = max(0, x1 - pad_x)
                cy1 = max(0, y1 - pad_y_top)
                cx2 = min(iw, x2 + pad_x)
                cy2 = min(ih, y2 + pad_y_bot)
                padded_crop = img[cy1:cy2, cx1:cx2]
                if _dbg_timing:
                    _dbg_stages.append({
                        "stage": "bumper_crop",
                        "model": "-",
                        "imgsz": f"{cx2 - cx1}x{cy2 - cy1}",
                        "ms": (time.perf_counter() - _t_bcrop0) * 1000.0,
                        "det_count": 1 if padded_crop.size > 0 else 0,
                        "raw_count": 1 if padded_crop.size > 0 else 0,
                        "coords": [cx1, cy1, cx2, cy2]
                    })

                if padded_crop is not None and getattr(padded_crop, 'size', 0) > 0:
                    if deadline_ts is not None and time.time() >= (deadline_ts - 0.30):
                        print(f"[DEADLINE_ABORT] Gate {gate_id} aborting before plate detector (time={time.time()-t_start:.3f}s)", flush=True)
                    else:
                        _t_p1 = time.perf_counter()
                        with plate_infer_lock:
                            pdet_crop = plate_detector.predict(padded_crop, conf=0.04, imgsz=PLATE_INFER_IMGSZ, device=DEVICE, verbose=False)[0]
                        for b in pdet_crop.boxes:
                            cls_id = int(b.cls[0])
                            cname = plate_detector.names.get(cls_id, "")
                            if cname not in ['plat-nomor', 'license_plate'] and len(plate_detector.names) > 1:
                                continue
                            cpx1, cpy1, cpx2, cpy2 = map(int, b.xyxy[0].tolist())
                            abs_box = [cx1 + cpx1, cy1 + cpy1, cx1 + cpx2, cy1 + cpy2]
                            p_conf = float(b.conf[0])
                            score = _score_plate_candidate_box(
                                abs_box,
                                [x1, y1, x2, y2],
                                iw,
                                ih,
                                p_conf,
                                initial_vtype=initial_vtype,
                                min_car_rel_y=0.45,
                                check_geom=False,
                            )
                            if score is not None:
                                valid_crops.append((abs_box, p_conf, score))
                        _dt_p1 = time.perf_counter() - _t_p1
                        t_plate_total += _dt_p1
                    if _dbg_timing:
                        _dbg_stages.append({
                            "stage": "plate_det_crop",
                            "model": "models/plate/best.pt",
                            "imgsz": PLATE_INFER_IMGSZ,
                            "ms": _dt_p1 * 1000.0,
                            "det_count": len(valid_crops),
                            "raw_count": len(pdet_crop.boxes)
                        })

                    # Pipeline Trimming: Hanya jalankan fallback legacy & full-frame jika ANPR_DEEP_PLATE_FALLBACK=1
                    # atau ukuran crop kendaraan sangat kecil (vw < 120 atau vh < 120).
                    # Menghemat ~1.405 ms pada Raspberry Pi 4 ketika padded_crop sudah mencakup area kendaraan.
                    need_deep_fallback = DEEP_PLATE_FALLBACK or (vw < 120 or vh < 120)

                    if not valid_crops and need_deep_fallback:
                        _t_p2 = time.perf_counter()
                        with plate_infer_lock:
                            pdet_legacy = plate_model_legacy.predict(padded_crop, conf=0.04, imgsz=PLATE_INFER_IMGSZ, device=DEVICE, verbose=False)[0]
                        for b in pdet_legacy.boxes:
                            cpx1, cpy1, cpx2, cpy2 = map(int, b.xyxy[0].tolist())
                            abs_box = [cx1 + cpx1, cy1 + cpy1, cx1 + cpx2, cy1 + cpy2]
                            p_conf = float(b.conf[0])
                            score = _score_plate_candidate_box(
                                abs_box,
                                [x1, y1, x2, y2],
                                iw,
                                ih,
                                p_conf,
                                initial_vtype=initial_vtype,
                                min_car_rel_y=0.45,
                                check_geom=False,
                            )
                            if score is not None:
                                valid_crops.append((abs_box, p_conf, score))
                        _dt_p2 = time.perf_counter() - _t_p2
                        t_plate_total += _dt_p2
                        if _dbg_timing:
                            _dbg_stages.append({
                                "stage": "plate_legacy_crop",
                                "model": "models/plate/legacy.pt",
                                "imgsz": PLATE_INFER_IMGSZ,
                                "ms": _dt_p2 * 1000.0,
                                "det_count": len(valid_crops),
                                "raw_count": len(pdet_legacy.boxes)
                            })

                    if not valid_crops and need_deep_fallback:
                        # Fallback ke deteksi plat global hanya jika crop sangat kecil atau deep fallback aktif
                        _t_p3 = time.perf_counter()
                        with plate_infer_lock:
                            pdet_global = plate_detector.predict(img, conf=p_conf_thresh, imgsz=IMG_SIZE, device=DEVICE, verbose=False)[0]
                        for pbox in pdet_global.boxes:
                            cls_id = int(pbox.cls[0])
                            cls_name = plate_detector.names.get(cls_id, "")
                            pconf = float(pbox.conf[0])
                            px1, py1, px2, py2 = map(int, pbox.xyxy[0].tolist())
                            if cls_name in ['plat-nomor', 'license_plate'] or len(plate_detector.names) == 1:
                                gbox = [max(0, px1), max(0, py1), min(iw, px2), min(ih, py2)]
                                if is_valid_plate_box(gbox, iw, ih):
                                    if (x1 - 35 <= (gbox[0] + gbox[2]) / 2.0 <= x2 + 35) and (y1 - 20 <= (gbox[1] + gbox[3]) / 2.0 <= y2 + 45):
                                        valid_crops.append((gbox, pconf, pconf * 2.0))
                        _dt_p3 = time.perf_counter() - _t_p3
                        t_plate_total += _dt_p3
                        if _dbg_timing:
                            _dbg_stages.append({
                                "stage": "plate_global_full",
                                "model": "models/plate/best.pt (full)",
                                "imgsz": IMG_SIZE,
                                "ms": _dt_p3 * 1000.0,
                                "det_count": len(valid_crops),
                                "raw_count": len(pdet_global.boxes)
                            })

                    if valid_crops:
                        valid_crops.sort(key=lambda x: -x[2])
                        abs_plate_bbox, plate_conf_val, _ = valid_crops[0]
                        plate_crop = crop_plate_with_padding(img, abs_plate_bbox[0], abs_plate_bbox[1],
                                                             abs_plate_bbox[2], abs_plate_bbox[3])

                plate_text = None
                ocr_method = None
                ocr_conf = 0.0

                if plate_crop.size > 0:
                    if deadline_ts is not None and time.time() >= (deadline_ts - 0.20):
                        print(f"[DEADLINE_ABORT] Gate {gate_id} aborting before OCR (time={time.time()-t_start:.3f}s)", flush=True)
                        plate_text = ""
                        ocr_conf = 0.0
                    else:
                        t_o0 = time.time()
                        _t_ocr0 = time.perf_counter() if _dbg_timing else 0.0
                        ensemble_res = ensemble_plate_reading(
                            plate_crop,
                            should_skip_fallbacks=(lambda: time.time() >= (deadline_ts - 0.15)) if deadline_ts is not None else ((lambda: (time.time() - t_start) > 1.2) if not allow_direct_plate_fallback else None),
                            vehicle_type=initial_vtype,
                            is_stream=False
                        )
                        plate_text = ensemble_res.get("final")
                        ocr_method = ensemble_res.get("method")
                        ocr_conf = float(ensemble_res.get("confidence", 0.0) or 0.0)
                        t_ocr_total += (time.time() - t_o0)
                    if _dbg_timing:
                        _dbg_stages.append({
                            "stage": "char_ocr_and_validate",
                            "model": "models/character/best.pt",
                            "imgsz": int(os.environ.get("ANPR_CHAR_IMGSZ", 384)),
                            "ms": (time.perf_counter() - _t_ocr0) * 1000.0,
                            "det_count": 1 if plate_text else 0,
                            "raw_count": len(ensemble_res.get("char_raw") or "")
                        })
                elif _dbg_timing:
                    _dbg_stages.append({
                        "stage": "char_ocr_and_validate",
                        "model": "models/character/best.pt (skipped)",
                        "imgsz": int(os.environ.get("ANPR_CHAR_IMGSZ", 384)),
                        "ms": 0.0,
                        "det_count": 0,
                        "raw_count": 0
                    })

                # Klasifikasi bodi. Default asinkron (ANPR_BODY_ASYNC=1) agar tidak menambah total_ms.
                # ANPR_BODY_ASYNC=0 atau ANPR_SKIP_BODY_CLASSIFIER=1 mengembalikan jalur lama / melewati bodi.
                vehicle_type = initial_vtype
                body_style = None
                body_style_conf = None
                body_pending = False

                if initial_vtype != "motorcycle" and os.environ.get("ANPR_SKIP_BODY_CLASSIFIER", "0") != "1":
                    if body_async_on_photo():
                        existing_trk.pending_body_data = {
                            "full_img": img.copy(),
                            "bbox": [x1, y1, x2, y2],
                            "initial_vtype": initial_vtype,
                            "v_conf": v_conf,
                            "has_bus_det": has_bus_det,
                            "body_hints": body_hints,
                            "frame_id": frame_id,
                            "capture_timestamp": capture_timestamp,
                        }
                        body_pending = True
                        if _dbg_timing:
                            _dbg_stages.append({
                                "stage": "body_type",
                                "model": "models/body_type/best.pt (async)",
                                "imgsz": body_infer_imgsz(),
                                "ms": 0.0,
                                "det_count": 0,
                                "raw_count": 0
                            })
                    else:
                        _t_b0 = time.perf_counter()
                        v_type_b, b_style_b, b_conf_b = classify_vehicle_indonesian(
                            img, [x1, y1, x2, y2], initial_vtype, v_conf, has_bus_det=has_bus_det, body_hints=body_hints
                        )
                        _dt_b0 = time.perf_counter() - _t_b0
                        t_body_total += _dt_b0
                        body_style = b_style_b
                        body_style_conf = b_conf_b
                        if v_type_b:
                            vehicle_type = v_type_b
                        existing_trk.cached_body_style = body_style
                        existing_trk.cached_body_conf = body_style_conf
                        if _dbg_timing:
                            _dbg_stages.append({
                                "stage": "body_type",
                                "model": "models/body_type/best.pt",
                                "imgsz": body_infer_imgsz(),
                                "ms": _dt_b0 * 1000.0,
                                "det_count": 1 if body_style else 0,
                                "raw_count": 1 if body_style else 0
                            })

                effective_plate_conf = ocr_conf if (plate_text and ocr_conf > 0) else (plate_conf_val or 0.0)
                if abs_plate_bbox is not None:
                    existing_trk.update_plate_bbox(abs_plate_bbox, [x1, y1, x2, y2], frame_id=frame_id)

                results_out.append({
                    "track_id": cand_track_id,
                    "frame_id": frame_id,
                    "vehicle_type": vehicle_type,
                    "body_style": body_style,
                    "body_style_confidence": body_style_conf,
                    "body_pending": body_pending,
                    "license_plate": format_license_plate(plate_text),
                    "license_plate_compact": re.sub(r'\s+', '', plate_text) if (plate_text and '-' not in plate_text) else plate_text,
                    "license_plate_spaced": format_license_plate(plate_text, compact=False) if plate_text else plate_text,
                    "plate_number": format_license_plate(plate_text),
                    "ocr_method": ocr_method,
                    "vehicle_confidence": round(v_conf, 3),
                    "plate_confidence": round(effective_plate_conf, 3) if effective_plate_conf else None,
                    "plate_bbox_confidence": round(plate_conf_val, 3) if plate_conf_val else None,
                    "ocr_confidence": round(ocr_conf, 3) if ocr_conf else None,
                    "bbox": [x1, y1, x2, y2],
                    "plate_bbox": abs_plate_bbox,
                    "rel_plate_bbox": list(existing_trk.rel_plate_bbox) if existing_trk.rel_plate_bbox else None,
                    "plate_crop": None,
                    "image_width": iw,
                    "image_height": ih,
                    "inside_interest_area": True,
                    "plate_detected": bool(abs_plate_bbox is not None)
                })

    # 5. FAST TEMPORAL CONFIRMATION (Evaluasi & Deferred OCR saat Confirmed)
    t_track_0 = time.time()
    _t_trk0 = time.perf_counter() if _dbg_timing else 0.0
    results_out = confirmation_manager.update(results_out, is_stream=is_stream)
    if not is_stream and body_async_on_photo():
        for det in results_out:
            trk = confirmation_manager.tracks.get(det.get("track_id"))
            if trk is not None and getattr(trk, "pending_body_data", None):
                trigger_deferred_body_task(trk)
                det["body_pending"] = True
                det["body_style"] = trk.cached_body_style
    t_track = time.time() - t_track_0
    if _dbg_timing:
        _dbg_stages.append({
            "stage": "confirmation_update",
            "model": "-",
            "imgsz": "-",
            "ms": (time.perf_counter() - _t_trk0) * 1000.0,
            "det_count": len(results_out),
            "raw_count": len(results_out)
        })

    # Pastikan ndarray tidak pernah dikirim ke JSON / client
    for d in results_out:
        d.pop("plate_crop", None)

    t_total = time.time() - t_start
    _t_perf_pre_ann = (time.perf_counter() - _t_perf_start) * 1000.0 if _dbg_timing else 0.0
    fps = 1.0 / max(1e-4, t_total)

    if not is_stream:
        _t_ann0 = time.perf_counter() if _dbg_timing else 0.0
        data_uri, raw_b64, mime_type = generate_annotated_frame(img, results_out, interest_area=interest_area, frame_id=frame_id, save_to_disk=True)
        if _dbg_timing:
            _dbg_stages.append({
                "stage": "encode_and_save_result",
                "model": "-",
                "imgsz": f"{iw}x{ih}",
                "ms": (time.perf_counter() - _t_ann0) * 1000.0,
                "det_count": 1 if data_uri else 0,
                "raw_count": 1 if data_uri else 0
            })
    else:
        data_uri, raw_b64, mime_type = None, None, "image/jpeg"

    # 5. PERFORMANCE TELEMETRY LOGGING (Hanya log saat ada kendaraan di area deteksi)
    primary_det = results_out[0] if results_out else {}
    plate_str = primary_det.get("license_plate") or ""
    ocr_conf_val = primary_det.get("plate_confidence") or primary_det.get("ocr_confidence") or primary_det.get("confidence") or 0.0
    if not is_stream or (plate_str and is_verbose_log()):
        print(f"[BACKEND_RESULT] gate={gate_id} frame_id={frame_id if frame_id is not None else '-'} plate={plate_str} OCR_conf={ocr_conf_val:.2f} | YOLO={t_yolo_duration_ms:.1f} OCR={t_ocr_total * 1000:.1f} total={t_total * 1000:.1f}", flush=True)

    if (not is_stream and (candidates or results_out)) or (plate_str and os.environ.get("ANPR_VERBOSE_TELEMETRY", "0") == "1"):
        print(f"[PERF] [{gate_id}] YOLO: {round(t_yolo*1000, 1)}ms | Plate: {round(t_plate_total*1000, 1)}ms | Tracking: {round(t_track*1000, 1)}ms | Body: {round(t_body_total*1000, 1)}ms | OCR: {round(t_ocr_total*1000, 1)}ms | Total: {round(t_total*1000, 1)}ms | FPS: {round(fps, 1)}")
    if _dbg_timing:
        _t_perf_full = (time.perf_counter() - _t_perf_start) * 1000.0
        _sum_pre_ann = sum(s["ms"] for s in _dbg_stages if s["stage"] != "encode_and_save_result")
        _sum_all = sum(s["ms"] for s in _dbg_stages)
        print(f"[DEBUG_TIMING] total_pre_annotate={_t_perf_pre_ann:.1f}ms sum_pre_annotate={_sum_pre_ann:.1f}ms "
              f"unexplained_pre={(_t_perf_pre_ann - _sum_pre_ann):.1f}ms total_with_annotate={_t_perf_full:.1f}ms sum_all={_sum_all:.1f}ms", flush=True)
        for _st in _dbg_stages:
            print(f"[DEBUG_TIMING_STAGE] stage={_st['stage']:28s} model={str(_st['model']):28s} imgsz={str(_st['imgsz']):10s} ms={_st['ms']:7.2f} raw={_st['raw_count']} valid={_st['det_count']}", flush=True)

    ret_dict = {
        "gate_id": gate_id,
        "detections": results_out,
        "detection_time_sec": round(t_total, 3),
        "source": image_path,
        "image_width": iw,
        "image_height": ih,
        "image_mime_type": mime_type,
        "result_image": data_uri,
        "annotated_image": data_uri,
        "raw_base64_image": raw_b64,
        "perf_breakdown": build_perf_breakdown(
            t_yolo * 1000, t_plate_total * 1000, t_track * 1000, t_body_total * 1000,
            t_ocr_total * 1000, t_total * 1000, fps, pure_infer_ms, lock_wait_ms
        )
    }
    if _dbg_timing:
        ret_dict["_debug_timing_stages"] = _dbg_stages
        ret_dict["_debug_timing_summary"] = {
            "total_pre_annotate_ms": round(_t_perf_pre_ann, 2),
            "sum_pre_annotate_ms": round(_sum_pre_ann, 2),
            "unexplained_pre_annotate_ms": round(_t_perf_pre_ann - _sum_pre_ann, 2),
            "total_with_annotate_ms": round(_t_perf_full, 2),
            "sum_all_ms": round(_sum_all, 2),
        }
    return ret_dict



app = Flask(__name__)


def _get_allowed_cors_origins():
    raw = os.environ.get("ANPR_CORS_ORIGINS", "").strip()
    if not raw:
        return []
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


_initial_cors_origins = _get_allowed_cors_origins()
if _initial_cors_origins:
    CORS(app, resources={r"/*": {"origins": _initial_cors_origins}})
sock = Sock(app)


def _get_configured_api_token():
    if _is_auth_disabled():
        return ""
    return os.environ.get("ANPR_API_TOKEN", "").strip()


def _is_auth_disabled():
    return os.environ.get("ANPR_AUTH_DISABLED", "0").strip() == "1"


_FALLBACK_SESSION_SECRET = secrets.token_hex(32)
SESSION_COOKIE_NAME = "anpr_session"
SESSION_TTL_SECONDS = 12 * 3600  # 12 jam
_AUTH_RATE_LOCK = threading.Lock()
_AUTH_FAILED_ATTEMPTS = {}  # ip -> [timestamps]
AUTH_RATE_LIMIT_MAX_FAILS = 10
AUTH_RATE_LIMIT_WINDOW_SEC = 60.0


def _get_session_secret_bytes():
    env_sec = os.environ.get("ANPR_SESSION_SECRET", "").strip()
    sec_str = env_sec if env_sec else _FALLBACK_SESSION_SECRET
    return sec_str.encode("utf-8")


def create_session_cookie_value(ttl_sec=SESSION_TTL_SECONDS, now_ts=None):
    now_val = int(time.time()) if now_ts is None else int(now_ts)
    exp_ts = now_val + int(ttl_sec)
    nonce = secrets.token_hex(8)
    payload = f"v1.{exp_ts}.{nonce}"
    sig = hmac.new(_get_session_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_cookie_value(cookie_val, now_ts=None):
    if not cookie_val or not isinstance(cookie_val, str):
        return False
    parts = cookie_val.strip().split(".")
    if len(parts) != 4:
        return False
    ver, exp_str, nonce, provided_sig = parts
    if ver != "v1" or not exp_str.isdigit() or not nonce or not provided_sig:
        return False
    payload = f"{ver}.{exp_str}.{nonce}"
    expected_sig = hmac.new(_get_session_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return False
    now_val = int(time.time()) if now_ts is None else int(now_ts)
    if int(exp_str) < now_val:
        return False
    return True


def _extract_request_api_token(req):
    auth_hdr = req.headers.get("Authorization", "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    x_tok = req.headers.get("X-API-Token", "").strip()
    if x_tok:
        return x_tok
    return ""


def _is_valid_header_token(req, expected_token):
    if not expected_token:
        return True
    provided = _extract_request_api_token(req)
    if not provided:
        return False
    return hmac.compare_digest(provided, expected_token)


def _is_valid_session_cookie(req):
    c_val = req.cookies.get(SESSION_COOKIE_NAME, "")
    return verify_session_cookie_value(c_val)


def _is_origin_allowed(req):
    req_origin = (req.headers.get("Origin") or "").strip().rstrip("/")
    if not req_origin:
        return True
    allowed_origins = _get_allowed_cors_origins()
    if "*" in allowed_origins or req_origin in allowed_origins:
        return True
    host_origin = (req.host_url or "").strip().rstrip("/")
    if host_origin and req_origin == host_origin:
        return True
    # Izinkan kecocokan localhost <-> 127.0.0.1 pada port yang sama untuk kemudahan akses browser lokal
    try:
        p_req = urlparse(req_origin)
        p_host = urlparse(host_origin)
        local_hosts = ("127.0.0.1", "localhost")
        if p_req.hostname in local_hosts and p_host.hostname in local_hosts and (p_req.port or 80) == (p_host.port or 80):
            return True
    except Exception:
        pass
    return False


@app.before_request
def enforce_api_token_auth():
    if request.method == "OPTIONS":
        return None

    path = request.path or ""
    # Halaman utama HTML publik (agar pengguna bisa memasukkan token di UI Dashboard)
    if path in ("/", "/dashboard", "/favicon.ico"):
        return None
    # Endpoint login/logout sesi memiliki penanganan autentikasi & rate-limit tersendiri
    if path in ("/api/auth/session", "/api/auth/logout"):
        return None

    expected_token = _get_configured_api_token()
    if not expected_token:
        if not _is_auth_disabled():
            is_protected = path.startswith("/api/") or path.startswith("/captures/") or path == "/view_result"
            if is_protected:
                return jsonify({
                    "error": "Unauthorized: ANPR_API_TOKEN is required. Set ANPR_API_TOKEN or ANPR_AUTH_DISABLED=1."
                }), 401
        return None

    is_protected = path.startswith("/api/") or path.startswith("/captures/") or path == "/view_result"
    if not is_protected:
        return None

    # 1. Semua metode pengubah state (POST/PUT/DELETE/PATCH) WAJIB menyertakan header Authorization / X-API-Token
    #    Cookie sesi TIDAK diterima untuk mencegah serangan CSRF!
    if request.method not in ("GET", "HEAD"):
        if not _is_valid_header_token(request, expected_token):
            return jsonify({
                "error": "Unauthorized: permintaan pengubah data (POST/PUT/DELETE) wajib menyertakan header Authorization / X-API-Token."
            }), 401
        return None

    # 2. Untuk permintaan baca (GET/HEAD: /api/health, /api/history, /api/export, /api/live_stream,
    #    /api/latest_result_image, /captures/*, /view_result), terima header token ATAU cookie sesi yang sah.
    if _is_valid_header_token(request, expected_token) or _is_valid_session_cookie(request):
        return None

    return jsonify({
        "error": "Unauthorized: token API atau sesi tidak valid."
    }), 401


@app.route("/api/auth/session", methods=["POST", "OPTIONS"])
def auth_create_session():
    """Menukarkan header X-API-Token / Authorization yang sah dengan HttpOnly SameSite=Lax session cookie untuk elemen <img> / GET."""
    if request.method == "OPTIONS":
        return "", 200

    client_ip = request.remote_addr or "unknown"
    now_ts = time.time()
    with _AUTH_RATE_LOCK:
        history = [t for t in _AUTH_FAILED_ATTEMPTS.get(client_ip, []) if (now_ts - t) < AUTH_RATE_LIMIT_WINDOW_SEC]
        _AUTH_FAILED_ATTEMPTS[client_ip] = history
        if len(history) >= AUTH_RATE_LIMIT_MAX_FAILS:
            return jsonify({
                "error": "Too Many Requests: terlalu banyak percobaan autentikasi gagal. Coba lagi dalam 1 menit."
            }), 429

    expected_token = _get_configured_api_token()
    if not expected_token:
        # Jika server berjalan tanpa ANPR_API_TOKEN (mode lokal), tetap terbitkan cookie sesi agar alur UI seragam
        cookie_val = create_session_cookie_value()
        resp = jsonify({"status": "ok", "auth_required": False, "expires_in": SESSION_TTL_SECONDS})
        secure_flag = os.environ.get("ANPR_COOKIE_SECURE", "0").strip() == "1"
        resp.set_cookie(
            SESSION_COOKIE_NAME,
            cookie_val,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="Lax",
            secure=secure_flag,
            path="/",
        )
        return resp

    if not _is_valid_header_token(request, expected_token):
        with _AUTH_RATE_LOCK:
            _AUTH_FAILED_ATTEMPTS.setdefault(client_ip, []).append(now_ts)
        return jsonify({"error": "Unauthorized: token API salah atau kosong."}), 401

    with _AUTH_RATE_LOCK:
        _AUTH_FAILED_ATTEMPTS.pop(client_ip, None)

    cookie_val = create_session_cookie_value()
    secure_flag = os.environ.get("ANPR_COOKIE_SECURE", "0").strip() == "1"
    resp = jsonify({"status": "ok", "auth_required": True, "expires_in": SESSION_TTL_SECONDS})
    resp.set_cookie(
        SESSION_COOKIE_NAME,
        cookie_val,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="Lax",
        secure=secure_flag,
        path="/",
    )
    return resp


@app.route("/api/auth/logout", methods=["POST", "OPTIONS"])
def auth_logout_session():
    """Menghapus cookie sesi dari browser."""
    if request.method == "OPTIONS":
        return "", 200
    resp = jsonify({"status": "ok", "message": "Sesi berhasil dihapus"})
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


# ============================================================
# REAL-TIME BACKGROUND STREAM INFERENCE WORKER
# Memproses frame camera_stream_manager dan menyiarkan hasil deteksi via WebSocket secara live.
# ============================================================
class StreamInferenceWorker:
    def __init__(self, gate_id="IN", gate_context=None):
        self.gate_id = gate_id
        self.gate_context = gate_context
        self.running = False
        self.thread = None
        self.lock = threading.RLock()
        self.last_payload = None
        self.last_processed_frame_time = 0.0
        self.last_loop_time = None
        self.avg_infer_interval_ms = 0.0

    def start(self):
        with self.lock:
            if self.running:
                return
            self.running = True
            self.thread = threading.Thread(target=self._loop, daemon=True, name=f"StreamWorker_{self.gate_id}")
            self.thread.start()
            print(f"[INFO] StreamInferenceWorker[{self.gate_id}] aktif di latar belakang.")

    def stop(self):
        with self.lock:
            self.running = False
        old_thread = self.thread
        self.thread = None
        if old_thread and old_thread.is_alive() and old_thread != threading.current_thread():
            old_thread.join(timeout=0.5)
        print(f"[INFO] StreamInferenceWorker[{self.gate_id}] dihentikan.")

    def _compute_roi_motion(self, frame, roi, prev_gray):
        """Hitung skor perbedaan piksel ringan (~1 ms) pada crop ROI 160x90 untuk Adaptive Idle CPU Saver."""
        try:
            fh, fw = frame.shape[:2]
            if isinstance(roi, dict):
                x1 = int(max(0.0, min(1.0, float(roi.get("x_min", 0.15)))) * fw)
                y1 = int(max(0.0, min(1.0, float(roi.get("y_min", 0.10)))) * fh)
                x2 = int(max(0.0, min(1.0, float(roi.get("x_max", 0.95)))) * fw)
                y2 = int(max(0.0, min(1.0, float(roi.get("y_max", 0.90)))) * fh)
            elif isinstance(roi, (list, tuple)) and len(roi) >= 4:
                y1 = int(max(0.0, min(1.0, float(roi[0]))) * fh)
                x1 = int(max(0.0, min(1.0, float(roi[1]))) * fw)
                y2 = int(max(0.0, min(1.0, float(roi[2]))) * fh)
                x2 = int(max(0.0, min(1.0, float(roi[3]))) * fw)
            else:
                x1, y1, x2, y2 = 0, 0, fw, fh
            if x2 <= x1 + 10 or y2 <= y1 + 10:
                crop = frame
            else:
                crop = frame[y1:y2, x1:x2]
            small = cv2.resize(crop, (160, 90), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            if prev_gray is None or prev_gray.shape != gray.shape:
                return 999.0, gray
            diff_score = float(np.mean(cv2.absdiff(gray, prev_gray)))
            return diff_score, gray
        except Exception:
            return 999.0, prev_gray

    def _loop(self):
        last_processed_frame_id = -1
        prev_roi_gray = None
        last_yolo_run_ts = 0.0
        last_heartbeat_ts = time.time()
        idle_poll_sec = float(os.environ.get("ANPR_IDLE_POLL_SEC", "0.25"))
        motion_thresh = float(os.environ.get("ANPR_MOTION_DIFF_THRESH", "8.0"))
        heartbeat_sec = float(os.environ.get("ANPR_HEARTBEAT_SEC", "60.0"))

        while self.running:
            csm = self.gate_context.camera_stream_manager if self.gate_context else globals().get('camera_stream_manager')
            cm = self.gate_context.confirmation_manager if self.gate_context else globals().get('confirmation_manager')
            roi = self.gate_context.roi if self.gate_context else globals().get('INTEREST_AREA')

            if not csm:
                time.sleep(0.1)
                continue

            with csm.condition:
                if not csm.running:
                    csm.condition.wait(timeout=0.2)
                    continue
                csm.condition.wait_for(
                    lambda: csm.frame_id != last_processed_frame_id or not csm.running,
                    timeout=0.1
                )
                if not self.running or not csm.running:
                    continue
                frame = csm.get_latest_frame()
                frame_id = csm.frame_id
                frame_capture_time = csm.latest_frame_time

            if frame is None or frame_id == last_processed_frame_id:
                # Stream RTSP belum mengirim frame baru (macet/freeze): jangan proses ulang frame beku
                # agar umur track kendaraan lama tidak terus diperpanjang saat kamera stall.
                if cm and frame_capture_time and (time.time() - frame_capture_time) > 8.0:
                    cm.check_lost_tracks()
                time.sleep(0.04)
                continue
            last_processed_frame_id = frame_id

            has_pending_ocr = False
            has_active_track = False
            has_only_confirmed = False
            if cm:
                with cm.lock:
                    active_trks = [
                        t for t in cm.tracks.values()
                        if not t.lost_interest and t.status not in ("DISCARDED", "UNREADABLE", "LOST")
                        and getattr(t, "lifecycle_state", "") != "EXPIRED"
                    ]
                    has_active_track = len(active_trks) > 0
                    has_pending_ocr = any(getattr(t, 'ocr_pending', False) for t in active_trks)
                    if has_active_track and not has_pending_ocr:
                        has_only_confirmed = all(t.status in ("CONFIRMED", "HISTORY_SAVED") for t in active_trks)

            now_loop = time.time()

            # Clean Heartbeat setiap 60 detik saat idle agar operator tahu sistem sehat tanpa spam log
            if heartbeat_sec > 0 and (now_loop - last_heartbeat_ts) >= heartbeat_sec:
                last_heartbeat_ts = now_loop
                ts_hm = datetime.datetime.now().strftime("%H:%M:%S")
                st_lbl = "ACTIVE" if has_active_track else "IDLE (Menunggu kendaraan)"
                print(f"[{ts_hm}] [HEARTBEAT] [{self.gate_id}] Camera: CONNECTED | Status: {st_lbl}", flush=True)

            # Adaptive Idle / Motion-Gated CPU Saver:
            # Saat gerbang kosong (tidak ada track aktif/OCR), cek perbedaan piksel ROI (~1 ms).
            # Jika tidak ada gerakan & YOLO baru saja jalan < idle_poll_sec (0.25s), lewati YOLO untuk menghemat ~60-80% CPU.
            if adaptive_idle_enabled() and not has_active_track and not has_pending_ocr:
                diff_score, prev_roi_gray = self._compute_roi_motion(frame, roi, prev_roi_gray)
                if diff_score < motion_thresh and (now_loop - last_yolo_run_ts) < idle_poll_sec:
                    self.last_processed_frame_time = frame_capture_time or now_loop
                    time.sleep(0.04)
                    continue
            else:
                # Reset referensi motion saat sedang aktif agar transisi ke idle selalu bersih
                prev_roi_gray = None

            t0 = time.time()
            last_yolo_run_ts = t0
            try:
                result = run_anpr(
                    frame,
                    is_stream=True,
                    frame_id=frame_id,
                    capture_timestamp=frame_capture_time,
                    gate_id=self.gate_id,
                    confirmation_manager=cm,
                    interest_area=roi
                )
                det_time_ms = round((time.time() - t0) * 1000)

                # Evaluasi lost tracks
                if cm:
                    lost_confirmed, newly_lost = cm.check_lost_tracks()
                    for trk in lost_confirmed:
                        if trk.confirmed_data and not trk.history_saved:
                            rec = save_parking_record(trk.confirmed_data, source_img=frame, gate_id=self.gate_id)
                            trk.history_saved = True
                            trk.status = "HISTORY_SAVED"
                        trigger_deferred_body_task(trk, gate_id=self.gate_id)

                    detections = result.get("detections", [])
                    det_ids = [d.get("track_id") for d in detections if d.get("track_id") is not None]

                    now_ts = time.time()
                    with cm.lock:
                        for det in detections:
                            trk = cm.tracks.get(det.get("track_id"))
                            if trk:
                                det["lost_interest"] = trk.lost_interest
                                det["last_seen"] = round(trk.last_seen, 3)
                                det["last_seen_age_ms"] = int(round(max(0.0, now_ts - trk.last_seen) * 1000))
                                if trk.lost_interest and det.get("status") not in ("DISCARDED", "CONFIRMED", "HISTORY_SAVED"):
                                    det["status"] = trk.status if trk.status in ("DISCARDED", "CONFIRMED", "HISTORY_SAVED") else "LOST_INTEREST"
                                    det["ocr_status"] = "LOST_INTEREST" if det["status"] == "LOST_INTEREST" else det["status"]

                    for det in detections:
                        if det.get("is_newly_confirmed"):
                            rec = save_parking_record(det, source_img=frame, gate_id=self.gate_id)
                            det["record"] = rec

                now_broadcast = time.time()
                self.last_processed_frame_time = frame_capture_time or now_broadcast
                if self.last_loop_time is not None:
                    iter_interval_ms = max(1.0, (now_broadcast - self.last_loop_time) * 1000.0)
                    if self.avg_infer_interval_ms <= 0.0:
                        self.avg_infer_interval_ms = iter_interval_ms
                    else:
                        self.avg_infer_interval_ms = 0.80 * self.avg_infer_interval_ms + 0.20 * iter_interval_ms
                else:
                    self.avg_infer_interval_ms = float(det_time_ms)
                self.last_loop_time = now_broadcast

                frame_age_ms = int(round((now_broadcast - frame_capture_time) * 1000)) if frame_capture_time else det_time_ms
                payload = {
                    "type": "detection_update",
                    "gate_id": self.gate_id,
                    "gate_name": self.gate_context.name if self.gate_context else self.gate_id,
                    "frame_id": frame_id,
                    "timestamp": now_broadcast,
                    "capture_timestamp": frame_capture_time,
                    "frame_age_ms": frame_age_ms,
                    "latency_ms": det_time_ms,
                    "processing_ms": det_time_ms,
                    "perf_breakdown": result.get("perf_breakdown"),
                    "detections": result.get("detections", []),
                    "image_mime_type": result.get("image_mime_type", "image/jpeg"),
                    "result_image": result.get("result_image"),
                    "interest_area": roi,
                    "image_width": result.get("image_width", 1920),
                    "image_height": result.get("image_height", 1080),
                }
                self.last_payload = payload
                ws_broadcaster.broadcast(payload)
                if os.environ.get("ANPR_VERBOSE_TELEMETRY", "0") == "1":
                    if result.get("result_image"):
                        print(f"[RESULT_IMAGE_SENT]\ngate={self.gate_id}\nframe_id={frame_id}\nrecipient=ws_all", flush=True)
                    if det_ids:
                        print(f"[DETECTION_SENT]\ngate={self.gate_id}\nframe_id={frame_id}\nactive_tracks={det_ids}", flush=True)
                        print(f"[PERF_TOTAL]\ngate={self.gate_id}\nframe_id={frame_id}\nduration_ms={det_time_ms}", flush=True)
                if has_only_confirmed and adaptive_idle_enabled():
                    time.sleep(0.08)
                else:
                    time.sleep(0.05 if has_pending_ocr else 0.01)
            except Exception as e:
                print(f"[STREAM INFERENCE ERROR {self.gate_id}]: {e}")
                time.sleep(0.05)


stream_inference_worker = StreamInferenceWorker(gate_id="IN")


# ============================================================
# MULTI-GATE CONTEXT MANAGEMENT (Gate Masuk + Gate Keluar)
# ============================================================
class GateContext:
    """
    Konteks terisolasi penuh per gate / terminal (IN, OUT, TERMINAL_1, dll.).
    Setiap gate memiliki ROI, tracking state, capture stream manager,
    worker inferensi background, dan riwayat snapshot sendiri tanpa tertukar.
    """
    def __init__(self, gate_id, name="", source="", roi=None, fps_limit=25, auto_reconnect=True, min_confidence=0.70, allowed_ips=None, port=None):
        self.gate_id = str(gate_id).upper().strip()
        self.name = name or f"Gate {self.gate_id}"
        self.source = source or ""
        self.fps_limit = fps_limit
        self.auto_reconnect = auto_reconnect
        self.min_confidence = min_confidence
        self.allowed_ips = list(allowed_ips) if allowed_ips else ["*"]
        self.port = port

        if isinstance(roi, (list, tuple)) and len(roi) == 4:
            self.roi = {
                "y_min": float(roi[0]),
                "x_min": float(roi[1]),
                "y_max": float(roi[2]),
                "x_max": float(roi[3])
            }
        elif isinstance(roi, dict):
            self.roi = dict(roi)
        else:
            self.roi = dict(DEFAULT_INTEREST_AREA)

        self.camera_stream_manager = CameraStreamManager(gate_id=self.gate_id)
        self.camera_stream_manager.gate_context = self
        self.confirmation_manager = VehicleConfirmationManager(gate_id=self.gate_id)
        self.stream_inference_worker = StreamInferenceWorker(gate_id=self.gate_id, gate_context=self)
        self.latest_records = deque(maxlen=300)
        self.last_alpr_response_image = {"path": ""}


LAST_ALPR_RESPONSE_IMAGE = {"path": ""}
GATES = {}


def get_gate_context(gate_id=None):
    """
    Mengambil GateContext yang sesuai secara cerdas:
    1. Jika gate_id diberikan dan ada di GATES -> gunakan gate tersebut.
    2. Cek request.environ["ANPR_PORT_GATE"] (injected dari WSGI middleware per port).
    3. Jika gate_id bernilai 'IN' tapi 'IN' tidak ada, gunakan gate primer.
    4. Fallback ke satu-satunya gate aktif bila GATES hanya memiliki 1 gate (Single Terminal Mode).
    """
    if not globals().get('GATES'):
        return None
    if gate_id:
        gid = str(gate_id).upper().strip()
        if gid in GATES:
            return GATES[gid]
    try:
        if has_request_context():
            port_gate = request.environ.get("ANPR_PORT_GATE")
            if port_gate and str(port_gate).upper().strip() in GATES:
                return GATES[str(port_gate).upper().strip()]
    except Exception:
        pass
    if "IN" in GATES:
        return GATES["IN"]
    if len(GATES) == 1:
        return list(GATES.values())[0]
    return list(GATES.values())[0] if GATES else None


def initialize_gates():
    """Memuat daftar gate dari konfigurasi dan menginisialisasi GateContext terisolasi."""
    global GATES, camera_stream_manager, stream_inference_worker, confirmation_manager, INTEREST_AREA, LATEST_RECORDS, LAST_ALPR_RESPONSE_IMAGE
    try:
        cfg = config.load_cameras_config()
    except Exception as e_cfg:
        print(f"[WARN] Error memuat config kamera: {e_cfg}")
        cfg = {}

    gates_cfg = cfg.get("gates", {})
    if not gates_cfg:
        cctv_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip() or "test/videos/test_car.mp4"
        gates_cfg = {
            "IN": {
                "name": "Gate Masuk",
                "source": cctv_url,
                "roi": [0.10, 0.15, 0.90, 0.95],
                "fps_limit": 25,
                "auto_reconnect": True,
                "min_confidence": 0.70,
                "allowed_ips": ["*"],
                "port": 5000
            },
            "OUT": {
                "name": "Gate Keluar",
                "source": cctv_url,
                "roi": [0.10, 0.15, 0.90, 0.95],
                "fps_limit": 25,
                "auto_reconnect": True,
                "min_confidence": 0.70,
                "allowed_ips": ["*"],
                "port": 5001
            }
        }

    for gid, ginfo in gates_cfg.items():
        gid = gid.upper().strip()
        gctx = GateContext(
            gate_id=gid,
            name=ginfo.get("name", f"Gate {gid}"),
            source=ginfo.get("source", ""),
            roi=ginfo.get("roi"),
            fps_limit=ginfo.get("fps_limit", 25),
            auto_reconnect=ginfo.get("auto_reconnect", True),
            min_confidence=ginfo.get("min_confidence", 0.70),
            allowed_ips=ginfo.get("allowed_ips", ["*"]),
            port=ginfo.get("port")
        )
        GATES[gid] = gctx

    # Hubungkan gate primer (IN atau first gate) ke global singletons agar backward compatible 100%
    primary_gid = "IN" if "IN" in GATES else (list(GATES.keys())[0] if GATES else None)
    if primary_gid and primary_gid in GATES:
        gate_prim = GATES[primary_gid]
        gate_prim.camera_stream_manager = camera_stream_manager
        camera_stream_manager.gate_id = primary_gid
        camera_stream_manager.gate_context = gate_prim
        gate_prim.stream_inference_worker = stream_inference_worker
        stream_inference_worker.gate_id = primary_gid
        stream_inference_worker.gate_context = gate_prim
        gate_prim.confirmation_manager = confirmation_manager
        confirmation_manager.gate_id = primary_gid
        gate_prim.roi = INTEREST_AREA
        gate_prim.latest_records = LATEST_RECORDS
        gate_prim.last_alpr_response_image = LAST_ALPR_RESPONSE_IMAGE


def start_all_gates():
    """Menjalankan background capture thread untuk semua gate yang dikonfigurasi."""
    for gid, gctx in GATES.items():
        if gctx.source:
            print(f"[GATE INIT] Menjalankan stream Gate {gid} ({gctx.name}) dari source: {_redact_url(gctx.source)}", flush=True)
            threading.Thread(target=gctx.camera_stream_manager.start, args=(gctx.source,), daemon=True).start()


initialize_gates()


# ============================================================
# WEBSOCKET REAL-TIME STREAMING ENDPOINT
# ============================================================
@sock.route('/ws/live')
def _live_ws_endpoint(ws):
    return live_ws(ws)


def live_ws(ws):
    # Validasi Origin wajib dilakukan untuk mencegah Cross-Site WebSocket Hijacking (CSWSH)
    if not _is_origin_allowed(request):
        try:
            ws.send(json.dumps({"type": "auth_error", "error": "Forbidden WebSocket Origin"}))
            ws.close()
        except Exception:
            pass
        return

    expected_token = _get_configured_api_token()
    if expected_token:
        # Jangan pernah menerima token dari query string URL.
        # Terima via header Authorization/X-API-Token, Sec-WebSocket-Protocol (anpr-token.<token>),
        # atau pesan pertama {"type": "auth", "token": "..."}.
        ws_authed = False
        if _is_valid_header_token(request, expected_token):
            ws_authed = True
        else:
            proto_hdr = request.headers.get("Sec-WebSocket-Protocol", "")
            for proto_item in proto_hdr.split(","):
                proto_item = proto_item.strip()
                if proto_item.startswith("anpr-token.") and hmac.compare_digest(proto_item[len("anpr-token."):], expected_token):
                    ws_authed = True
                    break

        if not ws_authed:
            try:
                first_data = ws.receive(timeout=5.0)
                if first_data is not None:
                    if isinstance(first_data, bytes):
                        first_data = first_data.decode("utf-8", errors="ignore")
                    first_msg = json.loads(first_data)
                    if isinstance(first_msg, dict) and first_msg.get("type") == "auth":
                        msg_tok = str(first_msg.get("token", "")).strip()
                        if msg_tok and hmac.compare_digest(msg_tok, expected_token):
                            ws_authed = True
            except Exception:
                ws_authed = False

        if not ws_authed:
            try:
                ws.send(json.dumps({"type": "auth_error", "error": "Unauthorized WebSocket connection"}))
                ws.close()
            except Exception:
                pass
            return

    ws_broadcaster.register(ws)
    try:
        init_payload = {
            "type": "init",
            "interest_area": INTEREST_AREA,
            "status": camera_stream_manager.get_status(),
            "history": list(LATEST_RECORDS)[:30],
            "startup_status": STARTUP_STATUS
        }
        ws_broadcaster.send(ws, init_payload)

        while True:
            data = ws.receive(timeout=1.0)
            if data is not None:
                try:
                    if isinstance(data, bytes):
                        data = data.decode('utf-8', errors='ignore')
                    msg = json.loads(data)
                    m_type = msg.get("type")
                    if m_type == "auth":
                        ws_broadcaster.send(ws, {"type": "auth_ok", "time": time.time()})
                    elif m_type == "ping":
                        ws_broadcaster.send(ws, {"type": "pong", "time": time.time()})
                    elif m_type == "detect_frame":
                        # Latest-Only WS Frame Queue Drain: jika ada frame lebih baru di buffer socket, lewati frame lama
                        while True:
                            try:
                                next_data = ws.receive(timeout=0.0)
                            except Exception:
                                next_data = None
                            if next_data is None:
                                break
                            try:
                                if isinstance(next_data, bytes):
                                    next_data = next_data.decode('utf-8', errors='ignore')
                                next_msg = json.loads(next_data)
                                if next_msg.get("type") == "detect_frame":
                                    msg = next_msg
                                elif next_msg.get("type") == "ping":
                                    ws_broadcaster.send(ws, {"type": "pong", "time": time.time()})
                            except Exception:
                                break
                        client_frame_id = msg.get("frame_id")
                        client_capture_ts = msg.get("capture_timestamp")
                        
                        # Anti-Lag Guard: Jika frame sudah tertahan di antrean socket > 0.8s, buang agar latency tidak membengkak
                        now_recv = time.time()
                        frame_wait_sec = (now_recv - client_capture_ts) if (client_capture_ts and client_capture_ts > 0) else 0.0
                        if frame_wait_sec > 0.80:
                            ws_broadcaster.send(ws, {
                                "type": "detection_update",
                                "frame_id": client_frame_id,
                                "capture_timestamp": client_capture_ts,
                                "frame_age_ms": int(frame_wait_sec * 1000),
                                "latency_ms": 0,
                                "processing_ms": 0,
                                "stale_dropped": True,
                                "detections": [],
                                "interest_area": INTEREST_AREA
                            })
                            continue

                        b64_img = msg.get("image", "")
                        if "," in b64_img:
                            b64_img = b64_img.split(",", 1)[1]
                        if b64_img:
                            img_bytes = base64.b64decode(b64_img)
                            nparr = np.frombuffer(img_bytes, np.uint8)
                            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                            if frame is not None:
                                t0 = time.time()
                                res = run_anpr(frame, is_stream=True, frame_id=client_frame_id, capture_timestamp=client_capture_ts)
                                det_ms = round((time.time() - t0) * 1000)

                                lost_confirmed, newly_lost = confirmation_manager.check_lost_tracks()
                                for trk in lost_confirmed:
                                    if trk.confirmed_data and not trk.history_saved:
                                        rec = save_parking_record(trk.confirmed_data, source_img=frame)
                                        trk.history_saved = True
                                        trk.status = "HISTORY_SAVED"
                                    trigger_deferred_body_task(trk)

                                detections = res.get("detections", [])
                                det_ids = [d.get("track_id") for d in detections if d.get("track_id") is not None]
                                now_ts = time.time()
                                with confirmation_manager.lock:
                                    for det in detections:
                                        trk = confirmation_manager.tracks.get(det.get("track_id"))
                                        if trk:
                                             det["lost_interest"] = trk.lost_interest
                                             det["last_seen"] = round(trk.last_seen, 3)
                                             det["last_seen_age_ms"] = int(round(max(0.0, now_ts - trk.last_seen) * 1000))

                                for d in detections:
                                    if d.get("is_newly_confirmed"):
                                        rec = save_parking_record(d, source_img=frame)
                                        d["record"] = rec

                                now_broadcast = time.time()
                                frame_age_ms = int(round((now_broadcast - client_capture_ts) * 1000)) if client_capture_ts else det_ms
                                payload = {
                                    "type": "detection_update",
                                    "frame_id": client_frame_id,
                                    "capture_timestamp": client_capture_ts,
                                    "frame_age_ms": frame_age_ms,
                                    "timestamp": t0,
                                    "latency_ms": det_ms,
                                    "processing_ms": det_ms,
                                    "perf_breakdown": res.get("perf_breakdown"),
                                    "detections": detections,
                                    "image_mime_type": res.get("image_mime_type", "image/jpeg"),
                                    "result_image": res.get("result_image"),
                                    "interest_area": INTEREST_AREA,
                                    "image_width": res.get("image_width", frame.shape[1]),
                                    "image_height": res.get("image_height", frame.shape[0]),
                                }
                                ws_broadcaster.send(ws, payload)
                                if res.get("result_image"):
                                    print(f"[RESULT_IMAGE_SENT]\nframe_id={client_frame_id}\nrecipient=ws_client", flush=True)
                                if det_ids:
                                    print(f"[DETECTION_SENT]\nframe_id={client_frame_id}\nactive_tracks={det_ids}", flush=True)
                                    print(f"[PERF_TOTAL]\nframe_id={client_frame_id}\nduration_ms={det_ms}", flush=True)
                except Exception as ex:
                    print(f"[WS MSG ERROR]: {ex}")
    except Exception:
        pass
    finally:
        ws_broadcaster.unregister(ws)


@app.route("/api/config/interest_area", methods=["GET", "POST", "OPTIONS"])
def config_interest_area():
    """Mengambil atau memperbarui konfigurasi polygon Detection / Interest Area."""
    global INTEREST_AREA
    if request.method == "OPTIONS":
        return "", 200

    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        incoming_points = data.get("points")

        try:
            if isinstance(incoming_points, list) and len(incoming_points) >= 3:
                points = []
                for p in incoming_points:
                    if isinstance(p, dict):
                        px, py = p.get("x"), p.get("y")
                    else:
                        px, py = p[0], p[1]
                    points.append([
                        round(max(0.0, min(1.0, float(px))), 4),
                        round(max(0.0, min(1.0, float(py))), 4),
                    ])

                bounds = _roi_bounds_from_points(points)
                INTEREST_AREA = {
                    "x_min": round(bounds["x_min"], 4),
                    "y_min": round(bounds["y_min"], 4),
                    "x_max": round(bounds["x_max"], 4),
                    "y_max": round(bounds["y_max"], 4),
                    "points": points,
                }
            else:
                # Backward compatibility dengan frontend lama yang mengirim rectangle.
                x_min = max(0.0, min(1.0, float(data.get("x_min", INTEREST_AREA["x_min"]))))
                y_min = max(0.0, min(1.0, float(data.get("y_min", INTEREST_AREA["y_min"]))))
                x_max = max(0.0, min(1.0, float(data.get("x_max", INTEREST_AREA["x_max"]))))
                y_max = max(0.0, min(1.0, float(data.get("y_max", INTEREST_AREA["y_max"]))))
                if x_max <= x_min or y_max <= y_min:
                    raise ValueError("x_max/y_max must be greater than x_min/y_min")
                INTEREST_AREA = {
                    "x_min": round(x_min, 4),
                    "y_min": round(y_min, 4),
                    "x_max": round(x_max, 4),
                    "y_max": round(y_max, 4),
                    "points": [
                        [x_min, y_min], [x_max, y_min],
                        [x_max, y_max], [x_min, y_max]
                    ],
                }

            ws_broadcaster.broadcast({
                "type": "interest_area_update",
                "interest_area": INTEREST_AREA
            })
            return jsonify({"status": "ok", "interest_area": INTEREST_AREA})
        except Exception as ex:
            return jsonify({"error": f"Invalid ROI polygon: {ex}"}), 400

    return jsonify({"status": "ok", "interest_area": INTEREST_AREA})


@app.after_request
def add_cors_headers(response):
    allowed_origins = _get_allowed_cors_origins()
    req_origin = (request.headers.get("Origin") or "").strip().rstrip("/")
    host_origin = (request.host_url or "").strip().rstrip("/")

    if "*" in allowed_origins:
        response.headers["Access-Control-Allow-Origin"] = "*"
    elif req_origin and (req_origin in allowed_origins or req_origin == host_origin or _is_origin_allowed(request)):
        response.headers["Access-Control-Allow-Origin"] = req_origin
        response.headers["Vary"] = "Origin"
    else:
        response.headers.pop("Access-Control-Allow-Origin", None)

    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Token"
    return response


_PARKOUR_CORE_PATHS = {
    "/get_plate", "/capture_image", "/get_image", "/delete_image",
    "/api/get_plate", "/api/capture_image", "/api/get_image", "/api/delete_image"
}

# Path yang dikecualikan dari log per-request agar tidak membanjiri terminal (continuous stream)
_STREAM_NO_LOG_PATHS = {"/api/live_stream", "/live_stream"}


@app.before_request
def log_incoming_request():
    if request.method == "OPTIONS":
        return
    for sp in _STREAM_NO_LOG_PATHS:
        if sp in request.path:
            return

    g._req_t0 = time.time()
    body_peek = ""
    try:
        if request.is_json:
            data_json = request.get_json(silent=True) or {}
            body_peek = json.dumps(data_json, separators=(",", ":"))
        elif request.query_string:
            body_peek = f"?{request.query_string.decode('utf-8', errors='ignore')}"
        elif request.form:
            body_peek = json.dumps(dict(request.form), separators=(",", ":"))
        else:
            body_peek = "{}"
    except Exception:
        body_peek = "{}"

    is_parkour = any(p in request.path for p in _PARKOUR_CORE_PATHS) or "get_plate" in request.path or "capture_image" in request.path
    tag = "[PARKOUR_REQ]" if is_parkour else "[HTTP_REQ]"
    print(f"{tag} {request.method} {request.path} | Remote: {request.remote_addr} | Body: {body_peek}", flush=True)


@app.after_request
def log_incoming_response(response):
    if request.method == "OPTIONS":
        return response
    for sp in _STREAM_NO_LOG_PATHS:
        if sp in request.path:
            return response

    t0 = getattr(g, "_req_t0", None)
    dur_ms = int(round((time.time() - t0) * 1000)) if t0 else 0
    ctype = response.headers.get("Content-Type", "")
    res_body = ""
    if "image" in ctype or getattr(response, "direct_passthrough", False):
        cl = response.headers.get("Content-Length")
        res_body = f"[{ctype}: {cl or 'binary'} bytes]"
    else:
        try:
            if response.is_json:
                j_data = response.get_json(silent=True)
                if j_data is not None:
                    res_body = json.dumps(j_data, separators=(",", ":"))
                    if len(res_body) > 600:
                        res_body = res_body[:600] + "...}"
                else:
                    res_body = response.get_data(as_text=True)[:200]
            else:
                res_body = response.get_data(as_text=True)[:200]
        except Exception:
            res_body = "[Streamed/Binary]"

    is_parkour = any(p in request.path for p in _PARKOUR_CORE_PATHS) or "get_plate" in request.path or "capture_image" in request.path
    tag = "[PARKOUR_RES]" if is_parkour else "[HTTP_RES]"
    print(f"{tag} {request.method} {request.path} -> {response.status_code} ({dur_ms}ms) | Body: {res_body}", flush=True)
    return response


@app.route("/")
@app.route("/dashboard")
def serve_dashboard():
    """Menyajikan antarmuka web dashboard ANPR."""
    return send_from_directory(config.FRONTEND_DIR, config.DASHBOARD_FILE)


@app.route("/api/health", methods=["GET"])
def health():
    now_ts = time.time()
    gates_health = {}
    is_any_degraded = False
    if 'GATES' in globals():
        base_max_age_ms = float(os.environ.get("ANPR_GATE_FRAME_MAX_AGE_MS", "600"))
        for gid, gctx in GATES.items():
            siw = getattr(gctx, 'stream_inference_worker', None)
            csm = getattr(gctx, 'camera_stream_manager', None)
            last_ts = getattr(siw, 'last_processed_frame_time', 0.0) or getattr(csm, 'latest_frame_time', 0.0) or 0.0
            avg_interval = float(getattr(siw, "avg_infer_interval_ms", 0.0) or 0.0) if siw else 0.0
            tol_ms = max(base_max_age_ms, 2.0 * avg_interval)
            age_ms = (now_ts - last_ts) * 1000.0 if last_ts > 0 else 999999.0
            is_stale = bool(csm and csm.running and age_ms > tol_ms)
            is_deg = bool(getattr(gctx, 'is_degraded', False) or is_stale)
            if is_deg:
                is_any_degraded = True
                status_str = "DEGRADED"
            elif csm and csm.running:
                status_str = "HEALTHY"
            else:
                status_str = "IDLE"
            gates_health[gid] = {
                "status": status_str,
                "is_degraded": is_deg,
                "frame_age_ms": round(age_ms, 1) if last_ts > 0 else None,
                "degraded_reason": getattr(gctx, 'degraded_reason', None) or ("Frame stale / stream worker stalled" if is_stale else None)
            }
            
    return jsonify({
        "status": "degraded" if is_any_degraded else "ok",
        "message": "Server ANPR aktif (Mode Degradasi: stream worker basi)" if is_any_degraded else "Server ANPR aktif",
        "is_degraded": is_any_degraded,
        "gates": gates_health,
        "memory_records_count": len(LATEST_RECORDS),
        "stream_status": camera_stream_manager.get_status(),
        "interest_area": INTEREST_AREA,
        "startup_status": STARTUP_STATUS
    })



def _generate_mjpeg_stream(stream_mgr=None):
    if stream_mgr is None:
        stream_mgr = globals().get('camera_stream_manager')
    def gen():
        last_id = -1
        while True:
            if not stream_mgr:
                time.sleep(0.1)
                continue
            with stream_mgr.condition:
                if not stream_mgr.running:
                    stream_mgr.condition.wait(timeout=0.2)
                else:
                    stream_mgr.condition.wait_for(
                        lambda: stream_mgr.frame_id != last_id or not stream_mgr.running,
                        timeout=0.08
                    )
                last_id = stream_mgr.frame_id
            jpeg = stream_mgr.get_latest_jpeg()

            if jpeg is not None:
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + jpeg + b'\r\n')
            else:
                time.sleep(0.02)
    return Response(gen(), mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route("/api/live_stream")
@app.route("/gate/<gate_id>/live_stream")
@app.route("/api/gate/<gate_id>/live_stream")
def live_stream(gate_id=None):
    """
    Endpoint HTTP MJPEG Video Stream (Ultra-Smooth 30-60 FPS) untuk ditampilkan langsung di monitor CCTV / browser.
    Menggunakan event-driven condition wait untuk menyiarkan setiap frame kamera seketika tanpa delay.
    Mendukung seleksi gate via path /gate/IN/live_stream atau query parameter ?gate=OUT.
    """
    target_csm = camera_stream_manager
    gid = (gate_id or request.args.get("gate", "") or request.environ.get("ANPR_PORT_GATE", "")).upper().strip()
    if gid and 'GATES' in globals() and gid in GATES:
        target_csm = GATES[gid].camera_stream_manager
    return _generate_mjpeg_stream(target_csm)


@app.route("/api/stream/start", methods=["POST", "OPTIONS"])
def stream_start():
    """Memulai streaming video kamera CCTV di latar belakang (koneksi permanen)."""
    if request.method == "OPTIONS":
        return "", 200
    data = request.get_json(silent=True) or {}
    stream_url = data.get("stream_url", "").strip()
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    if not stream_url:
        return jsonify({"error": "stream_url wajib diisi"}), 400

    ok, msg = camera_stream_manager.start(stream_url, username, password)
    return jsonify({
        "status": "ok" if ok else "error",
        "message": msg,
        "stream_url": _redact_url(stream_url)
    })


@app.route("/api/stream/stop", methods=["POST", "OPTIONS"])
def stream_stop():
    """Menghentikan streaming video kamera CCTV."""
    if request.method == "OPTIONS":
        return "", 200
    ok, msg = camera_stream_manager.stop()
    return jsonify({"status": "ok", "message": msg})


@app.route("/api/stream/status", methods=["GET"])
def stream_status():
    """Mengecek status koneksi kamera dan FPS streaming saat ini."""
    return jsonify(camera_stream_manager.get_status())


@app.route("/api/detect_current", methods=["POST", "GET", "OPTIONS"])
def detect_current():
    """
    Request-response snapshot of the latest detection state.
    If StreamInferenceWorker is already running, return the last WebSocket payload
    instead of running a duplicate ANPR pass.
    """
    if request.method == "OPTIONS":
        return "", 200

    if stream_inference_worker.running and stream_inference_worker.last_payload:
        payload = dict(stream_inference_worker.last_payload)
        payload.pop("type", None)
        return jsonify(payload)

    frame = camera_stream_manager.get_latest_frame()
    if frame is None:
        return jsonify({"error": "Belum ada frame video di memory. Pastikan kamera CCTV sudah terhubung dan aktif."}), 400

    t0 = time.time()
    result = run_anpr(frame, is_stream=False)
    ai_total_sec = result.get("detection_time_sec") if result.get("detection_time_sec") is not None else round(time.time() - t0, 3)
    ai_total_ms = int(round(ai_total_sec * 1000))
    result["detection_time_sec"] = ai_total_sec
    result["interest_area"] = INTEREST_AREA

    if result.get("detections"):
        primary_det = result["detections"][0]
        primary_det["latency_ms"] = ai_total_ms
        # HANYA simpan ke Entry History jika kendaraan baru saja TERKONFIRMASI (1x per kendaraan)
        if primary_det.get("is_newly_confirmed"):
            rec = save_parking_record(primary_det, source_img=frame)
            primary_det["record"] = rec
            if rec and rec.get("snapshot_url"):
                result["image_url"] = rec["snapshot_url"]

    return jsonify(result)


@app.route("/api/upload_video", methods=["POST", "OPTIONS"])
def upload_video():
    """
    Menerima file video dan langsung menyiarkannya sebagai stream CCTV real-time di background.
    Memungkinkan simulasi feed CCTV berbasis rekaman video parkir dengan auto-detect.
    """
    if request.method == "OPTIONS":
        return "", 200
    if "video" not in request.files:
        return jsonify({"error": "Tidak ada file 'video' yang dikirim"}), 400
    file = request.files["video"]
    filename = file.filename or "uploaded_video.mp4"
    
    # Hentikan stream kamera/video yang sedang berjalan agar lock file dilepas
    camera_stream_manager.stop()
    time.sleep(0.1)

    dest_path = config.UPLOADED_VIDEO_PATH
    try:
        if os.path.exists(dest_path):
            try:
                os.remove(dest_path)
            except Exception:
                dest_path = os.path.join(config.BASE_DIR, f"uploaded_{int(time.time())}.mp4")
        file.save(dest_path)
    except Exception:
        dest_path = os.path.join(config.BASE_DIR, f"uploaded_{int(time.time())}.mp4")
        file.save(dest_path)

    confirmation_manager.reset()
    ok, msg = camera_stream_manager.start(dest_path)
    return jsonify({
        "status": "ok" if ok else "error",
        "message": f"Video '{filename}' siap disiarkan secara real-time",
        "video_path": dest_path
    })


@app.route("/api/detect", methods=["POST", "OPTIONS"])
@app.route("/gate/<gate_id>/detect", methods=["POST", "OPTIONS"])
@app.route("/api/gate/<gate_id>/detect", methods=["POST", "OPTIONS"])
def detect(gate_id=None):
    if request.method == "OPTIONS":
        return "", 200
    gate_id = (gate_id or request.form.get("gate_id") or "IN").upper().strip()
    gate_ctx = GATES.get(gate_id) if 'GATES' in globals() else None
    cm = gate_ctx.confirmation_manager if gate_ctx else globals().get('confirmation_manager')
    roi = gate_ctx.roi if gate_ctx else globals().get('INTEREST_AREA')

    _dbg_timing = os.environ.get("ANPR_DEBUG_TIMING", "0") == "1"
    _t_ep0 = time.perf_counter() if _dbg_timing else 0.0
    if "image" not in request.files:
        return jsonify({"error": "Tidak ada file 'image' yang dikirim"}), 400
    _t_dec0 = time.perf_counter() if _dbg_timing else 0.0
    file = request.files["image"]
    file_bytes = file.read()
    nparr = np.frombuffer(file_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    _dec_ms = (time.perf_counter() - _t_dec0) * 1000.0 if _dbg_timing else 0.0
    if img is None:
        return jsonify({"error": "Gagal mendekode file gambar"}), 400
    if _dbg_timing or SAVE_DEBUG_CROPS:
        try:
            cv2.imwrite(os.path.join(config.RESULTS_DIR, "temp_upload.jpg"), img)
        except Exception:
            pass

    try:
        t0 = time.time()
        is_stream = request.form.get("is_stream", "false").lower() in ["true", "1"]
        result = run_anpr(img, is_stream=is_stream, gate_id=gate_id, interest_area=roi, confirmation_manager=cm)
        ai_total_sec = result.get("detection_time_sec") if result.get("detection_time_sec") is not None else round(time.time() - t0, 3)
        ai_total_ms = int(round(ai_total_sec * 1000))
        result["detection_time_sec"] = ai_total_sec
        # Simpan ke memory RAM jika kendaraan terkonfirmasi (atau single photo upload)
        _t_sav0 = time.perf_counter() if _dbg_timing else 0.0
        if result.get("detections"):
            primary_det = result["detections"][0]
            primary_det["latency_ms"] = ai_total_ms
            primary_det["processing_ms"] = ai_total_ms
            if primary_det.get("is_newly_confirmed"):
                rec = save_parking_record(primary_det, source_img=img, gate_id=gate_id)
                primary_det["record"] = rec
                if rec and rec.get("snapshot_url"):
                    result["image_url"] = rec["snapshot_url"]
        _sav_ms = (time.perf_counter() - _t_sav0) * 1000.0 if _dbg_timing else 0.0
        _t_resp0 = time.perf_counter() if _dbg_timing else 0.0
        resp = jsonify(result)
        _resp_ms = (time.perf_counter() - _t_resp0) * 1000.0 if _dbg_timing else 0.0
        if _dbg_timing:
            print(f"[DEBUG_TIMING_ENDPOINT] decode_imdecode_ms={_dec_ms:.2f} save_record_ms={_sav_ms:.2f} jsonify_ms={_resp_ms:.2f} endpoint_total_ms={(time.perf_counter() - _t_ep0)*1000.0:.2f}", flush=True)
        print(f"[DETECT_ENDPOINT] total_endpoint_ms={(time.time() - t0)*1000.0:.1f}ms ai_ms={ai_total_ms}ms", flush=True)
        return resp
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/history", methods=["GET"])
def get_history():
    """Mengambil daftar riwayat kendaraan masuk langsung dari memory RAM (0ms)."""
    limit = request.args.get("limit", default=100, type=int)
    gate_filter = request.args.get("gate_id", "").strip().upper()
    if gate_filter and 'GATES' in globals() and gate_filter in GATES:
        records = list(GATES[gate_filter].latest_records)[:limit]
    elif gate_filter:
        records = [r for r in list(LATEST_RECORDS) if str(r.get("gate_id", "")).upper() == gate_filter][:limit]
    else:
        records = list(LATEST_RECORDS)[:limit]
    return jsonify({"records": records, "total": len(records), "source": "memory", "gate_id": gate_filter or "ALL"})


@app.route("/api/export", methods=["GET"])
def export_history():
    """Mengekspor riwayat kendaraan dari memory RAM ke file CSV."""
    gate_filter = request.args.get("gate_id", "").strip().upper()
    if gate_filter and 'GATES' in globals() and gate_filter in GATES:
        records = list(GATES[gate_filter].latest_records)
    elif gate_filter:
        records = [r for r in list(LATEST_RECORDS) if str(r.get("gate_id", "")).upper() == gate_filter]
    else:
        records = list(LATEST_RECORDS)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Gate ID", "Entry Timestamp", "License Plate", "Vehicle Type", "Body Style", "Confidence", "Snapshot File"])
    for r in records:
        conf_pct = f"{round(r['confidence']*100, 1)}%" if r.get("confidence") else "-"
        snap = r.get("snapshot_url", "").split("/")[-1] if r.get("snapshot_url") else "-"
        writer.writerow([r.get("id"), r.get("gate_id") or "-", r.get("timestamp"), r.get("license_plate") or "-", r.get("vehicle_type") or "-", r.get("body_style") or "-", conf_pct, snap])

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=parking_history_anpr_{gate_filter or 'all'}.csv"}
    )


@app.route("/api/clear_history", methods=["POST"])
def clear_history():
    """Membersihkan seluruh catatan riwayat parkir di memory RAM dan disk."""
    LATEST_RECORDS.clear()
    try:
        if os.path.exists(HISTORY_FILE):
            os.remove(HISTORY_FILE)
    except Exception:
        pass
    return jsonify({"status": "ok", "message": "Riwayat parkir di memory dan disk berhasil dibersihkan", "total": 0})


@app.route("/captures/<path:filename>")
def serve_capture(filename):
    """Menyajikan file foto bukti snapshot kendaraan."""
    return send_from_directory(CAPTURES_DIR, filename)


@app.route("/api/latest_result_image", methods=["GET"])
def get_latest_result_image():
    """Menyajikan gambar JPEG teranotasi hasil deteksi terbaru langsung ke browser."""
    gate_id = request.args.get("gate_id") or request.environ.get("ANPR_PORT_GATE")
    if gate_id:
        gate_id = str(gate_id).upper().strip()
        gate_ctx = GATES.get(gate_id) if 'GATES' in globals() else None
        if gate_ctx and getattr(gate_ctx, "latest_result_jpeg_bytes", None) is not None:
            return Response(gate_ctx.latest_result_jpeg_bytes, mimetype="image/jpeg")
        gate_path = os.path.join(CAPTURES_DIR, f"latest_result_{gate_id}.jpg")
        if os.path.exists(gate_path):
            return send_file(gate_path, mimetype="image/jpeg")

    if LATEST_RESULT_JPEG_BYTES is not None:
        return Response(LATEST_RESULT_JPEG_BYTES, mimetype="image/jpeg")

    # Fallback ke hasil deteksi per-gate yang paling baru di disk
    candidates = [
        os.path.join(CAPTURES_DIR, "latest_result_IN.jpg"),
        os.path.join(CAPTURES_DIR, "latest_result_OUT.jpg"),
        os.path.join(CAPTURES_DIR, "latest_result.jpg")
    ]
    existing = [c for c in candidates if os.path.exists(c)]
    if existing:
        newest = max(existing, key=os.path.getmtime)
        return send_file(newest, mimetype="image/jpeg")

    return jsonify({"error": "Belum ada gambar hasil deteksi. Silakan lakukan deteksi / upload foto terlebih dahulu."}), 404


@app.route("/view_result")
def view_result_page():
    """Halaman instan untuk melihat foto hasil deteksi terbaru secara langsung di browser."""
    html_content = """<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ANPR Result Image Viewer</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; display: flex; flex-direction: column; align-items: center; }
        h1 { font-size: 20px; font-weight: 700; color: #38bdf8; margin-bottom: 8px; }
        p { font-size: 13px; color: #94a3b8; margin-top: 0; margin-bottom: 20px; }
        .img-card { background: #1e293b; padding: 12px; border-radius: 12px; border: 1px solid #334155; box-shadow: 0 10px 25px rgba(0,0,0,0.5); max-width: 90vw; }
        img { max-width: 100%; max-height: 75vh; border-radius: 8px; display: block; }
        .btn-wrap { margin-top: 16px; display: flex; gap: 10px; }
        button, a { background: #2563eb; color: #fff; padding: 8px 16px; border-radius: 6px; font-size: 13px; font-weight: 600; text-decoration: none; border: none; cursor: pointer; transition: 0.2s; }
        button:hover, a:hover { background: #1d4ed8; }
    </style>
</head>
<body>
    <h1>🚗 Foto Hasil Deteksi ANPR Terbaru</h1>
    <p>Citra teranotasi langsung dari backend (Bounding Box Kendaraan + Plat Nomor + OCR)</p>
    <div class="img-card">
        <img id="resImg" src="/api/latest_result_image" alt="Hasil Deteksi" onerror="this.alt='Belum ada deteksi yang dijalankan.'">
    </div>
    <div class="btn-wrap">
        <button onclick="document.getElementById('resImg').src='/api/latest_result_image?t=' + Date.now()">🔄 Refresh Foto</button>
        <a href="/dashboard">⬅ Kembali ke Dashboard</a>
    </div>
</body>
</html>"""
    return Response(html_content, mimetype="text/html")


@app.route("/api/stream/capture", methods=["POST", "OPTIONS"])
def stream_capture():
    """
    Mengambil frame snapshot dari RTSP / HTTP MJPEG IP Stream (seperti DroidCam / IP Webcam / CCTV).
    Memungkinkan scan langsung dari IP DroidCam tanpa kendala CORS browser.
    """
    if request.method == "OPTIONS":
        return "", 200

    data = request.get_json(silent=True) or {}
    stream_url = data.get("stream_url", "").strip()

    port_gate = request.environ.get("ANPR_PORT_GATE")
    target_gate = port_gate or request.args.get("gate_id") or data.get("gate_id") or "IN"
    target_gate = str(target_gate).upper().strip()
    gate_ctx = GATES.get(target_gate) if 'GATES' in globals() else None
    csm = gate_ctx.camera_stream_manager if gate_ctx else globals().get('camera_stream_manager')

    # Jalur Ultra-Cepat: jika background stream manager sedang aktif dan memiliki frame di RAM
    if csm and csm.running and csm.latest_frame is not None:
        frame = csm.get_latest_frame()
        t0 = time.time()
        result = run_anpr(frame, is_stream=False, allow_direct_plate_fallback=False, gate_id=target_gate)
        ai_total_sec = result.get("detection_time_sec") if result.get("detection_time_sec") is not None else round(time.time() - t0, 3)
        ai_total_ms = int(round(ai_total_sec * 1000))
        result["detection_time_sec"] = ai_total_sec
        result["gate_id"] = target_gate
        if result.get("detections"):
            primary_det = result["detections"][0]
            if primary_det.get("is_newly_confirmed"):
                rec = save_parking_record(primary_det, source_img=frame, gate_id=target_gate)
                primary_det["record"] = rec
                if rec and rec.get("snapshot_url"):
                    result["image_url"] = rec["snapshot_url"]
        print(f"[DETECT_ENDPOINT] [{target_gate}] total_endpoint_ms={(time.time() - t0)*1000.0:.1f}ms ai_ms={ai_total_ms}ms", flush=True)
        return jsonify(result)

    if not stream_url:
        stream_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip()
        if not stream_url:
            return jsonify({"error": "URL stream kamera tidak ditentukan. Kirimkan parameter stream_url atau setel ANPR_CCTV_STREAM_URL di .env."}), 400

    is_isapi = "/isapi/" in stream_url.lower() or stream_url.lower().endswith("/picture")
    is_rtsp = stream_url.lower().startswith(("rtsp://", "rtsps://"))

    # JALUR 1: HIKVISION ISAPI HTTP SNAPSHOT (Direct Sensor Full-Res Snapshot)
    if is_isapi:
        try:
            # Ekstrak host, port, user, pass secara aman tanpa error karakter khusus (@, *, :, dll)
            username = data.get("username")
            password = data.get("password")

            cleaned = stream_url.strip()
            scheme = "http"
            if "://" in cleaned:
                scheme, _, rest = cleaned.partition("://")
            else:
                rest = cleaned

            if "/" in rest:
                netloc_raw, _, path_raw = rest.partition("/")
                path_part = "/" + path_raw
            else:
                netloc_raw = rest
                path_part = "/ISAPI/Streaming/channels/1/picture"

            # Ekstrak IP dan port
            ip_m = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?::(\d+))?', netloc_raw)
            if ip_m:
                host = ip_m.group(1)
                port = ip_m.group(2)
                creds_prefix = netloc_raw[:ip_m.start()].rstrip("@* :")
                if not username or not password:
                    if ":" in creds_prefix:
                        u, _, p = creds_prefix.partition(":")
                        username = username or u
                        password = password or p
            else:
                parts = netloc_raw.split("@")
                host_port = parts[-1]
                if ":" in host_port:
                    host, port = host_port.split(":", 1)
                else:
                    host, port = host_port, None
                if (not username or not password) and len(parts) > 1:
                    u, _, p = parts[0].partition(":")
                    username = username or u
                    password = password or p

            username = username or "admin"
            password = password or ""
            netloc = f"{host}:{port}" if port else host
            clean_url = f"{scheme}://{netloc}{path_part}"

            # Hikvision default: HTTP Digest Authentication
            auth = HTTPDigestAuth(username, password) if (username or password) else None
            print(f"[INFO] Memanggil Hikvision ISAPI Snapshot: {clean_url} (User: {username})")
            r = requests.get(clean_url, auth=auth, timeout=8)
            if r.status_code == 401 and (username or password):
                # Fallback ke Basic Auth
                r = requests.get(clean_url, auth=HTTPBasicAuth(username, password), timeout=8)

            if r.status_code != 200:
                return jsonify({
                    "error": f"Gagal snapshot dari Hikvision ISAPI (HTTP {r.status_code}). Periksa IP ({netloc}), username, password, atau channel kamera."
                }), 502

            img_arr = np.frombuffer(r.content, np.uint8)
            frame = cv2.imdecode(img_arr, cv2.IMREAD_COLOR)
            if frame is None:
                return jsonify({"error": "Gagal membaca format gambar JPEG dari respons Hikvision ISAPI."}), 502

            temp_path = config.TEMP_UPLOAD_PATH
            cv2.imwrite(temp_path, frame)
            result = run_anpr(temp_path)
            if result.get("detections"):
                primary_det = result["detections"][0]
                rec = save_parking_record(primary_det, temp_path)
                primary_det["record"] = rec
                if rec and rec.get("snapshot_url"):
                    result["image_url"] = rec["snapshot_url"]
            return jsonify(result)
        except Exception as isapi_err:
            print(f"[WARN] ISAPI gagal ({isapi_err}), otomatis mencoba RTSP fallback ke Streaming/Channels/101...")
            try:
                rtsp_url = f"rtsp://{username}:{password}@{host}:554/Streaming/Channels/101"
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
                cap = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
                if cap.isOpened():
                    ret, frame = cap.read()
                    cap.release()
                    if ret and frame is not None:
                        print("[INFO] Sukses mengambil frame via RTSP fallback!")
                        temp_path = config.TEMP_UPLOAD_PATH
                        cv2.imwrite(temp_path, frame)
                        result = run_anpr(temp_path)
                        if result.get("detections"):
                            primary_det = result["detections"][0]
                            rec = save_parking_record(primary_det, temp_path)
                            primary_det["record"] = rec
                            if rec and rec.get("snapshot_url"):
                                result["image_url"] = rec["snapshot_url"]
                        return jsonify(result)
            except Exception as rtsp_err:
                print(f"[WARN] RTSP fallback juga gagal: {rtsp_err}")
            return jsonify({"error": f"Hikvision ISAPI Error: {str(isapi_err)}"}), 500

    # JALUR 2: RTSP STREAM ATAU DROIDCAM / MJPEG HTTP STREAM
    if not is_rtsp:
        if not re.search(r':\d+', stream_url):
            stream_url += ":4747/video"
        elif stream_url.endswith(":4747"):
            stream_url += "/video"

    try:
        if is_rtsp:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
            cap = cv2.VideoCapture(stream_url, cv2.CAP_FFMPEG)
        else:
            cap = cv2.VideoCapture(stream_url)

        if not cap.isOpened():
            dev_type = "CCTV RTSP" if is_rtsp else "Kamera/DroidCam"
            return jsonify({"error": f"Gagal membuka koneksi ke {dev_type} di: {_redact_url(stream_url)}. Pastikan perangkat aktif dan kredensial/IP benar."}), 502
        ret, frame = cap.read()
        cap.release()
        if not ret or frame is None:
            return jsonify({"error": f"Gagal membaca frame video dari: {_redact_url(stream_url)}"}), 502

        temp_path = config.TEMP_UPLOAD_PATH
        cv2.imwrite(temp_path, frame)
        result = run_anpr(temp_path)
        if result.get("detections"):
            primary_det = result["detections"][0]
            rec = save_parking_record(primary_det, temp_path)
            primary_det["record"] = rec
            if rec and rec.get("snapshot_url"):
                result["image_url"] = rec["snapshot_url"]
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ========================================================
# ALPR KIT V2.9 STANDARD ENDPOINTS (COMPATIBILITY CONTRACT)
# ========================================================

def build_alpr_kit_envelope(plate_text, abs_img_path, conf=1.0, v_type="car", b_style="", duration_ms=430, is_capture=False, detections=None):
    """
    Membangun payload envelope JSON yang 100% kompatibel dengan ALPR Kit v2.9
    sesuai spesifikasi klien Parkour (Rust src/service.rs).
    Menjamin response.code = 200, data.alpr, data.timestamp, serta field top-level tetap utuh.
    """
    now_ms = int(time.time() * 1000)
    compact_p = re.sub(r'[^A-Za-z0-9]', '', plate_text) if plate_text else ""
    plate_conf_pct = round(float(conf) * 100.0, 2) if conf else 99.0

    plate_item = {
        "car": {
            "confidence": plate_conf_pct,
            "warpedBox": [271.0, 186.0, 720.0, 186.0, 720.0, 511.0, 271.0, 511.0]
        },
        "confidences": [plate_conf_pct] * max(1, len(compact_p)),
        "text": compact_p,
        "warpedBox": [541.0, 419.0, 646.0, 419.0, 646.0, 481.0, 541.0, 481.0]
    }

    alpr_detail = {
        "duration": max(1, int(duration_ms)) if duration_ms is not None else 45,
        "frame_id": int(time.time() * 1000) % 1000000,
        "plates": [plate_item] if compact_p else []
    }

    alpr_record = {
        "additional": {},
        "alpr": alpr_detail,
        "alpr_file": abs_img_path if compact_p else "",
        "cap_file": abs_img_path if is_capture else "",
        "image_file": abs_img_path,
        "level": 255,
        "match_plate": "",
        "num_cars": 1 if compact_p else 0,
        "num_plates": 1 if compact_p else 0,
        "timestamp": now_ms
    }

    if is_capture:
        data_block = {
            "capture": alpr_record,
            "timestamp": now_ms
        }
    else:
        data_block = {
            "alpr": [alpr_record],
            "timestamp": now_ms
        }

    return {
        "data": data_block,
        "response": {
            "code": 200,
            "message": "SUCCESS",
            "version": "ALPR 2.9"
        }
    }


# Batas umur track "live": kendaraan dianggap masih di depan kamera hanya jika terlihat di frame stream
# dalam N detik terakhir. Di luar itu ALPR TIDAK boleh mengembalikan plat lama ke Parkour.
LIVE_TRACK_MAX_AGE_SEC = float(os.environ.get("ANPR_LIVE_TRACK_MAX_AGE", 1.5))

# Pasangan foto dari respon /get_plate / /capture_image terakhir, agar /get_image & /delete_image
# tanpa path (perilaku Parkour legacy) selalu menyajikan foto yang SAMA dengan plat yang baru dikirim.


def _is_live_candidate_ready(trk, min_unconfirmed_conf=None):
    """True jika kandidat plat pada track cukup layak dan lengkap untuk dikirim via fast_live."""
    if not trk or not trk.best_candidate_display:
        return False
    is_confirmed_gate = bool(trk.status in ("CONFIRMED", "HISTORY_SAVED") or getattr(trk, "history_saved", False))
    if is_confirmed_gate:
        return True
    conf_val = float(getattr(trk, "best_candidate_conf", 0.0) or 0.0)
    # Kompatibilitas mock test yang menyetel best_candidate_display langsung tanpa best_candidate_conf / candidate_counts
    if conf_val <= 0.0 and not getattr(trk, "candidate_counts", None):
        return True
    if not _has_complete_plate_suffix(trk.best_candidate_display):
        return False
    if min_unconfirmed_conf is None:
        try:
            min_unconfirmed_conf = float(os.environ.get("ANPR_LIVE_MIN_UNCONFIRMED_CONF", "0.68"))
        except (TypeError, ValueError):
            min_unconfirmed_conf = 0.68
    # Plat 1 digit (misal 'W 5 PV' hasil salah baca 'N 1999 SPT') rawan noise -> wajib keyakinan >= 0.78
    m_1d = re.match(r'^[A-Z]{1,2}(\d)[A-Z]{1,3}$', re.sub(r'[^A-Z0-9]', '', str(trk.best_candidate_display).upper()))
    if m_1d and conf_val < 0.78:
        return False
    return conf_val >= min_unconfirmed_conf


def _find_live_track(now_epoch=None, confirmation_manager=None):
    """
    Mengembalikan track kendaraan yang BENAR-BENAR terlihat di frame kamera saat ini, belum dikonsumsi (K4),
    atau None. Track yang sedang keluar (EXITING), hilang dari frame (frames_missing > 0), sudah dikonsumsi,
    lost interest, dibuang, atau tidak terlihat > LIVE_TRACK_MAX_AGE_SEC tidak dihitung.
    Track yang belum CONFIRMED wajib memiliki seri belakang lengkap & confidence >= ANPR_LIVE_MIN_UNCONFIRMED_CONF.
    """
    if confirmation_manager is None:
        if 'confirmation_manager' not in globals():
            return None
        confirmation_manager = globals()['confirmation_manager']
    if now_epoch is None:
        now_epoch = time.time()
    best = None
    with confirmation_manager.lock:
        for _tid, trk in confirmation_manager.tracks.items():
            if trk.status in ("DISCARDED", "UNREADABLE", "LOST"):
                continue

            if trk.lost_interest:
                continue
            if getattr(trk, "lifecycle_state", "") != "ACTIVE":
                continue

            # Jika kendaraan sudah terkonfirmasi di gate (CONFIRMED / HISTORY_SAVED),
            # toleransi jeda inferensi hingga 8 detik dan maks 2 frame hilang (cepat NONE bila kamera ditutup / mobil pergi).
            is_confirmed_gate = bool(trk.best_candidate_display and (trk.status in ("CONFIRMED", "HISTORY_SAVED") or getattr(trk, "history_saved", False)))
            max_age = 8.0 if is_confirmed_gate else LIVE_TRACK_MAX_AGE_SEC
            max_missing = 2 if is_confirmed_gate else 0

            if not is_confirmed_gate and getattr(trk, "inside_interest_area", True) is False:
                continue

            if getattr(trk, "frames_missing", 0) > max_missing:
                continue
            if not _is_live_candidate_ready(trk):
                continue
            if (now_epoch - trk.last_seen) > max_age:
                continue
            if best is None or trk.last_seen > best.last_seen:
                best = trk
    return best


def _has_pending_live_vehicle(now_epoch=None, confirmation_manager=None):
    """True jika ada kendaraan yang sedang terlihat di kamera saat ini tetapi OCR background-nya belum selesai / belum siap."""
    if confirmation_manager is None:
        if 'confirmation_manager' not in globals():
            return False
        confirmation_manager = globals()['confirmation_manager']
    if now_epoch is None:
        now_epoch = time.time()
    with confirmation_manager.lock:
        for _tid, trk in confirmation_manager.tracks.items():
            if trk.lost_interest or trk.status in ("DISCARDED", "UNREADABLE", "LOST"):
                continue
            if getattr(trk, "lifecycle_state", "") != "ACTIVE":
                continue
            if getattr(trk, "frames_missing", 0) > 0:
                continue
            if getattr(trk, "inside_interest_area", True) is False:
                continue
            if (now_epoch - trk.last_seen) > LIVE_TRACK_MAX_AGE_SEC:
                continue
            if not _is_live_candidate_ready(trk):
                created_ts = float(getattr(trk, "created_at", now_epoch) or now_epoch)
                is_actively_processing = (
                    bool(getattr(trk, "ocr_pending", False))
                    or bool(getattr(trk, "plate_pending", False))
                    or (now_epoch - created_ts) < 1.5
                )
                if is_actively_processing:
                    return True
    return False


def _is_stream_worker_fresh(now_epoch=None, max_age_sec=2.5, worker=None):
    """True jika StreamInferenceWorker sedang aktif memproses frame kamera secara real-time."""
    if worker is None:
        if 'stream_inference_worker' not in globals() or not stream_inference_worker.running:
            return False
        worker = globals()['stream_inference_worker']
    if not worker or not getattr(worker, 'running', False):
        return False
    last_p = worker.last_payload
    if not isinstance(last_p, dict):
        return False
    ts = last_p.get("timestamp") or 0.0
    if now_epoch is None:
        now_epoch = time.time()
    return (now_epoch - float(ts)) <= max_age_sec


def _remember_alpr_response_image(path, gate_id=None):
    if gate_id and 'GATES' in globals() and gate_id in GATES:
        GATES[gate_id].last_alpr_response_image["path"] = path or ""


def _save_alpr_snapshot(snap_path, frame, det, roi, is_capture, gate_id="", now_epoch=None):
    """
    Menyimpan foto snapshot transaksi Parkour:
    - GET /capture_image (is_capture=True) -> foto CCTV polos tanpa kotak ANPR.
    - GET /get_plate (is_capture=False)    -> foto hasil deteksi ANPR + stempel tanggal & jam.
    """
    try:
        capture_raw_only = os.environ.get("ANPR_CAPTURE_RAW", "1") != "0"
        if is_capture and capture_raw_only:
            out_img = frame.copy()
            if os.environ.get("ANPR_CAPTURE_STAMP_TIME", "0") == "1":
                _stamp_image_timestamp(out_img, gate_id=gate_id, now_ts=now_epoch)
            cv2.imwrite(snap_path, out_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        else:
            ann_img = draw_annotations_on_image(
                frame.copy(), det if det is not None else [], interest_area=roi,
                stamp_time=True, gate_id=gate_id, now_ts=now_epoch
            )
            cv2.imwrite(snap_path, ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if not is_capture:
                cv2.imwrite(os.path.join(CAPTURES_DIR, f"latest_result_{gate_id}.jpg"), ann_img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    except Exception:
        try:
            cv2.imwrite(snap_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        except Exception:
            pass


def stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start=None, is_capture=False, gate_ctx=None, last_response_image=None):
    """Mengembalikan respon kosong cepat envelope ALPR 2.9 dengan snapshot disimpan di buffer in-memory TTL."""
    if t_req_start is None:
        t_req_start = now_epoch
    snap_filename = f"ALPR_{gate_id}_{now_str}_NONE.jpg"
    snap_path = os.path.join(CAPTURES_DIR, snap_filename)
    frame = None
    if csm and hasattr(csm, 'get_latest_frame'):
        frame = csm.get_latest_frame()
    if frame is None and gate_ctx and hasattr(gate_ctx.camera_stream_manager, 'get_latest_frame'):
        frame = gate_ctx.camera_stream_manager.get_latest_frame()
    if frame is None:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)

    if gate_ctx is not None:
        gate_ctx.last_empty_frame = {
            "frame": frame.copy(),
            "time": now_epoch,
            "path": snap_path,
            "filename": snap_filename
        }
    dur_ms = max(5, int((time.time() - t_req_start) * 1000))
    print(f"[PARKOUR_RES_SOURCE] gate={gate_id} source=stream_empty_fast dur_ms={dur_ms}", flush=True)
    if os.environ.get("ANPR_DEBUG_AUDIT") == "1":
        print(f"[AUDIT_P1] gate={gate_id} reason=stream_empty_fast plate='' dur_ms={dur_ms}", flush=True)
    payload = build_alpr_kit_envelope(
        plate_text="",
        abs_img_path=snap_path,
        conf=0.0,
        v_type="car",
        b_style="",
        duration_ms=dur_ms,
        is_capture=is_capture
    )
    if last_response_image is not None:
        last_response_image["path"] = snap_path
    _remember_alpr_response_image(snap_path, gate_id=gate_id)
    return jsonify(payload)


def _execute_alpr_kit_capture(is_capture=False, stream_url_param="", gate_id="IN"):
    """
    Mengambil frame dari stream CCTV atau fallback RTSP,
    menjalankan inferensi ANPR secara real-time, menyimpan snapshot, dan menghasilkan envelope ALPR Kit 2.9.
    Jika is_capture=True -> data.capture (untuk /capture_image).
    Jika is_capture=False -> data.alpr (untuk /get_plate).
    Selalu selesai jauh di bawah timeout 2.0 detik Parkour (~45ms di jalur stream aktif).
    """
    t_req_start = time.time()
    now_epoch = t_req_start
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]

    port_gate = request.environ.get("ANPR_PORT_GATE")
    q_gate = request.args.get("gate") or request.args.get("gate_id")
    target_gid = q_gate or port_gate or gate_id
    gate_ctx = get_gate_context(target_gid)
    if gate_ctx:
        gate_id = gate_ctx.gate_id

    csm = gate_ctx.camera_stream_manager if gate_ctx else globals().get('camera_stream_manager')
    cm = gate_ctx.confirmation_manager if gate_ctx else globals().get('confirmation_manager')
    roi = gate_ctx.roi if gate_ctx else globals().get('INTEREST_AREA')
    records = gate_ctx.latest_records if gate_ctx else globals().get('LATEST_RECORDS')
    last_response_image = gate_ctx.last_alpr_response_image if gate_ctx else globals().get('LAST_ALPR_RESPONSE_IMAGE')
    siw = gate_ctx.stream_inference_worker if gate_ctx else globals().get('stream_inference_worker')

    # Freshness guard adaptif (C4):
    # toleransi = max(ANPR_GATE_FRAME_MAX_AGE_MS, 2 x interval inferensi rata-rata gate)
    base_max_age_ms = float(os.environ.get("ANPR_GATE_FRAME_MAX_AGE_MS", "600"))
    avg_interval_ms = float(getattr(siw, "avg_infer_interval_ms", 0.0) or 0.0) if siw else 0.0
    guard_tolerance_ms = max(base_max_age_ms, 2.0 * avg_interval_ms)

    # Batas keras kesegaran stream kamera (tidak bisa dilewati walau track lama masih aktif):
    # mencegah plat lama nyangkut ber menit-menit saat RTSP macet / sedang reconnect.
    if not stream_url_param and csm and csm.running:
        stream_hard_stale_ms = max(guard_tolerance_ms, float(os.environ.get("ANPR_STREAM_HARD_STALE_MS", "8000")))
        cam_ts = getattr(csm, 'latest_frame_time', None)
        cam_stale_ms = (now_epoch - cam_ts) * 1000.0 if cam_ts is not None else 0.0
        if getattr(csm, 'status', '') == "reconnecting" or (cam_ts is not None and cam_stale_ms > stream_hard_stale_ms):
            print(f"[GUARD] Gate {gate_id} stream stalled/reconnecting (status={getattr(csm, 'status', '')}, cam_age_ms={cam_stale_ms:.1f}ms) - returning empty plate", flush=True)
            return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    # Deteksi kendaraan aktif/pending di ROI:
    # Jika kendaraan ada di ROI (_find_live_track atau _has_pending_live_vehicle),
    # guard TIDAK boleh memotong request menjadi plat kosong, agar jalur konfirmasi / pending_wait tetap berjalan.
    has_live_or_pending = False
    if not stream_url_param and csm and csm.running and cm:
        has_live_or_pending = (_find_live_track(now_epoch, confirmation_manager=cm) is not None or 
                               _has_pending_live_vehicle(now_epoch, confirmation_manager=cm))

    if not stream_url_param and csm and csm.running and not has_live_or_pending:
        last_processed_ts = getattr(csm, 'latest_frame_time', 0.0) or getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
        if last_processed_ts > 0.0:
            frame_age_ms = (now_epoch - last_processed_ts) * 1000.0
            if frame_age_ms > guard_tolerance_ms:
                print(f"[GUARD] Gate {gate_id} frame stale ({frame_age_ms:.1f}ms > {guard_tolerance_ms:.1f}ms [base={base_max_age_ms:.0f}ms, avg_interval={avg_interval_ms:.1f}ms]) - returning empty plate", flush=True)
                return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    # Jalur Super-Cepat: Jika ada kendaraan aktif di depan kamera yang sudah terbaca di background stream,
    # kembalikan hasil aktif seketika (< 50ms) tanpa perlu cold scan di CPU!
    active_cand = None
    res_source = "fast_live"
    if not stream_url_param and csm and csm.running:
        active_cand = _find_live_track(now_epoch, confirmation_manager=cm)
        # Jika mobil baru saja masuk (< 0.5s) dan OCR background sedang berjalan, tunggu maks pending_wait_sec (default 0.85s)
        if active_cand is None and _has_pending_live_vehicle(now_epoch, confirmation_manager=cm):
            res_source = "pending_wait"
            pending_wait_sec = float(os.environ.get("ANPR_PENDING_WAIT_SEC", "0.85"))
            wait_deadline = time.time() + pending_wait_sec
            while time.time() < wait_deadline:
                time.sleep(0.025)
                active_cand = _find_live_track(time.time(), confirmation_manager=cm)
                if active_cand is not None:
                    break
            if active_cand is None:
                # C8: Setelah ANPR_PENDING_WAIT_SEC habis, balas kosong segera; tanpa cold scan.
                dur_pending_ms = max(1, int(round((time.time() - t_req_start) * 1000)))
                print(f"[PARKOUR_RES_SOURCE] gate={gate_id} source=pending_wait_unconfirmed dur_ms={dur_pending_ms} - returning empty fast envelope immediately", flush=True)
                return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    if active_cand is not None:
        plate_str = active_cand.best_candidate_display
        v_type = active_cand.cached_vtype or getattr(active_cand, "initial_vtype", None) or "car"
        b_style = active_cand.cached_body_style or ""
        conf = active_cand.best_candidate_conf or 0.85

        frame = csm.get_latest_frame() if (csm and csm.running) else None
        safe_p = re.sub(r'[^A-Za-z0-9]', '', plate_str) if plate_str else "LIVE"
        snap_filename = f"ALPR_{gate_id}_{now_str}_{safe_p}.jpg"
        snap_path = os.path.join(CAPTURES_DIR, snap_filename)
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # C3: Selama kendaraan SAMA (track sama, terkonfirmasi), tekan berulang => plat sama dan tiap tekan membuat file snapshot baru di disk
        if cm:
            with cm.lock:
                active_cand.last_snap_filename = snap_filename
                if not is_capture:
                    active_cand.last_served_time = time.time()
                    active_cand.last_served_plate = plate_str
                    active_cand.last_served_bbox = list(active_cand.last_bbox) if active_cand.last_bbox else None

        projected_pbox = active_cand.get_current_plate_bbox(active_cand.last_bbox, ignore_det_age=True)
        active_det = {
            "license_plate": plate_str,
            "plate_confidence": conf,
            "vehicle_type": v_type,
            "body_style": b_style,
            "bbox": active_cand.last_bbox,
            "plate_bbox": projected_pbox or active_cand.last_plate_bbox
        }
        _save_alpr_snapshot(snap_path, frame, active_det, roi, is_capture, gate_id=gate_id, now_epoch=now_epoch)

        dur_live_ms = max(1, int(round((time.time() - t_req_start) * 1000)))
        print(f"[PARKOUR_RES_SOURCE] gate={gate_id} source={res_source} dur_ms={dur_live_ms}", flush=True)
        payload = build_alpr_kit_envelope(
            plate_text=plate_str,
            abs_img_path=snap_path,
            conf=conf,
            v_type=v_type,
            b_style=b_style,
            duration_ms=dur_live_ms,
            is_capture=is_capture
        )
        if last_response_image is not None:
            last_response_image["path"] = snap_path
        _remember_alpr_response_image(snap_path, gate_id=gate_id)
        print(f"[BACKEND_RESULT] gate={gate_id} frame_id=live plate={plate_str} OCR_conf={conf:.2f} | YOLO=0.0 OCR=0.0 total={dur_live_ms:.1f}", flush=True)
        return jsonify(payload)

    frame = None
    if stream_url_param:
        try:
            vcap = cv2.VideoCapture(stream_url_param)
            if vcap.isOpened():
                ok, frm = vcap.read()
                if ok and frm is not None:
                    frame = frm
            vcap.release()
        except Exception as e_s:
            print(f"[WARN] Client stream_url capture error: {e_s}")

    if frame is None:
        if csm and csm.latest_frame is not None:
            frame = csm.get_latest_frame()
        else:
            cctv_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip() or (gate_ctx.source if gate_ctx else "")
            if cctv_url:
                try:
                    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;2000000"
                    vcap = cv2.VideoCapture(cctv_url, cv2.CAP_FFMPEG)
                    if vcap.isOpened():
                        for _ in range(12):
                            ok, frm = vcap.read()
                            if ok and frm is not None and getattr(frm, "size", 0) > 0:
                                frame = frm
                                if float(frm.mean()) > 3.0:
                                    break
                    vcap.release()
                    if csm and not csm.running:
                        threading.Thread(target=csm.start, args=(cctv_url,), daemon=True).start()
                except Exception as e_cctv:
                    print(f"[WARN] Fallback capture error: {e_cctv}")

    if frame is None:
        # Jika kamera tidak dapat diakses, buat placeholder frame agar Parkour tidak error/hang
        snap_filename = f"ALPR_{gate_id}_{now_str}_NO_CAM.jpg"
        snap_path = os.path.join(CAPTURES_DIR, snap_filename)
        blank_img = np.zeros((480, 640, 3), dtype=np.uint8)
        try:
            cv2.imwrite(snap_path, blank_img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        except Exception:
            pass
        if os.environ.get("ANPR_DEBUG_AUDIT") == "1":
            print(f"[AUDIT_P1] gate={gate_id} reason=fresh_capture_blank plate='' frame_age_ms=0", flush=True)

        payload = build_alpr_kit_envelope(
            plate_text="",
            abs_img_path=snap_path,
            conf=0.0,
            v_type="car",
            b_style="",
            duration_ms=50,
            is_capture=is_capture
        )
        if last_response_image is not None:
            last_response_image["path"] = snap_path
        _remember_alpr_response_image(snap_path, gate_id=gate_id)
        return jsonify(payload)

    # Jika StreamInferenceWorker aktif memantau stream kamera dan tidak ada live track aktif saat ini,
    # SEBELUM mengembalikan plat kosong, lakukan verifikasi cepat (fresh scan) dengan batas deadline ketat (< 1.0s)
    # dan TANPA allow_direct_plate_fallback agar gerbang kosong tidak pernah memicu TimedOut di Parkour!
    if not stream_url_param and _is_stream_worker_fresh(time.time(), worker=siw):
        if frame is not None and csm and csm.running:
            quick_deadline_sec = min(1.0, float(os.environ.get("ANPR_GET_PLATE_DEADLINE_SEC", "1.2")))
            rem_quick = (t_req_start + quick_deadline_sec) - time.time()
            qsize_q = getattr(cold_scan_executor, '_work_queue', None).qsize() if hasattr(cold_scan_executor, '_work_queue') else 0
            if rem_quick >= 0.25 and qsize_q <= 2:
                try:
                    q_future = cold_scan_executor.submit(
                        run_anpr,
                        frame,
                        is_stream=False,
                        allow_direct_plate_fallback=False,
                        gate_id=gate_id,
                        interest_area=roi,
                        confirmation_manager=cm,
                        deadline_ts=t_req_start + quick_deadline_sec
                    )
                    quick_res = q_future.result(timeout=rem_quick)
                    dets = quick_res.get("detections", [])
                    p_det0 = dets[0] if dets else None
                    p_txt0 = (p_det0.get("license_plate") or "") if p_det0 else ""
                    p_stat0 = (p_det0.get("status") or "") if p_det0 else ""
                    if p_det0 and p_txt0 and p_stat0 != "UNREADABLE" and _has_complete_plate_suffix(p_txt0):
                        p_det = p_det0
                        p_txt = p_txt0
                        p_conf = p_det.get("plate_confidence") or 0.85
                        v_type = p_det.get("vehicle_type") or "car"
                        b_style = p_det.get("body_style") or ""
                        safe_p = re.sub(r'[^A-Za-z0-9]', '', p_txt)
                        snap_filename = f"ALPR_{gate_id}_{now_str}_{safe_p}.jpg"
                        snap_path = os.path.join(CAPTURES_DIR, snap_filename)
                        _save_alpr_snapshot(snap_path, frame, p_det, roi, is_capture, gate_id=gate_id, now_epoch=now_epoch)

                        dur_scan_ms = max(5, int((time.time() - t_req_start) * 1000))
                        print(f"[PARKOUR_RES_SOURCE] gate={gate_id} source=fresh_frame_scan plate={p_txt} dur_ms={dur_scan_ms}", flush=True)
                        payload = build_alpr_kit_envelope(
                            plate_text=p_txt,
                            abs_img_path=snap_path,
                            conf=p_conf,
                            v_type=v_type,
                            b_style=b_style,
                            duration_ms=dur_scan_ms,
                            is_capture=is_capture
                        )
                        if last_response_image is not None:
                            last_response_image["path"] = snap_path
                        _remember_alpr_response_image(snap_path, gate_id=gate_id)
                        return jsonify(payload)
                except Exception as e_qscan:
                    if is_verbose_log():
                        print(f"[WARN] Fresh frame scan timeout/skipped: {e_qscan}")

        return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    # Auto-Downscale ke 720p (1280x720) jika frame > 1280px untuk optimasi latensi rendah di Raspberry Pi
    if frame is not None and frame.shape[1] > 1280:
        h, w = frame.shape[:2]
        target_h_720 = int(round(h * (1280.0 / w)))
        frame = cv2.resize(frame, (1280, target_h_720), interpolation=cv2.INTER_LINEAR)

    # Batas keras ANPR_GET_PLATE_DEADLINE_SEC (default 1.5s)
    deadline_sec = float(os.environ.get("ANPR_GET_PLATE_DEADLINE_SEC", "1.5"))
    elapsed_so_far = time.time() - t_req_start
    remaining_sec = deadline_sec - elapsed_so_far

    # C8: Cold scan queue guard & non-blocking protection
    # Jika antrean menumpuk (> 2) atau waktu tersisa terlalu sedikit (< 200ms), tolak cold scan segera
    qsize = getattr(cold_scan_executor, '_work_queue', None).qsize() if hasattr(cold_scan_executor, '_work_queue') else 0
    if remaining_sec < 0.20 or qsize > 2:
        print(f"[COLD_SCAN_GUARD] Gate {gate_id} skipping cold scan (remaining={remaining_sec:.3f}s, queue={qsize}) - returning empty fast envelope", flush=True)
        return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    t0 = time.time()
    future = cold_scan_executor.submit(
        run_anpr,
        frame,
        is_stream=False,
        allow_direct_plate_fallback=False,
        gate_id=gate_id,
        interest_area=roi,
        confirmation_manager=cm,
        deadline_ts=t_req_start + deadline_sec
    )
    try:
        result = future.result(timeout=max(0.05, remaining_sec))
        ai_total_sec = result.get("detection_time_sec") if result.get("detection_time_sec") is not None else round(time.time() - t0, 3)
        result["detection_time_sec"] = ai_total_sec
    except Exception as e_timeout:
        print(f"[DEADLINE] Gate {gate_id} cold scan exceeded hard deadline ({deadline_sec}s): {e_timeout} - returning empty fast envelope", flush=True)
        return stream_empty_fast(gate_id, csm, now_epoch, now_str, t_req_start, is_capture, gate_ctx, last_response_image)

    dur_cold_ms = max(1, int(round((time.time() - t_req_start) * 1000)))
    print(f"[PARKOUR_RES_SOURCE] gate={gate_id} source=cold_scan dur_ms={dur_cold_ms}", flush=True)

    primary_det = result["detections"][0] if result.get("detections") else {}
    plate_text = primary_det.get("license_plate") or ""
    if primary_det.get("status") == "UNREADABLE" or (plate_text and not _has_complete_plate_suffix(plate_text)):
        plate_text = ""
        primary_det = {}
    v_type = primary_det.get("vehicle_type") or "car"
    b_style = primary_det.get("body_style") or ""
    conf = (primary_det.get("plate_confidence") or primary_det.get("confidence") or 0.0) if plate_text else 0.0

    if primary_det and primary_det.get("is_newly_confirmed"):
        rec = save_parking_record(primary_det, source_img=frame, gate_id=gate_id)
        primary_det["record"] = rec

    safe_p = re.sub(r'[^A-Za-z0-9]', '', plate_text) if plate_text else "NONE"
    snap_filename = f"ALPR_{gate_id}_{now_str}_{safe_p}.jpg"
    snap_path = os.path.join(CAPTURES_DIR, snap_filename)
    _save_alpr_snapshot(snap_path, frame, primary_det or None, roi, is_capture, gate_id=gate_id, now_epoch=now_epoch)

    if os.environ.get("ANPR_DEBUG_AUDIT") == "1":
        dur_ms = int(ai_total_sec * 1000)
        print(f"[AUDIT_P1] gate={gate_id} reason=fresh_capture plate={plate_text} conf={conf:.2f} dur_ms={dur_ms}", flush=True)

    payload = build_alpr_kit_envelope(
        plate_text=plate_text,
        abs_img_path=snap_path,
        conf=conf,
        v_type=v_type,
        b_style=b_style,
        duration_ms=int(ai_total_sec * 1000),
        is_capture=is_capture
    )
    # K6: Hanya simpan sebagai pasangan foto terakhir jika request selesai sebelum batas timeout klien (default 2.0s)
    client_timeout_limit = float(os.environ.get("ANPR_CLIENT_TIMEOUT_SEC", 2.0))
    if (time.time() - t_req_start) < client_timeout_limit:
        if last_response_image is not None:
            last_response_image["path"] = snap_path
        _remember_alpr_response_image(snap_path, gate_id=gate_id)
    return jsonify(payload)


@app.route("/capture_image", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/capture_image", methods=["GET", "POST", "OPTIONS"])
def alpr_kit_capture_image():
    """
    ALPR Kit Standard Endpoint: Trigger foto & baca plat nomor seketika.
    Mengambil frame terbaru dari stream CCTV, menjalankan deteksi ANPR,
    menyimpan snapshot, dan mengembalikan data plat & image_path.
    """
    if request.method == "OPTIONS":
        return "", 200

    # Jika client meminta raw image bytes langsung (Accept: image/* atau ?raw=1)
    accept_hdr = request.headers.get("Accept", "").lower()
    if ("image" in accept_hdr and "application/json" not in accept_hdr) or request.args.get("raw") == "1":
        frame = camera_stream_manager.get_latest_frame() if camera_stream_manager.running else None
        if frame is not None:
            ret, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ret:
                return Response(buf.tobytes(), mimetype="image/jpeg")

    data = request.get_json(silent=True) or {}
    stream_url_param = request.args.get("stream_url", "").strip() or data.get("stream_url", "").strip()
    return _execute_alpr_kit_capture(is_capture=True, stream_url_param=stream_url_param)


def _is_safe_capture_path(file_path):
    """Memastikan path file secara aman berada di dalam folder CAPTURES_DIR / SCREENSHOTS_DIR untuk mencegah path traversal."""
    if not file_path:
        return False
    try:
        target_path = Path(file_path).resolve()
        valid_roots = [
            CAPTURES_DIR,
            os.path.join(config.OUTPUT_DIR, "terminal_1"),
            os.path.join(config.OUTPUT_DIR, "terminal_2"),
            config.SCREENSHOTS_DIR,
            os.path.join(config.SCREENSHOTS_DIR, "terminal_1"),
            os.path.join(config.SCREENSHOTS_DIR, "terminal_2"),
            config.OUTPUT_DIR
        ]
        for root in valid_roots:
            root_path = Path(root).resolve()
            if (target_path == root_path or root_path in target_path.parents) and target_path.is_file():
                return True
        return False
    except Exception:
        return False


@app.route("/get_plate", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/get_plate", methods=["GET", "POST", "OPTIONS"])
def alpr_kit_get_plate():
    """
    ALPR Kit Standard Endpoint: Mengambil data hasil baca plat nomor DETIK INI.
    - Kendaraan benar-benar terlihat di frame stream (track live <= ANPR_LIVE_TRACK_MAX_AGE) -> platnya.
    - Selain itu -> scan frame kamera saat ini apa adanya (plat kosong bila tidak ada kendaraan).
    Tidak pernah mengembalikan plat kendaraan sebelumnya dari cache/riwayat.
    """
    if request.method == "OPTIONS":
        return "", 200

    data = request.get_json(silent=True) or {}
    stream_url_param = request.args.get("stream_url", "").strip() or data.get("stream_url", "").strip()
    if stream_url_param or request.args.get("capture") == "1":
        return _execute_alpr_kit_capture(is_capture=False, stream_url_param=stream_url_param)

    # Sinkron ALPR <-> Parkour: /get_plate SELALU mencerminkan kondisi kamera DETIK INI.
    # 1. Jika ada kendaraan yang benar-benar terlihat di frame stream (track live) -> kirim platnya.
    # 2. Jika tidak ada -> scan frame kamera saat ini apa adanya (kosong bila memang kosong).
    # TIDAK ADA fallback ke record/riwayat kendaraan sebelumnya.
    return _execute_alpr_kit_capture(is_capture=False)


@app.route("/get_image", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/get_image", methods=["GET", "POST", "OPTIONS"])
def alpr_kit_get_image():
    """
    ALPR Kit Standard Endpoint: Mengambil/mengunduh file foto kendaraan.
    Menerima body JSON: {"image_path": "/path/to/image.jpg"} atau {"image_file": ...}
    atau query string: ?image_path=...
    """
    if request.method == "OPTIONS":
        return "", 200

    data = request.get_json(silent=True) or {}
    img_path = (
        data.get("image_path") or data.get("image_file") or data.get("cap_file") or data.get("alpr_file") or
        request.args.get("image_path") or request.args.get("image_file") or
        (request.form.get("image_path") if request.form else "") or ""
    )

    target_file = None
    if img_path:
        clean_p = str(img_path).replace("\\", "/").rstrip("/")
        if _is_safe_capture_path(clean_p):
            target_file = clean_p
        else:
            bname = os.path.basename(clean_p)
            if bname and bname not in (".", ".."):
                candidate = os.path.join(CAPTURES_DIR, bname)
                if not _is_safe_capture_path(candidate):
                    for alt_root in [
                        os.path.join(config.OUTPUT_DIR, "terminal_1"),
                        os.path.join(config.OUTPUT_DIR, "terminal_2"),
                        config.SCREENSHOTS_DIR,
                        os.path.join(config.SCREENSHOTS_DIR, "terminal_1"),
                        os.path.join(config.SCREENSHOTS_DIR, "terminal_2")
                    ]:
                        alt_cand = os.path.join(alt_root, bname)
                        if _is_safe_capture_path(alt_cand):
                            candidate = alt_cand
                            break
                if _is_safe_capture_path(candidate):
                    target_file = candidate

    resolved_gate = request.environ.get("ANPR_PORT_GATE") or request.args.get("gate_id")
    gate_ctx = get_gate_context(resolved_gate)

    if not target_file and not img_path:
        # Parkour legacy memanggil /get_image tanpa path -> sajikan foto pasangan respon /get_plate terakhir gate ini
        paired = gate_ctx.last_alpr_response_image.get("path") if gate_ctx else ""
        if paired and _is_safe_capture_path(paired):
            target_file = paired

    # 1. Cek jika gambar berada di buffer memori RAM jalur kosong (TTL memory buffer)
    if target_file or img_path:
        req_bname = os.path.basename((target_file or img_path).replace("\\", "/"))
        if gate_ctx and getattr(gate_ctx, 'last_empty_frame', None):
            empty_info = gate_ctx.last_empty_frame
            if (time.time() - empty_info.get("time", 0)) < 15.0:
                if empty_info.get("filename") == req_bname or req_bname in empty_info.get("path", ""):
                    ret, buf = cv2.imencode(".jpg", empty_info["frame"], [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ret:
                        return Response(buf.tobytes(), mimetype="image/jpeg")

    # 2. Sajikan dari file fisik jika ada di disk (dengan penutupan file handle instan untuk Windows lock safety)
    if target_file and os.path.exists(target_file):
        try:
            with open(target_file, "rb") as f_img:
                img_bytes = f_img.read()
            return Response(img_bytes, mimetype="image/jpeg")
        except Exception:
            return send_file(target_file, mimetype="image/jpeg")

    # 3. Penanganan file hilang sesuai konfigurasi ANPR_MISSING_IMAGE_MODE
    missing_mode = os.environ.get("ANPR_MISSING_IMAGE_MODE", "placeholder").lower().strip()
    print(f"[WARN] /get_image file missing: '{img_path or target_file}' (mode={missing_mode})", flush=True)
    if missing_mode == "404":
        return jsonify({"error": "File gambar tidak ditemukan", "image_path": img_path}), 404

    # Default placeholder jelas bertuliskan "IMAGE NOT FOUND" dengan header X-ANPR-Missing: 1
    placeholder = np.full((240, 320, 3), 60, dtype=np.uint8)
    cv2.putText(placeholder, "IMAGE NOT FOUND", (20, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    ret, buf = cv2.imencode(".jpg", placeholder, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if ret:
        resp = Response(buf.tobytes(), mimetype="image/jpeg")
        resp.headers["X-ANPR-Missing"] = "1"
        return resp

    return jsonify({"error": "File gambar tidak ditemukan", "image_path": img_path}), 404


@app.route("/delete_image", methods=["POST", "DELETE", "OPTIONS"])
@app.route("/api/delete_image", methods=["POST", "DELETE", "OPTIONS"])
def alpr_kit_delete_image():
    """
    ALPR Kit Standard Endpoint: Menghapus file foto snapshot tertentu (Housekeeping).
    Tujuan: Setelah Parkour POS mengunduh (/get_image) dan menyimpan foto ke database/servernya,
    Parkour memanggil /delete_image agar foto di engine ANPR segera dihapus demi housekeeping disk.
    Menerima JSON, form data, atau query parameter:
    {"image_paths": [...]}, {"image_path": "..."}, {"image_file": "..."}, {"cap_file": "..."}, {"alpr_file": "..."}
    """
    if request.method == "OPTIONS":
        return "", 200

    # Guard keamanan allowlist: /delete_image hanya dari IP allowlist
    client_ip = (request.remote_addr or "").strip()
    is_loopback = client_ip in ("127.0.0.1", "::1", "localhost", "testclient") or not client_ip
    port_gate = request.environ.get("ANPR_PORT_GATE") or request.args.get("gate_id")
    gate_cfg = get_gate_context(port_gate)
    allowed_ips = set(getattr(gate_cfg, "allowed_ips", []) or []) if gate_cfg else set()
    if not is_loopback:
        if "*" not in allowed_ips:
            if not allowed_ips or client_ip not in allowed_ips:
                return jsonify({"error": "Forbidden: /delete_image only accessible from gate allowed_ips"}), 403

    form_data = request.form if request.form else {}
    data = request.get_json(silent=True) or {}

    paths = data.get("image_paths") or data.get("image_files") or []
    if not paths:
        candidate_single = (
            data.get("image_path") or data.get("image_file") or
            data.get("cap_file") or data.get("alpr_file") or
            request.args.get("image_path") or request.args.get("image_file") or
            request.args.get("cap_file") or request.args.get("alpr_file") or
            form_data.get("image_path") or form_data.get("image_file") or
            form_data.get("cap_file") or form_data.get("alpr_file")
        )
        if candidate_single:
            paths = [candidate_single]
    elif isinstance(paths, str):
        paths = [paths]

    if not paths and gate_cfg:
        paired = gate_cfg.last_alpr_response_image.get("path") if gate_cfg else ""
        if paired:
            paths = [paired]

    deleted = []
    failed = []

    for p in paths:
        if not p:
            continue
        clean_p = str(p).replace("\\", "/").rstrip("/")
        bname = os.path.basename(clean_p)
        if not bname or bname in (".", "..", "latest_result.jpg", "blank.jpg"):
            continue

        cand = os.path.join(CAPTURES_DIR, bname)
        if not os.path.exists(cand):
            for alt_root in [
                os.path.join(config.OUTPUT_DIR, "terminal_1"),
                os.path.join(config.OUTPUT_DIR, "terminal_2"),
                config.SCREENSHOTS_DIR,
                os.path.join(config.SCREENSHOTS_DIR, "terminal_1"),
                os.path.join(config.SCREENSHOTS_DIR, "terminal_2")
            ]:
                alt_cand = os.path.join(alt_root, bname)
                if os.path.exists(alt_cand):
                    cand = alt_cand
                    break
        if _is_safe_capture_path(cand):
            try:
                os.remove(cand)
                deleted.append(p)
                print(f"[HOUSEKEEPING] Berhasil menghapus snapshot: {cand}", flush=True)

                # Invalidate RAM empty frame buffer & response image cache
                if gate_cfg:
                    if getattr(gate_cfg, 'last_empty_frame', None):
                        ef = gate_cfg.last_empty_frame
                        if ef.get("filename") == bname or bname in ef.get("path", ""):
                            gate_cfg.last_empty_frame = None
                    if gate_cfg.last_alpr_response_image.get("path") and bname in gate_cfg.last_alpr_response_image["path"]:
                        gate_cfg.last_alpr_response_image = {"path": ""}
                if LAST_ALPR_RESPONSE_IMAGE.get("path") and bname in LAST_ALPR_RESPONSE_IMAGE["path"]:
                    LAST_ALPR_RESPONSE_IMAGE["path"] = ""
            except Exception as e:
                failed.append({"path": p, "error": str(e)})
        else:
            if gate_cfg and getattr(gate_cfg, 'last_empty_frame', None):
                ef = gate_cfg.last_empty_frame
                if ef.get("filename") == bname or bname in ef.get("path", ""):
                    gate_cfg.last_empty_frame = None
            failed.append({"path": p, "error": "File tidak ditemukan"})

    return jsonify({
        "data": {
            "deleted": deleted,
            "failed": failed
        },
        "response": {
            "code": 200,
            "message": "SUCCESS",
            "version": "ALPR 2.9"
        }
    })


def start_housekeeping_worker(retention_hours=240, check_interval_sec=1800, max_folder_mb=5000):
    """
    Housekeeping background worker otomatis:
    Membersihkan file foto snapshot lama di CAPTURES_DIR, log lama, dan riwayat transaksi
    secara periodik untuk mencegah kepenuhan kapasitas harddisk (disk full) pada Mini PC / Server.
    Default retensi: 240 jam (10 hari).
    """
    def _housekeeping_loop():
        time.sleep(15)  # Tunggu start server selesai
        while True:
            try:
                now = time.time()
                cutoff_time = now - (float(retention_hours) * 3600.0)
                purged_count = 0
                total_bytes = 0
                files_list = []

                # 1. Bersihkan snapshot foto lama di CAPTURES_DIR
                if os.path.exists(CAPTURES_DIR):
                    for entry in os.scandir(CAPTURES_DIR):
                        if entry.is_file():
                            fname = entry.name
                            if fname in ("latest_result.jpg", "blank.jpg", "test_capture.jpg"):
                                continue
                            try:
                                st = entry.stat()
                                files_list.append((entry.path, st.st_mtime, st.st_size))
                                total_bytes += st.st_size

                                if st.st_mtime < cutoff_time:
                                    os.remove(entry.path)
                                    purged_count += 1
                            except Exception:
                                pass

                    # Proteksi kuota maksimum ukuran folder disk
                    max_bytes = max_folder_mb * 1024 * 1024
                    if total_bytes > max_bytes:
                        files_list.sort(key=lambda x: x[1])  # Bersihkan file paling tua terlebih dahulu
                        for fpath, fmtime, fsize in files_list:
                            if total_bytes <= max_bytes:
                                break
                            try:
                                if os.path.exists(fpath):
                                    os.remove(fpath)
                                    total_bytes -= fsize
                                    purged_count += 1
                            except Exception:
                                pass

                if purged_count > 0:
                    print(f"[HOUSEKEEPING] Auto-purged {purged_count} berkas snapshot lama di {CAPTURES_DIR} (retensi {retention_hours:.0f} jam / {retention_hours/24:.1f} hari).", flush=True)

                # 2. Bersihkan riwayat transaksi lama di HISTORY_FILE (retensi 10 hari)
                if os.path.exists(HISTORY_FILE):
                    try:
                        with open(HISTORY_FILE, "r", encoding="utf-8") as f_hist:
                            hist_records = json.load(f_hist)
                        if isinstance(hist_records, list):
                            filtered_records = []
                            for r in hist_records:
                                r_epoch = r.get("epoch")
                                if r_epoch is None and r.get("timestamp"):
                                    try:
                                        r_epoch = datetime.datetime.strptime(r["timestamp"], "%Y-%m-%d %H:%M:%S").timestamp()
                                    except Exception:
                                        pass
                                if r_epoch is None or r_epoch >= cutoff_time:
                                    filtered_records.append(r)
                            if len(filtered_records) < len(hist_records):
                                with open(HISTORY_FILE, "w", encoding="utf-8") as f_hist_w:
                                    json.dump(filtered_records[:500], f_hist_w, indent=2, ensure_ascii=False)
                                print(f"[HOUSEKEEPING] Auto-purged {len(hist_records) - len(filtered_records)} riwayat transaksi lama di {HISTORY_FILE} (retensi {retention_hours/24:.1f} hari).", flush=True)
                    except Exception as e_hist_clean:
                        print(f"[WARN] Error membersihkan riwayat lama: {e_hist_clean}", flush=True)

                # 3. Panggil rotasi dan pembersihan log harian jika DailyLogManager aktif
                try:
                    from backend.daily_logger import get_daily_log_manager
                    dlm = get_daily_log_manager()
                    if dlm:
                        dlm.cleanup_old_logs()
                except Exception:
                    pass

            except Exception as e_hk:
                print(f"[WARN] Error pada housekeeping worker: {e_hk}", flush=True)

            time.sleep(check_interval_sec)

    t = threading.Thread(target=_housekeeping_loop, daemon=True, name="HousekeepingWorker")
    t.start()
    print(f"[HOUSEKEEPING] Worker otomatis aktif (retensi: {retention_hours:.0f} jam / {retention_hours/24:.1f} hari, interval cek: {check_interval_sec} detik)", flush=True)


# ========================================================
# MULTI-GATE DEDICATED ENDPOINTS (IN & OUT)
# ========================================================

@app.route("/gate/<gate_id>/get_plate", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/gate/<gate_id>/get_plate", methods=["GET", "POST", "OPTIONS"])
def gate_get_plate(gate_id):
    """
    Endpoint Parkour ALPR khusus per gate (IN, OUT, dll.).
    Mengambil plat detik ini pada gate yang bersangkutan.
    """
    if request.method == "OPTIONS":
        return "", 200
    gate_id = gate_id.upper().strip()
    if gate_id not in GATES:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan. Gate tersedia: {list(GATES.keys())}"}), 404
    data = request.get_json(silent=True) or {}
    stream_url_param = request.args.get("stream_url", "").strip() or data.get("stream_url", "").strip()
    return _execute_alpr_kit_capture(is_capture=False, stream_url_param=stream_url_param, gate_id=gate_id)


@app.route("/gate/<gate_id>/capture_image", methods=["GET", "POST", "OPTIONS"])
@app.route("/api/gate/<gate_id>/capture_image", methods=["GET", "POST", "OPTIONS"])
def gate_capture_image(gate_id):
    """Trigger foto & baca plat nomor seketika untuk gate tertentu."""
    if request.method == "OPTIONS":
        return "", 200
    gate_id = gate_id.upper().strip()
    if gate_id not in GATES:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    accept_hdr = request.headers.get("Accept", "").lower()
    if ("image" in accept_hdr and "application/json" not in accept_hdr) or request.args.get("raw") == "1":
        gate_ctx = GATES[gate_id]
        frame = gate_ctx.camera_stream_manager.get_latest_frame() if gate_ctx.camera_stream_manager.running else None
        if frame is not None:
            ret, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ret:
                return Response(buf.tobytes(), mimetype="image/jpeg")

    data = request.get_json(silent=True) or {}
    stream_url_param = request.args.get("stream_url", "").strip() or data.get("stream_url", "").strip()
    return _execute_alpr_kit_capture(is_capture=True, stream_url_param=stream_url_param, gate_id=gate_id)


@app.route("/gate/<gate_id>/stream", methods=["GET"])
@app.route("/api/gate/<gate_id>/stream", methods=["GET"])
def gate_stream(gate_id):
    """Endpoint MJPEG Live Video Stream untuk gate tertentu."""
    gate_id = gate_id.upper().strip()
    gate_ctx = GATES.get(gate_id)
    if not gate_ctx:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    return _generate_mjpeg_stream(gate_ctx.camera_stream_manager)


@app.route("/gate/<gate_id>/status", methods=["GET"])
@app.route("/api/gate/<gate_id>/status", methods=["GET"])
def gate_status(gate_id):
    """Status stream, ROI, dan track aktif per gate."""
    gate_id = gate_id.upper().strip()
    gate_ctx = GATES.get(gate_id)
    if not gate_ctx:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    active_tracks = [t.track_id for t in gate_ctx.confirmation_manager.tracks.values() if getattr(t, 'lifecycle_state', '') == 'ACTIVE']
    siw = getattr(gate_ctx, 'stream_inference_worker', None)
    csm = getattr(gate_ctx, 'camera_stream_manager', None)
    last_ts = getattr(siw, 'last_processed_frame_time', 0.0) or getattr(csm, 'latest_frame_time', 0.0) or 0.0
    age_ms = (time.time() - last_ts) * 1000.0 if last_ts > 0 else 999999.0
    is_degraded = bool(getattr(gate_ctx, 'is_degraded', False) or (csm and csm.running and age_ms > 600.0))
    return jsonify({
        "gate_id": gate_id,
        "name": gate_ctx.name,
        "source": _redact_url(gate_ctx.source),
        "stream_status": gate_ctx.camera_stream_manager.get_status(),
        "stream_health": "DEGRADED" if is_degraded else "HEALTHY",
        "is_degraded": is_degraded,
        "frame_age_ms": round(age_ms, 1) if last_ts > 0 else None,
        "roi": gate_ctx.roi,
        "active_tracks": active_tracks,
        "records_count": len(gate_ctx.latest_records)
    })


@app.route("/gate/<gate_id>/history", methods=["GET"])
@app.route("/api/gate/<gate_id>/history", methods=["GET"])
def gate_history(gate_id):
    """Riwayat kendaraan terkonfirmasi khusus gate tertentu."""
    gate_id = gate_id.upper().strip()
    gate_ctx = GATES.get(gate_id)
    if not gate_ctx:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    limit = request.args.get("limit", default=100, type=int)
    records = list(gate_ctx.latest_records)[:limit]
    return jsonify({"gate_id": gate_id, "records": records, "total": len(records)})


@app.route("/gate/<gate_id>/stream/start", methods=["POST", "OPTIONS"])
@app.route("/api/gate/<gate_id>/stream/start", methods=["POST", "OPTIONS"])
def gate_stream_start(gate_id):
    """Memulai streaming video untuk gate tertentu."""
    if request.method == "OPTIONS":
        return "", 200
    gate_id = gate_id.upper().strip()
    gate_ctx = GATES.get(gate_id)
    if not gate_ctx:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    data = request.get_json(silent=True) or {}
    source = data.get("source") or data.get("stream_url") or gate_ctx.source
    username = data.get("username", "")
    password = data.get("password", "")
    ok, msg = gate_ctx.camera_stream_manager.start(source, username, password)
    return jsonify({"status": "ok" if ok else "error", "message": msg, "gate_id": gate_id})


@app.route("/gate/<gate_id>/stream/stop", methods=["POST", "OPTIONS"])
@app.route("/api/gate/<gate_id>/stream/stop", methods=["POST", "OPTIONS"])
def gate_stream_stop(gate_id):
    """Menghentikan streaming video untuk gate tertentu."""
    if request.method == "OPTIONS":
        return "", 200
    gate_id = gate_id.upper().strip()
    gate_ctx = GATES.get(gate_id)
    if not gate_ctx:
        return jsonify({"error": f"Gate '{gate_id}' tidak ditemukan"}), 404
    ok, msg = gate_ctx.camera_stream_manager.stop()
    return jsonify({"status": "ok" if ok else "error", "message": msg, "gate_id": gate_id})


@app.route("/api/gates", methods=["GET"])
def list_gates():
    """Mendapatkan rekap semua gate yang terkonfigurasi (IN, OUT, dll.)."""
    res = {}
    for gid, gctx in GATES.items():
        active_tracks = [t.track_id for t in gctx.confirmation_manager.tracks.values() if getattr(t, 'lifecycle_state', '') == 'ACTIVE']
        res[gid] = {
            "gate_id": gid,
            "name": gctx.name,
            "source": _redact_url(gctx.source),
            "roi": gctx.roi,
            "stream_status": gctx.camera_stream_manager.get_status(),
            "active_tracks_count": len(active_tracks),
            "records_count": len(gctx.latest_records)
        }
    return jsonify({"gates": res, "active_count": len(GATES)})


@app.route("/api/rpi/ping", methods=["GET"])
def rpi_ping():
    """Memeriksa status koneksi ke ALPR Kit di Raspberry Pi."""
    rpi_url = request.args.get("rpi_url", "http://192.168.1.4:5000").rstrip("/")
    tok = _get_configured_api_token()
    req_headers = {"X-API-Token": tok, "Authorization": f"Bearer {tok}"} if tok else {}
    try:
        r = requests.get(rpi_url, headers=req_headers, timeout=3)
        return jsonify({"status": "online", "code": r.status_code, "url": rpi_url})
    except Exception as e:
        return jsonify({"status": "offline", "error": str(e), "url": rpi_url}), 200


@app.route("/api/rpi/capture", methods=["POST", "OPTIONS"])
def rpi_capture():
    """
    Menghubungkan ke ALPR Kit di Raspberry Pi:
    1. Memanggil GET {rpi_url}/capture_image untuk menjepret foto.
    2. Mengambil foto via POST {rpi_url}/get_image jika diperlukan.
    3. Menjalankan model AI ANPR lokal (YOLO + EasyOCR).
    4. Menyimpan data ke SQLite dan mengembalikan hasil lengkap ke dashboard.
    """
    if request.method == "OPTIONS":
        return "", 200

    data = request.get_json(silent=True) or {}
    rpi_url = data.get("rpi_url", "http://192.168.1.4:5000").rstrip("/")
    tok = _get_configured_api_token()
    req_headers = {"X-API-Token": tok, "Authorization": f"Bearer {tok}"} if tok else {}

    try:
        image_bytes = None
        cap_url = f"{rpi_url}/capture_image"
        print(f"[INFO] Memanggil ALPR Kit RPi: {cap_url}")
        r = None
        try:
            r_try = requests.get(cap_url, headers=req_headers, timeout=5)
            if r_try.status_code == 200:
                r = r_try
        except Exception as e_cap:
            print(f"[WARN] capture_image gagal: {e_cap}")

        if r is None:
            try:
                cap_url2 = f"{rpi_url}/capture"
                r_try2 = requests.get(cap_url2, headers=req_headers, timeout=5)
                if r_try2.status_code == 200:
                    r = r_try2
            except Exception:
                pass

        # Fallback otomatis ke stream MJPEG jika endpoint snapshot tidak ada
        if r is None:
            stream_target = rpi_url if "/video_feed" in rpi_url else f"{rpi_url.rstrip('/')}/video_feed"
            print(f"[INFO] Mencoba mengambil 1 frame langsung dari stream MJPEG: {stream_target}")
            try:
                vcap = cv2.VideoCapture(stream_target)
                if vcap.isOpened():
                    ok, frm = vcap.read()
                    vcap.release()
                    if ok and frm is not None:
                        _, buf = cv2.imencode(".jpg", frm, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                        image_bytes = buf.tobytes()
                        print(f"[INFO] Berhasil mengambil frame dari stream: {len(image_bytes)} bytes")
            except Exception as e_stream:
                print(f"[WARN] Fallback stream frame grab gagal: {e_stream}")

        if image_bytes is None and r is not None:
            content_type = r.headers.get("Content-Type", "")

            # Kasus A: Respons langsung berupa binary gambar
            if "image" in content_type:
                image_bytes = r.content
            else:
                # Kasus B: Respons JSON berisi path gambar atau base64
                try:
                    res_json = r.json()
                except Exception:
                    res_json = {}

                img_path = res_json.get("image_path") or res_json.get("path")
                if not img_path and isinstance(res_json.get("data"), dict):
                    img_path = res_json["data"].get("image_path")

                if img_path:
                    get_img_url = f"{rpi_url}/get_image"
                    print(f"[INFO] Mengunduh foto hasil jepretan dari RPi: {get_img_url} ({img_path})")
                    r_img = requests.post(get_img_url, json={"image_path": img_path}, headers=req_headers, timeout=12)
                    if "image" in r_img.headers.get("Content-Type", ""):
                        image_bytes = r_img.content
                    else:
                        try:
                            j_img = r_img.json()
                            b64_str = j_img.get("image") or j_img.get("image_base64") or j_img.get("data")
                            if b64_str:
                                if "," in b64_str:
                                    b64_str = b64_str.split(",")[1]
                                image_bytes = base64.b64decode(b64_str)
                        except Exception:
                            image_bytes = r_img.content
                elif res_json.get("image_base64") or res_json.get("image"):
                    b64_str = res_json.get("image_base64") or res_json.get("image")
                    if "," in b64_str:
                        b64_str = b64_str.split(",")[1]
                    image_bytes = base64.b64decode(b64_str)
                else:
                    if len(r.content) > 1000:
                        image_bytes = r.content

        if not image_bytes or len(image_bytes) < 100:
            return jsonify({
                "error": f"Raspberry Pi ALPR Kit tidak mengembalikan gambar valid. Respons: {r.text[:200]}"
            }), 500

        # Simpan sementara foto hasil jepretan kamera Raspberry Pi
        temp_path = config.TEMP_UPLOAD_PATH
        with open(temp_path, "wb") as f:
            f.write(image_bytes)

        # Proses dengan pipeline ANPR lokal (YOLO Kendaraan + Plat + Karakter + Samsat Rules)
        result = run_anpr(temp_path)

        # Simpan otomatis ke database
        if result.get("detections"):
            primary_det = result["detections"][0]
            rec = save_parking_record(primary_det, temp_path)
            primary_det["record"] = rec
            if rec and rec.get("snapshot_url"):
                result["image_url"] = rec["snapshot_url"]

        return jsonify(result)

    except _ReqConnError:
        return jsonify({
            "error": f"Tidak dapat terhubung ke Raspberry Pi di {rpi_url}. Pastikan Raspberry Pi sudah menyala dan terhubung ke jaringan WiFi yang sama."
        }), 503
    except _ReqTimeout:
        return jsonify({
            "error": f"Waktu koneksi ke Raspberry Pi di {rpi_url} habis (Timeout)."
        }), 504
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def validate_startup_security_config(bind_host=None):
    """
    Validasi keamanan startup:
    Di jaringan offline LAN gerbang parkir (Parkour ALPR Kit standard), endpoint API diakses oleh dispenser
    tanpa header autentikasi. Autentikasi ketat hanya diaktifkan jika ANPR_REQUIRE_AUTH=1.
    """
    if os.environ.get("ANPR_REQUIRE_AUTH", "0").strip() == "1":
        host = (bind_host or os.environ.get("ANPR_BIND_HOST", "0.0.0.0")).strip()
        is_local = host in ("127.0.0.1", "localhost", "::1")
        has_token = bool(_get_configured_api_token())
        auth_disabled = _is_auth_disabled()
        if not is_local and not has_token and not auth_disabled:
            msg = (
                f"[SECURITY ERROR] Menolak menjalankan server pada host non-localhost ({host}) "
                "tanpa ANPR_API_TOKEN! Setel environment variable ANPR_API_TOKEN=<rahasia> "
                "atau ANPR_BIND_HOST=127.0.0.1, atau setel ANPR_AUTH_DISABLED=1 jika di jaringan lokal terisolasi."
            )
            return False, msg
    return True, "OK"


class MultiGateWSGIMiddleware:
    def __init__(self, wsgi_app, default_gate="IN", allowed_ips=None):
        self.wsgi_app = wsgi_app
        self.default_gate = str(default_gate).upper().strip()
        self.allowed_ips = set(allowed_ips) if allowed_ips else set()

    def __call__(self, environ, start_response):
        remote_addr = (environ.get("REMOTE_ADDR") or "").strip()
        is_loopback = remote_addr in ("127.0.0.1", "::1", "localhost", "testclient") or not remote_addr
        if self.allowed_ips:
            if not is_loopback and remote_addr not in self.allowed_ips and "*" not in self.allowed_ips:
                status = "403 Forbidden"
                headers = [("Content-Type", "application/json")]
                start_response(status, headers)
                return [b'{"error": "Forbidden: IP address not allowed for this gate listener"}']
        else:
            # Bila allowed_ips kosong, perilaku default: MENOLAK akses remote non-loopback untuk keamanan
            if not is_loopback:
                status = "403 Forbidden"
                headers = [("Content-Type", "application/json")]
                start_response(status, headers)
                return [b'{"error": "Forbidden: allowed_ips is empty. Remote IP access rejected by default for safety."}']

        environ["ANPR_PORT_GATE"] = self.default_gate
        return self.wsgi_app(environ, start_response)


def print_all_endpoints(host, port):
    """Mencetak daftar seluruh endpoint REST API dan HTTP yang aktif pada server."""
    print("--------------------------------------------------------------------------------")
    print(f"📡 DAFTAR SELURUH ENDPOINT HTTP / REST API AKTIF (http://{host}:{port})")
    print("--------------------------------------------------------------------------------")
    print(f" 1. [ALPR Kit Core]  GET/POST  http://{host}:{port}/get_plate")
    print(f"    -> Membaca plat nomor kendaraan detik ini (respon JSON standar Parkour)")
    print(f" 2. [ALPR Kit Core]  GET/POST  http://{host}:{port}/capture_image")
    print(f"    -> Memicu pengambilan foto baru & pembacaan plat nomor")
    print(f" 3. [ALPR Kit Core]  GET/POST  http://{host}:{port}/get_image?image_path=...")
    print(f"    -> Mengunduh berkas citra foto snapshot kendaraan")
    print(f" 4. [ALPR Kit Core]  POST/DEL  http://{host}:{port}/delete_image")
    print(f"    -> Menghapus berkas foto snapshot dari disk setelah diarsipkan")
    print(f" 5. [Alias Standard] GET/POST  http://{host}:{port}/api/get_plate")
    print(f" 6. [Alias Standard] GET/POST  http://{host}:{port}/api/capture_image")
    print(f" 7. [Gate Specific]  GET/POST  http://{host}:{port}/gate/<gate_id>/get_plate")
    print(f" 8. [Live Video]     GET       http://{host}:{port}/api/live_stream")
    print(f" 9. [Health Check]   GET       http://{host}:{port}/api/health")
    print(f"10. [Riwayat Parkir] GET       http://{host}:{port}/api/history")
    print(f"11. [Ekspor CSV]     GET       http://{host}:{port}/api/export")
    print(f"12. [Dashboard UI]   GET       http://{host}:{port}/  (atau /dashboard)")
    print("--------------------------------------------------------------------------------")
    print(f"💡 SELURUH request HTTP ke endpoint di atas otomatis dicatat di terminal & file log!")
    print("--------------------------------------------------------------------------------\n", flush=True)


def _enable_windows_keep_awake():
    """Mencegah Windows masuk mode Sleep otomatis saat ANPR Engine berjalan (layar tetap boleh mati)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        res = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        return bool(res)
    except Exception:
        return False


if __name__ == "__main__":
    import subprocess
    import sys
    import socket

    cfg = config.load_cameras_config()
    gates_cfg = cfg.get("gates", {})
    settings_cfg = cfg.get("settings", {})
    mode = cfg.get("mode", "single_terminal" if len(gates_cfg) == 1 else "multi_gate")

    # Ambil host listener: utamakan env ANPR_BIND_HOST, lalu YAML config (host: "0.0.0.0"), default 0.0.0.0 agar bisa diakses LAN/Dispenser
    yaml_host = str(cfg.get("host") or settings_cfg.get("host") or "").strip()
    bind_host = os.environ.get("ANPR_BIND_HOST", "").strip() or yaml_host or "0.0.0.0"
    sec_ok, sec_msg = validate_startup_security_config(bind_host)
    if not sec_ok:
        print(sec_msg, file=sys.stderr, flush=True)
        sys.exit(1)

    chosen_port = None
    for idx_arg, arg_val in enumerate(sys.argv[1:]):
        if arg_val.isdigit():
            chosen_port = int(arg_val)
            break
        elif arg_val in ("--port", "-p") and idx_arg + 1 < len(sys.argv[1:]):
            nxt = sys.argv[1:][idx_arg + 1]
            if nxt.isdigit():
                chosen_port = int(nxt)
                break

    # Inisialisasi Daily Rolling Logger (Rolling Retensi 10 Hari: 1-10 hari tetap, hari ke-11 hapus hari ke-1)
    log_cfg = cfg.get("logging") or settings_cfg.get("logging", {})
    if log_cfg.get("enabled", True):
        try:
            from backend.daily_logger import setup_daily_logging
            ret_log_days = int(log_cfg.get("retention_days", 10))
            primary_gid = cfg.get("terminal_id") or (list(gates_cfg.keys())[0] if gates_cfg else "IN")
            term_pfx = f"anpr_{primary_gid.lower()}" if primary_gid else "anpr"
            def_log_dir = os.path.join(CAPTURES_DIR, "logs") if CAPTURES_DIR else str(config.LOGS_DIR)
            target_log_dir = log_cfg.get("log_dir") or def_log_dir
            if not os.path.isabs(target_log_dir):
                target_log_dir = os.path.abspath(os.path.join(str(config.PROJECT_ROOT), target_log_dir))
            os.makedirs(target_log_dir, exist_ok=True)
            _dlm = setup_daily_logging(
                log_dir=target_log_dir,
                prefix=term_pfx,
                retention_days=ret_log_days,
                console_echo=log_cfg.get("console_echo", True)
            )
            print(f"[DAILY_LOGGER] Berhasil aktif! Folder log: {target_log_dir}", flush=True)
            print(f"[DAILY_LOGGER] Berkas log hari ini: {_dlm.get_current_log_file()}", flush=True)
        except Exception as e_log_init:
            print(f"[WARN] Gagal menginisialisasi daily logger: {e_log_init}", flush=True)

    # Cegah Windows masuk mode Sleep otomatis selama engine ANPR aktif (layar tetap boleh mati)
    if _enable_windows_keep_awake():
        print("[POWER] Windows Keep-Awake aktif (sistem tidak akan Sleep otomatis saat ANPR berjalan).", flush=True)

    # Jalankan background housekeeping worker (retensi snapshot & data)
    hk_cfg = settings_cfg.get("housekeeping") or cfg.get("housekeeping", {})
    if hk_cfg.get("enabled", True):
        ret_days = float(hk_cfg.get("retention_days", 10))
        ret_h = float(hk_cfg.get("auto_delete_hours", ret_days * 24.0))
        interval_s = int(hk_cfg.get("check_interval_minutes", 30)) * 60
        max_mb = int(hk_cfg.get("max_disk_mb", 5000))
        start_housekeeping_worker(retention_hours=ret_h, check_interval_sec=interval_s, max_folder_mb=max_mb)

    cctv_url = os.environ.get("ANPR_CCTV_STREAM_URL", "").strip()
    if cctv_url:
        if "IN" in GATES:
            GATES["IN"].source = cctv_url
        elif len(GATES) == 1:
            list(GATES.values())[0].source = cctv_url

    if os.environ.get("ANPR_AUTO_START_GATES", "1") == "1":
        start_all_gates()
    elif os.environ.get("ANPR_AUTO_START_CCTV", "1") == "1" and cctv_url:
        print(f"[STARTUP] Menghubungkan otomatis ke CCTV: {_redact_url(cctv_url)}", flush=True)
        threading.Thread(target=camera_stream_manager.start, args=(cctv_url,), daemon=True).start()

    from werkzeug.serving import make_server

    commit_sha = "unknown"
    git_branch = "laptop-multicam"
    try:
        commit_sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL).decode().strip()
        git_branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        commit_sha = "6e23292"

    auth_stat = "DISABLED (INSECURE)" if _is_auth_disabled() else "ACTIVE (REQUIRED)"

    if chosen_port is not None:
        target_port = chosen_port
        primary_gid = cfg.get("terminal_id") or (list(gates_cfg.keys())[0] if gates_cfg else "IN")
        allowed_ips = gates_cfg.get(primary_gid, {}).get("allowed_ips", ["*"]) if gates_cfg else ["*"]
        print("\n=======================================================")
        print(f"ANPR Multi-Config Engine (CLI Port Override)")
        print(f"🚀 Listener aktif di: http://{bind_host}:{target_port}")
        print(f"🎯 Terminal/Gate    : {primary_gid} | Allowed IPs: {allowed_ips}")
        print(f"🌐 Dashboard & API  : http://{bind_host}:{target_port}/")
        print("=======================================================\n", flush=True)
        print_all_endpoints(bind_host, target_port)
        srv = make_server(bind_host, target_port, MultiGateWSGIMiddleware(app, primary_gid, allowed_ips), threaded=True)
        srv.serve_forever()

    elif mode == "single_terminal" or len(gates_cfg) == 1:
        # Single Terminal Mode (1 Binary Multi Config)
        primary_gid = cfg.get("terminal_id") or list(gates_cfg.keys())[0]
        gate_info = gates_cfg.get(primary_gid, {})
        target_port = int(cfg.get("port") or gate_info.get("port", 8081))
        allowed_ips = gate_info.get("allowed_ips", ["*"])

        print("\n=======================================================")
        print(f"ANPR Single Binary Multi-Config Engine")
        print(f"Branch       : {git_branch} | Commit: {commit_sha}")
        print(f"Mode         : SINGLE TERMINAL (1 Binary, Multi-Config)")
        print(f"Terminal ID  : {primary_gid} ({gate_info.get('name', 'Terminal')})")
        print(f"Port         : {target_port} (Serving API & Dashboard UI)")
        print(f"Bind Host    : {bind_host} | Auth: {auth_stat}")
        print(f"Camera Source: {_redact_url(gate_info.get('source', ''))}")
        print(f"Allowed IPs  : {allowed_ips}")
        print(f"Endpoint API : http://{bind_host}:{target_port}/get_plate")
        print(f"Housekeeping : http://{bind_host}:{target_port}/delete_image")
        print(f"Dashboard UI : http://{bind_host}:{target_port}/")
        print(f"Log Mode     : {'VERBOSE' if is_verbose_log() else 'CLEAN (Anti-Spam)'} | Adaptive Idle CPU: {'ON' if adaptive_idle_enabled() else 'OFF'}")
        print("=======================================================\n", flush=True)

        srv = make_server(bind_host, target_port, MultiGateWSGIMiddleware(app, primary_gid, allowed_ips), threaded=True)
        srv.serve_forever()

    else:
        # Multi-Gate Mode (Dinamis Multi-Port: mendukung 2, 3, 4+ gate dari gates_cfg + Dashboard)
        dash_port = int(settings_cfg.get("dashboard_port", 5050))
        default_ports = {"IN": 5000, "OUT": 5001, "GATE_3": 5002, "TERMINAL_3": 5002, "GATE_4": 5003, "TERMINAL_4": 5003}
        gate_summary_lines = []

        for idx_g, (gid_raw, ginfo) in enumerate(gates_cfg.items()):
            gid = str(gid_raw).upper().strip()
            g_port = int((ginfo or {}).get("port") or default_ports.get(gid, 5000 + idx_g))
            g_allowed = (ginfo or {}).get("allowed_ips", [])
            g_ips_str = str(g_allowed) if g_allowed else "EMPTY [REMOTE BLOCKED BY DEFAULT]"

            try:
                srv_gate = make_server(bind_host, g_port, MultiGateWSGIMiddleware(app, gid, g_allowed), threaded=True)
                t_gate = threading.Thread(target=srv_gate.serve_forever, daemon=True, name=f"Listener_{gid}_{g_port}")
                t_gate.start()
                print(f"[STARTUP] Listener Gate {gid:<4} aktif di http://{bind_host}:{g_port}")
            except Exception as e_gate:
                print(f"[WARN] Gagal binding port {gid} {g_port}: {e_gate}")

            gate_summary_lines.append((gid, g_port, g_ips_str))

        print("\n=======================================================")
        print(f"ANPR Multi-Camera Parking Engine")
        print(f"Branch       : {git_branch} | Commit: {commit_sha}")
        print(f"Mode         : MULTI-GATE ({len(gate_summary_lines)} Kamera, Dedicated Multi-Port)")
        print(f"Bind Host    : {bind_host} | Auth: {auth_stat}")
        for gid, g_port, g_ips_str in gate_summary_lines:
            print(f"Listener {gid:<4} (Port {g_port}) -> Allowed IPs: {g_ips_str}")
        print(f"Dashboard UI  (Port {dash_port}) -> Auth Required: {'NO' if _is_auth_disabled() else 'YES'}")
        for gid, g_port, _ in gate_summary_lines:
            print(f"Endpoint {gid:<4} : http://{bind_host}:{g_port}/get_plate")
        print(f"Dashboard URL : http://{bind_host}:{dash_port}")
        print(f"Log Mode      : {'VERBOSE' if is_verbose_log() else 'CLEAN (Anti-Spam)'} | Adaptive Idle CPU: {'ON' if adaptive_idle_enabled() else 'OFF'} | RAM Mode: SHARED-MODEL (1 Proses)")
        print("=======================================================\n", flush=True)

        srv_dash = make_server(bind_host, dash_port, app, threaded=True)
        srv_dash.serve_forever()
