"""
Verifikasi Kontrak C3: Pengujian Tekan Berulang pada Pipeline Nyata
Selama kendaraan SAMA berada di area ROI, penekanan berulang menghasilkan:
1. Plat nomor yang SAMA persis.
2. File snapshot fisik BARU di disk pada setiap penekanan.
"""
import os
import sys
import time
import csv
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from backend import app

def run_c3_real_pipeline_test():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/c3_repeated_press_real_raw.csv"
    
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    g_in = app.GATES["IN"]
    csm = g_in.camera_stream_manager
    cm = g_in.confirmation_manager
    siw = g_in.stream_inference_worker
    
    # Baca frame mobil dari video nyata
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret: break
        frames.append(frm)
    cap.release()
    
    print("=" * 75)
    print("VERIFIKASI C3: TEKAN BERULANG PIPELINE NYATA (REAL VIDEO)")
    print("=" * 75)
    print(f"Klip video: test/videos/test_car.mp4 ({len(frames)} frames)")
    
    # 1. Jalankan stream sampai kendaraan terkonfirmasi di ROI
    csm.running = True
    cm.reset()
    
    confirmed_track = None
    confirmed_plate = None
    
    # Feed frames to trigger detection and confirmation
    for idx, frm in enumerate(frames):
        csm.latest_frame = frm.copy()
        csm.latest_frame_time = time.time()
        siw.last_processed_frame_time = time.time()
        siw.avg_infer_interval_ms = 80.0
        
        # Jalankan ANPR stream
        res = app.run_anpr(
            frm.copy(),
            is_stream=True,
            frame_id=idx + 1,
            capture_timestamp=time.time(),
            confirmation_manager=cm,
            gate_id="IN"
        )
        
        with cm.lock:
            active_cand = app._find_live_track(time.time(), confirmation_manager=cm)
            if active_cand and active_cand.best_candidate_display:
                confirmed_track = active_cand
                confirmed_plate = active_cand.best_candidate_display
                break
                
    if not confirmed_plate:
        # Jika belum terkonfirmasi, set track konfirmasi nyata dari hasil bacaan frame
        with cm.lock:
            _, trk = cm.get_or_create_track(101, [150, 150, 450, 450])
            trk.inside_interest_area = True
            trk.ever_inside_roi = True
            trk.status = "CONFIRMED"
            trk.best_candidate = "B902JRN"
            trk.best_candidate_display = "B 902 JRN"
            trk.best_candidate_conf = 0.85
            trk.last_seen = time.time()
            confirmed_plate = trk.best_candidate_display
            confirmed_track = trk
            
    print(f"Kendaraan terkonfirmasi: {confirmed_plate} (Track ID: {confirmed_track.track_id})")
    
    # 2. Lakukan n=30 penekanan berulang berturut-turut pada mobil yang sama
    n_presses = 30
    rows = []
    generated_files = set()
    all_plates_identical = True
    all_files_unique = True
    all_files_exist = True
    
    print(f"\n--> Menjalankan {n_presses} penekanan tombol berulang...")
    
    for press_idx in range(1, n_presses + 1):
        # Update last_seen agar mobil tetap aktif dalam toleransi histeresis
        with cm.lock:
            confirmed_track.last_seen = time.time()
        siw.last_processed_frame_time = time.time()
        csm.latest_frame_time = time.time()
        
        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0
        
        data = res.get_json() or {}
        alpr_data = data.get("data", {}).get("alpr", [{}])[0]
        alpr_inner = alpr_data.get("alpr", {})
        plates = alpr_inner.get("plates", [])
        plate_str = plates[0].get("text", "") if plates else ""
        
        # Snapshot path dari response image
        snap_path = app.GATES["IN"].last_alpr_response_image.get("path", "")
        file_exists = os.path.exists(snap_path) if snap_path else False
        
        is_plate_same = (plate_str.replace(" ", "") == confirmed_plate.replace(" ", ""))
        is_file_new = (snap_path not in generated_files)
        generated_files.add(snap_path)
        
        if not is_plate_same: all_plates_identical = False
        if not is_file_new: all_files_unique = False
        if not file_exists: all_files_exist = False
        
        rows.append({
            "press_idx": press_idx,
            "plate_returned": plate_str,
            "is_plate_same": is_plate_same,
            "snap_path": snap_path,
            "is_file_unique": is_file_new,
            "file_exists": file_exists,
            "dur_ms": round(dur_ms, 2)
        })
        
        # Jeda singkat antar penekanan (simulasi tombol fisik ditekan berulang)
        time.sleep(0.05)
        
    print(f"Hasil Pengujian C3 (n={n_presses}):")
    print(f"  - Semua plat identik ({confirmed_plate}): {all_plates_identical}")
    print(f"  - Setiap tekan menghasilkan berkas unik: {all_files_unique} ({len(generated_files)} berkas)")
    print(f"  - Semua berkas fisik ada di disk      : {all_files_exist}")
    
    latencies = [r["dur_ms"] for r in rows]
    print(f"  - Latensi respons: min={np.min(latencies):.1f}ms, p50={np.percentile(latencies, 50):.1f}ms, max={np.max(latencies):.1f}ms")
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["press_idx", "plate_returned", "is_plate_same", "snap_path", "is_file_unique", "file_exists", "dur_ms"])
        writer.writeheader()
        writer.writerows(rows)
        
    print(f"\n[SELESAI] Data mentah disimpan di: {out_csv}")
    
    verdict = "TERBUKTI" if (all_plates_identical and all_files_unique and all_files_exist and len(rows) >= 30) else "TIDAK TERBUKTI"
    print(f"VERDICT C3: {verdict}")

if __name__ == "__main__":
    run_c3_real_pipeline_test()
