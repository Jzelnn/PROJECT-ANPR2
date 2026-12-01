#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Skrip Pembaca Log Hasil Deteksi ANPR (Raspberry Pi & Windows)
Membaca file database riwayat transaksi: output/parking_history.json

Fitur:
1. Menampilkan N transaksi terakhir dalam format tabel rapi.
2. Mode Live Watch (--watch / -w) untuk memantau deteksi baru secara real-time.
3. Filter berdasarkan gerbang (--gate IN / --gate OUT).
4. Statistik ringkasan transaksi (--summary).
5. Ekspor ke CSV (--export nama_file.csv).
"""

import os
import sys
import json
import time
import argparse
from datetime import datetime

DEFAULT_HISTORY_FILE = os.path.join("output", "parking_history.json")

def mask_plate(plate_str):
    """Menyamarkan karakter tengah plat nomor untuk keamanan privasi."""
    if not plate_str:
        return "-"
    parts = plate_str.strip().split()
    if len(parts) >= 2:
        num = parts[1]
        if len(num) > 2:
            masked_num = num[0] + "*" * (len(num) - 2) + num[-1]
        else:
            masked_num = "*" * len(num)
        return f"{parts[0]} {masked_num} {' '.join(parts[2:])}".strip()
    return plate_str

def load_records(file_path):
    if not os.path.exists(file_path):
        return []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    except Exception as e:
        print(f"[ERROR] Gagal membaca file log: {e}", file=sys.stderr)
    return []

def format_row(cols, widths):
    row_str = ""
    for col, width in zip(cols, widths):
        row_str += f"{str(col):<{width}} | "
    return row_str.rstrip(" | ")

def print_table(records, limit=15, gate_filter=None, show_masked=True):
    if gate_filter:
        records = [r for r in records if str(r.get("gate_id", "")).upper() == gate_filter.upper()]

    if not records:
        print(f"\n[INFO] Belum ada log deteksi yang tersimpan" + (f" untuk Gate {gate_filter}." if gate_filter else "."))
        return

    # Ambil transaksi terbaru (elemen awal adalah yang paling baru)
    display_records = records[:limit]

    headers = ["No", "Timestamp", "Gate", "Plat Nomor", "Tipe Mobil", "Confidence", "Status", "Durasi (ms)", "Foto Bukti"]
    widths = [4, 19, 5, 12, 11, 10, 10, 11, 26]

    print("\n" + "=" * 120)
    print("LOG HASIL DETEKSI ANPR PARKOUR (TRANSAKSI TERBARU)")
    print("=" * 120)
    print(format_row(headers, widths))
    print("-" * 120)

    for idx, r in enumerate(display_records, 1):
        ts = r.get("timestamp", "-")[:19]
        gate = r.get("gate_id", "-")
        plate = r.get("license_plate") or r.get("plate_number") or "-"
        if show_masked and plate != "-":
            plate = mask_plate(plate)
        v_type = (r.get("body_style") or r.get("vehicle_type") or "-").upper()
        conf = r.get("confidence") or r.get("ocr_confidence") or 0.0
        conf_str = f"{conf * 100:.1f}%" if conf else "-"
        status = r.get("status", "OK")
        
        # Timing / Latency
        timing = r.get("timing") or {}
        dur = timing.get("total_ms") or r.get("processing_ms") or "-"
        dur_str = f"{float(dur):.0f} ms" if isinstance(dur, (int, float)) else str(dur)
        
        # Snapshot filename
        snap_url = r.get("snapshot_url", "-")
        snap_file = os.path.basename(snap_url) if snap_url != "-" else "-"
        if len(snap_file) > 25:
            snap_file = snap_file[:22] + "..."

        row = [idx, ts, gate, plate, v_type, conf_str, status, dur_str, snap_file]
        print(format_row(row, widths))

    print("-" * 120)
    print(f"Menampilkan {len(display_records)} dari total {len(records)} transaksi terdaftar.")
    print("=" * 120 + "\n")

def print_summary(records):
    if not records:
        print("[INFO] Tidak ada data untuk dihitung statistik.")
        return

    total = len(records)
    gate_in_count = sum(1 for r in records if str(r.get("gate_id", "")).upper() == "IN")
    gate_out_count = sum(1 for r in records if str(r.get("gate_id", "")).upper() == "OUT")
    
    confs = [r.get("confidence", 0.0) for r in records if r.get("confidence")]
    avg_conf = (sum(confs) / len(confs) * 100) if confs else 0.0

    durations = []
    for r in records:
        t = (r.get("timing") or {}).get("total_ms") or r.get("processing_ms")
        if isinstance(t, (int, float)):
            durations.append(t)
    avg_dur = (sum(durations) / len(durations)) if durations else 0.0

    print("\n" + "=" * 50)
    print("RINGKASAN STATISTIK DETEKSI ANPR")
    print("=" * 50)
    print(f"Total Kendaraan Terdeteksi : {total}")
    print(f"Transaski Gate IN (Masuk)  : {gate_in_count}")
    print(f"Transaski Gate OUT (Keluar): {gate_out_count}")
    print(f"Rata-rata Akurasi (Conf)   : {avg_conf:.1f}%")
    print(f"Rata-rata Waktu Inferensi  : {avg_dur:.1f} ms")
    print("=" * 50 + "\n")

def export_csv(records, output_csv):
    import csv
    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Timestamp", "Gate", "Plat_Nomor", "Tipe_Kendaraan", "Body_Style", "Confidence", "Status", "Processing_ms", "Snapshot_File"])
        for r in records:
            writer.writerow([
                r.get("id", ""),
                r.get("timestamp", ""),
                r.get("gate_id", ""),
                r.get("license_plate", ""),
                r.get("vehicle_type", ""),
                r.get("body_style", ""),
                r.get("confidence", ""),
                r.get("status", ""),
                (r.get("timing") or {}).get("total_ms") or r.get("processing_ms", ""),
                r.get("snapshot_url", "")
            ])
    print(f"[BERHASIL] Log deteksi diekspor ke file CSV: {output_csv}")

def watch_live(file_path, gate_filter=None):
    print(f"\n[LIVE MONITORING] Memantau deteksi baru secara real-time dari {file_path}...")
    print("Tekan Ctrl+C untuk berhenti.\n")
    print(f"{'Waktu':<19} | {'Gate':<5} | {'Plat Nomor':<12} | {'Tipe':<10} | {'Conf':<7} | {'Foto Bukti'}")
    print("-" * 80)

    last_seen_ids = set()
    initial_records = load_records(file_path)
    for r in initial_records:
        rec_id = r.get("id") or r.get("epoch") or r.get("timestamp")
        if rec_id:
            last_seen_ids.add(rec_id)

    try:
        while True:
            records = load_records(file_path)
            new_records = []
            for r in records:
                rec_id = r.get("id") or r.get("epoch") or r.get("timestamp")
                if rec_id and rec_id not in last_seen_ids:
                    new_records.append(r)
                    last_seen_ids.add(rec_id)

            if new_records:
                for r in reversed(new_records):
                    gate = str(r.get("gate_id", "IN")).upper()
                    if gate_filter and gate != gate_filter.upper():
                        continue
                    ts = str(r.get("timestamp", "-"))[:19]
                    plate = mask_plate(r.get("license_plate") or r.get("plate_number") or "-")
                    v_type = str(r.get("body_style") or r.get("vehicle_type") or "-").upper()
                    conf = r.get("confidence") or 0.0
                    conf_str = f"{conf*100:.1f}%" if conf else "-"
                    snap = os.path.basename(r.get("snapshot_url", "-"))
                    print(f"{ts:<19} | {gate:<5} | {plate:<12} | {v_type:<10} | {conf_str:<7} | {snap}")
            
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[INFO] Live monitoring dihentikan.")


def main():
    parser = argparse.ArgumentParser(description="Membaca dan Memantau Log Hasil Deteksi ANPR Parkour")
    parser.add_argument("-f", "--file", default=DEFAULT_HISTORY_FILE, help=f"Path ke file json (default: {DEFAULT_HISTORY_FILE})")
    parser.add_argument("-n", "--limit", type=int, default=15, help="Jumlah baris data yang ingin ditampilkan (default: 15)")
    parser.add_argument("-g", "--gate", choices=["IN", "OUT"], help="Filter gerbang (IN atau OUT)")
    parser.add_argument("-w", "--watch", action="store_true", help="Mode live follow (pantau terus-menerus saat ada mobil baru)")
    parser.add_argument("-s", "--summary", action="store_true", help="Tampilkan ringkasan statistik deteksi")
    parser.add_argument("-e", "--export", type=str, help="Ekspor data ke file CSV (contoh: -e log_anpr.csv)")
    parser.add_argument("--unmask", action="store_true", help="Tampilkan plat nomor asli tanpa disamarkan")

    args = parser.parse_args()

    if args.watch:
        watch_live(args.file, gate_filter=args.gate)
        return

    records = load_records(args.file)
    if not records:
        print(f"[PERINGATAN] File {args.file} belum memiliki catatan transaksi atau belum ditemukan.")
        return

    if args.export:
        export_csv(records, args.export)

    if args.summary:
        print_summary(records)

    print_table(records, limit=args.limit, gate_filter=args.gate, show_masked=not args.unmask)


if __name__ == "__main__":
    main()
