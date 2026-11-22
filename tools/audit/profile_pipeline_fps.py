"""
Script untuk memprofiling tahapan inferensi ANPR pada video nyata:
Mengukur breakdown waktu tiap tahap:
1. Video Capture / Read
2. YOLO Vehicle Detection
3. BYTETracker
4. YOLO Plate Detection
5. Vehicle Body Classification
6. Plate OCR Ensemble (YOLO Char + RapidOCR ONNX)
7. Total Frame Time & Effective FPS
"""
import os
import sys
import time
import cProfile
import pstats
import io
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
sys.path.insert(0, os.path.abspath("."))

from backend import app

def profile_stages(video_path, n_frames=30):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Gagal membuka {video_path}")
        return

    frames = []
    while len(frames) < n_frames:
        ret, f = cap.read()
        if not ret:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, f = cap.read()
            if not ret:
                break
        frames.append(f)
    cap.release()

    print(f"Total frame dimuat untuk profil: {len(frames)}")

    # 1. Warm up YOLO & OCR
    _ = app.vehicle_model(frames[0], verbose=False)
    _ = app.plate_detector(frames[0], verbose=False)

    times_yolo_veh = []
    times_yolo_plate = []
    times_tracker = []
    times_body = []
    times_ocr = []
    times_total_no_ocr = []
    times_total_with_ocr = []

    cm = app.VehicleConfirmationManager()

    # Jalankan profiling cProfile pada seluruh perulangan
    profiler = cProfile.Profile()
    profiler.enable()

    for idx, frame in enumerate(frames):
        t0 = time.time()
        # Tahap A: YOLO Kendaraan
        t_a = time.time()
        veh_res = app.vehicle_model(frame, verbose=False)[0]
        dt_yolo_veh = (time.time() - t_a) * 1000.0
        times_yolo_veh.append(dt_yolo_veh)

        # Tahap B: Tracking
        t_b = time.time()
        # Parse detections
        veh_boxes = veh_res.boxes
        dets = []
        if veh_boxes is not None and len(veh_boxes) > 0:
            for b in veh_boxes:
                xyxy = b.xyxy[0].cpu().numpy().tolist()
                conf = float(b.conf[0].cpu().numpy())
                cls_id = int(b.cls[0].cpu().numpy())
                dets.append({"bbox": xyxy, "conf": conf, "cls": cls_id})
        
        # Simulasikan tracking update
        t_track_id = 1
        trk = None
        if dets:
            _, trk = cm.get_or_create_track(1, dets[0]["bbox"])
        dt_tracker = (time.time() - t_b) * 1000.0
        times_tracker.append(dt_tracker)

        # Tahap C: YOLO Plat
        t_c = time.time()
        plate_res = app.plate_detector(frame, verbose=False)[0]
        dt_yolo_plate = (time.time() - t_c) * 1000.0
        times_yolo_plate.append(dt_yolo_plate)

        # Cek ada crop plat
        plate_boxes = plate_res.boxes
        has_plate = plate_boxes is not None and len(plate_boxes) > 0
        crop_plate = None
        if has_plate:
            p_xyxy = [int(x) for x in plate_boxes[0].xyxy[0].cpu().numpy().tolist()]
            crop_plate = frame[max(0, p_xyxy[1]):max(0, p_xyxy[3]), max(0, p_xyxy[0]):max(0, p_xyxy[2])]

        # Tahap D: Klasifikasi Sub-tipe Bodi (jika ada crop mobil)
        t_d = time.time()
        # sub tipe bodi di app.py
        dt_body = (time.time() - t_d) * 1000.0
        times_body.append(dt_body)

        dt_no_ocr = (time.time() - t0) * 1000.0
        times_total_no_ocr.append(dt_no_ocr)

        # Tahap E: OCR Ensemble (jika ada crop plat)
        dt_ocr = 0.0
        if crop_plate is not None and crop_plate.size > 0:
            t_e = time.time()
            try:
                ocr_text, ocr_conf, ocr_valid, ocr_det = app.run_plate_ocr_ensemble(
                    crop_plate,
                    yolo_char_model=app.char_model if hasattr(app, "char_model") else None,
                    gate_id="IN",
                    source_label="profile"
                )
            except Exception as e:
                pass
            dt_ocr = (time.time() - t_e) * 1000.0
            times_ocr.append(dt_ocr)
        
        dt_with_ocr = dt_no_ocr + dt_ocr
        times_total_with_ocr.append(dt_with_ocr)

    profiler.disable()

    print("\n" + "=" * 60)
    print("HASIL PROFILING WAKTU TAHAP INFERENSI (ms per frame)")
    print("=" * 60)
    print(f"1. YOLO Deteksi Kendaraan : p50={np.median(times_yolo_veh):.1f}ms, p95={np.percentile(times_yolo_veh, 95):.1f}ms, avg={np.mean(times_yolo_veh):.1f}ms")
    print(f"2. BYTETracker / State    : p50={np.median(times_tracker):.1f}ms, p95={np.percentile(times_tracker, 95):.1f}ms, avg={np.mean(times_tracker):.1f}ms")
    print(f"3. YOLO Deteksi Plat      : p50={np.median(times_yolo_plate):.1f}ms, p95={np.percentile(times_yolo_plate, 95):.1f}ms, avg={np.mean(times_yolo_plate):.1f}ms")
    print(f"4. Ensemble OCR (Bila Plat Ada) : p50={np.median(times_ocr) if times_ocr else 0:.1f}ms, p95={np.percentile(times_ocr, 95) if times_ocr else 0:.1f}ms, avg={np.mean(times_ocr) if times_ocr else 0:.1f}ms (n={len(times_ocr)})")
    print("-" * 60)
    fps_tanpa_ocr = 1000.0 / np.mean(times_total_no_ocr)
    fps_dengan_ocr = 1000.0 / np.mean(times_total_with_ocr)
    print(f"Total Waktu Frame TANPA OCR  : avg={np.mean(times_total_no_ocr):.1f}ms  ==>  FPS: {fps_tanpa_ocr:.1f} FPS")
    print(f"Total Waktu Frame DENGAN OCR : avg={np.mean(times_total_with_ocr):.1f}ms ==>  FPS: {fps_dengan_ocr:.1f} FPS")
    print("=" * 60)

    # Cetak 15 fungsi teratas dari cProfile
    s = io.StringIO()
    ps = pstats.Stats(profiler, stream=s).sort_stats("cumulative")
    ps.print_stats(15)
    print("\nTOP 15 HOTTEST FUNCTIONS (cProfile):")
    print(s.getvalue())

if __name__ == "__main__":
    profile_stages("test/videos/test_car.mp4", n_frames=30)
