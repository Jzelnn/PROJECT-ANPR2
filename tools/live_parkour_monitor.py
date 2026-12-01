#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Live Parkour Latency & Detection Monitor
Skrip khusus untuk memantau latensi dan hasil deteksi AI secara real-time
saat tombol dispenser / kasir Parkour ditekan.

Cara Menjalankan:
  Di Raspberry Pi: python3 tools/live_parkour_monitor.py
  Di Windows     : py -3.9 tools/live_parkour_monitor.py
"""

import os
import sys
import time
import json
from datetime import datetime

HISTORY_FILE = os.path.join("output", "parking_history.json")

def mask_plate(plate_str):
    if not plate_str:
        return "-"
    parts = plate_str.strip().split()
    if len(parts) >= 2:
        num = parts[1]
        masked_num = num[0] + "*" * (len(num) - 2) + num[-1] if len(num) > 2 else "*" * len(num)
        return f"{parts[0]} {masked_num} {' '.join(parts[2:])}".strip()
    return plate_str

def main():
    print("=" * 90)
    print("   LIVE MONITOR LATENSI ANPR & PARKOUR DISPENSER   ")
    print("=" * 90)
    print("Status   : Menunggu aksi tombol dispenser / scanner kasir Parkour...")
    print(f"Target   : Memantau database in-memory disk: {HISTORY_FILE}")
    print("Tekan Ctrl+C untuk keluar.\n")
    print(f"{'Waktu':<19} | {'Gate':<5} | {'Plat Nomor':<12} | {'Akurasi':<8} | {'Latensi AI':<12} | {'Status Respon'}")
    print("-" * 90)

    last_record_id = None

    # Muat rekor terakhir saat ini agar tidak mencetak transaksi lama
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                records = json.load(f)
                if records and isinstance(records, list):
                    last_record_id = records[0].get("id") or records[0].get("epoch")
        except Exception:
            pass

    try:
        while True:
            if os.path.exists(HISTORY_FILE):
                try:
                    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                        records = json.load(f)
                        if records and isinstance(records, list):
                            latest = records[0]
                            curr_id = latest.get("id") or latest.get("epoch")

                            if curr_id != last_record_id:
                                last_record_id = curr_id

                                ts = str(latest.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))[:19]
                                gate = str(latest.get("gate_id", "IN")).upper()
                                plate_raw = latest.get("license_plate") or latest.get("plate_number") or ""
                                plate = mask_plate(plate_raw) if plate_raw else "(Kosong)"
                                conf = latest.get("confidence") or latest.get("ocr_confidence") or 0.0
                                conf_str = f"{conf * 100:.1f}%" if conf else "-"

                                # Ambil rincian latensi AI
                                timing = latest.get("timing") or {}
                                v_ms = timing.get("vehicle_ms", 0.0)
                                p_ms = timing.get("plate_ms", 0.0)
                                ocr_ms = timing.get("ocr_ms", 0.0)
                                total_ai = timing.get("total_ms") or latest.get("processing_ms") or (v_ms + p_ms + ocr_ms)
                                ai_dur_str = f"{float(total_ai):.0f} ms" if total_ai else "-"

                                # Status respons ke Parkour
                                if total_ai and total_ai < 100:
                                    resp_status = "FAST-LIVE (<100ms)"
                                elif total_ai and total_ai < 850:
                                    resp_status = "PENDING-WAIT (<850ms)"
                                else:
                                    resp_status = "CONFIRMED"

                                print(f"{ts:<19} | {gate:<5} | {plate:<12} | {conf_str:<8} | {ai_dur_str:<12} | {resp_status}")

                                # Detail breakdown jika ada
                                if v_ms or p_ms or ocr_ms:
                                    print(f"  └──> Rincian AI: YOLO Vehicle={v_ms:.0f}ms | YOLO Plate={p_ms:.0f}ms | OCR={ocr_ms:.0f}ms")
                                snap = latest.get("snapshot_url")
                                if snap:
                                    print(f"  └──> File Foto : {snap}\n")

                except Exception:
                    pass

            time.sleep(0.3)

    except KeyboardInterrupt:
        print("\n[INFO] Monitoring dihentikan.")

if __name__ == "__main__":
    main()
