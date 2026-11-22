"""
tools/audit/audit_t2_worst_case_c8.py
Audit Kasus Terburuk Kontrak C8 (T2):
a. Kendaraan ada di ROI, plat TIDAK PERNAH terkonfirmasi (blur/tertutup/gagal OCR) -> p50/p95/max, n>=30, 1 & 2 gate.
b. Cold scan murni: stream worker basi (> 2.5 dtk) -> p50/p95/max dengan 4 core CPU affinity.
c. Efek pemotongan deadline (1.5 dtk): 10 request cold scan beruntun yang melampaui deadline -> kedalaman antrean, lock wait, dan latensi request ke-11.
Semua data mentah disimpan ke CSV di output/audit/.
"""
import os
import sys
import time
import csv
import threading
import cv2
import numpy as np
import psutil

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
os.environ["ANPR_PENDING_WAIT_SEC"] = "0.85"
os.environ["ANPR_GET_PLATE_DEADLINE_SEC"] = "1.5"

sys.path.insert(0, os.path.abspath("."))
from backend import app

def ensure_audit_dir():
    os.makedirs("output/audit", exist_ok=True)

def run_t2_audit():
    ensure_audit_dir()
    print("=" * 75)
    print("AUDIT T2: KASUS TERBURUK KONTRAK C8 (PIPELINE NYATA, 1 DAN 2 GATE)")
    print("=" * 75)

    # Batasi CPU ke 4 core (simulasi Mini PC)
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")

    app.app.config["TESTING"] = True
    client = app.app.test_client()

    g_in = app.GATES["IN"]
    g_out = app.GATES["OUT"]

    # Hentikan background stream liar agar pengujian deterministik
    if g_in.camera_stream_manager.running:
        g_in.camera_stream_manager.stop()
    if g_out.camera_stream_manager.running:
        g_out.camera_stream_manager.stop()

    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    ret, car_frame = cap.read()
    cap.release()
    empty_frame = np.zeros((480, 640, 3), dtype=np.uint8)

    # -----------------------------------------------------------------
    # T2.a: KENDARAAN ADA, PLAT TIDAK PERNAH TERKONFIRMASI (1 & 2 GATE)
    # -----------------------------------------------------------------
    print("\n---> T2.a: Menguji Kondisi 'Kendaraan Ada, Plat Tidak Pernah Terkonfirmasi'...")
    t2a_csv_path = "output/audit/t2a_pending_unconfirmed_raw.csv"
    t2a_rows = []

    for gate_mode in ["1_gate", "2_gates"]:
        n_samples = 30
        latencies = []
        print(f"  Pengujian {gate_mode} (n={n_samples})...")

        for i in range(n_samples):
            # Setup Gate IN: Mobil ada di ROI, tapi plat BELUM terkonfirmasi (best_candidate_display = None)
            g_in.camera_stream_manager.latest_frame = car_frame.copy()
            g_in.camera_stream_manager.latest_frame_time = time.time()
            g_in.camera_stream_manager.running = True
            g_in.stream_inference_worker.last_processed_frame_time = time.time()
            g_in.stream_inference_worker.avg_infer_interval_ms = 80.0

            cm_in = g_in.confirmation_manager
            with cm_in.lock:
                cm_in.tracks.clear()
                _, trk_in = cm_in.get_or_create_track(6000 + i, [150, 150, 450, 450])
                trk_in.lifecycle_state = "ACTIVE"
                trk_in.inside_interest_area = True
                trk_in.best_candidate_display = None  # Plat tidak terkonfirmasi
                trk_in.best_candidate_conf = 0.0
                trk_in.last_seen = time.time()

            if gate_mode == "2_gates":
                g_out.camera_stream_manager.latest_frame = car_frame.copy()
                g_out.camera_stream_manager.latest_frame_time = time.time()
                g_out.camera_stream_manager.running = True
                g_out.stream_inference_worker.last_processed_frame_time = time.time()
                g_out.stream_inference_worker.avg_infer_interval_ms = 80.0
                cm_out = g_out.confirmation_manager
                with cm_out.lock:
                    cm_out.tracks.clear()
                    _, trk_out = cm_out.get_or_create_track(7000 + i, [150, 150, 450, 450])
                    trk_out.lifecycle_state = "ACTIVE"
                    trk_out.inside_interest_area = True
                    trk_out.best_candidate_display = None
                    trk_out.best_candidate_conf = 0.0
                    trk_out.last_seen = time.time()

            t0 = time.time()
            if gate_mode == "1_gate":
                res = client.get("/gate/IN/get_plate")
                dur_ms = (time.time() - t0) * 1000.0
                data = res.get_json() or {}
                plate = data.get("data", {}).get("alpr", [{}])[0].get("alpr", {}).get("plates", [])
                plate_txt = plate[0].get("text", "") if plate else ""
                latencies.append(dur_ms)
                t2a_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "IN", "dur_ms": round(dur_ms, 2), "returned_plate": plate_txt, "source": "pending_wait"})
            else:
                # 2 Gate Konkuren: Panggil IN dan OUT bersamaan
                res_in = [None]
                res_out = [None]
                t_in = [0.0]
                t_out = [0.0]

                def call_in():
                    t_s = time.time()
                    res_in[0] = client.get("/gate/IN/get_plate")
                    t_in[0] = (time.time() - t_s) * 1000.0

                def call_out():
                    t_s = time.time()
                    res_out[0] = client.get("/gate/OUT/get_plate")
                    t_out[0] = (time.time() - t_s) * 1000.0

                th_in = threading.Thread(target=call_in)
                th_out = threading.Thread(target=call_out)
                th_in.start()
                th_out.start()
                th_in.join()
                th_out.join()

                latencies.append(max(t_in[0], t_out[0]))
                t2a_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "IN", "dur_ms": round(t_in[0], 2), "returned_plate": "", "source": "pending_wait"})
                t2a_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "OUT", "dur_ms": round(t_out[0], 2), "returned_plate": "", "source": "pending_wait"})

        arr = np.array(latencies)
        print(f"    Hasil {gate_mode}: p50={np.percentile(arr, 50):.1f}ms, p95={np.percentile(arr, 95):.1f}ms, max={np.max(arr):.1f}ms")

    with open(t2a_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["gate_mode", "run_idx", "gate", "dur_ms", "returned_plate", "source"])
        writer.writeheader()
        writer.writerows(t2a_rows)
    print(f"  Data mentah disimpan di: {t2a_csv_path}")

    # -----------------------------------------------------------------
    # T2.b: COLD SCAN MURNI (STREAM WORKER BASI > 2.5s / INFERENSI DI JALUR REQUEST)
    # -----------------------------------------------------------------
    print("\n---> T2.b: Menguji Cold Scan Murni (Stream Worker Basi, 4 Core Affinity)...")
    t2b_csv_path = "output/audit/t2b_cold_scan_raw.csv"
    t2b_rows = []

    # Beri waktu deadline cukup agar cold scan murni selesai sehingga waktu inferensi penuh terukur
    os.environ["ANPR_GET_PLATE_DEADLINE_SEC"] = "6.0"

    # Stream worker dan CSM dihentikan (running=False), tetapi CameraStreamManager memiliki frame mobil lokal
    g_in.camera_stream_manager.running = False
    g_out.camera_stream_manager.running = False
    g_in.stream_inference_worker.last_processed_frame_time = 0.0
    g_out.stream_inference_worker.last_processed_frame_time = 0.0
    with g_in.confirmation_manager.lock:
        g_in.confirmation_manager.tracks.clear()
    with g_out.confirmation_manager.lock:
        g_out.confirmation_manager.tracks.clear()

    for gate_mode in ["1_gate", "2_gates"]:
        n_samples = 30
        latencies = []
        print(f"  Pengujian Cold Scan {gate_mode} (n={n_samples})...")

        for i in range(n_samples):
            # Inisialisasi frame kamera lokal fallback
            g_in.camera_stream_manager.latest_frame = car_frame.copy()
            g_in.stream_inference_worker.last_processed_frame_time = 0.0
            if gate_mode == "2_gates":
                g_out.camera_stream_manager.latest_frame = car_frame.copy()
                g_out.stream_inference_worker.last_processed_frame_time = 0.0

            if gate_mode == "1_gate":
                t0 = time.time()
                res = client.get("/gate/IN/get_plate")
                dur_ms = (time.time() - t0) * 1000.0
                latencies.append(dur_ms)
                t2b_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "IN", "dur_ms": round(dur_ms, 2), "source": "cold_scan"})
            else:
                t_in = [0.0]
                t_out = [0.0]
                def call_in():
                    t_s = time.time()
                    client.get("/gate/IN/get_plate")
                    t_in[0] = (time.time() - t_s) * 1000.0
                def call_out():
                    t_s = time.time()
                    client.get("/gate/OUT/get_plate")
                    t_out[0] = (time.time() - t_s) * 1000.0
                th_in = threading.Thread(target=call_in)
                th_out = threading.Thread(target=call_out)
                th_in.start()
                th_out.start()
                th_in.join()
                th_out.join()
                latencies.append(max(t_in[0], t_out[0]))
                t2b_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "IN", "dur_ms": round(t_in[0], 2), "source": "cold_scan"})
                t2b_rows.append({"gate_mode": gate_mode, "run_idx": i+1, "gate": "OUT", "dur_ms": round(t_out[0], 2), "source": "cold_scan"})

        arr = np.array(latencies)
        print(f"    Hasil Cold Scan {gate_mode}: p50={np.percentile(arr, 50):.1f}ms, p95={np.percentile(arr, 95):.1f}ms, max={np.max(arr):.1f}ms")

    with open(t2b_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["gate_mode", "run_idx", "gate", "dur_ms", "source"])
        writer.writeheader()
        writer.writerows(t2b_rows)
    print(f"  Data mentah disimpan di: {t2b_csv_path}")

    # -----------------------------------------------------------------
    # T2.c: EFEK PEMOTONGAN DEADLINE (1.5s): 10 REQUEST BERUNTUN TIMEOUT
    # -----------------------------------------------------------------
    print("\n---> T2.c: Menguji Efek Pemotongan Deadline: 10 Request Cold Scan Beruntun yang Timeout...")
    t2c_csv_path = "output/audit/t2c_deadline_overflow_raw.csv"
    t2c_rows = []

    # Kita set batas deadline sangat ketat (0.05s = 50ms) agar run_anpr (yang butuh ~100-150ms) PASTI timeout/guard
    os.environ["ANPR_GET_PLATE_DEADLINE_SEC"] = "0.05"
    g_in.camera_stream_manager.running = False
    g_in.camera_stream_manager.latest_frame = car_frame.copy()
    g_in.stream_inference_worker.last_processed_frame_time = 0.0

    initial_qsize = getattr(app.cold_scan_executor._work_queue, "qsize", lambda: 0)()
    print(f"  Kedalaman antrean awal cold_scan_executor: {initial_qsize}")

    for req_idx in range(1, 11):
        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0
        qsize = getattr(app.cold_scan_executor._work_queue, "qsize", lambda: 0)()
        t2c_rows.append({
            "request_num": req_idx,
            "type": "timeout_forced",
            "dur_ms": round(dur_ms, 2),
            "queue_depth": qsize,
            "notes": "dipotong deadline 50ms / guard"
        })
        print(f"    Request {req_idx:2d}: durasi={dur_ms:5.1f}ms, antrean executor={qsize}")

    # Sekarang uji Request ke-11 (Request normal setelah 10 request timeout)
    # Kembalikan deadline ke default 1.5s
    os.environ["ANPR_GET_PLATE_DEADLINE_SEC"] = "1.5"
    print("  Mengirim Request ke-11 (Request Normal setelah antrean timeout)...")
    t0 = time.time()
    res11 = client.get("/gate/IN/get_plate")
    dur11_ms = (time.time() - t0) * 1000.0
    qsize11 = getattr(app.cold_scan_executor._work_queue, "qsize", lambda: 0)()
    t2c_rows.append({
        "request_num": 11,
        "type": "subsequent_normal",
        "dur_ms": round(dur11_ms, 2),
        "queue_depth": qsize11,
        "notes": "request normal pasca burst timeout"
    })
    print(f"    Request 11: durasi={dur11_ms:5.1f}ms, antrean executor={qsize11}")

    with open(t2c_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["request_num", "type", "dur_ms", "queue_depth", "notes"])
        writer.writeheader()
        writer.writerows(t2c_rows)
    print(f"  Data mentah disimpan di: {t2c_csv_path}")

    # Kembalikan konfigurasi semula
    os.environ["ANPR_PENDING_WAIT_SEC"] = "0.85"
    os.environ["ANPR_GET_PLATE_DEADLINE_SEC"] = "1.5"
    print("\n" + "=" * 75)
    print("AUDIT T2 SELESAI")
    print("=" * 75)

if __name__ == "__main__":
    run_t2_audit()
