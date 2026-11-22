#!/usr/bin/env python3
"""
Skrip Benchmark Kinerja Multi-Kamera ANPR Parking System
========================================================
Mengukur:
1. Spesifikasi perangkat keras & lingkungan (CPU, RAM, GPU/CPU-only).
2. Skenario A: 1 Gate Aktif (Gate IN) - Latensi YOLO, Plate, OCR, Total, CPU%, RAM.
3. Skenario B: 2 Gate Aktif Bersamaan (Gate IN + OUT) - Latensi per gate di bawah beban paralel, CPU%, RAM.
4. Validasi kriteria keberhasilan: Total latensi di bawah 1.0 detik (< 1000 ms) per gate.
5. Output rekap ke terminal + export file output/benchmark_results.csv.
"""
import os
import sys
import time
import argparse
import csv
import platform
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2
import numpy as np
import psutil

# Daftarkan direktori backend
ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
OUTPUT_DIR = ROOT_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(BACKEND_DIR))

# Pastikan environment flag offline & aman
os.environ.setdefault("ANPR_WARMUP_SKIP", "1")
os.environ.setdefault("ANPR_AUTH_DISABLED", "1")
os.environ.setdefault("DISABLE_PADDLE", "1")  # Gunakan mode cepat offline YOLO Char
os.environ.setdefault("MPLCONFIGDIR", str(OUTPUT_DIR / ".matplotlib"))

import app as A


def get_hardware_info():
    """Mengumpulkan informasi lengkap perangkat keras dan lingkungan sistem."""
    try:
        import torch
        cuda_avail = torch.cuda.is_available()
        gpu_name = torch.cuda.get_device_name(0) if cuda_avail else "Tidak Ada (Mode CPU Inference)"
        torch_ver = torch.__version__
    except Exception:
        cuda_avail = False
        gpu_name = "Tidak Ada"
        torch_ver = "Unknown"

    vmem = psutil.virtual_memory()
    total_ram_gb = round(vmem.total / (1024 ** 3), 2)
    avail_ram_gb = round(vmem.available / (1024 ** 3), 2)
    cpu_freq = psutil.cpu_freq()
    freq_str = f"{cpu_freq.current:.0f} MHz" if cpu_freq else "N/A"

    info = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "processor": platform.processor() or "Unknown CPU",
        "cpu_physical_cores": psutil.cpu_count(logical=False) or 0,
        "cpu_logical_threads": psutil.cpu_count(logical=True) or 0,
        "cpu_frequency": freq_str,
        "total_ram_gb": total_ram_gb,
        "avail_ram_gb": avail_ram_gb,
        "gpu_available": cuda_avail,
        "gpu_device": gpu_name,
        "python_version": platform.python_version(),
        "torch_version": torch_ver,
        "opencv_version": cv2.__version__
    }
    return info


def print_hardware_header(hw):
    """Mencetak header spesifikasi sistem."""
    print("=" * 76)
    print(" SISTEM ANPR MULTI-KAMERA - INFORMASI PERANGKAT & LINGKUNGAN KERJA")
    print("=" * 76)
    print(f"  Sistem Operasi      : {hw['os']}")
    print(f"  Prosesor (CPU)      : {hw['processor']}")
    print(f"  Inti CPU (Cores)    : {hw['cpu_physical_cores']} Fisik / {hw['cpu_logical_threads']} Thread (Frekuensi: {hw['cpu_frequency']})")
    print(f"  Memori RAM          : {hw['total_ram_gb']} GB Total ({hw['avail_ram_gb']} GB Tersedia)")
    print(f"  Akselerasi GPU      : {'Ya - ' + hw['gpu_device'] if hw['gpu_available'] else 'Tidak (' + hw['gpu_device'] + ')'}")
    print(f"  Versi Software      : Python {hw['python_version']} | PyTorch {hw['torch_version']} | OpenCV {hw['opencv_version']}")
    print("=" * 76)
    print()


