#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generator Dokumen Technical Documentation Lengkap (15 Section Handover Standard)
Strict Pure Monochrome Styling: ONLY Black (#000000) text/borders on White (#FFFFFF) background.
Zero colored headings, zero shaded callout boxes, zero colored table headers.

Output:
  output/final docs/Technical_Documentation_ANPR_Parking_System_Final.docx
"""

import os
import subprocess
from pathlib import Path
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DOCX = PROJECT_ROOT / "output" / "final docs" / "Technical_Documentation_ANPR_Parking_System_Master.docx"
ARCH_IMG = PROJECT_ROOT / "scratch" / "diagram_architecture_bw.png"
FLOW_IMG = PROJECT_ROOT / "scratch" / "diagram_workflow_bw.png"

BLACK = RGBColor(0x00, 0x00, 0x00)


def run_git(args):
    res = subprocess.run(
        ["git"] + args,
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return res.stdout.strip()


def set_cell_margins(cell, top=70, bottom=70, left=100, right=100):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)


def set_bw_table_borders(table, outer_sz="8", inner_sz="4"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:bottom w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:left w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:right w:val="single" w:sz="{outer_sz}" w:space="0" w:color="000000"/>'
        f'<w:insideH w:val="single" w:sz="{inner_sz}" w:space="0" w:color="000000"/>'
        f'<w:insideV w:val="single" w:sz="{inner_sz}" w:space="0" w:color="000000"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def add_bw_table(doc, headers, rows, col_widths=None, font_size=9.0, bold_first_col=True):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_bw_table_borders(tbl)

    # Header row: Pure white background, Bold Black text, thick bottom border
    hdr_cells = tbl.rows[0].cells
    for i, h in enumerate(headers):
        set_cell_margins(hdr_cells[i], top=80, bottom=80, left=100, right=100)
        tcPr = hdr_cells[i]._tc.get_or_add_tcPr()
        tcPr.append(parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            f'</w:tcBorders>'
        ))
        p = hdr_cells[i].paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.name = "Calibri"
        r.font.size = Pt(font_size)
        r.font.color.rgb = BLACK
        if col_widths and i < len(col_widths):
            hdr_cells[i].width = Inches(col_widths[i])

    # Data rows: Pure white background, Black text
    for r_idx, row_vals in enumerate(rows):
        cells = tbl.rows[r_idx + 1].cells
        for c_idx, val in enumerate(row_vals):
            set_cell_margins(cells[c_idx], top=65, bottom=65, left=100, right=100)
            p = cells[c_idx].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.font.name = "Calibri"
            r.font.size = Pt(font_size)
            r.font.color.rgb = BLACK
            if bold_first_col and c_idx == 0:
                r.bold = True
            if col_widths and c_idx < len(col_widths):
                cells[c_idx].width = Inches(col_widths[c_idx])

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)
    return tbl


def add_code_block(doc, code_text):
    """Plain pure black-and-white bordered monospace code block (white background, thin black border)."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_bw_table_borders(tbl, outer_sz="4", inner_sz="4")
    cell = tbl.rows[0].cells[0]
    cell.width = Inches(6.7)
    set_cell_margins(cell, top=80, bottom=80, left=120, right=120)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    r = p.add_run(code_text)
    r.font.name = "Consolas"
    r.font.size = Pt(8.5)
    r.font.color.rgb = BLACK

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    # Thin bottom line under H1 for crisp black-and-white structure
    pPr = p._p.get_or_add_pPr()
    pPr.append(parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:bottom w:val="single" w:sz="6" w:space="2" w:color="000000"/>'
        f'</w:pBdr>'
    ))
    r = p.add_run(text)
    r.bold = True
    r.font.name = "Calibri"
    r.font.size = Pt(13)
    r.font.color.rgb = BLACK
    return p


def add_h2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.name = "Calibri"
    r.font.size = Pt(11)
    r.font.color.rgb = BLACK
    return p


def add_body(doc, text, bold_prefix=None, space_after=4):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = "Calibri"
        rb.font.size = Pt(10)
        rb.font.color.rgb = BLACK
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10)
    r.font.color.rgb = BLACK
    return p


def add_bullet(doc, text, bold_prefix=None):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    rb0 = p.add_run("- ")
    rb0.font.name = "Calibri"
    rb0.font.size = Pt(10)
    rb0.font.color.rgb = BLACK
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = "Calibri"
        rb.font.size = Pt(10)
        rb.font.color.rgb = BLACK
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10)
    r.font.color.rgb = BLACK
    return p


