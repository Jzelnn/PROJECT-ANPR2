"""
tools/generate_diagrams.py
Menghasilkan 2 diagram alur visual beresolusi tinggi (300 DPI):
1. output/diagram_flow_mapping_endpoint.png:
   Diagram alur interaksi (Sequence / Swimlane Flowchart) pemetaan endpoint antara
   Kendaraan, Kamera CCTV, Backend ANPR, dan Parkour POS Dispenser.
2. output/diagram_topologi_multi_port.png:
   Diagram arsitektur jaringan pemisahan multi-port (Port 5000 IN, Port 5001 OUT, Port 5050 UI).
"""
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches

# Pastikan output folder ada
os.makedirs("output", exist_ok=True)

def generate_flow_mapping_diagram():
    fig, ax = plt.subplots(figsize=(14, 9), dpi=300)
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 10)
    ax.axis('off')
    
    # Warna Palet Profesional
    C_HEADER = '#1B365D'
    C_COL_BG = '#F8FAFC'
    C_VEHICLE = '#475569'
    C_CCTV = '#0D9488'
    C_ANPR = '#2563EB'
    C_PARKOUR = '#D97706'
    C_ARROW = '#334155'
    
    # Judul Diagram
    ax.text(7, 9.6, "DIAGRAM ALUR TRANSAKSI & PEMETAAN ENDPOINT API (ALPR KIT 2.9)", 
            ha='center', va='center', fontsize=15, fontweight='bold', color=C_HEADER)
    ax.text(7, 9.25, "Pemetaan Interaksi: Pengemudi -> CCTV -> AI ANPR Backend -> Aplikasi Parkour POS", 
            ha='center', va='center', fontsize=10.5, fontstyle='italic', color='#64748B')
    
    # 4 Kolom Aktor (Swimlane Headers)
    cols = [
        ("1. KENDARAAN / DRIVER", 1.8, C_VEHICLE),
        ("2. KAMERA & HARDWARE", 5.2, C_CCTV),
        ("3. AI ANPR ENGINE", 8.8, C_ANPR),
        ("4. PARKOUR POS / TIKET", 12.2, C_PARKOUR)
    ]
    
    for title, x_c, color in cols:
        # Background swimlane column
        bg = patches.Rectangle((x_c - 1.5, 0.4), 3.0, 8.4, facecolor=C_COL_BG, edgecolor='#E2E8F0', linewidth=1.5, linestyle='--', zorder=1)
        ax.add_patch(bg)
        # Header box
        hdr = patches.FancyBboxPatch((x_c - 1.45, 8.2), 2.9, 0.55, boxstyle="round,pad=0.08", 
                                    facecolor=color, edgecolor='none', zorder=2)
        ax.add_patch(hdr)
        ax.text(x_c, 8.47, title, ha='center', va='center', fontsize=9.5, fontweight='bold', color='white', zorder=3)

    # Box Helper Function
    def draw_box(x, y, w, h, text, subtext="", color="#2563EB", shape="round,pad=0.1", fontsize=8.5):
        box = patches.FancyBboxPatch((x - w/2, y - h/2), w, h, boxstyle=shape,
                                     facecolor='white', edgecolor=color, linewidth=1.8, zorder=3)
        ax.add_patch(box)
        # Fill soft color
        fill = patches.FancyBboxPatch((x - w/2, y - h/2), w, h, boxstyle=shape,
                                      facecolor=color, alpha=0.08, edgecolor='none', zorder=2)
        ax.add_patch(fill)
        if subtext:
            ax.text(x, y + 0.1, text, ha='center', va='center', fontsize=fontsize, fontweight='bold', color=color, zorder=4)
            ax.text(x, y - 0.16, subtext, ha='center', va='center', fontsize=7.5, fontstyle='italic', color='#64748B', zorder=4)
        else:
            ax.text(x, y, text, ha='center', va='center', fontsize=fontsize, fontweight='bold', color=color, zorder=4)

    # Arrow Helper Function
    def draw_arrow(x1, y1, x2, y2, label="", color=C_ARROW, rad=0.0, label_offset=(0, 0.15)):
        connectionstyle = f"arc3,rad={rad}" if rad != 0 else "arc3,rad=0"
        arrow = patches.FancyArrowPatch((x1, y1), (x2, y2),
                                         connectionstyle=connectionstyle,
                                         arrowstyle='-|>,head_length=6,head_width=4',
                                         linewidth=1.6, color=color, zorder=4)
        ax.add_patch(arrow)
        if label:
            mx, my = (x1 + x2) / 2 + label_offset[0], (y1 + y2) / 2 + label_offset[1]
            ax.text(mx, my, label, ha='center', va='center', fontsize=8, fontweight='bold', 
                    color=color, bbox=dict(boxstyle='round,pad=0.18', facecolor='white', edgecolor='#CBD5E1', lw=0.8), zorder=5)

    # LANGKAH-LANGKAH ALUR (STEP 1 s.d. 8)
    
    # 1. Mobil Datang & CCTV Stream
    draw_box(1.8, 7.5, 2.5, 0.65, "Kendaraan Masuk", "Mendekati Gerbang (< 10m)", color=C_VEHICLE)
    draw_box(5.2, 7.5, 2.5, 0.65, "IP Camera CCTV", "Aliran Video RTSP (10-15 FPS)", color=C_CCTV)
    draw_arrow(3.05, 7.5, 3.95, 7.5, "Sorot Kamera", color=C_CCTV)
    
    # 2. CCTV ke ANPR Stream Worker
    draw_box(8.8, 7.5, 2.7, 0.7, "Background Stream Worker", "YOLO Detect -> OCR Ensemble", color=C_ANPR)
    draw_arrow(6.45, 7.5, 7.45, 7.5, "RTSP Feed Port 554", color=C_CCTV)
    
    # 3. Kunci di Memori RAM
    draw_box(8.8, 6.2, 2.7, 0.65, "Konfirmasi di RAM", "Plat Terkunci di Buffer Cepat", color=C_ANPR)
    draw_arrow(8.8, 7.15, 8.8, 6.55, "Konfirmasi Temporal", color=C_ANPR)

    # 4. Pengemudi Tekan Tombol
    draw_box(1.8, 5.0, 2.5, 0.65, "Pengemudi Tekan Tombol", "Tekan Tombol Tiket Dispenser", color=C_VEHICLE)
    draw_box(12.2, 5.0, 2.6, 0.65, "Parkour POS Dispenser", "Mendeteksi Pushbutton Event", color=C_PARKOUR)
    draw_arrow(3.05, 5.0, 10.9, 5.0, "Trigger Tombol Tiket", color=C_PARKOUR)

    # 5. Request GET /get_plate
    draw_box(8.8, 4.0, 2.7, 0.7, "Handler /get_plate", "Evaluasi Kontrak C1 - C8", color=C_ANPR)
    draw_arrow(12.2, 4.65, 8.8, 4.35, "GET /get_plate (Port 5000/5001)", color=C_PARKOUR, rad=0.08, label_offset=(0, 0.2))

    # 6. Response JSON Plat (< 25 ms)
    draw_box(12.2, 3.1, 2.6, 0.65, "Terima JSON ALPR 2.9", "Nomor Plat & Path Foto Baru", color=C_PARKOUR)
    draw_arrow(8.8, 3.65, 12.2, 3.45, "Respon JSON Plat (~24 ms / Fast-Live)", color=C_ANPR, rad=0.08, label_offset=(0, -0.2))

    # 7. Request Foto /get_image & Cetak Tiket
    draw_box(12.2, 1.8, 2.6, 0.65, "Cetak Tiket Barcode", "Print Nomor Plat di Kertas Tiket", color=C_PARKOUR)
    draw_arrow(12.2, 2.75, 12.2, 2.15, "Download /get_image", color=C_PARKOUR)

    # 8. Hapus Foto (POST /delete_image) & Buka Palang
    draw_box(5.2, 1.8, 2.5, 0.65, "Relay Barrier Gate", "Palang Parkir Terbuka", color=C_CCTV)
    draw_arrow(10.9, 1.8, 6.45, 1.8, "Trigger Relay Buka Palang", color=C_CCTV)
    
    draw_arrow(12.2, 1.45, 8.8, 1.0, "POST /delete_image (C7)", color='#64748B', rad=-0.12, label_offset=(0, -0.2))
    draw_box(8.8, 0.9, 2.7, 0.55, "Hapus File di Disk", "Memori RAM Tetap Aman", color='#64748B')
    
    draw_box(1.8, 1.8, 2.5, 0.65, "Mobil Lewat Gerbang", "Transaksi Selesai", color=C_VEHICLE)
    draw_arrow(3.95, 1.8, 3.05, 1.8, "Kendaraan Melintas", color=C_VEHICLE)

    plt.tight_layout()
    out_path = os.path.join("output", "diagram_flow_mapping_endpoint.png")
    plt.savefig(out_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Diagram Flow Mapping dibuat di: {out_path}")
    return out_path


def generate_topology_diagram():
    fig, ax = plt.subplots(figsize=(14, 8), dpi=300)
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 8.5)
    ax.axis('off')
    
    C_HEADER = '#1B365D'
    C_LAN = '#0284C7'
    C_SERVER = '#1E293B'
    C_GATE_IN = '#059669'
    C_GATE_OUT = '#D97706'
    
    # Judul
    ax.text(7, 8.1, "TOPOLOGI JARINGAN & PEMETAAN SINGLE BINARY MULTI-CONFIG ANPR", 
            ha='center', va='center', fontsize=15, fontweight='bold', color=C_HEADER)
    ax.text(7, 7.75, "Pemisahan Proses Mandiri: Terminal 1 (Port 5000 / Masuk) & Terminal 2 (Port 5001 / Keluar)", 
            ha='center', va='center', fontsize=10, fontstyle='italic', color='#64748B')
    
    # 1. KOTAK SWITCH LAN PUSAT
    switch_box = patches.FancyBboxPatch((5.3, 3.3), 3.4, 3.4, boxstyle="round,pad=0.15",
                                        facecolor='#F0F9FF', edgecolor=C_LAN, linewidth=2.5)
    ax.add_patch(switch_box)
    ax.text(7, 6.4, "JARINGAN LOKAL (OFFLINE LAN)", ha='center', va='center', fontsize=11, fontweight='bold', color=C_LAN)
    ax.text(7, 6.1, "Subnet: 192.168.110.0/24 (Tanpa Internet)", ha='center', va='center', fontsize=8.5, color='#475569')
    
    # Icon Switch LAN
    s_hub = patches.Rectangle((5.8, 4.4), 2.4, 1.2, facecolor=C_LAN, edgecolor='none', zorder=2)
    ax.add_patch(s_hub)
    ax.text(7, 5.0, "SWITCH HUB GIGABIT", ha='center', va='center', fontsize=9.5, fontweight='bold', color='white', zorder=3)
    ax.text(7, 4.7, "1000 Mbps RJ-45", ha='center', va='center', fontsize=8, color='#BAE6FD', zorder=3)

    # 2. KOMPUTER AI SERVER (TENGAH BAWAH)
    srv_box = patches.FancyBboxPatch((4.7, 0.4), 4.6, 2.3, boxstyle="round,pad=0.15",
                                     facecolor='#F8FAFC', edgecolor=C_SERVER, linewidth=2.5)
    ax.add_patch(srv_box)
    ax.text(7, 2.35, "KOMPUTER SERVER ANPR (SINGLE BINARY)", ha='center', va='center', fontsize=10.5, fontweight='bold', color=C_SERVER)
    ax.text(7, 2.05, "IP Server: 192.168.110.7 (Multi-Instance Terisolasi)", ha='center', va='center', fontsize=8.2, color='#64748B')
    
    # 2 Port Instance di dalam Server
    ports = [
        ("TERMINAL 1 (PORT 5000)", "Config: terminal_1.yaml\nStorage: output/terminal_1", C_GATE_IN, 5.85),
        ("TERMINAL 2 (PORT 5001)", "Config: terminal_2.yaml\nStorage: output/terminal_2", C_GATE_OUT, 8.15)
    ]
    for p_name, p_desc, col, px in ports:
        pb = patches.FancyBboxPatch((px - 1.05, 0.65), 2.1, 1.15, boxstyle="round,pad=0.05",
                                    facecolor='white', edgecolor=col, linewidth=1.5)
        ax.add_patch(pb)
        ax.text(px, 1.45, p_name, ha='center', va='center', fontsize=7.5, fontweight='bold', color=col)
        ax.text(px, 1.0, p_desc, ha='center', va='center', fontsize=6.5, color='#475569')

    # Garis Server ke Switch
    ax.annotate("", xy=(7, 4.4), xytext=(7, 2.7),
                arrowprops=dict(arrowstyle="<->", color=C_LAN, lw=2.5))
    ax.text(7.6, 3.5, "Kabel UTP Cat6\n1 Gbps", ha='left', va='center', fontsize=7.5, color='#475569')

    # 3. KIRI: GATE MASUK (GATE IN)
    in_box = patches.FancyBboxPatch((0.5, 1.5), 3.8, 5.2, boxstyle="round,pad=0.15",
                                    facecolor='#ECFDF5', edgecolor=C_GATE_IN, linewidth=2.0)
    ax.add_patch(in_box)
    ax.text(2.4, 6.35, "GARDU MASUK (TERMINAL 1)", ha='center', va='center', fontsize=11, fontweight='bold', color=C_GATE_IN)
    
    # CCTV Masuk
    c_in = patches.FancyBboxPatch((0.8, 4.5), 3.2, 1.4, boxstyle="round,pad=0.08", facecolor='white', edgecolor=C_GATE_IN, lw=1.5)
    ax.add_patch(c_in)
    ax.text(2.4, 5.5, "IP CCTV Masuk (Hikvision)", ha='center', va='center', fontsize=9, fontweight='bold', color=C_GATE_IN)
    ax.text(2.4, 5.15, "rtsp://admin:***@192.168.110.64:554/...\nResolusi: 1080p @ 25 FPS", ha='center', va='center', fontsize=7.3, color='#475569')

    # Dispenser Tiket Masuk
    d_in = patches.FancyBboxPatch((0.8, 2.0), 3.2, 2.0, boxstyle="round,pad=0.08", facecolor='white', edgecolor=C_GATE_IN, lw=1.5)
    ax.add_patch(d_in)
    ax.text(2.4, 3.6, "Dispenser Tiket Masuk", ha='center', va='center', fontsize=9, fontweight='bold', color=C_GATE_IN)
    ax.text(2.4, 3.1, "Parkour POS Client Masuk\nTarget API:\nhttp://192.168.110.7:5000/get_plate", ha='center', va='center', fontsize=7.5, color='#334155')

    # Garis Gate IN ke Switch
    ax.annotate("", xy=(5.3, 5.0), xytext=(4.3, 5.0), arrowprops=dict(arrowstyle="<->", color=C_GATE_IN, lw=2.0))
    ax.text(4.8, 5.3, "RTSP Feed", ha='center', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_IN)
    
    ax.annotate("", xy=(5.3, 4.0), xytext=(4.3, 3.0), arrowprops=dict(arrowstyle="<->", color=C_GATE_IN, lw=2.0))
    ax.text(4.8, 3.3, "REST API\n(Port 5000)", ha='center', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_IN)

    # 4. KANAN: GATE KELUAR (GATE OUT)
    out_box = patches.FancyBboxPatch((9.7, 1.5), 3.8, 5.2, boxstyle="round,pad=0.15",
                                     facecolor='#FFFBEB', edgecolor=C_GATE_OUT, linewidth=2.0)
    ax.add_patch(out_box)
    ax.text(11.6, 6.35, "GARDU KELUAR (TERMINAL 2)", ha='center', va='center', fontsize=11, fontweight='bold', color=C_GATE_OUT)
    
    # CCTV Keluar
    c_out = patches.FancyBboxPatch((10.0, 4.5), 3.2, 1.4, boxstyle="round,pad=0.08", facecolor='white', edgecolor=C_GATE_OUT, lw=1.5)
    ax.add_patch(c_out)
    ax.text(11.6, 5.5, "IP CCTV Keluar (Hikvision)", ha='center', va='center', fontsize=9, fontweight='bold', color=C_GATE_OUT)
    ax.text(11.6, 5.15, "rtsp://userserver:***@192.168.110.8:554/...\nResolusi: 1080p @ 25 FPS", ha='center', va='center', fontsize=7.3, color='#475569')

    # Komputer Kasir Keluar
    d_out = patches.FancyBboxPatch((10.0, 2.0), 3.2, 2.0, boxstyle="round,pad=0.08", facecolor='white', edgecolor=C_GATE_OUT, lw=1.5)
    ax.add_patch(d_out)
    ax.text(11.6, 3.6, "Komputer Kasir Keluar", ha='center', va='center', fontsize=9, fontweight='bold', color=C_GATE_OUT)
    ax.text(11.6, 3.1, "Parkour POS Client Keluar\nTarget API:\nhttp://192.168.110.7:5001/get_plate", ha='center', va='center', fontsize=7.5, color='#334155')

    # Garis Gate OUT ke Switch
    ax.annotate("", xy=(8.7, 5.0), xytext=(9.7, 5.0), arrowprops=dict(arrowstyle="<->", color=C_GATE_OUT, lw=2.0))
    ax.text(9.2, 5.3, "RTSP Feed", ha='center', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_OUT)

    ax.annotate("", xy=(8.7, 4.0), xytext=(9.7, 3.0), arrowprops=dict(arrowstyle="<->", color=C_GATE_OUT, lw=2.0))
    ax.text(9.2, 3.3, "REST API\n(Port 5001)", ha='center', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_OUT)

    plt.tight_layout()
    top_path = os.path.join("output", "diagram_topologi_multi_port.png")
    plt.savefig(top_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Diagram Topologi Multi-Port dibuat di: {top_path}")
    return top_path


def generate_fase1_raspi_diagram():
    fig, ax = plt.subplots(figsize=(15, 8.2), dpi=300)
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 8.2)
    ax.axis('off')

    C_HEADER = '#1B365D'
    C_LAN = '#0284C7'
    C_GATE_IN = '#059669'
    C_GATE_OUT = '#D97706'
    C_RASPI = '#C51A4A'    # Official Raspberry Pi Raspberry Red

    # Judul Diagram
    ax.text(7.5, 7.8, "TOPOLOGI & PEMETAAN ENDPOINT FASE 1 (SISTEM LAMA: RASPBERRY PI PER GERBANG)",
            ha='center', va='center', fontsize=14.5, fontweight='bold', color=C_HEADER)
    ax.text(7.5, 7.42, "Arsitektur Desentralisasi: 1 Board Raspberry Pi 4 Dedicated per Gardu Parkir (Port 5000 di Tiap IP Lokal)",
            ha='center', va='center', fontsize=10, fontstyle='italic', color='#64748B')

    # Helper function box
    def draw_card(x, y, w, h, title, subtitle="", border_col="#0284C7", bg_col="#FFFFFF", lw=1.8, title_col=None, z=2):
        if title_col is None:
            title_col = border_col
        box = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08",
                                     facecolor=bg_col, edgecolor=border_col, linewidth=lw, zorder=z)
        ax.add_patch(box)
        if title:
            ax.text(x + w/2, y + h - 0.25, title, ha='center', va='center', fontsize=9.5, fontweight='bold', color=title_col, zorder=z+1)
        if subtitle:
            ax.text(x + w/2, y + (h - 0.25)/2, subtitle, ha='center', va='center', fontsize=8, color='#334155', zorder=z+1)

    # -----------------------------------------------------------------
    # 1. GARDU MASUK (KIRI) - FASE 1
    # -----------------------------------------------------------------
    outer_in = patches.FancyBboxPatch((0.5, 0.4), 4.3, 6.6, boxstyle="round,pad=0.12",
                                      facecolor='#F0FDF4', edgecolor=C_GATE_IN, linewidth=2.2)
    ax.add_patch(outer_in)
    ax.text(2.65, 6.7, "GARDU MASUK (GATE IN) - FASE 1", ha='center', va='center', fontsize=11, fontweight='bold', color=C_GATE_IN)

    # CCTV Masuk
    draw_card(0.8, 5.05, 3.7, 1.25, "IP CCTV Masuk (RTSP)",
              "rtsp://192.168.1.101:554/stream1\nResolusi: 1080p @ 15 FPS (H.264)\nAliran Video RTSP Koridor Masuk",
              border_col=C_GATE_IN, bg_col='white')

    # Raspberry Pi Masuk
    draw_card(0.8, 2.45, 3.7, 2.25, "Raspberry Pi 4 Model B (Masuk)",
              "IP: 192.168.1.10 | OS: Raspberry Pi OS (Linux)\nCPU: Broadcom BCM2711 4-Core ARM Cortex-A72 @ 1.5GHz\nService: Local ALPR Kit Flask (Port 5000)\n• GET /get_plate  • GET /get_image  • POST /delete_image\nKontrol: GPIO Pin Relay Palang Parkir",
              border_col=C_RASPI, bg_col='#FFF1F2', lw=2.0, title_col=C_RASPI)

    # Dispenser Masuk
    draw_card(0.8, 0.7, 3.7, 1.4, "Dispenser Tiket (Parkour POS Masuk)",
              "IP: 192.168.1.50 | Pushbutton & Barcode Printer\nTarget API:\nhttp://192.168.1.10:5000/get_plate",
              border_col=C_GATE_IN, bg_col='white')

    # Panah dalam Gardu Masuk
    # CCTV ke RasPi
    ax.annotate("", xy=(2.65, 4.75), xytext=(2.65, 5.03),
                arrowprops=dict(arrowstyle="->", color=C_GATE_IN, lw=2.0))
    ax.text(3.4, 4.9, "RTSP Feed", ha='left', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_IN)

    # Dispenser ke RasPi (GET /get_plate)
    ax.annotate("", xy=(2.65, 2.43), xytext=(2.65, 2.12),
                arrowprops=dict(arrowstyle="->", color=C_RASPI, lw=2.0))
    ax.text(3.4, 2.28, "GET /get_plate", ha='left', va='center', fontsize=7.5, fontweight='bold', color=C_RASPI)

    # -----------------------------------------------------------------
    # 2. SWITCH HUB LAN (TENGAH)
    # -----------------------------------------------------------------
    switch_box = patches.FancyBboxPatch((5.4, 1.6), 4.2, 5.4, boxstyle="round,pad=0.15",
                                        facecolor='#F0F9FF', edgecolor=C_LAN, linewidth=2.2)
    ax.add_patch(switch_box)
    ax.text(7.5, 6.7, "JARINGAN LOKAL (OFFLINE LAN)", ha='center', va='center', fontsize=11, fontweight='bold', color=C_LAN)
    ax.text(7.5, 6.35, "Subnet: 192.168.1.0/24 (Tanpa Internet)", ha='center', va='center', fontsize=8.5, color='#475569')

    # Icon Switch
    sw_rect = patches.Rectangle((5.9, 4.0), 3.2, 1.9, facecolor=C_LAN, edgecolor='none', zorder=2)
    ax.add_patch(sw_rect)
    ax.text(7.5, 5.2, "SWITCH HUB GIGABIT", ha='center', va='center', fontsize=10.5, fontweight='bold', color='white', zorder=3)
    ax.text(7.5, 4.85, "8-Port Unmanaged Switch RJ-45", ha='center', va='center', fontsize=8, color='#BAE6FD', zorder=3)

    # Port Indicators
    for i in range(8):
        px = 6.2 + i * 0.36
        ax.add_patch(patches.Rectangle((px, 4.25), 0.24, 0.3, facecolor='#38BDF8', edgecolor='white', lw=0.6, zorder=3))

    ax.text(7.5, 2.7, "Desentralisasi Komunikasi:\nSetiap Gardu Menghubungi IP Raspberry Pi Masing-Masing\n(Port 5000 Mandiri per IP Board)\n\nKabel UTP Cat5e/Cat6 RJ-45",
            ha='center', va='center', fontsize=8, color='#334155', style='italic')

    # Garis Gardu Masuk ke Switch LAN
    ax.annotate("", xy=(5.4, 4.8), xytext=(4.8, 4.8), arrowprops=dict(arrowstyle="<->", color=C_LAN, lw=2.0))
    ax.text(5.1, 5.0, "Kabel UTP", ha='center', va='center', fontsize=7, color='#475569')

    # -----------------------------------------------------------------
    # 3. GARDU KELUAR (KANAN) - FASE 1
    # -----------------------------------------------------------------
    outer_out = patches.FancyBboxPatch((10.2, 0.4), 4.3, 6.6, boxstyle="round,pad=0.12",
                                       facecolor='#FFFBEB', edgecolor=C_GATE_OUT, linewidth=2.2)
    ax.add_patch(outer_out)
    ax.text(12.35, 6.7, "GARDU KELUAR (GATE OUT) - FASE 1", ha='center', va='center', fontsize=11, fontweight='bold', color=C_GATE_OUT)

    # CCTV Keluar
    draw_card(10.5, 5.05, 3.7, 1.25, "IP CCTV Keluar (RTSP)",
              "rtsp://192.168.1.102:554/stream1\nResolusi: 1080p @ 15 FPS (H.264)\nAliran Video RTSP Koridor Keluar",
              border_col=C_GATE_OUT, bg_col='white')

    # Raspberry Pi Keluar
    draw_card(10.5, 2.45, 3.7, 2.25, "Raspberry Pi 4 Model B (Keluar)",
              "IP: 192.168.1.11 | OS: Raspberry Pi OS (Linux)\nCPU: Broadcom BCM2711 4-Core ARM Cortex-A72 @ 1.5GHz\nService: Local ALPR Kit Flask (Port 5000)\n• GET /get_plate  • GET /get_image  • POST /delete_image\nUnit Board Ke-2 (Duplikasi Perangkat)",
              border_col=C_RASPI, bg_col='#FFF1F2', lw=2.0, title_col=C_RASPI)

    # Komputer Kasir Keluar
    draw_card(10.5, 0.7, 3.7, 1.4, "Komputer Kasir (Parkour POS Out)",
              "IP: 192.168.1.51 | Layar Kasir & Barcode Scanner\nTarget API:\nhttp://192.168.1.11:5000/get_plate",
              border_col=C_GATE_OUT, bg_col='white')

    # Panah dalam Gardu Keluar
    # CCTV ke RasPi
    ax.annotate("", xy=(12.35, 4.75), xytext=(12.35, 5.03),
                arrowprops=dict(arrowstyle="->", color=C_GATE_OUT, lw=2.0))
    ax.text(13.1, 4.9, "RTSP Feed", ha='left', va='center', fontsize=7.5, fontweight='bold', color=C_GATE_OUT)

    # Kasir ke RasPi (GET /get_plate)
    ax.annotate("", xy=(12.35, 2.43), xytext=(12.35, 2.12),
                arrowprops=dict(arrowstyle="->", color=C_RASPI, lw=2.0))
    ax.text(13.1, 2.28, "GET /get_plate", ha='left', va='center', fontsize=7.5, fontweight='bold', color=C_RASPI)

    # Garis Gardu Keluar ke Switch LAN
    ax.annotate("", xy=(9.6, 4.8), xytext=(10.2, 4.8), arrowprops=dict(arrowstyle="<->", color=C_LAN, lw=2.0))
    ax.text(9.9, 5.0, "Kabel UTP", ha='center', va='center', fontsize=7, color='#475569')

    plt.tight_layout()
    fase1_path = os.path.join("output", "diagram_topologi_fase1_raspi.png")
    plt.savefig(fase1_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Diagram Topologi FASE 1 (Raspberry Pi) dibuat di: {fase1_path}")
    return fase1_path


def generate_delegasi_capture_diagram():
    fig, ax = plt.subplots(figsize=(16, 11), dpi=300)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11)
    ax.axis('off')

    # Palet Warna Profesional
    C_HEADER = '#0F172A'
    C_OLD_BG = '#FFFBEB'
    C_OLD_BORDER = '#D97706'
    C_NEW_BG = '#F0F9FF'
    C_NEW_BORDER = '#2563EB'
    C_IN = '#059669'
    C_OUT = '#D97706'
    C_CAM = '#0D9488'
    C_DARK = '#1E293B'
    C_MUTED = '#475569'

    # -------------------------------------------------------------
    # JUDUL UTAMA
    # -------------------------------------------------------------
    ax.text(8.0, 10.55, "CARA KERJA ALIRAN DATA: SEBELUM VS SESUDAH MEMAKAI AI ANPR",
            ha='center', va='center', fontsize=15, fontweight='bold', color=C_HEADER)
    ax.text(8.0, 10.22, "Penjelasan Sederhana Alur Integrasi Parkour POS dengan Sistem ANPR Single Binary Multi-Config",
            ha='center', va='center', fontsize=10.5, fontstyle='italic', color='#64748B')

    def make_card(x, y, w, h, title, lines=[], border='#2563EB', bg='white', lw=1.8, title_col=None, title_size=10, text_size=8.5, title_bg=None):
        if title_col is None:
            title_col = border
        # Shadow / border box
        box = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.1",
                                     facecolor=bg, edgecolor=border, linewidth=lw, zorder=2)
        ax.add_patch(box)
        
        # Header banner if needed
        if title_bg:
            t_box = patches.FancyBboxPatch((x, y + h - 0.55), w, 0.55, boxstyle="round,pad=0.05",
                                           facecolor=title_bg, edgecolor='none', zorder=3)
            ax.add_patch(t_box)
            ax.text(x + w/2, y + h - 0.28, title, ha='center', va='center',
                    fontsize=title_size, fontweight='bold', color='white', zorder=4)
        else:
            ax.text(x + w/2, y + h - 0.35, title, ha='center', va='center',
                    fontsize=title_size, fontweight='bold', color=title_col, zorder=3)

        # Lines of text
        start_y = y + h - (0.85 if title_bg else 0.7)
        gap = (h - 0.9) / max(1, len(lines))
        for idx, line in enumerate(lines):
            cur_y = start_y - (idx * 0.38)
            ax.text(x + 0.25, cur_y, line, ha='left', va='center', fontsize=text_size, color='#334155', zorder=3)

    # =============================================================
    # 1. BAGIAN ATAS: SISTEM LAMA (SEBELUM ADA ANPR / MANUAL)
    # =============================================================
    panel_old = patches.FancyBboxPatch((0.5, 7.3), 15.0, 2.7, boxstyle="round,pad=0.15",
                                       facecolor=C_OLD_BG, edgecolor=C_OLD_BORDER, linewidth=2.0)
    ax.add_patch(panel_old)

    # Header Bagian Atas
    ax.text(0.9, 9.65, "1. SISTEM LAMA (TANPA ANPR / MANUAL)", fontsize=12, fontweight='bold', color='#B45309')
    ax.text(0.9, 9.35, "Parkour harus kontak langsung ke CCTV sendiri hanya untuk jepret foto. Plat nomor diketik manual oleh petugas.",
            fontsize=9.2, color='#78350F')

    # Kotak 1: Parkour POS
    make_card(1.0, 7.55, 4.2, 1.6, "KOMPUTER PARKOUR POS",
              lines=[
                  "• Pengendara tekan tombol tiket dispenser",
                  "• Parkour POS jepret foto langsung ke CCTV",
                  "• Catatan: Petugas harus ketik plat manual lewat keyboard!"
              ],
              border=C_OLD_BORDER, bg='white', lw=1.5, title_size=10, text_size=8.5)

    # Panah Jepret Langsung
    ax.annotate("", xy=(10.5, 8.65), xytext=(5.3, 8.65),
                arrowprops=dict(arrowstyle="->", color=C_OLD_BORDER, lw=2.2))
    ax.text(7.9, 8.85, "Jepret Foto Langsung Kamera 1 (HTTP :80)", ha='center', va='bottom',
            fontsize=8.5, fontweight='bold', color=C_OLD_BORDER)

    ax.annotate("", xy=(10.5, 7.95), xytext=(5.3, 7.95),
                arrowprops=dict(arrowstyle="->", color=C_OLD_BORDER, lw=2.2))
    ax.text(7.9, 7.7, "Jepret Foto Langsung Kamera 2 (HTTP :80)", ha='center', va='top',
            fontsize=8.5, fontweight='bold', color=C_OLD_BORDER)

    # Kotak 2: Kamera CCTV
    make_card(10.6, 7.55, 4.5, 1.6, "KAMERA CCTV GERBANG",
              lines=[
                  "• Kamera 1 (Masuk): IP 192.168.110.64",
                  "• Kamera 2 (Keluar): IP 192.168.110.8",
                  "• Hanya kirim foto mentah (tanpa baca huruf plat)"
              ],
              border=C_CAM, bg='white', lw=1.5, title_size=10, text_size=8.5)

    # =============================================================
    # 2. BAGIAN BAWAH: SISTEM BARU (DENGAN ANPR SINGLE BINARY / OTOMATIS)
    # =============================================================
    panel_new = patches.FancyBboxPatch((0.5, 0.4), 15.0, 6.6, boxstyle="round,pad=0.15",
                                       facecolor=C_NEW_BG, edgecolor=C_NEW_BORDER, linewidth=2.5)
    ax.add_patch(panel_new)

    # Header Bagian Bawah
    ax.text(0.9, 6.65, "2. SISTEM BARU (DENGAN ANPR SINGLE BINARY / OTOMATIS PENUH)", fontsize=12.5, fontweight='bold', color='#1D4ED8')
    ax.text(0.9, 6.35, "Parkour TIDAK PERLU kontak CCTV lagi. Tugas membaca plat dan jepret foto didelegasikan ke AI ANPR Engine.",
            fontsize=9.2, color='#1E40AF')

    # -----------------------------
    # KOLOM 1: PARKOUR POS / DISPENSER (KIRI)
    # -----------------------------
    make_card(1.0, 1.8, 3.8, 4.3, "PARKOUR POS / DISPENSER",
              lines=[
                  "Tugas Parkour Sangat Sederhana:",
                  "",
                  "1. Gate Masuk:",
                  "   Tembak: GET /get_plate",
                  "   Target: 192.168.110.7 : 5000",
                  "",
                  "2. Gate Keluar:",
                  "   Tembak: GET /get_plate",
                  "   Target: 192.168.110.7 : 5001",
                  "",
                  "3. Unduh Foto Bukti: /get_image",
                  "4. Hapus Foto Engine: /delete_image"
              ],
              border='#D97706', bg='white', lw=2.0, title_size=10.5, text_size=8.5, title_bg='#D97706')

    # -----------------------------
    # KOLOM 2: ANPR ENGINE HOST (TENGAH)
    # -----------------------------
    # Container Server
    srv_container = patches.FancyBboxPatch((5.4, 1.7), 5.5, 4.4, boxstyle="round,pad=0.1",
                                          facecolor='white', edgecolor=C_NEW_BORDER, linewidth=2.0, zorder=2)
    ax.add_patch(srv_container)
    ax.text(8.15, 5.85, "SERVER AI ANPR (1 PC SINGLE BINARY)", ha='center', va='center',
            fontsize=10.5, fontweight='bold', color=C_NEW_BORDER, zorder=3)
    ax.text(8.15, 5.58, "1 Komputer Server (192.168.110.7) Menjalankan 2 Gerbang Mandiri", ha='center', va='center',
            fontsize=8.0, color='#64748B', zorder=3)

    # Sub-kotak Terminal 1 (Gate Masuk)
    make_card(5.6, 3.75, 5.1, 1.65, "TERMINAL 1 (GATE MASUK)",
              lines=[
                  "• Port Listener: 5000 | Config: terminal_1.yaml",
                  "• AI otomatis baca plat dari Kamera 1",
                  "• Foto bukti tersimpan di: output/terminal_1/"
              ],
              border=C_IN, bg='#F0FDF4', lw=1.5, title_size=9.5, text_size=8.2, title_col=C_IN)

    # Sub-kotak Terminal 2 (Gate Keluar)
    make_card(5.6, 1.9, 5.1, 1.65, "TERMINAL 2 (GATE KELUAR)",
              lines=[
                  "• Port Listener: 5001 | Config: terminal_2.yaml",
                  "• AI otomatis baca plat dari Kamera 2",
                  "• Foto bukti tersimpan di: output/terminal_2/"
              ],
              border=C_OUT, bg='#FFFBEB', lw=1.5, title_size=9.5, text_size=8.2, title_col=C_OUT)

    # -----------------------------
    # KOLOM 3: KAMERA CCTV HIKVISION (KANAN)
    # -----------------------------
    make_card(11.5, 3.75, 3.6, 1.65, "KAMERA GATE MASUK",
              lines=[
                  "• Merek: Hikvision (Pintu Dev)",
                  "• IP: 192.168.110.64",
                  "• Port RTSP: 554 (Channel 101)",
                  "• Video lancar 25 FPS"
              ],
              border=C_CAM, bg='white', lw=1.5, title_size=9.5, text_size=8.2, title_col=C_CAM)

    make_card(11.5, 1.9, 3.6, 1.65, "KAMERA GATE KELUAR",
              lines=[
                  "• Merek: Hikvision (Pintu Keluar)",
                  "• IP: 192.168.110.8",
                  "• Port RTSP: 554 (Channel 101)",
                  "• Video lancar 25 FPS"
              ],
              border=C_CAM, bg='white', lw=1.5, title_size=9.5, text_size=8.2, title_col=C_CAM)

    # -----------------------------
    # PANAH ALUR DENGAN NOMOR LANGKAH (SANGAT MUDAH DIIKUTI)
    # -----------------------------
    # Langkah 1 & 3: Antara Parkour dan Terminal 1
    ax.annotate("", xy=(5.5, 4.6), xytext=(4.9, 4.6),
                arrowprops=dict(arrowstyle="->", color=C_IN, lw=2.2))
    ax.text(5.2, 4.8, "[Langkah 1]\nGET /get_plate\n(Port 5000)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_IN)

    ax.annotate("", xy=(4.9, 4.1), xytext=(5.5, 4.1),
                arrowprops=dict(arrowstyle="->", color=C_IN, lw=2.2))
    ax.text(5.2, 3.85, "[Langkah 3]\nKirim Plat: B 1810 BD\n+ Nama Foto Snapshot", ha='center', va='top',
            fontsize=7.2, fontweight='bold', color=C_IN)

    # Langkah 1 & 3: Antara Parkour dan Terminal 2
    ax.annotate("", xy=(5.5, 2.75), xytext=(4.9, 2.75),
                arrowprops=dict(arrowstyle="->", color=C_OUT, lw=2.2))
    ax.text(5.2, 2.95, "[Langkah 1]\nGET /get_plate\n(Port 5001)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_OUT)

    ax.annotate("", xy=(4.9, 2.25), xytext=(5.5, 2.25),
                arrowprops=dict(arrowstyle="->", color=C_OUT, lw=2.2))
    ax.text(5.2, 2.0, "[Langkah 3]\nKirim Plat Nomor\n+ Nama Foto Snapshot", ha='center', va='top',
            fontsize=7.2, fontweight='bold', color=C_OUT)

    # Langkah 2: Antara ANPR dan CCTV
    ax.annotate("", xy=(10.8, 4.6), xytext=(11.4, 4.6),
                arrowprops=dict(arrowstyle="->", color=C_CAM, lw=2.2))
    ax.text(11.1, 4.8, "[Langkah 2]\nStream RTSP Video\n(Deteksi AI Realtime)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_CAM)

    ax.annotate("", xy=(10.8, 2.75), xytext=(11.4, 2.75),
                arrowprops=dict(arrowstyle="->", color=C_CAM, lw=2.2))
    ax.text(11.1, 2.95, "[Langkah 2]\nStream RTSP Video\n(Deteksi AI Realtime)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_CAM)

    # -----------------------------
    # FOOTER: SIKLUS HOUSEKEEPING & MANFAAT
    # -----------------------------
    footer_box = patches.FancyBboxPatch((1.0, 0.55), 14.1, 0.85, boxstyle="round,pad=0.08",
                                        facecolor='#ECFDF5', edgecolor='#10B981', linewidth=1.5, zorder=2)
    ax.add_patch(footer_box)
    ax.text(8.05, 1.05, "ALUR HOUSEKEEPING (PEMBERSIHAN DISK OTOMATIS AGAR HARDDISK TIDAK PENUH):",
            ha='center', va='center', fontsize=8.8, fontweight='bold', color='#065F46', zorder=3)
    ax.text(8.05, 0.75, "1. Parkour panggil /get_plate  ->  2. Parkour unduh foto via /get_image  ->  3. Parkour panggil /delete_image (foto di harddisk langsung terhapus aman).",
            ha='center', va='center', fontsize=8.2, color='#047857', zorder=3)

    plt.tight_layout()
    out_path = "output/diagram_delegasi_capture_single_binary.png"
    plt.savefig(out_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Diagram intuitif berhasil dibuat di: {out_path}")

if __name__ == "__main__":
    draw_intuitive_delegasi_diagram()

