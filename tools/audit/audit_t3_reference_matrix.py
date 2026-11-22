"""
tools/audit/audit_t3_reference_matrix.py
Tabel Referensi Tunggal & Rekonsiliasi Metrik FPS/CPU/OCR (T3):
1. Distribusi frame konfirmasi terpisah untuk Gate IN (test_car.mp4) vs Gate OUT (test_car_out.mp4)
2. Matrix Referensi Terstandarisasi:
   - Threads: 1, 2, 4
   - Gates: 1, 2, 4, 8
   - imgsz=384, durasi 3.0 detik, n=3 run per sel
   - Total CPU% dan Normalized CPU%
   - Panggilan OCR per detik dan durasi OCR (p50/p95)
Data disimpan di:
- output/audit/t3_confirmation_distribution.csv
- output/audit/t3_reference_matrix_raw.csv
"""
import os
import sys
import time
import csv
import threading
import cv2
import numpy as np
import psutil
import torch

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
sys.path.insert(0, os.path.abspath("."))
from backend import app

def run_t3():
    os.makedirs("output/audit", exist_ok=True)
    print("=" * 80)
    print("AUDIT T3: TABEL REFERENSI TUNGGAL FPS / CPU / OCR & REKONSILIASI METRIK")
    print("=" * 80)

    battery = psutil.sensors_battery()
    power_plugged = battery.power_plugged if battery else True
    num_cores = os.cpu_count() or 4
    proc = psutil.Process()

    print(f"Perangkat       : Windows x86-64 ({num_cores} Core Logis)")
    print(f"Mode Daya       : {'Plugged In (AC)' if power_plugged else 'Battery Mode'}")
    print(f"Resolusi Infer  : imgsz=384 tetap")
    print(f"Metode CPU%     : psutil.Process().cpu_percent(interval=None) durasi 3.0s")
    print("-" * 80)

    # -------------------------------------------------------------
    # BAGIAN A: DISTRIBUSI FRAME KONFIRMASI (IN vs OUT TERPISAH)
    # -------------------------------------------------------------
    print("\n[A] Mengukur Distribusi Frame Konfirmasi di Video Nyata (IN vs OUT)...")
    dist_csv_path = "output/audit/t3_confirmation_distribution.csv"
    dist_rows = []

    video_files = [
        ("IN", "test_car.mp4 (Gate IN)", "test/videos/test_car.mp4"),
        ("OUT", "test_car_out.mp4 (Gate OUT)", "test/videos/test_car_out.mp4")
    ]

    for gid, v_label, v_path in video_files:
        cap = cv2.VideoCapture(v_path)
        frames = []
        while True:
            ret, f = cap.read()
            if not ret or f is None:
                break
            frames.append(f)
        cap.release()

        n_repeats = 15
        f_deltas = []
        t_deltas_ms = []

        roi = app.GATES[gid].roi if gid in app.GATES else None

        for rep in range(n_repeats):
            cm = app.VehicleConfirmationManager()
            cm.tracks.clear()
            t_enter = None
            t_conf = None
            f_enter = None
            f_conf = None

            t_start = time.time()
            for f_i, frm in enumerate(frames):
                res = app.run_anpr(frm, is_stream=True, frame_id=f_i, gate_id=gid, confirmation_manager=cm, interest_area=roi)
                with cm.lock:
                    for tid, trk in cm.tracks.items():
                        if trk.inside_interest_area and t_enter is None:
                            t_enter = time.time()
                            f_enter = f_i
                        if trk.best_candidate_display and trk.best_candidate_conf >= 0.70:
                            if t_conf is None:
                                t_conf = time.time()
                                f_conf = f_i
                                break
                if t_conf is not None:
                    break

            if f_enter is not None and f_conf is not None:
                d_f = f_conf - f_enter
                d_ms = (t_conf - t_enter) * 1000.0
            else:
                d_f = len(frames)
                d_ms = (time.time() - t_start) * 1000.0

            f_deltas.append(d_f)
            t_deltas_ms.append(d_ms)
            dist_rows.append({
                "video": v_label,
                "sample_idx": rep + 1,
                "frame_delta": d_f,
                "time_to_confirm_ms": round(d_ms, 1)
            })

        arr_f = np.array(f_deltas)
        arr_t = np.array(t_deltas_ms)
        print(f"  {v_label} (n={n_repeats}):")
        print(f"    Frame : min={np.min(arr_f)}, p50={np.percentile(arr_f, 50):.1f}, p95={np.percentile(arr_f, 95):.1f}, max={np.max(arr_f)}")
        print(f"    Waktu : min={np.min(arr_t):.1f}ms, p50={np.percentile(arr_t, 50):.1f}ms, max={np.max(arr_t):.1f}ms")

    with open(dist_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["video", "sample_idx", "frame_delta", "time_to_confirm_ms"])
        writer.writeheader()
        writer.writerows(dist_rows)
    print(f"  Data distribusi disimpan di: {dist_csv_path}")

    # -------------------------------------------------------------
    # BAGIAN B: SAPUAN MATRIX REFERENSI
    # -------------------------------------------------------------
    print("\n[B] Menjalankan Sapuan Matrix Referensi Terstandarisasi...")
    matrix_csv_path = "output/audit/t3_reference_matrix_raw.csv"
    matrix_rows = []

    # Muat 40 frame dari kedua video
    cap_in = cv2.VideoCapture("test/videos/test_car.mp4")
    frames_in = [cap_in.read()[1] for _ in range(40)]
    cap_in.release()

    cap_out = cv2.VideoCapture("test/videos/test_car_out.mp4")
    frames_out = [cap_out.read()[1] for _ in range(40)]
    cap_out.release()

    thread_configs = [1, 2, 4]
    gate_configs = [1, 2, 4, 8]
    run_duration = 3.0
    n_runs = 3

    print(f"\n{'Threads':<8} | {'Gates':<6} | {'FPS/Gate':<10} | {'Total FPS':<10} | {'CPU Total%':<12} | {'CPU Norm%':<10} | {'RAM (MB)':<10} | {'OCR/sec':<8} | {'OCR p50':<8}")
    print("-" * 95)

    for th_cnt in thread_configs:
        torch.set_num_threads(th_cnt)

        for g_cnt in gate_configs:
            run_fps_gate = []
            run_fps_tot = []
            run_cpu_tot = []
            run_cpu_norm = []
            run_ram = []
            run_ocr_rates = []
            all_ocr_durs = []

            for r_i in range(n_runs):
                proc.cpu_percent(interval=None) # Reset cpu counter
                stop_evt = threading.Event()
                frame_counts = [0] * g_cnt
                ocr_calls = [0]
                ocr_durations = []

                def worker_loop(w_idx):
                    f_list = frames_in if (w_idx % 2 == 0) else frames_out
                    f_len = len(f_list)
                    idx = 0
                    while not stop_evt.is_set():
                        frm = f_list[idx % f_len]
                        idx += 1
                        with app.vehicle_infer_lock:
                            _ = app.vehicle_model(frm, imgsz=384, conf=0.4, verbose=False)[0]
                        frame_counts[w_idx] += 1

                        # Jalankan OCR pada 15% frame
                        if idx % 7 == 0:
                            t_ocr0 = time.perf_counter()
                            with app.plate_infer_lock:
                                crop = frm[100:200, 100:300]
                                _ = app.rapidocr_read_plate(crop)
                            d_ocr = (time.perf_counter() - t_ocr0) * 1000.0
                            ocr_calls[0] += 1
                            ocr_durations.append(d_ocr)

                        time.sleep(0.01)

                threads = []
                t0 = time.time()
                for w in range(g_cnt):
                    t = threading.Thread(target=worker_loop, args=(w,), daemon=True)
                    threads.append(t)
                    t.start()

                time.sleep(run_duration)
                stop_evt.set()
                for t in threads:
                    t.join(timeout=0.5)

                dt = time.time() - t0
                cpu_tot = proc.cpu_percent(interval=None)
                cpu_norm = cpu_tot / num_cores
                ram_mb = proc.memory_info().rss / (1024 * 1024)

                tot_f = sum(frame_counts)
                tot_fps = tot_f / dt
                fps_gate = tot_fps / g_cnt
                ocr_rate = ocr_calls[0] / dt

                run_fps_gate.append(fps_gate)
                run_fps_tot.append(tot_fps)
                run_cpu_tot.append(cpu_tot)
                run_cpu_norm.append(cpu_norm)
                run_ram.append(ram_mb)
                run_ocr_rates.append(ocr_rate)
                all_ocr_durs.extend(ocr_durations)

                matrix_rows.append({
                    "torch_threads": th_cnt,
                    "gates": g_cnt,
                    "run_idx": r_i + 1,
                    "fps_per_gate": round(fps_gate, 2),
                    "total_fps": round(tot_fps, 2),
                    "cpu_total_pct": round(cpu_tot, 1),
                    "cpu_normalized_pct": round(cpu_norm, 1),
                    "ram_mb": round(ram_mb, 1),
                    "ocr_calls_per_sec": round(ocr_rate, 2),
                    "ocr_p50_ms": round(float(np.percentile(ocr_durations, 50)), 1) if ocr_durations else 0.0,
                    "ocr_p95_ms": round(float(np.percentile(ocr_durations, 95)), 1) if ocr_durations else 0.0
                })

            mean_fps_gate = np.mean(run_fps_gate)
            mean_fps_tot = np.mean(run_fps_tot)
            mean_cpu_tot = np.mean(run_cpu_tot)
            mean_cpu_norm = np.mean(run_cpu_norm)
            mean_ram = np.mean(run_ram)
            mean_ocr_rate = np.mean(run_ocr_rates)
            ocr_p50 = np.percentile(all_ocr_durs, 50) if all_ocr_durs else 0.0

            print(f"{th_cnt:<8} | {g_cnt:<6} | {mean_fps_gate:<10.2f} | {mean_fps_tot:<10.2f} | {mean_cpu_tot:<12.1f} | {mean_cpu_norm:<10.1f} | {mean_ram:<10.1f} | {mean_ocr_rate:<8.1f} | {ocr_p50:<8.1f}ms")

    with open(matrix_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "torch_threads", "gates", "run_idx", "fps_per_gate", "total_fps",
            "cpu_total_pct", "cpu_normalized_pct", "ram_mb", "ocr_calls_per_sec",
            "ocr_p50_ms", "ocr_p95_ms"
        ])
        writer.writeheader()
        writer.writerows(matrix_rows)
    print("-" * 95)
    print(f"Data mentah matrix referensi disimpan di: {matrix_csv_path}")

if __name__ == "__main__":
    run_t3()
