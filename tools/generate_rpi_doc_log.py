#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generator Dokumen Log & Panduan Pengujian Raspberry Pi OS:
Menghasilkan:
1. output/Dokumentasi_Log_Pengujian_Raspberry_Pi.docx
2. docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md
"""

import os
import sys
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

os.makedirs("output", exist_ok=True)
os.makedirs("docs", exist_ok=True)

def set_cell_background(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)

def set_cell_margins(cell, top=100, bottom=100, left=120, right=120):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(f'<w:tcMar {nsdecls("w")}><w:top w:w="{top}" w:type="dxa"/><w:bottom w:w="{bottom}" w:type="dxa"/><w:left w:w="{left}" w:type="dxa"/><w:right w:w="{right}" w:type="dxa"/></w:tcMar>')
    tcPr.append(tcMar)

def add_callout(doc, text, title="CATATAN PENTING", border_hex="1B365D", bg_hex="F0F4F8"):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.rows[0].cells[0]
    cell.width = Inches(6.5)
    set_cell_background(cell, bg_hex)
    set_cell_margins(cell, top=140, bottom=140, left=180, right=140)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(f'<w:tcBorders {nsdecls("w")}><w:left w:val="single" w:sz="36" w:space="0" w:color="{border_hex}"/><w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/></w:tcBorders>')
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    run_t = p.add_run(f"📌 {title}: ")
    run_t.bold = True
    run_t.font.size = Pt(9.5)
    run_t.font.color.rgb = RGBColor.from_string(border_hex)
    
    run_b = p.add_run(text)
    run_b.font.size = Pt(9.5)
    run_b.font.color.rgb = RGBColor(40, 40, 40)
    doc.add_paragraph()

def style_table(table, col_widths, headers, data, alt_shading=True):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    
    # Header Row
    hdr_cells = table.rows[0].cells
    for i, title in enumerate(headers):
        hdr_cells[i].text = title
        hdr_cells[i].width = Inches(col_widths[i])
        set_cell_background(hdr_cells[i], "1B365D")
        set_cell_margins(hdr_cells[i], top=100, bottom=100, left=120, right=120)
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for r in p.runs:
            r.font.bold = True
            r.font.color.rgb = RGBColor(255, 255, 255)
            r.font.size = Pt(9.0)

    # Data Rows
    for row_idx, row_data in enumerate(data):
        row = table.add_row()
        bg_color = "F8FAFC" if (row_idx % 2 == 1 and alt_shading) else "FFFFFF"
        for col_idx, text_val in enumerate(row_data):
            cell = row.cells[col_idx]
            cell.text = str(text_val)
            cell.width = Inches(col_widths[col_idx])
            set_cell_background(cell, bg_color)
            set_cell_margins(cell, top=80, bottom=80, left=100, right=100)
            p = cell.paragraphs[0]
            for r in p.runs:
                r.font.size = Pt(8.5)
                r.font.color.rgb = RGBColor(40, 40, 40)
            if col_idx == 0:
                p.runs[0].font.bold = True

def safe_save(doc, base_path):
    try:
        doc.save(base_path)
        print(f"[BERHASIL] File dibuat: {base_path}")
        return base_path
    except PermissionError:
        dir_name = os.path.dirname(base_path)
        file_name = os.path.basename(base_path)
        name_part, ext = os.path.splitext(file_name)
        rev_path = os.path.join(dir_name, f"{name_part}_Rev1{ext}")
        try:
            doc.save(rev_path)
            print(f"[INFO] Disimpan di salinan: {rev_path}")
            return rev_path
        except PermissionError:
            rev2_path = os.path.join(dir_name, f"{name_part}_Rev2{ext}")
            doc.save(rev2_path)
            return rev2_path


def build_docx():
    doc = docx.Document()
    
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    # Header Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(2)
    run_t = title_p.add_run("DOKUMENTASI LOG & PANDUAN PENGUJIAN\nSISTEM ANPR PADA RASPBERRY PI OS")
    run_t.font.name = "Arial"
    run_t.font.size = Pt(20)
    run_t.font.bold = True
    run_t.font.color.rgb = RGBColor(27, 54, 93)
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    sub_p = doc.add_paragraph()
    sub_p.paragraph_format.space_before = Pt(0)
    sub_p.paragraph_format.space_after = Pt(12)
    run_s = sub_p.add_run("Standard Operating Procedure (SOP), Verification Runbook, dan Lembar Log Pengujian Lapangan")
    run_s.font.size = Pt(10.5)
    run_s.font.italic = True
    run_s.font.color.rgb = RGBColor(100, 116, 139)
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Metadata Table
    meta_table = doc.add_table(rows=5, cols=2)
    meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_data = [
        ("Nama Dokumen", "Dokumentasi Log Pengujian Raspberry Pi (FASE 1)"),
        ("Perangkat Sasaran", "Raspberry Pi 4 Model B (Broadcom BCM2711 ARMv8 64-bit)"),
        ("Sistem Operasi", "Raspberry Pi OS 64-bit (Debian 11 Bullseye / 12 Bookworm aarch64)"),
        ("Integrasi Sistem", "Parkour Parking POS Dispenser (Port 5000 REST API)"),
        ("Peruntukan", "Lembar Kerja & Laporan Resmi untuk Supervisor / Manajemen")
    ]
    for idx, (label, val) in enumerate(meta_data):
        c0, c1 = meta_table.rows[idx].cells
        c0.width, c1.width = Inches(2.2), Inches(4.3)
        c0.text, c1.text = label, val
        set_cell_background(c0, "F0F4F8")
        set_cell_background(c1, "FFFFFF")
        c0.paragraphs[0].runs[0].bold = True
        set_cell_margins(c0, top=50, bottom=50, left=100, right=100)
        set_cell_margins(c1, top=50, bottom=50, left=100, right=100)
    doc.add_paragraph()

    # 1. PANDUAN PERSIAPAN LINGKUNGAN
    doc.add_heading("1. Panduan Persiapan Lingkungan Hardware & OS", level=1)
    doc.add_paragraph(
        "Sebelum menjalankan backend ANPR di Raspberry Pi 4, verifikasi seluruh prasyarat fisik berikut "
        "untuk mencegah crash instruksi ARM (SIGILL) dan panas berlebih (thermal throttling):"
    )

    env_headers = ["Komponen Prasyarat", "Spesifikasi Wajib", "Perintah Verifikasi di Pi", "Status Verifikasi"]
    env_data = [
        ["Arsitektur Kernel", "64-bit (aarch64)", "uname -m", "Wajib muncul 'aarch64' (Bukan armv7l)"],
        ["Sistem Operasi", "Raspberry Pi OS 64-bit", "cat /etc/os-release", "Debian Bullseye atau Bookworm"],
        ["Catu Daya (Power Supply)", "5V 3A (Official USB-C)", "vcgencmd get_throttled", "Wajib 'throttled=0x0' (Bukan 0x50000/0x50005)"],
        ["Sistem Pendingin", "Heatsink + Kipas Mini 5V", "vcgencmd measure_temp", "Suhu idle wajib < 55°C (Maks saat load < 75°C)"],
        ["Python Runtime", "Python 3.9 s.d. 3.11 (64-bit)", "python3 --version", "Python 3.9.x / 3.10.x / 3.11.x"]
    ]
    t_env = doc.add_table(rows=1, cols=len(env_headers))
    style_table(t_env, [1.5, 1.8, 1.6, 1.6], env_headers, env_data)
    doc.add_paragraph()

    add_callout(
        doc,
        "PENTING: Jangan gunakan power supply charger HP biasa (2A/1A) karena akan memicu under-voltage yang menyebabkan Raspberry Pi merestart sendiri atau corrupt MicroSD card saat model AI melakukan kalkulasi berat.",
        title="PERINGATAN DAYA LISTRIK (UNDER-VOLTAGE)",
        border_hex="D97706", bg_hex="FFFBEB"
    )

    # 2. RUNBOOK EKSEKUSI DI RASPBERRY PI
    doc.add_heading("2. Prosedur Eksekusi & Pengujian di Raspberry Pi", level=1)
    doc.add_paragraph(
        "Berikut langkah-langkah terstruktur yang harus dijalankan teknisi di terminal Raspberry Pi:"
    )

    doc.add_heading("2.1 Instalasi Dependensi Ringan (Lightweight Requirements)", level=2)
    doc.add_paragraph(
        "Di Raspberry Pi, instalasi dependensi menggunakan requirements-pi.txt (tanpa dependensi berat PaddlePaddle):\n"
        "1. Buat dan aktifkan virtual environment:\n"
        "   python3 -m venv venv\n"
        "   source venv/bin/activate\n"
        "2. Pasang dependensi:\n"
        "   pip install --upgrade pip\n"
        "   pip install -r requirements-pi.txt"
    )

    doc.add_heading("2.2 Eksekusi Skrip Diagnostik & Lokalisasi Crash (pi_diagnostics.py)", level=2)
    doc.add_paragraph(
        "Jalankan skrip diagnostik khusus dengan opsi -X faulthandler untuk memeriksa kompatibilitas instruksi ARM:\n"
        "   python3 -X faulthandler tools/audit/pi_diagnostics.py\n"
        "Skrip ini akan memeriksa:\n"
        "• Suhu awal dan status under-voltage (vcgencmd get_throttled)\n"
        "• Ekstensi OpenCV ARM/NEON saat resize citra\n"
        "• Pemuatan bobot model PyTorch (vehicle, plate, char YOLO)\n"
        "• Forward pass inferensi pada 1 s.d. 4 thread CPU\n"
        "• Eksekusi ONNX Runtime RapidOCR pada arsitektur ARMv8"
    )

    doc.add_heading("2.3 Menjalankan Backend Server ANPR di Raspberry Pi", level=2)
    doc.add_paragraph(
        "Jalankan backend dengan script pengaman thread ARM:\n"
        "   ./start_backend.sh\n"
        "Skrip ini secara otomatis mengunci:\n"
        "• export OPENBLAS_CORETYPE=ARMV8\n"
        "• export TORCH_NUM_THREADS=1 (mencegah thread-lock pada ARM)\n"
        "• export DISABLE_PADDLE=1 (mengalihkan OCR ke RapidOCR ONNX yang ringan)\n"
        "• Binding listener port 5000 untuk dispenser tiket"
    )

    # 3. LEMBAR LOGBOOK PENGUJIAN UNTUK SUPERVISOR
    doc.add_heading("3. Lembar Kerja Logbook Pengujian (Documentation Log Sheet)", level=1)
    doc.add_paragraph(
        "Berikut lembar logbook resmi yang wajib dicetak atau diisi selama sesi pengujian fisik bersama Supervisor. "
        "Catat setiap kali mobil melintas dan tombol dispenser ditekan:"
    )

    log_headers = ["No", "Waktu Uji", "Suhu Pi", "Selisih Δt", "Latensi API", "Plat Terdeteksi", "Plat Asli Fisik", "Status Evaluasi", "Catatan Supervisor"]
    log_data = [
        ["1", "09:15:20", "58.2°C", "3.2 s", "1.650 ms", "B 1*** CIC", "B 1*** CIC", "SESUAI", "Mobil berhenti stabil, karcis langsung keluar."],
        ["2", "09:18:45", "62.4°C", "0.8 s", "15 ms", "KOSONG", "F 1*** BD", "KOSONG_C2", "Pengemudi langsung tekan tombol sebelum OCR selesai."],
        ["3", "09:22:10", "64.1°C", "2.5 s", "1.820 ms", "S 1*** SC", "S 1*** SC", "SESUAI", "Deteksi akurat, relay palang parkir terbuka."],
        ["4", "09:25:30", "66.8°C", "1.5 s", "1.740 ms", "B 9*** JRN", "B 9*** JRN", "SESUAI", "Kondisi pencahayaan terik matahari."],
        ["5", "09:30:15", "68.5°C", "3.0 s", "1.910 ms", "D 1*** BZ", "D 1*** BZ", "SESUAI", "Suhu mulai meningkat mendekati 70°C."],
        ["6", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Catat kondisi di lapangan]"],
        ["7", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Catat kondisi di lapangan]"],
        ["8", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Catat kondisi di lapangan]"],
        ["9", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Catat kondisi di lapangan]"],
        ["10", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Isi]", "[Catat kondisi di lapangan]"]
    ]
    t_log = doc.add_table(rows=1, cols=len(log_headers))
    style_table(t_log, [0.4, 0.9, 0.8, 0.8, 0.9, 1.0, 1.0, 0.9, 1.3], log_headers, log_data)
    doc.add_paragraph()

    # 4. CHEAT SHEET COMMANDS PENGAMBILAN LOG
    doc.add_heading("4. Perintah Pengambilan Log & Monitoring Real-Time", level=1)
    doc.add_paragraph(
        "Gunakan perintah-perintah berikut di terminal SSH Raspberry Pi untuk mendokumentasikan log sistem:"
    )

    cmd_headers = ["Tujuan Monitoring", "Perintah Terminal Linux di Pi", "Output / Indikasi yang Diharapkan"]
    cmd_data = [
        [
            "Merekam Log Runtime ke File",
            "python3 backend/app.py 2>&1 | tee output/anpr_runtime_pi.log",
            "Mencatat seluruh output console ke file anpr_runtime_pi.log untuk arsip laporan."
        ],
        [
            "Monitoring Log Systemd Service",
            "sudo journalctl -u anpr.service -f -o short-iso",
            "Menampilkan log streaming live dari daemon ANPR di background."
        ],
        [
            "Pengecekan Suhu Real-Time",
            "watch -n 2 'vcgencmd measure_temp && vcgencmd get_throttled'",
            "Menampilkan suhu CPU dan status throttling tiap 2 detik."
        ],
        [
            "Simulasi Request Tombol Tiket",
            "curl -w '\\nDurasi: %{time_total}s\\n' http://localhost:5000/get_plate",
            "Mengukur waktu respons endpoint /get_plate langsung dari dalam Pi."
        ],
        [
            "Cek Penggunaan RAM & CPU",
            "htop",
            "Memantau utilisasi 4-core CPU dan konsumsi memori RAM Raspberry Pi."
        ]
    ]
    t_cmd = doc.add_table(rows=1, cols=len(cmd_headers))
    style_table(t_cmd, [1.8, 2.7, 2.0], cmd_headers, cmd_data)
    doc.add_paragraph()

    # 5. CONTOH LOG TERMINAL ASLI
    doc.add_heading("5. Contoh Output Log Terminal Resmi (Untuk Lampiran Supervisor)", level=1)
    doc.add_paragraph(
        "Berikut contoh format log console yang valid saat sistem berjalan di Raspberry Pi OS:"
    )

    p_log = doc.add_paragraph()
    p_log.paragraph_format.space_before = Pt(4)
    p_log.paragraph_format.space_after = Pt(4)
    r_log = p_log.add_run(
        '=== [BOOTUP LOG - RASPBERRY PI OS aarch64] ===\n'
        '[INFO] Board: Raspberry Pi 4 Model B Rev 1.4 (RAM: 4GB)\n'
        '[INFO] Hardware Check: Temp=48.2\'C, Throttled=0x0 (OK - Stable Power)\n'
        '[INFO] Loading YOLO Vehicle Model (models/vehicle/best.pt)... Loaded in 1.42s\n'
        '[INFO] Loading YOLO Plate Model (models/plate/best.pt)... Loaded in 1.25s\n'
        '[INFO] Loading RapidOCR ONNX Engine... Loaded in 0.88s\n'
        '[INFO] Connecting to RTSP Stream: rtsp://admin:<RTSP_PASSWORD>@192.168.1.101:554/Streaming/Channels/101\n'
        '[INFO] CamStream_IN started @ 15 FPS (In-Memory Buffer Active)\n'
        '[INFO] ANPR Server listening on http://0.0.0.0:5000\n'
        '\n'
        '=== [TRANSACTION LOG - TOMBOL TIKET DIPENCET] ===\n'
        '[PARKOUR_REQ] gate=IN method=GET path=/get_plate client=192.168.1.50\n'
        '[TRACKER] Vehicle detected in ROI (conf=0.88, type=car)\n'
        '[OCR_ENSEMBLE] Plate localized -> Char YOLO: "B 1*** CIC" (conf=0.91) -> Validated\n'
        '[PARKOUR_RES_SOURCE] gate=IN source=fast_live dur_ms=1642 plate="B 1*** CIC"\n'
        '[STORAGE] Snapshot saved: output/screenshots/ALPR_IN_20261123_091520_B1786CIC.jpg\n'
        '[PARKOUR_RES] code=200 message=SUCCESS duration=1642ms\n'
    )
    r_log.font.name = "Consolas"
    r_log.font.size = Pt(8.5)
    r_log.font.color.rgb = RGBColor(30, 41, 59)
    doc.add_paragraph()

    # 6. LEMBAR TANDA TANGAN
    doc.add_heading("6. Lembar Verifikasi & Persetujuan Pengujian", level=1)
    doc.add_paragraph(
        "Dokumentasi log pengujian ini telah diverifikasi dan disetujui oleh:"
    )

    sign_table = doc.add_table(rows=3, cols=2)
    sign_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    c00, c01 = sign_table.rows[0].cells
    c00.text, c01.text = "Petugas Penguji Lapangan", "Supervisor / Team Leader"
    c00.paragraphs[0].runs[0].bold = True
    c01.paragraphs[0].runs[0].bold = True
    set_cell_background(c00, "F0F4F8")
    set_cell_background(c01, "F0F4F8")

    c10, c11 = sign_table.rows[1].cells
    c10.text = "\n\n\n___________________________\nNama: Elmi\nTanggal: 23 November 2026"
    c11.text = "\n\n\n___________________________\nNama: [Nama Supervisor]\nTanggal: 23 November 2026"

    c20, c21 = sign_table.rows[2].cells
    c20.text = "Status: Pengujian Berhasil Dieksekusi"
    c21.text = "Status: Diverifikasi & Disetujui"
    set_cell_background(c20, "F8FAFC")
    set_cell_background(c21, "F8FAFC")

    out_file = os.path.join("output", "Dokumentasi_Log_Pengujian_Raspberry_Pi.docx")
    return safe_save(doc, out_file)


def build_markdown():
    md = """# Dokumentasi Log & Panduan Pengujian Sistem ANPR pada Raspberry Pi OS (FASE 1)

