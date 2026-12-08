# Panduan Lengkap Konfigurasi ANPR (`.env` & `config/`)

Dokumen ini menjelaskan seluruh parameter konfigurasi yang tersedia di file **`.env`** dan folder **`config/`**, nilai **Default**, arti setiap pilihan angka (`0`/`1`/`2`/`3`), serta cara mengaktifkan **Mode Stream Penuh** maupun **Mode Setengah On-Demand (Hemat CPU)**.

Teknisi cukup mengedit file konfigurasi tanpa perlu menyentuh kode Python (`backend/app.py`). Setelah selesai mengedit, **restart engine** agar perubahan berlaku.

---

## 1. Daftar File Konfigurasi

| File | Kegunaan |
| :--- | :--- |
| `.env` *(salin dari `.env.example`)* | Pengaturan global AI & sistem (`Adaptive Idle`, resolusi AI `640`/`384`, format plat, debug, performa CPU). **Tidak perlu diubah** saat tambah kamera. |
| `config/terminal_1.yaml` | Konfigurasi **Terminal 1 (Gate Masuk — Port 5000)**: IP kamera, username, password, port, ROI, folder snapshot, log harian, dan housekeeping. |
| `config/terminal_2.yaml` | Konfigurasi **Terminal 2 (Gate Keluar — Port 5001)**: IP kamera, username, password, port, ROI, folder snapshot, log harian, dan housekeeping. |
| `config/terminal_3.yaml` | Konfigurasi **Terminal 3 (Gate 3 — Port 5002)**: IP kamera, username, password, port, ROI, folder snapshot, log harian, dan housekeeping. |
| `config/terminal_4.yaml` | Konfigurasi **Terminal 4 (Gate 4 — Port 5003)**: IP kamera, username, password, port, ROI, folder snapshot, log harian, dan housekeeping. |
| `config/cameras.yaml` | Konfigurasi **Mode 1 Proses Hemat RAM** (Gate Masuk `:5000` + Gate Keluar `:5001` + Dashboard `:5050`, termasuk IP/user/password masing-masing). |

---

## 2. Cara Mengaktifkan Mode Kerja (Stream Penuh vs Setengah On-Demand)

### A. Mode Setengah On-Demand / Hemat CPU — *(DEFAULT & REKOMENDASI)*
Koneksi kamera RTSP tetap stand-by di latar belakang agar respons `/get_plate` dari Parkour **selalu `< 1 detik` (anti-timeout)**, namun:
- **AI otomatis istirahat saat gerbang kosong** dan baru aktif saat ada gerakan/mobil masuk ROI (`ANPR_ADAPTIVE_IDLE=1`),
- **Video Live ke Browser Dashboard (`/api/live_stream`) bekerja On-Demand (Lazy JPEG)** — 0 beban encoding saat tidak ada yang membuka Dashboard.

**Cara mengaktifkan di `.env`:**
```env
ANPR_AUTO_START_CCTV=1
ANPR_AUTO_START_GATES=1
ANPR_ADAPTIVE_IDLE=1
ANPR_IDLE_POLL_SEC=0.50
```

### B. Mode Stream Penuh (Full Real-Time Tanpa Istirahat)
Kamera RTSP **dan AI deteksi** berjalan terus-menerus tanpa jeda idle meskipun gerbang kosong. Cocok hanya untuk PC dengan spesifikasi tinggi / memiliki **GPU NVIDIA** (tidak disarankan di PC CPU-only 8 GB atau Raspberry Pi karena CPU selalu tinggi).

**Cara mengaktifkan di `.env`:**
```env
ANPR_AUTO_START_CCTV=1
ANPR_AUTO_START_GATES=1
ANPR_ADAPTIVE_IDLE=0
```

### C. Mode Startup Kamera Manual (`ANPR_AUTO_START_CCTV=0`)
Kamera tidak langsung menyambung saat engine baru menyala (berguna untuk pengujian offline/upload foto manual). Begitu endpoint `/get_plate` pertama kali dipanggil atau tombol start di Dashboard diklik, kamera akan otomatis tersambung ke stream.

```env
ANPR_AUTO_START_CCTV=0
ANPR_AUTO_START_GATES=0
```

---

## 3. Kamus Lengkap Parameter `.env` (Default & Pilihan Nilai)

### A. Kamera CCTV & Port (Diatur di 1 File YAML Per-Terminal)
Teknisi cukup membuka **1 file YAML** (misal `config/terminal_3.yaml` atau salinan amannya `config/terminal_3.local.yaml`) lalu isi 4 kolom utama berikut:

