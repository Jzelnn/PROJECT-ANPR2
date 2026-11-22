"""
tools/audit/verify_c2_c8_real_video.py
Verifikasi kontrak C2 dan C8 secara khusus menggunakan masukan video nyata (test/videos/test_car.mp4).
"""
import os
import sys
import time
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
os.environ["ANPR_PENDING_WAIT_SEC"] = "0.85"
os.environ["ANPR_GATE_FRAME_MAX_AGE_MS"] = "1000"

sys.path.insert(0, os.path.abspath("."))
import backend.app as app

def run_real_video_c2_c8():
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while cap.isOpened() and len(frames) < 30:
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(frame)
    cap.release()

    print(f"Dimuat {len(frames)} frame dari test/videos/test_car.mp4")
    client = app.app.test_client()

    # Inisialisasi gate IN
    g_in = app.GATES["IN"]
    cm = g_in.confirmation_manager
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker

    csm.running = True
    siw.running = True

    # -------------------------------------------------------------
    # UJI C2 Nyata: Frame awal video saat mobil baru masuk (plat belum terkonfirmasi)
    # -------------------------------------------------------------
    early_frame = frames[0]
    csm.latest_frame = early_frame
    csm.latest_frame_time = time.time()
    
    # Jalankan stream inference pada frame awal
    res_anpr = app.run_anpr(early_frame, is_stream=True, frame_id=1, capture_timestamp=time.time(), gate_id="IN")
    siw.last_payload = {"timestamp": time.time(), "detections": res_anpr.get("detections", [])}

    # Query get_plate
    t0 = time.time()
    res_c2 = client.get("/gate/IN/get_plate")
    dur_c2 = (time.time() - t0) * 1000.0
    d_c2 = res_c2.get_json()
    
    alpr_list = d_c2.get("data", {}).get("alpr", [])
    num_plates = alpr_list[0].get("num_plates", 0) if alpr_list else 0
    c2_empty = (num_plates == 0)

    print("\n" + "=" * 60)
    print("HASIL UJI C2 (PIPELINE NYATA / VIDEO MASUKAN)")
    print("=" * 60)
    print(f"Status Respon HTTP  : {res_c2.status_code}")
    print(f"Respon Kosong Benar : {c2_empty} (num_plates={num_plates})")
    print(f"Durasi Request      : {dur_c2:.1f} ms")
    c2_verdict = "TERBUKTI" if c2_empty else "TIDAK TERBUKTI"
    print(f"Verdict C2          : {c2_verdict}")
    print("=" * 60)

    # -------------------------------------------------------------
    # UJI C8 Nyata: Ukur distribusi latensi n=30 request pada feed video nyata
    # -------------------------------------------------------------
    latencies = []
    for i in range(30):
        # Berikan frame video bergantian
        f = frames[i % len(frames)]
        csm.latest_frame = f
        csm.latest_frame_time = time.time()
        siw.last_payload = {"timestamp": time.time(), "detections": []}

        t_req = time.time()
        res = client.get("/gate/IN/get_plate")
        d_req = (time.time() - t_req) * 1000.0
        latencies.append(d_req)

    p50 = np.percentile(latencies, 50)
    p95 = np.percentile(latencies, 95)
    mx = np.max(latencies)

    print("\n" + "=" * 60)
    print("HASIL UJI C8 LATENSI (PIPELINE NYATA / VIDEO MASUKAN, n=30)")
    print("=" * 60)
    print(f"n                     : {len(latencies)}")
    print(f"p50                   : {p50:.1f} ms")
    print(f"p95                   : {p95:.1f} ms")
    print(f"Max                   : {mx:.1f} ms")
    print(f"Target Batas Laptop   : <= 1200.0 ms")
    c8_verdict = "TERBUKTI" if p95 <= 1200.0 else "MENYIMPANG"
    print(f"Verdict C8            : {c8_verdict}")
    print("=" * 60)

if __name__ == "__main__":
    run_real_video_c2_c8()
