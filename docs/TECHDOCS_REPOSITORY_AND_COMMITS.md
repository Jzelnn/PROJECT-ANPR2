# Technical Documentation Report — Repository, Inventaris File & Riwayat Commit GitHub

**ANPR Parking System (Single Binary Multi-Terminal) — Terintegrasi Parkour POS (ALPR Kit 2.9)**

## Ringkasan Metadata Repository

| Parameter | Nilai Aktual |
| :--- | :--- |
| **Repository GitHub** | `https://github.com/Jzelnn/PROJECT-ANPR2.git` |
| **Branch Produksi** | `main` |
| **Commit Terbaru (HEAD)** | `6186cc8` (2026-12-01) |
| **Total Commit** | 183 commit (2026-09-22 s.d. 2026-12-01) |
| **Total Berkas Terkelola** | 133 berkas (termasuk 5 bobot model AI aktif ~83.8 MB) |
| **Tanggal Laporan** | 1 Desember 2026 |

## 1. Inventaris Lengkap File Proyek di GitHub

### 1.1 Core Backend Engine (`backend/`)

| File | Ukuran / Baris | Fungsi Teknis |
| :--- | :--- | :--- |
| backend/app.py | 8,726 baris (412.4 KB) | Engine utama Flask + pipeline AI (YOLO vehicle/plate + PaddleOCR/CharOCR), multi-object tracking, 4 endpoint ALPR Kit 2.9, toleransi diam 30s (Anti-NONE), & background housekeeping. |
| backend/config.py | 342 baris (15.8 KB) | Loader konfigurasi OS-agnostic (Windows/Linux), parser YAML Single Binary Multi-Config, auto-loader .env, & substitusi variabel ${VAR:-default}. |
| backend/daily_logger.py | 332 baris (12.0 KB) | Manajer log harian otomatis (anpr_terminal_X_YYYY-MM-DD.log) dengan dual-stream stdout/stderr tee, rotasi tengah malam, & rolling window 10 hari. |
| backend/requirements.txt | 3 baris (0.1 KB) | Daftar dependensi Python inti backend (Flask, OpenCV, Ultralytics, PyYAML, PaddleOCR, dll.). |
| backend/rpi/rpi_camera_streamer.py | 120 baris (3.9 KB) | Skrip pengirim stream kamera untuk perangkat edge Raspberry Pi (Arsip Fase 1). |
| backend/rpi/rpi_cctv_monitor.py | 228 baris (8.8 KB) | Skrip monitor CCTV lokal pada Raspberry Pi (Arsip Fase 1). |

### 1.2 Konfigurasi Multi-Terminal & Keamanan (`config/`, `.env`)

| File | Ukuran / Baris | Fungsi Teknis |
| :--- | :--- | :--- |
| config/terminal_1.yaml | 129 baris (5.5 KB) | Konfigurasi Terminal 1 (Gate Masuk): Port 5000, host 0.0.0.0, CCTV 192.168.110.64:554 via env ${RTSP_USER_IN}/${RTSP_PASS_IN}, log harian 10 hari, housekeeping 240 jam. |
| config/terminal_2.yaml | 129 baris (5.6 KB) | Konfigurasi Terminal 2 (Gate Keluar): Port 5001, host 0.0.0.0, CCTV 192.168.110.8:554 via env ${RTSP_USER_OUT}/${RTSP_PASS_OUT}, log harian 10 hari, housekeeping 240 jam. |
| config/cameras.yaml | 51 baris (1.5 KB) | Konfigurasi multi-gate gabungan (Gate IN & Gate OUT) untuk mode dashboard terpusat. |
| .env.example | 45 baris (2.2 KB) | Template environment keamanan & kredensial RTSP (RTSP_USER_IN, RTSP_PASS_IN, RTSP_USER_OUT, RTSP_PASS_OUT) agar password tidak ter-commit. |
| .gitignore | 93 baris (1.9 KB) | Aturan pengecualian Git: mengabaikan .env, foto/log runtime terminal_1 & terminal_2, arsip .zip, cache, dan hanya menyertakan 5 model aktif + dokumen final. |

### 1.3 Frontend, Launcher & Panduan