def extract_benchmark_frame(video_path, target_frame=15):
    """Mengekstrak frame yang memiliki kendaraan dan plat nomor jelas untuk pengujian benchmark."""
    if not os.path.isabs(video_path):
        video_path = str(ROOT_DIR / video_path)
    cap = cv2.VideoCapture(video_path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
    ret, frame = cap.read()
    cap.release()
    if not ret or frame is None:
        # Fallback frame kosong
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
    return frame


def run_single_inference(frame, gate_id="IN"):
    """Menjalankan satu siklus inferensi ANPR lengkap dan mengukur latensi tiap tahapan."""
    t0 = time.perf_counter()
    res = A.run_anpr(frame, gate_id=gate_id, is_stream=False)
    dur_total_ms = (time.perf_counter() - t0) * 1000.0

    pb = res.get("perf_breakdown", {})
    yolo_ms = pb.get("yolo_ms") or pb.get("yolo_infer_ms") or 0.0
    plate_ms = pb.get("plate_ms") or 0.0
    ocr_ms = pb.get("ocr_ms") or 0.0
    total_ms = pb.get("total_ms") or dur_total_ms

    plate_str = ""
    conf_val = 0.0
    if res.get("detections"):
        plate_str = res["detections"][0].get("license_plate") or ""
        conf_val = res["detections"][0].get("plate_confidence") or 0.0

    return {
        "gate_id": gate_id,
        "yolo_ms": round(yolo_ms, 1),
        "plate_ms": round(plate_ms, 1),
        "ocr_ms": round(ocr_ms, 1),
        "total_ms": round(total_ms, 1),
        "plate": plate_str,
        "conf": round(conf_val, 2)
    }


def compute_stats(values):
    """Menghitung metrik statistik (Mean, Min, Max, P95)."""
    if not values:
        return {"mean": 0.0, "min": 0.0, "max": 0.0, "p95": 0.0}
    arr = np.array(values, dtype=float)
    return {
        "mean": round(float(np.mean(arr)), 1),
        "min": round(float(np.min(arr)), 1),
        "max": round(float(np.max(arr)), 1),
        "p95": round(float(np.percentile(arr, 95)), 1)
    }


def run_benchmark(iterations=10):
    hw = get_hardware_info()
    print_hardware_header(hw)

    video_in = str(ROOT_DIR / "test" / "videos" / "test_car.mp4")
    video_out = str(ROOT_DIR / "test" / "videos" / "test_car_out.mp4")

    frame_in = extract_benchmark_frame(video_in, 15)
    frame_out = extract_benchmark_frame(video_out, 15)

    proc = psutil.Process()

    # -------------------------------------------------------------
    # 0. WARMUP
    # -------------------------------------------------------------
    print("[WARMUP] Melakukan pemanasan graf AI & cache memori (2 iterasi)...")
    for _ in range(2):
        run_single_inference(frame_in, gate_id="IN")
        run_single_inference(frame_out, gate_id="OUT")
    print("[WARMUP] Pemanasan selesai! Memulai pengukuran benchmark resmi.\n")

    # -------------------------------------------------------------
    # 1. SKENARIO A: 1 GATE AKTIF (Gate IN)
    # -------------------------------------------------------------
    print("-" * 76)
    print(f" SKENARIO A: 1 GATE AKTIF (Gate Masuk - IN) - {iterations} Pengujian")
    print("-" * 76)

    records_a = []
    cpu_before = psutil.cpu_percent(interval=None)

    for i in range(1, iterations + 1):
        mem_rss_mb = proc.memory_info().rss / (1024 * 1024)
        rec = run_single_inference(frame_in, gate_id="IN")
        rec["iteration"] = i
        rec["scenario"] = "1_Gate_Aktif"
        rec["ram_rss_mb"] = round(mem_rss_mb, 1)
        records_a.append(rec)
        print(f"  [Iter {i:02d}] Plat: {rec['plate']:<12} | YOLO: {rec['yolo_ms']:5.1f}ms | Plate: {rec['plate_ms']:5.1f}ms | OCR: {rec['ocr_ms']:5.1f}ms | Total: {rec['total_ms']:5.1f}ms")

    cpu_after = psutil.cpu_percent(interval=None)
    cpu_a_avg = round((cpu_before + cpu_after) / 2.0, 1)

    yolo_a = [r["yolo_ms"] for r in records_a]
    plate_a = [r["plate_ms"] for r in records_a]
    ocr_a = [r["ocr_ms"] for r in records_a]
    total_a = [r["total_ms"] for r in records_a]
    ram_a = [r["ram_rss_mb"] for r in records_a]

    stats_yolo_a = compute_stats(yolo_a)
    stats_plate_a = compute_stats(plate_a)
    stats_ocr_a = compute_stats(ocr_a)
    stats_total_a = compute_stats(total_a)
    stats_ram_a = compute_stats(ram_a)

    print()

    # -------------------------------------------------------------
    # 2. SKENARIO B: 2 GATE AKTIF BERSAMAAN (Gate IN + OUT Paralel)
    # -------------------------------------------------------------
    print("-" * 76)
    print(f" SKENARIO B: 2 GATE AKTIF BERSAMAAN (Gate IN + OUT) - {iterations} Pengujian Paralel")
    print("-" * 76)

    records_b_in = []
    records_b_out = []

    cpu_b_before = psutil.cpu_percent(interval=None)

    for i in range(1, iterations + 1):
        mem_rss_mb = proc.memory_info().rss / (1024 * 1024)
        t_wall0 = time.perf_counter()

        # Eksekusi paralel 2 gate
        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_in = executor.submit(run_single_inference, frame_in, "IN")
            fut_out = executor.submit(run_single_inference, frame_out, "OUT")
            res_in = fut_in.result()
            res_out = fut_out.result()

        wall_ms = round((time.perf_counter() - t_wall0) * 1000.0, 1)

        res_in["iteration"] = i
        res_in["scenario"] = "2_Gates_Concurrent"
        res_in["ram_rss_mb"] = round(mem_rss_mb, 1)
        res_in["wall_ms"] = wall_ms
        records_b_in.append(res_in)

        res_out["iteration"] = i
        res_out["scenario"] = "2_Gates_Concurrent"
        res_out["ram_rss_mb"] = round(mem_rss_mb, 1)
        res_out["wall_ms"] = wall_ms
        records_b_out.append(res_out)

        print(f"  [Iter {i:02d}] IN: {res_in['total_ms']:5.1f}ms (YOLO:{res_in['yolo_ms']}ms, OCR:{res_in['ocr_ms']}ms) | "
              f"OUT: {res_out['total_ms']:5.1f}ms (YOLO:{res_out['yolo_ms']}ms, OCR:{res_out['ocr_ms']}ms) | "
              f"Wall: {wall_ms:5.1f}ms")

    cpu_b_after = psutil.cpu_percent(interval=None)
    cpu_b_avg = round((cpu_b_before + cpu_b_after) / 2.0, 1)

    # Gabungan seluruh pembacaan skenario B per gate
    all_b_records = records_b_in + records_b_out
    yolo_b = [r["yolo_ms"] for r in all_b_records]
    plate_b = [r["plate_ms"] for r in all_b_records]
    ocr_b = [r["ocr_ms"] for r in all_b_records]
    total_b = [r["total_ms"] for r in all_b_records]
    ram_b = [r["ram_rss_mb"] for r in all_b_records]

    stats_yolo_b = compute_stats(yolo_b)
    stats_plate_b = compute_stats(plate_b)
    stats_ocr_b = compute_stats(ocr_b)
    stats_total_b = compute_stats(total_b)
    stats_ram_b = compute_stats(ram_b)

    # -------------------------------------------------------------
    # 3. TABEL REKAPITULASI HASIL BENCHMARK
    # -------------------------------------------------------------
    target_ms = 1000.0
    status_a = "PASS (< 1.0s)" if stats_total_a["mean"] < target_ms else "FAIL (>= 1.0s)"
    status_b = "PASS (< 1.0s)" if stats_total_b["mean"] < target_ms else "FAIL (>= 1.0s)"

    print("\n" + "=" * 76)
    print(" REKAPITULASI HASIL BENCHMARK ANPR MULTI-KAMERA")
    print("=" * 76)
    print(f"{'Skenario':<22} | {'YOLO (ms)':<10} | {'Plate (ms)':<10} | {'OCR (ms)':<10} | {'Total (ms)':<11} | {'Status Target':<14}")
    print("-" * 76)
    print(f"{'1 Gate Aktif (IN)':<22} | {stats_yolo_a['mean']:<10.1f} | {stats_plate_a['mean']:<10.1f} | {stats_ocr_a['mean']:<10.1f} | {stats_total_a['mean']:<11.1f} | {status_a:<14}")
    print(f"{'2 Gate Paralel (IN+OUT)':<22} | {stats_yolo_b['mean']:<10.1f} | {stats_plate_b['mean']:<10.1f} | {stats_ocr_b['mean']:<10.1f} | {stats_total_b['mean']:<11.1f} | {status_b:<14}")
    print("-" * 76)
    print(f" Penggunaan Sumber Daya:")
    print(f"  - 1 Gate : CPU ~{cpu_a_avg}% | RAM Process RSS: {stats_ram_a['mean']} MB")
    print(f"  - 2 Gate : CPU ~{cpu_b_avg}% | RAM Process RSS: {stats_ram_b['mean']} MB")
    print("=" * 76)

    # -------------------------------------------------------------
    # 4. SIMPAN LAPORAN KE CSV
    # -------------------------------------------------------------
    csv_file = OUTPUT_DIR / "benchmark_results.csv"
    with open(csv_file, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        # Header Info Perangkat
        writer.writerow(["# ANPR MULTI-CAMERA BENCHMARK RESULTS"])
        writer.writerow(["# OS", hw["os"]])
        writer.writerow(["# CPU", hw["processor"]])
        writer.writerow(["# Cores", f"{hw['cpu_physical_cores']} physical / {hw['cpu_logical_threads']} logical"])
        writer.writerow(["# RAM", f"{hw['total_ram_gb']} GB"])
        writer.writerow(["# GPU", hw["gpu_device"]])
        writer.writerow([])

        # Summary Table
        writer.writerow(["Scenario", "YOLO_Mean_ms", "Plate_Mean_ms", "OCR_Mean_ms", "Total_Mean_ms", "Total_Min_ms", "Total_Max_ms", "Total_P95_ms", "Target_Status", "Avg_CPU_Pct", "Avg_RAM_MB"])
        writer.writerow(["1_Gate_Active", stats_yolo_a["mean"], stats_plate_a["mean"], stats_ocr_a["mean"], stats_total_a["mean"], stats_total_a["min"], stats_total_a["max"], stats_total_a["p95"], status_a, cpu_a_avg, stats_ram_a["mean"]])
        writer.writerow(["2_Gates_Concurrent", stats_yolo_b["mean"], stats_plate_b["mean"], stats_ocr_b["mean"], stats_total_b["mean"], stats_total_b["min"], stats_total_b["max"], stats_total_b["p95"], status_b, cpu_b_avg, stats_ram_b["mean"]])
        writer.writerow([])

        # Raw Runs
        writer.writerow(["Scenario", "Iteration", "Gate_ID", "YOLO_ms", "Plate_ms", "OCR_ms", "Total_ms", "Plate_Result", "Confidence", "RAM_RSS_MB"])
        for r in records_a:
            writer.writerow([r["scenario"], r["iteration"], r["gate_id"], r["yolo_ms"], r["plate_ms"], r["ocr_ms"], r["total_ms"], r["plate"], r["conf"], r["ram_rss_mb"]])
        for r in all_b_records:
            writer.writerow([r["scenario"], r["iteration"], r["gate_id"], r["yolo_ms"], r["plate_ms"], r["ocr_ms"], r["total_ms"], r["plate"], r["conf"], r["ram_rss_mb"]])

    print(f"\n[INFO] Laporan lengkap benchmark tersimpan di: {csv_file}")
    return stats_total_a["mean"] < target_ms and stats_total_b["mean"] < target_ms


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Multi-Camera ANPR Performance Benchmark")
    parser.add_argument("--iterations", "-n", type=int, default=10, help="Jumlah iterasi per skenario (default: 10)")
    args = parser.parse_args()

    success = run_benchmark(iterations=args.iterations)
    sys.exit(0 if success else 1)
