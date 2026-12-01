#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Skrip Pengukur & Pencatat Log Latensi ANPR (Sisi AI Detect & Sisi Server Parkour POS)
Fungsi:
1. Mensimulasikan Software Parkour POS yang menembak request ke endpoint ANPR (/get_plate atau /capture_image).
2. Mengukur dan membandingkan 3 level latensi:
   - Latensi AI Detect (Waktu internal deep learning: YOLO + Plate + OCR).
   - Latensi Server ANPR (Waktu respon server dalam JSON envelope: data.alpr[0].alpr.duration).
   - Latensi Klien Parkour POS (Total Round-Trip Time dari tombol ditekan sampai JSON diterima).
3. Mencatat seluruh log transaksi ke file CSV: output/log_latency_parkour.csv.
"""

import os
import sys
import time
import json
import csv
import argparse
import requests
from datetime import datetime

DEFAULT_LOG_CSV = os.path.join("output", "log_latency_parkour.csv")
os.makedirs("output", exist_ok=True)

def mask_plate(plate_str):
    if not plate_str:
        return "-"
    parts = plate_str.strip().split()
    if len(parts) >= 2:
        num = parts[1]
        masked_num = num[0] + "*" * (len(num) - 2) + num[-1] if len(num) > 2 else "*" * len(num)
        return f"{parts[0]} {masked_num} {' '.join(parts[2:])}".strip()
    return plate_str

def init_csv(csv_path):
    if not os.path.exists(csv_path):
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Timestamp",
                "Gate_ID",
                "Endpoint_URL",
                "Plat_Nomor",
                "Confidence",
                "Parkour_Client_Latency_ms",
                "ANPR_Server_Duration_ms",
                "Network_Overhead_ms",
                "HTTP_Status",
                "Image_File"
            ])

def log_to_csv(csv_path, row_data):
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(row_data)

def test_endpoint(server_ip="127.0.0.1", port=5000, endpoint="/get_plate", gate_id="IN", timeout=3.0, csv_path=DEFAULT_LOG_CSV):
    url = f"http://{server_ip}:{port}{endpoint}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Catat waktu mulai di sisi Klien Parkour POS
    t_start = time.perf_counter()

    http_status = None
    server_dur_ms = None
    plate_detected = ""
    conf_score = 0.0
    image_file = ""

    try:
        # 2. Kirim HTTP Request ke Server ANPR (Simulasi Parkour POS)
        response = requests.get(url, timeout=timeout)
        http_status = response.status_code

        # 3. Catat waktu selesai di sisi Klien Parkour POS (Total Round-Trip Time)
        client_rtt_ms = round((time.perf_counter() - t_start) * 1000, 2)

        if response.status_code == 200:
            payload = response.json()
            alpr_data = (payload.get("data") or {}).get("alpr", [])
            if alpr_data and isinstance(alpr_data, list):
                first_item = alpr_data[0]
                alpr_info = first_item.get("alpr", {})
                server_dur_ms = alpr_info.get("duration", 0)
                image_file = first_item.get("image_file", "")
                plates = alpr_info.get("plates", [])
                if plates:
                    plate_detected = plates[0].get("plate", "")
                    conf_score = plates[0].get("confidence", 0.0)
            
            # 4. Hitung Network & Framework Overhead
            server_dur_float = float(server_dur_ms) if server_dur_ms is not None else client_rtt_ms
            overhead_ms = max(0.0, round(client_rtt_ms - server_dur_float, 2))

            # Cetak Hasil ke Console
            print("\n" + "=" * 80)
            print(f"[LOG TRANSAKSI ANPR] Waktu: {now_str} | Gate: {gate_id} ({url})")
            print("=" * 80)
            print(f"• Status HTTP Response        : {http_status} OK")
            print(f"• Plat Nomor Terdeteksi       : {mask_plate(plate_detected) if plate_detected else '(Tidak ada / Area Kosong)'}")
            print(f"• Tingkat Akurasi (Conf)      : {conf_score * 100:.1f}%" if conf_score else "• Tingkat Akurasi (Conf)      : -")
            print(f"• File Bukti Snapshot         : {os.path.basename(image_file) if image_file else '-'}")
            print("-" * 80)
            print(f"⏱️ 1. Latensi Klien Parkour POS: {client_rtt_ms:.1f} ms  (Waktu tunggu dispenser/kasir)")
            print(f"⏱️ 2. Latensi Server ANPR      : {server_dur_float:.1f} ms  (Durasi server memproses payload)")
            print(f"⏱️ 3. Selisih Jaringan/Overhead: {overhead_ms:.1f} ms  (Overhead TCP & Jaringan)")
            print("=" * 80)

            # Simpan ke CSV
            log_to_csv(csv_path, [
                now_str, gate_id, url, plate_detected, f"{conf_score:.2f}",
                client_rtt_ms, server_dur_float, overhead_ms, http_status, image_file
            ])
            return True, client_rtt_ms, server_dur_float

        else:
            client_rtt_ms = round((time.perf_counter() - t_start) * 1000, 2)
            print(f"[ERROR] HTTP Response: {response.status_code} - {response.text}")
            log_to_csv(csv_path, [now_str, gate_id, url, "ERROR", 0, client_rtt_ms, "-", "-", response.status_code, ""])
            return False, client_rtt_ms, None

    except requests.exceptions.RequestException as e:
        client_rtt_ms = round((time.perf_counter() - t_start) * 1000, 2)
        print(f"[ERROR KONEKSI] Tidak dapat terhubung ke server {url}: {e}")
        log_to_csv(csv_path, [now_str, gate_id, url, "TIMEOUT/ERROR", 0, client_rtt_ms, "-", "-", "CONNECTION_FAILED", ""])
        return False, client_rtt_ms, None


def main():
    parser = argparse.ArgumentParser(description="Pencatat Log Latensi ANPR & Parkour POS Client")
    parser.add_argument("--ip", default="127.0.0.1", help="Alamat IP Server ANPR (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port Server (5000 untuk IN, 5001 untuk OUT)")
    parser.add_argument("--endpoint", default="/get_plate", choices=["/get_plate", "/capture_image"], help="Endpoint yang diuji")
    parser.add_argument("--gate", default="IN", choices=["IN", "OUT"], help="ID Gate (IN / OUT)")
    parser.add_argument("--loop", type=int, default=1, help="Jumlah perulangan request (default: 1)")
    parser.add_argument("--delay", type=float, default=1.0, help="Jeda antar request jika loop > 1 (detik)")
    parser.add_argument("--csv", default=DEFAULT_LOG_CSV, help=f"File CSV output (default: {DEFAULT_LOG_CSV})")

    args = parser.parse_args()
    init_csv(args.csv)

    print(f"\n[START] Memulai Uji Latensi ke http://{args.ip}:{args.port}{args.endpoint} (Target: Gate {args.gate})")
    print(f"Log akan otomatis dicatat ke: {args.csv}\n")

    client_times = []
    server_times = []

    for i in range(1, args.loop + 1):
        if args.loop > 1:
            print(f"\n--- Pengujian ke-{i} dari {args.loop} ---")
        ok, c_time, s_time = test_endpoint(
            server_ip=args.ip,
            port=args.port,
            endpoint=args.endpoint,
            gate_id=args.gate,
            csv_path=args.csv
        )
        if ok and c_time is not None:
            client_times.append(c_time)
            if s_time is not None:
                server_times.append(s_time)

        if i < args.loop:
            time.sleep(args.delay)

    if len(client_times) > 1:
        avg_client = sum(client_times) / len(client_times)
        avg_server = sum(server_times) / len(server_times) if server_times else 0
        print("\n" + "=" * 50)
        print("RINGKASAN BENCHMARK LATENSI")
        print("=" * 50)
        print(f"Total Request Sukses         : {len(client_times)}/{args.loop}")
        print(f"Rata-rata Latensi Klien POS  : {avg_client:.1f} ms")
        print(f"Rata-rata Latensi Server ANPR: {avg_server:.1f} ms")
        print(f"Rata-rata Selisih Jaringan   : {max(0.0, avg_client - avg_server):.1f} ms")
        print(f"File Rekap Log CSV           : {args.csv}")
        print("=" * 50 + "\n")


if __name__ == "__main__":
    main()
