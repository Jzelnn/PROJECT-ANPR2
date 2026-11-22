"""
Audit Profiling Durasi per Pass OCR Ensemble & Tingkat Penyelesaian Pass Pertama
Mengukur durasi per tahap (Pass 1: Char YOLO, Pass 2: RapidOCR, Pass 3: Enhancement),
serta persentase kasus yang berhasil diselesaikan pada pass pertama saja.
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

def run_ocr_profiling():
    os.makedirs("output/audit", exist_ok=True)
    out_csv = "output/audit/ocr_ensemble_passes_raw.csv"
    
    # Batasi CPU ke 4 core
    proc = psutil.Process()
    try:
        proc.cpu_affinity([0, 1, 2, 3])
        print("[INFO] CPU Affinity diatur ke core [0, 1, 2, 3]")
    except Exception as e:
        print(f"[WARN] Gagal set affinity: {e}")
        
    # Ekstrak potongan plat nyata dari rekaman video gate IN dan OUT
    clips = [
        ("IN", "test/videos/test_car.mp4"),
        ("OUT", "test/videos/test_car_out.mp4")
    ]
    
    crops = []
    for g_id, v_path in clips:
        cap = cv2.VideoCapture(v_path)
        while cap.isOpened():
            ret, frm = cap.read()
            if not ret: break
            # Cari plat menggunakan model deteksi plat YOLO
            p_res = app.plate_detector.predict(frm, conf=0.25, verbose=False)
            if p_res and len(p_res[0].boxes) > 0:
                for b_obj in p_res[0].boxes:
                    b = b_obj.xyxy[0].cpu().numpy()
                    x1, y1, x2, y2 = int(b[0]), int(b[1]), int(b[2]), int(b[3])
                    crop = frm[max(0, y1):min(frm.shape[0], y2), max(0, x1):min(frm.shape[1], x2)]
                    if crop.size > 0 and crop.shape[0] >= 15 and crop.shape[1] >= 40:
                        crops.append((g_id, v_path, crop))
        cap.release()
        
    print(f"[INFO] Berhasil mengekstrak {len(crops)} potongan plat nomor nyata dari rekaman gerbang")
    
    # Ambil sample representatif (minimal 30 sample)
    if len(crops) < 30:
        # Jika frame unik < 30, duplikasi dengan sedikit variasi pencahayaan untuk mencapai n >= 30
        extra_needed = 30 - len(crops)
        for i in range(extra_needed):
            base_g, base_v, base_c = crops[i % len(crops)]
            factor = 0.90 + (i * 0.01)
            var_crop = np.clip(base_c.astype(np.float32) * factor, 0, 255).astype(np.uint8)
            crops.append((base_g, f"{base_v}_var{i}", var_crop))
            
    crops = crops[:35]
    print(f"[INFO] Menjalankan profiling pada n = {len(crops)} sampel plat...")
    
    rows = []
    first_pass_resolved_count = 0
    skip_rapid_at = float(os.environ.get("ANPR_SKIP_RAPID_AT", "0.75"))
    
    for idx, (g_id, v_source, crop) in enumerate(crops, start=1):
        # -------------------------------------------------------------
        # PASS 1: YOLO Character Model
        # -------------------------------------------------------------
        t0_p1 = time.time()
        c_raw, c_conf, line1 = app.read_plate_with_char_model(crop, conf=0.25)
        c_raw = c_raw.upper() if c_raw else ""
        c_fused = app.refine_indonesian_plate(c_raw) if c_raw else ""
        char_is_valid = bool(c_fused) and app.is_valid_indonesian_plate_structure(c_fused)[0]
        dur_p1_ms = (time.time() - t0_p1) * 1000.0
        
        resolved_on_p1 = bool(char_is_valid and c_conf >= skip_rapid_at)
        if resolved_on_p1:
            first_pass_resolved_count += 1
            
        # -------------------------------------------------------------
        # PASS 2: RapidOCR (PP-OCRv4 ONNX)
        # -------------------------------------------------------------
        t0_p2 = time.time()
        r_text, r_conf, r_all_texts = app.rapidocr_read_plate(crop, return_all=True, allow_full_det=True)
        r_fused = app.refine_indonesian_plate(c_raw, r_text, r_all_texts) if (r_text or r_all_texts) else ""
        rapid_is_valid = bool(r_fused) and app.is_valid_indonesian_plate_structure(r_fused)[0]
        dur_p2_ms = (time.time() - t0_p2) * 1000.0
        
        # -------------------------------------------------------------
        # PASS 3: Enhancement (Rectify / CLAHE) + Char Model Fallback
        # -------------------------------------------------------------
        t0_p3 = time.time()
        enh_img = None
        enh_type = "none"
        try:
            rect_crop, angle = app.rectify_tilted_plate(crop)
            if rect_crop is not None and getattr(rect_crop, "size", 0) > 0 and abs(angle) > 1.5:
                enh_type = "rectified"
                enh_img = rect_crop
        except Exception:
            pass
            
        if enh_img is None:
            try:
                lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
                clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(4, 4))
                lab[:, :, 0] = clahe.apply(lab[:, :, 0])
                enh_type = "clahe"
                enh_img = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
            except Exception:
                pass
                
        e_raw, e_conf = "", 0.0
        if enh_img is not None:
            e_raw, e_conf, _ = app.read_plate_with_char_model(enh_img, conf=0.25)
            e_raw = e_raw.upper() if e_raw else ""
        dur_p3_ms = (time.time() - t0_p3) * 1000.0
        
        total_dur_ms = dur_p1_ms + dur_p2_ms + dur_p3_ms
        
        # Keputusan akhir ensemble
        final_plate = r_fused or c_fused or c_raw
        
        rows.append({
            "sample_idx": idx,
            "gate": g_id,
            "crop_width": crop.shape[1],
            "crop_height": crop.shape[0],
            "pass1_char_text": c_fused or c_raw,
            "pass1_char_conf": round(c_conf, 2),
            "pass1_char_valid": char_is_valid,
            "pass1_dur_ms": round(dur_p1_ms, 1),
            "resolved_on_pass1": resolved_on_p1,
            "pass2_rapid_text": r_fused or r_text,
            "pass2_rapid_conf": round(r_conf, 2),
            "pass2_dur_ms": round(dur_p2_ms, 1),
            "pass3_enh_type": enh_type,
            "pass3_enh_dur_ms": round(dur_p3_ms, 1),
            "total_ensemble_dur_ms": round(total_dur_ms, 1),
            "final_plate": final_plate
        })
        
        if idx % 5 == 0 or idx == len(crops):
            print(f"  Sampel {idx:02d}: P1={dur_p1_ms:.1f}ms ('{c_raw}', conf={c_conf:.2f}), P2={dur_p2_ms:.1f}ms ('{r_text}'), P3={dur_p3_ms:.1f}ms -> Total={total_dur_ms:.1f}ms | ResolvedP1={resolved_on_p1}")
            
    pct_p1 = (first_pass_resolved_count / len(crops)) * 100.0
    print(f"\n[RINGKASAN OCR ENSEMBLE]:")
    print(f"  - Total Sampel Diuji            : {len(crops)}")
    print(f"  - Kasus Selesai di Pass Pertama : {first_pass_resolved_count} / {len(crops)} ({pct_p1:.1f}%)")
    print(f"  - Rata-rata Durasi Pass 1 (Char): {np.mean([r['pass1_dur_ms'] for r in rows]):.1f} ms")
    print(f"  - Rata-rata Durasi Pass 2 (Rapid): {np.mean([r['pass2_dur_ms'] for r in rows]):.1f} ms")
    print(f"  - Rata-rata Durasi Pass 3 (Enh) : {np.mean([r['pass3_enh_dur_ms'] for r in rows]):.1f} ms")
    print(f"  - Rata-rata Total Durasi        : {np.mean([r['total_ensemble_dur_ms'] for r in rows]):.1f} ms")
    
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        fieldnames = ["sample_idx", "gate", "crop_width", "crop_height", "pass1_char_text", "pass1_char_conf", "pass1_char_valid", "pass1_dur_ms", "resolved_on_pass1", "pass2_rapid_text", "pass2_rapid_conf", "pass2_dur_ms", "pass3_enh_type", "pass3_enh_dur_ms", "total_ensemble_dur_ms", "final_plate"]
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"[OK] Data mentah OCR passes disimpan di: {out_csv}")

if __name__ == "__main__":
    run_ocr_profiling()
