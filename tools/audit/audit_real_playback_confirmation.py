"""
Audit Konfirmasi Waktu Nyata (Paced Playback) & Validasi T4 (Persen Konfirmasi per Detik)
Mengukur konfirmasi pada rekaman gate nyata dengan pemutaran laju asli (bukan tight loop),
mencatat timestamp frame masuk ROI, deteksi plat, konfirmasi, dan durasi riil OCR ensemble.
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

def run_paced_confirmation_and_t4():
    os.makedirs("output/audit", exist_ok=True)
    out_conf_csv = "output/audit/confirmation_real_playback_raw.csv"
    out_t4_csv = "output/audit/t4_valid_paced_playback_raw.csv"
    
    # Batasi CPU ke 4 core (simulasi Mini PC)
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")
        
    app.app.config["TESTING"] = True
    client = app.app.test_client()
    
    videos = [
        ("IN_Fortuner_test_car", "test/videos/test_car.mp4", "IN"),
        ("OUT_Fortuner_test_car_out", "test/videos/test_car_out.mp4", "OUT")
    ]
    
    loaded_clips = {}
    for v_name, v_path, g_id in videos:
        cap = cv2.VideoCapture(v_path)
        f_list = []
        while cap.isOpened():
            ret, frm = cap.read()
            if not ret: break
            f_list.append(frm)
        cap.release()
        loaded_clips[v_name] = (f_list, g_id)
        print(f"Klip dimuat: {v_name} -> {len(f_list)} frame dari {v_path}")

    # =========================================================================
    # BAGIAN 1: WAKTU KONFIRMASI (BERBAGAI LAJU STREAM NYATA: 2, 4, 8, 12 FPS)
    # =========================================================================
    print("\n" + "=" * 75)
    print("BAGIAN 1: WAKTU KONFIRMASI DENGAN PEMUTARAN WAKTU NYATA (PACED PLAYBACK)")
    print("=" * 75)
    
    fps_targets = [12.0, 8.0, 4.0, 2.0]
    conf_rows = []
    
    for v_name, (frames, g_id) in loaded_clips.items():
        gate_ctx = app.GATES[g_id]
        cm = gate_ctx.confirmation_manager
        csm = gate_ctx.camera_stream_manager
        siw = gate_ctx.stream_inference_worker
        
        for fps in fps_targets:
            n_runs = 5
            interval_sec = 1.0 / fps
            print(f"\n--> Menguji {v_name} pada target {fps:.1f} FPS (Interval {interval_sec*1000:.1f}ms, n={n_runs})...")
            
            for run_idx in range(n_runs):
                cm.reset()
                csm.running = True
                
                f_enter = None
                t_enter = None
                f_plate = None
                t_plate = None
                f_conf = None
                t_conf = None
                ocr_dur_ms = 0.0
                plate_txt = ""
                
                t_playback_start = time.time()
                
                for f_idx, frm in enumerate(frames):
                    t_frame_start = time.time()
                    now_wall = t_frame_start - t_playback_start
                    
                    csm.latest_frame = frm.copy()
                    csm.latest_frame_time = time.time()
                    siw.last_processed_frame_time = time.time()
                    siw.avg_infer_interval_ms = interval_sec * 1000.0
                    
                    t0_anpr = time.time()
                    res = app.run_anpr(
                        frm.copy(),
                        is_stream=True,
                        frame_id=f_idx + 1,
                        capture_timestamp=now_wall,
                        gate_id=g_id,
                        confirmation_manager=cm,
                        allow_direct_plate_fallback=False
                    )
                    
                    with cm.lock:
                        for tid, trk in cm.tracks.items():
                            if trk.ever_inside_roi and f_enter is None:
                                f_enter = f_idx + 1
                                t_enter = now_wall
                            if (trk.last_plate_bbox or trk.best_plate_crop is not None) and f_plate is None:
                                f_plate = f_idx + 1
                                t_plate = now_wall
                            if (trk.status in ("CONFIRMED", "HISTORY_SAVED") or trk.best_candidate_conf >= 0.70) and f_conf is None:
                                f_conf = f_idx + 1
                                t_conf = now_wall
                                plate_txt = trk.best_candidate_display or ""
                                ocr_dur_ms = trk.ocr_infer_ms or getattr(trk, 'last_ocr_time', 0.0)
                                break
                                
                    if f_conf is not None:
                        break
                        
                    # Paced sleep: beri jeda agar pemutaran sesuai laju FPS nyata
                    elapsed_frame = time.time() - t_frame_start
                    rem_sleep = max(0.005, interval_sec - elapsed_frame)
                    time.sleep(rem_sleep)
                    
                # Tunggu toleransi ekstra 200ms jika OCR asinkron baru saja dikirim
                if f_conf is None:
                    time.sleep(0.30)
                    with cm.lock:
                        for tid, trk in cm.tracks.items():
                            if trk.status in ("CONFIRMED", "HISTORY_SAVED") or trk.best_candidate_conf >= 0.70:
                                f_conf = len(frames)
                                t_conf = time.time() - t_playback_start
                                plate_txt = trk.best_candidate_display or ""
                                break
                                
                d_frames = (f_conf - f_enter) if (f_enter is not None and f_conf is not None) else len(frames)
                d_time_s = (t_conf - t_enter) if (t_enter is not None and t_conf is not None) else (len(frames) * interval_sec)
                
                conf_rows.append({
                    "video": v_name,
                    "gate": g_id,
                    "target_fps": fps,
                    "run_idx": run_idx + 1,
                    "frame_enter": f_enter or 1,
                    "frame_plate_detected": f_plate or 0,
                    "frame_confirmed": f_conf or 0,
                    "delta_frames": d_frames,
                    "time_to_confirm_sec": round(d_time_s, 3),
                    "plate_returned": plate_txt,
                    "ocr_duration_ms": round(ocr_dur_ms, 1)
                })
                print(f"    Run {run_idx+1}: Masuk=F{f_enter}, Plat=F{f_plate}, Konfirm=F{f_conf} ({d_frames} frame, {d_time_s:.3f}s, Plat='{plate_txt}')")
                
    with open(out_conf_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["video", "gate", "target_fps", "run_idx", "frame_enter", "frame_plate_detected", "frame_confirmed", "delta_frames", "time_to_confirm_sec", "plate_returned", "ocr_duration_ms"])
        writer.writeheader()
        writer.writerows(conf_rows)
    print(f"\n[SELESAI] Data mentah waktu konfirmasi disimpan di: {out_conf_csv}")

    # =========================================================================
    # BAGIAN 2: PENGUKURAN T4 VALID (PERSEN TERKONFIRMASI PADA t = 0.5, 1, 1.5, 2, 3 dtk)
    # =========================================================================
    print("\n" + "=" * 75)
    print("BAGIAN 2: PENGUKURAN T4 ULANG DENGAN PEMUTARAN PACED REAL-TIME")
    print("=" * 75)
    
    t4_delays_sec = [0.5, 1.0, 1.5, 2.0, 3.0]
    t4_rows = []
    
    frames_in, _ = loaded_clips["IN_Fortuner_test_car"]
    fps_in = 10.0
    interval_in = 1.0 / fps_in
    
    g_in = app.GATES["IN"]
    cm_in = g_in.confirmation_manager
    csm_in = g_in.camera_stream_manager
    siw_in = g_in.stream_inference_worker
    
    n_t4_repeats = 10
    
    for delay_s in t4_delays_sec:
        confirmed_count = 0
        latencies_ms = []
        print(f"\n--> Menguji Penekanan Tombol pada t = {delay_s:.1f} detik (n={n_t4_repeats})...")
        
        for rep in range(n_t4_repeats):
            cm_in.reset()
            csm_in.running = True
            
            t_sim_start = time.time()
            f_idx = 0
            
            # Putar video secara paced sampai waktu mencapai delay_s
            while f_idx < len(frames_in):
                t_f0 = time.time()
                elapsed = time.time() - t_sim_start
                if elapsed >= delay_s:
                    break
                    
                frm = frames_in[f_idx]
                csm_in.latest_frame = frm.copy()
                csm_in.latest_frame_time = time.time()
                siw_in.last_processed_frame_time = time.time()
                siw_in.avg_infer_interval_ms = 100.0
                
                app.run_anpr(
                    frm.copy(),
                    is_stream=True,
                    frame_id=f_idx + 1,
                    capture_timestamp=elapsed,
                    gate_id="IN",
                    confirmation_manager=cm_in,
                    allow_direct_plate_fallback=False
                )
                f_idx += 1
                
                elapsed_cur = time.time() - t_f0
                time.sleep(max(0.005, interval_in - elapsed_cur))
                
            # Saat t = delay_s, Parkour POS memanggil /gate/IN/get_plate
            t_req0 = time.time()
            res = client.get("/gate/IN/get_plate")
            req_dur_ms = (time.time() - t_req0) * 1000.0
            latencies_ms.append(req_dur_ms)
            
            data = res.get_json() or {}
            alpr_data = data.get("data", {}).get("alpr", [{}])[0]
            plates = alpr_data.get("alpr", {}).get("plates", [])
            ret_plate = plates[0].get("text", "") if plates else ""
            
            is_conf = bool(ret_plate != "")
            if is_conf: confirmed_count += 1
            
            t4_rows.append({
                "delay_sec": delay_s,
                "repeat_idx": rep + 1,
                "is_confirmed": is_conf,
                "plate_returned": ret_plate,
                "dur_ms": round(req_dur_ms, 2)
            })
            
        pct = (confirmed_count / n_t4_repeats) * 100.0
        avg_lat = np.mean(latencies_ms)
        print(f"    Hasil t={delay_s:.1f}s: Terkonfirmasi={confirmed_count}/{n_t4_repeats} ({pct:.1f}%), Rata-rata Latensi={avg_lat:.1f}ms")
        
    with open(out_t4_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["delay_sec", "repeat_idx", "is_confirmed", "plate_returned", "dur_ms"])
        writer.writeheader()
        writer.writerows(t4_rows)
    print(f"\n[SELESAI] Data mentah validasi T4 disimpan di: {out_t4_csv}")

if __name__ == "__main__":
    run_paced_confirmation_and_t4()
