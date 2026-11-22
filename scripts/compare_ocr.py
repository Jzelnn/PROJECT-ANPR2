#!/usr/bin/env python3
"""
Skrip Perbandingan & Benchmark OCR (PaddleOCR vs YOLO Character / RapidOCR)
========================================================================
Menjalankan evaluasi komparatif akurasi dan latensi inferensi kedua mesin OCR
pada kumpulan foto/crop plat nomor (default: data/plates_test/).

Output:
1. Ringkasan tabel komparasi detail di terminal.
2. File laporan CSV (output/ocr_comparison_results.csv).
"""
import os
import sys
import time
import argparse
import csv
import re
from pathlib import Path
import cv2
import numpy as np

# Pastikan path root dan backend terdaftar
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))

# Environment flags sebelum import framework
os.environ.setdefault("SKIP_WARMUP", "1")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("MPLCONFIGDIR", str(ROOT_DIR / "output" / ".matplotlib"))

import config
import app as A


def normalize_plate(text):
    """Normalisasi plat nomor untuk perbandingan (tanpa spasi dan huruf kapital)."""
    if not text:
        return ""
    return re.sub(r'[^A-Z0-9]', '', str(text).upper())


def load_ground_truth(gt_path):
    """Membaca pemetaan filename -> plat_benar dari CSV jika tersedia."""
    gt_map = {}
    if gt_path and os.path.isfile(gt_path):
        try:
            with open(gt_path, mode="r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    fname = row.get("filename") or row.get("file")
                    plate = row.get("plat_benar") or row.get("plate")
                    if fname and plate:
                        gt_map[os.path.basename(fname.strip())] = plate.strip()
        except Exception as e:
            print(f"[WARN] Gagal membaca ground truth CSV ({e})")
    return gt_map


def benchmark_paddle(img_bgr):
    """Menjalankan evaluasi PaddleOCR murni."""
    t0 = time.perf_counter()
    paddle_raw, paddle_conf, all_paddle = A.read_plate_with_paddleocr(img_bgr, allow_multipass=False)
    p_refined = A.refine_indonesian_plate("", paddle_raw, all_paddle) or paddle_raw
    dur_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "text": p_refined or paddle_raw,
        "raw": paddle_raw,
        "conf": paddle_conf,
        "time_ms": dur_ms,
    }


def benchmark_yolo_char(img_bgr):
    """Menjalankan evaluasi YOLO Character Model (+ RapidOCR fallback)."""
    t0 = time.perf_counter()
    row_crop = A.plate_number_row(img_bgr)
    c_raw, c_conf, _ = A.read_plate_with_char_model(row_crop, conf=0.15)
    c_raw = c_raw.upper() if c_raw else ""
    c_fused = A.refine_indonesian_plate(c_raw) if c_raw else ""
    c_valid = bool(c_fused) and A.is_valid_indonesian_plate_structure(c_fused)[0]

    final_text = c_fused or c_raw
    final_conf = c_conf
    method = "yolo_char"

    # RapidOCR fallback jika YOLO char belum valid
    if not c_valid:
        r_text, r_conf, r_all = A.rapidocr_read_plate(img_bgr, return_all=True)
        if r_text or r_all:
            r_fused = A.refine_indonesian_plate(c_raw, r_text, r_all) or r_text
            final_text = r_fused
            final_conf = r_conf
            method = "hybrid_char_rapidocr" if c_raw else "rapidocr"

    dur_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "text": final_text,
        "raw": c_raw,
        "conf": final_conf,
        "time_ms": dur_ms,
        "method": method
    }


