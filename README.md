# ANPR Parking System (Single Binary Multi-Terminal)

Sistem pengenalan plat nomor otomatis (**ANPR / ALPR**) untuk integrasi **Parkour Parking Management System** (kompatibel standar **ALPR Kit 2.9**). Menggunakan arsitektur **Single Binary Multi-Configuration** sehingga satu direktori program dapat melayani banyak gerbang (Gate Masuk & Gate Keluar) secara paralel pada port terpisah.

## Fitur Utama

- **Arsitektur Single Binary Multi-Config**: Satu codebase (`backend/app.py`) menjalankan beberapa instance gerbang secara independen melalui file konfigurasi YAML (`config/terminal_1.yaml`, `config/terminal_2.yaml`).
- **Standar Kontrak API ALPR Kit 2.9 (Parkour POS)**: Menyediakan 4 endpoint inti (`/get_plate`, `/capture_image`, `/get_image`, `/delete_image`) dengan latensi ultra-rendah (< 50 ms jalur *fast-live*) dan kepatuhan kontrak operasional **C1–C8**.
- **Anti-NONE untuk Kendaraan Berhenti di Dispenser**: Multi-object tracking mempertahankan plat nomor kendaraan yang sudah terkonfirmasi hingga **30 detik** saat berhenti diam di depan tiang dispenser, disertai *Instant Fresh Frame Fallback* dan pelepasan otomatis (`EXITING`) saat kendaraan melaju melewati palang.
- **Daily Rolling Log (Retensi 10 Hari)**: Modul `backend/daily_logger.py` otomatis mencatat seluruh output terminal & panggilan HTTP endpoint ke berkas harian (`anpr_terminal_X_YYYY-MM-DD.log`) dengan rotasi tengah malam dan penghapusan otomatis hari ke-1 saat hari ke-11 tiba.
- **Automated Background Housekeeping**: Pembersihan otomatis berkas foto snapshot lama (default 240 jam / 10 hari, kuota maks 5 GB) sebagai pengaman cadangan di samping endpoint `/delete_image`.
- **Pipeline AI Multi-Tahap**: Deteksi kendaraan (YOLO), deteksi plat nomor (YOLO + fallback), OCR karakter (PaddleOCR / YOLO Char), klasifikasi tipe bodi, dan validasi format plat Indonesia.

---

## Struktur Folder

```text
PROJECT-ANPR2/
├── backend/
│   ├── app.py                     # Engine Flask + pipeline ANPR & REST API ALPR Kit 2.9
│   ├── config.py                  # Loader path OS-agnostic, YAML multi-terminal, & .env
│   ├── daily_logger.py            # Daily rolling logger (retensi 10 hari)
│   ├── requirements.txt           # Dependensi backend
│   └── rpi/                       # Skrip pendukung Raspberry Pi (arsip Fase 1)
├── config/
│   ├── terminal_1.yaml            # Konfigurasi Terminal 1 (Gate Masuk - Port 5000)
│   ├── terminal_2.yaml            # Konfigurasi Terminal 2 (Gate Keluar - Port 5001)
│   └── cameras.yaml               # Konfigurasi multi-gate gabungan
├── frontend/
│   └── parkir-anpr-dashboard.html # Dashboard web monitoring real-time & Entry History
├── models/
│   ├── vehicle/best.pt            # Deteksi kendaraan Indonesia (Bus, Mobil, Motor, Pickup, Truck)
│   ├── plate/best.pt              # Deteksi plat nomor + sub-tipe bodi
│   ├── plate/legacy.pt            # Detektor plat fallback (plat gelap/kuning/militer)
│   ├── body_type/best.pt          # Klasifikasi tipe bodi kendaraan
│   └── character/best.pt          # Pengenalan karakter plat (0-9, A-Z)
├── output/
│   ├── terminal_1/                # Snapshot & logs harian Terminal 1 (output/terminal_1/logs/)
│   ├── terminal_2/                # Snapshot & logs harian Terminal 2 (output/terminal_2/logs/)
│   ├── final docs/                # Dokumentasi spesifikasi teknis terbaru (.docx)
│   ├── screenshots/               # Snapshot mode legacy
│   ├── results/                   # Output sementara & debug crop
│   └── logs/                      # Log umum
├── docs/                          # Dokumentasi teknis Markdown & OpenAPI (API, Architecture, Contract)
├── tests/                         # Unit test (daily logger, single binary multi-config, dll.)
├── tools/                         # Utilitas audit, benchmark, & generator dokumentasi
├── .env.example                   # Template kredensial RTSP & variabel keamanan
├── install_dependencies.bat       # Instalasi dependensi otomatis di Windows (PC lapangan)
├── start_multi_terminals.bat      # Launcher simultan Terminal 1 (:5000) & Terminal 2 (:5001) - Windows
├── start_terminal.bat             # Launcher 1 terminal spesifik - Windows
├── start_multi_terminals.sh       # Launcher multi-terminal - Linux
└── restart_anpr.bat / .sh         # Skrip restart layanan
```