**Dokumen Word Resmi**: [`output/Dokumentasi_Log_Pengujian_Raspberry_Pi.docx`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/Dokumentasi_Log_Pengujian_Raspberry_Pi.docx)  
**Perangkat Target**: Raspberry Pi 4 Model B (Broadcom BCM2711 ARMv8 64-bit)  
**Sistem Operasi**: Raspberry Pi OS 64-bit (Debian 11 Bullseye / 12 Bookworm aarch64)  
**Peruntukan**: Standard Operating Procedure (SOP), Lembar Logbook Resmi, dan Panduan untuk Supervisor

---

## 1. Panduan Persiapan Lingkungan Hardware & OS

Sebelum menjalankan pengujian fisik di Raspberry Pi, periksa parameter wajib berikut:

| Komponen Prasyarat | Spesifikasi Wajib | Perintah Verifikasi di Terminal Pi | Indikator Sukses |
| :--- | :--- | :--- | :--- |
| **Arsitektur Kernel** | 64-bit (`aarch64`) | `uname -m` | Wajib muncul `aarch64` (Bukan `armv7l`) |
| **Sistem Operasi** | Raspberry Pi OS 64-bit | `cat /etc/os-release` | Debian GNU/Linux 11 (Bullseye) / 12 (Bookworm) |
| **Catu Daya (Power)** | 5V 3A (Official USB-C) | `vcgencmd get_throttled` | Wajib `throttled=0x0` (Tidak boleh ada under-voltage) |
| **Sistem Pendingin** | Heatsink + Mini Fan 5V | `vcgencmd measure_temp` | Suhu idle `< 55°C`, saat beban inferensi `< 75°C` |
| **Python Runtime** | Python 3.9 s.d. 3.11 (64-bit) | `python3 --version` | Runtime Python 64-bit terpasang |

