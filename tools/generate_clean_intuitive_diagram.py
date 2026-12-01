import os
import matplotlib.pyplot as plt
import matplotlib.patches as patches

def draw_clean_intuitive_diagram():
    fig, ax = plt.subplots(figsize=(16, 11), dpi=300)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11)
    ax.axis('off')

    # Color Palette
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
    # MAIN HEADER
    # -------------------------------------------------------------
    ax.text(8.0, 10.55, "CARA KERJA ALIRAN DATA: SEBELUM VS SESUDAH MEMAKAI AI ANPR",
            ha='center', va='center', fontsize=15, fontweight='bold', color=C_HEADER)
    ax.text(8.0, 10.22, "Perbandingan Alur Integrasi Parkour POS dengan Sistem ANPR Single Binary Multi-Config",
            ha='center', va='center', fontsize=10.5, fontstyle='italic', color='#64748B')

    def make_card(x, y, w, h, title, lines=[], border='#2563EB', bg='white', lw=1.8, title_col=None, title_size=10, text_size=8.5, title_bg=None):
        if title_col is None:
            title_col = border
        box = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.1",
                                     facecolor=bg, edgecolor=border, linewidth=lw, zorder=2)
        ax.add_patch(box)
        
        if title_bg:
            t_box = patches.FancyBboxPatch((x, y + h - 0.55), w, 0.55, boxstyle="round,pad=0.05",
                                           facecolor=title_bg, edgecolor='none', zorder=3)
            ax.add_patch(t_box)
            ax.text(x + w/2, y + h - 0.28, title, ha='center', va='center',
                    fontsize=title_size, fontweight='bold', color='white', zorder=4)
        else:
            ax.text(x + w/2, y + h - 0.35, title, ha='center', va='center',
                    fontsize=title_size, fontweight='bold', color=title_col, zorder=3)

        start_y = y + h - (0.85 if title_bg else 0.7)
        for idx, line in enumerate(lines):
            cur_y = start_y - (idx * 0.38)
            ax.text(x + 0.25, cur_y, line, ha='left', va='center', fontsize=text_size, color='#334155', zorder=3)

    # =============================================================
    # 1. BAGIAN ATAS: SISTEM LAMA (SEBELUM ADA ANPR / MANUAL)
    # =============================================================
    panel_old = patches.FancyBboxPatch((0.5, 7.3), 15.0, 2.7, boxstyle="round,pad=0.15",
                                       facecolor=C_OLD_BG, edgecolor=C_OLD_BORDER, linewidth=2.0)
    ax.add_patch(panel_old)

    ax.text(0.9, 9.65, "1. SISTEM LAMA (TANPA ANPR / MANUAL)", fontsize=12, fontweight='bold', color='#B45309')
    ax.text(0.9, 9.35, "Parkour harus kontak langsung ke CCTV sendiri hanya untuk jepret foto. Plat nomor diketik manual oleh petugas.",
            fontsize=9.2, color='#78350F')

    # Card 1: Parkour POS
    make_card(1.0, 7.55, 4.2, 1.6, "KOMPUTER PARKOUR POS (KASIR)",
              lines=[
                  "• Pengendara tekan tombol tiket dispenser",
                  "• Parkour POS jepret foto langsung ke CCTV",
                  "• Catatan: Petugas harus ketik plat manual di kasir!"
              ],
              border=C_OLD_BORDER, bg='white', lw=1.5, title_size=10, text_size=8.5)

    # Panah Direct Capture
    ax.annotate("", xy=(10.5, 8.65), xytext=(5.3, 8.65),
                arrowprops=dict(arrowstyle="->", color=C_OLD_BORDER, lw=2.2))
    ax.text(7.9, 8.85, "Jepret Foto Langsung Kamera 1 (HTTP :80 / ISAPI)", ha='center', va='bottom',
            fontsize=8.5, fontweight='bold', color=C_OLD_BORDER)

    ax.annotate("", xy=(10.5, 7.95), xytext=(5.3, 7.95),
                arrowprops=dict(arrowstyle="->", color=C_OLD_BORDER, lw=2.2))
    ax.text(7.9, 7.7, "Jepret Foto Langsung Kamera 2 (HTTP :80 / ISAPI)", ha='center', va='top',
            fontsize=8.5, fontweight='bold', color=C_OLD_BORDER)

    # Card 2: Kamera CCTV
    make_card(10.6, 7.55, 4.5, 1.6, "KAMERA CCTV GERBANG",
              lines=[
                  "• Kamera 1 (Masuk): IP 192.168.110.64",
                  "• Kamera 2 (Keluar): IP 192.168.110.8",
                  "• Hanya kirim foto mentah (tanpa pembacaan plat)"
              ],
              border=C_CAM, bg='white', lw=1.5, title_size=10, text_size=8.5)

    # =============================================================
    # 2. BAGIAN BAWAH: SISTEM BARU (DENGAN ANPR SINGLE BINARY / OTOMATIS)
    # =============================================================
    panel_new = patches.FancyBboxPatch((0.5, 0.4), 15.0, 6.6, boxstyle="round,pad=0.15",
                                       facecolor=C_NEW_BG, edgecolor=C_NEW_BORDER, linewidth=2.5)
    ax.add_patch(panel_new)

    ax.text(0.9, 6.65, "2. SISTEM BARU (DENGAN ANPR SINGLE BINARY / OTOMATIS PENUH)", fontsize=12.5, fontweight='bold', color='#1D4ED8')
    ax.text(0.9, 6.35, "Parkour TIDAK PERLU kontak CCTV lagi. Kamera streaming 24/7 ke AI ANPR, Parkour tinggal terima beres hasil plat.",
            fontsize=9.2, color='#1E40AF')

    # -----------------------------
    # KOLOM 1: PARKOUR POS / DISPENSER (KIRI)
    # -----------------------------
    make_card(1.0, 1.8, 3.8, 4.3, "PARKOUR POS / DISPENSER",
              lines=[
                  "Tugas Parkour Sangat Sederhana:",
                  "",
                  "1. Gate Masuk:",
                  "   Panggil: GET /get_plate",
                  "   Target : Port 5000",
                  "",
                  "2. Gate Keluar:",
                  "   Panggil: GET /get_plate",
                  "   Target : Port 5001",
                  "",
                  "3. Unduh Foto  : GET /get_image",
                  "4. Hapus Foto  : POST /delete_image"
              ],
              border='#D97706', bg='white', lw=2.0, title_size=10.5, text_size=8.5, title_bg='#D97706')

    # -----------------------------
    # KOLOM 2: ANPR ENGINE HOST (TENGAH)
    # -----------------------------
    srv_container = patches.FancyBboxPatch((5.4, 1.7), 5.5, 4.4, boxstyle="round,pad=0.1",
                                          facecolor='white', edgecolor=C_NEW_BORDER, linewidth=2.0, zorder=2)
    ax.add_patch(srv_container)
    ax.text(8.15, 5.85, "SERVER AI ANPR (1 PC SINGLE BINARY)", ha='center', va='center',
            fontsize=10.5, fontweight='bold', color=C_NEW_BORDER, zorder=3)
    ax.text(8.15, 5.58, "1 Komputer Server (192.168.110.43 / .7) Menjalankan 2 Gerbang Mandiri", ha='center', va='center',
            fontsize=8.0, color='#64748B', zorder=3)

    # Sub-kotak Terminal 1 (Gate Masuk)
    make_card(5.6, 3.75, 5.1, 1.65, "TERMINAL 1 (GATE MASUK)",
              lines=[
                  "• Port Listener: 5000 | Config: terminal_1.yaml",
                  "• AI otomatis tracking & baca plat Kamera 1",
                  "• Foto bukti tersimpan di: output/terminal_1/"
              ],
              border=C_IN, bg='#F0FDF4', lw=1.5, title_size=9.5, text_size=8.2, title_col=C_IN)

    # Sub-kotak Terminal 2 (Gate Keluar)
    make_card(5.6, 1.9, 5.1, 1.65, "TERMINAL 2 (GATE KELUAR)",
              lines=[
                  "• Port Listener: 5001 | Config: terminal_2.yaml",
                  "• AI otomatis tracking & baca plat Kamera 2",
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

    # -------------------------------------------------------------
    # ALUR PANAH YANG SANGAT RUNTUT DAN INTUITIF (TIDAK ZIG-ZAG)
    # -------------------------------------------------------------

    # A. SUMBER FEED VIDEO (KAMERA -> ANPR): STREAM NON-STOP 24/7 (Bukan nomor urut transaksi)
    ax.annotate("", xy=(10.8, 4.6), xytext=(11.4, 4.6),
                arrowprops=dict(arrowstyle="->", color=C_CAM, lw=2.5))
    ax.text(11.1, 4.8, "[Stream 24/7]\nVideo RTSP (25 FPS)\nAI Siaga di Background", ha='center', va='bottom',
            fontsize=7.3, fontweight='bold', color=C_CAM)

    ax.annotate("", xy=(10.8, 2.75), xytext=(11.4, 2.75),
                arrowprops=dict(arrowstyle="->", color=C_CAM, lw=2.5))
    ax.text(11.1, 2.95, "[Stream 24/7]\nVideo RTSP (25 FPS)\nAI Siaga di Background", ha='center', va='bottom',
            fontsize=7.3, fontweight='bold', color=C_CAM)

    # B. SIKLUS TRANSAKSI PARKOUR <--> ANPR: LANGKAH 1 & LANGKAH 2 (RUNTUT)
    # Gate Masuk
    ax.annotate("", xy=(5.5, 4.6), xytext=(4.9, 4.6),
                arrowprops=dict(arrowstyle="->", color=C_IN, lw=2.2))
    ax.text(5.2, 4.8, "[Langkah 1: Request]\nGET /get_plate\n(Port 5000)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_IN)

    ax.annotate("", xy=(4.9, 4.1), xytext=(5.5, 4.1),
                arrowprops=dict(arrowstyle="->", color=C_IN, lw=2.2))
    ax.text(5.2, 3.85, "[Langkah 2: Balasan Instan]\nKirim Plat: B 1810 BD\n+ Foto Bukti (<50ms)", ha='center', va='top',
            fontsize=7.2, fontweight='bold', color=C_IN)

    # Gate Keluar
    ax.annotate("", xy=(5.5, 2.75), xytext=(4.9, 2.75),
                arrowprops=dict(arrowstyle="->", color=C_OUT, lw=2.2))
    ax.text(5.2, 2.95, "[Langkah 1: Request]\nGET /get_plate\n(Port 5001)", ha='center', va='bottom',
            fontsize=7.5, fontweight='bold', color=C_OUT)

    ax.annotate("", xy=(4.9, 2.25), xytext=(5.5, 2.25),
                arrowprops=dict(arrowstyle="->", color=C_OUT, lw=2.2))
    ax.text(5.2, 2.0, "[Langkah 2: Balasan Instan]\nKirim Plat Nomor\n+ Foto Bukti (<50ms)", ha='center', va='top',
            fontsize=7.2, fontweight='bold', color=C_OUT)

    # -----------------------------
    # FOOTER: LANGKAH 3 & 4 (HOUSEKEEPING / PEMBERSIHAN FOTO)
    # -----------------------------
    footer_box = patches.FancyBboxPatch((1.0, 0.55), 14.1, 0.85, boxstyle="round,pad=0.08",
                                        facecolor='#ECFDF5', edgecolor='#10B981', linewidth=1.5, zorder=2)
    ax.add_patch(footer_box)
    ax.text(8.05, 1.05, "SIKLUS PENYIMPANAN FOTO & PEMBERSIHAN DISK (HOUSEKEEPING):",
            ha='center', va='center', fontsize=8.8, fontweight='bold', color='#065F46', zorder=3)
    ax.text(8.05, 0.75, "[Langkah 3] Parkour panggil GET /get_image (Unduh Foto ke DB)  ──>  [Langkah 4] Parkour panggil POST /delete_image (Foto di Harddisk ANPR Terhapus Aman)",
            ha='center', va='center', fontsize=8.2, color='#047857', zorder=3)

    plt.tight_layout()
    primary_path = os.path.abspath(os.path.join("output", "diagram_alur_sistem_anpr_intuitif.png"))
    plt.savefig(primary_path, dpi=300, bbox_inches='tight')
    plt.close()
    print(f"[OK] Diagram intuitif berhasil dibuat di: {primary_path}")

    # Coba update file lama jika tidak terkunci oleh Windows Photo Viewer
    legacy_path = os.path.abspath(os.path.join("output", "diagram_delegasi_capture_single_binary.png"))
    try:
        import shutil
        shutil.copy2(primary_path, legacy_path)
        print(f"[OK] File legacy berhasil diperbarui di: {legacy_path}")
    except Exception as e:
        print(f"[INFO] File legacy sedang dibuka di aplikasi Windows ({e}). Tetap menggunakan {primary_path}")

    # Copy ke folder artifact untuk ditampilkan
    artifact_dir = r"C:\Users\Lenovo\.gemini\antigravity\brain\519762d7-28b4-4aa4-b46c-e8926b2c0ccd"
    if os.path.exists(artifact_dir):
        import shutil
        target_art = os.path.join(artifact_dir, "diagram_alur_sistem_anpr_intuitif.png")
        shutil.copy2(primary_path, target_art)
        print(f"[OK] Disalin ke artifact: {target_art}")

if __name__ == "__main__":
    draw_clean_intuitive_diagram()
