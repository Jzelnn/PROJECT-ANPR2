"""
Benchmark Prototipe Kapasitas: Multi-Process Instance vs Dynamic Batching
Mengukur skalabilitas throughput (FPS), latensi inferensi, dan konsumsi RAM
tanpa mengubah setelan default produksi backend/app.py.
"""
import os
import sys
import time
import csv
import psutil
import torch
import cv2
import numpy as np
import multiprocessing as mp

# Pastikan import model Ultralytics
from ultralytics import YOLO

def worker_proc_loop(gate_name, frame, v_model_path, iterations, q_out):
    """Worker proses terisolasi: memiliki instance model & PyTorch runtime sendiri."""
    # Set PyTorch thread per worker = 2
    torch.set_num_threads(2)
    model = YOLO(v_model_path)
    # Warmup
    _ = model.predict(frame, imgsz=384, verbose=False)
    
    t0 = time.time()
    for _ in range(iterations):
        _ = model.predict(frame, imgsz=384, conf=0.25, verbose=False)
    dur = time.time() - t0
    fps = iterations / dur
    lat_ms = (dur / iterations) * 1000.0
    rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    q_out.put({"gate": gate_name, "fps": fps, "lat_ms": lat_ms, "rss_mb": rss_mb})

def run_multiprocess_benchmark(frame, v_model_path, num_procs, iterations=40):
    q_out = mp.Queue()
    procs = []
    mem_before = psutil.virtual_memory().used / (1024 * 1024)
    
    t_start = time.time()
    for i in range(num_procs):
        p = mp.Process(target=worker_proc_loop, args=(f"Gate_{i+1}", frame, v_model_path, iterations, q_out))
        procs.append(p)
        p.start()
        
    for p in procs:
        p.join()
    total_time = time.time() - t_start
    
    results = []
    total_rss = 0.0
    while not q_out.empty():
        item = q_out.get()
        results.append(item)
        total_rss += item["rss_mb"]
        
    avg_fps_per_gate = np.mean([r["fps"] for r in results]) if results else 0.0
    total_throughput_fps = (iterations * num_procs) / total_time
    avg_lat_ms = np.mean([r["lat_ms"] for r in results]) if results else 0.0
    
    return {
        "architecture": f"Multiprocess_{num_procs}P",
        "gates_count": num_procs,
        "fps_per_gate": round(avg_fps_per_gate, 2),
        "total_throughput_fps": round(total_throughput_fps, 2),
        "avg_latency_ms": round(avg_lat_ms, 2),
        "total_rss_mb": round(total_rss, 1)
    }

def run_dynamic_batching_benchmark(frame, v_model_path, batch_size, iterations=40):
    """Dynamic Batching: 1 instance model menerima batch tensor [B, 3, 384, 384]."""
    torch.set_num_threads(4)
    model = YOLO(v_model_path)
    
    # Pre-process batch frames
    batch_frames = [frame.copy() for _ in range(batch_size)]
    
    # Warmup
    _ = model.predict(batch_frames, imgsz=384, verbose=False)
    
    t0 = time.time()
    for _ in range(iterations):
        _ = model.predict(batch_frames, imgsz=384, conf=0.25, verbose=False)
    dur = time.time() - t0
    
    total_frames = iterations * batch_size
    total_throughput_fps = total_frames / dur
    fps_per_gate = iterations / dur
    avg_lat_per_batch_ms = (dur / iterations) * 1000.0
    avg_lat_per_frame_ms = avg_lat_per_batch_ms / batch_size
    rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    
    return {
        "architecture": f"DynamicBatching_B{batch_size}",
        "gates_count": batch_size,
        "fps_per_gate": round(fps_per_gate, 2),
        "total_throughput_fps": round(total_throughput_fps, 2),
        "avg_latency_ms": round(avg_lat_per_batch_ms, 2),
        "total_rss_mb": round(rss_mb, 1)
    }

