"""
Audit & Visualisasi Kurva Perbedaan Frame Detektor Gerak (A7)
Membuktikan secara matematis dan grafis mengapa metode frame-differencing
konsekutif gagal (recall 3.3%) pada kendaraan yang berhenti di gardu.

Mencatat per-frame difference score ke output/audit/motion_diff_scores_per_frame_YYYYMMDD_HHMM.csv
Menghasilkan grafik PNG di output/audit/motion_diff_curve.png
"""
import os
import sys
import time
import csv
import datetime
import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def run_motion_diff_curve():
    os.makedirs("output/audit", exist_ok=True)
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    out_csv = f"output/audit/motion_diff_scores_per_frame_{timestamp_str}.csv"
    out_png = "output/audit/motion_diff_curve.png"
    
    clips = [
        ("IN", "test/videos/test_car.mp4", "Gate IN (test_car.mp4)"),
        ("OUT", "test/videos/test_car_out.mp4", "Gate OUT (test_car_out.mp4)")
    ]
    
    roi = [0.10, 0.15, 0.90, 0.95] # Area ROI gerbang
    thresh_pixel = 25
    thresh_pct = 0.015
    
    fieldnames = [
        "gate_id", "clip_name", "frame_idx", "timestamp_sec",
        "raw_pixel_diff_mean", "changed_pixels_count", "changed_pixels_pct",
        "threshold_pct", "motion_triggered", "vehicle_state"
    ]
    
    all_data = []
    plot_series = {}
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        
    print("=" * 85)
    print("AUDIT A7: PENCATATAN SKOR SELISIH FRAME & PLOT KURVA GERAK (MOTION DIFFERENCING)")
    print(f"Output CSV: {out_csv}")
    print(f"Output PNG: {out_png}")
    print("=" * 85)
    
    for gid, path, label in clips:
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        frames = []
        while cap.isOpened():
            ret, f = cap.read()
            if not ret: break
            frames.append(f)
        cap.release()
        
        print(f"\n[INFO] Memproses {label}: {len(frames)} frame @ {fps:.1f} FPS...")
        prev_gray = None
        series_pct = []
        series_sec = []
        
        for idx, frm in enumerate(frames):
            h, w = frm.shape[:2]
            y1, x1, y2, x2 = int(roi[0]*h), int(roi[1]*w), int(roi[2]*h), int(roi[3]*w)
            roi_crop = frm[y1:y2, x1:x2]
            gray = cv2.cvtColor(roi_crop, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (21, 21), 0)
            
            t_sec = idx / fps
            series_sec.append(t_sec)
            
            if prev_gray is None:
                # Frame 1: Belum ada referensi sebelumnya -> Secara naif di-trigger
                prev_gray = gray
                diff_mean = 0.0
                non_zero = (y2 - y1) * (x2 - x1)
                pct = 1.0 # 100%
                triggered = True
                state = "FRAME_1_FIRST_ARRIVAL"
            else:
                diff = cv2.absdiff(prev_gray, gray)
                prev_gray = gray
                diff_mean = float(np.mean(diff))
                _, thresh = cv2.threshold(diff, thresh_pixel, 255, cv2.THRESH_BINARY)
                non_zero = int(np.count_nonzero(thresh))
                total_roi_pixels = max(1, (y2 - y1) * (x2 - x1))
                pct = non_zero / float(total_roi_pixels)
                triggered = bool(pct >= thresh_pct)
                state = "VEHICLE_MOVING" if triggered else "VEHICLE_STATIONARY_AT_DISPENSER"
                
            series_pct.append(pct)
            
            row = {
                "gate_id": gid,
                "clip_name": os.path.basename(path),
                "frame_idx": idx + 1,
                "timestamp_sec": round(t_sec, 3),
                "raw_pixel_diff_mean": round(diff_mean, 3),
                "changed_pixels_count": non_zero,
                "changed_pixels_pct": round(pct, 5),
                "threshold_pct": thresh_pct,
                "motion_triggered": triggered,
                "vehicle_state": state
            }
            all_data.append(row)
            with open(out_csv, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writerow(row)
                
        plot_series[gid] = (series_sec, series_pct, label)
        tp_cnt = sum(1 for r in all_data if r["gate_id"] == gid and r["motion_triggered"])
        total_eval = len(frames)
        print(f"  {label}: Triggered={tp_cnt}/{total_eval} frame ({tp_cnt/total_eval*100:.1f}%)")
        
    # Buat Plot Kurva Selisih Frame
    plt.figure(figsize=(12, 6), dpi=300)
    colors = {"IN": "#1E40AF", "OUT": "#B91C1C"}
    
    for gid, (sec, pct, lbl) in plot_series.items():
        plt.plot(sec, np.array(pct) * 100.0, label=lbl, color=colors.get(gid, "black"), lw=2.0)
        
    plt.axhline(y=thresh_pct * 100.0, color="#DC2626", linestyle="--", lw=1.8, label=f"Threshold Pemicu Gerak ({thresh_pct*100:.1f}%)")
    plt.title("Analisis Kurva Perbedaan Frame Konsekutif (Consecutive Frame Differencing)\nMengapa Recall Hanya 3.3% Saat Kendaraan Berhenti di Gardu", fontsize=13, fontweight="bold", pad=12)
    plt.xlabel("Waktu Pemutaran Video (detik)", fontsize=11, labelpad=8)
    plt.ylabel("Persentase Piksel Berubah di ROI (%)", fontsize=11, labelpad=8)
    plt.grid(True, linestyle=":", alpha=0.6)
    
    # Anotasi visual
    plt.annotate("Frame 1: Trigger Naif (100%)\n(Belum ada frame pembanding)", xy=(0.0, 100.0), xytext=(0.4, 80.0),
                 arrowprops=dict(facecolor='black', shrink=0.08, width=1.5, headwidth=8),
                 fontsize=9, fontweight="bold", bbox=dict(boxstyle="round,pad=0.4", fc="#FEF3C7", ec="#D97706"))
                 
    plt.annotate("Kendaraan Diam di Dispenser:\nDelta Perbedaan Antar Frame ~ 0.0%\n(Pemicu GAGAL / Missed Detection)", xy=(1.5, 0.2), xytext=(1.2, 30.0),
                 arrowprops=dict(facecolor='#DC2626', shrink=0.08, width=1.5, headwidth=8),
                 fontsize=9, fontweight="bold", bbox=dict(boxstyle="round,pad=0.4", fc="#FEE2E2", ec="#DC2626"))
                 
    plt.legend(loc="upper right", frameon=True, framealpha=0.95)
    plt.tight_layout()
    plt.savefig(out_png)
    plt.close()
    
    print(f"\n[SELESAI] Plot berhasil disimpan di: {out_png}")
    print(f"Data skor selisih frame per detik tersimpan di: {out_csv}")

if __name__ == "__main__":
    run_motion_diff_curve()
