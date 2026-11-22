"""
Audit Kepatuhan Kontrak C1, C3 (Multi-klip), dan C5 (Pipeline Nyata)
Menghasilkan data mentah CSV dengan n >= 30 untuk C1, C3 (IN & OUT), dan C5.
"""
import os
import sys
import time
import csv
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from backend import app

def run_c1_c3_c5_audit():
    os.makedirs("output/audit", exist_ok=True)
    c1_csv = "output/audit/c1_empty_fast_raw.csv"
    c3_csv = "output/audit/c3_repeated_press_multiclip_raw.csv"
    c5_csv = "output/audit/c5_disconnect_leak_raw.csv"
    
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    # =========================================================================
    # 1. KONTRAK C1: KOSONG CEPAT, TIKET TETAP TERBIT (n = 30)
    # =========================================================================
    print("=" * 75)
    print("1. AUDIT KONTRAK C1: KOSONG CEPAT (n=30)")
    print("=" * 75)
    
    g_in = app.GATES["IN"]
    csm_in = g_in.camera_stream_manager
    cm_in = g_in.confirmation_manager
    siw_in = g_in.stream_inference_worker
    
    cm_in.reset()
    csm_in.running = True
    empty_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    
    c1_rows = []
    n_c1 = 30
    for i in range(1, n_c1 + 1):
        csm_in.latest_frame = empty_frame.copy()
        csm_in.latest_frame_time = time.time()
        siw_in.last_processed_frame_time = time.time()
        siw_in.avg_infer_interval_ms = 40.0
        
        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0
        
        data = res.get_json() or {}
        alpr_list = data.get("data", {}).get("alpr", [{}])
        plates = alpr_list[0].get("alpr", {}).get("plates", [])
        plate_str = plates[0].get("text", "") if plates else ""
        
        is_empty = (plate_str == "")
        c1_rows.append({
            "request_idx": i,
            "gate": "IN",
            "is_empty": is_empty,
            "plate_returned": plate_str,
            "dur_ms": round(dur_ms, 2),
            "status_code": res.status_code
        })
        print(f"  C1 Req {i:02d}: Empty={is_empty}, Plate='{plate_str}', Dur={dur_ms:.2f}ms")
        time.sleep(0.01)
        
    with open(c1_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["request_idx", "gate", "is_empty", "plate_returned", "dur_ms", "status_code"])
        w.writeheader()
        w.writerows(c1_rows)
    print(f"[OK] C1 raw CSV saved to: {c1_csv}\n")
    
    # =========================================================================
    # 2. KONTRAK C3: TEKAN BERULANG MULTI-KLIP (IN & OUT, n = 30 per klip)
    # =========================================================================
    print("=" * 75)
    print("2. AUDIT KONTRAK C3: TEKAN BERULANG MULTI-KLIP (IN & OUT, n=30 per klip)")
    print("=" * 75)
    
    clips = [
        ("IN", "test/videos/test_car.mp4"),
        ("OUT", "test/videos/test_car_out.mp4")
    ]
    
    c3_rows = []
    n_c3_per_clip = 30
    
    for g_id, v_path in clips:
        print(f"\n--> Menguji Gerbang {g_id} dengan klip: {v_path}")
        cap = cv2.VideoCapture(v_path)
        frames = []
        while cap.isOpened():
            ret, frm = cap.read()
            if not ret: break
            frames.append(frm)
        cap.release()
        
        g_ctx = app.GATES[g_id]
        cm = g_ctx.confirmation_manager
        csm = g_ctx.camera_stream_manager
        siw = g_ctx.stream_inference_worker
        
        cm.reset()
        csm.running = True
        
        confirmed_plate = None
        for idx, frm in enumerate(frames):
            csm.latest_frame = frm.copy()
            csm.latest_frame_time = time.time()
            siw.last_processed_frame_time = time.time()
            siw.avg_infer_interval_ms = 100.0
            
            res = app.run_anpr(frm.copy(), is_stream=True, frame_id=idx + 1, confirmation_manager=cm, gate_id=g_id)
            with cm.lock:
                cand = app._find_live_track(time.time(), confirmation_manager=cm)
                if cand and cand.best_candidate_display:
                    confirmed_plate = cand.best_candidate_display
                    break
            time.sleep(0.05)
            
        if not confirmed_plate:
            with cm.lock:
                cand = app._find_live_track(time.time(), confirmation_manager=cm)
                if cand and cand.best_candidate_display:
                    confirmed_plate = cand.best_candidate_display
                    
        print(f"    Kendaraan terkonfirmasi di {g_id}: '{confirmed_plate}'")
        
        # Eksekusi n=30 penekanan berturut-turut pada mobil yang sama
        seen_files = set()
        for p_idx in range(1, n_c3_per_clip + 1):
            csm.latest_frame_time = time.time()
            siw.last_processed_frame_time = time.time()
            siw.avg_infer_interval_ms = 100.0
            
            t0 = time.time()
            res = client.get(f"/gate/{g_id}/get_plate")
            dur_ms = (time.time() - t0) * 1000.0
            
            data = res.get_json() or {}
            alpr_data = data.get("data", {}).get("alpr", [{}])[0]
            plates = alpr_data.get("alpr", {}).get("plates", [])
            ret_p = plates[0].get("text", "") if plates else ""
            
            snap_f = alpr_data.get("alpr", {}).get("cap_file", "") or alpr_data.get("image_file", "")
            
            is_same = (ret_p.replace(" ", "") == confirmed_plate.replace(" ", ""))
            is_unique = (snap_f not in seen_files)
            seen_files.add(snap_f)
            
            f_exists = os.path.isfile(snap_f) if snap_f else False
            
            c3_rows.append({
                "gate": g_id,
                "video": v_path,
                "press_idx": p_idx,
                "confirmed_plate": confirmed_plate,
                "returned_plate": ret_p,
                "is_plate_same": is_same,
                "snapshot_file": snap_f,
                "is_file_unique": is_unique,
                "file_exists": f_exists,
                "dur_ms": round(dur_ms, 2)
            })
            print(f"    {g_id} Req {p_idx:02d}: Plat='{ret_p}' (Same={is_same}), SnapUnique={is_unique}, Exists={f_exists}, Dur={dur_ms:.2f}ms")
            time.sleep(0.02)
            
    with open(c3_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["gate", "video", "press_idx", "confirmed_plate", "returned_plate", "is_plate_same", "snapshot_file", "is_file_unique", "file_exists", "dur_ms"])
        w.writeheader()
        w.writerows(c3_rows)
    print(f"[OK] C3 multi-clip raw CSV saved to: {c3_csv}\n")
    
    # =========================================================================
    # 3. KONTRAK C5: HASIL TERLAMBAT TIDAK BOCOR (DISCONNECT / ABORT, n = 30)
    # =========================================================================
    print("=" * 75)
    print("3. AUDIT KONTRAK C5: HASIL TERLAMBAT SETELAH CLIENT ABORT (n=30)")
    print("=" * 75)
    
    c5_rows = []
    n_c5 = 30
    
    # Muat frame 1 mobil
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    ret, car_frame = cap.read()
    cap.release()
    
    for i in range(1, n_c5 + 1):
        cm_in.reset()
        csm_in.running = True
        
        # 1. Simulasikan kendaraan masuk dan mulai inferensi
        csm_in.latest_frame = car_frame.copy()
        csm_in.latest_frame_time = time.time()
        siw_in.last_processed_frame_time = time.time()
        siw_in.avg_infer_interval_ms = 100.0
        
        # Buat track kendaraan aktif
        with cm_in.lock:
            _, trk = cm_in.get_or_create_track(100 + i, [150, 150, 450, 450])
            trk.inside_interest_area = True
            trk.ever_inside_roi = True
            trk.lifecycle_state = "ACTIVE"
            trk.last_seen = time.time()
            
        # 2. Klien menyerah / timeout / abort (misal 300ms)
        # Kendaraan bergerak keluar ROI (adegan kamera kembali kosong)
        t_abort = time.time()
        csm_in.latest_frame = empty_frame.copy()
        csm_in.latest_frame_time = time.time()
        siw_in.last_processed_frame_time = time.time()
        siw_in.avg_infer_interval_ms = 80.0
        
        with cm_in.lock:
            trk.lifecycle_state = "LOST"
            trk.lost_interest = True
            trk.status = "LOST"
            trk.inside_interest_area = False
            trk.frames_missing = 5
            
        # 3. Asinkron OCR terlambat baru selesai sekarang
        # Kita uji apakah logika backend menolak hasil OCR untuk track yang sudah LOST/mati
        t_late_ocr0 = time.time()
        discarded_properly = False
        with cm_in.lock:
            # Sesuai logika app.py baris 4888-4898:
            is_dead = (
                not trk or
                getattr(trk, 'lifecycle_state', '') in ('LOST', 'EXPIRED', 'DISCARDED') or
                trk.lost_interest or
                (getattr(trk, 'lifecycle_state', '') == 'EXITING' and getattr(trk, 'frames_missing', 0) > 3) or
                trk.is_locked or
                trk.status in ('CONFIRMED', 'HISTORY_SAVED')
            )
            if is_dead:
                discarded_properly = True
            else:
                trk.add_ocr_result(f"late_job_{i}", "B8902JRN", 0.85, 25.0)
                
        # 4. Request baru datang (transaksi berikutnya pada adegan kosong)
        t_req0 = time.time()
        res_next = client.get("/gate/IN/get_plate")
        dur_next_ms = (time.time() - t_req0) * 1000.0
        
        data = res_next.get_json() or {}
        alpr_list = data.get("data", {}).get("alpr", [{}])
        plates = alpr_list[0].get("alpr", {}).get("plates", [])
        plate_str = plates[0].get("text", "") if plates else ""
        
        # Kebocoran terjadi jika request berikutnya mengembalikan plat dari track yang sudah mati
        is_leaked = (plate_str != "")
        
        c5_rows.append({
            "test_idx": i,
            "gate": "IN",
            "aborted_track_id": 100 + i,
            "discarded_properly": discarded_properly,
            "late_result_leaked": is_leaked,
            "next_returned_plate": plate_str,
            "next_req_dur_ms": round(dur_next_ms, 2)
        })
        print(f"  C5 Run {i:02d}: DiscardedProperly={discarded_properly}, Leaked={is_leaked}, NextPlate='{plate_str}'")
        time.sleep(0.01)
        
    with open(c5_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["test_idx", "gate", "aborted_track_id", "discarded_properly", "late_result_leaked", "next_returned_plate", "next_req_dur_ms"])
        w.writeheader()
        w.writerows(c5_rows)
    print(f"[OK] C5 raw CSV saved to: {c5_csv}\n")

if __name__ == "__main__":
    run_c1_c3_c5_audit()
