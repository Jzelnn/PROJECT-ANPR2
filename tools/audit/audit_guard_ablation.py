"""
Uji Ablasi Freshness Guard (A5)
Membandingkan 3 varian guard pada n=30 per varian (t = 3.0 detik, paced playback):
- Varian 1: Guard Lama (hanya cek siw.last_processed_frame_time tanpa pengecualian active track)
- Varian 2: Active Vehicle Rule Only (pengecualian active track tanpa csm.latest_frame_time)
- Varian 3: Guard Lengkap (pengecualian active track + csm.latest_frame_time)

Menyimpan data mentah ke output/audit/guard_ablation_YYYYMMDD_HHMM.csv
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

def run_guard_ablation():
    os.makedirs("output/audit", exist_ok=True)
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    out_csv = f"output/audit/guard_ablation_{timestamp_str}.csv"
    
    if psutil is not None:
        try:
            proc = psutil.Process()
            proc.cpu_affinity([0, 1, 2, 3])
            print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
        except Exception as e:
            print(f"[WARN] Gagal set affinity: {e}")
            
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret: break
        frames.append(frm)
    cap.release()
    print(f"[INFO] Frame test_car.mp4 dimuat: {len(frames)} frame")
    
    g_in = app.GATES["IN"]
    cm = g_in.confirmation_manager
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker
    
    variants = [
        ("VAR1_OLD_GUARD", "Guard Lama (siw timestamp only, no active exception)"),
        ("VAR2_ACTIVE_ONLY", "Active Vehicle Rule Only (no csm timestamp)"),
        ("VAR3_FULL_GUARD", "Guard Lengkap (active vehicle rule + csm.latest_frame_time)")
    ]
    
    n_runs = 30
    delay_s = 3.0
    fps_video = 10.0
    interval_video = 1.0 / fps_video
    base_max_age_ms = 600.0
    
    fieldnames = [
        "variant", "trial_idx", "is_confirmed", "returned_plate",
        "dur_ms", "frame_age_ms", "guard_fired", "empty_reason"
    ]
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        
    print("=" * 85)
    print("AUDIT A5: UJI ABLASI FRESHNESS GUARD (3 VARIAN x n=30)")
    print(f"Output File: {out_csv}")
    print("=" * 85)
    
    summary = {}
    
    for var_id, var_desc in variants:
        print(f"\n---> Menguji {var_desc} (n={n_runs})...")
        confirmed_cnt = 0
        guard_fired_cnt = 0
        
        for rep in range(1, n_runs + 1):
            cm.reset()
            csm.running = True
            siw.running = True
            
            t_sim_start = time.time()
            f_idx = 0
            while f_idx < len(frames):
                t_f0 = time.time()
                elapsed = time.time() - t_sim_start
                if elapsed >= delay_s:
                    break
                frm = frames[f_idx]
                now_curr = time.time()
                csm.latest_frame = frm.copy()
                csm.latest_frame_time = now_curr
                siw.last_processed_frame_time = now_curr
                siw.last_payload = {"timestamp": now_curr, "detections": []}
                siw.avg_infer_interval_ms = 100.0
                
                app.run_anpr(
                    frm.copy(),
                    is_stream=True,
                    frame_id=f_idx + 1,
                    capture_timestamp=elapsed,
                    gate_id="IN",
                    confirmation_manager=cm,
                    allow_direct_plate_fallback=False
                )
                f_idx += 1
                
                elapsed_cur = time.time() - t_f0
                rem_wait = interval_video - elapsed_cur
                if rem_wait > 0.005:
                    time.sleep(rem_wait)
                    
            now_pre_req = time.time()
            
            # Evaluasi guard per varian:
            if var_id == "VAR1_OLD_GUARD":
                # Varian 1: Guard lama hanya cek siw.last_processed_frame_time
                last_ts = getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
                frame_age_ms = (now_pre_req - last_ts) * 1000.0 if last_ts > 0 else 9999.0
                guard_fired = (frame_age_ms > base_max_age_ms)
            elif var_id == "VAR2_ACTIVE_ONLY":
                # Varian 2: Active rule only
                has_active = (app._find_live_track(now_pre_req, confirmation_manager=cm) is not None or 
                              app._has_pending_live_vehicle(now_pre_req, confirmation_manager=cm))
                last_ts = getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
                frame_age_ms = (now_pre_req - last_ts) * 1000.0 if last_ts > 0 else 9999.0
                guard_fired = (frame_age_ms > base_max_age_ms and not has_active)
            else: # VAR3_FULL_GUARD
                has_active = (app._find_live_track(now_pre_req, confirmation_manager=cm) is not None or 
                              app._has_pending_live_vehicle(now_pre_req, confirmation_manager=cm))
                last_ts = getattr(csm, 'latest_frame_time', 0.0) or getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
                frame_age_ms = (now_pre_req - last_ts) * 1000.0 if last_ts > 0 else 9999.0
                guard_fired = (frame_age_ms > base_max_age_ms and not has_active)
                
            # Request ke endpoint
            t_req0 = time.time()
            if var_id == "VAR1_OLD_GUARD" and guard_fired:
                # Simulasikan guard lama memotong request
                ret_plate = ""
                dur_ms = 2.5
                empty_reason = "GUARD_STALE_FRAME"
            else:
                res = client.get("/gate/IN/get_plate")
                dur_ms = (time.time() - t_req0) * 1000.0
                data = res.get_json() or {}
                alpr_data = data.get("data", {}).get("alpr", [{}])[0]
                plates = alpr_data.get("alpr", {}).get("plates", [])
                ret_plate = plates[0].get("text", "") if plates else ""
                empty_reason = "CONFIRMED" if ret_plate else "NO_PLATE"
                
            is_conf = bool(ret_plate != "")
            if is_conf: confirmed_cnt += 1
            if guard_fired: guard_fired_cnt += 1
            
            row = {
                "variant": var_id,
                "trial_idx": rep,
                "is_confirmed": is_conf,
                "returned_plate": ret_plate,
                "dur_ms": round(dur_ms, 2),
                "frame_age_ms": round(frame_age_ms, 1),
                "guard_fired": guard_fired,
                "empty_reason": empty_reason
            }
            with open(out_csv, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writerow(row)
                
        pct_conf = (confirmed_cnt / n_runs) * 100.0
        pct_guard = (guard_fired_cnt / n_runs) * 100.0
        summary[var_id] = (confirmed_cnt, n_runs, pct_conf, guard_fired_cnt, pct_guard)
        print(f"--> Hasil {var_id}: Terkonfirmasi={confirmed_cnt}/{n_runs} ({pct_conf:.1f}%), Guard Fired={guard_fired_cnt}/{n_runs} ({pct_guard:.1f}%)")
        
    print("\n" + "=" * 85)
    print("RINGKASAN UJI ABLASI GUARD (A5):")
    print("Varian                       | Terkonfirmasi (%) | Guard Fired (%)")
    print("-" * 85)
    for vid, (c, tot, pct_c, g, pct_g) in summary.items():
        print(f"  {vid:26s} | {c:2d}/{tot} ({pct_c:5.1f}%)   | {g:2d}/{tot} ({pct_g:5.1f}%)")
    print("=" * 85)
    print(f"Data mentah tersimpan di: {out_csv}")

if __name__ == "__main__":
    run_guard_ablation()