def run_single_thread_baseline(frame, v_model_path, num_gates, iterations=40):
    """Baseline saat ini: 1 model, inferensi berurutan (lock ter-serialisasi)."""
    torch.set_num_threads(2)
    model = YOLO(v_model_path)
    _ = model.predict(frame, imgsz=384, verbose=False)
    
    t0 = time.time()
    for _ in range(iterations):
        for _ in range(num_gates):
            _ = model.predict(frame, imgsz=384, conf=0.25, verbose=False)
    dur = time.time() - t0
    
    total_frames = iterations * num_gates
    total_throughput_fps = total_frames / dur
    fps_per_gate = iterations / dur
    avg_lat_ms = (dur / total_frames) * 1000.0
    rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    
    return {
        "architecture": f"SerializedLock_{num_gates}G",
        "gates_count": num_gates,
        "fps_per_gate": round(fps_per_gate, 2),
        "total_throughput_fps": round(total_throughput_fps, 2),
        "avg_latency_ms": round(avg_lat_ms, 2),
        "total_rss_mb": round(rss_mb, 1)
    }

if __name__ == "__main__":
    mp.freeze_support()
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/capacity_multiprocess_vs_batching.csv"
    
    cap = cv2.VideoCapture("test/videos/test_car.mp4")
    ret, frame = cap.read()
    cap.release()
    if not ret or frame is None:
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        
    v_model_path = "models/vehicle/best.pt"
    
    print("=" * 75)
    print("BENCHMARK KAPASITAS: SERIALIZED LOCK VS MULTIPROCESS VS DYNAMIC BATCHING")
    print("=" * 75)
    
    rows = []
    
    # 1. Baseline: Serialized Lock (Current) 1 Gate & 2 Gates
    print("--> Menjalankan Baseline Serialized Lock (1 Gate & 2 Gates)...")
    r1 = run_single_thread_baseline(frame, v_model_path, 1)
    rows.append(r1)
    print(f"    Serialized 1 Gate : FPS={r1['total_throughput_fps']}, Lat={r1['avg_latency_ms']}ms, RAM={r1['total_rss_mb']}MB")
    r2 = run_single_thread_baseline(frame, v_model_path, 2)
    rows.append(r2)
    print(f"    Serialized 2 Gates: FPS/gate={r2['fps_per_gate']}, Total FPS={r2['total_throughput_fps']}, Lat={r2['avg_latency_ms']}ms, RAM={r2['total_rss_mb']}MB")
    
    # 2. Dynamic Batching (B=2, B=4)
    print("--> Menjalankan Dynamic Batching (B=2, B=4)...")
    b2 = run_dynamic_batching_benchmark(frame, v_model_path, 2)
    rows.append(b2)
    print(f"    Batching B=2: FPS/gate={b2['fps_per_gate']}, Total FPS={b2['total_throughput_fps']}, Lat={b2['avg_latency_ms']}ms, RAM={b2['total_rss_mb']}MB")
    b4 = run_dynamic_batching_benchmark(frame, v_model_path, 4)
    rows.append(b4)
    print(f"    Batching B=4: FPS/gate={b4['fps_per_gate']}, Total FPS={b4['total_throughput_fps']}, Lat={b4['avg_latency_ms']}ms, RAM={b4['total_rss_mb']}MB")
    
    # 3. Multiprocess Isolated Instances (2 Procs, 4 Procs)
    print("--> Menjalankan Multiprocess Instances (2 Procs, 4 Procs)...")
    p2 = run_multiprocess_benchmark(frame, v_model_path, 2)
    rows.append(p2)
    print(f"    Multiprocess 2P: FPS/gate={p2['fps_per_gate']}, Total FPS={p2['total_throughput_fps']}, Lat={p2['avg_latency_ms']}ms, RAM={p2['total_rss_mb']}MB")
    p4 = run_multiprocess_benchmark(frame, v_model_path, 4)
    rows.append(p4)
    print(f"    Multiprocess 4P: FPS/gate={p4['fps_per_gate']}, Total FPS={p4['total_throughput_fps']}, Lat={p4['avg_latency_ms']}ms, RAM={p4['total_rss_mb']}MB")
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["architecture", "gates_count", "fps_per_gate", "total_throughput_fps", "avg_latency_ms", "total_rss_mb"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n[SELESAI] Data mentah disimpan di: {out_csv}")
