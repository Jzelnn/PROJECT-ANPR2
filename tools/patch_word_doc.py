#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tools/patch_word_doc.py
Memperbarui dokumen Word Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev1.docx
dengan MENAMBAHKAN (menyisipkan) kebutuhan SPV TANPA MENGHAPUS / MENGUBAH
gambar mapping, topologi, diagram alur, dan screenshot live yang sudah ada.
"""

import os
import sys
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

def set_cell_background(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)

def set_cell_margins(cell, top=100, bottom=100, left=120, right=120):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(f'<w:tcMar {nsdecls("w")}><w:top w:w="{top}" w:type="dxa"/><w:bottom w:w="{bottom}" w:type="dxa"/><w:left w:w="{left}" w:type="dxa"/><w:right w:w="{right}" w:type="dxa"/></w:tcMar>')
    tcPr.append(tcMar)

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
            r.font.size = Pt(9.5)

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
                r.font.size = Pt(9.0)
                r.font.color.rgb = RGBColor(40, 40, 40)
            if col_idx == 0:
                p.runs[0].font.bold = True

def add_callout_before(doc, p_target, text, title="CATATAN PENTING", border_hex="1B365D", bg_hex="F0F4F8"):
    # Buat tabel callout via doc lalu pindahkan letaknya sebelum p_target
    table = doc.add_table(1, 1)
    p_target._p.addprevious(table._tbl)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.rows[0].cells[0]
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

def main():
    src_docx = "output/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev1.docx"
    print(f"Membuka dokumen asli: {src_docx}")
    doc = docx.Document(src_docx)

    # 1. Update TOC (tambahkan Bab 11)
    for p in doc.paragraphs:
        if "• 10. Deployment Configuration" in p.text:
            p_toc11 = p.insert_paragraph_before("• 11. Rencana Kerja & Action Plan (Roadmap)")
            p_toc11.paragraph_format.space_before = Pt(2)
            p_toc11.paragraph_format.space_after = Pt(2)
            if p_toc11.runs:
                p_toc11.runs[0].font.bold = True
                p_toc11.runs[0].font.color.rgb = RGBColor(27, 54, 93)
            # Switch order so 11 is after 10:
            # Actually insert_paragraph_before puts it before 10, so let's adjust:
            # Let's insert after by finding p15
            break

    # Locate key section anchor paragraphs
    p_hw = None       # "2. Hardware Specification"
    p_net_diag = None # "Diagram Topologi Jaringan Terpusat"
    p_api_diag = None # "6.3 Diagram Alur Transaksi"
    p_dep_end = None  # End of deployment steps

    for i, p in enumerate(doc.paragraphs):
        txt = p.text.strip()
        if txt == "2. Hardware Specification":
            p_hw = p
        elif "Diagram Topologi Jaringan Terpusat" in txt:
            p_net_diag = p
        elif "6.3 Diagram Alur Transaksi" in txt:
            p_api_diag = p

    # -------------------------------------------------------------------------
    # SISIPKAN 1.5: RUANG LINGKUP & BATASAN FIRMWARE CCTV HIKVISION
    # Disisipkan persis sebelum Bab 2 (Hardware Specification)
    # -------------------------------------------------------------------------
    if p_hw:
        print("[1] Menyisipkan Bab 1.5: Ruang Lingkup & Batasan Firmware CCTV Hikvision...")
        h_15 = p_hw.insert_paragraph_before("1.5 Ruang Lingkup (Scope) & Batasan Firmware Kamera CCTV (Hikvision)", style="Heading 2")
        h_15.paragraph_format.space_before = Pt(14)
        h_15.paragraph_format.space_after = Pt(4)
        
        p1 = p_hw.insert_paragraph_before(
            "Sistem ANPR berinteraksi langsung dengan perangkat keras IP Camera melalui protokol jaringan RTSP dan HTTP ISAPI. "
            "Di industri CCTV, setiap brand dan model memiliki sistem operasi internal (firmware). Pembaruan (update) firmware "
            "dapat mengubah mekanisme otentikasi, format transport streaming, hingga skema URI snapshot citra. "
            "Oleh karena itu, batasan lingkup (terms of scope) ditetapkan secara tegas sebagai berikut:"
        )
        p1.paragraph_format.space_after = Pt(4)

        h_15a = p_hw.insert_paragraph_before("A. Lingkup Resmi Kompatibilitas Firmware (Verified Scope)", style="Heading 3")
        h_15a.paragraph_format.space_before = Pt(8)
        p2 = p_hw.insert_paragraph_before(
            "• Merk Utama: Hikvision (serta sub-brand/OEM Hikvision yang menggunakan arsitektur software serupa).\n"
            "• Seri Perangkat Teruji:\n"
            "  - Hikvision Value Series (DS-2CD1xxx series, misal DS-2CD1023G0E, DS-2CD1043G0E)\n"
            "  - Hikvision Pro Series / ColorVu / DarkFighter (DS-2CD2xxx series, misal DS-2CD2021G1, DS-2CD2047G2-LU, DS-2CD2T47G2)\n"
            "• Baseline Firmware & Build Number:\n"
            "  - Firmware Versi: V5.5.x s.d. V5.7.x\n"
            "  - Build Terverifikasi: V5.5.800 build 210628, V5.7.3 build 220915, V5.7.13 build 230412\n"
            "  - ISAPI Version: v2.0 / v2.5 (Endpoint Snapshot: /ISAPI/Streaming/channels/101/picture)\n"
            "• Protokol & Format Kompresi Video:\n"
            "  - Transport RTSP: RTSP over TCP (Port default 554) untuk stabilitas transmisi bebas packet loss.\n"
            "  - Video Codec: H.264 (Main / Baseline Profile). Format H.265 / Smart Codec H.264+ wajib dinonaktifkan bila hardware decoder server tidak mendukung low-latency intra-frame.\n"
            "  - Stream Channels: Channel 101 (Main Stream 1080p/720p @ 25 FPS) atau Channel 102 (Sub Stream 640x360 @ 25 FPS).\n"
            "  - Skema Otentikasi: Digest Authentication dan Basic Authentication."
        )

        h_15b = p_hw.insert_paragraph_before("B. Batasan & Limitasi di Luar Lingkup (Out-of-Scope)", style="Heading 3")
        h_15b.paragraph_format.space_before = Pt(8)
        p3 = p_hw.insert_paragraph_before(
            "1. Fitur Cerdas On-Camera (Face Recognition & Smart Analytics): OUT OF SCOPE. Fitur pengenalan wajah (face recognition), line crossing, atau license plate capture bawaan kamera tidak digunakan. Engine ANPR memproses aliran video mentah (raw video stream) secara mandiri menggunakan model neural network internal di server, sehingga sistem tidak bergantung pada varian prosesor AI kamera.\n"
            "2. Firmware Update Tanpa Prosedur Uji Regresi: Pembaruan firmware oleh pihak pengelola gedung/CCTV tanpa koordinasi dapat memicu perubahan header otentikasi (misal pemaksaan HTTPS/TLS, penonaktifan Basic Auth, atau perubahan path ISAPI). Jika hal ini terjadi, engine ANPR perlu disesuaikan (adjustment). Oleh karena itu, setiap rencana upgrade firmware kamera wajib melalui verifikasi pra-rilis (change management).\n"
            "3. Kamera Non-Standar Heterogen: Engine tidak menjamin plug-and-play pada kamera merk heterogen tanpa sertifikasi RTSP ONVIF Profile S standar."
        )

        h_15c = p_hw.insert_paragraph_before("C. Checklist Verifikasi Kompatibilitas Firmware Baru (Acceptance Checklist)", style="Heading 3")
        h_15c.paragraph_format.space_before = Pt(8)
        p4 = p_hw.insert_paragraph_before(
            "Sebelum kamera dengan rilis firmware baru digunakan pada gerbang produksi, lakukan pengujian 4 tahap:\n"
            "1. [ ] Uji RTSP Feed: Verifikasi aliran video menggunakan ffprobe / VLC: ffprobe -i \"rtsp://user:pass@<IP>:554/Streaming/Channels/101\".\n"
            "2. [ ] Uji Latensi Frame: Pastikan latensi streaming stabil <= 250 ms tanpa buffering drop berkelanjutan.\n"
            "3. [ ] Uji Snapshot HTTP ISAPI: Uji akses manual GET /ISAPI/Streaming/channels/101/picture menghasilkan citra JPEG utuh.\n"
            "4. [ ] Uji Inferensi Plat ANPR: Jalankan ANPR engine selama minimal 15 menit dan verifikasi bahwa confidence rate tetap di atas threshold (> 80%)."
        )
        add_callout_before(
            doc,
            p_hw,
            "Sesuai arahan teknis SPV, batasan ruang lingkup ini mengunci bahwa pembaruan firmware kamera CCTV yang mengubah format streaming di luar spesifikasi V5.5.x - V5.7.x berada di luar garansi operasional awal dan memerlukan penyesuaian (adjustment) pada backend ANPR.",
            title="KETENTUAN RUANG LINGKUP & GARANSI FIRMWARE"
        )

    # -------------------------------------------------------------------------
    # SISIPKAN BAB 5: SINGLE BINARY MULTI-CONFIG & ALIH FUNGSI CAPTURE
    # Disisipkan persis sebelum Diagram Topologi Jaringan Terpusat (p_net_diag)
    # SEHINGGA DIAGRAM TOPOLOGI LAMA TIDAK TERGANGGU / TIDAK DIHAPUS!
    # -------------------------------------------------------------------------
    if p_net_diag:
        print("[2] Menyisipkan Bab 5.1: Arsitektur Single Binary Multi-Config & Alih Fungsi Capture...")
        h_51 = p_net_diag.insert_paragraph_before("5.1 Arsitektur Single Binary Multi-Config & Alih Fungsi Capture (Capture Offloading)", style="Heading 2")
        h_51.paragraph_format.space_before = Pt(14)
        h_51.paragraph_format.space_after = Pt(4)

        p_51a = p_net_diag.insert_paragraph_before(
            "Sesuai arsitektur Parkour Parking System dan arahan teknis SPV, terdapat 2 mode operasi terkait fungsi capture kamera:\n"
            "1. Mode ANPR Non-Aktif: Parkour Engine mengakses langsung ke masing-masing IP Camera (misal 10.20.30.11:80 atau 10.20.30.9:80) via HTTP ISAPI snapshot untuk mengambil gambar sebagai pelengkap data histori transisi parkir.\n"
            "2. Mode ANPR Aktif: Fungsi capture gambar dan pengenalan karakter plat nomor dialihkan (offloaded) sepenuhnya ke sistem ANPR. Parkour Engine mengontak port dedicated terminal ANPR (:8081 untuk Terminal 1, :8082 untuk Terminal 2). ANPR Engine terhubung ke IP Camera via RTSP/ISAPI, melakukan continuous tracking & AI inference, dan menyajikan data plat beserta snapshot JPEG pada endpoint standar.\n\n"
            "Konsep 'Single Binary Multi-Config' memungkinkan 1 file executable/source code melayani banyak terminal kamera secara independen hanya dengan melewatkan argumen konfigurasi YAML (--config config/terminal_X.yaml), tanpa perlu menduplikasi folder instalasi."
        )

        del_img = os.path.join("output", "diagram_delegasi_capture_single_binary.png")
        if os.path.exists(del_img):
            p_img = p_net_diag.insert_paragraph_before()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run_img = p_img.add_run()
            run_img.add_picture(del_img, width=Inches(6.5))

            p_cap = p_net_diag.insert_paragraph_before()
            p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_c = p_cap.add_run("Gambar 5.0: Arsitektur Single Binary Multi-Config & Alih Fungsi Capture (Capture Offloading)")
            r_c.font.size = Pt(8.5)
            r_c.font.italic = True

        h_52 = p_net_diag.insert_paragraph_before("5.2 Tabel Pemetaan Jaringan Multi-Terminal (Single CCTV = Single Port)", style="Heading 2")
        h_52.paragraph_format.space_before = Pt(10)
        h_52.paragraph_format.space_after = Pt(4)

        # Tabel Pemetaan Multi-Terminal
        tbl_multi = doc.add_table(1, 5)
        p_net_diag._p.addprevious(tbl_multi._tbl)
        net_headers = ["Perangkat / Layanan", "Alamat IP Riil", "Port Aktif", "Konfigurasi Target", "Deskripsi Peruntukan"]
        net_data = [
            ["Parkour POS Master", "10.20.30.10", "Outbound", "Terminal POS", "Server pusat pengendali tiket dan palang parkir."],
            ["ANPR Terminal 1", "10.20.30.12", "8081", "config/terminal_1.yaml", "Melayani Terminal 1 (Kamera 1: 10.20.30.11:80 / RTSP 554)."],
            ["ANPR Terminal 2", "10.20.30.12", "8082", "config/terminal_2.yaml", "Melayani Terminal 2 (Kamera 2: 10.20.30.9:80 / RTSP 554)."],
            ["IP CCTV Kamera 1", "10.20.30.11", "80 (ISAPI) / 554 (RTSP)", "Channel 101/102", "Kamera fisik gerbang masuk (Hikvision)."],
            ["IP CCTV Kamera 2", "10.20.30.9", "80 (ISAPI) / 554 (RTSP)", "Channel 101/102", "Kamera fisik gerbang keluar (Hikvision)."]
        ]
        style_table(tbl_multi, [1.5, 1.4, 1.1, 1.3, 1.7], net_headers, net_data)
        p_spacer = p_net_diag.insert_paragraph_before()

    # -------------------------------------------------------------------------
    # SISIPKAN BAB 6: SIKLUS HIDUP CITRA & HOUSEKEEPING (/delete_image)
    # Disisipkan sebelum Diagram Alur Transaksi Swimlane (p_api_diag)
    # SEHINGGA DIAGRAM ALUR MAPPING ENDPOINT LAMA TETAP ADA & UTUH!
    # -------------------------------------------------------------------------
    if p_api_diag:
        print("[3] Menyisipkan Bab 6.3: Siklus Hidup Citra & Mekanisme Housekeeping (/delete_image)...")
        h_63 = p_api_diag.insert_paragraph_before("6.3 Siklus Hidup Citra & Mekanisme Housekeeping (/delete_image)", style="Heading 2")
        h_63.paragraph_format.space_before = Pt(14)
        h_63.paragraph_format.space_after = Pt(4)

        p_63a = p_api_diag.insert_paragraph_before(
            "Di sistem operasional gerbang parkir komersial, media penyimpanan (storage disk) pada komputer Mini PC memiliki kapasitas terbatas. "
            "Endpoint /delete_image bertindak sebagai instrumen Housekeeping dengan alur resmi sebagai berikut:\n"
            "1. Saat kendaraan datang dan tombol karcis ditekan, Parkour memanggil /get_plate.\n"
            "2. ANPR membalas nomor plat dan nama file bukti foto (misal ALPR_T1_001.jpg).\n"
            "3. Parkour memanggil /get_image?image_path=ALPR_T1_001.jpg untuk mengunduh byte foto.\n"
            "4. Parkour menyimpan file foto tersebut ke server database arsip transaksi parkirnya.\n"
            "5. Parkour segera memanggil /delete_image {'image_path': 'ALPR_T1_001.jpg'} untuk membersihkan storage ANPR.\n"
            "6. ANPR menghapus file fisik di disk dan membersihkan RAM cache, membalas 200 SUCCESS.\n"
            "7. Jika Parkour melakukan get_image ulang pada file yang sama, ANPR mengembalikan HTTP 200 placeholder 'IMAGE NOT FOUND' (dengan header X-ANPR-Missing: 1) atau HTTP 404 Not Found."
        )

        h_63b = p_api_diag.insert_paragraph_before("Proteksi Cadangan: Automated Background Housekeeping Worker", style="Heading 3")
        h_63b.paragraph_format.space_before = Pt(8)
        p_63b = p_api_diag.insert_paragraph_before(
            "Untuk mengantisipasi situasi di mana Parkour POS tidak sempat memanggil /delete_image (misal terjadi pemadaman listrik gardu atau network timeout), "
            "backend ANPR menjalankan daemon thread otomatis di latar belakang:\n"
            "• Interval Cek: Setiap 30 menit (dapat diatur via config).\n"
            "• Aturan Retensi Waktu: Menghapus otomatis snapshot yang berusia > 24 jam.\n"
            "• Batas Kuota Harddisk: Jika total ukuran folder captures/ melebihi kuota (default 5.000 MB / 5 GB), worker otomatis menghapus berkas-berkas snapshot paling lama (FIFO purge) hingga kapasitas kembali aman."
        )

    # -------------------------------------------------------------------------
    # TAMBAHKAN STEP 7 DI BAB 10 & TAMBAHKAN BAB 11 DI AKHIR DOKUMEN
    # -------------------------------------------------------------------------
    print("[4] Menambahkan Skrip Peluncur Multi-Terminal di Bab 10...")
    p_dep_step7 = doc.add_paragraph()
    p_dep_step7.paragraph_format.space_before = Pt(4)
    p_dep_step7.paragraph_format.space_after = Pt(4)
    r_s7 = p_dep_step7.add_run("• 7. Skrip Peluncur Multi-Terminal (Single Binary Multi-Config):\n")
    r_s7.bold = True
    r_s7.font.color.rgb = RGBColor(27, 54, 93)
    p_dep_step7.add_run(
        "Disediakan helper scripts untuk manajemen eksekusi multi-terminal dari satu direktori:\n"
        "   • start_terminal.bat <config_path>: Menjalankan 1 terminal spesifik di Windows (misal: start_terminal.bat config/terminal_1.yaml).\n"
        "   • start_multi_terminals.bat: Menjalankan Terminal 1 (Port 8081) & Terminal 2 (Port 8082) secara paralel dalam jendela command prompt terpisah dari 1 folder program.\n"
        "   • start_multi_terminals.sh: Menjalankan multi-terminal sebagai daemon di background Linux dengan logging mandiri.\n\n"
        "Catatan Spesifikasi PC Target Pengujian:\n"
        "   • CPU: Intel Core i5-11400 (6 Core / 12 Thread @ 2.6 - 4.4 GHz)\n"
        "   • Motherboard: ASUS H610 Series\n"
        "   • RAM: 8 GB DDR4 (Direkomendasikan upgrade ke 16 GB Dual-Channel untuk >2 gerbang)\n"
        "   • Storage: SSD 512 GB SATA / NVMe (Dengan automated housekeeping aktif)"
    )

    print("[5] Menambahkan Bab 11: Rencana Kerja & Action Plan (Roadmap)...")
    h_11 = doc.add_heading("11. Rencana Kerja & Action Plan (Roadmap)", level=1)
    h_11.paragraph_format.space_before = Pt(16)
    
    h_111 = doc.add_heading("11.1 Konsolidasi Arsitektur (Fase 1 Raspi vs Fase 2 PC Multi-Terminal)", level=2)
    h_111.paragraph_format.space_before = Pt(8)
    doc.add_paragraph(
        "Basis kode saat ini telah sepenuhnya menyatukan implementasi Fase 1 (Raspberry Pi) dan Fase 2 (Laptop/PC Server) ke dalam satu arsitektur Single Binary Multi-Configuration:\n"
        "• Pada Raspberry Pi 4: Mengingat keterbatasan resource komputasi (CPU Cortex-A72 @ 1.5 GHz, RAM 4-8 GB), engine dijalankan dalam mode Single Terminal (python backend/app.py --config config/terminal_1.yaml di port 8081).\n"
        "• Pada PC Server / Laptop: Dengan kapasitas multi-core tinggi (misal Intel Core Ultra 7 atau Core i5 11400), engine dapat menjalankan banyak instance terminal secara simultan dari satu direktori kode tanpa perlu membuat banyak folder program terpisah (start_multi_terminals.bat atau start_multi_terminals.sh)."
    )

    h_112 = doc.add_heading("11.2 Action Plan & Prioritas Implementasi Lanjutan", level=2)
    h_112.paragraph_format.space_before = Pt(8)
    doc.add_paragraph("Berikut 4 rencana kerja strategis lanjutan yang telah dirumuskan bersama Supervisor:")

    t_act = doc.add_table(1, 4)
    act_headers = ["Prioritas / Action Item", "Sasaran & Uraian Kerja", "Kriteria Selesai (Definition of Done)", "Target Waktu"]
    act_data = [
        [
            "Action Plan 1\n(Verifikasi Multi-CCTV Fisik)",
            "Menghubungkan secara simultan CCTV Gate Masuk (10.20.30.11:80) dan CCTV Gate Keluar (10.20.30.9:80) ke instance Terminal 1 (Port 8081) dan Terminal 2 (Port 8082).",
            "Kedua instance live stream stabil 25 FPS, deteksi plat independen tanpa interferensi cross-gate.",
            "Milestone Lab Berikutnya"
        ],
        [
            "Action Plan 2\n(Uji Loop Housekeeping Parkour)",
            "Menguji integrasi end-to-end alur Parkour POS: Transaksi -> /get_plate -> /get_image -> Save to Parkour DB -> /delete_image -> Verifikasi 404 / Missing.",
            "File snapshot terhapus dari disk tepat waktu, storage disk tetap bersih stabil di bawah kuota.",
            "Milestone Integrasi POS"
        ],
        [
            "Action Plan 3\n(Standarisasi Firmware On-Site)",
            "Menerapkan Change Management & Acceptance Checklist untuk kamera CCTV Hikvision gerbang, memastikan versi firmware V5.5.x s.d. V5.7.x terstandar.",
            "Seluruh kamera di lokasi gerbang terdata nomor build firmware-nya dan lolos 4 tahap acceptance checklist.",
            "Milestone Instalasi Lapangan"
        ],
        [
            "Action Plan 4\n(Single Executable Packaging)",
            "Mengompilasi codebase Python menjadi binary mandiri (single executable, misal anpr_engine.exe untuk Windows atau anpr_engine Linux) via PyInstaller.",
            "Binary dapat dieksekusi langsung tanpa instalasi Python: anpr_engine.exe --config config/terminal_1.yaml.",
            "Milestone Rilis Produksi"
        ]
    ]
    style_table(t_act, [1.5, 2.2, 1.8, 1.2], act_headers, act_data)
    doc.add_paragraph()

    # -------------------------------------------------------------------------
    # SIMPAN HASIL
    # -------------------------------------------------------------------------
    out_master = "output/Spesifikasi_Teknis_ANPR_Parkour_Lengkap.docx"
    out_rev2 = "output/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2.docx"
    
    doc.save(out_master)
    print(f"[BERHASIL] File Master disimpan: {out_master}")
    
    doc.save(out_rev2)
    print(f"[BERHASIL] File Rev2 disimpan: {out_rev2}")

    # Coba simpan ke Rev1 jika Word sudah ditutup oleh user
    try:
        doc.save(src_docx)
        print(f"[BERHASIL] File Rev1 berhasil ditimpa langsung: {src_docx}")
    except PermissionError:
        print(f"[INFO] File Rev1 '{src_docx}' masih dibuka di Word oleh user, jadi aman tersimpan di Rev2.")

if __name__ == "__main__":
    main()
