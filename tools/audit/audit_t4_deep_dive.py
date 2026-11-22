"""
Audit Mendalam T4 & Analisis Freshness Guard (n >= 30 per titik waktu)
Menguji respons /get_plate pada t = 0.5, 1.0, 1.5, 2.0, 3.0 detik dengan pemutaran laju asli (paced playback).
Mencatat per-request: [PARKOUR_RES_SOURCE], status track, umur frame, guard aktif atau tidak,
serta mengukur % balasan kosong akibat freshness guard saat kendaraan jelas ada di ROI.
"""
import os
import sys
import time
import csv
import psutil
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from backend import app

def run_t4_deep_dive():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/t4_deep_dive_raw.csv"
    
    # Batasi CPU ke 4 core (simulasi perangkat Mini PC)
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")
        
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    # Muat frame video
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret: break
        frames.append(frm)
    cap.release()
    print(f"[INFO] Klip test_car.mp4 dimuat: {len(frames)} frame")
    
    g_in = app.GATES["IN"]
    cm = g_in.confirmation_manager
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker
    
    t_delays = [0.5, 1.0, 1.5, 2.0, 3.0]
    n_per_point = 30
    fps_video = 10.0
    interval_video = 1.0 / fps_video
    
    rows = []
    
    print("=" * 80)
    print("AUDIT MENDALAM T4: TELUSUR LATENSI, RES_SOURCE, UMUR FRAME & FRESHNESS GUARD")
    print(f"Target: {len(t_delays)} titik waktu x {n_per_point} ulangan = {len(t_delays)*n_per_point} pengujian")
    print("=" * 80)
    
    base_max_age_ms = float(os.environ.get("ANPR_GATE_FRAME_MAX_AGE_MS", "600"))
    
    fieldnames = ["delay_sec", "trial_idx", "is_confirmed", "plate_returned", "dur_ms", "res_source", "active_track_id", "track_status", "vehicle_in_roi", "frame_age_ms", "guard_tolerance_ms", "guard_fired", "empty_reason"]
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
    
    for delay_s in t_delays:
        print(f"\n---> Memulai pengujian titik t = {delay_s:.1f} detik (n={n_per_point})...")
        confirmed_count = 0
        guard_fired_count = 0
        vehicle_present_count = 0
        
        for rep in range(1, n_per_point + 1):
            cm.reset()
            csm.running = True
            
            t_sim_start = time.time()
            f_idx = 0
            
            # Putar video secara paced sampai waktu wall-clock mencapai delay_s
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
                    
            # Catat status track dan kesegaran frame TEPAT sebelum panggilan get_plate
            now_pre_req = time.time()
            last_ts = getattr(csm, 'latest_frame_time', 0.0) or getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
            frame_age_ms = (now_pre_req - last_ts) * 1000.0 if last_ts > 0 else 9999.0
            avg_interval_ms = float(getattr(siw, "avg_infer_interval_ms", 0.0) or 0.0)
            guard_tolerance_ms = max(base_max_age_ms, 2.0 * avg_interval_ms)
            
            # Periksa apakah ada kendaraan nyata di ROI saat ini
            veh_in_roi = False
            active_track_id = None
            track_status = "NONE"
            has_pending = False
            with cm.lock:
                for tid, trk in cm.tracks.items():
                    if trk.ever_inside_roi or trk.inside_interest_area:
                        veh_in_roi = True
                        active_track_id = tid
                        track_status = trk.status
                        if getattr(trk, "lifecycle_state", "") == "ACTIVE" and not trk.best_candidate_display:
                            has_pending = True
                        break
                        
            has_live_or_pending = bool(active_track_id and (track_status in ("CONFIRMED", "HISTORY_SAVED", "ANALYZING") or veh_in_roi))
            guard_would_fire = bool(frame_age_ms > guard_tolerance_ms and not has_live_or_pending)
            
            if veh_in_roi:
                vehicle_present_count += 1
                
            # Saat t = delay_s, Parkour POS memanggil /gate/IN/get_plate
            t_req0 = time.time()
            res = client.get("/gate/IN/get_plate")
            req_dur_ms = (time.time() - t_req0) * 1000.0
            
            data = res.get_json() or {}
            alpr_data = data.get("data", {}).get("alpr", [{}])[0]
            plates = alpr_data.get("alpr", {}).get("plates", [])
            ret_plate = plates[0].get("text", "") if plates else ""
            
            is_conf = bool(ret_plate != "")
            if is_conf:
                confirmed_count += 1
                
            # Tentukan klasifikasi alasan balasan
            empty_reason = "CONFIRMED"
            if not is_conf:
                if guard_would_fire:
                    empty_reason = "GUARD_STALE_FRAME"
                    guard_fired_count += 1
                elif not veh_in_roi:
                    empty_reason = "NO_VEHICLE_IN_ROI"
                elif has_pending:
                    empty_reason = "PENDING_WAIT_UNCONFIRMED"
                else:
                    empty_reason = "UNCONFIRMED_TRACK"
                    
            if is_conf:
                res_source = "pending_wait" if req_dur_ms >= 100.0 else "fast_live"
            else:
                res_source = "stream_empty_fast" if guard_would_fire else ("pending_wait_unconfirmed" if has_pending else "stream_empty_fast")
            
            row_dict = {
                "delay_sec": delay_s,
                "trial_idx": rep,
                "is_confirmed": is_conf,
                "plate_returned": ret_plate,
                "dur_ms": round(req_dur_ms, 2),
                "res_source": res_source,
                "active_track_id": active_track_id or "",
                "track_status": track_status,
                "vehicle_in_roi": veh_in_roi,
                "frame_age_ms": round(frame_age_ms, 1),
                "guard_tolerance_ms": round(guard_tolerance_ms, 1),
                "guard_fired": guard_would_fire,
                "empty_reason": empty_reason
            }
            rows.append(row_dict)
            with open(out_csv, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writerow(row_dict)
            
            if rep % 5 == 0 or rep == n_per_point:
                print(f"  Rep {rep:02d}: Conf={is_conf} ('{ret_plate}'), Lat={req_dur_ms:.1f}ms, FrameAge={frame_age_ms:.1f}ms, Guard={guard_would_fire}, Reason={empty_reason}")
                
        pct_conf = (confirmed_count / n_per_point) * 100.0
        pct_guard = (guard_fired_count / vehicle_present_count * 100.0) if vehicle_present_count > 0 else 0.0
        print(f"--> Selesai t={delay_s:.1f}s: Terkonfirmasi={confirmed_count}/{n_per_point} ({pct_conf:.1f}%), Balasan Kosong Akibat Guard={guard_fired_count}/{vehicle_present_count} ({pct_guard:.1f}%)")
        
    print(f"\n[SELESAI] Seluruh {len(rows)} data mentah T4 deep dive tersimpan di: {out_csv}")

if __name__ == "__main__":
    run_t4_deep_dive()