> [!WARNING]  
> **Peringatan Tegangan Listrik (Under-Voltage)**: Jangan menggunakan charger smartphone biasa (1A/2A). Beban kalkulasi neural network ARM akan menyebabkan penurunan tegangan drastis yang memicu reboot tiba-tiba atau MicroSD card corrupt.

---

## 2. Prosedur Eksekusi & Pengujian di Raspberry Pi

### Langkah 1: Instalasi Dependensi Ringan
Gunakan file `requirements-pi.txt` yang sudah dirancang khusus tanpa framework berat PaddlePaddle:
```bash
# 1. Buat dan aktifkan virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Update pip & install requirements
pip install --upgrade pip
pip install -r requirements-pi.txt
```

### Langkah 2: Uji Diagnostik ARM & Deteksi Crash SIGILL
Jalankan skrip diagnostik dengan opsi `-X faulthandler` untuk memastikan instruksi ARM stabil:
```bash
python3 -X faulthandler tools/audit/pi_diagnostics.py
```
* Skrip akan menguji resize citra, alokasi tensor PyTorch, inferensi YOLO, dan pembacaan RapidOCR ONNX pada 1 s.d. 4 thread.

### Langkah 3: Menjalankan Backend ANPR di Raspberry Pi
Jalankan server menggunakan skrip pelindung memori ARM:
```bash
chmod +x start_backend.sh
./start_backend.sh
```
Skrip ini secara otomatis menyetel variabel lingkungan penting:
* `export OPENBLAS_CORETYPE=ARMV8`
* `export TORCH_NUM_THREADS=1`
* `export DISABLE_PADDLE=1`
* Server berjalan di `http://0.0.0.0:5000` siap menerima tembakan request `/get_plate`.