```yaml
port: 5002

camera:
  ip: "192.168.110.64"
  username: "admin"
  password: "PasswordKamera"
  channel: 101      # 101 = Main Stream HD 1080p (PC) | 102 = Sub Stream (ringan)
  rtsp_port: 554
```

| Parameter | Default | Pilihan / Format | Keterangan |
| :--- | :--- | :--- | :--- |
| `port` *(YAML)* | `5000`..`5003` | Angka port bebas | Port HTTP REST API terminal tersebut (samakan di Dispenser Parkour). |
| `camera.ip` *(YAML)* | *(IP kamera)* | IPv4 kamera | IP kamera Hikvision CCTV (misal `192.168.110.64`). |
| `camera.username` *(YAML)* | `admin` / `userserver` | Teks username | Username login CCTV kamera tersebut. |
| `camera.password` *(YAML)* | *(isi lokal)* | String password | Password login CCTV kamera tersebut (jangan commit password asli ke Git). |
| `camera.channel` *(YAML)* | **`101`** | `101` / `102` | **`101`** = Main Stream HD 1080p *(Default PC)*, **`102`** = Sub Stream *(ringan)*. |
| `ANPR_CCTV_STREAM_URL` *(`.env`)* | *(kosong)* | URL RTSP penuh | Hanya dipakai bila menjalankan 1 kamera **tanpa file YAML** (misal Raspberry Pi). |
| `ANPR_AUTO_START_CCTV` *(`.env`)* | **`1`** | `1` / `0` | **`1`** = Stream otomatis jalan saat boot.<br>**`0`** = Tidak auto-start saat boot (manual). |
| `ANPR_AUTO_START_GATES` *(`.env`)* | **`1`** | `1` / `0` | **`1`** = Semua gate di `config/*.yaml` otomatis menyambung.<br>**`0`** = Gate diam saat start. |

### B. Area Deteksi / ROI (Kotak Biru)
Skala normalisasi **`0.00` s/d `1.00`** (`0.00` = tepi paling atas/kiri, `1.00` = tepi paling bawah/kanan). Syarat wajib: `YMIN < YMAX` dan `XMIN < XMAX`. Isi `0.00` s/d `1.00` untuk mendeteksi seluruh layar.

| Parameter | Default | Rentang | Keterangan |
| :--- | :---: | :---: | :--- |
| `ANPR_ROI_YMIN` | **`0.10`** | `0.00` – `0.90` | Batas **ATAS** kotak deteksi (`0.10` = 10% dari atas). |
| `ANPR_ROI_XMIN` | **`0.15`** | `0.00` – `0.90` | Batas **KIRI** kotak deteksi (`0.15` = 15% dari kiri). |
| `ANPR_ROI_YMAX` | **`0.90`** | `0.10` – `1.00` | Batas **BAWAH** kotak deteksi (`0.90` = 90% dari atas). |
| `ANPR_ROI_XMAX` | **`0.95`** | `0.10` – `1.00` | Batas **KANAN** kotak deteksi (`0.95` = 95% dari kiri). |

### C. Resolusi AI & Format Output Plat
| Parameter | Default | Pilihan Nilai | Keterangan |
| :--- | :---: | :---: | :--- |
| `ANPR_IMG_SIZE` & `ANPR_VEHICLE_STREAM_IMGSZ` | **`640`** *(PC)*<br>**`384`** *(Raspi)* | `384` / `640` | **`384`** = Ringan & hemat CPU ~30–40% *(wajib di Raspberry Pi 4)*.<br>**`640`** = Lebih tajam untuk plat agak jauh *(PC/Server)*. |
| `ANPR_COMPACT_PLATE` | **`1`** | `1` / `0` | **`1`** = Tanpa spasi, misal `B2092TOH` *(Default standar Parkour)*.<br>**`0`** = Pakai spasi, misal `B 2092 TOH`. |

