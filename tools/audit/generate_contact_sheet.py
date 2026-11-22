"""
tools/audit/generate_contact_sheet.py
Generator Lembar Kontak (Contact Sheet) & Template Ground Truth untuk Elmi.
1. Memindai seluruh gambar uji kamera gate (IN_WSMPM*, OUT_WSMPM*, MIPK*, test/images/*, data/plates_test/*).
2. Mendeteksi dan memotong plat nomor (crop plat), menyimpannya ke folder output/contact_sheet_crops/.
3. Menghasilkan output/ground_truth.template.csv untuk diisi secara manual oleh Elmi.
4. Menghasilkan lembar kontak visual output/contact_sheet.html dengan perbandingan foto utuh dan crop plat.
"""
import os
import sys
import glob
import csv
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
sys.path.insert(0, os.path.abspath("."))
from backend import app

def build_contact_sheet():
    print("=" * 70)
    print("GENERATOR LEMBAR KONTAK & TEMPLATE GROUND TRUTH ANPR")
    print("=" * 70)

    crops_dir = os.path.join("output", "contact_sheet_crops")
    os.makedirs(crops_dir, exist_ok=True)

    # Kumpulkan seluruh gambar potensial
    candidates = []
    seen_names = set()

    search_patterns = [
        "data/plates_test/*.*",
        "test/images/user_labeled/*.*",
        "test/images/New folder/New folder/*.png",
        "test/images/Foto Bis dan Truk/*.png",
        "test/images/*.jpg",
        "test/images/*.png",
        "test/images/*.webp",
        "test/images/*.jpeg"
    ]

    for pat in search_patterns:
        for p in glob.glob(pat, recursive=True):
            bname = os.path.basename(p)
            ext = os.path.splitext(bname)[1].lower()
            if ext in (".jpg", ".jpeg", ".png", ".webp") and bname not in seen_names:
                # Filter out obvious non-plate crops
                if not bname.startswith("digit") and not bname.startswith("pcx_"):
                    seen_names.add(bname)
                    candidates.append((p, bname))

    print(f"Total gambar ditemukan: {len(candidates)} file.")

    csv_template_path = os.path.join("output", "ground_truth.template.csv")
    html_sheet_path = os.path.join("output", "contact_sheet.html")

    records = []
    html_rows = []

    print("[Memproses deteksi plat dan cropping untuk tiap gambar...]")
    for idx, (p, bname) in enumerate(candidates, 1):
        img = cv2.imread(p)
        if img is None:
            continue

        ih, iw = img.shape[:2]
        crop_filename = f"crop_{idx:03d}_{bname}.jpg"
        crop_rel_path = os.path.join("contact_sheet_crops", crop_filename)
        crop_abs_path = os.path.join(crops_dir, crop_filename)

        # Coba deteksi plat dengan plate_detector
        p_crop = None
        conf = 0.0
        try:
            pdet = app.plate_detector.predict(img, imgsz=384, conf=0.15, verbose=False)[0]
            if pdet.boxes and len(pdet.boxes) > 0:
                box = pdet.boxes[0]
                conf = float(box.conf[0])
                xyxy = [int(x) for x in box.xyxy[0].tolist()]
                # Beri margin padding
                pad_x = int((xyxy[2] - xyxy[0]) * 0.1)
                pad_y = int((xyxy[3] - xyxy[1]) * 0.1)
                x1 = max(0, xyxy[0] - pad_x)
                y1 = max(0, xyxy[1] - pad_y)
                x2 = min(iw, xyxy[2] + pad_x)
                y2 = min(ih, xyxy[3] + pad_y)
                p_crop = img[y1:y2, x1:x2]
        except Exception:
            p_crop = None

        if p_crop is None or p_crop.size == 0:
            # Fallback: jika gambar sudah merupakan crop plat kecil
            if iw <= 350 and ih <= 150:
                p_crop = img.copy()
            else:
                # Simpan thumbnail tengah
                p_crop = cv2.resize(img, (200, 100))

        cv2.imwrite(crop_abs_path, p_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 90])

        # Default tebakan kategori berdasarkan nama / folder
        default_cat = "jelas"
        p_lower = p.lower()
        if "motor" in p_lower:
            default_cat = "motor"
        elif "bis" in p_lower or "truk" in p_lower:
            default_cat = "tni" if "tni" in p_lower else "jelas"
        elif "rot" in p_lower or "deskew" in p_lower:
            default_cat = "miring"

        records.append({
            "index": idx,
            "filename": bname,
            "relative_path": p.replace("\\", "/"),
            "category": default_cat,
            "plat_benar": "",
            "catatan": ""
        })

        p_slash = p.replace('\\', '/')
        html_rows.append(f"""
        <tr>
            <td style="text-align: center; font-weight: bold;">{idx}</td>
            <td>
                <code>{bname}</code><br>
                <small style="color: #666;">{p}</small>
            </td>
            <td style="text-align: center;">
                <img src="../{p_slash}" style="max-height: 90px; max-width: 160px; border: 1px solid #ccc; border-radius: 4px;">
            </td>
            <td style="text-align: center; background: #222;">
                <img src="{crop_rel_path}" style="max-height: 80px; max-width: 220px; border: 1px solid #444; border-radius: 4px;">
            </td>
            <td>
                <input type="text" style="font-family: monospace; font-size: 16px; font-weight: bold; width: 140px; text-transform: uppercase;" placeholder="B 1234 XYZ">
            </td>
            <td>
                <select style="font-size: 14px;">
                    <option value="jelas" {"selected" if default_cat=="jelas" else ""}>jelas</option>
                    <option value="buram">buram</option>
                    <option value="malam">malam</option>
                    <option value="miring" {"selected" if default_cat=="miring" else ""}>miring</option>
                    <option value="motor" {"selected" if default_cat=="motor" else ""}>motor</option>
                    <option value="dinas">dinas</option>
                    <option value="tni">tni</option>
                </select>
            </td>
            <td>
                <input type="text" style="width: 160px;" placeholder="Catatan sudut/kondisi...">
            </td>
        </tr>
        """)

    # Tulis CSV Template
    with open(csv_template_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["index", "filename", "relative_path", "category", "plat_benar", "catatan"])
        writer.writeheader()
        writer.writerows(records)

    # Tulis HTML Contact Sheet
    html_content = f"""<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <title>Lembar Kontak Ground Truth ANPR - Verifikasi Lapangan</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 20px; background: #f8f9fa; color: #333; }}
        h1 {{ margin-bottom: 5px; }}
        p.subtitle {{ color: #555; margin-top: 0; margin-bottom: 20px; }}
        .instructions {{ background: #e8f4fd; border: 1px solid #b6e0fe; padding: 15px; border-radius: 6px; margin-bottom: 20px; }}
        table {{ width: 100%; border-collapse: collapse; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-radius: 6px; overflow: hidden; }}
        th, td {{ padding: 10px 12px; border-bottom: 1px solid #eee; }}
        th {{ background: #2c3e50; color: #fff; text-align: left; font-size: 13px; text-transform: uppercase; }}
        tr:hover {{ background: #fdfdfe; }}
        code {{ background: #f1f3f5; padding: 2px 4px; border-radius: 3px; font-size: 13px; }}
        .badge {{ background: #28a745; color: #fff; padding: 3px 8px; border-radius: 12px; font-size: 12px; }}
    </style>
</head>
<body>
    <h1>📋 Lembar Kontak Ground Truth ANPR</h1>
    <p class="subtitle">Panduan verifikasi data uji plat nomor untuk Elmi & Tim Lapangan | Total Sampel: <strong>{len(records)} gambar</strong></p>

    <div class="instructions">
        <strong>Petunjuk Pengisian untuk Elmi:</strong><br>
        1. Buka berkas <code>output/ground_truth.template.csv</code> dengan Microsoft Excel atau text editor.<br>
        2. Simpan salinannya sebagai <code>output/ground_truth.local.csv</code>.<br>
        3. Lihat gambar plat di tabel visual bawah ini, kemudian isi kolom <code>plat_benar</code> pada CSV (contoh: <code>B 902 JRN</code>).<br>
        4. Tentukan kategori: <code>jelas</code>, <code>buram</code>, <code>malam</code>, <code>miring</code>, <code>motor</code>, <code>dinas</code>, atau <code>tni</code>.<br>
        5. Setelah disimpan, skrip evaluasi <code>tools/audit/benchmark_ocr_configurations.py</code> akan otomatis membandingkan 3 konfigurasi OCR.
    </div>

    <table>
        <thead>
            <tr>
                <th style="width: 40px; text-align: center;">#</th>
                <th style="width: 260px;">Nama File & Path</th>
                <th style="width: 180px; text-align: center;">Foto Asli</th>
                <th style="width: 240px; text-align: center;">Crop Plat Nomor</th>
                <th style="width: 160px;">Plat Nomor Sebenarnya</th>
                <th style="width: 120px;">Kategori</th>
                <th>Catatan</th>
            </tr>
        </thead>
        <tbody>
            {"".join(html_rows)}
        </tbody>
    </table>
</body>
</html>
"""
    with open(html_sheet_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"\n[SUKSES] Lembar kontak visual berhasil dibuat : {html_sheet_path}")
    print(f"[SUKSES] Template CSV ground truth dibuat       : {csv_template_path}")
    print(f"Total baris template: {len(records)} baris.")

if __name__ == "__main__":
    build_contact_sheet()
