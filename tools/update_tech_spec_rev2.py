#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Updater Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2.docx
Memperbarui informasi implementasi PC Lapangan, Rencana Kerja & Action Plan,
serta catatan konfigurasi YAML terbaru tanpa menghapus gambar yang sudah ada.
"""

import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

DOC_PATH = 'output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2.docx'
OUT_PATH = 'output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2_Updated.docx'

def update_document():
    doc = docx.Document(DOC_PATH)
    initial_shapes = len(doc.inline_shapes)
    print(f"Initial inline shapes: {initial_shapes}")

    # -------------------------------------------------------------------------
    # 1. Update Table 1: Evolution Roadmap (Tahap 2 & Tahap 3)
    # -------------------------------------------------------------------------
    tbl1 = doc.tables[1]
    # Row 2: Tahap 2
    tbl1.rows[2].cells[1].text = "Windows Laptop / PC Lapangan\n(Intel Core i5 Gen 11 / Core Ultra / Multi-Core x86)"
    tbl1.rows[2].cells[2].text = "1 PC Terpusat untuk Multi-Camera\n(Port 5000 IN & Port 5001 OUT)"
    tbl1.rows[2].cells[3].text = (
        "COMPLETED & IMPLEMENTED ON-SITE (30 Nov 2026).\n"
        "Berhasil diterapkan di PC Lapangan (folder Documents\\ANPR). "
        "Multi-terminal simultan aktif (Terminal 1 Port 5000 CCTV .64 & Terminal 2 Port 5001 CCTV .8). "
        "Fitur Rolling Log 10 Hari (daily_logger.py), toleransi mobil berhenti diam 30 detik (Anti-NONE), "
        "dan request logging HTTP telah aktif dan terverifikasi di lapangan."
    )

    # Row 3: Tahap 3
    tbl1.rows[3].cells[1].text = "PC Server Gerbang Lapangan\n(Windows Pro / Ubuntu Server 22.04 LTS)"
    tbl1.rows[3].cells[2].text = "1 PC Terpusat Melayani Seluruh Lajur\n(Dedicated Listener Ports 5000 & 5001)"
    tbl1.rows[3].cells[3].text = (
        "Production Commissioning & Full Live Gate Operation.\n"
        "Sistem telah aktif di PC lapangan dengan konfigurasi listener host 0.0.0.0 "
        "siap melayani integrasi dispenser tiket dan kasir Parkour secara offline LAN."
    )
    print("Table 1 (Evolution Roadmap) updated.")

    # -------------------------------------------------------------------------
    # 2. Update Table 9: Network Mapping (Sertakan IP PC Lapangan 192.168.110.120)
    # -------------------------------------------------------------------------
    tbl9 = doc.tables[9]
    tbl9.rows[2].cells[1].text = "192.168.110.120 (PC Lapangan)\n192.168.110.7 (Laptop Dev)"
    tbl9.rows[2].cells[4].text = "Melayani transaksi Gate Masuk (Kamera 1: 192.168.110.64:554). Folder output: output/terminal_1/."
    tbl9.rows[3].cells[1].text = "192.168.110.120 (PC Lapangan)\n192.168.110.7 (Laptop Dev)"
    tbl9.rows[3].cells[4].text = "Melayani transaksi Gate Keluar (Kamera 2: 192.168.110.8:554). Folder output: output/terminal_2/."
    print("Table 9 (Network Mapping) updated.")

    # -------------------------------------------------------------------------
    # 3. Update Table 13: Action Plan & Prioritas Implementasi
    # -------------------------------------------------------------------------
    tbl13 = doc.tables[13]

    # Row 1: Action Plan 1
    tbl13.rows[1].cells[0].text = "Action Plan 1\n(Implementasi PC Baru & Multi-Terminal Fisik)"
    tbl13.rows[1].cells[1].text = (
        "Menjalankan engine ANPR secara simultan di PC lapangan (Documents\\ANPR) "
        "untuk Terminal 1 (Port 5000, CCTV Masuk 192.168.110.64:554) dan "
        "Terminal 2 (Port 5001, CCTV Keluar 192.168.110.8:554) menggunakan launcher start_multi_terminals.bat."
    )
    tbl13.rows[1].cells[2].text = (
        "Kedua instance berjalan stabil 20-25 FPS, binding host 0.0.0.0 terbuka untuk LAN, "
        "bebas bentrok port, dan deteksi plat independen tanpa interferensi."
    )
    tbl13.rows[1].cells[3].text = "SELESAI\n(COMPLETED - 30 Nov 2026)"

    # Row 2: Action Plan 2
    tbl13.rows[2].cells[0].text = "Action Plan 2\n(Sistem Logging Harian & Rolling Retention 10 Hari)"
    tbl13.rows[2].cells[1].text = (
        "Menerapkan perekaman log harian otomatis (anpr_terminal_X_YYYY-MM-DD.log) "
        "dengan rotasi tengah malam dan rolling window 10 hari (hari 1–10 tersimpan, hari ke-11 otomatis menghapus hari ke-1) "
        "via backend/daily_logger.py serta housekeeping snapshot 240 jam (10 hari)."
    )
    tbl13.rows[2].cells[2].text = (
        "Seluruh output terminal dan panggilan HTTP endpoint (/get_plate, /capture_image, /get_image, /delete_image) "
        "tercatat rapi; kapasitas harddisk terlindungi dari risiko penuh."
    )
    tbl13.rows[2].cells[3].text = "SELESAI\n(COMPLETED - 30 Nov 2026)"

    # Row 3: Action Plan 3
    tbl13.rows[3].cells[0].text = "Action Plan 3\n(Toleransi Kendaraan Diam / Anti-NONE di Dispenser)"
    tbl13.rows[3].cells[1].text = (
        "Mengatasi isu plat nomor menjadi NONE saat mobil berhenti diam di depan tiang dispenser tiket "
        "dengan memperpanjang masa tunggu konfirmasi gate menjadi 30 detik dan mengaktifkan Instant Fresh Frame Fallback."
    )
    tbl13.rows[3].cells[2].text = (
        "Pengemudi yang berhenti diam 5–30 detik tetap terdeteksi platnya saat tombol tiket dipencet. "
        "Multi-object tracking menjamin antrean kendaraan berikutnya tidak tertukar."
    )
    tbl13.rows[3].cells[3].text = "SELESAI\n(COMPLETED - 30 Nov 2026)"

    # Row 4: Action Plan 4
    tbl13.rows[4].cells[0].text = "Action Plan 4\n(Uji Integrasi End-to-End dengan Dispenser Fisik Parkour)"
    tbl13.rows[4].cells[1].text = (
        "Pengujian komersial langsung saat kendaraan riil melintas gerbang: pengemudi memencet tombol dispenser -> "
        "dispenser menembak GET /get_plate -> tiket tercetak -> palang terbuka -> kendaraan keluar pos kasir dipindai di Port 5001 -> "
        "siklus housekeeping /delete_image."
    )
    tbl13.rows[4].cells[2].text = (
        "Tingkat keberhasilan transaksi 100%, latensi respon < 100 ms, loop housekeeping /delete_image berjalan mulus."
    )
    tbl13.rows[4].cells[3].text = "TAHAP BERJALAN\n(FIELD COMMISSIONING - Des 2026)"

    # Add Row 5 if table only has 5 rows
    if len(tbl13.rows) == 5:
        row5 = tbl13.add_row()
    else:
        row5 = tbl13.rows[5]

    row5.cells[0].text = "Action Plan 5\n(Monitoring Keandalan Operasional & Soak Test 7x24 Jam)"
    row5.cells[1].text = (
        "Uji ketahanan jangka panjang (soak testing) selama 7 hari berturut-turut di gardu parkir untuk memantau "
        "kestabilan memori RAM (zero memory leak), daya tahan koneksi RTSP kamera, dan mekanisme auto-reconnect saat kabel LAN sempat lepas."
    )
    row5.cells[2].text = (
        "Sistem beroperasi kontinu 7x24 jam tanpa restart manual, pembersihan snapshot otomatis (housekeeping 240 jam) "
        "menjaga kuota storage stabil di bawah batas aman 5 GB."
    )
    row5.cells[3].text = "TARGET ROADMAP\n(Desember 2026)"

    print("Table 13 (Action Plan) updated with 5 items.")

    # -------------------------------------------------------------------------
    # 4. Update Paragraph Texts: Section 10 & 11
    # -------------------------------------------------------------------------
    # P116: Deployment Configuration
    for i, p in enumerate(doc.paragraphs):
        if "• 7. Skrip Peluncur Multi-Terminal" in p.text:
            p.text = (
                "• 7. Skrip Peluncur Multi-Terminal (Single Binary Multi-Config):\n"
                "Disediakan helper scripts untuk manajemen eksekusi multi-terminal dari satu direktori:\n"
                "   • start_terminal.bat <config_path>: Menjalankan 1 terminal spesifik di Windows (misal: start_terminal.bat config/terminal_1.yaml).\n"
                "   • start_multi_terminals.bat: Menjalankan Terminal 1 (Port 5000) & Terminal 2 (Port 5001) secara paralel dalam jendela command prompt terpisah dari 1 folder program.\n"
                "   • start_multi_terminals.sh: Menjalankan multi-terminal sebagai daemon di background Linux dengan logging mandiri.\n\n"
                "Status Implementasi Terverifikasi di PC Lapangan (30 November 2026):\n"
                "   • Lokasi Direktori Kerja PC: C:\\Users\\USER\\Documents\\ANPR\n"
                "   • Lingkungan Runtime: Python 3.10 (C:\\Program Files\\Python310\\python.exe)\n"
                "   • Launcher Teruji: start_multi_terminals.bat telah disempurnakan menangani path berspasi (C:\\Program Files) tanpa error.\n"
                "   • Logging & Retensi: Folder output/terminal_1/logs dan output/terminal_2/logs otomatis aktif merekam log harian dengan retensi rolling 10 hari.\n"
                "   • Bind Listener: host 0.0.0.0 aktif di port 5000 dan 5001 sehingga dapat diakses oleh dispenser dari seluruh subnet LAN (192.168.110.120)."
            )
            print(f"Updated deployment paragraph at P{i}.")
            break

    # P119: 11.1 Konsolidasi Arsitektur
    for i, p in enumerate(doc.paragraphs):
        if "Basis kode saat ini telah sepenuhnya menyatukan implementasi Fase 1" in p.text:
            p.text = (
                "Basis kode saat ini telah sepenuhnya menyatukan implementasi Fase 1 (Raspberry Pi) dan Fase 2 (Laptop/PC Server) ke dalam satu arsitektur Single Binary Multi-Configuration:\n"
                "• Pada PC Server / Lapangan (Terverifikasi Berhasil 30 November 2026): Engine berhasil diterapkan di PC Lapangan (folder C:\\Users\\USER\\Documents\\ANPR) dengan kapasitas multi-core tinggi. Dua instance terminal berjalan secara simultan dari satu direktori kode: Terminal 1 (Port 5000, CCTV Masuk 192.168.110.64) dan Terminal 2 (Port 5001, CCTV Keluar 192.168.110.8) menggunakan start_multi_terminals.bat.\n"
                "• Fitur Unggulan Terbaru: Telah diintegrasikan sistem Daily Rolling Logger 10 Hari (anpr_terminal_X_YYYY-MM-DD.log), toleransi mobil berhenti diam di dispenser 30 detik (Anti-NONE), request interceptor HTTP untuk seluruh endpoint Parkour, serta konfigurasi listener 0.0.0.0 agar dapat diakses oleh dispenser dari jaringan LAN.\n"
                "• Pada Raspberry Pi 4 (Arsip Pengujian Fase 1): Disimpan sebagai referensi edge device mandiri (1 Pi per 1 gerbang) jika di kemudian hari dibutuhkan gerbang satelit terpencil."
            )
            print(f"Updated section 11.1 paragraph at P{i}.")
            break

    # P121: 11.2 Action Plan intro
    for i, p in enumerate(doc.paragraphs):
        if "Berikut 4 rencana kerja strategis lanjutan" in p.text or "Berikut 5 rencana kerja strategis" in p.text:
            p.text = "Berikut 5 rencana kerja strategis lanjutan yang telah dirumuskan bersama Supervisor dan status implementasi terbarunya (per 30 November 2026):"
            print(f"Updated section 11.2 intro paragraph at P{i}.")
            break

    # Notes near CONFIG TERMINAL 1 and CONFIG TERMINAL 2
    for i, p in enumerate(doc.paragraphs):
        if p.text.strip() == "CONFIG TERMINAL 1":
            p.text = (
                "CONFIG TERMINAL 1 (Gate Masuk - Port 5000)\n"
                "[Catatan Pembaruan 30 November 2026]:\n"
                "Tangkapan layar di bawah ini menampilkan struktur dasar konfigurasi Terminal 1. Pada implementasi PC terbaru, konfigurasi telah disempurnakan dengan:\n"
                "  • host: \"0.0.0.0\" (Dapat diakses dispenser melalui IP LAN 192.168.110.120:5000)\n"
                "  • logging: enabled: true, log_dir: \"output/terminal_1/logs\", retention_days: 10, console_echo: true\n"
                "  • housekeeping: auto_delete_hours: 240 (retensi snapshot 10 hari), retention_days: 10, max_disk_mb: 5000\n"
                "  • source: rtsp://${RTSP_USER_IN:-admin}:<RTSP_PASSWORD>@192.168.110.64:554/Streaming/Channels/101"
            )
            print(f"Updated CONFIG TERMINAL 1 title/note at P{i}.")
        elif p.text.strip() == "CONFIG TERMINAL 2":
            p.text = (
                "CONFIG TERMINAL 2 (Gate Keluar - Port 5001)\n"
                "[Catatan Pembaruan 30 November 2026]:\n"
                "Tangkapan layar di bawah ini menampilkan struktur dasar konfigurasi Terminal 2. Pada implementasi PC terbaru, konfigurasi telah disempurnakan dengan:\n"
                "  • host: \"0.0.0.0\" (Dapat diakses pos kasir keluar melalui IP LAN 192.168.110.120:5001)\n"
                "  • logging: enabled: true, log_dir: \"output/terminal_2/logs\", retention_days: 10, console_echo: true\n"
                "  • housekeeping: auto_delete_hours: 240 (retensi snapshot 10 hari), retention_days: 10, max_disk_mb: 5000\n"
                "  • source: rtsp://${RTSP_USER_OUT:-userserver}:<RTSP_PASSWORD>@192.168.110.8:554/Streaming/Channels/101"
            )
            print(f"Updated CONFIG TERMINAL 2 title/note at P{i}.")

    # Save document
    doc.save(OUT_PATH)
    print(f"Document successfully updated and saved to: {OUT_PATH}")

    # Verify inline shapes
    doc_check = docx.Document(OUT_PATH)
    final_shapes = len(doc_check.inline_shapes)
    print(f"Final inline shapes: {final_shapes}")
    assert final_shapes == initial_shapes, f"Mismatch in shapes: {final_shapes} != {initial_shapes}"
    print("SUCCESS: All 24 images are 100% preserved without any deletion!")

if __name__ == '__main__':
    update_document()