---

## Pemetaan Terminal & Jaringan

| Terminal | Fungsi Gerbang | Port HTTP | File Konfigurasi | Folder Output & Log |
| :--- | :--- | :---: | :--- | :--- |
| **Terminal 1** | Gate Masuk (Dispenser) | `5000` | `config/terminal_1.yaml` | `output/terminal_1/` & `output/terminal_1/logs/` |
| **Terminal 2** | Gate Keluar (Kasir POS) | `5001` | `config/terminal_2.yaml` | `output/terminal_2/` & `output/terminal_2/logs/` |

> Server secara default melakukan *bind* ke `0.0.0.0` agar dapat diakses langsung dari dispenser dan pos kasir pada subnet LAN lokal (contoh: `http://<IP_PC>:5000/get_plate`).

---

## Instalasi & Konfigurasi Kredensial (Aman untuk Git)

1. **Pasang Python 3.9 atau 3.10** (centang *Add Python to PATH* saat instalasi di Windows).
2. **Pasang dependensi** (cukup sekali):
   ```cmd
   install_dependencies.bat
   ```
   *(atau manual: `pip install -r requirements_pc_baru.txt` / `pip install -r requirements-x86.txt`)*
3. **Konfigurasi Kredensial CCTV (`.env`)**:
   Salin file `.env.example` menjadi `.env` di folder root proyek (file `.env` otomatis diabaikan oleh `.gitignore` sehingga password kamera tidak pernah ikut ter-push ke GitHub):
   ```ini
   RTSP_USER_IN=admin
   RTSP_PASS_IN=password_kamera_masuk
   RTSP_USER_OUT=userserver
   RTSP_PASS_OUT=password_kamera_keluar
   ```
   `backend/config.py` secara otomatis memuat `.env` dan menyuntikkan variabel `${RTSP_USER_IN}`, `${RTSP_PASS_IN}`, `${RTSP_USER_OUT}`, `${RTSP_PASS_OUT}` ke dalam file YAML saat engine dijalankan.
4. **Pastikan Bobot Model Tersedia**:
   Pastikan 5 file bobot model berada di folder `models/` (lihat tabel Model di bawah).

---

## Cara Menjalankan

### 1. Menjalankan Kedua Gerbang Sekaligus (Direkomendasikan di PC Lapangan)
**Windows:**
Klik dua kali **`start_multi_terminals.bat`** (membuka jendela Terminal 1 pada Port `5000` dan Terminal 2 pada Port `5001` secara terpisah).

**Linux:**
```bash
./start_multi_terminals.sh
```

### 2. Menjalankan Satu Terminal Spesifik
```cmd
start_terminal.bat config\terminal_1.yaml
```
Atau langsung lewat Python:
```bash
python backend/app.py --config config/terminal_1.yaml
python backend/app.py --config config/terminal_2.yaml
```

### 3. Verifikasi Layanan
- **Dashboard Web Terminal 1**: `http://127.0.0.1:5000/`
- **Dashboard Web Terminal 2**: `http://127.0.0.1:5001/`
- **Uji Endpoint ALPR**:
  ```bash
  curl http://127.0.0.1:5000/get_plate
  curl http://127.0.0.1:5001/get_plate
  ```
- **Cek Log Harian**: Buka `output/terminal_1/logs/anpr_terminal_1_YYYY-MM-DD.log`.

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

Dokumentasi API lengkap tersedia di `docs/API.md`, `docs/ENDPOINT_MAPPING.md`, `docs/CONTRACT.md`, dan `docs/openapi.yaml`.

---

## Model AI

Backend memuat **lima** file model aktif berikut (sudah disertakan di dalam repository):

| Model | Path Default | Override (Environment Variable) |
| :--- | :--- | :--- |
| Kendaraan | `models/vehicle/best.pt` | `ANPR_VEHICLE_MODEL` |
| Plat Nomor | `models/plate/best.pt` | `ANPR_PLATE_MODEL` |
| Plat (Fallback) | `models/plate/legacy.pt` | `ANPR_PLATE_LEGACY_MODEL` |
| Tipe Bodi | `models/body_type/best.pt` | `ANPR_BODY_TYPE_MODEL` |
| Karakter Plat | `models/character/best.pt` | `ANPR_CHARACTER_MODEL` |

---

## Pengujian (Unit Tests)

Jalankan pengujian otomatis untuk memastikan *daily rolling logger* dan *multi-config* berfungsi normal:
```bash
python tests/test_daily_logger.py
python tests/test_single_binary_multi_config.py
```

---

## Dokumentasi Lengkap

- **Spesifikasi Teknis Lengkap (Word)**: `output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2_Updated.docx`
- **Arsitektur & Kontrak Parkour**: `docs/ARCHITECTURE.md`, `docs/CONTRACT.md`, `docs/TECHNICAL_SPECIFICATIONS.md`