def build_document():
    doc = docx.Document()

    # Standard page setup (tanpa header & footer)
    for sec in doc.sections:
        sec.top_margin = Inches(0.8)
        sec.bottom_margin = Inches(0.8)
        sec.left_margin = Inches(0.85)
        sec.right_margin = Inches(0.85)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.font.color.rgb = BLACK

    # Live git metadata
    remote_url = run_git(["remote", "get-url", "origin"])
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    latest_hash = run_git(["rev-parse", "--short", "HEAD"])
    total_commits = run_git(["rev-list", "--count", "HEAD"])
    total_files = len([f for f in run_git(["ls-files"]).splitlines() if f.strip()])
    raw_commits = run_git(["log", "-n", "20", "--pretty=format:%h\t%ad\t%an\t%s", "--date=short"]).splitlines()
    commits_rows = []
    for ln in raw_commits:
        parts = ln.split("\t", 3)
        if len(parts) == 4:
            commits_rows.append(parts)

    # =========================================================================
    # TITLE & DOCUMENT CONTROL BLOCK (Pure Black & White)
    # =========================================================================
    pt1 = doc.add_paragraph()
    pt1.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pt1.paragraph_format.space_after = Pt(2)
    rt1 = pt1.add_run("TECHNICAL DOCUMENTATION")
    rt1.bold = True
    rt1.font.size = Pt(18)
    rt1.font.color.rgb = BLACK

    pt2 = doc.add_paragraph()
    pt2.paragraph_format.space_after = Pt(6)
    rt2 = pt2.add_run("ANPR Parking System — Single Binary Multi-Terminal (Terintegrasi Parkour POS / ALPR Kit 2.9)")
    rt2.bold = True
    rt2.font.size = Pt(12)
    rt2.font.color.rgb = BLACK

    add_bw_table(
        doc,
        ["Document Property", "Detail"],
        [
            ("Project Name", "ANPR Parking System (PROJECT-ANPR2)"),
            ("GitHub Repository", remote_url),
            ("Production Branch & Commit", f"{branch} (HEAD: {latest_hash} | Total {total_commits} commits | {total_files} tracked files)"),
            ("Target Integration", "Parkour Parking Management System (ALPR Kit 2.9 REST API Standard)"),
            ("Deployment Environment", "PC Lapangan Windows (C:\\Users\\USER\\Documents\\ANPR) — Terminal 1 (:5000) & Terminal 2 (:5001)"),
            ("Document Date & Version", "1 Desember 2026 — Handover Technical Documentation v1.0"),
        ],
        col_widths=[2.2, 4.5],
        font_size=9.0,
    )

    # =========================================================================
    # 1. PROJECT OVERVIEW
    # =========================================================================
    add_h1(doc, "1. Project Overview")
    add_body(doc, "ANPR Parking System (PROJECT-ANPR2) — Single Binary Multi-Terminal.", bold_prefix="Project Name: ")
    add_body(
        doc,
        "Pada sistem parkir konvensional, petugas gerbang harus mencatat nomor plat kendaraan secara manual atau mengandalkan perangkat ALPR komersial berbiaya tinggi di setiap lajur. Selain memperlambat antrean kendaraan di gerbang masuk dan keluar, pencatatan manual rawan kesalahan ketik (human error). Oleh karena itu dikembangkan sistem Automatic Number Plate Recognition (ANPR) mandiri berbasis Computer Vision dan Deep Learning yang terintegrasi langsung dengan Parkour POS.",
        bold_prefix="Background: ",
    )
    add_body(
        doc,
        "ANPR Parking System adalah aplikasi computer vision real-time berbasis Python untuk mendeteksi kendaraan, mengklasifikasikan jenis dan tipe bodi kendaraan, serta mengenali plat nomor Indonesia melalui kamera IP CCTV (RTSP). Sistem berjalan dengan arsitektur Single Binary Multi-Configuration sehingga satu PC lapangan dapat melayani Gate Masuk (Port 5000) dan Gate Keluar (Port 5001) secara simultan.",
        bold_prefix="Project Description: ",
    )
    add_h2(doc, "Project Objectives")
    add_bullet(doc, "Mengotomatisasi pembacaan plat nomor kendaraan secara real-time pada gerbang masuk dan gerbang keluar.")
    add_bullet(doc, "Menyediakan REST API yang 100% kompatibel dengan kontrak ALPR Kit 2.9 milik Parkour POS (/get_plate, /capture_image, /get_image, /delete_image).")
    add_bullet(doc, "Menjamin latensi respons ultra-rendah (< 50 ms jalur fast-live) dan bebas kesalahan NONE saat kendaraan berhenti diam di depan dispenser.")
    add_bullet(doc, "Menyediakan pengelolaan log harian rolling 10 hari dan housekeeping snapshot otomatis agar operasional 24/7 tidak memenuhi harddisk.")

    add_h2(doc, "Project Scope")
    add_bullet(doc, "Deteksi kendaraan (Mobil, Motor, Bus, Pickup, Truck), deteksi lokasi plat nomor, klasifikasi tipe bodi, dan OCR plat nomor Indonesia.")
    add_bullet(doc, "Dukungan multi-terminal independen (Terminal 1 Gate Masuk Port 5000 <-> CCTV 192.168.110.64; Terminal 2 Gate Keluar Port 5001 <-> CCTV 192.168.110.8).")
    add_bullet(doc, "Kompatibilitas terverifikasi dengan IP Camera Hikvision RTSP H.264/H.265 (firmware V5.5.x – V5.7.x, Channel 101/102).")
    add_bullet(doc, "Dashboard monitoring web real-time, pencatatan riwayat parkir, daily rolling logging (10 hari), dan automated housekeeping.")

    # =========================================================================
    # 2. PROJECT DIRECTORY STRUCTURE
    # =========================================================================
    add_h1(doc, "2. Project Directory Structure")
    add_body(
        doc,
        "Susunan direktori di bawah ini mencerminkan struktur aktual repository PROJECT-ANPR2 pada branch main di GitHub:",
    )
    tree_text = (
        "PROJECT-ANPR2/\n"
        "|-- backend/\n"
        "|   |-- app.py                     # Main Flask server, AI pipeline, tracking & ALPR Kit 2.9 API\n"
        "|   |-- config.py                  # OS-agnostic path loader, YAML multi-config & auto .env loader\n"
        "|   |-- daily_logger.py            # Daily rolling logger (stdout/stderr tee, retensi 10 hari)\n"
        "|   |-- requirements.txt           # Daftar dependensi Python inti backend\n"
        "|   +-- rpi/                       # Skrip pendukung Raspberry Pi (arsip pengujian Fase 1)\n"
        "|-- config/\n"
        "|   |-- terminal_1.yaml            # Konfigurasi Terminal 1 (Gate Masuk 1, Port 5000)\n"
        "|   |-- terminal_2.yaml            # Konfigurasi Terminal 2 (Gate Keluar 1, Port 5001)\n"
        "|   |-- terminal_3.yaml            # Konfigurasi Terminal 3 (Gate Masuk 2, Port 5002)\n"
        "|   |-- terminal_4.yaml            # Konfigurasi Terminal 4 (Gate Keluar 2, Port 5003)\n"
        "|   +-- cameras.yaml               # Konfigurasi gabungan multi-gate (Mode Hemat RAM)\n"
        "|-- frontend/\n"
        "|   +-- parkir-anpr-dashboard.html # Web dashboard monitoring live stream & Entry History\n"
        "|-- models/\n"
        "|   |-- vehicle/best.pt            # YOLO deteksi kendaraan Indonesia (18.29 MB)\n"
        "|   |-- plate/best.pt              # YOLO deteksi area plat nomor utama (18.30 MB)\n"
        "|   |-- plate/legacy.pt            # YOLO detektor plat fallback 1-kelas (18.32 MB)\n"
        "|   |-- character/best.pt          # YOLO pengenalan karakter 0-9, A-Z (18.31 MB)\n"
        "|   +-- body_type/best.pt          # Model klasifikasi tipe bodi kendaraan (10.54 MB)\n"
        "|-- output/\n"
        "|   |-- terminal_1/                # Snapshot & logs harian Terminal 1 (output/terminal_1/logs/)\n"
        "|   |-- terminal_2/                # Snapshot & logs harian Terminal 2 (output/terminal_2/logs/)\n"
        "|   |-- final docs/                # Dokumen teknis handover & spesifikasi (.docx)\n"
        "|   |-- screenshots/               # Folder snapshot mode legacy\n"
        "|   |-- results/                   # Output sementara & debug crops\n"
        "|   +-- logs/                      # Folder log umum\n"
        "|-- docs/                          # Dokumentasi Markdown & OpenAPI (API, Architecture, Contract)\n"
        "|-- tests/                         # Unit tests (daily logger, multi-config, kontrak Parkour)\n"
        "|-- tools/                         # Skrip audit C1-C8, evaluasi OCR, monitor & generator docs\n"
        "|-- scripts/                       # Skrip benchmark FPS & perbandingan engine OCR\n"
        "|-- .env.example                   # Template variabel lingkungan & kredensial RTSP (aman untuk Git)\n"
        "|-- .gitignore                     # Pengecualian file sensitif (.env) & data runtime\n"
        "|-- README.md                      # Panduan utama instalasi & operasional repository\n"
        "|-- install_dependencies.bat       # Skrip instalasi library otomatis PC Windows\n"
        "|-- start_multi_terminals.bat      # Launcher 2 terminal (Port 5000 & 5001, log terpisah)\n"
        "|-- start_multi_gates_hemat_ram.bat# Launcher 1 proses shared-model (hemat ~50% RAM untuk PC 8 GB)\n"
        "|-- start_4_terminals.bat          # Launcher 4 terminal (Port 5000, 5001, 5002, 5003)\n"
        "|-- start_terminal.bat             # Launcher satu terminal spesifik (Windows)\n"
        "|-- start_multi_terminals.sh       # Launcher multi-terminal (Linux)\n"
        "+-- restart_anpr.bat / .sh         # Skrip restart layanan ANPR"
    )
    add_code_block(doc, tree_text)

    add_h2(doc, "Penjelasan Peran Setiap Folder dan File Utama")
    add_bw_table(
        doc,
        ["Folder / File", "Peran dan Fungsi"],
        [
            ("PROJECT-ANPR2/", "Root directory utama repository."),
            ("backend/app.py", "Entry point utama aplikasi: server HTTP Flask/Werkzeug, penarik stream RTSP, pipeline deteksi YOLO + OCR, multi-object tracking, endpoint ALPR Kit 2.9, & housekeeping worker."),
            ("backend/config.py", "Mengelola seluruh path secara OS-agnostic, memuat file .env lokal secara otomatis, melakukan substitusi ${VAR:-default} pada YAML, serta mem-parsing config single-terminal maupun multi-gate."),
            ("backend/daily_logger.py", "Mencatat seluruh log terminal dan request HTTP ke file harian (anpr_terminal_X_YYYY-MM-DD.log) dengan rotasi tengah malam dan penghapusan otomatis di atas 10 hari."),
            ("config/terminal_1.yaml", "Konfigurasi mandiri Terminal 1 (Gate Masuk): Port 5000, bind host 0.0.0.0, CCTV 192.168.110.64:554, log retention 10 hari, dan housekeeping 240 jam."),
            ("config/terminal_2.yaml", "Konfigurasi mandiri Terminal 2 (Gate Keluar): Port 5001, bind host 0.0.0.0, CCTV 192.168.110.8:554, log retention 10 hari, dan housekeeping 240 jam."),
            ("config/cameras.yaml", "Konfigurasi gabungan multi-gate untuk mode legacy/dashboard terpusat."),
            ("frontend/parkir-anpr-dashboard.html", "Antarmuka web monitoring real-time: video stream teranotasi, pengaturan ROI, tabel riwayat masuk, dan tombol ekspor CSV."),
            ("models/", "Menyimpan 5 file bobot model AI aktif (.pt) yang dimuat oleh backend saat startup."),
            ("output/terminal_1/ & terminal_2/", "Direktori penyimpanan foto bukti kendaraan (.jpg), folder debug_crops/, dan folder logs/ masing-masing gerbang."),
            ("docs/", "Dokumentasi teknis mendalam: API.md, ARCHITECTURE.md, CONFIG.md, CONTRACT.md, ENDPOINT_MAPPING.md, TECHNICAL_SPECIFICATIONS.md, dan openapi.yaml."),
            ("tests/", "Kumpulan unit test otomatis: test_daily_logger.py, test_single_binary_multi_config.py, test_parkour_contract.py, test_anpr_invariants.py, test_multicam.py."),
            ("tools/ & scripts/", "Utilitas audit kontrak C1-C8 (tools/audit/), evaluasi akurasi OCR (tools/eval/), live Parkour monitor, dan skrip benchmark."),
            (".env.example & .env", ".env.example adalah template aman yang disimpan di GitHub; .env adalah file lokal (diabaikan Git) tempat menyimpan password asli CCTV."),
            ("start_multi_terminals.bat", "Launcher produksi Windows yang otomatis mendeteksi Python (termasuk path berspasi di C:\\Program Files) dan menjalankan Terminal 1 & 2 secara paralel."),
        ],
        col_widths=[2.3, 4.4],
        font_size=8.5,
    )

    # =========================================================================
    # 3. TECHNOLOGY STACK
    # =========================================================================
    add_h1(doc, "3. Technology Stack")
    add_body(doc, "Teknologi inti yang digunakan untuk membangun, menjalankan, dan menguji sistem ANPR Parking:")
    add_bw_table(
        doc,
        ["Category", "Technology", "Version / Detail", "Function"],
        [
            ("Programming Language", "Python", "3.9 / 3.10 (64-bit)", "Bahasa pemrograman utama backend, pipeline AI, & skrip evaluasi."),
            ("Object Detection", "Ultralytics YOLO", "YOLOv8 / Custom .pt", "Deteksi kendaraan Indonesia, lokalisasi kotak plat nomor, & fallback plat."),
            ("OCR Engine", "PaddleOCR + YOLO Char", "PaddleOCR v3 (PP-OCRv6) + best.pt", "Pengenalan karakter alfanumerik plat nomor Indonesia (ensemble)."),
            ("Image & Video Processing", "OpenCV (cv2)", "opencv-python / FFmpeg RTSP", "Penarikan frame RTSP CCTV real-time, cropping ROI, anotasi bounding box, & encode JPEG."),
            ("Deep Learning Runtime", "PyTorch", "CPU Multi-Thread / CUDA Opsional", "Eksekusi inferensi model neural network YOLO."),
            ("Backend Web & API", "Flask + Werkzeug", "Threaded WSGI Server", "Menyediakan REST API ALPR Kit 2.9, MJPEG live stream, & penyajian Dashboard UI."),
            ("Configuration", "PyYAML + .env Loader", "YAML 1.2 + Env Expansion", "Manajemen multi-konfigurasi gerbang tanpa hardcode kredensial."),
            ("Frontend Monitoring", "HTML5 / CSS3 / Vanilla JS", "Single-file Dashboard", "Tampilan live monitoring CCTV, konfigurasi ROI, dan tabel Entry History."),
            ("Camera Hardware", "IP CCTV Hikvision", "RTSP Port 554 (1080p @ 25 FPS)", "Sumber input video real-time pada lajur Gate Masuk dan Gate Keluar."),
            ("Version Control", "Git & GitHub", "Branch main (183 commits)", "Manajemen kode sumber, bobot model aktif, & dokumentasi proyek."),
        ],
        col_widths=[1.4, 1.45, 1.45, 2.4],
        font_size=8.5,
    )

    # =========================================================================
    # 4. SYSTEM ARCHITECTURE
    # =========================================================================
    add_h1(doc, "4. System Architecture")
    add_body(
        doc,
        "Sistem menerapkan arsitektur Single Binary Multi-Terminal. Satu folder aplikasi pada PC lapangan menjalankan dua proses Python independen (Terminal 1 pada Port 5000 dan Terminal 2 pada Port 5001) yang masing-masing terhubung langsung ke kamera CCTV gerbang terkait. Parkour POS tidak pernah menghubungi kamera CCTV secara langsung; seluruh permintaan pembacaan plat dan pengambilan foto dilayani melalui Engine ANPR.",
    )

    if ARCH_IMG.is_file():
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(4)
        p_img.paragraph_format.space_after = Pt(2)
        p_img.add_run().add_picture(str(ARCH_IMG), width=Inches(6.5))
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_after = Pt(6)
        rc = p_cap.add_run("Gambar 4.1: Diagram Arsitektur Sistem ANPR Single Binary Multi-Terminal.")
        rc.italic = True
        rc.font.size = Pt(8.5)
        rc.font.color.rgb = BLACK

    add_h2(doc, "Alur Hubungan Antar-Komponen")
    add_bullet(doc, "IP CCTV Gate Masuk (192.168.110.64) dan Gate Keluar (192.168.110.8) mengalirkan video live via protokol RTSP TCP port 554.")
    add_bullet(doc, "OpenCV CameraStreamManager pada masing-masing instance terminal menarik frame terbaru secara kontinu (cap.grab() frame skip 25->12.5 FPS + Lazy On-Demand JPEG untuk menghemat CPU tanpa delay).")
    add_bullet(doc, "StreamInferenceWorker menjalankan inferensi AI (YOLO Vehicle -> Multi-Object Tracking -> YOLO Plate -> PaddleOCR/CharOCR -> Body Classifier) dengan Adaptive Idle CPU Saver dan menyimpan kandidat plat terkonfirmasi di memori RAM.")
    add_bullet(doc, "Server Flask/Werkzeug (bind host 0.0.0.0) mendengarkan permintaan HTTP REST API standar ALPR Kit 2.9 dari Parkour POS Dispenser (:5000) dan Kasir Keluar (:5001).")
    add_bullet(doc, "DailyLogManager menulis seluruh aktivitas dan log request HTTP lengkap dengan stempel waktu [YYYY-MM-DD HH:MM:SS] ke berkas log harian (rolling 10 hari), sementara Background Housekeeping membersihkan snapshot lama (> 240 jam).")
    add_bullet(doc, "Web Dashboard UI menyajikan live stream teranotasi dan riwayat kendaraan untuk pemantauan operator.")

    add_h2(doc, "4.1 Evolusi & Perbandingan Arsitektur: FASE 1 (Raspberry Pi) vs FASE 2 (Single Binary Multi-Terminal)")
    add_body(
        doc,
        "Arsitektur saat ini merupakan konsolidasi dari pengujian FASE 1 (Edge Raspberry Pi 4) menuju FASE 2 (PC Terpusat Single Binary Multi-Configuration). Perbandingan resmi keduanya dirangkum pada tabel berikut:",
    )
    add_bw_table(
        doc,
        ["Aspek Arsitektur", "FASE 1 — Raspberry Pi 4 (Legacy Edge)", "FASE 2 — PC Single Binary Multi-Terminal (Produksi)"],
        [
            ("Topologi Perangkat", "1 unit Raspberry Pi 4 per 1 kamera / 1 gerbang (terpasang di dalam tiap box dispenser).", "1 unit PC terpusat melayani 2 s.d. 4 gerbang sekaligus dari satu direktori program."),
            ("Pemetaan Port API", "Setiap Pi membuka Port 5000 masing-masing pada IP perangkat berbeda.", "Satu IP PC (192.168.110.120) melayani Port 5000 (T1), 5001 (T2), 5002 (T3), 5003 (T4)."),
            ("Performa & Thermal", "CPU ARM 4-core terbatas, thermal throttling hingga 80 C, cold-scan lambat (1.5-3.0 detik).", "CPU x86_64 multi-core (atau GPU), stabil 24/7, respons /get_plate fast-live < 50 ms."),
            ("Skalabilitas Lajur", "Menambah gerbang berarti membeli & memelihara unit Pi + SD Card baru per lajur.", "Menambah gerbang cukup duplikat file config/terminal_X.yaml tanpa ubah kode Python."),
            ("Isolasi & Pemeliharaan", "Update kode harus disinkronkan satu per satu ke setiap Pi di lapangan.", "Single Binary: update 1 folder kode di PC otomatis berlaku untuk seluruh terminal."),
            ("Koneksi Parkour ke CCTV", "0% kontak langsung ke CCTV; Parkour hanya memanggil endpoint ALPR di Pi.", "0% kontak langsung ke CCTV (Capture Offloading); Parkour hanya memanggil API PC ANPR."),
        ],
        col_widths=[1.45, 2.55, 2.7],
        font_size=8.2,
    )

    add_h2(doc, "4.2 Tabel Pemetaan Jaringan & Endpoint Multi-Terminal (1–4 Gerbang)")
    add_bw_table(
        doc,
        ["Terminal / Lajur", "Port API", "Config Target", "IP Kamera CCTV (RTSP :554)", "Folder Output & Log Harian"],
        [
            ("Terminal 1 (Gate Masuk 1)", "5000", "config/terminal_1.yaml", "192.168.110.64 (Ch 101)", "output/terminal_1/ & .../logs/"),
            ("Terminal 2 (Gate Keluar 1)", "5001", "config/terminal_2.yaml", "192.168.110.8 (Ch 101)", "output/terminal_2/ & .../logs/"),
            ("Terminal 3 (Gate Masuk 2)", "5002", "config/terminal_3.yaml", "192.168.110.65 (opsional .env)", "output/terminal_3/ & .../logs/"),
            ("Terminal 4 (Gate Keluar 2)", "5003", "config/terminal_4.yaml", "192.168.110.9 (opsional .env)", "output/terminal_4/ & .../logs/"),
        ],
        col_widths=[1.45, 0.65, 1.4, 1.65, 1.55],
        font_size=8.1,
    )

    # =========================================================================
    # 5. SYSTEM WORKFLOW
    # =========================================================================
    add_h1(doc, "5. System Workflow")
    add_body(
        doc,
        "Bagian ini menjelaskan urutan eksekusi sistem dari saat kendaraan memasuki jangkauan kamera hingga transaksi parkir selesai dan foto dibersihkan.",
    )

    if FLOW_IMG.is_file():
        p_img2 = doc.add_paragraph()
        p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img2.paragraph_format.space_before = Pt(4)
        p_img2.paragraph_format.space_after = Pt(2)
        p_img2.add_run().add_picture(str(FLOW_IMG), width=Inches(6.5))
        p_cap2 = doc.add_paragraph()
        p_cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap2.paragraph_format.space_after = Pt(6)
        rc2 = p_cap2.add_run("Gambar 5.1: Diagram Alur Kerja (System Workflow) Deteksi Kendaraan hingga Housekeeping.")
        rc2.italic = True
        rc2.font.size = Pt(8.5)
        rc2.font.color.rgb = BLACK

    add_bw_table(
        doc,
        ["Tahap", "Nama Proses", "Detail Eksekusi Aktual di Sistem"],
        [
            ("1", "CCTV / RTSP Input", "Kamera 1080p @ 25 FPS ditarik via OpenCV RTSP TCP. Thread grabber hanya menyimpan frame paling segar untuk mencegah buffer delay."),
            ("2", "ROI Filtering", "Frame dipotong sesuai koordinat Region of Interest (default [0.10, 0.15, 0.90, 0.95]) agar inferensi fokus pada lajur gerbang."),
            ("3", "Vehicle Detection & Tracking", "YOLO Vehicle (best.pt) mendeteksi kendaraan (conf >= 0.48) dan VehicleConfirmationManager memberikan Track ID unik per kendaraan."),
            ("4", "License Plate Localization", "YOLO Plate (best.pt, fallback legacy.pt) melokalisasi kotak plat nomor di dalam bounding box kendaraan lalu melakukan crop."),
            ("5", "OCR & Plate Validation", "PaddleOCR (dan ensemble YOLO Character) membaca teks plat, lalu divalidasi terhadap pola plat nomor Indonesia (kode wilayah + angka + huruf)."),
            ("6", "Confirmation & 30s Buffer", "Kendaraan terkonfirmasi (CONFIRMED) dipertahankan di memori hingga 30 detik bila berhenti diam di dispenser. Saat mobil melaju, status berubah EXITING sehingga tidak tertukar dengan mobil berikutnya."),
            ("7", "Parkour API Response", "Saat pengemudi menekan tombol dispenser, Parkour memanggil GET /get_plate. Sistem membalas dalam < 50 ms (fast-live) atau melakukan Instant Fresh Frame Fallback bila memori kosong."),
            ("8", "Image Archive & Housekeeping", "Parkour mengunduh foto via GET /get_image lalu memanggil POST /delete_image. Housekeeping otomatis (240 jam) dan Rolling Log (10 hari) menjaga kapasitas disk."),
        ],
        col_widths=[0.5, 1.75, 4.45],
        font_size=8.5,
    )

    # =========================================================================
    # 6. SYSTEM REQUIREMENTS & HARDWARE TERMS (CAPACITY SIZING)
    # =========================================================================
    add_h1(doc, "6. System Requirements & Hardware Terms")
    add_body(
        doc,
        "Spesifikasi minimum dan rekomendasi perangkat keras/lunak untuk menjalankan ANPR Parking System di PC operasional, dilengkapi matriks kapasitas per jumlah kamera (Capacity Sizing) dan syarat ketentuan resmi (Hardware Terms).",
    )
    add_bw_table(
        doc,
        ["Component", "Minimum Requirement (1–2 Kamera)", "Recommended (Production 24/7)"],
        [
            ("Operating System", "Windows 10/11 (64-bit) atau Ubuntu 22.04 LTS", "Windows 10/11 Pro atau Ubuntu Server 22.04 LTS"),
            ("Python Version", "Python 3.9 atau 3.10 (64-bit)", "Python 3.10.11 (64-bit, Add to PATH aktif)"),
            ("Processor (CPU)", "Intel Core i5 Gen 10 / 4–6 Core @ 3.5+ GHz", "Intel Core i5-11400 / i7 Gen 12+ (6–12 Core)"),
            ("Memory (RAM)", "8 GB DDR4 (hanya 1 kamera, atau 2 kamera mode Shared-Model)", "16 GB DDR4/DDR5 Dual-Channel (wajib untuk >= 2 kamera 24/7)"),
            ("GPU", "Tidak wajib untuk 1–2 kamera (CPU mode)", "Wajib NVIDIA CUDA GPU (min. 6–8 GB VRAM, RTX 3050/3060) untuk >= 4 kamera"),
            ("Storage", "SSD 128 GB (ruang kosong min. 20 GB)", "NVMe/SATA SSD 256–512 GB (dengan housekeeping 5 GB/gate)"),
            ("Camera", "IP CCTV mendukung RTSP H.264 (1080p)", "Hikvision Bullet Outdoor 2 MP, 25 FPS, WDR 120dB, Smart IR"),
            ("Network", "Ethernet LAN 100 Mbps (subnet sama dengan CCTV & Parkour)", "Gigabit Ethernet Switch (10/100/1000 Mbps) + PoE+"),
        ],
        col_widths=[1.4, 2.55, 2.75],
        font_size=8.5,
    )

    add_h2(doc, "6.1 Pengukuran Beban Aktual di PC Lapangan (Bukti Task Manager)")
    add_body(
        doc,
        "Berdasarkan pengujian langsung pada PC lapangan (RAM 8 GB, CPU-only, 2 kamera aktif mendeteksi plat B 1786 CIC secara bersamaan dengan akurasi 99.5%–99.6%), diperoleh angka konsumsi resource riil sebagai berikut:",
    )
    add_bw_table(
        doc,
        ["Proses / Komponen", "CPU (%)", "Memory (RAM)", "Disk I/O", "Network (RTSP)"],
        [
            ("Python #1 — Terminal 1 (Port 5000, CCTV .64)", "56.5%", "1,042.9 MB (~1.04 GB)", "0 MB/s", "1.4 Mbps"),
            ("Python #2 — Terminal 2 (Port 5001, CCTV .8)", "30.8%", "1,022.6 MB (~1.02 GB)", "0.1 MB/s", "3.3 Mbps"),
            ("Subtotal ANPR (2 Kamera, Mode 2 Proses)", "87.3%", "2,065.5 MB (~2.07 GB)", "~0.1 MB/s", "4.7 Mbps"),
            ("Total Seluruh PC (+ Windows & Background)", "90% (puncak)", "80% (dari 8 GB RAM)", "0%", "1%"),
        ],
        col_widths=[2.35, 0.95, 1.5, 0.85, 1.05],
        font_size=8.2,
    )
    add_bullet(doc, "Rasio Beban per 1 Kamera Aktif (Mode Proses Terpisah): ± 1.04 GB RAM, ~31%–56% CPU (rata-rata ~44% pada CPU 6-core), ~1.4–3.3 Mbps LAN, dan ~0 MB/s Disk.")
    add_bullet(doc, "Penghematan RAM (Mode 1-Proses Shared-Model via start_multi_gates_hemat_ram.bat): memuat 5 model AI 1 kali di RAM, menekan pemakaian RAM ANPR 2 kamera dari ~2.07 GB menjadi ~1.1 GB.")
    add_bullet(doc, "Penghematan CPU (Optimasi 1 Des 2026): Adaptive Idle CPU Saver, Lazy On-Demand JPEG (menghentikan encode JPEG 50x/detik saat Dashboard tidak dibuka), RTSP frame skip 25->12.5 FPS via cap.grab(), & pembagian 2 thread PyTorch per terminal — menurunkan beban CPU idle drastis tanpa mengubah akurasi baca plat.")

    add_h2(doc, "6.2 Hardware Capacity Sizing Matrix (1, 2, dan 4 Kamera)")
    add_bw_table(
        doc,
        ["Jumlah Kamera", "Estimasi Beban Sistem (+ Windows ~4.3 GB)", "Spesifikasi Minimum Wajib (Hardware Terms)", "Rekomendasi Produksi 24/7"],
        [
            ("1 Kamera", "RAM: ~5.3 GB\nCPU: ~35–50% aktif", "CPU 4 Core (i3/i5 Gen 10+), RAM 8 GB, SSD 128 GB (CPU-only OK).", "CPU i5 Gen 11+, RAM 8–16 GB, SSD 256 GB."),
            ("2 Kamera\n(Port 5000–5001)", "RAM: ~6.4 GB (80% dari 8 GB)\nCPU: ~70–90% puncak", "CPU 6 Core / 12 Thread (i5-11400+), RAM 16 GB (RAM 8 GB hanya untuk uji / wajib mode Hemat RAM + optimasi CPU).", "CPU i5/i7 Gen 12+ (8+ Core), RAM 16 GB Dual-Channel, SSD 256–512 GB."),
            ("4 Kamera\n(Port 5000–5003)", "RAM: ~8.5+ GB\nCPU: >150% bila CPU-only", "CPU i7 Gen 12+ (10–16 Core), RAM 16–32 GB, dan WAJIB GPU NVIDIA (min. 6–8 GB VRAM, mis. RTX 3050/3060).", "CPU i7 Gen 12+/13+, RAM 32 GB, NVIDIA RTX 3060 (12 GB VRAM), NVMe 512 GB."),
            ("> 4 Kamera\n(6–8 Lajur)", "Beban multi-stream tinggi", "Pecah menjadi beberapa PC (1 PC per 2–4 kamera) atau Server GPU Dedicated.", "Arsitektur terdistribusi agar kegagalan 1 PC tidak mematikan seluruh gerbang."),
        ],
        col_widths=[1.05, 1.6, 2.2, 1.85],
        font_size=8.1,
    )

    add_h2(doc, "6.3 Ketentuan Resmi Hardware & Firmware CCTV (Hardware Terms & Scope)")
    add_body(
        doc,
        "Spesifikasi hardware pada Tabel 6.2 merupakan syarat wajib operasional (mandatory hardware terms) berdasarkan pengukuran nyata beban RAM (~1.04 GB/kamera) dan CPU (~44%/kamera) pada PC lapangan. Pengoperasian jumlah kamera melebihi kapasitas hardware yang ditetapkan — misalnya menjalankan 4 kamera pada PC RAM 8 GB tanpa GPU — berada di luar garansi kestabilan FPS, latensi respons Parkour, dan akurasi pembacaan plat nomor. Penambahan lajur kamera (config/terminal_3.yaml & terminal_4.yaml) wajib disertai penyesuaian RAM, CPU, atau GPU sesuai matriks di atas.",
        bold_prefix="Hardware Terms: ",
    )
    add_body(
        doc,
        "Kompatibilitas resmi terverifikasi pada IP Camera Hikvision firmware V5.5.x s.d. V5.7.x (RTSP H.264/H.265 Channel 101/102). Perubahan firmware di luar lingkup tersebut yang mengubah protokol streaming memerlukan penyesuaian (adjustment) pada backend ANPR.",
        bold_prefix="Firmware Scope: ",
    )

    # =========================================================================
    # 7. INSTALLATION & SETUP GUIDE
    # =========================================================================
    add_h1(doc, "7. Installation & Setup Guide")
    add_body(doc, "Langkah instalasi lengkap dari awal pada komputer baru (Windows / Linux):")

    add_h2(doc, "Langkah 1: Clone Repository dari GitHub")
    add_code_block(
        doc,
        "git clone https://github.com/Jzelnn/PROJECT-ANPR2.git\n"
        "cd PROJECT-ANPR2"
    )

    add_h2(doc, "Langkah 2: Siapkan Virtual Environment & Pasang Dependensi")
    add_body(doc, "Opsi Otomatis (Windows): Klik dua kali file install_dependencies.bat pada folder root proyek.")
    add_body(doc, "Opsi Manual (Windows PowerShell / CMD):")
    add_code_block(
        doc,
        "python -m venv .venv\n"
        ".venv\\Scripts\\activate\n"
        "pip install --upgrade pip\n"
        "pip install -r requirements_pc_baru.txt"
    )

    add_h2(doc, "Langkah 3: Konfigurasi Kredensial CCTV (.env)")
    add_body(
        doc,
        "Salin file .env.example menjadi .env di folder root proyek, lalu isi username dan password kamera CCTV. File .env otomatis diabaikan oleh Git sehingga kredensial tidak pernah ter-push ke GitHub.",
    )
    add_code_block(
        doc,
        "copy .env.example .env\n"
        "# Edit file .env dan isi variabel berikut:\n"
        "RTSP_USER_IN=admin\n"
        "RTSP_PASS_IN=<PASSWORD_KAMERA_MASUK>\n"
        "RTSP_USER_OUT=userserver\n"
        "RTSP_PASS_OUT=<PASSWORD_KAMERA_KELUAR>"
    )

    add_h2(doc, "Langkah 4: Verifikasi Keberadaan 5 Model AI")
    add_body(
        doc,
        "Seluruh 5 bobot model aktif sudah tersedia langsung di repository setelah git clone: models/vehicle/best.pt, models/plate/best.pt, models/plate/legacy.pt, models/character/best.pt, dan models/body_type/best.pt.",
    )

    add_h2(doc, "Langkah 5: Menjalankan Aplikasi")
    add_code_block(
        doc,
        "# Menjalankan Terminal 1 (:5000) dan Terminal 2 (:5001) bersamaan (Windows):\n"
        "start_multi_terminals.bat\n\n"
        "# Atau menjalankan satu terminal secara manual:\n"
        "python backend\\app.py --config config\\terminal_1.yaml\n"
        "python backend\\app.py --config config\\terminal_2.yaml"
    )

    # =========================================================================
    # 8. CONFIGURATION GUIDE
    # =========================================================================
    add_h1(doc, "8. Configuration Guide")
    add_body(
        doc,
        "Seluruh perilaku gerbang diatur melalui file YAML (config/terminal_1.yaml dan config/terminal_2.yaml) serta variabel lingkungan (.env) tanpa perlu mengubah source code Python. Kredensial asli tidak boleh ditulis langsung ke file YAML yang di-commit ke Git.",
    )

    add_h2(doc, "8.1 Parameter Konfigurasi YAML (terminal_1.yaml / terminal_2.yaml)")
    add_bw_table(
        doc,
        ["Parameter", "Default Value", "Fungsi & Dampak Perubahan"],
        [
            ("terminal_id", "TERMINAL_1 / TERMINAL_2", "Identitas unik gerbang pada log dan penamaan file foto/log."),
            ("port", "5000 (IN) / 5001 (OUT)", "Port HTTP listener REST API. Harus selaras dengan target URL pada dispenser/kasir Parkour."),
            ("host", "0.0.0.0", "Bind interface jaringan. 0.0.0.0 membuka akses seluruh LAN; 127.0.0.1 membatasi lokal saja."),
            ("capture_dir", "output/terminal_1", "Folder lokal penyimpanan snapshot kendaraan untuk terminal terkait."),
            ("source", "rtsp://${RTSP_USER_IN}:${RTSP_PASS_IN}@<IP>:554/...", "URL RTSP stream kamera CCTV. Variabel otomatis disuntikkan dari file .env lokal."),
            ("roi", "[0.10, 0.15, 0.90, 0.95]", "Koordinat [ymin, xmin, ymax, xmax] normalisasi 0.0–1.0. Mengubah nilai mempersempit/memperluas area deteksi."),
            ("fps_limit", "25", "Batas frame rate decoding stream RTSP. Menurunkan nilai menghemat CPU."),
            ("auto_reconnect", "true", "Otomatis menyambung ulang RTSP bila koneksi kamera sempat terputus."),
            ("min_confidence", "0.70", "Ambang minimum kepercayaan OCR (70%). Nilai terlalu tinggi dapat menolak plat kotor; terlalu rendah memicu false positive."),
            ("allowed_ips", '["*", "10.20.30.10", "127.0.0.1"]', "Daftar IP client yang diizinkan mengakses REST API."),
            ("logging.log_dir", "output/terminal_1/logs", "Folder output file log harian (anpr_terminal_1_YYYY-MM-DD.log)."),
            ("logging.retention_days", "10", "Batas rolling window log harian (hari 1-10 disimpan, hari ke-11 menghapus hari ke-1)."),
            ("housekeeping.auto_delete_hours", "240", "Batas umur foto snapshot (240 jam = 10 hari) sebelum dihapus otomatis oleh daemon housekeeping."),
            ("housekeeping.max_disk_mb", "5000", "Kuota maksimum folder snapshot (5 GB) per terminal."),
        ],
        col_widths=[1.8, 1.85, 3.05],
        font_size=8.2,
    )

    add_h2(doc, "8.2 Variabel Lingkungan Pendukung (Environment Variables)")
    add_bw_table(
        doc,
        ["Environment Variable", "Default", "Fungsi"],
        [
            ("RTSP_USER_IN / RTSP_PASS_IN", "admin / CHANGE_ME", "Kredensial kamera Gate Masuk (disimpan di .env lokal)."),
            ("RTSP_USER_OUT / RTSP_PASS_OUT", "userserver / CHANGE_ME", "Kredensial kamera Gate Keluar (disimpan di .env lokal)."),
            ("ANPR_BIND_HOST", "0.0.0.0", "Override host listener HTTP server."),
            ("ANPR_AUTH_DISABLED", "1 (di launcher LAN)", "Menonaktifkan token auth pada jaringan LAN parkir tertutup/offline."),
            ("ANPR_IMG_SIZE", "384", "Ukuran input inferensi YOLO kendaraan pada CPU."),
            ("ANPR_PENDING_WAIT_SEC", "0.85", "Batas waktu tunggu maksimal (detik) saat mobil baru masuk dan OCR sedang berjalan."),
            ("ANPR_GET_PLATE_DEADLINE_SEC", "1.5", "Hard deadline internal agar respons selalu di bawah timeout 2 detik Parkour."),
            ("ANPR_LOG_VERBOSE", "0 (Clean Mode)", "0 = Clean Production Log + timestamp otomatis [YYYY-MM-DD HH:MM:SS]; 1 = log debug per-frame."),
            ("ANPR_ADAPTIVE_IDLE", "1 (Aktif)", "1 = hemat CPU saat gerbang kosong (motion-gated + idle poll); 0 = scan nonstop."),
            ("ANPR_IDLE_POLL_SEC / ANPR_HEARTBEAT_SEC", "0.25–0.50 / 60", "Interval cek idle (detik) dan interval cetak baris heartbeat status idle (60 detik)."),
            ("ANPR_STREAM_FRAME_SKIP", "2 (RTSP)", "Decode 1 dari tiap 2 frame RTSP via cap.grab() (25 -> 12.5 FPS, hemat ~50% decode CPU tanpa lag)."),
            ("ANPR_TORCH_THREADS / OPENCV_NUM_THREADS", "2 / 1 (Multi-Terminal)", "Pembagian thread CPU yang adil antar terminal agar tidak saling berebut core CPU."),
        ],
        col_widths=[2.0, 1.4, 3.3],
        font_size=8.3,
    )

    # =========================================================================
    # 9. API DOCUMENTATION & ENDPOINT MAPPING (RASPI VS SINGLE BINARY)
    # =========================================================================
    add_h1(doc, "9. API Documentation & Endpoint Mapping (FASE 1 Raspi vs FASE 2 Single Binary)")
    add_body(
        doc,
        "Bagian ini mendokumentasikan seluruh antarmuka REST API standar ALPR Kit 2.9 yang digunakan oleh Parkour POS, beserta pemetaan lengkap perpindahan endpoint dari FASE 1 (Raspberry Pi) menuju FASE 2 (PC Single Binary Multi-Terminal), alur Delegasi Capture (Capture Offloading), dan matriks kepatuhan kontrak C1–C8.",
    )

    add_h2(doc, "9.1 Daftar Endpoint REST API (ALPR Kit 2.9 & Internal API)")
    add_bw_table(
        doc,
        ["Method", "Endpoint", "Parameters", "Function & Status Codes"],
        [
            ("GET / POST", "/get_plate", "Opsional: ?capture=1, ?stream_url=...", "Membaca plat nomor kendaraan detik ini (envelope ALPR Kit 2.9). Status: 200 OK."),
            ("GET / POST", "/capture_image", "Opsional: JSON body / query stream_url", "Memicu snapshot baru & pembacaan plat paksa (mengisi field cap_file). Status: 200 OK."),
            ("GET / POST", "/get_image", "?image_path=<path> atau JSON {\"image_path\": ...}", "Mengunduh berkas foto bukti kendaraan (image/jpeg). Status: 200 OK, 400/404 bila path tidak valid."),
            ("POST / DELETE", "/delete_image", "JSON {\"image_path\": ...} atau {\"image_paths\": [...]}", "Menghapus berkas foto di disk setelah diarsip Parkour. Status: 200 OK, 400 bila path di luar folder aman."),
            ("GET", "/api/health", "-", "Pemeriksaan status kesehatan server, status stream CCTV, & daftar gate aktif. Status: 200 OK."),
            ("GET", "/api/history", "-", "Mengambil daftar riwayat transaksi kendaraan dalam format JSON. Status: 200 OK."),
            ("GET", "/api/export", "-", "Mengekspor riwayat kendaraan menjadi berkas CSV. Status: 200 OK."),
            ("GET", "/api/live_stream", "Opsional: ?gate=TERMINAL_1", "Menyajikan stream video MJPEG teranotasi untuk dashboard web. Status: 200 OK."),
            ("GET", "/", "-", "Menampilkan halaman antarmuka Dashboard Web monitoring. Status: 200 OK."),
        ],
        col_widths=[0.95, 1.35, 1.75, 2.65],
        font_size=8.2,
    )

    add_h2(doc, "9.2 Mapping Endpoint: FASE 1 (Raspberry Pi) vs FASE 2 (Single Binary Multi-Terminal)")
    add_body(
        doc,
        "Pada FASE 1 (Raspberry Pi), setiap gerbang memakai IP perangkat berbeda dengan port sama (5000). Pada FASE 2 (PC Single Binary Multi-Terminal), seluruh gerbang diarahkan ke 1 IP PC Server (192.168.110.120) dengan port berbeda per terminal:",
    )
    add_bw_table(
        doc,
        ["Endpoint", "Fungsi", "Mapping FASE 1 (Raspberry Pi — IP Beda, Port Sama)", "Mapping FASE 2 (PC Single Binary — 1 IP, Port Beda)"],
        [
            ("/get_plate", "Baca plat nomor saat tombol tiket ditekan",
             "Gate Masuk: http://192.168.110.10:5000/get_plate\nGate Keluar: http://192.168.110.11:5000/get_plate",
             "Terminal 1 (Masuk 1): http://192.168.110.120:5000/get_plate\nTerminal 2 (Keluar 1): http://192.168.110.120:5001/get_plate\nTerminal 3 (Masuk 2): http://192.168.110.120:5002/get_plate\nTerminal 4 (Keluar 2): http://192.168.110.120:5003/get_plate"),
            ("/capture_image", "Memicu snapshot baru & baca plat paksa",
             "http://192.168.110.10:5000/capture_image (Masuk)\nhttp://192.168.110.11:5000/capture_image (Keluar)",
             "http://192.168.110.120:5000/capture_image (T1)\nhttp://192.168.110.120:5001/capture_image (T2)\nhttp://192.168.110.120:5002..5003/capture_image (T3–T4)"),
            ("/get_image", "Unduh berkas foto bukti kendaraan (JPEG)",
             "GET http://192.168.110.10:5000/get_image?image_path=...\nGET http://192.168.110.11:5000/get_image?image_path=...",
             "GET http://192.168.110.120:5000/get_image?image_path=... (T1)\nGET http://192.168.110.120:5001/get_image?image_path=... (T2)\n(Diambil dari output/terminal_X/ masing-masing)"),
            ("/delete_image", "Hapus foto snapshot setelah diarsip Parkour",
             "POST http://192.168.110.10:5000/delete_image\nHapus dari MicroSD card Raspberry Pi terkait.",
             "POST http://192.168.110.120:5000/delete_image (output/terminal_1)\nPOST http://192.168.110.120:5001/delete_image (output/terminal_2)\n(Isolasi C7: hapus disk tanpa mereset track RAM)"),
        ],
        col_widths=[1.0, 1.15, 2.15, 2.4],
        font_size=7.8,
    )

    add_h2(doc, "9.3 Alur Mapping Transaksi & Delegasi Capture (Capture Offloading)")
    add_body(
        doc,
        "Parkour POS tidak perlu mengakses RTSP CCTV maupun melakukan decoding video. Seluruh pekerjaan kamera didelegasikan penuh kepada ANPR Engine sesuai urutan berikut:",
    )
    add_code_block(
        doc,
        "[PARKOUR POS / GATE DISPENSER]\n"
        "       |\n"
        "       | 1. GET/POST http://192.168.110.120:5000/get_plate  (Tombol Tiket Ditekan)\n"
        "       v\n"
        "[ANPR ENGINE TERMINAL 1 — Port 5000]\n"
        "       |--- Menarik stream RTSP Kamera 1 (192.168.110.64:554)\n"
        "       |--- Inferensi AI (YOLO Kendaraan + Plat + PaddleOCR) + 30s Anti-NONE Buffer\n"
        "       |--- Simpan Foto ke output/terminal_1/ALPR_TERMINAL_1_...jpg\n"
        "       |\n"
        "       | 2. Respon JSON ALPR 2.9 (< 50 ms): plates[0].text + image_file\n"
        "       v\n"
        "[PARKOUR POS]\n"
        "       |\n"
        "       | 3. GET http://192.168.110.120:5000/get_image?image_path=...  (Unduh Foto)\n"
        "       v\n"
        "[ANPR ENGINE TERMINAL 1] ---> Kirim Binary JPEG (image/jpeg)\n"
        "       |\n"
        "       | 4. POST http://192.168.110.120:5000/delete_image {\"image_path\": ...}\n"
        "       v\n"
        "[ANPR ENGINE TERMINAL 1] ---> Hapus File Fisik dari output/terminal_1/ (Housekeeping)"
    )

    add_h2(doc, "9.4 Mapping Perilaku Endpoint terhadap Kontrak Operasional Parkour (C1–C8)")
    add_bw_table(
        doc,
        ["Kontrak / Skenario", "Endpoint Terkait", "Perilaku Wajib Sistem ANPR"],
        [
            ("C1 — Area Kosong", "/get_plate", "Membalas JSON kosong (plates: [], _NONE.jpg) secara instan (< 15–45 ms) tanpa cold scan; tiket tetap dapat terbit."),
            ("C2 — Mobil Baru Masuk", "/get_plate", "Menunggu konfirmasi OCR maksimal ANPR_PENDING_WAIT_SEC (0.85 detik); bila belum pasti, balas kosong segera."),
            ("C3 — Tekan Tombol Berulang", "/get_plate", "Selama mobil sama masih di dispenser (track sama, toleransi diam 30s), mengembalikan plat identik dan membuat snapshot baru."),
            ("C4 — Kendaraan Pergi / Freshness", "/get_plate", "Freshness guard adaptif & status EXITING menjamin plat mobil lama tidak pernah bocor ke mobil berikutnya."),
            ("C5 — Client Disconnect", "/get_plate, /get_image", "Tidak terjadi kebocoran memori atau file lock bila koneksi client Parkour terputus di tengah transaksi."),
            ("C6 — File Foto Hilang", "/get_image", "Mengembalikan placeholder atau HTTP 404 (sesuai ANPR_MISSING_IMAGE_MODE) + header X-ANPR-Missing tanpa crash."),
            ("C7 — Isolasi Delete Image", "/delete_image", "Hanya menghapus file foto di disk; TIDAK mereset track kendaraan aktif di memori RAM."),
            ("C8 — Hard Timeout Deadline", "/get_plate", "Dibatasi maksimal 1.5 detik (ANPR_GET_PLATE_DEADLINE_SEC) agar selalu di bawah batas timeout 2.0 detik Parkour."),
        ],
        col_widths=[1.55, 1.15, 4.0],
        font_size=8.0,
    )

    add_h2(doc, "Contoh Response JSON — GET /get_plate (Kendaraan Terdeteksi, HTTP 200 OK)")
    add_code_block(
        doc,
        '{\n'
        '  "data": {\n'
        '    "alpr": [\n'
        '      {\n'
        '        "additional": {},\n'
        '        "alpr": {\n'
        '          "duration": 38,\n'
        '          "frame_id": 771093,\n'
        '          "plates": [\n'
        '            {\n'
        '              "car": { "confidence": 96.40, "warpedBox": [271.0, 186.0, 720.0, 186.0, 720.0, 511.0, 271.0, 511.0] },\n'
        '              "confidences": [96.4, 96.4, 96.4, 96.4, 96.4, 96.4, 96.4, 96.4],\n'
        '              "text": "B1786CIC",\n'
        '              "warpedBox": [541.0, 419.0, 646.0, 419.0, 646.0, 481.0, 541.0, 481.0]\n'
        '            }\n'
        '          ]\n'
        '        },\n'
        '        "alpr_file": "C:\\\\Users\\\\USER\\\\Documents\\\\ANPR\\\\output\\\\terminal_1\\\\ALPR_TERMINAL_1_20261130_142304_B1786CIC.jpg",\n'
        '        "cap_file": "",\n'
        '        "image_file": "C:\\\\Users\\\\USER\\\\Documents\\\\ANPR\\\\output\\\\terminal_1\\\\ALPR_TERMINAL_1_20261130_142304_B1786CIC.jpg",\n'
        '        "level": 255,\n'
        '        "match_plate": "",\n'
        '        "num_cars": 1,\n'
        '        "num_plates": 1,\n'
        '        "timestamp": 1796023384712\n'
        '      }\n'
        '    ],\n'
        '    "timestamp": 1796023384712\n'
        '  },\n'
        '  "response": { "code": 200, "message": "SUCCESS", "version": "ALPR 2.9" }\n'
        '}'
    )

    add_h2(doc, "Error Handling & Keamanan Endpoint")
    add_bullet(doc, "Area Kosong (No Vehicle): Tetap mengembalikan HTTP 200 OK dengan plates: [], num_cars: 0, num_plates: 0, serta nama file snapshot berakhiran _NONE.jpg agar Parkour tidak mengalami crash parsing.")
    add_bullet(doc, "Proteksi Path Traversal: Fungsi _is_safe_capture_path() memvalidasi bahwa parameter image_path pada /get_image dan /delete_image berada ketat di dalam direktori output terminal yang sah; path di luar root akan ditolak (HTTP 400/403).")

    # =========================================================================
    # 10. DATABASE & DATA STORAGE DOCUMENTATION
    # =========================================================================
    add_h1(doc, "10. Database & Data Storage Documentation")
    add_body(
        doc,
        "Sistem ANPR tidak mengoperasikan server database relasional eksternal (MySQL/PostgreSQL) karena pencatatan transaksi parkir utama berada pada database Parkour POS. Sebagai penyimpanan lokal ringan dan cepat (low-overhead edge storage), sistem menggunakan kombinasi In-Memory Buffer, JSON Persistence, Local Filesystem, dan Daily Rolling Log Files.",
    )

    add_bw_table(
        doc,
        ["Storage Component", "Location / Format", "Retention Policy", "Purpose"],
        [
            ("In-Memory Track Store", "RAM (VehicleConfirmationManager & deque maxlen=300)", "Aktif saat runtime (30s stationary buffer)", "Menyimpan track kendaraan live untuk respons /get_plate < 50 ms."),
            ("Entry History JSON", "output/parking_history.json (JSON Array)", "Dibersihkan berkala oleh housekeeping", "Menyimpan riwayat kendaraan terkonfirmasi untuk Dashboard UI & /api/history."),
            ("Vehicle Snapshots", "output/terminal_1/*.jpg & output/terminal_2/*.jpg", "Hapus via /delete_image + auto-clean 240 jam (10 hari) / maks 5 GB", "Menyimpan foto bukti kendaraan beranotasi untuk diunduh Parkour."),
            ("Daily Rolling Logs", "output/terminal_X/logs/anpr_terminal_X_YYYY-MM-DD.log", "Rolling window 10 hari (hari ke-11 hapus hari ke-1)", "Merekam log operasional, koneksi RTSP, hasil OCR, & seluruh panggilan endpoint HTTP."),
        ],
        col_widths=[1.45, 2.05, 1.45, 1.75],
        font_size=8.3,
    )

    add_h2(doc, "Skema Record pada output/parking_history.json")
    add_bw_table(
        doc,
        ["Field Name", "Data Type", "Example Value", "Description"],
        [
            ("id", "Integer", "165922", "ID unik transaksi lokal."),
            ("gate_id", "String", "IN / TERMINAL_1", "Identitas gerbang tempat kendaraan terdeteksi."),
            ("track_id", "Integer", "28", "Nomor ID pelacakan objek kendaraan."),
            ("timestamp", "String (Datetime)", "2026-11-30 12:39:25", "Waktu konfirmasi kendaraan (waktu lokal server)."),
            ("license_plate", "String", "B 1786 CIC", "Nomor plat terformat (dengan spasi)."),
            ("license_plate_compact", "String", "B1786CIC", "Nomor plat ringkas tanpa spasi (dikirim ke Parkour)."),
            ("vehicle_type", "String", "car", "Kategori kendaraan (car, motorcycle, bus, pickup, truck)."),
            ("body_style", "String", "MPV", "Hasil klasifikasi tipe bodi (SUV, MPV, Sedan, Hatchback, dll.)."),
            ("confidence / ocr_confidence", "Float (0.0–1.0)", "0.96", "Skor kepercayaan akhir hasil pembacaan OCR."),
            ("status", "String", "CONFIRMED", "Status siklus hidup track (ACTIVE, CONFIRMED, EXITING, LOST)."),
            ("processing_ms & timing", "Int & Object", "2338 / {vehicle_ms, plate_ms, ocr_ms}", "Rincian durasi inferensi per tahap dalam milidetik."),
            ("snapshot_url", "String", "/captures/20261130_123925_922_B1786CIC.jpg", "URL relatif menuju berkas foto bukti kendaraan."),
            ("consumed", "Boolean", "true", "Penanda apakah data sudah dikonsumsi oleh request gerbang."),
        ],
        col_widths=[1.6, 1.05, 1.8, 2.25],
        font_size=8.2,
    )

    # =========================================================================
    # 11. MODEL DOCUMENTATION
    # =========================================================================
    add_h1(doc, "11. Model Documentation")
    add_body(
        doc,
        "Pipeline kecerdasan buatan ANPR menggunakan lima file bobot YOLO terlatih khusus kendaraan/plat Indonesia ditambah mesin OCR PaddleOCR (PP-OCRv6). Seluruh 5 file bobot aktif sudah tersedia di folder models/ pada repository GitHub.",
    )

    add_bw_table(
        doc,
        ["Model Name", "File Location & Size", "Architecture", "Input & Threshold", "Function"],
        [
            ("Vehicle Detector", "models/vehicle/best.pt (18.29 MB)", "Ultralytics YOLO (5 classes: Bus, Mobil, Motor, Pickup, Truck)", "imgsz=384 (stream), conf>=0.48 (motor>=0.38)", "Mendeteksi bodi kendaraan dalam ROI gerbang."),
            ("License Plate Detector", "models/plate/best.pt (18.30 MB)", "Ultralytics YOLO (multi-class plate + body hint)", "imgsz=320, conf>=0.12–0.15", "Melokalisasi area plat nomor secara presisi pada crop kendaraan."),
            ("Plate Legacy Fallback", "models/plate/legacy.pt (18.32 MB)", "Ultralytics YOLO (1-class plate detector)", "imgsz=320, fallback only", "Fallback saat detektor utama gagal pada plat gelap/kuning/kotor."),
            ("Character OCR Model", "models/character/best.pt (18.31 MB)", "Ultralytics YOLO (36 classes: 0-9, A-Z)", "Crop plat terkalibrasi", "Pengenalan karakter per huruf (ensemble/fallback PaddleOCR & mode ARM)."),
            ("Body Type Classifier", "models/body_type/best.pt (10.54 MB)", "Ultralytics YOLO Classification", "imgsz=192 (async thread)", "Mengklasifikasikan tipe bodi kendaraan (Sedan, SUV, MPV, Hatchback, dll.)."),
            ("Primary OCR Engine", "PaddleOCR PP-OCRv6 (cached in .paddlex)", "PP-OCRv6 Medium Det + Rec (CPU)", "Auto-warmup saat startup", "Mesin pembacaan teks plat nomor utama pada perangkat x86_64."),
        ],
        col_widths=[1.2, 1.45, 1.4, 1.2, 1.45],
        font_size=8.0,
    )

    add_body(
        doc,
        "Proses inferensi berjalan multi-thread dan thread-safe menggunakan inference lock. Hasil mentah OCR melewati tahap post-processing validasi pola plat Indonesia (koreksi karakter ambigu seperti 0/O, 1/I, 8/B berdasarkan posisi huruf-angka-huruf) serta voting temporal antar-frame sebelum dinyatakan CONFIRMED.",
        bold_prefix="Inference & Post-Processing: ",
    )

    # =========================================================================
    # 12. TESTING & EVALUATION
    # =========================================================================
    add_h1(doc, "12. Testing & Evaluation")
    add_body(
        doc,
        "Sistem telah diuji melalui unit testing otomatis (folder tests/), audit 8 kontrak operasional Parkour (C1–C8 di tools/audit/), serta pengujian langsung pada kamera fisik Hikvision di PC lapangan.",
    )

    add_bw_table(
        doc,
        ["Test Scenario / Contract", "Test Method / Suite", "Expected Result", "Actual Result"],
        [
            ("Area Kosong (C1)", "audit_c1_c8_full_suite.py & curl /get_plate", "Balas JSON kosong (plates: []) instan < 100 ms tanpa cold scan.", "PASS — Respons ~15–45 ms, tidak mengembalikan plat lama."),
            ("Mobil Baru Masuk (C2)", "Pending wait test (ANPR_PENDING_WAIT_SEC=0.85s)", "Menunggu konfirmasi OCR maks 0.85s lalu kirim plat atau kosong.", "PASS — Hard deadline < 1.5s terpenuhi (di bawah timeout 2s Parkour)."),
            ("Tekan Tombol Berulang (C3)", "verify_c3_repeated_press_real.py", "Kendaraan sama mengembalikan plat sama & membuat file foto unik tiap tekan.", "PASS — Konsisten mengembalikan plat identik dengan file unik."),
            ("Mobil Diam di Dispenser (Anti-NONE)", "Uji lapangan PC + _find_live_track (30s)", "Mobil diam 5–30 detik di tiang dispenser tetap mengembalikan plat valid.", "PASS — Diperbaiki dari 1.5s menjadi 30s + fresh frame fallback."),
            ("Antrean Mobil Beruntun", "Multi-object tracking lifecycle check", "Saat mobil 1 melaju (EXITING), mobil 2 mendapat platnya sendiri.", "PASS — Track ID terpisah mencegah tertukarnya plat antar mobil."),
            ("Multi-Terminal Paralel", "tests/test_single_binary_multi_config.py", "Port 5000 (IN) & Port 5001 (OUT) aktif bersamaan dari 1 direktori.", "PASS — 2 instance terisolasi, tidak bentrok port maupun folder output."),
            ("Daily Rolling Log 10 Hari", "tests/test_daily_logger.py", "Membuat file log harian & otomatis menghapus file hari ke-1 saat hari ke-11.", "PASS — 2/2 unit test OK (0.038s)."),
            ("Siklus /delete_image", "tools/verify_delete_image_flow.py", "File fisik foto terhapus dari disk tanpa merusak state tracking di RAM.", "PASS — File terhapus bersih, GET ulang mengembalikan missing/404."),
        ],
        col_widths=[1.55, 1.55, 1.85, 1.75],
        font_size=8.0,
    )

    add_h2(doc, "Known Limitations")
    add_bullet(doc, "Kualitas pembacaan OCR sangat dipengaruhi pencahayaan malam (glare lampu utama) dan sudut pemasangan kamera CCTV; disarankan fitur True WDR & shutter cepat pada kamera.")
    add_bullet(doc, "Plat nomor yang rusak parah, tertutup lumpur/stiker, atau terpotong di luar area ROI dapat menurunkan confidence di bawah ambang 0.70.")
    add_bullet(doc, "Kompatibilitas resmi diuji pada firmware Hikvision V5.5.x – V5.7.x; perubahan protokol RTSP pada firmware di luar lingkup memerlukan penyesuaian konfigurasi.")

    # =========================================================================
    # 13. TROUBLESHOOTING
    # =========================================================================
    add_h1(doc, "13. Troubleshooting")
    add_body(
        doc,
        "Daftar permasalahan umum yang pernah ditemukan di lapangan beserta akar penyebab dan langkah penyelesaiannya:",
    )
    add_bw_table(
        doc,
        ["Problem", "Possible Cause", "Solution"],
        [
            ("curl http://192.168.110.120:5000 gagal (Failed to connect), tapi 127.0.0.1 bisa",
             "Server Flask ter-bind hanya ke localhost (127.0.0.1) atau terblokir Windows Firewall.",
             "Pastikan host: \"0.0.0.0\" di YAML dan ANPR_BIND_HOST=0.0.0.0, lalu izinkan port 5000 & 5001 di Windows Defender Firewall."),
            ("Hasil /get_plate keluar NONE saat mobil berhenti diam di dispenser",
             "Menggunakan kode lama (timeout 1.5 detik) atau mobil berada di luar koordinat ROI.",
             "Pastikan menggunakan backend/app.py terbaru (toleransi diam 30 detik + fresh frame fallback) dan cek kotak ROI pada Dashboard UI."),
            ("Error CMD saat klik start_multi_terminals.bat: '\"\"C:\\Program' is not recognized'",
             "Path Python berada di folder berspasi (C:\\Program Files\\Python310) dengan tanda kutip ganda bertumpuk pada batch versi lama.",
             "Gunakan start_multi_terminals.bat & start_terminal.bat versi terbaru yang sudah memperbaiki quoting path berspasi."),
            ("Folder output/terminal_1/logs belum ada atau hanya berisi .gitkeep",
             "Engine belum dijalankan dengan versi terbaru atau masih menjalankan folder lama.",
             "Jalankan engine via start_multi_terminals.bat; pastikan muncul baris '[DAILY_LOGGER] Berhasil aktif!' di CMD."),
            ("CCTV RTSP gagal terhubung / frame hitam (NO_CAM)",
             "Password di file .env salah, kabel LAN/PoE kamera lepas, atau IP CCTV berubah.",
             "Verifikasi file .env (RTSP_USER_IN/OUT & RTSP_PASS_IN/OUT), lakukan ping ke 192.168.110.64 / .8, dan tes stream via VLC."),
            ("Model not found saat startup",
             "Salah satu dari 5 file .pt hilang dari folder models/.",
             "Pastikan seluruh 5 file model (vehicle, plate, legacy, character, body_type) tersedia di direktori models/."),
            ("Log CMD bergulir (scroll) sangat cepat",
             "Perilaku normal: CCTV mengirim 25 frame/detik dan engine mencetak metrik performa real-time per frame.",
             "Tidak perlu tindakan. Untuk melihat kejadian penting saja (deteksi & panggilan API), buka file log harian di output/terminal_X/logs/."),
        ],
        col_widths=[1.85, 2.05, 2.8],
        font_size=8.2,
    )

    # =========================================================================
    # 14. DEPLOYMENT GUIDE
    # =========================================================================
    add_h1(doc, "14. Deployment Guide")
    add_body(
        doc,
        "Panduan resmi deployment operasional pada PC Lapangan perusahaan (contoh aktual terverifikasi: Windows PC IP LAN 192.168.110.120, direktori kerja C:\\Users\\USER\\Documents\\ANPR).",
    )

    add_h2(doc, "14.1 Persiapan Environment PC Produksi")
    add_bullet(doc, "Install Python 3.10 (64-bit) di C:\\Program Files\\Python310\\ dengan opsi 'Add Python to PATH' dicentang.")
    add_bullet(doc, "Clone repository dari GitHub ke C:\\Users\\USER\\Documents\\ANPR (atau salin seluruh folder proyek beserta 5 model AI).")
    add_bullet(doc, "Jalankan install_dependencies.bat dan tunggu seluruh paket Python selesai terpasang.")
    add_bullet(doc, "Buat file .env dari .env.example dan isi kredensial RTSP kamera Gate Masuk dan Gate Keluar.")
    add_bullet(doc, "Buka Windows Defender Firewall -> Inbound Rules -> Allow TCP Port 5000 dan Port 5001 untuk jaringan Private/Domain LAN.")

    add_h2(doc, "14.2 Startup & Auto-Start Service Management")
    add_bullet(doc, "Mode Hemat RAM — 1 Proses Shared-Model (Disarankan untuk PC RAM 8 GB): Klik dua kali start_multi_gates_hemat_ram.bat -> 1 proses Python melayani Gate Masuk (Port 5000), Gate Keluar (Port 5001), & Dashboard (Port 5050) secara bersamaan dengan penghematan RAM ~45–50%.")
    add_bullet(doc, "Mode Isolasi Penuh — 2 Terminal Terpisah (Disarankan untuk PC RAM 16 GB+): Klik dua kali start_multi_terminals.bat -> Terminal 1 (Port 5000) dan Terminal 2 (Port 5001) terbuka pada dua jendela proses terpisah dengan folder log masing-masing.")
    add_bullet(doc, "Mode 4 Terminal (Skala 4 Gerbang — Wajib RAM 16–32 GB + CPU Multi-Core / GPU): Klik dua kali start_4_terminals.bat -> meluncurkan Terminal 1–4 pada Port 5000, 5001, 5002, dan 5003 menggunakan config/terminal_1.yaml s.d. terminal_4.yaml.")
    add_bullet(doc, "Auto-Start on Boot (Windows): Daftarkan start_multi_terminals.bat pada Windows Task Scheduler dengan trigger 'At startup' (Run whether user is logged on or not) dan Start in: C:\\Users\\USER\\Documents\\ANPR.")
    add_bullet(doc, "Auto-Start on Boot (Linux Ubuntu): Pasang unit systemd /etc/systemd/system/anpr.service yang menjalankan start_multi_terminals.sh, lalu aktifkan via: sudo systemctl enable --now anpr.service.")

    add_h2(doc, "14.3 Checklist Verifikasi Deployment (Post-Deployment Verification)")
    add_code_block(
        doc,
        "# 1. Pastikan Port 5000 dan 5001 berstatus LISTENING pada 0.0.0.0 di PC:\n"
        "netstat -ano | findstr :5000\n"
        "netstat -ano | findstr :5001\n\n"
        "# 2. Uji akses dari komputer lain / Parkour POS via IP LAN PC:\n"
        "curl http://192.168.110.120:5000/get_plate\n"
        "curl http://192.168.110.120:5001/get_plate\n\n"
        "# 3. Verifikasi file log harian terbentuk otomatis:\n"
        "dir output\\terminal_1\\logs\n"
        "dir output\\terminal_2\\logs"
    )

    # =========================================================================
    # 15. MAINTENANCE & FUTURE IMPROVEMENTS
    # =========================================================================
    add_h1(doc, "15. Maintenance & Future Improvements")

    add_h2(doc, "15.1 Prosedur Pemeliharaan Berkala (Routine Maintenance)")
    add_bullet(doc, "Pemantauan Harian: Periksa status live stream kedua kamera melalui Dashboard UI (http://127.0.0.1:5000/ dan :5001/) serta pastikan tidak ada error RTSP berulang di log.")
    add_bullet(doc, "Audit Log & Disk Mingguan: Verifikasi mekanisme rolling log 10 hari di output/terminal_X/logs/ dan pastikan kuota folder snapshot tetap di bawah batas 5 GB.")
    add_bullet(doc, "Pemantauan Resource: Cek penggunaan CPU dan RAM melalui Task Manager (pastikan tidak ada kebocoran memori / memory leak setelah operasi berhari-hari).")
    add_bullet(doc, "Backup Berkala: Simpan cadangan file .env lokal, konfigurasi config/terminal_*.yaml, dan 5 bobot model AI (models/**/*.pt) secara berkala.")

    add_h2(doc, "15.2 Rencana Pengembangan Lanjutan (Future Improvements)")
    add_bullet(doc, "Field Commissioning End-to-End Parkour: Pengujian penuh transaksi riil kendaraan masuk-keluar bersama dispenser fisik, pencetakan tiket, pembukaan palang, dan siklus /delete_image.")
    add_bullet(doc, "Soak Testing 7x24 Jam: Uji ketahanan kontinu selama 7 hari penuh di pos gerbang untuk memvalidasi stabilitas RAM dan auto-reconnect RTSP.")
    add_bullet(doc, "Single Executable Packaging (PyInstaller): Mengompilasi codebase Python menjadi binary mandiri (.exe / ELF) agar deployment di lokasi baru tidak membutuhkan instalasi lingkungan Python.")
    add_bullet(doc, "Optimasi Inferensi (ONNX / OpenVINO / TensorRT): Mempercepat waktu inferensi per frame sehingga satu PC dapat melayani 4 hingga 8 lajur gerbang secara simultan.")
    add_bullet(doc, "Retraining Dataset Malam Hari & Plat Khusus: Menambah dataset plat nomor kondisi hujan, silau lampu malam, dan plat dinas/diplomatik untuk meningkatkan akurasi OCR.")

    # =========================================================================
    # APPENDIX: GITHUB REPOSITORY & COMMIT HISTORY SUMMARY
    # =========================================================================
    add_h1(doc, "Appendix: GitHub Repository & Recent Commit History")
    add_body(
        doc,
        f"Seluruh kode produksi, dokumentasi, konfigurasi aman (.env-based), dan 5 bobot model AI telah disinkronkan ke GitHub ({remote_url}, branch {branch}, total {total_commits} commit). Berikut adalah 20 commit terbaru sebagai referensi pelacakan perubahan bagi tim IT:",
    )
    add_bw_table(
        doc,
        ["Commit", "Date", "Author", "Commit Message"],
        commits_rows,
        col_widths=[0.7, 0.9, 0.75, 4.35],
        font_size=8.0,
    )

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    target_path = OUT_DOCX
    try:
        doc.save(str(target_path))
    except PermissionError:
        target_path = OUT_DOCX.with_name("Technical_Documentation_ANPR_Parking_System_Master_v2.docx")
        doc.save(str(target_path))
    print(f"[OK] Saved strict B&W Technical Documentation (no header/footer): {target_path} ({target_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    build_document()
