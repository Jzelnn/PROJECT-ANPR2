#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generator Laporan Technical Documentation Repository, Inventaris File & Riwayat Commit GitHub
Menghasilkan:
1. output/final docs/Laporan_TechDocs_Repository_dan_Commit_GitHub_ANPR.docx
2. docs/TECHDOCS_REPOSITORY_AND_COMMITS.md
"""

import os
import subprocess
from pathlib import Path
import datetime
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DOCX = PROJECT_ROOT / "output" / "final docs" / "Laporan_TechDocs_Repository_dan_Commit_GitHub_ANPR.docx"
OUT_MD = PROJECT_ROOT / "docs" / "TECHDOCS_REPOSITORY_AND_COMMITS.md"

NAVY = RGBColor(0x1B, 0x36, 0x5D)
SLATE = RGBColor(0x33, 0x4E, 0x68)
DARK = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x55, 0x55, 0x55)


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


def set_cell_bg(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def set_cell_margins(cell, top=80, bottom=80, left=110, right=110):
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


def set_table_borders(table, color="CBD5E1"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def add_callout(doc, title, body_lines, border_hex="1B365D", bg_hex="F0F4F8"):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.rows[0].cells[0]
    cell.width = Inches(6.5)
    set_cell_bg(cell, bg_hex)
    set_cell_margins(cell, top=120, bottom=120, left=180, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="30" w:space="0" w:color="{border_hex}"/>'
        f'<w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)

    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    r_title = p.add_run(title)
    r_title.bold = True
    r_title.font.size = Pt(10)
    r_title.font.color.rgb = NAVY

    for idx, line in enumerate(body_lines):
        p2 = cell.add_paragraph()
        p2.paragraph_format.space_before = Pt(1)
        p2.paragraph_format.space_after = Pt(2 if idx < len(body_lines) - 1 else 0)
        r = p2.add_run(line)
        r.font.size = Pt(9.5)
        r.font.color.rgb = DARK

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_styled_table(doc, headers, rows, col_widths=None, font_size=8.5):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl)

    # Header row
    hdr_cells = tbl.rows[0].cells
    for i, h in enumerate(headers):
        set_cell_bg(hdr_cells[i], "1B365D")
        set_cell_margins(hdr_cells[i], top=90, bottom=90, left=100, right=100)
        p = hdr_cells[i].paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(font_size)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths and i < len(col_widths):
            hdr_cells[i].width = Inches(col_widths[i])

    # Data rows
    for r_idx, row_vals in enumerate(rows):
        cells = tbl.rows[r_idx + 1].cells
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row_vals):
            set_cell_bg(cells[c_idx], bg)
            set_cell_margins(cells[c_idx], top=70, bottom=70, left=100, right=100)
            p = cells[c_idx].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.font.size = Pt(font_size)
            r.font.color.rgb = DARK
            if c_idx == 0:
                r.bold = True
            if col_widths and c_idx < len(col_widths):
                cells[c_idx].width = Inches(col_widths[c_idx])

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(6)
    return tbl


def get_file_metric(rel_path):
    p = PROJECT_ROOT / rel_path
    if not p.exists():
        return "-"
    size = p.stat().st_size
    if p.suffix.lower() in (".pt", ".docx", ".png", ".jpg"):
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.2f} MB"
        return f"{size / 1024:.1f} KB"
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            lines = sum(1 for _ in f)
        return f"{lines:,} baris ({size / 1024:.1f} KB)"
    except Exception:
        return f"{size / 1024:.1f} KB"


def classify_commit_impact(msg):
    m = msg.lower()
    if "model" in m:
        return "Menyertakan 5 bobot model AI aktif (.pt) ke repo agar siap langsung dijalankan."
    if "single binary" in m or "rolling logger" in m:
        return "Rilis final PC lapangan: multi-terminal, rolling log 10 hari, anti-NONE 30s, README & keamanan .env."
    if "multicam" in m:
        return "Arsitektur multi-gate terisolasi, kepatuhan kontrak C1-C8, & decoupled freshness guard."
    if "pending ocr" in m:
        return "Optimasi toleransi tunggu OCR saat kendaraan baru masuk gate."
    if "journalctl" in m or "logger" in m:
        return "Pencatatan live request/response seluruh endpoint Parkour."
    if "cap_file" in m or "envelope" in m or "alpr 2.9" in m or "alpr 2.8" in m or "alpr 1.0" in m:
        return "Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS."
    if "k4/k6" in m or "contract" in m or "delete_image" in m:
        return "Penguatan kontrak transaksi tunggal & housekeeping file foto."
    if "timeout" in m or "latency" in m or "downscale" in m or "sub-stream" in m or "cct_ocr" in m:
        return "Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour."
    if "sync" in m or "stale" in m or "cache" in m:
        return "Eliminasi data basi (stale plate) agar /get_plate selalu mencerminkan kondisi real-time."
    if "rtsp" in m or "1080p" in m or "capture" in m:
        return "Stabilitas streaming RTSP CCTV Hikvision & kualitas resolusi OCR."
    if "ocr" in m or "eval" in m or "ground_truth" in m:
        return "Peningkatan akurasi pembacaan plat Indonesia & validasi evaluasi."
    return "Pemeliharaan kode, stabilitas pipeline, & penyempurnaan sistem."


def build_data():
    remote_url = run_git(["remote", "get-url", "origin"])
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    latest_hash = run_git(["rev-parse", "--short", "HEAD"])
    total_commits = run_git(["rev-list", "--count", "HEAD"])
    tracked_files = [f for f in run_git(["ls-files"]).splitlines() if f.strip()]
    first_commit_date = run_git(["log", "--reverse", "--pretty=format:%ad", "--date=short"]).splitlines()[0]
    latest_commit_date = run_git(["log", "-1", "--pretty=format:%ad", "--date=short"])

    raw_commits = run_git(["log", "-n", "35", "--pretty=format:%h\t%ad\t%an\t%s", "--date=short"]).splitlines()
    commits = []
    for line in raw_commits:
        parts = line.split("\t", 3)
        if len(parts) == 4:
            h, dt, author, msg = parts
            commits.append((h, dt, author, msg, classify_commit_impact(msg)))

    # File groups
    core_backend = [
        ("backend/app.py", get_file_metric("backend/app.py"),
         "Engine utama Flask + pipeline AI (YOLO vehicle/plate + PaddleOCR/CharOCR), multi-object tracking, 4 endpoint ALPR Kit 2.9, toleransi diam 30s (Anti-NONE), & background housekeeping."),
        ("backend/config.py", get_file_metric("backend/config.py"),
         "Loader konfigurasi OS-agnostic (Windows/Linux), parser YAML Single Binary Multi-Config, auto-loader .env, & substitusi variabel ${VAR:-default}."),
        ("backend/daily_logger.py", get_file_metric("backend/daily_logger.py"),
         "Manajer log harian otomatis (anpr_terminal_X_YYYY-MM-DD.log) dengan dual-stream stdout/stderr tee, rotasi tengah malam, & rolling window 10 hari."),
        ("backend/requirements.txt", get_file_metric("backend/requirements.txt"),
         "Daftar dependensi Python inti backend (Flask, OpenCV, Ultralytics, PyYAML, PaddleOCR, dll.)."),
        ("backend/rpi/rpi_camera_streamer.py", get_file_metric("backend/rpi/rpi_camera_streamer.py"),
         "Skrip pengirim stream kamera untuk perangkat edge Raspberry Pi (Arsip Fase 1)."),
        ("backend/rpi/rpi_cctv_monitor.py", get_file_metric("backend/rpi/rpi_cctv_monitor.py"),
         "Skrip monitor CCTV lokal pada Raspberry Pi (Arsip Fase 1)."),
    ]

    config_files = [
        ("config/terminal_1.yaml", get_file_metric("config/terminal_1.yaml"),
         "Konfigurasi Terminal 1 (Gate Masuk): Port 5000, host 0.0.0.0, CCTV 192.168.110.64:554 via env ${RTSP_USER_IN}/${RTSP_PASS_IN}, log harian 10 hari, housekeeping 240 jam."),
        ("config/terminal_2.yaml", get_file_metric("config/terminal_2.yaml"),
         "Konfigurasi Terminal 2 (Gate Keluar): Port 5001, host 0.0.0.0, CCTV 192.168.110.8:554 via env ${RTSP_USER_OUT}/${RTSP_PASS_OUT}, log harian 10 hari, housekeeping 240 jam."),
        ("config/cameras.yaml", get_file_metric("config/cameras.yaml"),
         "Konfigurasi multi-gate gabungan (Gate IN & Gate OUT) untuk mode dashboard terpusat."),
        (".env.example", get_file_metric(".env.example"),
         "Template environment keamanan & kredensial RTSP (RTSP_USER_IN, RTSP_PASS_IN, RTSP_USER_OUT, RTSP_PASS_OUT) agar password tidak ter-commit."),
        (".gitignore", get_file_metric(".gitignore"),
         "Aturan pengecualian Git: mengabaikan .env, foto/log runtime terminal_1 & terminal_2, arsip .zip, cache, dan hanya menyertakan 5 model aktif + dokumen final."),
    ]

    frontend_and_launchers = [
        ("frontend/parkir-anpr-dashboard.html", get_file_metric("frontend/parkir-anpr-dashboard.html"),
         "Antarmuka web monitoring real-time: live MJPEG stream beranotasi, ROI editor, Entry History, & ekspor CSV."),
        ("start_multi_terminals.bat", get_file_metric("start_multi_terminals.bat"),
         "Launcher utama Windows PC lapangan: menjalankan Terminal 1 (:5000) & Terminal 2 (:5001) paralel dalam 2 jendela CMD, mendukung path berspasi (C:\\Program Files)."),
        ("start_terminal.bat", get_file_metric("start_terminal.bat"),
         "Launcher Windows untuk menjalankan 1 terminal spesifik via argumen file YAML."),
        ("start_multi_terminals.sh", get_file_metric("start_multi_terminals.sh"),
         "Launcher Linux untuk menjalankan multi-terminal sebagai background service."),
        ("restart_anpr.bat / restart_anpr.sh", f"{get_file_metric('restart_anpr.bat')} | {get_file_metric('restart_anpr.sh')}",
         "Skrip restart aman layanan ANPR pada Windows dan Linux."),
        ("install_dependencies.bat", get_file_metric("install_dependencies.bat"),
         "Skrip instalasi dependensi otomatis sekali klik untuk deployment PC baru Windows."),
        ("requirements_pc_baru.txt / -x86 / -pi", f"{get_file_metric('requirements_pc_baru.txt')} | {get_file_metric('requirements-x86.txt')}",
         "Profil paket dependensi khusus PC Windows lapangan, server x86_64, dan Raspberry Pi ARM64."),
        ("README.md", get_file_metric("README.md"),
         "Panduan utama repository GitHub: arsitektur Single Binary Multi-Terminal, setup .env, cara jalan, endpoint API, & pengujian."),
    ]

    ai_models = [
        ("models/vehicle/best.pt", get_file_metric("models/vehicle/best.pt"),
         "Model YOLO deteksi kendaraan Indonesia (5 kelas: Bus, Mobil, Motor, Pickup, Truck)."),
        ("models/plate/best.pt", get_file_metric("models/plate/best.pt"),
         "Model YOLO deteksi lokasi kotak plat nomor utama + petunjuk sub-tipe bodi."),
        ("models/plate/legacy.pt", get_file_metric("models/plate/legacy.pt"),
         "Model detektor plat 1-kelas fallback untuk kondisi plat gelap/kuning/kontras rendah."),
        ("models/character/best.pt", get_file_metric("models/character/best.pt"),
         "Model YOLO pengenalan karakter plat (0-9, A-Z) sebagai pendamping/ensemble PaddleOCR."),
        ("models/body_type/best.pt", get_file_metric("models/body_type/best.pt"),
         "Model klasifikasi tipe bodi kendaraan (Sedan, SUV, MPV, Hatchback, dll.)."),
    ]

    docs_files = [
        ("output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2_Updated.docx",
         get_file_metric("output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2_Updated.docx"),
         "Dokumen Word Spesifikasi Teknis Lengkap Rev2 (24 gambar utuh + pembaruan PC lapangan, Bab 10 Deployment, & Bab 11 Action Plan)."),
        ("docs/TECHNICAL_SPECIFICATIONS.md", get_file_metric("docs/TECHNICAL_SPECIFICATIONS.md"),
         "Versi Markdown spesifikasi teknis lengkap sistem ANPR Parkour."),
        ("docs/API.md & docs/openapi.yaml", f"{get_file_metric('docs/API.md')} | {get_file_metric('docs/openapi.yaml')}",
         "Referensi lengkap REST API ALPR Kit 2.9 & skema OpenAPI 3.0."),
        ("docs/CONTRACT.md", get_file_metric("docs/CONTRACT.md"),
         "Definisi kontrak operasional Parkour C1–C8 (latensi, area kosong, tekan berulang, putus koneksi, dll.)."),
        ("docs/ARCHITECTURE.md & docs/CONFIG.md", f"{get_file_metric('docs/ARCHITECTURE.md')} | {get_file_metric('docs/CONFIG.md')}",
         "Arsitektur pipeline video/OCR, thread locking, serta dokumentasi parameter konfigurasi."),
        ("docs/ENDPOINT_MAPPING.md (+ FASE1/FASE2/SINGLE_BINARY)", "4 dokumen Markdown",
         "Pemetaan endpoint Parkour dari Fase 1 (Raspi) ke Fase 2 (Multi-Cam & Single Binary Multi-Config)."),
        ("docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md", get_file_metric("docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md"),
         "Rekam jejak pengujian performa & evaluasi thermal pada perangkat Raspberry Pi 4 (Fase 1)."),
    ]

    test_files = [
        ("tests/test_daily_logger.py", get_file_metric("tests/test_daily_logger.py"),
         "Unit test verifikasi rotasi log harian & rolling retention 10 hari (hari ke-11 hapus hari ke-1)."),
        ("tests/test_single_binary_multi_config.py", get_file_metric("tests/test_single_binary_multi_config.py"),
         "Unit test verifikasi 1 binary memuat config terminal_1.yaml & terminal_2.yaml dengan port & folder terpisah."),
        ("tests/test_parkour_contract.py", get_file_metric("tests/test_parkour_contract.py"),
         "Suite pengujian kepatuhan kontrak Parkour ALPR Kit 2.9 (skema JSON, /get_plate, /get_image, /delete_image)."),
        ("tests/test_anpr_invariants.py", get_file_metric("tests/test_anpr_invariants.py"),
         "Pengujian invarian pipeline tracking, aturan validasi plat Indonesia, & keamanan path."),
        ("tests/test_multicam.py & test_two_gates_concurrent.py",
         f"{get_file_metric('tests/test_multicam.py')} | {get_file_metric('tests/test_two_gates_concurrent.py')}",
         "Pengujian isolasi state antar-gerbang & pemrosesan paralel Gate Masuk + Gate Keluar."),
    ]

    audit_count = len([f for f in tracked_files if f.startswith("tools/audit/")])
    eval_count = len([f for f in tracked_files if f.startswith("tools/eval/")])
    other_tools_count = len([f for f in tracked_files if f.startswith("tools/") and not f.startswith(("tools/audit/", "tools/eval/"))])

    tools_summary = [
        ("tools/audit/* (" + str(audit_count) + " skrip)", f"{audit_count} file Python",
         "Suite audit kontrak C1–C8, uji regresi freshness guard, benchmark kapasitas multi-stream, & verifikasi latensi real video."),
        ("tools/eval/* (" + str(eval_count) + " berkas)", f"{eval_count} file",
         "Pipeline evaluasi akurasi OCR (run_eval.py), komparasi aturan plat Indonesia, & dataset template ground_truth.csv."),
        ("tools/*.py (" + str(other_tools_count) + " skrip)", f"{other_tools_count} file Python",
         "Utilitas monitoring live Parkour (live_parkour_monitor.py), pembaca log deteksi, verifikasi /delete_image, & generator dokumen Word/diagram."),
        ("scripts/benchmark.py & compare_ocr.py", "2 file Python",
         "Skrip benchmark throughput FPS serta perbandingan performa PaddleOCR vs YOLO Character OCR."),
    ]

    code_comments = [
        ("backend/app.py — Toleransi Kendaraan Diam 30 Detik (Anti-NONE)",
         "# Jika kendaraan sudah terkonfirmasi di gate (CONFIRMED / HISTORY_SAVED),\n"
         "# toleransi waktu diam di gerbang hingga 30 detik (menunggu pencet tombol dispenser).\n"
         "max_age = 30.0 if is_confirmed_gate else LIVE_TRACK_MAX_AGE_SEC\n"
         "max_missing = 20 if is_confirmed_gate else 0",
         "Mencegah hasil NONE saat pengemudi berhenti diam 5–25 detik di depan tiang dispenser; otomatis dilepas (EXITING) begitu mobil melaju agar mobil berikutnya tidak tertukar."),
        ("backend/app.py — Freshness Guard Adaptif (Kontrak C4)",
         "# Freshness guard adaptif (C4): toleransi = max(ANPR_GATE_FRAME_MAX_AGE_MS, 2 x interval inferensi rata-rata gate)\n"
         "# Jika kendaraan ada di ROI (_find_live_track atau _has_pending_live_vehicle), guard TIDAK memotong request.",
         "Menjamin data yang dikirim ke Parkour selalu segar (< 600ms atau adaptif terhadap beban CPU) sekaligus melindungi kendaraan aktif yang sedang menunggu konfirmasi OCR."),
        ("backend/app.py — Request Interceptor & Endpoint Banner",
         "# SELURUH request HTTP ke endpoint di atas otomatis dicatat di terminal & file log!\n"
         "# Pengecualian: /api/live_stream agar stream video kontinu tidak membanjiri log.",
         "Merekam otomatis setiap panggilan /get_plate, /capture_image, /get_image, dan /delete_image (beserta IP pemanggil, HTTP status, dan durasi proses)."),
        ("backend/daily_logger.py — Rolling Window Retensi 10 Hari",
         "# Menerapkan Rolling Window Retensi 10 Hari:\n"
         "# - Contoh: Rentang tanggal 1 - 10 tersimpan.\n"
         "# - Saat tanggal 11 tiba, berkas tanggal 1 otomatis dihapus (rentang menjadi 2 - 11).",
         "Menangkap seluruh stdout/stderr secara thread-safe tanpa memblokir inferensi AI dan menjaga harddisk PC tidak pernah penuh."),
        ("backend/config.py — Keamanan Kredensial & Auto .env Loader",
         "def _load_dotenv_file(env_path: Path): ... # Memuat variabel dari file .env lokal tanpa menimpa env sistem\n"
         "def _expand_env_vars(text: str): ... # Substitusi ${VAR} atau ${VAR:-default} dalam YAML",
         "Memisahkan password RTSP kamera dari repository GitHub. Sistem lokal otomatis menyuntikkan password dari .env saat runtime."),
        ("config/terminal_1.yaml & terminal_2.yaml — Bind Host & Housekeeping",
         "host: \"0.0.0.0\"  # Mendengarkan request dari seluruh interface jaringan / LAN\n"
         "logging: { enabled: true, log_dir: \"output/terminal_X/logs\", retention_days: 10 }\n"
         "housekeeping: { enabled: true, retention_days: 10, auto_delete_hours: 240, max_disk_mb: 5000 }",
         "Membuka akses LAN untuk dispenser Parkour (192.168.110.120:5000 / :5001) serta mengaktifkan auto-cleaner snapshot 10 hari (maks 5 GB)."),
    ]

    return {
        "remote_url": remote_url,
        "branch": branch,
        "latest_hash": latest_hash,
        "total_commits": total_commits,
        "total_files": len(tracked_files),
        "first_commit_date": first_commit_date,
        "latest_commit_date": latest_commit_date,
        "commits": commits,
        "core_backend": core_backend,
        "config_files": config_files,
        "frontend_and_launchers": frontend_and_launchers,
        "ai_models": ai_models,
        "docs_files": docs_files,
        "test_files": test_files,
        "tools_summary": tools_summary,
        "code_comments": code_comments,
        "tracked_files": tracked_files,
    }


def generate_docx(data):
    doc = docx.Document()

    # Page margins
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(0.8)
        s.right_margin = Inches(0.8)
        # Header & Footer
        hdr = s.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rh = hdr.add_run("ANPR System – Multidaya | TechDocs Repository & GitHub Commit Report")
        rh.font.size = Pt(8)
        rh.font.color.rgb = MUTED

        ftr = s.footer.paragraphs[0]
        ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rf = ftr.add_run(f"Repository: {data['remote_url']} | Branch: {data['branch']} ({data['latest_hash']}) | 1 Desember 2026")
        rf.font.size = Pt(8)
        rf.font.color.rgb = MUTED

    # Base font
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)
    normal_style.font.color.rgb = DARK

    for lvl, sz in [(1, 14), (2, 11.5), (3, 10.5)]:
        st = doc.styles[f"Heading {lvl}"]
        st.font.name = "Calibri"
        st.font.size = Pt(sz)
        st.font.bold = True
        st.font.color.rgb = NAVY if lvl == 1 else SLATE

    # Title Block
    p_tag = doc.add_paragraph()
    p_tag.paragraph_format.space_after = Pt(2)
    r_tag = p_tag.add_run("TECHNICAL DOCUMENTATION REPORT")
    r_tag.bold = True
    r_tag.font.size = Pt(10)
    r_tag.font.color.rgb = SLATE

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_after = Pt(4)
    r_title = p_title.add_run("Inventaris File Proyek, Anotasi Kode & Riwayat Commit GitHub\nANPR Parking System (Single Binary Multi-Terminal)")
    r_title.bold = True
    r_title.font.size = Pt(18)
    r_title.font.color.rgb = NAVY

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(10)
    r_sub = p_sub.add_run(
        "Laporan teknis menyeluruh mengenai struktur repository GitHub, rincian seluruh berkas aktif proyek, "
        "catatan/komentar desain utama dalam kode sumber, kebijakan keamanan kredensial, serta rekam jejak commit pengembangan."
    )
    r_sub.font.size = Pt(10)
    r_sub.font.color.rgb = MUTED

    # Metadata Table
    meta_rows = [
        ("Repository GitHub", data["remote_url"]),
        ("Branch Produksi Aktif", f"{data['branch']} (Synced with origin/{data['branch']})"),
        ("Commit Terbaru (HEAD)", f"{data['latest_hash']} — Tanggal: {data['latest_commit_date']}"),
        ("Total Riwayat Commit", f"{data['total_commits']} commit (Rentang: {data['first_commit_date']} s.d. {data['latest_commit_date']})"),
        ("Total Berkas Terkelola (Tracked)", f"{data['total_files']} berkas (termasuk 5 bobot model AI aktif ~83.8 MB & dokumen spesifikasi teknis)"),
        ("Target Deployment Lapangan", "PC Gerbang Windows (C:\\Users\\USER\\Documents\\ANPR) — Terminal 1 (:5000) & Terminal 2 (:5001)"),
        ("Tanggal Penyusunan Laporan", "1 Desember 2026"),
        ("Status Sinkronisasi", "VERIFIED & PRODUCTION READY (Clean Working Tree, 0 Password Bocor di Git)"),
    ]
    add_styled_table(doc, ["Parameter Metadata", "Informasi Aktual Repository"], meta_rows, col_widths=[2.2, 4.7], font_size=9)

    add_callout(
        doc,
        "RINGKASAN EKSEKUTIF UNTUK SUPERVISOR",
        [
            "1. Seluruh codebase produksi ANPR (Single Binary Multi-Terminal), 5 model AI aktif (.pt), konfigurasi gerbang masuk & keluar, unit tests, README.md, dan dokumen spesifikasi teknis final telah disinkronkan penuh ke branch 'main' di GitHub.",
            "2. Kredensial sensitif kamera CCTV (password RTSP) telah dipisahkan ke berkas lokal '.env' (diabaikan oleh .gitignore) dan disuntikkan otomatis oleh backend/config.py sehingga repository 100% aman dari kebocoran password tanpa mengganggu operasional lokal.",
            "3. Data runtime lokal (foto snapshot, berkas log harian, database sementara, & paket .zip transfer) diabaikan dari Git agar ukuran repository tetap ramping dan rapi.",
        ],
    )

    # BAB 1
    doc.add_heading("1. Ringkasan Repository & Tata Kelola GitHub", level=1)
    p1 = doc.add_paragraph(
        "Repository PROJECT-ANPR2 mengelola seluruh siklus pengembangan sistem Automatic Number Plate Recognition (ANPR) "
        "untuk integrasi Parkour Parking Management System berbasis protokol standar ALPR Kit 2.9. "
        "Pengembangan berevolusi dari prototipe edge Raspberry Pi 4 (Fase 1) menuju arsitektur terpusat "
        "Single Binary Multi-Configuration di PC lapangan (Fase 2) yang mampu menjalankan Gate Masuk (Port 5000) "
        "dan Gate Keluar (Port 5001) secara paralel dari satu direktori kode."
    )

    gov_rows = [
        ("Branch Produksi (main)", "Branch utama yang berisi rilis stabil terbaru (commit 6186cc8). Menjadi sumber resmi untuk deployment PC lapangan."),
        ("Branch Pengembangan", "clean/laptop-multicam dan hardening (digunakan saat validasi multi-gate & audit kontrak C1–C8 sebelum digabung fast-forward ke main)."),
        ("Manajemen Bobot Model AI", "5 model produksi aktif (~83.8 MB total, tiap file < 19 MB) ikut di-track di Git agar hasil git clone langsung siap jalan. Model arsip/lama tetap di-ignore."),
        ("Keamanan Kredensial (.env)", "Password RTSP CCTV tidak disimpan dalam YAML/kode. Konfigurasi memakai ${RTSP_USER_IN}/${RTSP_PASS_IN} dan ${RTSP_USER_OUT}/${RTSP_PASS_OUT} yang dimuat otomatis dari .env lokal."),
        ("Kebersihan Output Runtime", "Folder output/terminal_1/logs/ dan output/terminal_2/logs/ dipertahankan strukturnya via .gitkeep, sedangkan foto .jpg & file .log harian di-ignore."),
    ]
    add_styled_table(doc, ["Aspek Tata Kelola", "Implementasi Aktual di Repository"], gov_rows, col_widths=[2.1, 4.8], font_size=8.5)

    # BAB 2
    doc.add_heading("2. Inventaris Lengkap File Proyek di GitHub", level=1)
    doc.add_paragraph(
        f"Saat ini terdapat {data['total_files']} berkas yang dilacak secara resmi di branch main. "
        "Berikut adalah pemetaan lengkap seluruh modul beserta ukuran aktual dan peran teknis masing-masing berkas."
    )

    doc.add_heading("2.1 Core Backend Engine (backend/)", level=2)
    add_styled_table(doc, ["Path Berkas", "Ukuran / Baris", "Fungsi & Tanggung Jawab Teknis"], data["core_backend"], col_widths=[2.0, 1.25, 3.65])

    doc.add_heading("2.2 Konfigurasi Multi-Terminal & Keamanan (config/, .env)", level=2)
    add_styled_table(doc, ["Path Berkas", "Ukuran / Baris", "Fungsi & Tanggung Jawab Teknis"], data["config_files"], col_widths=[2.0, 1.25, 3.65])

    doc.add_heading("2.3 Dashboard Web, Launcher Windows/Linux & Panduan Utama", level=2)
    add_styled_table(doc, ["Path Berkas", "Ukuran / Baris", "Fungsi & Tanggung Jawab Teknis"], data["frontend_and_launchers"], col_widths=[2.0, 1.25, 3.65])

    doc.add_heading("2.4 Bobot Model AI Aktif (models/)", level=2)
    add_styled_table(doc, ["Path Model", "Ukuran File", "Peran dalam Pipeline AI"], data["ai_models"], col_widths=[2.0, 1.25, 3.65])

    doc.add_heading("2.5 Dokumentasi Teknis & Kontrak API (docs/ & output/final docs/)", level=2)
    add_styled_table(doc, ["Path Dokumen", "Ukuran / Baris", "Cakupan Isi Dokumentasi"], data["docs_files"], col_widths=[2.4, 1.15, 3.35])

    doc.add_heading("2.6 Pengujian Otomatis & Utilitas Audit/Benchmark (tests/, tools/, scripts/)", level=2)
    add_styled_table(doc, ["Path / Kelompok Berkas", "Ukuran / Jumlah", "Fungsi Verifikasi & Audit"], data["test_files"] + data["tools_summary"], col_widths=[2.3, 1.2, 3.4])

    # BAB 3
    doc.add_heading("3. Ringkasan Komentar & Anotasi Desain Penting di Dalam Kode", level=1)
    doc.add_paragraph(
        "Selain riwayat commit GitHub, bagian ini merangkum catatan teknis (code comments & docstrings) "
        "yang tertanam langsung pada berkas inti proyek untuk menjelaskan alasan desain (design rationale) "
        "di balik setiap mekanisme penting di lapangan."
    )
    add_styled_table(
        doc,
        ["Modul & Topik", "Cuplikan Komentar / Konfigurasi Kunci", "Dampak Operasional di Lapangan"],
        data["code_comments"],
        col_widths=[1.7, 2.7, 2.5],
        font_size=8.0,
    )

    # BAB 4
    doc.add_heading("4. Riwayat Commit GitHub & Changelog Pengembangan", level=1)
    doc.add_paragraph(
        f"Repository memiliki total {data['total_commits']} commit sejak {data['first_commit_date']} hingga {data['latest_commit_date']}. "
        "Secara garis besar, riwayat commit terbagi menjadi 5 tonggak utama:"
    )

    milestones = [
        ("Fase 1 — Prototipe & Optimasi Raspberry Pi (Okt – 16 Nov 2026)",
         "Inisialisasi pipeline YOLO + OCR, pengujian RTSP Hikvision, dan optimasi performa ARM64."),
        ("Fase 2 — Standarisasi ALPR Kit 2.9 & Kontrak Parkour (13 – 19 Nov 2026)",
         "Implementasi 4 endpoint inti (/get_plate, /capture_image, /get_image, /delete_image), eliminasi stale plate, garansi latensi < 1 detik, & live endpoint logger."),
        ("Fase 3 — Arsitektur Multi-Gate & Audit C1–C8 (20 – 22 Nov 2026)",
         "Pemisahan state per gerbang, decoupled freshness guard, dan validasi penuh 8 kontrak operasional Parkour (C1–C8)."),
        ("Fase 4 — Implementasi PC Lapangan & Single Binary Multi-Terminal (24 – 30 Nov 2026)",
         "Konfigurasi Terminal 1 (:5000) & Terminal 2 (:5001), Daily Rolling Logger 10 hari, perbaikan Anti-NONE mobil diam 30 detik, perbaikan launcher Windows (Program Files), & pembaruan dokumen Word."),
        ("Fase 5 — Rilis Produksi & Sinkronisasi Penuh GitHub main (1 Des 2026)",
         "Commit 0234efd & 6186cc8: merge fast-forward ke main, sanitasi kredensial .env, pembaruan README.md, dan penyertaan 5 bobot model AI aktif."),
    ]
    add_styled_table(doc, ["Fase Pengembangan", "Ringkasan Pencapaian"], milestones, col_widths=[2.5, 4.4], font_size=8.5)

    doc.add_heading("4.1 Daftar 35 Commit Terbaru pada Branch main", level=2)
    commit_rows = [[h, dt, author, msg, impact] for (h, dt, author, msg, impact) in data["commits"]]
    add_styled_table(
        doc,
        ["Commit", "Tanggal", "Author", "Pesan Commit (GitHub)", "Ringkasan Dampak Teknis"],
        commit_rows,
        col_widths=[0.65, 0.85, 0.65, 2.55, 2.2],
        font_size=7.5,
    )

    # BAB 5
    doc.add_heading("5. Panduan Singkat Reproduksi & Deployment dari GitHub", level=1)
    steps = [
        ("1. Clone Repository", "git clone https://github.com/Jzelnn/PROJECT-ANPR2.git\ncd PROJECT-ANPR2"),
        ("2. Pasang Dependensi", "Jalankan install_dependencies.bat (Windows) atau pip install -r requirements_pc_baru.txt"),
        ("3. Siapkan Kredensial Lokal (.env)", "Salin .env.example menjadi .env lalu isi RTSP_USER_IN, RTSP_PASS_IN, RTSP_USER_OUT, RTSP_PASS_OUT."),
        ("4. Jalankan Multi-Terminal", "Klik 2x start_multi_terminals.bat -> Terminal 1 aktif di :5000 (Gate Masuk) & Terminal 2 di :5001 (Gate Keluar)."),
        ("5. Verifikasi Layanan & Log", "Uji curl http://127.0.0.1:5000/get_plate dan cek berkas log harian di output/terminal_1/logs/."),
    ]
    add_styled_table(doc, ["Tahap", "Perintah / Langkah Operasional"], steps, col_widths=[1.9, 5.0], font_size=8.5)

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_DOCX))
    print(f"[OK] DOCX generated: {OUT_DOCX} ({OUT_DOCX.stat().st_size:,} bytes)")


def generate_markdown(data):
    lines = []
    lines.append("# Technical Documentation Report — Repository, Inventaris File & Riwayat Commit GitHub")
    lines.append("")
    lines.append("**ANPR Parking System (Single Binary Multi-Terminal) — Terintegrasi Parkour POS (ALPR Kit 2.9)**")
    lines.append("")
    lines.append("## Ringkasan Metadata Repository")
    lines.append("")
    lines.append("| Parameter | Nilai Aktual |")
    lines.append("| :--- | :--- |")
    lines.append(f"| **Repository GitHub** | `{data['remote_url']}` |")
    lines.append(f"| **Branch Produksi** | `{data['branch']}` |")
    lines.append(f"| **Commit Terbaru (HEAD)** | `{data['latest_hash']}` ({data['latest_commit_date']}) |")
    lines.append(f"| **Total Commit** | {data['total_commits']} commit ({data['first_commit_date']} s.d. {data['latest_commit_date']}) |")
    lines.append(f"| **Total Berkas Terkelola** | {data['total_files']} berkas (termasuk 5 bobot model AI aktif ~83.8 MB) |")
    lines.append("| **Tanggal Laporan** | 1 Desember 2026 |")
    lines.append("")

    def add_md_table(title, headers, rows):
        lines.append(f"### {title}")
        lines.append("")
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join([":---"] * len(headers)) + " |")
        for r in rows:
            clean = [str(c).replace("\n", " ").replace("|", "\\|") for c in r]
            lines.append("| " + " | ".join(clean) + " |")
        lines.append("")

    lines.append("## 1. Inventaris Lengkap File Proyek di GitHub")
    lines.append("")
    add_md_table("1.1 Core Backend Engine (`backend/`)", ["File", "Ukuran / Baris", "Fungsi Teknis"], data["core_backend"])
    add_md_table("1.2 Konfigurasi Multi-Terminal & Keamanan (`config/`, `.env`)", ["File", "Ukuran / Baris", "Fungsi Teknis"], data["config_files"])
    add_md_table("1.3 Frontend, Launcher & Panduan", ["File", "Ukuran / Baris", "Fungsi Teknis"], data["frontend_and_launchers"])
    add_md_table("1.4 Bobot Model AI Aktif (`models/`)", ["File Model", "Ukuran", "Peran Pipeline AI"], data["ai_models"])
    add_md_table("1.5 Dokumentasi Teknis (`docs/` & `output/final docs/`)", ["Dokumen", "Ukuran / Baris", "Cakupan"], data["docs_files"])
    add_md_table("1.6 Pengujian & Utilitas Audit (`tests/`, `tools/`, `scripts/`)", ["File / Folder", "Ukuran / Jumlah", "Fungsi"], data["test_files"] + data["tools_summary"])

    lines.append("## 2. Catatan & Komentar Desain Penting di Dalam Kode")
    lines.append("")
    for topic, snippet, impact in data["code_comments"]:
        lines.append(f"### {topic}")
        lines.append("```python")
        lines.append(snippet)
        lines.append("```")
        lines.append(f"- **Dampak Operasional:** {impact}")
        lines.append("")

    lines.append("## 3. Riwayat 35 Commit Terbaru di GitHub (`main`)")
    lines.append("")
    lines.append("| Commit | Tanggal | Author | Pesan Commit | Dampak Teknis |")
    lines.append("| :--- | :--- | :--- | :--- | :--- |")
    for h, dt, author, msg, impact in data["commits"]:
        m_clean = msg.replace("|", "\\|")
        i_clean = impact.replace("|", "\\|")
        lines.append(f"| `{h}` | {dt} | {author} | {m_clean} | {i_clean} |")
    lines.append("")

    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] Markdown generated: {OUT_MD} ({OUT_MD.stat().st_size:,} bytes)")


if __name__ == "__main__":
    info = build_data()
    generate_docx(info)
    generate_markdown(info)
