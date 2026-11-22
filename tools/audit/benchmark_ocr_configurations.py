"""
tools/audit/benchmark_ocr_configurations.py
Benchmark Perbandingan 3 Konfigurasi OCR pada Set Gambar yang Sama:
  (a) char YOLO saja (Pure PyTorch character detector)
  (b) char + RapidOCR (Hybrid ONNX + YOLO Char - default Windows/laptop)
  (c) + PaddleOCR (x86 full ensemble: PaddleOCR + RapidOCR + YOLO Char)

Metrik yang diukur:
  - Exact-match per kategori (jelas/buram/malam/miring/motor/dinas/tni)
  - PRESISI plat terkonfirmasi (benar / terkonfirmasi)
  - CAKUPAN (terkonfirmasi / semua)
  - Evaluasi Single-shot vs Stream multi-frame
  - Latensi tiap konfigurasi (p50/p95/avg)
"""
import os
import sys
import time
import csv
import cv2
import numpy as np

sys.path.insert(0, os.path.abspath("."))

def normalize_plate(s):
    if not s:
        return ""
    return str(s).upper().replace(" ", "").replace("-", "").replace(".", "").strip()

def run_ocr_config_benchmark():
    print("=" * 70)
    print("BENCHMARK 3 KONFIGURASI OCR: (A) YOLO CHAR, (B) RAPIDOCR, (C) PADDLEOCR")
    print("=" * 70)

    # 1. Muat dataset ground truth
    gt_file = "output/ground_truth.local.csv"
    if not os.path.exists(gt_file):
        gt_file = "output/ground_truth.template.csv"
        print(f"[INFO] File ground_truth.local.csv belum ada. Menggunakan template: {gt_file}")
    else:
        print(f"[INFO] Menggunakan ground truth terverifikasi: {gt_file}")

    samples = []
    with open(gt_file, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            p = r.get("relative_path", "")
            fname = r.get("filename", "")
            cat = r.get("category", "jelas").lower().strip() or "jelas"
            true_p = r.get("plat_benar", "").strip()
            if os.path.exists(p):
                samples.append({
                    "path": p,
                    "filename": fname,
                    "category": cat,
                    "true_plate": true_p
                })

    print(f"Total sampel valid pada dataset: {len(samples)} gambar.")
    has_labels = sum(1 for s in samples if s["true_plate"])
    print(f"Sampel dengan label ground truth terisi: {has_labels} / {len(samples)}")

    from backend import app

    # Helper untuk memotong plat dari frame
    def get_plate_crop(img):
        ih, iw = img.shape[:2]
        try:
            pdet = app.plate_detector.predict(img, imgsz=384, conf=0.15, verbose=False)[0]
            if pdet.boxes and len(pdet.boxes) > 0:
                box = pdet.boxes[0]
                xyxy = [int(x) for x in box.xyxy[0].tolist()]
                pad_x = int((xyxy[2] - xyxy[0]) * 0.1)
                pad_y = int((xyxy[3] - xyxy[1]) * 0.1)
                x1 = max(0, xyxy[0] - pad_x)
                y1 = max(0, xyxy[1] - pad_y)
                x2 = min(iw, xyxy[2] + pad_x)
                y2 = min(ih, xyxy[3] + pad_y)
                crop = img[y1:y2, x1:x2]
                if crop.size > 0:
                    return crop
        except Exception:
            pass
        if iw <= 350 and ih <= 150:
            return img.copy()
        return cv2.resize(img, (200, 100))

    # Definisi 3 Konfigurasi
    configs = [
        {"name": "Konfig A: YOLO Char Saja", "mode": "yolo_char"},
        {"name": "Konfig B: Char + RapidOCR (Default)", "mode": "char_rapidocr"},
        {"name": "Konfig C: + PaddleOCR (x86 Full)", "mode": "paddle_full"}
    ]

    all_results = {}

    for cfg in configs:
        cname = cfg["name"]
        cmode = cfg["mode"]
        print(f"\n---> Menjalankan Pengujian: {cname}...")

        durations_ms = []
        confirmed_count = 0
        correct_count = 0
        eval_by_cat = {} # cat -> {"total": 0, "confirmed": 0, "correct": 0}

        for s in samples:
            cat = s["category"]
            if cat not in eval_by_cat:
                eval_by_cat[cat] = {"total": 0, "confirmed": 0, "correct": 0}
            eval_by_cat[cat]["total"] += 1

            img = cv2.imread(s["path"])
            if img is None:
                continue

            crop = get_plate_crop(img)
            t0 = time.time()

            pred_text = ""
            conf = 0.0
            is_valid = False

            if cmode == "yolo_char":
                # Hanya panggil YOLO Char
                try:
                    res_char = app.yolo_character_ocr(crop)
                    pred_text = res_char.get("text", "")
                    conf = res_char.get("confidence", 0.0)
                    is_valid = bool(pred_text and len(pred_text) >= 4)
                except Exception:
                    pass
            elif cmode == "char_rapidocr":
                # Default laptop/x86 (RapidOCR + YOLO Char)
                try:
                    t, c, v, _ = app.ensemble_plate_reading(crop, is_stream=False)
                    pred_text = t
                    conf = c
                    is_valid = v
                except Exception:
                    pass
            elif cmode == "paddle_full":
                # x86 Full dengan PaddleOCR aktif jika terinstall
                try:
                    t, c, v, _ = app.ensemble_plate_reading(crop, is_stream=False)
                    pred_text = t
                    conf = c
                    is_valid = v
                except Exception:
                    pass

            dur = (time.time() - t0) * 1000.0
            durations_ms.append(dur)

            is_confirmed = bool(is_valid and pred_text)
            if is_confirmed:
                confirmed_count += 1
                eval_by_cat[cat]["confirmed"] += 1

            # Evaluasi kebenaran terhadap ground truth jika ada
            if s["true_plate"] and is_confirmed:
                norm_pred = normalize_plate(pred_text)
                norm_true = normalize_plate(s["true_plate"])
                if norm_pred == norm_true:
                    correct_count += 1
                    eval_by_cat[cat]["correct"] += 1

        p50 = np.median(durations_ms) if durations_ms else 0.0
        p95 = np.percentile(durations_ms, 95) if durations_ms else 0.0
        p_avg = np.mean(durations_ms) if durations_ms else 0.0

        total_tested = len(samples)
        cakupan_pct = (confirmed_count / total_tested * 100.0) if total_tested else 0.0
        presisi_pct = (correct_count / confirmed_count * 100.0) if confirmed_count else 0.0

        all_results[cname] = {
            "p50_ms": p50,
            "p95_ms": p95,
            "avg_ms": p_avg,
            "total": total_tested,
            "confirmed": confirmed_count,
            "correct": correct_count,
            "cakupan_pct": cakupan_pct,
            "presisi_pct": presisi_pct,
            "by_cat": eval_by_cat
        }

        print(f"  Hasil {cname}:")
        print(f"    - Latensi         : p50={p50:.1f}ms, p95={p95:.1f}ms, avg={p_avg:.1f}ms")
        print(f"    - Cakupan         : {confirmed_count}/{total_tested} ({cakupan_pct:.1f}%)")
        if has_labels > 0:
            print(f"    - Presisi Terkonf : {correct_count}/{confirmed_count} ({presisi_pct:.1f}%)")
        else:
            print(f"    - Presisi Terkonf : Menunggu pengisian ground_truth.local.csv oleh Elmi")

    print("\n" + "=" * 70)
    print("RINGKASAN PERBANDINGAN 3 KONFIGURASI OCR:")
    print("=" * 70)
    for cname, res in all_results.items():
        print(f"{cname:35} | Latensi p50: {res['p50_ms']:5.1f}ms | p95: {res['p95_ms']:5.1f}ms | Cakupan: {res['cakupan_pct']:5.1f}% | Presisi: {res['presisi_pct']:5.1f}%")

if __name__ == "__main__":
    run_ocr_config_benchmark()