### D. Debug, Logging & Housekeeping
| Parameter | Default | Pilihan / Rentang | Keterangan |
| :--- | :---: | :---: | :--- |
| `ANPR_LOG_VERBOSE` | **`0`** | `0` / `1` | **`0`** = Log ringkas produksi (hemat storage).<br>**`1`** = Log detail debug setiap frame (khusus troubleshooting). |
| `ANPR_HEARTBEAT_SEC` | **`60`** | `10` – `300` detik | Interval cetak status `[HEARTBEAT]` di log saat engine aktif. |
| `ANPR_DEBUG_AUDIT` / `ANPR_DEBUG_CROPS` | **`0`** | `0` / `1` | **`0`** = Nonaktif (hemat disk). **`1`** = Simpan log audit / gambar crop plat. |
| `logging.log_dir` *(YAML)* | `output/terminal_1/logs` | Path relatif / absolut | Lokasi folder file log harian (rolling 10 hari: hari ke-11 hapus hari ke-1). |
| `housekeeping.retention_days` *(YAML)* | **`10`** | Angka hari | Lama penyimpanan otomatis snapshot foto sebelum dihapus. |
| `housekeeping.max_disk_mb` *(YAML)* | **`5000`** | Angka MB | Batas keras kuota folder snapshot (5 GB); file terlama otomatis terhapus bila terlampaui. |

### E. Server HTTP, Port & Keamanan LAN
| Parameter | Default | Pilihan Nilai | Keterangan |
| :--- | :---: | :---: | :--- |
| `ANPR_BIND_HOST` | **`0.0.0.0`** | `0.0.0.0` / `127.0.0.1` | **`0.0.0.0`** = Bisa diakses seluruh LAN (Parkour & Dashboard).<br>**`127.0.0.1`** = Hanya bisa diakses dari komputer itu sendiri. |
| `ANPR_PORT` *(atau `port:` di YAML)* | **`5000`** *(Gate 1)*<br>**`5001`** *(Gate 2)* | Port bebas (`5000`, `5001`, `5002`, `8080`, dll.) | **Bisa diubah** selama tidak bentrok dengan service lain. **Wajib** samakan juga port di setting Dispenser Parkour! |
| `ANPR_AUTH_DISABLED` | **`1`** | `1` / `0` | **`1`** = Bebas token *(wajib untuk LAN offline Parkour)*.<br>**`0`** = Wajib kirim header token `ANPR_API_TOKEN`. |

### F. Performa & Stabilitas Hardware *(Sebaiknya Biarkan Default)*
| Parameter | Default | Pilihan Nilai | Keterangan |
| :--- | :---: | :---: | :--- |
| `ANPR_ADAPTIVE_IDLE` | **`1`** | `1` / `0` | **`1`** = Setengah On-Demand / Hemat CPU aktif saat kosong.<br>**`0`** = Stream penuh terus-menerus tanpa idle. |
| `ANPR_IDLE_POLL_SEC` | **`0.50`** | `0.20` – `1.00` detik | Jeda cek ulang gerakan saat gerbang kosong (makin besar makin hemat CPU). |
| `ANPR_STREAM_FRAME_SKIP` | **`2`** | `1` / `2` / `3` | **`1`** = Proses semua frame (~25 FPS, paling berat).<br>**`2`** = Proses 1 dari 2 frame (~12.5 FPS, seimbang & anti-lag).<br>**`3`** = Proses 1 dari 3 frame (~8 FPS, paling hemat CPU). |
| `ANPR_TORCH_THREADS` | **`1`** *(Raspi)*<br>**`2`** *(PC)* | `1` – `4` | Batas thread CPU PyTorch (`1` paling adem di Raspi 4; `2` ideal di PC 2 kamera). |
| `OPENCV_NUM_THREADS` | **`1`** | `1` – `2` | Batas thread internal OpenCV agar tidak berebut CPU dengan PyTorch. |
| `DISABLE_PADDLE` | **`1`** | `1` / `0` | **`1`** = Pakai RapidOCR ONNX ringan *(wajib `1` di Raspi)*.<br>**`0`** = Izinkan PaddleOCR berat. |
| `SKIP_WARMUP` | **`1`** | `1` / `0` | **`1`** = Lewati pemanasan dummy agar boot cepat.<br>**`0`** = Jalankan 1x tes dummy saat boot. |
| `OPENCV_FFMPEG_CAPTURE_OPTIONS` | `'rtsp_transport;tcp\|fflags;nobuffer\|flags;low_delay'` | *(Jangan diubah)* | Memaksa protokol TCP & tanpa buffer agar stream bebas lag dan tidak pecah biru. |

---

## 4. Cara Menerapkan Perubahan
- **Di Raspberry Pi / Linux:** `sudo systemctl restart anpr.service`
- **Di PC Windows:** Tutup jendela terminal ANPR lalu jalankan ulang `start_multi_terminals.bat` (atau `start_multi_gates_hemat_ram.bat`).
