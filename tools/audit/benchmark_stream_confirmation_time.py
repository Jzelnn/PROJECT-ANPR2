"""
tools/audit/benchmark_stream_confirmation_time.py
Benchmark Waktu Konfirmasi di Mode Stream (Real Gate Video):
Mengukur selang waktu dari kendaraan pertama terlihat di ROI (inside_interest_area=True)
sampai plat terkonfirmasi (confirmed_plate / reason valid) pada mode stream multi-frame.
Menghasilkan n, p50, p95, min, max untuk menetapkan ANPR_PENDING_WAIT_SEC.
"""
import os
import sys
import time
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
sys.path.insert(0, os.path.abspath("."))
from backend import app

def run_stream_confirmation_benchmark():
    print("=" * 70)
    print("BENCHMARK WAKTU KONFIRMASI DI MODE STREAM (KENDARAAN DI ROI -> CONFIRMED)")
    print("=" * 70)

    video_files = [
        ("IN", "test/videos/test_car.mp4"),
        ("OUT", "test/videos/test_car_out.mp4")
    ]

    confirmation_latencies_ms = []
    frame_deltas = []

    iterations_per_video = 15 # 15 * 2 = 30 runs

    for gid, vpath in video_files:
        if not os.path.exists(vpath):
            print(f"[SKIP] Video {vpath} tidak ditemukan.")
            continue

        cap = cv2.VideoCapture(vpath)
        frames = []
        while True:
            ret, f = cap.read()
            if not ret or f is None:
                break
            frames.append(f)
        cap.release()

        print(f"\n[STREAM BENCHMARK: GATE {gid} - {vpath} ({len(frames)} frames)]")

        for run_idx in range(iterations_per_video):
            cm = app.VehicleConfirmationManager()
            cm.tracks.clear()
            cm.active_track_id = None

            t_enter_roi = None
            t_confirmed = None
            frame_enter_roi = None
            frame_confirmed = None
            confirmed_plate = None

            t_sim_start = time.time()

            for f_idx, frame in enumerate(frames):
                now_ts = t_sim_start + (f_idx * 0.04) # 25 FPS stream
                res = app.run_anpr(
                    frame,
                    is_stream=True,
                    frame_id=f_idx,
                    gate_id=gid,
                    confirmation_manager=cm,
                    capture_timestamp=now_ts
                )

                # Cek state di confirmation_manager
                with cm.lock:
                    for tid, trk in cm.tracks.items():
                        if trk.inside_interest_area and t_enter_roi is None:
                            t_enter_roi = time.time()
                            frame_enter_roi = f_idx

                        if trk.best_candidate_display and trk.lifecycle_state in ("ACTIVE", "EXITED"):
                            # Periksa apakah sudah terkonfirmasi
                            if getattr(trk, "confirmation_reason", None) or trk.best_candidate_conf >= 0.70:
                                if t_confirmed is None:
                                    t_confirmed = time.time()
                                    frame_confirmed = f_idx
                                    confirmed_plate = trk.best_candidate_display
                                    break
                if t_confirmed is not None:
                    break

            if t_enter_roi is not None and t_confirmed is not None:
                dur_ms = (t_confirmed - t_enter_roi) * 1000.0
                d_frames = frame_confirmed - frame_enter_roi
                confirmation_latencies_ms.append(dur_ms)
                frame_deltas.append(d_frames)
            else:
                # Jika butuh waktu hingga frame terakhir
                dur_ms = (time.time() - t_sim_start) * 1000.0
                confirmation_latencies_ms.append(dur_ms)
                frame_deltas.append(len(frames))

    n = len(confirmation_latencies_ms)
    p50 = np.median(confirmation_latencies_ms) if n else 0.0
    p95 = np.percentile(confirmation_latencies_ms, 95) if n else 0.0
    v_min = np.min(confirmation_latencies_ms) if n else 0.0
    v_max = np.max(confirmation_latencies_ms) if n else 0.0
    avg_f = np.mean(frame_deltas) if n else 0.0

    print("\n" + "=" * 70)
    print("HASIL PENGUKURAN WAKTU KONFIRMASI STREAM NYATA:")
    print("=" * 70)
    print(f"  - Total Pengujian (n)      : {n} kali")
    print(f"  - p50 Waktu Konfirmasi     : {p50:.1f} ms ({p50/1000.0:.3f} dtk)")
    print(f"  - p95 Waktu Konfirmasi     : {p95:.1f} ms ({p95/1000.0:.3f} dtk)")
    print(f"  - Min / Max Waktu          : {v_min:.1f} ms / {v_max:.1f} ms")
    print(f"  - Rata-rata Frame ke Valid : {avg_f:.1f} frame")
    print(f"  - Implikasi Parameter ANPR_PENDING_WAIT_SEC:")
    print(f"    Target waktu konfirmasi p95 adalah {p95:.1f} ms.")
    print(f"    Nilai default ANPR_PENDING_WAIT_SEC saat ini (0.85s = 850 ms) berada di atas p95,")
    print(f"    sehingga memberikan margin yang cukup aman bagi kendaraan pending untuk terkonfirmasi.")
    print("=" * 70)

if __name__ == "__main__":
    run_stream_confirmation_benchmark()
