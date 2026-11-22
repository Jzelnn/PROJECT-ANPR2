"""
tools/audit/pi_diagnostics.py
Diagnostik Khusus Raspberry Pi & Lokalisasi Kerusakan SIGILL (T6):
Skrip untuk dijalankan oleh Elmi langsung di perangkat fisik Raspberry Pi 4 / 5.
Menjalankan:
1. Pengecekan status hardware, arsitektur CPU, suhu, dan throttling (vcgencmd get_throttled).
2. Bisect fungsi pipeline per tahap (LetterBox, Tensor alloc, Forward, NMS, scale_boxes, OCR)
   pada konfigurasi thread PyTorch 1, 2, 3, 4 untuk mendeteksi asal instruksi ARM yang memicu SIGILL.
3. Menjalankan faulthandler untuk menangkap traceback level C/C++ jika terjadi crash.

Cara Menjalankan di Pi:
    python3 -X faulthandler tools/audit/pi_diagnostics.py
"""
import os
import sys
import time
import subprocess
import platform
import faulthandler

# Aktifkan faulthandler untuk menangkap SIGSEGV / SIGILL
faulthandler.enable()

import cv2
import numpy as np

def run_pi_diagnostics():
    print("=" * 80)
    print("DIAGNOSTIK HARDWARE & LOKALISASI SIGILL RASPBERRY PI (T6)")
    print("=" * 80)

    # 1. Informasi Sistem & Arsitektur
    print("\n[1] INFORMASI SISTEM & ARSITEKTUR HARDWARE:")
    print(f"  OS / Kernel      : {platform.system()} {platform.release()} ({platform.machine()})")
    print(f"  Python Version   : {sys.version.split()[0]}")

    # Cek Model Pi dari /proc/device-tree/model jika di Linux
    pi_model = "Unknown"
    try:
        if os.path.exists("/proc/device-tree/model"):
            with open("/proc/device-tree/model", "r") as f:
                pi_model = f.read().strip("\x00")
        elif os.path.exists("/proc/cpuinfo"):
            with open("/proc/cpuinfo", "r") as f:
                for line in f:
                    if "Model" in line:
                        pi_model = line.split(":", 1)[1].strip()
    except Exception as e:
        pi_model = f"Error reading: {e}"
    print(f"  Board Model      : {pi_model}")

    # Cek Suhu & Throttling
    temp_str = "N/A"
    throttled_str = "N/A"
    try:
        res_temp = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True)
        if res_temp.returncode == 0:
            temp_str = res_temp.stdout.strip()
        res_thr = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True)
        if res_thr.returncode == 0:
            throttled_str = res_thr.stdout.strip()
    except Exception:
        # Fallback Linux sysfs
        try:
            if os.path.exists("/sys/class/thermal/thermal_zone0/temp"):
                with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                    temp_c = float(f.read().strip()) / 1000.0
                    temp_str = f"temp={temp_c:.1f}'C"
        except Exception:
            pass

    print(f"  Suhu CPU         : {temp_str}")
    print(f"  Status Throttled : {throttled_str} (0x0 = Normal, bukan undervoltage/overheat)")
    print("-" * 80)

    # 2. Impor PyTorch & Cek Versi / Ekstensi SIMD
    print("\n[2] MEMERIKSA INSTALASI PYTORCH & ULTRA LYTICS:")
    try:
        import torch
        print(f"  PyTorch Version  : {torch.__version__}")
        print(f"  CPU Cores        : {os.cpu_count()}")
        print(f"  OpenMP Support   : {torch.backends.openmp.is_available()}")
    except Exception as e:
        print(f"  [FATAL] Gagal mengimpor torch: {e}")
        return

    # Buat dummy image
    dummy_img = np.zeros((720, 1280, 3), dtype=np.uint8)
    cv2.rectangle(dummy_img, (300, 200), (900, 600), (120, 120, 120), -1)

    # 3. Bisect Fungsi Pipeline per Tahap
    print("\n[3] BISECT FUNGSI PIPELINE UNTUK LOKALISASI SIGILL:")

    # Tahap A: LetterBox & Resize
    print("  [A] Menguji LetterBox / Preprocessing Resize...", end="", flush=True)
    try:
        from ultralytics.data.augment import LetterBox
        letterbox = LetterBox(orig_shape=(720, 1280), new_shape=(384, 384), auto=True)
        boxed = letterbox(image=dummy_img)
        print(f" OK (output shape: {boxed.shape})")
    except Exception as e:
        print(f" GAGAL: {e}")

    # Tahap B: Memuat Bobot YOLO Vehicle
    v_model_path = "models/vehicle/best.pt"
    if not os.path.exists(v_model_path):
        v_model_path = "models/best.pt"

    print(f"  [B] Memuat Bobot Model ({v_model_path})...", end="", flush=True)
    try:
        from ultralytics import YOLO
        vmodel = YOLO(v_model_path)
        print(" OK")
    except Exception as e:
        print(f" GAGAL: {e}")
        return

    # Tahap C: Sapuan Thread PyTorch pada Forward Pass
    for th in [1, 2, 3, 4]:
        print(f"  [C.{th}] Menguji Forward Pass dengan {th} Thread PyTorch...", end="", flush=True)
        try:
            torch.set_num_threads(th)
            t0 = time.time()
            res = vmodel.predict(dummy_img, imgsz=384, conf=0.4, device="cpu", verbose=False)
            dt = (time.time() - t0) * 1000.0
            print(f" OK (durasi: {dt:.1f}ms, deteksi: {len(res[0].boxes)})")
        except Exception as e:
            print(f" GAGAL: {e}")

    # Tahap D: NMS & Scale Boxes Eksplisit
    print("  [D] Menguji Non-Max Suppression (NMS) & scale_boxes...", end="", flush=True)
    try:
        from ultralytics.utils.ops import non_max_suppression, scale_boxes
        dummy_pred = torch.randn(1, 9, 3024) # Prediksi dummy YOLO
        nms_out = non_max_suppression(dummy_pred, conf_thres=0.25, iou_thres=0.45)
        if len(nms_out) > 0 and len(nms_out[0]) > 0:
            scale_boxes((384, 384), nms_out[0][:, :4], (720, 1280))
        print(" OK")
    except Exception as e:
        print(f" GAGAL: {e}")

    # Tahap E: Char Model PyTorch
    char_model_path = "models/ocr/best.pt"
    if os.path.exists(char_model_path):
        print(f"  [E] Menguji Char YOLO OCR ({char_model_path})...", end="", flush=True)
        try:
            cmodel = YOLO(char_model_path)
            dummy_plate = np.zeros((48, 160, 3), dtype=np.uint8)
            _ = cmodel.predict(dummy_plate, imgsz=160, verbose=False)
            print(" OK")
        except Exception as e:
            print(f" GAGAL: {e}")
    else:
        print(f"  [E] Char Model {char_model_path} tidak ditemukan (dilewati)")

    # Tahap F: RapidOCR ONNX Runtime
    print("  [F] Menguji RapidOCR (ONNX Runtime ARMv8)...", end="", flush=True)
    try:
        from rapidocr_onnxruntime import RapidOCR
        rapid = RapidOCR()
        dummy_plate = np.full((48, 160, 3), 200, dtype=np.uint8)
        cv2.putText(dummy_plate, "B 1234 CD", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        r_res, _ = rapid(dummy_plate)
        print(f" OK (hasil: '{r_res}')")
    except Exception as e:
        print(f" GAGAL / SKIP: {e}")

    print("\n" + "=" * 80)
    print("DIAGNOSTIK PI SELESAI")
    print("=" * 80)

if __name__ == "__main__":
    run_pi_diagnostics()