def run_comparison(data_dir, gt_file=None, output_csv=None):
    data_path = Path(data_dir)
    if not data_path.is_dir():
        print(f"[ERROR] Folder data uji tidak ditemukan: {data_path}")
        return

    # Inisialisasi engine jika belum aktif
    if A.paddle_engine is None and A.PaddleOCR is not None:
        try:
            print("[INFO] Menginisialisasi PaddleEngine untuk benchmark...")
            A.paddle_engine = A.PaddleEngine("cpu")
        except Exception as e:
            print(f"[WARN] Gagal inisialisasi PaddleEngine: {e}")

    gt_map = load_ground_truth(gt_file)

    # Kumpulkan daftar file gambar uji
    valid_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    img_files = sorted([f for f in data_path.iterdir() if f.suffix.lower() in valid_exts and f.is_file()])

    if not img_files:
        print(f"[WARN] Tidak ada file citra uji di {data_path}")
        return

    print("=" * 115)
    print(f"  BENCHMARK AKURASI & LATENSI OCR: PADDLEOCR vs YOLO CHARACTER MODEL")
    print(f"  Folder Uji   : {data_path}")
    print(f"  Jumlah Sampel: {len(img_files)} citra")
    print("=" * 115)

    results = []
    p_correct_count = 0
    y_correct_count = 0
    total_samples = 0

    header_fmt = "{:<4} {:<24} {:<15} {:<15} {:<10} {:<18} {:<10} {:<8}"
    print(header_fmt.format("No", "File", "Plat Benar", "PaddleOCR", "Waktu (ms)", "YOLO / Rapid", "Waktu (ms)", "Unggul"))
    print("-" * 115)

    for idx, fpath in enumerate(img_files, 1):
        fname = fpath.name
        img = cv2.imread(str(fpath))
        if img is None:
            continue

        total_samples += 1

        # Ground truth dari CSV atau nama file
        if fname in gt_map:
            gt_plate = gt_map[fname]
        else:
            base_no_ext = fpath.stem
            # Jika nama file seperti B902JRN, formatkan
            gt_plate = A.refine_indonesian_plate(base_no_ext) or base_no_ext

        gt_norm = normalize_plate(gt_plate)

        # 1. Benchmark PaddleOCR
        p_res = benchmark_paddle(img)
        p_norm = normalize_plate(p_res["text"])
        p_match = (p_norm == gt_norm) if gt_norm else False
        if p_match:
            p_correct_count += 1

        # 2. Benchmark YOLO Char / RapidOCR
        y_res = benchmark_yolo_char(img)
        y_norm = normalize_plate(y_res["text"])
        y_match = (y_norm == gt_norm) if gt_norm else False
        if y_match:
            y_correct_count += 1

        # Tentukan siapa yang unggul
        if p_match and not y_match:
            winner = "Paddle"
        elif y_match and not p_match:
            winner = "YOLO"
        elif p_match and y_match:
            winner = "Sama (P)" if p_res["time_ms"] <= y_res["time_ms"] else "Sama (Y)"
        else:
            winner = "-"

        p_display = f"{p_res['text']} ({'OK' if p_match else 'FAIL'})" if gt_norm else p_res["text"]
        y_display = f"{y_res['text']} ({'OK' if y_match else 'FAIL'})" if gt_norm else y_res["text"]

        row_str = header_fmt.format(
            idx,
            fname[:23],
            gt_plate[:14],
            p_display[:14],
            f"{p_res['time_ms']:.1f}",
            y_display[:17],
            f"{y_res['time_ms']:.1f}",
            winner
        )
        print(row_str)

        results.append({
            "filename": fname,
            "plat_benar": gt_plate,
            "paddle_result": p_res["text"],
            "paddle_conf": f"{p_res['conf']:.2f}",
            "paddle_time_ms": f"{p_res['time_ms']:.1f}",
            "paddle_match": "YES" if p_match else "NO",
            "yolo_result": y_res["text"],
            "yolo_conf": f"{y_res['conf']:.2f}",
            "yolo_time_ms": f"{y_res['time_ms']:.1f}",
            "yolo_match": "YES" if y_match else "NO",
            "winner": winner
        })

    # Rekapitulasi Metrik
    p_acc = (p_correct_count / total_samples * 100.0) if total_samples > 0 else 0.0
    y_acc = (y_correct_count / total_samples * 100.0) if total_samples > 0 else 0.0
    avg_p_time = np.mean([float(r["paddle_time_ms"]) for r in results]) if results else 0.0
    avg_y_time = np.mean([float(r["yolo_time_ms"]) for r in results]) if results else 0.0

    print("=" * 115)
    print("  RINGKASAN METRIK PERFORMA:")
    print(f"  Total Sampel Teruji  : {total_samples}")
    print(f"  PaddleOCR            : Akurasi = {p_acc:.1f}% ({p_correct_count}/{total_samples}) | Rata-rata Latensi = {avg_p_time:.1f} ms")
    print(f"  YOLO Char / RapidOCR : Akurasi = {y_acc:.1f}% ({y_correct_count}/{total_samples}) | Rata-rata Latensi = {avg_y_time:.1f} ms")
    if p_acc >= y_acc:
        print(f"  KESIMPULAN           : PaddleOCR direkomendasikan sebagai mesin utama (Akurasi lebih tinggi / setara).")
    else:
        print(f"  KESIMPULAN           : YOLO Char direkomendasikan untuk efisiensi CPU.")
    print("=" * 115)

    # Simpan hasil ke CSV
    out_csv = Path(output_csv) if output_csv else (ROOT_DIR / "output" / "ocr_comparison_results.csv")
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(out_csv, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "filename", "plat_benar", "paddle_result", "paddle_conf", "paddle_time_ms", "paddle_match",
                "yolo_result", "yolo_conf", "yolo_time_ms", "yolo_match", "winner"
            ])
            writer.writeheader()
            writer.writerows(results)
        print(f"[OUTPUT] Hasil perbandingan berhasil disimpan ke CSV: {out_csv}")
    except Exception as e_csv:
        print(f"[ERROR] Gagal menyimpan CSV: {e_csv}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Komparasi & Benchmark OCR ANPR")
    parser.add_argument("--data-dir", default=str(ROOT_DIR / "data" / "plates_test"), help="Direktori folder foto plat uji")
    parser.add_argument("--ground-truth", default=str(ROOT_DIR / "data" / "plates_test" / "ground_truth.csv"), help="File CSV ground truth plat")
    parser.add_argument("--output-csv", default=str(ROOT_DIR / "output" / "ocr_comparison_results.csv"), help="Lokasi file output CSV hasil benchmark")
    args = parser.parse_args()

    run_comparison(args.data_dir, args.ground_truth, args.output_csv)
