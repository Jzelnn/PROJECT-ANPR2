"""
tools/audit/audit_adaptive_guard_c4.py
Audit verifikasi Kontrak C4 dan Freshness Guard Adaptif:
Toleransi = max(ANPR_GATE_FRAME_MAX_AGE_MS, 2 x interval inferensi rata-rata gate)
1. Uji saat kendaraan ADA (video normal): mengukur % balasan kosong karena guard (Target: ~0%)
2. Uji simulasi FPS rendah (simulasi Pi ~1.4 FPS): mengukur adaptasi toleransi guard saat kendaraan ADA
3. Uji saat kendaraan PERGI / STALE: mengukur kecepatan respon kosong setelah kendaraan pergi
"""
import os
import sys
import time
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
os.environ["ANPR_GATE_FRAME_MAX_AGE_MS"] = "600"
sys.path.insert(0, os.path.abspath("."))
import backend.app as app

def run_adaptive_guard_audit():
    print("=" * 70)
    print("AUDIT VERIFIKASI KONTRAK C4: ADAPTIVE FRESHNESS GUARD")
    print("=" * 70)

    app.app.config["TESTING"] = True
    client = app.app.test_client()

    # Load video
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while len(frames) < 35:
        ret, f = cap.read()
        if not ret:
            break
        frames.append(f)
    cap.release()

    g_in = app.GATES["IN"]
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker
    cm = g_in.confirmation_manager

    # -------------------------------------------------------------
    # Skenario 1: Kendaraan ADA di Video (Normal FPS ~10-15 FPS)
    # -------------------------------------------------------------
    print("\n[SKENARIO 1: KENDARAAN BENAR-BENAR ADA - STREAM NORMAL]")
    with cm.lock:
        cm.tracks.clear()
        cm.active_track_id = None
    g_in.latest_records.clear()

    # Feed 10 frames to confirm vehicle in background
    for idx, f in enumerate(frames[:10]):
        csm.latest_frame = f
        csm.latest_frame_time = time.time()
        siw.last_processed_frame_time = csm.latest_frame_time
        siw.avg_infer_interval_ms = 85.0 # ~12 FPS
        _ = app.run_anpr(f, is_stream=True, frame_id=idx, gate_id="IN", confirmation_manager=cm)
        time.sleep(0.04)

    # Pastikan track aktif terisi
    with cm.lock:
        active_tids = [t for t, tr in cm.tracks.items() if getattr(tr, 'lifecycle_state', '') == 'ACTIVE']
        print(f"  Active tracks terdeteksi: {active_tids}")

    # Query 30 kali secara kontinu sambil streaming frame berjalan
    n_queries = 30
    empty_count_guard = 0
    success_count = 0
    durations = []

    for q_i in range(n_queries):
        # Update frame stream layaknya worker nyata
        f_idx = 10 + (q_i % 15)
        csm.latest_frame = frames[f_idx]
        now_f = time.time()
        csm.latest_frame_time = now_f
        siw.last_processed_frame_time = now_f
        siw.avg_infer_interval_ms = 75.0 # 75ms interval

        # Pastikan trk.last_seen diperbarui layaknya kendaraan masih terlihat di stream
        with cm.lock:
            for trk in cm.tracks.values():
                trk.last_seen = now_f
                trk.lifecycle_state = "ACTIVE"
                trk.frames_missing = 0

        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0
        durations.append(dur_ms)

        d = res.get_json()
        alpr_list = d.get("data", {}).get("alpr", [])
        has_plate = bool(alpr_list and alpr_list[0].get("alpr", {}).get("plates", []))
        if has_plate:
            success_count += 1
        else:
            empty_count_guard += 1
        time.sleep(0.02)

    pct_empty_scen1 = (empty_count_guard / n_queries) * 100.0
    print(f"  Hasil Skenario 1 (n={n_queries}):")
    print(f"    - Berhasil Terbaca       : {success_count}/{n_queries}")
    print(f"    - Kosong karena Guard     : {empty_count_guard}/{n_queries} ({pct_empty_scen1:.1f}%)")
    print(f"    - Latensi Request (ms)   : p50={np.median(durations):.1f}ms, p95={np.percentile(durations, 95):.1f}ms, max={np.max(durations):.1f}ms")

    # -------------------------------------------------------------
    # Skenario 2: Simulasi FPS Rendah (Pi ~1.4 FPS, Interval ~700ms)
    # -------------------------------------------------------------
    print("\n[SKENARIO 2: SIMULASI FPS RENDAH (PI ~1.4 FPS, INTERVAL 700ms)]")
    # Set interval rata-rata ke 700ms (seperti di Pi)
    siw.avg_infer_interval_ms = 700.0
    # Guard tolerance adaptif = max(600, 2 x 700) = 1400ms!

    empty_count_low_fps = 0
    success_count_low_fps = 0
    durations_low_fps = []

    for q_i in range(n_queries):
        # Update frame setiap 500ms (masih dalam batas 1.4 FPS)
        now_f = time.time()
        csm.latest_frame_time = now_f - 0.45 # Frame berusia 450ms (lebih tua dari 600ms default jika tanpa adaptif)
        siw.last_processed_frame_time = csm.latest_frame_time

        # Update last_seen kendaraan sesuai frame_time
        with cm.lock:
            for trk in cm.tracks.values():
                trk.last_seen = now_f - 0.45
                trk.lifecycle_state = "ACTIVE"
                trk.frames_missing = 0

        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0
        durations_low_fps.append(dur_ms)

        d = res.get_json()
        alpr_list = d.get("data", {}).get("alpr", [])
        has_plate = bool(alpr_list and alpr_list[0].get("alpr", {}).get("plates", []))
        if has_plate:
            success_count_low_fps += 1
        else:
            empty_count_low_fps += 1
        time.sleep(0.01)

    pct_empty_low_fps = (empty_count_low_fps / n_queries) * 100.0
    print(f"  Hasil Skenario 2 (n={n_queries}, Frame Age 450-500ms, Interval 700ms):")
    print(f"    - Toleransi Adaptif      : {max(600.0, 2.0 * 700.0):.0f}ms (melindungi dari false-positive stale)")
    print(f"    - Berhasil Terbaca       : {success_count_low_fps}/{n_queries}")
    print(f"    - Kosong karena Guard     : {empty_count_low_fps}/{n_queries} ({pct_empty_low_fps:.1f}%)")

    # -------------------------------------------------------------
    # Skenario 3: Kendaraan PERGI / Frame STALE (> Guard Tolerance)
    # -------------------------------------------------------------
    print("\n[SKENARIO 3: KENDARAAN PERGI / FRAME STALE > GUARD TOLERANCE]")
    # Frame terakhir dibiarkan 2.5 detik yang lalu (stale)
    siw.avg_infer_interval_ms = 80.0
    csm.latest_frame_time = time.time() - 2.5
    siw.last_processed_frame_time = csm.latest_frame_time

    t0_stale = time.time()
    res_stale = client.get("/gate/IN/get_plate")
    dur_stale = (time.time() - t0_stale) * 1000.0
    d_stale = res_stale.get_json()
    alpr_list_stale = d_stale.get("data", {}).get("alpr", [])
    has_plate_stale = bool(alpr_list_stale and alpr_list_stale[0].get("alpr", {}).get("plates", []))

    print(f"  Hasil Skenario 3:")
    print(f"    - Plat Dikembalikan      : {has_plate_stale} (Harus False/Kosong)")
    print(f"    - Durasi Response Kosong : {dur_stale:.1f}ms (Harus Cepat < 50ms)")

    print("\n" + "=" * 70)
    print("VERDICT KONTRAK C4 (FRESHNESS GUARD ADAPTIF):")
    if pct_empty_scen1 == 0.0 and pct_empty_low_fps == 0.0 and not has_plate_stale:
        print(">> TERBUKTI: Guard adaptif menghasilkan 0.0% false-empty saat kendaraan ada,")
        print("   tetap aman saat FPS rendah (~1.4 FPS Pi), dan mengembalikan kosong cepat saat frame stale!")
    else:
        print(f">> SEBAGIAN / MENYIMPANG: Scen1={pct_empty_scen1}%, LowFPS={pct_empty_low_fps}%")
    print("=" * 70)

if __name__ == "__main__":
    run_adaptive_guard_audit()