| File | Ukuran / Baris | Fungsi Teknis |
| :--- | :--- | :--- |
| frontend/parkir-anpr-dashboard.html | 3,374 baris (133.6 KB) | Antarmuka web monitoring real-time: live MJPEG stream beranotasi, ROI editor, Entry History, & ekspor CSV. |
| start_multi_terminals.bat | 51 baris (2.0 KB) | Launcher utama Windows PC lapangan: menjalankan Terminal 1 (:5000) & Terminal 2 (:5001) paralel dalam 2 jendela CMD, mendukung path berspasi (C:\Program Files). |
| start_terminal.bat | 46 baris (1.5 KB) | Launcher Windows untuk menjalankan 1 terminal spesifik via argumen file YAML. |
| start_multi_terminals.sh | 36 baris (1.3 KB) | Launcher Linux untuk menjalankan multi-terminal sebagai background service. |
| restart_anpr.bat / restart_anpr.sh | 28 baris (1.0 KB) \| 43 baris (1.6 KB) | Skrip restart aman layanan ANPR pada Windows dan Linux. |
| install_dependencies.bat | 25 baris (0.8 KB) | Skrip instalasi dependensi otomatis sekali klik untuk deployment PC baru Windows. |
| requirements_pc_baru.txt / -x86 / -pi | 11 baris (0.2 KB) \| 31 baris (0.7 KB) | Profil paket dependensi khusus PC Windows lapangan, server x86_64, dan Raspberry Pi ARM64. |
| README.md | 169 baris (8.9 KB) | Panduan utama repository GitHub: arsitektur Single Binary Multi-Terminal, setup .env, cara jalan, endpoint API, & pengujian. |

### 1.4 Bobot Model AI Aktif (`models/`)

| File Model | Ukuran | Peran Pipeline AI |
| :--- | :--- | :--- |
| models/vehicle/best.pt | 18.29 MB | Model YOLO deteksi kendaraan Indonesia (5 kelas: Bus, Mobil, Motor, Pickup, Truck). |
| models/plate/best.pt | 18.30 MB | Model YOLO deteksi lokasi kotak plat nomor utama + petunjuk sub-tipe bodi. |
| models/plate/legacy.pt | 18.32 MB | Model detektor plat 1-kelas fallback untuk kondisi plat gelap/kuning/kontras rendah. |
| models/character/best.pt | 18.31 MB | Model YOLO pengenalan karakter plat (0-9, A-Z) sebagai pendamping/ensemble PaddleOCR. |
| models/body_type/best.pt | 10.54 MB | Model klasifikasi tipe bodi kendaraan (Sedan, SUV, MPV, Hatchback, dll.). |

### 1.5 Dokumentasi Teknis (`docs/` & `output/final docs/`)

| Dokumen | Ukuran / Baris | Cakupan |
| :--- | :--- | :--- |
| output/final docs/Spesifikasi_Teknis_ANPR_Parkour_Lengkap_Rev2_Updated.docx | 9.06 MB | Dokumen Word Spesifikasi Teknis Lengkap Rev2 (24 gambar utuh + pembaruan PC lapangan, Bab 10 Deployment, & Bab 11 Action Plan). |
| docs/TECHNICAL_SPECIFICATIONS.md | 481 baris (33.4 KB) | Versi Markdown spesifikasi teknis lengkap sistem ANPR Parkour. |
| docs/API.md & docs/openapi.yaml | 258 baris (10.9 KB) \| 348 baris (9.1 KB) | Referensi lengkap REST API ALPR Kit 2.9 & skema OpenAPI 3.0. |
| docs/CONTRACT.md | 154 baris (12.9 KB) | Definisi kontrak operasional Parkour C1–C8 (latensi, area kosong, tekan berulang, putus koneksi, dll.). |
| docs/ARCHITECTURE.md & docs/CONFIG.md | 208 baris (13.1 KB) \| 149 baris (12.7 KB) | Arsitektur pipeline video/OCR, thread locking, serta dokumentasi parameter konfigurasi. |
| docs/ENDPOINT_MAPPING.md (+ FASE1/FASE2/SINGLE_BINARY) | 4 dokumen Markdown | Pemetaan endpoint Parkour dari Fase 1 (Raspi) ke Fase 2 (Multi-Cam & Single Binary Multi-Config). |
| docs/DOKUMENTASI_LOG_PENGUJIAN_RASPBERRY_PI.md | 124 baris (7.1 KB) | Rekam jejak pengujian performa & evaluasi thermal pada perangkat Raspberry Pi 4 (Fase 1). |

