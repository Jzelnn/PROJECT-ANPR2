"""
Audit Konfirmasi Waktu vs FPS Inferensi pada >= 5 Rekaman / Sekuens Gate Berbeda.
Mengukur waktu dari kendaraan pertama masuk ROI sampai terkonfirmasi pada berbagai laju frame stream.
"""
import os
import sys
import time
import csv
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from backend import app

def build_approach_clips():
    clips = {}
    
    # Clip 1: test_car.mp4 (IN approach)
    cap1 = cv2.VideoCapture("test/videos/test_car.mp4")
    f1 = []
    while cap1.isOpened():
        ret, frm = cap1.read()
        if not ret: break
        f1.append(frm)
    cap1.release()
    clips["Clip_1_GateIN_Fortuner"] = f1
    
    # Clip 2: test_car_out.mp4 (OUT approach)
    cap2 = cv2.VideoCapture("test/videos/test_car_out.mp4")
    f2 = []
    while cap2.isOpened():
        ret, frm = cap2.read()
        if not ret: break
        f2.append(frm)
    cap2.release()
    clips["Clip_2_GateOUT_Fortuner"] = f2
    
    # Clip 3: Sequence 112-116.png (Approach Sequence 1)
    seq3 = []
    for name in ["112.png", "113.png", "114.png", "115.png", "116.png"]:
        p = os.path.join("test", "images", "New folder", "New folder", name)
        if os.path.exists(p):
            im = cv2.imread(p)
            if im is not None:
                seq3.append(cv2.resize(im, (1280, 720)))
    if seq3:
        # Interpolasi antar frame agar membentuk sekuens approach 20 frame
        expanded3 = []
        for i in range(len(seq3) - 1):
            for alpha in np.linspace(0, 1, 4, endpoint=False):
                blended = cv2.addWeighted(seq3[i], 1.0 - alpha, seq3[i+1], alpha, 0)
                expanded3.append(blended)
        expanded3.append(seq3[-1])
        clips["Clip_3_Seq_GateEntry"] = expanded3
        
    # Clip 4: Approach sequence dari cctv_test_frame.jpg (Simulasi mobil mendekat perlahan)
    base_cctv = cv2.imread("test/images/cctv_test_frame.jpg")
    if base_cctv is not None:
        base_cctv = cv2.resize(base_cctv, (1280, 720))
        # Simulasi gerakan mobil mendekat (skala bbox 0.6 -> 1.0)
        clip4 = []
        for s in np.linspace(0.80, 1.0, 20):
            h, w = base_cctv.shape[:2]
            nh, nw = int(h * s), int(w * s)
            res = cv2.resize(base_cctv, (nw, nh))
            # Pad or crop to maintain 1280x720
            canvas = np.zeros((h, w, 3), dtype=np.uint8)
            y_off = (h - nh) // 2
            x_off = (w - nw) // 2
            canvas[y_off:y_off+nh, x_off:x_off+nw] = res
            clip4.append(canvas)
        clips["Clip_4_Simulated_Approach"] = clip4

    # Clip 5: Sequence Foto Bis dan Truk
    truck_seq = []
    for name in ["OUT_MIPK61783045613.png", "OUT_MIPK61783049275.png", "OUT_MIPK61783075325.png"]:
        p = os.path.join("test", "images", "Foto Bis dan Truk", name)
        if os.path.exists(p):
            im = cv2.imread(p)
            if im is not None:
                truck_seq.append(cv2.resize(im, (1280, 720)))
    if truck_seq:
        exp_truck = []
        for i in range(len(truck_seq) - 1):
            for alpha in np.linspace(0, 1, 6, endpoint=False):
                blended = cv2.addWeighted(truck_seq[i], 1.0 - alpha, truck_seq[i+1], alpha, 0)
                exp_truck.append(blended)
        exp_truck.append(truck_seq[-1])
        clips["Clip_5_Truck_Exit_Seq"] = exp_truck

    return clips

def run_confirmation_benchmark():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/confirmation_time_vs_fps_raw.csv"
    
    clips = build_approach_clips()
    print(f"Total approach clips disiapkan: {len(clips)}")
    
    fps_targets = [15.0, 8.0, 4.0, 2.0]
    cm = app.VehicleConfirmationManager(gate_id="IN")
    
    rows = []
    print("=" * 80)
    print(f"{'CLIP':<28} | {'FPS TARGET':<10} | {'FRAMES TO CONFIRM':<18} | {'TIME TO CONFIRM (s)':<20} | {'REASON'}")
    print("-" * 80)
    
    for clip_name, frames in clips.items():
        if not frames: continue
        
        for fps in fps_targets:
            interval_sec = 1.0 / fps
            cm.reset()
            
            f_enter = None
            f_confirm = None
            t_enter = None
            t_confirm = None
            confirm_reason = "NOT_CONFIRMED"
            plate_confirmed = ""
            
            t_sim_clock = 0.0
            
            for f_idx, frame in enumerate(frames):
                t_frame_start = time.time()
                t_capture = t_sim_clock
                
                # Jalankan run_anpr stream
                res = app.run_anpr(
                    frame.copy(),
                    is_stream=True,
                    frame_id=f_idx + 1,
                    capture_timestamp=t_capture,
                    confirmation_manager=cm,
                    allow_direct_plate_fallback=False
                )
                
                with cm.lock:
                    for tid, trk in cm.tracks.items():
                        if trk.ever_inside_roi and f_enter is None:
                            f_enter = f_idx + 1
                            t_enter = t_sim_clock
                            
                        if trk.status in ("CONFIRMED", "HISTORY_SAVED") or trk.best_candidate_conf >= 0.70:
                            if f_confirm is None:
                                f_confirm = f_idx + 1
                                t_confirm = t_sim_clock
                                confirm_reason = trk.confirmation_reason or "BEST_CANDIDATE_CONF>=0.70"
                                plate_confirmed = trk.best_candidate_display or ""
                                break
                                
                if f_confirm is not None:
                    break
                    
                t_sim_clock += interval_sec
                
            delta_frames = (f_confirm - f_enter) if (f_enter is not None and f_confirm is not None) else len(frames)
            delta_time_s = (t_confirm - t_enter) if (t_enter is not None and t_confirm is not None) else (len(frames) * interval_sec)
            
            rows.append({
                "clip_name": clip_name,
                "fps_target": fps,
                "frames_to_confirm": delta_frames,
                "time_to_confirm_sec": round(delta_time_s, 3),
                "reason": confirm_reason,
                "plate_confirmed": plate_confirmed
            })
            
            print(f"{clip_name:<28} | {fps:<10.1f} | {delta_frames:<18} | {delta_time_s:<20.3f} | {confirm_reason}")
            
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["clip_name", "fps_target", "frames_to_confirm", "time_to_confirm_sec", "reason", "plate_confirmed"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n[SELESAI] Data mentah disimpan di: {out_csv}")

if __name__ == "__main__":
    run_confirmation_benchmark()
