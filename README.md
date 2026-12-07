# ANPR Parking System (Single Binary Multi-Terminal)

Sistem pengenalan plat nomor otomatis (**ANPR / ALPR**) untuk integrasi **Parkour Parking Management System** (kompatibel standar **ALPR Kit 2.9**). Menggunakan arsitektur **Single Binary Multi-Configuration** sehingga satu direktori program dapat melayani 1 hingga 4+ gerbang secara paralel pada port terpisah.

## Fitur Utama

- **Arsitektur Single Binary Multi-Config**: Satu codebase (`backend/app.py`) menjalankan beberapa instance gerbang secara independen melalui file konfigurasi YAML (`config/terminal_1.yaml` s.d. `config/terminal_4.yaml`).
- **Standar Kontrak API ALPR Kit 2.9 (Parkour POS)**: Menyediakan 4 endpoint inti (`/get_plate`, `/capture_image`, `/get_image`, `/delete_image`) dengan latensi ultra-rendah (< 50 ms jalur *fast-live*) dan kepatuhan kontrak operasional **C1–C8**.
- **Anti-NONE untuk Kendaraan Berhenti di Dispenser**: Multi-object tracking mempertahankan plat nomor kendaraan yang sudah terkonfirmasi hingga **30 detik** saat berhenti diam di depan tiang dispenser, disertai *Instant Fresh Frame Fallback* dan pelepasan otomatis (`EXITING`) saat kendaraan melaju melewati palang.
- **Clean Production Log + Timestamp & Retensi 10 Hari**: Modul `backend/daily_logger.py` otomatis mencatat seluruh kejadian operasional & panggilan HTTP endpoint lengkap dengan stempel waktu `[YYYY-MM-DD HH:MM:SS]` ke berkas harian (`anpr_terminal_X_YYYY-MM-DD.log`) dengan rotasi tengah malam dan penghapusan otomatis hari ke-1 saat hari ke-11 tiba (heartbeat 1 baris per 60 detik saat idle).
- **Optimasi CPU & RAM Tanpa Mengurangi Akurasi**: Mendukung *Adaptive Idle / Motion-Gated CPU Saver*, *Lazy On-Demand JPEG*, *Smart RTSP Frame Skip* (25 → 12,5 FPS via `cap.grab()`), pembagian thread per terminal, serta mode **1-Proses Hemat RAM** (`start_multi_gates_hemat_ram.bat`).
- **Automated Background Housekeeping**: Pembersihan otomatis berkas foto snapshot lama (default 240 jam / 10 hari, kuota maks 5 GB) sebagai pengaman cadangan di samping endpoint `/delete_image`.

---

## Struktur Folder

```text
ANPR_PROJECT_FINAL/
├── backend/
│   ├── app.py                     # Engine Flask + pipeline ANPR & REST API ALPR Kit 2.9
│   ├── config.py                  # Loader path OS-agnostic, YAML multi-terminal, & auto .env loader
│   ├── daily_logger.py            # Daily rolling logger (timestamp otomatis + retensi 10 hari)
│   ├── requirements.txt           # Dependensi inti backend
│   └── rpi/                       # Skrip pendukung Raspberry Pi (arsip Fase 1)
├── config/
│   ├── terminal_1.yaml            # Konfigurasi Terminal 1 (Gate Masuk 1 - Port 5000)
│   ├── terminal_2.yaml            # Konfigurasi Terminal 2 (Gate Keluar 1 - Port 5001)
│   ├── terminal_3.yaml            # Konfigurasi Terminal 3 (Gate Masuk 2 - Port 5002)
│   ├── terminal_4.yaml            # Konfigurasi Terminal 4 (Gate Keluar 2 - Port 5003)
│   └── cameras.yaml               # Konfigurasi gabungan multi-gate (Mode Hemat RAM)
├── frontend/
│   └── parkir-anpr-dashboard.html # Dashboard web monitoring real-time & Entry History
├── models/
│   ├── vehicle/best.pt            # Deteksi kendaraan Indonesia (Bus, Mobil, Motor, Pickup, Truck)
│   ├── plate/best.pt              # Deteksi plat nomor + sub-tipe bodi
│   ├── plate/legacy.pt            # Detektor plat fallback (plat gelap/kuning/militer)
│   ├── body_type/best.pt          # Klasifikasi tipe bodi kendaraan
│   └── character/best.pt          # Pengenalan karakter plat (0-9, A-Z)
├── output/
│   ├── terminal_1/ .. terminal_4/ # Snapshot & logs harian masing-masing terminal (.../logs/)
│   ├── final docs/                # Dokumen Master Technical Documentation (.docx)
│   ├── screenshots/               # Snapshot mode legacy
│   ├── results/                   # Output sementara & debug crop
│   └── logs/                      # Log gabungan (mode Hemat RAM)
├── docs/                          # Dokumentasi teknis Markdown & OpenAPI
├── tests/                         # Unit tests (daily logger, multi-config, kontrak Parkour)
└── [Skrip Launcher & Setup]       # Lihat tabel lengkap di bawah
```

