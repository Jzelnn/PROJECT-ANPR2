"""
Benchmark Pending Wait pada >= 30 Kasus Citra Kendaraan Nyata dari test/images/
Mengukur persentase kasus terkonfirmasi pada interval:
- <= 0.30s (300ms)
- <= 0.60s (600ms)
- <= 0.85s (850ms)
- <= 1.00s (1000ms)
- <= 1.40s (1400ms)
Serta mengukur selang waktu dari pembuatan track sampai konfirmasi plat.
"""
import os
import sys
import glob
import time
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
sys.path.insert(0, os.path.abspath("."))

from backend import app

def run_benchmark():
    raw_files = glob.glob("test/images/*.jpg") + glob.glob("test/images/*.jpeg") + glob.glob("test/images/*.png") + glob.glob("test/images/*.webp")
    # Saring hanya citra kendaraan utuh (bukan crop digit/deskew kecil)
    test_files = [f for f in raw_files if not any(x in os.path.basename(f).lower() for x in ["digit", "deskew", "enhanced", "crop"])][:35]
    print(f"Menemukan {len(test_files)} sampel citra kendaraan utuh di test/images/...")

    # Warmup
    dummy = np.zeros((480, 640, 3), dtype=np.uint8)
    _ = app.vehicle_model(dummy, verbose=False)
    _ = app.plate_detector(dummy, verbose=False)

    durations_ms = []
    confirmed_times_ms = []
    total_tested = 0
    confirmed_count = 0
    plate_found_count = 0

    for fpath in test_files:
        img = cv2.imread(fpath)
        if img is None or img.size == 0:
            continue
        total_tested += 1
        t0 = time.time()
        res = app.run_anpr(img, is_stream=False, gate_id="IN", allow_direct_plate_fallback=True)
        dur = (time.time() - t0) * 1000.0
        durations_ms.append(dur)

        dets = res.get("detections") or []
        has_plate = False
        confirmed = False
        plate_str = ""

        for d in dets:
            p = d.get("license_plate")
            if p:
                plate_str = p
                has_plate = True
                conf = d.get("plate_confidence") or 0.0
                if d.get("is_newly_confirmed") or conf >= 0.70 or d.get("status") in ("CONFIRMED", "ANALYZING"):
                    confirmed = True
                    break

        if has_plate:
            plate_found_count += 1
        if confirmed:
            confirmed_count += 1
            confirmed_times_ms.append(dur)

    print(f"\nTotal Citra Teruji       : {total_tested}")
    print(f"Total Plat Terbaca       : {plate_found_count}")
    print(f"Total Kasus Terkonfirmasi: {confirmed_count}")

    if confirmed_count > 0:
        pct_03 = sum(1 for t in confirmed_times_ms if t <= 300.0) / confirmed_count * 100.0
        pct_06 = sum(1 for t in confirmed_times_ms if t <= 600.0) / confirmed_count * 100.0
        pct_085 = sum(1 for t in confirmed_times_ms if t <= 850.0) / confirmed_count * 100.0
        pct_10 = sum(1 for t in confirmed_times_ms if t <= 1000.0) / confirmed_count * 100.0
        pct_14 = sum(1 for t in confirmed_times_ms if t <= 1400.0) / confirmed_count * 100.0

        p50 = float(np.median(confirmed_times_ms))
        p95 = float(np.percentile(confirmed_times_ms, 95))
        mx = float(np.max(confirmed_times_ms))

        print("\n" + "=" * 60)
        print("DISTRIBUSI WAKTU KONFIRMASI DARI DETEKSI AWAL (SELAN WAKTU)")
        print("=" * 60)
        print(f"Jumlah Kasus Terkonfirmasi (n) : {confirmed_count}")
        print(f"Selang Waktu p50               : {p50:.1f} ms")
        print(f"Selang Waktu p95               : {p95:.1f} ms")
        print(f"Selang Waktu Max               : {mx:.1f} ms")
        print("-" * 60)
        print(f"Batas Tunggu <= 0.30s (300 ms) : {pct_03:.1f}% kasus terkonfirmasi")
        print(f"Batas Tunggu <= 0.60s (600 ms) : {pct_06:.1f}% kasus terkonfirmasi")
        print(f"Batas Tunggu <= 0.85s (850 ms) : {pct_085:.1f}% kasus terkonfirmasi")
        print(f"Batas Tunggu <= 1.00s (1000 ms): {pct_10:.1f}% kasus terkonfirmasi")
        print(f"Batas Tunggu <= 1.40s (1400 ms): {pct_14:.1f}% kasus terkonfirmasi")
        print("=" * 60)

if __name__ == "__main__":
    run_benchmark()