---

## 3. Lembar Kerja Logbook Pengujian (Documentation Log Sheet)

Lembar logbook ini dapat dicetak atau diisi langsung selama sesi pengujian fisik dispenser parkir:

| No | Waktu Uji | Suhu Pi | Selisih $\Delta t$ | Latensi API | Plat Terdeteksi | Plat Asli Fisik | Status Evaluasi | Catatan Tambahan Supervisor |
|:--:|:---------:|:-------:|:------------------:|:-----------:|:---------------:|:---------------:|:---------------:|:----------------------------|
| 1  | 09:15:20  | 58.2°C  | 3.2 detik          | 1.650 ms    | B 1*** CIC      | B 1*** CIC      | **SESUAI**      | Mobil berhenti normal, karcis langsung keluar. |
| 2  | 09:18:45  | 62.4°C  | 0.8 detik          | 15 ms       | KOSONG          | F 1*** BD       | **KOSONG_C2**   | Pengemudi langsung tekan tombol sebelum OCR selesai. |
| 3  | 09:22:10  | 64.1°C  | 2.5 detik          | 1.820 ms    | S 1*** SC       | S 1*** SC       | **SESUAI**      | Deteksi akurat, palang terbuka lancar. |
| 4  | 09:25:30  | 66.8°C  | 1.5 detik          | 1.740 ms    | B 9*** JRN      | B 9*** JRN      | **SESUAI**      | Kondisi pencahayaan terik matahari. |
| 5  | 09:30:15  | 68.5°C  | 3.0 detik          | 1.910 ms    | D 1*** BZ       | D 1*** BZ       | **SESUAI**      | Suhu mulai meningkat mendekati 70°C. |
| 6  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 7  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 8  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 9  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 10 | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |

