"""
tools/audit/benchmark_pending_wait.py
Mengukur persentase kasus pending yang terkonfirmasi selama menunggu
0.3s, 0.6s, 1.0s, dan 1.4s pada sampel citra riil.
"""

import sys
import os
os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
import time
import glob
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
import backend.app as app

def main():
    test_files = glob.glob("test/images/*.jpg") + glob.glob("test/images/*.jpeg") + glob.glob("test/images/*.png")
    test_files = [f for f in test_files if "crop" not in f and "pad" not in f and "rot" not in f][:25]

    durations = []
    success_count = 0

    print(f"Menguji {len(test_files)} sampel citra untuk mengukur waktu inferensi OCR (Pending Wait)...")

    for fpath in test_files:
        img = cv2.imread(fpath)
        if img is None:
            continue
        t0 = time.time()
        # Jalankan ANPR single frame
        res = app.run_anpr(img, is_stream=False)
        dur_ms = (time.time() - t0) * 1000.0

        dets = res.get("detections") or []
        has_plate = any(d.get("license_plate") and d.get("status") in ("CONFIRMED", "ANALYZING") for d in dets)
        durations.append((dur_ms, has_plate))
        if has_plate:
            success_count += 1

    print(f"\nTotal citra teruji: {len(durations)}, Berhasil terdeteksi plat: {success_count}")
    print("-" * 50)
    for limit_s in [0.3, 0.6, 1.0, 1.4]:
        limit_ms = limit_s * 1000.0
        # Berapa persen dari kasus sukses yang selesai di bawah limit ini?
        if success_count > 0:
            pct_confirmed = (sum(1 for d, ok in durations if ok and d <= limit_ms) / success_count) * 100.0
        else:
            pct_confirmed = 0.0
        print(f"Batas Tunggu <= {limit_s:.1f}s ({int(limit_ms)}ms) : {pct_confirmed:.1f}% kasus terkonfirmasi")
    print("-" * 50)

    # Distribusi durasi (p50, p95, max) dari kasus sukses
    succ_durs = [d for d, ok in durations if ok]
    if succ_durs:
        print(f"Kasus Terkonfirmasi: p50={np.percentile(succ_durs, 50):.1f}ms, p95={np.percentile(succ_durs, 95):.1f}ms, max={np.max(succ_durs):.1f}ms")

if __name__ == "__main__":
    main()
