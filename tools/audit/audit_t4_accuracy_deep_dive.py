"""
Audit Mendalam T4 dengan Ground Truth & Evaluasi Kebenaran Semantik
(n >= 30 per titik waktu delay: 0.5s, 1.0s, 1.5s, 2.0s, 3.0s)
Menyimpan ke output/audit/t4_deep_dive_YYYYMMDD_HHMM.csv tanpa menimpa data lama.
Menghitung % Benar, % Salah (Misread), dan % Kosong.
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

def run_t4_accuracy_deep_dive():
    os.makedirs("output/audit", exist_ok=True)
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    out_csv = f"output/audit/t4_deep_dive_{timestamp_str}.csv"
    
    # Batasi CPU ke 4 core (simulasi perangkat Mini PC)
    if psutil is not None:
        try:
            proc = psutil.Process()
            proc.cpu_affinity([0, 1, 2, 3])
            print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
        except Exception as e:
            print(f"[WARN] Gagal set affinity: {e}")
    else:
        print("[INFO] psutil tidak tersedia, menjalankan dengan default CPU affinity")
        
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    # Ground truth plat mobil pada test_car.mp4
    ground_truth_plate = "B 902 JRN"
    
    # Muat frame video
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    frames = []
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret:
            break
        frames.append(frm)
    cap.release()
    print(f"[INFO] Klip test_car.mp4 dimuat: {len(frames)} frame. Ground Truth Plat: {ground_truth_plate}")
    
    g_in = app.GATES["IN"]
    cm = g_in.confirmation_manager
    csm = g_in.camera_stream_manager
    siw = g_in.stream_inference_worker
    
    t_delays = [0.5, 1.0, 1.5, 2.0, 3.0]
    n_per_point = 30
    fps_video = 10.0
    interval_video = 1.0 / fps_video
    
    base_max_age_ms = float(os.environ.get("ANPR_GATE_FRAME_MAX_AGE_MS", "600"))
    
    fieldnames = [
        "delay_sec", "trial_idx", "plat_dibalas", "plat_benar", "status_kebenaran",
        "res_source", "dur_ms", "active_track_id", "track_status", "vehicle_in_roi",
        "frame_age_ms", "guard_tolerance_ms", "guard_fired", "empty_reason"
    ]
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        
    print("=" * 90)
    print("AUDIT MENDALAM T4: AKURASI SEMANTIK, LATENSI, RES_SOURCE & GUARD ABLATION")
    print(f"Output File: {out_csv}")
    print(f"Target: {len(t_delays)} titik waktu x {n_per_point} ulangan = {len(t_delays)*n_per_point} pengujian")
    print("=" * 90)
    
    summary_stats = {}
    
    for delay_s in t_delays:
        print(f"\n---> Memulai pengujian titik t = {delay_s:.1f} detik (n={n_per_point})...")
        benar_count = 0
        salah_count = 0
        kosong_count = 0
        dur_list = []
        
        for rep in range(1, n_per_point + 1):
            cm.reset()
            csm.running = True
            
            t_sim_start = time.time()
            f_idx = 0
            
            # Putar video secara paced sampai waktu elapsed mencapai delay_s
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
                    
            now_pre_req = time.time()
            last_ts = getattr(csm, 'latest_frame_time', 0.0) or getattr(siw, 'last_processed_frame_time', 0.0) or 0.0
            frame_age_ms = (now_pre_req - last_ts) * 1000.0 if last_ts > 0 else 9999.0
            avg_interval_ms = float(getattr(siw, "avg_infer_interval_ms", 0.0) or 0.0)
            guard_tolerance_ms = max(base_max_age_ms, 2.0 * avg_interval_ms)
            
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
            
            # Panggilan request /gate/IN/get_plate
            t_req0 = time.time()
            res = client.get("/gate/IN/get_plate")
            req_dur_ms = (time.time() - t_req0) * 1000.0
            dur_list.append(req_dur_ms)
            
            data = res.get_json() or {}
            alpr_data = data.get("data", {}).get("alpr", [{}])[0]
            plates = alpr_data.get("alpr", {}).get("plates", [])
            raw_ret_plate = plates[0].get("text", "") if plates else ""
            ret_plate_norm = normalize_plate(raw_ret_plate)
            gt_norm = normalize_plate(ground_truth_plate)
            
            if ret_plate_norm == "":
                status_kebenaran = "KOSONG"
                kosong_count += 1
            elif ret_plate_norm == gt_norm:
                status_kebenaran = "BENAR"
                benar_count += 1
            else:
                status_kebenaran = "SALAH"
                salah_count += 1
                
            empty_reason = "CONFIRMED"
            if status_kebenaran == "KOSONG":
                if guard_would_fire:
                    empty_reason = "GUARD_STALE_FRAME"
                elif not veh_in_roi:
                    empty_reason = "NO_VEHICLE_IN_ROI"
                elif has_pending:
                    empty_reason = "PENDING_WAIT_UNCONFIRMED"
                else:
                    empty_reason = "UNCONFIRMED_TRACK"
                    
            if status_kebenaran in ("BENAR", "SALAH"):
                res_source = "pending_wait" if req_dur_ms >= 100.0 else "fast_live"
            else:
                res_source = "stream_empty_fast" if guard_would_fire else ("pending_wait_unconfirmed" if has_pending else "stream_empty_fast")
                
            row_dict = {
                "delay_sec": delay_s,
                "trial_idx": rep,
                "plat_dibalas": raw_ret_plate,
                "plat_benar": ground_truth_plate,
                "status_kebenaran": status_kebenaran,
                "res_source": res_source,
                "dur_ms": round(req_dur_ms, 2),
                "active_track_id": active_track_id or "",
                "track_status": track_status,
                "vehicle_in_roi": veh_in_roi,
                "frame_age_ms": round(frame_age_ms, 1),
                "guard_tolerance_ms": round(guard_tolerance_ms, 1),
                "guard_fired": guard_would_fire,
                "empty_reason": empty_reason
            }
            
            with open(out_csv, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writerow(row_dict)
                
            if rep % 10 == 0 or rep == n_per_point:
                print(f"  Rep {rep:02d}: Status={status_kebenaran} ('{raw_ret_plate}'), Lat={req_dur_ms:.1f}ms, Source={res_source}, Reason={empty_reason}")
                
        pct_benar = (benar_count / n_per_point) * 100.0
        pct_salah = (salah_count / n_per_point) * 100.0
        pct_kosong = (kosong_count / n_per_point) * 100.0
        p50_lat = np.percentile(dur_list, 50)
        p95_lat = np.percentile(dur_list, 95)
        
        summary_stats[delay_s] = {
            "n": n_per_point,
            "benar": benar_count,
            "pct_benar": pct_benar,
            "salah": salah_count,
            "pct_salah": pct_salah,
            "kosong": kosong_count,
            "pct_kosong": pct_kosong,
            "p50_ms": p50_lat,
            "p95_ms": p95_lat
        }
        print(f"--> Selesai t={delay_s:.1f}s: BENAR={benar_count}/{n_per_point} ({pct_benar:.1f}%), SALAH={salah_count}/{n_per_point} ({pct_salah:.1f}%), KOSONG={kosong_count}/{n_per_point} ({pct_kosong:.1f}%), p50={p50_lat:.1f}ms, p95={p95_lat:.1f}ms")
        
    print("\n" + "=" * 90)
    print("RINGKASAN AKURASI DAN KEBENARAN SEMANTIK T4:")
    print("t (detik) |   BENAR (%)   |   SALAH/MISREAD (%)   |   KOSONG (%)   | Latensi p50 (ms)")
    print("-" * 90)
    for ds, st in summary_stats.items():
        print(f"  {ds:4.1f}s   | {st['benar']:2d} ({st['pct_benar']:5.1f}%) |   {st['salah']:2d} ({st['pct_salah']:5.1f}%)      |  {st['kosong']:2d} ({st['pct_kosong']:5.1f}%)   |    {st['p50_ms']:6.1f} ms")
    print("=" * 90)
    print(f"File hasil audit mentah tersimpan di: {out_csv}")

if __name__ == "__main__":
    run_t4_accuracy_deep_dive()
