"""
Benchmark Kapasitas Pipeline Penuh (OCR Aktif, 4 Core Affinity)
Membandingkan beban CPU dan FPS saat Gerbang Sepi vs Gerbang Ramai,
serta menguji prototipe Pemicu Gerak (Frame Differencing di ROI).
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

def measure_cpu_during(func, duration_sec=5.0):
    proc = psutil.Process()
    # Pemanasan counter CPU psutil
    proc.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None)
    
    t_end = time.time() + duration_sec
    iter_count = 0
    t0 = time.time()
    
    while time.time() < t_end:
        func()
        iter_count += 1
        
    actual_dur = time.time() - t0
    cpu_proc = proc.cpu_percent(interval=None)
    cpu_sys = psutil.cpu_percent(interval=None)
    fps = iter_count / actual_dur
    lat_ms = (actual_dur / iter_count) * 1000.0
    rss_mb = proc.memory_info().rss / (1024 * 1024)
    
    return {
        "fps": round(fps, 2),
        "lat_ms": round(lat_ms, 2),
        "cpu_proc_pct": round(cpu_proc, 1),
        "cpu_sys_pct": round(cpu_sys, 1),
        "rss_mb": round(rss_mb, 1)
    }

def run_capacity_audit():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/capacity_full_pipeline_raw.csv"
    
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")
        
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    car_frames = []
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret: break
        car_frames.append(frm)
    cap.release()
    empty_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    
    print("=" * 75)
    print("BENCHMARK KAPASITAS PIPELINE PENUH (OCR AKTIF, 4 CORE AFFINITY)")
    print("=" * 75)
    
    cm_in = app.VehicleConfirmationManager(gate_id="IN")
    cm_out = app.VehicleConfirmationManager(gate_id="OUT")
    
    rows = []
    
    # -----------------------------------------------------------------
    # 1. GERBANG RAMAI (BUSY GATE) - MOBIL TERUS MENERUS DI ROI + OCR
    # -----------------------------------------------------------------
    print("\n--> 1. Mengukur Beban Gerbang Ramai (YOLO + Plate + OCR Aktif)...")
    car_idx = [0]
    def busy_work():
        frm = car_frames[car_idx[0] % len(car_frames)]
        car_idx[0] += 1
        _ = app.run_anpr(frm, is_stream=True, frame_id=car_idx[0], confirmation_manager=cm_in)
        
    m_busy = measure_cpu_during(busy_work, duration_sec=6.0)
    m_busy["scenario"] = "Gerbang_Ramai_Continuous"
    m_busy["motion_trigger"] = "Disabled"
    rows.append(m_busy)
    print(f"    Hasil: FPS={m_busy['fps']}, CPU Proc={m_busy['cpu_proc_pct']}%, CPU Sys={m_busy['cpu_sys_pct']}%, RAM={m_busy['rss_mb']}MB, Lat={m_busy['lat_ms']}ms")
    
    # -----------------------------------------------------------------
    # 2. GERBANG SEPI (QUIET/IDLE GATE) - TANPA PEMICU GERAK (BASELINE)
    # -----------------------------------------------------------------
    print("\n--> 2. Mengukur Beban Gerbang Sepi (Tanpa Pemicu Gerak / Raw Stream)...")
    idle_idx = [0]
    def idle_no_motion():
        idle_idx[0] += 1
        _ = app.run_anpr(empty_frame, is_stream=True, frame_id=idle_idx[0], confirmation_manager=cm_in)
        
    m_idle = measure_cpu_during(idle_no_motion, duration_sec=6.0)
    m_idle["scenario"] = "Gerbang_Sepi_RawStream"
    m_idle["motion_trigger"] = "Disabled"
    rows.append(m_idle)
    print(f"    Hasil: FPS={m_idle['fps']}, CPU Proc={m_idle['cpu_proc_pct']}%, CPU Sys={m_idle['cpu_sys_pct']}%, RAM={m_idle['rss_mb']}MB, Lat={m_idle['lat_ms']}ms")

    # -----------------------------------------------------------------
    # 3. PROTOTIPE PEMICU GERAK (MOTION TRIGGER / FRAME DIFFERENCING ROI)
    # -----------------------------------------------------------------
    print("\n--> 3. Mengukur Prototipe Pemicu Gerak (Frame Differencing di ROI)...")
    
    class MotionDetector:
        def __init__(self, roi_box=[0.10, 0.15, 0.90, 0.95], thresh_pct=0.015):
            self.roi = roi_box
            self.thresh_pct = thresh_pct
            self.prev_gray_roi = None
            
        def has_motion(self, frame):
            h, w = frame.shape[:2]
            y1, x1, y2, x2 = int(self.roi[0]*h), int(self.roi[1]*w), int(self.roi[2]*h), int(self.roi[3]*w)
            roi_crop = frame[y1:y2, x1:x2]
            gray = cv2.cvtColor(roi_crop, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (21, 21), 0)
            
            if self.prev_gray_roi is None:
                self.prev_gray_roi = gray
                return True
                
            delta = cv2.absdiff(self.prev_gray_roi, gray)
            self.prev_gray_roi = gray
            
            _, thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)
            non_zero = np.count_nonzero(thresh)
            pct = non_zero / float(max(1, (y2 - y1) * (x2 - x1)))
            return pct >= self.thresh_pct

    # A. Uji Gerbang Sepi DENGAN Pemicu Gerak
    md_idle = MotionDetector()
    idle_motion_idx = [0]
    def idle_with_motion():
        idle_motion_idx[0] += 1
        if md_idle.has_motion(empty_frame):
            _ = app.run_anpr(empty_frame, is_stream=True, frame_id=idle_motion_idx[0], confirmation_manager=cm_in)
        else:
            # Lewati AI, hemat CPU seketika!
            time.sleep(0.04) # 25 FPS stream pacing
            
    m_idle_motion = measure_cpu_during(idle_with_motion, duration_sec=6.0)
    m_idle_motion["scenario"] = "Gerbang_Sepi_WithMotionTrigger"
    m_idle_motion["motion_trigger"] = "Enabled"
    rows.append(m_idle_motion)
    print(f"    Hasil Sepi + Motion: FPS={m_idle_motion['fps']}, CPU Proc={m_idle_motion['cpu_proc_pct']}%, CPU Sys={m_idle_motion['cpu_sys_pct']}%, RAM={m_idle_motion['rss_mb']}MB, Lat={m_idle_motion['lat_ms']}ms")

    # B. Uji Gerbang Ramai DENGAN Pemicu Gerak (Mobil bergerak selalu memicu)
    md_busy = MotionDetector()
    busy_motion_idx = [0]
    def busy_with_motion():
        frm = car_frames[busy_motion_idx[0] % len(car_frames)]
        busy_motion_idx[0] += 1
        if md_busy.has_motion(frm):
            _ = app.run_anpr(frm, is_stream=True, frame_id=busy_motion_idx[0], confirmation_manager=cm_in)
            
    m_busy_motion = measure_cpu_during(busy_with_motion, duration_sec=6.0)
    m_busy_motion["scenario"] = "Gerbang_Ramai_WithMotionTrigger"
    m_busy_motion["motion_trigger"] = "Enabled"
    rows.append(m_busy_motion)
    print(f"    Hasil Ramai + Motion: FPS={m_busy_motion['fps']}, CPU Proc={m_busy_motion['cpu_proc_pct']}%, CPU Sys={m_busy_motion['cpu_sys_pct']}%, RAM={m_busy_motion['rss_mb']}MB, Lat={m_busy_motion['lat_ms']}ms")

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["scenario", "motion_trigger", "fps", "lat_ms", "cpu_proc_pct", "cpu_sys_pct", "rss_mb"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n[SELESAI] Data mentah disimpan di: {out_csv}")

if __name__ == "__main__":
    run_capacity_audit()