### 1.6 Pengujian & Utilitas Audit (`tests/`, `tools/`, `scripts/`)

| File / Folder | Ukuran / Jumlah | Fungsi |
| :--- | :--- | :--- |
| tests/test_daily_logger.py | 119 baris (4.6 KB) | Unit test verifikasi rotasi log harian & rolling retention 10 hari (hari ke-11 hapus hari ke-1). |
| tests/test_single_binary_multi_config.py | 156 baris (7.1 KB) | Unit test verifikasi 1 binary memuat config terminal_1.yaml & terminal_2.yaml dengan port & folder terpisah. |
| tests/test_parkour_contract.py | 528 baris (21.6 KB) | Suite pengujian kepatuhan kontrak Parkour ALPR Kit 2.9 (skema JSON, /get_plate, /get_image, /delete_image). |
| tests/test_anpr_invariants.py | 756 baris (35.1 KB) | Pengujian invarian pipeline tracking, aturan validasi plat Indonesia, & keamanan path. |
| tests/test_multicam.py & test_two_gates_concurrent.py | 152 baris (5.8 KB) \| 167 baris (6.3 KB) | Pengujian isolasi state antar-gerbang & pemrosesan paralel Gate Masuk + Gate Keluar. |
| tools/audit/* (43 skrip) | 43 file Python | Suite audit kontrak C1–C8, uji regresi freshness guard, benchmark kapasitas multi-stream, & verifikasi latensi real video. |
| tools/eval/* (6 berkas) | 6 file | Pipeline evaluasi akurasi OCR (run_eval.py), komparasi aturan plat Indonesia, & dataset template ground_truth.csv. |
| tools/*.py (22 skrip) | 22 file Python | Utilitas monitoring live Parkour (live_parkour_monitor.py), pembaca log deteksi, verifikasi /delete_image, & generator dokumen Word/diagram. |
| scripts/benchmark.py & compare_ocr.py | 2 file Python | Skrip benchmark throughput FPS serta perbandingan performa PaddleOCR vs YOLO Character OCR. |

## 2. Catatan & Komentar Desain Penting di Dalam Kode

### backend/app.py — Toleransi Kendaraan Diam 30 Detik (Anti-NONE)
```python
# Jika kendaraan sudah terkonfirmasi di gate (CONFIRMED / HISTORY_SAVED),
# toleransi waktu diam di gerbang hingga 30 detik (menunggu pencet tombol dispenser).
max_age = 30.0 if is_confirmed_gate else LIVE_TRACK_MAX_AGE_SEC
max_missing = 20 if is_confirmed_gate else 0
```
- **Dampak Operasional:** Mencegah hasil NONE saat pengemudi berhenti diam 5–25 detik di depan tiang dispenser; otomatis dilepas (EXITING) begitu mobil melaju agar mobil berikutnya tidak tertukar.

### backend/app.py — Freshness Guard Adaptif (Kontrak C4)
```python
# Freshness guard adaptif (C4): toleransi = max(ANPR_GATE_FRAME_MAX_AGE_MS, 2 x interval inferensi rata-rata gate)
# Jika kendaraan ada di ROI (_find_live_track atau _has_pending_live_vehicle), guard TIDAK memotong request.
```
- **Dampak Operasional:** Menjamin data yang dikirim ke Parkour selalu segar (< 600ms atau adaptif terhadap beban CPU) sekaligus melindungi kendaraan aktif yang sedang menunggu konfirmasi OCR.

### backend/app.py — Request Interceptor & Endpoint Banner
```python
# SELURUH request HTTP ke endpoint di atas otomatis dicatat di terminal & file log!
# Pengecualian: /api/live_stream agar stream video kontinu tidak membanjiri log.
```
- **Dampak Operasional:** Merekam otomatis setiap panggilan /get_plate, /capture_image, /get_image, dan /delete_image (beserta IP pemanggil, HTTP status, dan durasi proses).

### backend/daily_logger.py — Rolling Window Retensi 10 Hari
```python
# Menerapkan Rolling Window Retensi 10 Hari:
# - Contoh: Rentang tanggal 1 - 10 tersimpan.
# - Saat tanggal 11 tiba, berkas tanggal 1 otomatis dihapus (rentang menjadi 2 - 11).
```
- **Dampak Operasional:** Menangkap seluruh stdout/stderr secara thread-safe tanpa memblokir inferensi AI dan menjaga harddisk PC tidak pernah penuh.

### backend/config.py — Keamanan Kredensial & Auto .env Loader
```python
def _load_dotenv_file(env_path: Path): ... # Memuat variabel dari file .env lokal tanpa menimpa env sistem
def _expand_env_vars(text: str): ... # Substitusi ${VAR} atau ${VAR:-default} dalam YAML
```
- **Dampak Operasional:** Memisahkan password RTSP kamera dari repository GitHub. Sistem lokal otomatis menyuntikkan password dari .env saat runtime.

### config/terminal_1.yaml & terminal_2.yaml — Bind Host & Housekeeping
```python
host: "0.0.0.0"  # Mendengarkan request dari seluruh interface jaringan / LAN
logging: { enabled: true, log_dir: "output/terminal_X/logs", retention_days: 10 }
housekeeping: { enabled: true, retention_days: 10, auto_delete_hours: 240, max_disk_mb: 5000 }
```
- **Dampak Operasional:** Membuka akses LAN untuk dispenser Parkour (192.168.110.120:5000 / :5001) serta mengaktifkan auto-cleaner snapshot 10 hari (maks 5 GB).

## 3. Riwayat 35 Commit Terbaru di GitHub (`main`)

| Commit | Tanggal | Author | Pesan Commit | Dampak Teknis |
| :--- | :--- | :--- | :--- | :--- |
| `6186cc8` | 2026-12-01 | elmira | chore(models): include 5 active production AI model weights in main branch | Menyertakan 5 bobot model AI aktif (.pt) ke repo agar siap langsung dijalankan. |
| `0234efd` | 2026-12-01 | elmira | feat(anpr): single binary multi-terminal, 10-day rolling logger, anti-NONE stationary gate fix, docs, and README update | Rilis final PC lapangan: multi-terminal, rolling log 10 hari, anti-NONE 30s, README & keamanan .env. |
| `c10f310` | 2026-11-22 | elmira | fix(eval): support both ground_truth and plat_benar headers in validation | Peningkatan akurasi pembacaan plat Indonesia & validasi evaluasi. |
| `7019911` | 2026-11-22 | elmira | feat(multicam): implement clean multi-gate architecture, C1-C8 contracts, and decoupled freshness guard | Arsitektur multi-gate terisolasi, kepatuhan kontrak C1-C8, & decoupled freshness guard. |
| `4e6ada0` | 2026-11-19 | elmira | perf(gate): increase pending OCR wait tolerance on /get_plate to 1.4s | Optimasi toleransi tunggu OCR saat kendaraan baru masuk gate. |
| `4535765` | 2026-11-19 | elmira | feat(log): live request and response logger for Parkour endpoints in journalctl | Pencatatan live request/response seluruh endpoint Parkour. |
| `a635f76` | 2026-11-18 | elmira | fix(envelope): populate cap_file when is_capture=True (/capture_image) while keeping empty on /get_plate | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `6a9d82b` | 2026-11-18 | elmira | perf(ocr): prioritize 65ms CCT_OCR before CHAR_OCR, fix 1-frame instant confirmation split bug, and disable post-confirm plate alignment loop | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `30cbfb3` | 2026-11-18 | elmira | fix(contract): enforce K4/K6 single-consumption on live tracks, reset state on delete_image, and remove late OCR resurrection | Penguatan kontrak transaksi tunggal & housekeeping file foto. |
| `2ae7018` | 2026-11-18 | elmira | perf(gate): guarantee <1s response on /get_plate even when camera is empty to respect Parkour 2s timeout | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `dbe8d66` | 2026-11-18 | elmira | fix(sync): get_plate reflects only what camera sees now; no fallback to previous vehicle record/image | Eliminasi data basi (stale plate) agar /get_plate selalu mencerminkan kondisi real-time. |
| `7d46f14` | 2026-11-18 | elmira | fix(contract): align ALPR 2.9 schema exactly to Parkour production logs | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `223c5ee` | 2026-11-18 | elmira | fix(envelope): revert duplicate capture key in get_plate and sync active track in capture flow | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `3359d35` | 2026-11-18 | elmira | fix(pipeline): sync live plate in get_plate, eliminate stale cache, block path traversal, and remove low-conf vehicle heuristic | Eliminasi data basi (stale plate) agar /get_plate selalu mencerminkan kondisi real-time. |
| `12db68d` | 2026-11-18 | elmira | fix(alpr_kit): harden get_plate, capture_image, get_image, and delete_image against path separators, missing keys, and cache bugs | Penguatan kontrak transaksi tunggal & housekeeping file foto. |
| `bd43436` | 2026-11-18 | elmira | fix(latency): eliminate plate executor queue backlog, multi-thread PyTorch on ARM, fail-fast CCT OCR, and sync active track in get_plate | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `d8db6c5` | 2026-11-17 | elmira | feat(pipeline): unify capture flow with deep single-vehicle detection and bump vehicle conf threshold to 0.48 | Stabilitas streaming RTSP CCTV Hikvision & kualitas resolusi OCR. |
| `bc6c805` | 2026-11-17 | elmira | perf(stream): auto-downscale 1080p frames to 720p (1280x720) for low-latency AI processing on Raspberry Pi | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `a0018d5` | 2026-11-17 | elmira | feat(ocr): add tolerance for valid prefix and digits without suffix (e.g. B 1585) | Peningkatan akurasi pembacaan plat Indonesia & validasi evaluasi. |
| `c470922` | 2026-11-17 | elmira | feat(api): update ALPR envelope version to ALPR 2.8 | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `7129979` | 2026-11-17 | elmira | feat(api): update ALPR envelope version from ALPR 2.9 to ALPR 1.0 | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `720beb2` | 2026-11-17 | elmira | fix(alpr): prevent stale plate caching in get_plate with TTL and live capture fallback | Eliminasi data basi (stale plate) agar /get_plate selalu mencerminkan kondisi real-time. |
| `1ecb05c` | 2026-11-17 | elmira | feat(api): clean response envelope to strictly contain pure data and response objects | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `27409c2` | 2026-11-17 | elmira | feat(api): match ALPR 2.9 JSON envelope exactly for Parkour src/service.rs compatibility | Penyelarasan skema JSON ALPR Kit 2.9 dengan service Parkour POS. |
| `014ec27` | 2026-11-17 | elmira | feat(api): ensure delete_image supports both image_paths array and image_path string | Penguatan kontrak transaksi tunggal & housekeeping file foto. |
| `b964943` | 2026-11-16 | elmira | feat(cctv): restore 1080p Channel 101 resolution and widen default ROI for crisp OCR | Stabilitas streaming RTSP CCTV Hikvision & kualitas resolusi OCR. |
| `ba17457` | 2026-11-16 | elmira | fix(capture): flush initial RTSP buffer in fallback capture to prevent black frames | Stabilitas streaming RTSP CCTV Hikvision & kualitas resolusi OCR. |
| `48f743c` | 2026-11-16 | elmira | chore: align default RTSP fallback to sub-stream 102 across backend | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `b581f1b` | 2026-11-13 | elmira | perf(cctv): switch to sub-stream 102 for ultra-fast <300ms OCR and support client stream_url override | Optimasi kecepatan deteksi & garansi latensi di bawah batas timeout Parkour. |
| `796b18b` | 2026-11-13 | elmira | feat(api): implement standard ALPR Kit v2.9 contract endpoints (/get_plate, /get_image, /delete_image, /capture_image) | Penguatan kontrak transaksi tunggal & housekeeping file foto. |
| `9f72fc7` | 2026-11-13 | elmira | feat(plate): support compact plate formatting without spaces (e.g. B1786CIC) | Pemeliharaan kode, stabilitas pipeline, & penyempurnaan sistem. |
| `20cda9e` | 2026-11-13 | elmira | chore: make start_backend.sh executable (+x) | Pemeliharaan kode, stabilitas pipeline, & penyempurnaan sistem. |
| `0241f77` | 2026-11-13 | elmira | fix(stream): resolve undefined ai_total_ms in /api/stream/capture and enable auto-start of CCTV stream | Stabilitas streaming RTSP CCTV Hikvision & kualitas resolusi OCR. |
| `3ae5013` | 2026-11-13 | elmira | feat(auth): support ANPR_AUTH_DISABLED=1 to run token-free in isolated gate LAN | Pemeliharaan kode, stabilitas pipeline, & penyempurnaan sistem. |
| `fdd0fde` | 2026-11-12 | elmira | revert: restore codebase to commit c2b2b4e state | Pemeliharaan kode, stabilitas pipeline, & penyempurnaan sistem. |
