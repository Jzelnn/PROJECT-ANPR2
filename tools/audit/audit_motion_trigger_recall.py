"""
Audit Recall & Latensi Bangun Pemicu Gerak (Motion Trigger) pada Rekaman Nyata
Menguji apakah kendaraan benar-benar terdeteksi (% recall) dan mengukur latensi bangun (wake-up latency),
serta membandingkan efisiensi CPU riil ketika deteksi TIDAK dilewatkan (recall tinggi).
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

def run_motion_trigger_audit():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/motion_trigger_recall_raw.csv"
    
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")
        
    clips = [
        ("IN", "test/videos/test_car.mp4"),
        ("OUT", "test/videos/test_car_out.mp4")
    ]
    
    # -------------------------------------------------------------
    # Implementasi 3 Varian Detektor Gerak di Area ROI
    # -------------------------------------------------------------
    class ConsecutiveDiffMotion:
        """Varian 1: Frame differencing berurutan (prototipe lama)"""
        def __init__(self, roi=[0.10, 0.15, 0.90, 0.95], thresh_pct=0.015):
            self.roi = roi
            self.thresh_pct = thresh_pct
            self.prev_gray = None
        def check(self, frame):
            h, w = frame.shape[:2]
            y1, x1, y2, x2 = int(self.roi[0]*h), int(self.roi[1]*w), int(self.roi[2]*h), int(self.roi[3]*w)
            gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (21, 21), 0)
            if self.prev_gray is None:
                self.prev_gray = gray
                return True, 1.0 # Frame pertama dianggap trigger
            diff = cv2.absdiff(self.prev_gray, gray)
            self.prev_gray = gray
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            non_zero = np.count_nonzero(thresh)
            pct = non_zero / float(max(1, (y2 - y1) * (x2 - x1)))
            return (pct >= self.thresh_pct), pct

    class AdaptiveMOG2Motion:
        """Varian 2: Background Subtractor MOG2 adaptif"""
        def __init__(self, roi=[0.10, 0.15, 0.90, 0.95], min_area=500):
            self.roi = roi
            self.min_area = min_area
            self.subtractor = cv2.createBackgroundSubtractorMOG2(history=100, varThreshold=36, detectShadows=False)
        def check(self, frame):
            h, w = frame.shape[:2]
            y1, x1, y2, x2 = int(self.roi[0]*h), int(self.roi[1]*w), int(self.roi[2]*h), int(self.roi[3]*w)
            roi_crop = frame[y1:y2, x1:x2]
            mask = self.subtractor.apply(roi_crop)
            non_zero = np.count_nonzero(mask)
            pct = non_zero / float(max(1, (y2 - y1) * (x2 - x1)))
            return (non_zero >= self.min_area), pct

    class TunedRoiDiffMotion:
        """Varian 3: Frame Differencing Terkalibrasi (Thresh lebih realistis untuk gerak kendaraan lambat)"""
        def __init__(self, roi=[0.10, 0.15, 0.90, 0.95], thresh_pct=0.003, pixel_diff_thresh=18):
            self.roi = roi
            self.thresh_pct = thresh_pct
            self.pixel_diff_thresh = pixel_diff_thresh
            self.prev_gray = None
        def check(self, frame):
            h, w = frame.shape[:2]
            y1, x1, y2, x2 = int(self.roi[0]*h), int(self.roi[1]*w), int(self.roi[2]*h), int(self.roi[3]*w)
            gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (15, 15), 0)
            if self.prev_gray is None:
                self.prev_gray = gray
                return True, 1.0
            diff = cv2.absdiff(self.prev_gray, gray)
            self.prev_gray = gray
            _, thresh = cv2.threshold(diff, self.pixel_diff_thresh, 255, cv2.THRESH_BINARY)
            non_zero = np.count_nonzero(thresh)
            pct = non_zero / float(max(1, (y2 - y1) * (x2 - x1)))
            return (pct >= self.thresh_pct), pct

    print("=" * 80)
    print("AUDIT EVALUASI RECALL & LATENSI BANGUN PEMICU GERAK (MOTION TRIGGER)")
    print("=" * 80)
    
    rows = []
    
    for g_id, v_path in clips:
        cap = cv2.VideoCapture(v_path)
        frames = []
        while cap.isOpened():
            ret, frm = cap.read()
            if not ret: break
            frames.append(frm)
        cap.release()
        
        # 1. Tentukan Ground Truth Keberadaan Kendaraan di ROI per Frame
        gt_veh_present = []
        for f_idx, frm in enumerate(frames):
            v_res = app.vehicle_model.predict(frm, conf=0.35, imgsz=384, verbose=False)
            has_veh_roi = False
            if v_res and len(v_res[0].boxes) > 0:
                for b_obj in v_res[0].boxes:
                    bx = b_obj.xyxy[0].cpu().numpy()
                    h, w = frm.shape[:2]
                    cx, cy = (bx[0] + bx[2]) / (2.0 * w), (bx[1] + bx[3]) / (2.0 * h)
                    # Cek apakah centroid di ROI [0.10, 0.15, 0.90, 0.95]
                    if 0.10 <= cy <= 0.90 and 0.15 <= cx <= 0.95:
                        has_veh_roi = True
                        break
            gt_veh_present.append(has_veh_roi)
            
        first_veh_frame = next((i + 1 for i, v in enumerate(gt_veh_present) if v), None)
        print(f"\n--> Gerbang {g_id} ({v_path}, {len(frames)} frames): Kendaraan pertama masuk ROI di Frame {first_veh_frame}")
        
        # 2. Uji Masing-masing Detektor Gerak
        detectors = [
            ("Old_ConsecutiveDiff_1.5pct", ConsecutiveDiffMotion(thresh_pct=0.015)),
            ("Tuned_RoiDiff_0.3pct", TunedRoiDiffMotion(thresh_pct=0.003, pixel_diff_thresh=18)),
            ("Adaptive_MOG2", AdaptiveMOG2Motion(min_area=400))
        ]
        
        for det_name, det in detectors:
            tp, fn, fp, tn = 0, 0, 0, 0
            first_trigger_frame = None
            
            for f_idx, frm in enumerate(frames):
                frame_num = f_idx + 1
                gt = gt_veh_present[f_idx]
                triggered, motion_score = det.check(frm)
                
                if triggered and first_trigger_frame is None and gt:
                    first_trigger_frame = frame_num
                    
                if gt and triggered:
                    tp += 1
                elif gt and not triggered:
                    fn += 1
                elif not gt and triggered:
                    fp += 1
                else:
                    tn += 1
                    
                rows.append({
                    "gate": g_id,
                    "video": v_path,
                    "detector": det_name,
                    "frame_idx": frame_num,
                    "gt_vehicle_in_roi": gt,
                    "motion_triggered": triggered,
                    "motion_score": round(float(motion_score), 4),
                    "classification": "TP" if (gt and triggered) else ("FN" if (gt and not triggered) else ("FP" if (not gt and triggered) else "TN"))
                })
                
            recall = (tp / (tp + fn) * 100.0) if (tp + fn) > 0 else 0.0
            precision = (tp / (tp + fp) * 100.0) if (tp + fp) > 0 else 0.0
            
            # Latensi bangun (wake-up latency): selisih frame dari pertama ada mobil hingga bangun
            wake_delta_frames = (first_trigger_frame - first_veh_frame) if (first_trigger_frame and first_veh_frame) else 999
            wake_latency_ms = max(0, wake_delta_frames * (1000.0 / 10.0)) # 10 FPS
            
            print(f"    Detektor: {det_name:<26} -> Recall={recall:5.1f}% (TP={tp}, FN={fn}), Precision={precision:5.1f}%, WakeFrame=F{first_trigger_frame} (Latensi Bangun={wake_latency_ms:.1f}ms, Delta={wake_delta_frames} frame)")

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        fieldnames = ["gate", "video", "detector", "frame_idx", "gt_vehicle_in_roi", "motion_triggered", "motion_score", "classification"]
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"\n[OK] Data mentah recall & latensi bangun disimpan di: {out_csv}")

if __name__ == "__main__":
    run_motion_trigger_audit()