---

## Daftar & Fungsi File di Direktori Root

| File | Platform | Fungsi |
| :--- | :---: | :--- |
| `.env.example` | Semua OS | Template kredensial kamera CCTV (`RTSP_USER_*`, `RTSP_PASS_*`). Salin menjadi `.env` sebelum menjalankan sistem. |
| `.gitignore` | Git | Daftar pengecualian Git (mengabaikan `.env`, cache, foto/log runtime) agar repo tetap bersih & aman. |
| `README.md` | Semua OS | Panduan utama instalasi, konfigurasi, dan pengoperasian proyek. |
| `install_dependencies.bat` | Windows | Instalasi library Python otomatis 1-klik untuk PC Windows baru (memanggil `requirements_pc_baru.txt`). |
| `requirements_pc_baru.txt` | Windows | Daftar paket dependensi Python khusus PC lapangan Windows. |
| `requirements-x86.txt` | Windows / Linux x86 | Daftar dependensi lengkap untuk server x86_64. |
| `requirements-pi.txt` | Raspberry Pi (ARM64) | Daftar dependensi khusus perangkat edge Raspberry Pi 4 (Fase 1). |
| `start_multi_terminals.bat` | Windows | **Launcher utama 2 gerbang** (Terminal 1 `:5000` & Terminal 2 `:5001`) dalam 2 jendela & 2 folder log terpisah *(direkomendasikan untuk PC RAM 16 GB+)*. |
| `start_multi_gates_hemat_ram.bat` | Windows | **Launcher 2 gerbang Mode Hemat RAM** (1 proses *shared AI models*, hemat ~50% RAM, melayani Port `:5000`, `:5001`, & Dashboard `:5050` — *direkomendasikan untuk PC RAM 8 GB*). |
| `start_4_terminals.bat` | Windows | **Launcher 4 gerbang** (Terminal 1–4 pada Port `5000`, `5001`, `5002`, `5003` — *wajib RAM 16–32 GB + CPU Multi-Core / GPU NVIDIA*). |
| `start_terminal.bat` | Windows | Launcher untuk menjalankan **1 terminal spesifik** (default `config/terminal_1.yaml`, atau ketik `start_terminal.bat config\terminal_2.yaml`). |
| `start_multi_terminals.sh` | Linux / Ubuntu | Launcher multi-terminal untuk server berbasis Linux/Ubuntu. |
| `restart_anpr.bat` | Windows | Skrip pintasan cepat untuk menghentikan lalu menyalakan ulang layanan ANPR di Windows. |
| `restart_anpr.sh` | Linux / Ubuntu | Skrip restart layanan ANPR untuk server Linux/Ubuntu. |

---

## Pemetaan Terminal & Jaringan

| Terminal | Fungsi Gerbang | Port HTTP | File Konfigurasi | Folder Output & Log |
| :--- | :--- | :---: | :--- | :--- |
| **Terminal 1** | Gate Masuk 1 | `5000` | `config/terminal_1.yaml` | `output/terminal_1/` & `output/terminal_1/logs/` |
| **Terminal 2** | Gate Keluar 1 | `5001` | `config/terminal_2.yaml` | `output/terminal_2/` & `output/terminal_2/logs/` |
| **Terminal 3** | Gate Masuk 2 | `5002` | `config/terminal_3.yaml` | `output/terminal_3/` & `output/terminal_3/logs/` |
| **Terminal 4** | Gate Keluar 2 | `5003` | `config/terminal_4.yaml` | `output/terminal_4/` & `output/terminal_4/logs/` |

> Server secara default melakukan *bind* ke `0.0.0.0` agar dapat diakses langsung dari dispenser dan pos kasir pada subnet LAN lokal (contoh: `http://<IP_PC>:5000/get_plate`).

---

## Hardware Terms (Kebutuhan Minimum per Jumlah Kamera)

Berdasarkan pengukuran nyata pada PC lapangan (1 kamera aktif ≈ **1,04 GB RAM** & **31%–56% CPU**):