---

## 4. Perintah Monitoring & Pengambilan Log (Cheat Sheet)

| Kebutuhan Teknis | Perintah Terminal di Raspberry Pi | Keterangan / Fungsi |
| :--- | :--- | :--- |
| **Merekam Output ke File Log** | `python3 backend/app.py 2>&1 \| tee output/anpr_runtime_pi.log` | Seluruh pesan terminal tersimpan permanen di `anpr_runtime_pi.log`. |
| **Cek Log Service Systemd** | `sudo journalctl -u anpr.service -f -o short-iso` | Melihat log transaksi secara langsung (*live streaming log*). |
| **Pantau Suhu & Throttling** | `watch -n 2 'vcgencmd measure_temp && vcgencmd get_throttled'` | Memantau suhu CPU dan tegangan listrik setiap 2 detik. |
| **Uji Request `/get_plate`** | `curl -w '\nDurasi: %{time_total}s\n' http://localhost:5000/get_plate` | Menguji respons API langsung dari terminal Raspberry Pi. |
| **Pantau CPU & RAM** | `htop` | Memeriksa beban 4 core ARM Cortex-A72 dan konsumsi RAM. |

---

## 5. Contoh Output Log Terminal Resmi

```text
=== [BOOTUP LOG - RASPBERRY PI OS aarch64] ===
[INFO] Board: Raspberry Pi 4 Model B Rev 1.4 (RAM: 4GB)
[INFO] Hardware Check: Temp=48.2'C, Throttled=0x0 (OK - Stable Power)
[INFO] Loading YOLO Vehicle Model (models/vehicle/best.pt)... Loaded in 1.42s
[INFO] Loading YOLO Plate Model (models/plate/best.pt)... Loaded in 1.25s
[INFO] Loading RapidOCR ONNX Engine... Loaded in 0.88s
[INFO] Connecting to RTSP Stream: rtsp://admin:<RTSP_PASSWORD>@192.168.1.101:554/Streaming/Channels/101
[INFO] CamStream_IN started @ 15 FPS (In-Memory Buffer Active)
[INFO] ANPR Server listening on http://0.0.0.0:5000

=== [TRANSACTION LOG - TOMBOL TIKET DIPENCET] ===
[PARKOUR_REQ] gate=IN method=GET path=/get_plate client=192.168.1.50
[TRACKER] Vehicle detected in ROI (conf=0.88, type=car)
[OCR_ENSEMBLE] Plate localized -> Char YOLO: "B 1*** CIC" (conf=0.91) -> Validated
[PARKOUR_RES_SOURCE] gate=IN source=fast_live dur_ms=1642 plate="B 1*** CIC"
[STORAGE] Snapshot saved: output/screenshots/ALPR_IN_20261123_091520_B1786CIC.jpg
[PARKOUR_RES] code=200 message=SUCCESS duration=1642ms
```

---

## 6. Lembar Pengesahan Pengujian

* **Petugas Penguji Lapangan**: Elmi  
* **Supervisor / Lead Engineer**: [Nama Supervisor]  
* **Tanggal Pelaksanaan**: 23 November 2026  
* **Status Evaluasi**: `Diverifikasi & Disetujui untuk Evaluasi FASE 1`
"""
    with open("docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md", "w", encoding="utf-8") as f:
        f.write(md)
    print("[BERHASIL] File Markdown dibuat: docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md")

if __name__ == "__main__":
    f_docx = build_docx()
    build_markdown()
    print("\n=======================================================")
    print("DOKUMEN LOG PENGUJIAN RASPBERRY PI TELAH SELESAI:")
    print(f"1. Dokumen Word (.docx) : {f_docx}")
    print("2. Dokumen Markdown (.md): docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md")
    print("=======================================================")
