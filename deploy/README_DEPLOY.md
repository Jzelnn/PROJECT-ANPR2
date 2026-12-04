# Panduan Deployment 24/7 (Set-and-Forget) — ANPR Parking System

Folder `deploy/` ini berisi skrip **siap pakai (ready-to-deploy)** untuk menjalankan ANPR Engine secara otomatis 24/7 (**Auto-Start saat OS boot** + **Auto-Respawn dalam 5 detik jika crash**), baik di **Linux (`systemd`)** — target OS server produksi Parkour — maupun di **Windows (Task Scheduler + Watchdog)**.

> **Catatan:** Skrip di folder ini bersifat **siap pakai untuk tahap produksi** dan **tidak aktif otomatis** selama tahap eksperimen/pengujian manual. Tim operasional tinggal menjalankan installer saat mesin siap masuk produksi.

---

## 1. Struktur Berkas

```text
deploy/
├── README_DEPLOY.md                         # Panduan ini
├── linux/
│   ├── anpr@.service                        # Template systemd (auto-start + Restart=always 5s)
│   ├── install_systemd.sh                   # Installer 1-perintah untuk Ubuntu/Debian/Raspi OS
│   └── uninstall_systemd.sh                 # Uninstaller bersih
└── windows/
    ├── anpr_watchdog.bat                    # Wrapper loop auto-respawn tiap 5 detik
    ├── install_autostart_windows.bat        # Pendaftar Windows Task Scheduler (Run as Admin)
    └── uninstall_autostart_windows.bat      # Penghapus jadwal Task Scheduler
```

---

## 2. Prinsip Set-and-Forget: Pengaturan Log & Housekeeping (Anti-Storage Penuh)

Agar server dapat berjalan berbulan-bulan tanpa memenuhi harddisk (_draining storage_), lokasi penyimpanan log dan batas penyimpanan foto snapshot **sepenuhnya dapat diatur di file konfigurasi YAML** (`config/terminal_1.yaml`, `config/terminal_2.yaml`, atau `config/cameras.yaml`):

```yaml
# Lokasi foto snapshot kendaraan (boleh path relatif maupun absolut, mis. /var/data/anpr/terminal_1)
capture_dir: "output/terminal_1"

# Logging harian otomatis (anpr_terminal_1_YYYY-MM-DD.log) dengan rolling 10 hari
logging:
  enabled: true
  log_dir: "output/terminal_1/logs" # Bisa diarahkan ke partisi log khusus, mis. /var/log/anpr/terminal_1
  retention_days: 10 # Hari ke-11 tiba -> log hari ke-1 otomatis dihapus
  console_echo: true

# Pembersihan otomatis foto snapshot & data transaksi lama
housekeeping:
  enabled: true
  retention_days: 10
  auto_delete_hours: 240 # 10 hari x 24 jam
  check_interval_minutes: 30 # Cek kebersihan storage otomatis tiap 30 menit
  max_disk_mb: 5000 # Batas keras kapasitas folder (5 GB) -> file terlama dihapus otomatis
```

---

## 3. Deployment di Linux (`systemd`) — Server Produksi Parkour

### Prasyarat

- OS: Ubuntu Server / Debian / Raspberry Pi OS 64-bit (`systemd`).
- Kredensial CCTV tersimpan di file `.env` di root proyek (atau langsung di file `config/*.yaml` lokal server).
- Virtual environment Python sudah dibuat (`venv/` atau `.venv/`) dengan dependensi terpasang.

### A. Simulasi Preview (`--dry-run`, Tanpa Mengubah OS)

```bash
bash deploy/linux/install_systemd.sh --dry-run terminal_1 terminal_2
```

### B. Pemasangan Produksi (Auto-Start & Auto-Respawn Aktif)

Pilih salah satu mode:

- **Mode Multi-Terminal Terpisah** (Port 5000 & Port 5001, tiap gate terisolasi):
  ```bash
  sudo bash deploy/linux/install_systemd.sh terminal_1 terminal_2
  ```
- **Mode Hemat RAM / 1 Proses Multi-Gate** (Port 5000 + 5001 + Dashboard 5050, cocok untuk RAM 8 GB):
  ```bash
  sudo bash deploy/linux/install_systemd.sh cameras
  ```

### C. Perintah Operasional Harian (Linux)

```bash
# Cek status service
sudo systemctl status anpr@terminal_1
sudo systemctl status anpr@terminal_2

# Pantau live log systemd
sudo journalctl -u anpr@terminal_1 -f

# Restart manual jika ubah config YAML
sudo systemctl restart anpr@terminal_1

# Hapus/nonaktifkan service
sudo bash deploy/linux/uninstall_systemd.sh
```

> **Catatan CPU rendah / Raspberry Pi 4:** Edit baris `ANPR_IMG_SIZE` dan `ANPR_VEHICLE_STREAM_IMGSZ` di `/etc/systemd/system/anpr@.service` dari `640` menjadi `384`, lalu jalankan `sudo systemctl daemon-reload && sudo systemctl restart anpr@terminal_1`.

---

## 4. Deployment di Windows (Task Scheduler + Watchdog)

### A. Tes Watchdog Manual (Auto-Respawn Saja, Tanpa Pasang di OS)

Cukup jalankan dari Command Prompt di root folder proyek:

```bat
deploy\windows\anpr_watchdog.bat config\terminal_1.yaml
```

Jika engine berhenti/crash, watchdog akan otomatis menyalakannya kembali dalam **5 detik**.

### B. Pemasangan Auto-Start saat Boot Windows

1. Klik kanan **`deploy\windows\install_autostart_windows.bat`** → pilih **Run as administrator**.
2. Pilih mode:
   - `[1]` Mode Hemat RAM (`config\cameras.yaml`) — direkomendasikan untuk PC RAM 8 GB.
   - `[2]` Mode Multi-Terminal Terpisah (`config\terminal_1.yaml` & `config\terminal_2.yaml`).
3. Pastikan di **Windows Settings → Power & Sleep**, opsi **Put my device to sleep = Never** (engine juga sudah memiliki proteksi _Windows Keep-Awake_ internal).

### C. Menghapus Auto-Start Windows

Klik kanan **`deploy\windows\uninstall_autostart_windows.bat`** → pilih **Run as administrator**.
