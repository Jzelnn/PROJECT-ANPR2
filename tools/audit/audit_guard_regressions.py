"""
Suite Uji Regresi Freshness Guard & Konsistensi Kontrak (A4)
Menguji 4 skenario regresi dengan n >= 30 ulangan per skenario:
(a) Kendaraan keluar dari ROI, request tiba < 1.5s kemudian (C4 - no stale plate leakage).
(b) Stream kamera beku / terputus > 600ms (no stale plate returned).
(c) Antrean 2 kendaraan di gerbang (sistem mengunci kendaraan depan di dispenser).
(d) Kendaraan diam lama di dispenser (> 5s, track tidak boleh dibuang / dropped).

Hasil disimpan ke output/audit/guard_regression_YYYYMMDD_HHMM.csv
"""
import os
import sys
import time
import csv
import datetime
try:
    import psutil
except ImportError:
    psutil = None
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from backend import app

def normalize_plate(p):
    if not p:
        return ""
    return "".join(c for c in str(p).upper() if c.isalnum())

def run_guard_regressions():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    os.makedirs("output/audit", exist_ok=True)
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    out_csv = f"output/audit/guard_regression_{timestamp_str}.csv"
    
    if psutil is not None:
        try:
            proc = psutil.Process()
            proc.cpu_affinity([0, 1, 2, 3])
            print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
        except Exception as e:
            print(f"[WARN] Gagal set affinity: {e}")
            
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    # Muat beberapa frame video uji
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    for _ in range(5):
        ret, frm = cap.read()
        if ret and frm is not None:
            frames.append(frm)
    cap.release()
    print(f"[INFO] Frame test_car.mp4 dimuat: {len(frames)} frame")
    
    g_in = app.GATES["IN"]
    cm = g_in.confirmation_manager
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker
    
    n_runs = 30
    fieldnames = [
        "scenario", "trial_idx", "expected_plate", "returned_plate",
        "passed", "dur_ms", "res_source", "details"
    ]
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        
    print("=" * 85)
    print("AUDIT A4: UJI REGRESI FRESHNESS GUARD (4 SKENARIO x n=30)")
    print(f"Output File: {out_csv}")
    print("=" * 85)
    
    scenarios_summary = {}
    
    # -------------------------------------------------------------------------
    # Skenario (a): Kendaraan keluar ROI, request tiba < 1.5s kemudian (C4)
    # Kontrak C4: Tidak boleh membocorkan plat mobil yang sudah keluar.
    # -------------------------------------------------------------------------
    print("\n[SKENARIO A] Uji Kebocoran Plat Setelah Kendaraan Keluar ROI (< 1.5s pasca-exit)...")
    pass_a = 0
    for rep in range(1, n_runs + 1):
        cm.reset()
        csm.running = True
        siw.running = True
        
        # Simulasikan mobil sempat terkonfirmasi di ROI
        now = time.time()
        csm.latest_frame = frames[0].copy()
        csm.latest_frame_time = now
        siw.last_processed_frame_time = now
        siw.last_payload = {"timestamp": now}
        
        # Buat track aktif terkonfirmasi
        _, trk = cm.get_or_create_track(1, [200, 200, 600, 600])
        trk.inside_interest_area = True
        trk.ever_inside_roi = True
        trk.lifecycle_state = "ACTIVE"
        trk.status = "CONFIRMED"
        trk.best_candidate_display = "B 902 JRN"
        trk.best_candidate_conf = 0.95
        trk.last_seen = now
        
        # Mobil sekarang KELUAR dari ROI (0.5 detik lalu)
        t_exit = time.time() - 0.5
        trk.inside_interest_area = False
        trk.lifecycle_state = "EXITING"
        trk.status = "DEPARTED"
        trk.frames_missing = 2
        trk.last_seen = t_exit
        
        # Request tiba < 1.5s setelah keluar
        t_req0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t_req0) * 1000.0
        
        data = res.get_json() or {}
        alpr_data = data.get("data", {}).get("alpr", [{}])[0]
        plates = alpr_data.get("alpr", {}).get("plates", [])
        ret_plate = plates[0].get("text", "") if plates else ""
        
        # C4 compliance: Plat HARUS KOSONG karena kendaraan sudah keluar
        passed = (ret_plate == "")
        if passed:
            pass_a += 1
            
        row = {
            "scenario": "A_DEPARTED_LEAK_GUARD",
            "trial_idx": rep,
            "expected_plate": "",
            "returned_plate": ret_plate,
            "passed": passed,
            "dur_ms": round(dur_ms, 2),
            "res_source": "stream_empty_fast" if ret_plate == "" else "leaked_plate",
            "details": f"trk_state={trk.lifecycle_state}, frames_missing={trk.frames_missing}"
        }
        with open(out_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writerow(row)
            
    scenarios_summary["A_DEPARTED_LEAK_GUARD"] = (pass_a, n_runs)
    print(f"--> Hasil Skenario A: {pass_a}/{n_runs} LULUS ({(pass_a/n_runs)*100:.1f}%)")
    
    # -------------------------------------------------------------------------
    # Skenario (b): Stream kamera beku / terputus > 600ms (Dead Camera)
    # -------------------------------------------------------------------------
    print("\n[SKENARIO B] Uji Kamera Freeze / Disconnect > 600ms...")
    pass_b = 0
    for rep in range(1, n_runs + 1):
        cm.reset()
        csm.running = True
        siw.running = True
        
        # Frame terakhir tiba 1.2 detik lalu (> 600ms)
        t_stale = time.time() - 1.2
        csm.latest_frame = frames[0].copy()
        csm.latest_frame_time = t_stale
        siw.last_processed_frame_time = t_stale
        siw.avg_infer_interval_ms = 100.0
        
        t_req0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t_req0) * 1000.0
        
        data = res.get_json() or {}
        alpr_data = data.get("data", {}).get("alpr", [{}])[0]
        plates = alpr_data.get("alpr", {}).get("plates", [])
        ret_plate = plates[0].get("text", "") if plates else ""
        
        # Freshness guard HARUS memotong menjadi kosong dalam waktu cepat (< 50ms)
        passed = (ret_plate == "" and dur_ms < 50.0)
        if passed:
            pass_b += 1
            
        row = {
            "scenario": "B_DEAD_CAMERA_GUARD",
            "trial_idx": rep,
            "expected_plate": "",
            "returned_plate": ret_plate,
            "passed": passed,
            "dur_ms": round(dur_ms, 2),
            "res_source": "stream_empty_fast",
            "details": f"frame_age={(time.time() - t_stale)*1000:.1f}ms > 600ms"
        }
        with open(out_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writerow(row)
            
    scenarios_summary["B_DEAD_CAMERA_GUARD"] = (pass_b, n_runs)
    print(f"--> Hasil Skenario B: {pass_b}/{n_runs} LULUS ({(pass_b/n_runs)*100:.1f}%)")
    
    # -------------------------------------------------------------------------
    # Skenario (c): Antrean 2 kendaraan di gerbang (Kunci mobil depan di dispenser)
    # -------------------------------------------------------------------------
    print("\n[SKENARIO C] Uji Antrean 2 Kendaraan (Memilih Mobil Terdepan di Dispenser)...")
    pass_c = 0
    for rep in range(1, n_runs + 1):
        cm.reset()
        csm.running = True
        siw.running = True
        now = time.time()
        csm.latest_frame = frames[0].copy()
        csm.latest_frame_time = now
        siw.last_processed_frame_time = now
        siw.last_payload = {"timestamp": now}
        
        # Mobil 1: Terdepan di dispenser (Track ID 1, konfirmasi plat B 902 JRN)
        _, trk1 = cm.get_or_create_track(1, [200, 200, 600, 600])
        trk1.inside_interest_area = True
        trk1.ever_inside_roi = True
        trk1.lifecycle_state = "ACTIVE"
        trk1.status = "CONFIRMED"
        trk1.best_candidate_display = "B 902 JRN"
        trk1.best_candidate_conf = 0.95
        trk1.last_seen = now
        
        # Mobil 2: Mengantre di belakang (Track ID 2, konfirmasi plat D 1234 ABC, baru tiba)
        _, trk2 = cm.get_or_create_track(2, [50, 50, 150, 150])
        trk2.inside_interest_area = False  # Di luar ROI dispenser utama
        trk2.ever_inside_roi = False
        trk2.lifecycle_state = "ACTIVE"
        trk2.status = "CONFIRMED"
        trk2.best_candidate_display = "D 1234 ABC"
        trk2.best_candidate_conf = 0.90
        trk2.last_seen = now
        
        t_req0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t_req0) * 1000.0
        
        data = res.get_json() or {}
        alpr_data = data.get("data", {}).get("alpr", [{}])[0]
        plates = alpr_data.get("alpr", {}).get("plates", [])
        ret_plate = plates[0].get("text", "") if plates else ""
        
        # Sistem WAJIB mengembalikan plat mobil depan di ROI dispenser
        passed = (normalize_plate(ret_plate) == normalize_plate("B 902 JRN"))
        if passed:
            pass_c += 1
            
        row = {
            "scenario": "C_TWO_CARS_QUEUE",
            "trial_idx": rep,
            "expected_plate": "B 902 JRN",
            "returned_plate": ret_plate,
            "passed": passed,
            "dur_ms": round(dur_ms, 2),
            "res_source": "fast_live",
            "details": f"trk1=ROI_ACTIVE, trk2=QUEUE_OUTSIDE_ROI"
        }
        with open(out_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writerow(row)
            
    scenarios_summary["C_TWO_CARS_QUEUE"] = (pass_c, n_runs)
    print(f"--> Hasil Skenario C: {pass_c}/{n_runs} LULUS ({(pass_c/n_runs)*100:.1f}%)")
    
    # -------------------------------------------------------------------------
    # Skenario (d): Kendaraan berhenti lama di dispenser (> 5s, track tidak boleh dropped)
    # -------------------------------------------------------------------------
    print("\n[SKENARIO D] Uji Kendaraan Berhenti Lama di Dispenser (> 5 detik)...")
    pass_d = 0
    for rep in range(1, n_runs + 1):
        cm.reset()
        csm.running = True
        siw.running = True
        
        # Simulasikan mobil berhenti di dispenser selama 6.0 detik
        # Frame kamera terus masuk (csm.latest_frame_time terus segar)
        t_stop_start = time.time()
        now = time.time()
        csm.latest_frame = frames[0].copy()
        csm.latest_frame_time = now
        siw.last_processed_frame_time = now
        siw.last_payload = {"timestamp": now}
        
        _, trk = cm.get_or_create_track(1, [200, 200, 600, 600])
        trk.inside_interest_area = True
        trk.ever_inside_roi = True
        trk.lifecycle_state = "ACTIVE"
        trk.status = "CONFIRMED"
        trk.best_candidate_display = "B 902 JRN"
        trk.best_candidate_conf = 0.95
        trk.first_seen = now - 6.0
        trk.last_seen = now  # Tracker terus melihat mobil di frame
        trk.frames_missing = 0
        
        t_req0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t_req0) * 1000.0
        
        data = res.get_json() or {}
        alpr_data = data.get("data", {}).get("alpr", [{}])[0]
        plates = alpr_data.get("alpr", {}).get("plates", [])
        ret_plate = plates[0].get("text", "") if plates else ""
        
        # Track TIDAK boleh di-drop dan respon harus instan (< 50ms)
        passed = (normalize_plate(ret_plate) == normalize_plate("B 902 JRN") and dur_ms < 50.0)
        if passed:
            pass_d += 1
            
        row = {
            "scenario": "D_PROLONGED_STATIONARY",
            "trial_idx": rep,
            "expected_plate": "B 902 JRN",
            "returned_plate": ret_plate,
            "passed": passed,
            "dur_ms": round(dur_ms, 2),
            "res_source": "fast_live",
            "details": f"stationary_duration=6.0s, last_seen_fresh=True"
        }
        with open(out_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writerow(row)
            
    scenarios_summary["D_PROLONGED_STATIONARY"] = (pass_d, n_runs)
    print(f"--> Hasil Skenario D: {pass_d}/{n_runs} LULUS ({(pass_d/n_runs)*100:.1f}%)")
    
    print("\n" + "=" * 85)
    print("RINGKASAN UJI REGRESI FRESHNESS GUARD (A4):")
    for scn, (p, total) in scenarios_summary.items():
        print(f"  {scn:25s}: {p}/{total} LULUS ({(p/total)*100:.1f}%)")
    print("=" * 85)
    print(f"Semua data mentah tersimpan di: {out_csv}")

if __name__ == "__main__":
    run_guard_regressions()
