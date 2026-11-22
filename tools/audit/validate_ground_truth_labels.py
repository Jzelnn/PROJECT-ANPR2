"""
tools/audit/validate_ground_truth_labels.py
Validasi Data Ground Truth (T7):
Memvalidasi file ground_truth.local.csv jika sudah diisi oleh Elmi:
- Format plat nomor (Regex plat sipil Indonesia standar: 1-2 huruf, 1-4 digit angka, 1-3 huruf seri belakang; atau plat dinas/TNI).
- Duplikasi nama file (tiap baris harus merujuk ke file citra unik).
- Validitas kategori (harus salah satu dari: jelas, buram, malam, miring, motor, dinas, tni).
- Melaporkan baris dan rincian masalah.
"""
import os
import sys
import re
import csv

VALID_CATEGORIES = {"jelas", "buram", "malam", "miring", "motor", "dinas", "tni"}

# Regex Plat Sipil: Contoh B 1234 ABC, AB 902 JRN, D 1 A
CIVIL_PLATE_REGEX = re.compile(r"^[A-Z]{1,2}\s*\d{1,4}\s*[A-Z]{1,3}$")
# Regex Plat Dinas / TNI / Polri: Contoh 523-07, 1234-00
MILITARY_GOV_REGEX = re.compile(r"^\d{3,5}[-\s]\d{2}$")

def validate_csv(csv_path):
    print("=" * 70)
    print(f"VALIDASI DATA GROUND TRUTH: {csv_path}")
    print("=" * 70)

    if not os.path.exists(csv_path):
        print(f"[STATUS] File '{csv_path}' belum ditemukan (menunggu pengisian oleh Elmi).")
        print("Template isian tersedia di: output/ground_truth.template.csv")
        return False, []

    issues = []
    seen_filenames = set()
    total_rows = 0
    filled_rows = 0

    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row_idx, row in enumerate(reader, start=2): # Header baris 1
            total_rows += 1
            fname = row.get("filename", "").strip()
            gt = (row.get("ground_truth") or row.get("plat_benar") or "").strip()
            cat = row.get("category", "").strip().lower()

            # 1. Cek duplikasi file
            if fname in seen_filenames:
                issues.append((row_idx, fname, f"Nama file ganda (duplikat): {fname}"))
            seen_filenames.add(fname)

            # Jika ground truth belum diisi
            if not gt:
                continue

            filled_rows += 1

            # 2. Cek kategori valid
            if cat and cat not in VALID_CATEGORIES:
                issues.append((row_idx, fname, f"Kategori tidak valid: '{cat}'. Pilihan yang diizinkan: {sorted(list(VALID_CATEGORIES))}"))

            # 3. Cek format plat nomor
            clean_gt = re.sub(r"\s+", " ", gt).strip().upper()
            is_valid_format = CIVIL_PLATE_REGEX.match(clean_gt) or MILITARY_GOV_REGEX.match(clean_gt)

            if not is_valid_format:
                # Cek jika plat khusus (misal nama atau plat luar negeri)
                issues.append((row_idx, fname, f"Format plat mencurigakan/non-standar: '{clean_gt}'"))

    print(f"Total baris diperiksa : {total_rows}")
    print(f"Baris terisi          : {filled_rows}")
    print(f"Jumlah anomali/isu    : {len(issues)}")
    print("-" * 70)

    if issues:
        print("DAFTAR ISU DITEMUKAN:")
        for r_idx, fn, msg in issues:
            print(f"  - Baris {r_idx} [{fn}]: {msg}")
        return False, issues
    else:
        if filled_rows > 0:
            print("[BERHASIL] Seluruh baris terisi memenuhi format standar plat dan kategori valid.")
        else:
            print("[INFO] File ditemukan tetapi seluruh kolom ground_truth masih kosong.")
        return True, []

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "output/ground_truth.local.csv"
    validate_csv(target)