| Jumlah Kamera | Minimum Wajib (Produksi 24/7) | Catatan |
| :---: | :--- | :--- |
| **1 Kamera** | CPU 4 Core (i3/i5 Gen 10+), **RAM 8 GB**, SSD 128 GB | CPU-only aman & lancar. |
| **2 Kamera** | CPU 6–8 Core (i5-11400+), **RAM 16 GB**, SSD 256 GB | RAM 8 GB hanya untuk uji / wajib pakai `start_multi_gates_hemat_ram.bat`. |
| **4 Kamera** | CPU 10–16 Core (i7 Gen 12+), **RAM 16–32 GB**, **Wajib GPU NVIDIA (RTX 3050/3060 6–12 GB VRAM)** | Tidak disarankan di PC 8 GB tanpa GPU. |

---

## Instalasi & Konfigurasi Kredensial (Aman untuk Git)

1. **Pasang Python 3.9 atau 3.10** (centang *Add Python to PATH* saat instalasi di Windows).
2. **Pasang dependensi** (cukup sekali):
   ```cmd
   install_dependencies.bat
   ```
3. **Konfigurasi Kredensial CCTV (`.env`)**:
   Salin `.env.example` menjadi `.env` di folder root proyek (file `.env` otomatis diabaikan oleh `.gitignore` sehingga password kamera tidak pernah ikut ter-push ke GitHub):
   ```ini
   RTSP_USER_IN=admin
   RTSP_PASS_IN=password_kamera_masuk
   RTSP_USER_OUT=userserver
   RTSP_PASS_OUT=password_kamera_keluar
   ```
   `backend/config.py` otomatis memuat `.env` dan menyuntikkan kredensial ke dalam file YAML saat engine dijalankan.

---

## Cara Menjalankan

- **2 Gerbang (Log Terpisah — PC RAM 16 GB+):** Klik 2x `start_multi_terminals.bat`
- **2 Gerbang (Mode Hemat RAM — PC RAM 8 GB):** Klik 2x `start_multi_gates_hemat_ram.bat`
- **4 Gerbang (Port 5000–5003 — PC RAM 16–32 GB + GPU):** Klik 2x `start_4_terminals.bat`
- **1 Gerbang Spesifik:** `start_terminal.bat config\terminal_1.yaml`
- **Verifikasi Endpoint:**
  ```bash
  curl http://127.0.0.1:5000/get_plate
  curl http://127.0.0.1:5001/get_plate
  ```

---

## Endpoint API Utama (Standar ALPR Kit 2.9 / Parkour)

| Endpoint | Method | Fungsi |
| :--- | :--- | :--- |
| `/get_plate` | `GET / POST` | Membaca plat nomor kendaraan detik ini (respon JSON standar ALPR Kit 2.9) |
| `/capture_image` | `GET / POST` | Memicu pengambilan snapshot baru & pembacaan plat nomor |
| `/get_image` | `GET / POST` | Mengunduh berkas foto JPEG kendaraan (`?image_path=...`) |
| `/delete_image` | `POST / DELETE` | Menghapus berkas foto snapshot di disk setelah diarsipkan Parkour |
| `/api/health` | `GET` | Pemeriksaan status kesehatan server & stream kamera |
| `/api/history` | `GET` | Riwayat kendaraan masuk/keluar (JSON) |
| `/api/export` | `GET` | Ekspor riwayat transaksi ke CSV |
| `/api/live_stream` | `GET` | Live video stream MJPEG teranotasi |
| `/` | `GET` | Dashboard monitoring web real-time |

---

## Model AI Aktif

Backend memuat **lima** file model aktif berikut (sudah disertakan di dalam repository & paket ZIP):

| Model | Path Default | Override (Environment Variable) |
| :--- | :--- | :--- |
| Kendaraan | `models/vehicle/best.pt` | `ANPR_VEHICLE_MODEL` |
| Plat Nomor | `models/plate/best.pt` | `ANPR_PLATE_MODEL` |
| Plat (Fallback) | `models/plate/legacy.pt` | `ANPR_PLATE_LEGACY_MODEL` |
| Tipe Bodi | `models/body_type/best.pt` | `ANPR_BODY_TYPE_MODEL` |
| Karakter Plat | `models/character/best.pt` | `ANPR_CHARACTER_MODEL` |

---

## Dokumentasi Lengkap & Pengujian

- **Master Technical Documentation (Word, 15 Section + Mapping + Hardware Terms):**  
  `output/final docs/Technical_Documentation_ANPR_Parking_System_Master.docx`
- **Dokumentasi Teknis Markdown & OpenAPI:** `docs/API.md`, `docs/ARCHITECTURE.md`, `docs/CONTRACT.md`, `docs/ENDPOINT_MAPPING.md`, `docs/openapi.yaml`
- **Unit Tests:**
  ```bash
  python tests/test_daily_logger.py
  python tests/test_single_binary_multi_config.py
  ```
