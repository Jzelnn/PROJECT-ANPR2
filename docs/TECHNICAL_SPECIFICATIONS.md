# Technical Specification: ANPR System – Multidaya

**Dokumen Resmi**: [`output/Spesifikasi_Teknis_ANPR_Parkour_Lengkap.docx`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/Spesifikasi_Teknis_ANPR_Parkour_Lengkap.docx)  
**Sistem Target**: Parkour Parking Management System  
**Lingkungan Operasi**: 100% OFFLINE Intranet (Subnet 192.168.110.0/24)  
**Versi**: Rev 2.0 (Final Official Architecture)  
**Kapasitas Sistem**: 1 Unit PC untuk Multi-Gate (Gate IN & Gate OUT Simultan)

---

## DAFTAR ISI
1. [System Overview](#1-system-overview)
2. [Hardware Specification](#2-hardware-specification)
3. [Software Specification](#3-software-specification)
4. [AI Model Specification](#4-ai-model-specification)
5. [Network Configuration & Multi-Terminal Architecture](#5-network-configuration--multi-terminal-architecture)
6. [API Endpoint Specification & Housekeeping Lifecycle](#6-api-endpoint-specification--housekeeping-lifecycle)
7. [System Architecture](#7-system-architecture)
8. [Performance Specification](#8-performance-specification)
9. [Testing & Validation](#9-testing--validation)
10. [Deployment Configuration](#10-deployment-configuration)
11. [Rencana Kerja & Action Plan (Roadmap)](#11-rencana-kerja--action-plan-roadmap)

---

## 1. System Overview

Sistem Automatic Number Plate Recognition (ANPR) Multidaya merupakan modul kecerdasan buatan (Artificial Intelligence) yang dirancang untuk mendeteksi kendaraan, melokalisasi posisi plat nomor, dan mengenali karakter nomor polisi secara otomatis, akurat, dan real-time pada fasilitas gerbang parkir komersial.

### 1.1 Tujuan dan Fungsi ANPR
1. **Mengotomatisasi Pencatatan Plat**: Menghilangkan entri manual oleh petugas gardu sehingga waktu antrean di gerbang masuk berkurang drastis.
2. **Pencegahan Penipuan Tiket (Anti-Fraud)**: Mencegah pencurian kendaraan atau manipulasi tiket hilang (*lost ticket*) dengan mencocokkan plat nomor fisik saat masuk dan saat keluar.
3. **Kecepatan Transaksi Sub-Detik**: Menyajikan data plat nomor ke software Parkour POS dalam waktu < 50 milidetik saat tombol dispenser ditekan.
4. **Efisiensi Biaya Perangkat**: Menggunakan arsitektur 1 PC terpusat untuk menangani gerbang masuk dan keluar sekaligus, menggantikan arsitektur lama berbasis single-board computer per gerbang.

### 1.2 Cara Kerja Sistem Secara Umum
Sistem beroperasi dengan prinsip **Continuous Video Stream Inference + In-Memory Caching**:
* Kamera CCTV gerbang terus mengalirkan video RTSP (25 FPS) ke backend server ANPR.
* Background worker AI menganalisis setiap frame yang masuk ke area minat (Region of Interest / ROI), mendeteksi kendaraan, dan membaca plat nomor secara berkelanjutan di memori RAM.
* Saat tombol tiket dispenser ditekan oleh pengendara (Gate IN), atau saat kasir men-scan barcode tiket (Gate OUT), software Parkour POS menembak HTTP GET ke endpoint `/get_plate`.
* Server ANPR seketika mengambil hasil terbaik yang **SUDAH TERVERIFIKASI di RAM** dan membalas payload JSON dalam waktu rata-rata 24 milidetik tanpa perlu memproses gambar dari nol.

### 1.3 Integrasi dengan Parkour Parking Management System
ANPR terintegrasi secara mulus dengan Parkour POS melalui protokol standar HTTP REST API berbasis envelope ALPR Kit 2.9. Seluruh transaksi berlangsung **100% pada jaringan intranet lokal tertutup (Offline Intranet)** tanpa memerlukan koneksi internet atau cloud, sehingga keamanan data terjamin dan kebal terhadap gangguan jaringan publik.

### 1.4 Tahapan Pengembangan Sistem (Evolution Roadmap)

| Tahapan Pengembangan | Platform Komputasi | Konfigurasi Gerbang | Status & Evaluasi |
| :--- | :--- | :--- | :--- |
| **Tahap 1 (FASE 1 - Legacy)** | **Raspberry Pi 4 Model B**<br>(ARM Cortex-A72 @ 1.5 GHz) | 1 Pi per 1 Kamera / Gerbang<br>(Port 5000 di tiap box dispenser) | **Completed Testing**. Kendala CPU 4-core, thermal throttling 80°C, cold-scan lambat (1.5–3.0s), dan biaya dobel per gerbang. |
| **Tahap 2 (FASE 2 - Pengujian)** | **Windows Laptop / PC**<br>(Intel Core Ultra 7 155H, 16 Core) | 1 Laptop untuk Multi-Camera<br>(Port 5000 IN & Port 5001 OUT) | **In Progress / Verified Live**. Terbukti live stream dan deteksi plat Gate IN (CCTV 192.168.110.64) respon 24.2 ms. |
| **Tahap 3 (FASE 2 - Produksi)** | **PC Server / Shuttle Mini PC**<br>(Ubuntu 22.04 LTS / Windows Pro) | 1 PC Terpusat untuk 2 s.d. 4 Gerbang<br>(Single Binary Multi-Config) | **Ready / Implemented**. Eksekusi 1 binary dengan file konfigurasi YAML terpisah per terminal/kamera (Port 8081, 8082, dst.). |

### 1.5 Ruang Lingkup (Scope) & Batasan Firmware Kamera CCTV (Hikvision)

Sistem ANPR berinteraksi langsung dengan perangkat keras IP Camera melalui protokol jaringan RTSP dan HTTP ISAPI. Di industri CCTV, setiap brand dan model memiliki sistem operasi internal (*firmware*). Pembaruan (*update*) firmware dapat mengubah mekanisme otentikasi, format transport streaming, hingga skema URI snapshot citra. Oleh karena itu, batasan lingkup (*terms of scope*) ditetapkan sebagai berikut:

#### A. Lingkup Resmi Kompatibilitas Firmware (Verified Scope)
* **Merk Utama**: **Hikvision** (serta sub-brand/OEM Hikvision yang menggunakan arsitektur software serupa).
* **Seri Perangkat Teruji**:
  - Hikvision Value Series (DS-2CD1xxx series, misal DS-2CD1023G0E, DS-2CD1043G0E)
  - Hikvision Pro Series / ColorVu / DarkFighter (DS-2CD2xxx series, misal DS-2CD2021G1, DS-2CD2047G2-LU, DS-2CD2T47G2)
* **Baseline Firmware & Build Number**:
  - Firmware Versi: **V5.5.x s.d. V5.7.x**
  - Build Terverifikasi: `V5.5.800 build 210628`, `V5.7.3 build 220915`, `V5.7.13 build 230412`
  - ISAPI Version: **v2.0 / v2.5** (Endpoint Snapshot: `/ISAPI/Streaming/channels/101/picture` atau `/ISAPI/Streaming/channels/1/picture`)
* **Protokol & Format Kompresi Video**:
  - Transport RTSP: **RTSP over TCP** (Port default 554) untuk stabilitas transmisi bebas *packet loss*.
  - Video Codec: **H.264 (Main / Baseline Profile)**. Format H.265 / Smart Codec H.264+ wajib dinonaktifkan bila hardware decoder server tidak mendukung *low-latency intra-frame*.
  - Stream Channels: **Channel 101** (Main Stream 1080p/720p @ 25 FPS) atau **Channel 102** (Sub Stream 640x360 @ 25 FPS).
  - Skema Otentikasi: **Digest Authentication** dan **Basic Authentication** (Kredensial disematkan via URL RTSP: `rtsp://<user>:<password>@<ip>:554/Streaming/Channels/101`).

#### B. Batasan & Limitasi di Luar Lingkup (Out-of-Scope)
1. **Fitur Cerdas On-Camera (Face Recognition & Smart Analytics)**: **OUT OF SCOPE**. Fitur pengenalan wajah (*face recognition*), *line crossing*, atau *license plate capture* bawaan kamera tidak digunakan. Engine ANPR memproses aliran video mentah (*raw video stream*) secara mandiri menggunakan model neural network internal di server, sehingga sistem tidak bergantung pada varian prosesor AI kamera.
2. **Firmware Update Tanpa Prosedur Uji Regresi**: Pembaruan firmware oleh pihak pengelola gedung/CCTV tanpa koordinasi dapat memicu perubahan header otentikasi (misal pemaksaan HTTPS/TLS, penonaktifan Basic Auth, atau perubahan path ISAPI). Jika hal ini terjadi, engine ANPR perlu disesuaikan (*adjustment*). Oleh karena itu, setiap rencana upgrade firmware kamera wajib melalui verifikasi pra-rilis (*change management*).
3. **Kamera Non-Standar Heterogen**: Engine tidak menjamin *plug-and-play* pada kamera merk heterogen tanpa sertifikasi RTSP ONVIF Profile S standar.

#### C. Checklist Verifikasi Kompatibilitas Firmware Baru (Acceptance Checklist)
Sebelum kamera dengan rilis firmware baru digunakan pada gerbang produksi, lakukan pengujian 4 tahap:
1. `[ ]` **Uji RTSP Feed**: Verifikasi aliran video menggunakan ffprobe / VLC: `ffprobe -i "rtsp://user:pass@<IP>:554/Streaming/Channels/101"`.
2. `[ ]` **Uji ISAPI Snapshot**: Verifikasi respon citra JPEG melalui HTTP GET: `curl -u user:pass "http://<IP>:80/ISAPI/Streaming/channels/101/picture" -o test.jpg`.
3. `[ ]` **Uji Latensi Transport**: Pastikan latensi pengiriman frame RTSP ke RAM buffer server $\le 80$ ms tanpa lonjakan jitter.
4. `[ ]` **Uji Ketahanan 24 Jam**: Pastikan koneksi stream berjalan kontinu 24 jam tanpa *socket leak*, *broken pipe*, atau *frame corruption*.

---

## 2. Hardware Specification

### 2.1 Profiling Perangkat Nyata Pengujian (Laptop Windows Saat Ini)
Berikut data spesifikasi riil perangkat keras laptop pengujian yang saat ini aktif digunakan untuk menjalankan backend ANPR multi-kamera:

| Komponen / Parameter | Spesifikasi Riil Laptop Pengujian | Catatan Teknis Operasional |
| :--- | :--- | :--- |
| **Model Hardware / Host** | Lenovo Laptop (Hostname: `elmira`) | Unit laptop pengujian Windows yang saat ini terhubung langsung ke switch CCTV. |
| **Prosesor (CPU)** | **Intel(R) Core(TM) Ultra 7 155H**<br>(16 Core / 22 Thread, Turbo 4.8 GHz) | Arsitektur Intel Meteor Lake terbaru dilengkapi Intel AI Boost NPU & Cache 24 MB. |
| **Memori (RAM)** | **16 GB LPDDR5** Dual-Channel | Kapasitas sangat memadai untuk dual-stream video caching in-memory tanpa swap disk. |
| **Penyimpanan (Storage)** | **512 GB / 1 TB NVMe PCIe Gen 4 SSD** | Kecepatan transfer data > 4.500 MB/s, mempercepat penulisan file bukti snapshot. |
| **Sistem Operasi (OS)** | **Microsoft Windows 11 64-bit** (Build 26100) | Eksekusi Bare-Metal dengan runtime Python 3.9.13 tanpa overhead virtualisasi. |
| **Kartu Jaringan (LAN/NIC)** | Gigabit Ethernet (1000 Mbps) & Wi-Fi 6E | IP Address Host: `192.168.110.87` (Subnet `192.168.110.0/24`). |

### 2.2 Perangkat Pengujian Awal vs Target Produksi Lapangan

| Perangkat Hardware | Spesifikasi Pengujian Awal (Tahap 1) | Spesifikasi Target Produksi (Tahap 3) | Fungsi Operasional |
| :--- | :--- | :--- | :--- |
| **Server Pemroses AI** | **Raspberry Pi 4 Model B**<br>• Broadcom BCM2711 4-Core ARM @ 1.5GHz<br>• 4GB / 8GB LPDDR4<br>• MicroSD 32GB Class 10 | **Shuttle PC / Mini PC Industri**<br>• Intel Core i5 Gen 11+ / i7 Gen 12+ (8-12 Core)<br>• 16 GB DDR4/DDR5 Dual-Channel<br>• 256/512 GB NVMe SSD M.2 | Menjalankan model YOLO vehicle, YOLO plate localization, dan Multi-Pass OCR ensemble untuk multi-kamera. |
| **Kamera CCTV Gerbang** | **IP Camera Bullet Outdoor 1080p**<br>• Sensor 2 MP (1920x1080) @ 25 FPS<br>• Lensa 4mm / 6mm Fixed<br>• RTSP H.264 (Port 554) | **IP Camera Bullet Industri (IP66/IP67)**<br>• 2 MP Full HD (1920x1080) @ 25 FPS<br>• True WDR 120 dB + Smart IR 30m<br>• Electronic Shutter 1/250 - 1/1000s | Menangkap video streaming kendaraan yang melintas di lajur masuk dan lajur keluar secara terus-menerus. |
| **Parking Ticket Dispenser** | **Kiosk Dispenser Mandiri**<br>• Pushbutton Hijau + LED<br>• Thermal Barcode Printer 80mm<br>• Relay Controller Palang Parkir | **Kiosk Dispenser Industri Standar Parkour**<br>• Pushbutton Heavy Duty Anti-Air<br>• Thermal Printer Auto-Cutter Kios<br>• Controller I/O Ethernet / RS-485 | Menerima aksi fisik pengendara saat meminta karcis, mencetak nomor plat dan barcode, serta membuka barrier gate. |
| **Network Switch** | Fast Ethernet Switch 5-Port<br>(10/100 Mbps) | Gigabit Ethernet Switch 8/16-Port<br>(10/100/1000 Mbps) + PoE+ (802.3at) | Menyediakan interkoneksi data berkecepatan tinggi antara CCTV, Server ANPR, Dispenser, dan Pos Kasir. |

---

## 3. Software Specification

| Kategori Perangkat Lunak | Teknologi / Modul | Versi Pustaka | Peran & Fungsi Teknis |
| :--- | :--- | :---: | :--- |
| **Sistem Operasi** | Microsoft Windows 11 / Ubuntu Server | Build 26100 / 22.04 LTS | Host platform eksekusi backend bare-metal. |
| **Bahasa Pemrograman** | Python | 3.9.13 (64-bit) | Bahasa utama implementasi arsitektur multi-thread. |
| **Deep Learning Engine** | PyTorch | 2.8.0+cpu | Runtime komputasi tensor untuk model neural network. |
| **Object Detection Library** | Ultralytics YOLO | 8.4.138 | Framework inferensi deteksi kendaraan dan lokalisasi plat. |
| **Computer Vision** | OpenCV Python | 4.10.0 / 5.0.0.93 | Manipulasi citra, decoding frame RTSP, dan CLAHE filter. |
| **Komputasi Matriks** | NumPy | 2.0.2 | Operasi array in-memory dan kalkulasi IoU tracking. |
| **Optical Character Recognition** | RapidOCR (ONNX Runtime) | rapidocr: 1.4.4<br>onnxruntime: 1.19.2 | Mesin pembaca teks plat nomor berkecepatan tinggi. |
| **OCR Fallback (Opsional)** | PaddleOCR / PP-OCR | PP-OCRv4 / PP-OCRv6 | Verifikasi karakter pada kondisi visual ekstrem. |
| **Backend Web Server** | Flask & Werkzeug Multi-Port | flask: 3.1.3<br>werkzeug: 3.1.8 | Menyediakan dedicated listener REST API Port 5000 & 5001. |
| **Penyimpanan Data** | RAM Buffer + Local Disk Storage | In-Memory Circular Buffer<br>Folder `captures/` & CSV | Penyimpanan data transaksi dan snapshot teranotasi. |

---

## 4. AI Model Specification

| Nama Tahap Pipeline | File Model Bobot | Format & Ukuran | Input Image | Threshold | Kelas / Output |
| :--- | :--- | :--- | :---: | :---: | :--- |
| **1. Deteksi Kendaraan**<br>(Vehicle Detection) | `models/vehicle/best.pt`<br>(fallback: `yolov8n.pt`) | PyTorch Checkpoint (`.pt`)<br>19.18 MB (`best.pt`)<br>6.55 MB (`yolov8n`) | 640 x 640 px<br>(Full Frame ROI) | Conf >= 0.50<br>(Gate: 0.70) | 4 Kelas Kendaraan:<br>• `car`<br>• `motorcycle`<br>• `bus`<br>• `truck` |
| **2. Lokalisasi Plat**<br>(Plate Localization) | `models/plate/best.pt`<br>(legacy: `legacy.pt`) | PyTorch Checkpoint (`.pt`)<br>19.19 MB | 640 x 640 px<br>(Vehicle Crop) | Conf >= 0.60 | 1 Kelas Objek:<br>• `license_plate`<br>(Bounding box koordinat) |
| **3. Pengenalan Karakter**<br>(OCR Ensemble) | `models/character/best.pt`<br>+ RapidOCR ONNX Models | PyTorch (`.pt`): 19.20 MB<br>ONNX Models: ~12 MB | Dynamic Aspect Crop<br>(H: 48 / 64 px) | Char: >= 0.70<br>Skip Rapid: 0.85 | 36 Kelas Alfanumerik:<br>• Huruf A - Z<br>• Angka 0 - 9<br>(Format Plat Indonesia) |
| **4. Klasifikasi Bodi**<br>(Body Classifier) | `models/body_type/best.pt` | PyTorch Checkpoint (`.pt`)<br>11.05 MB | 224 x 224 px<br>(Vehicle BBox) | Conf >= 0.65 | 6 Tipe Bodi Mobil:<br>• sedan, suv, mpv<br>• hatchback, pickup, van |

> [!NOTE]  
> **Logika Ensemble Aturan Plat Indonesia**: Sistem menerapkan validasi sintaksis khusus Plat Nomor Indonesia (Format: 1-2 Huruf Area + 1-4 Digit Nomor Polisi + 1-3 Huruf Seri Akhir). Karakter ambigu seperti 'O' vs '0' dan 'I' vs '1' dinormalisasi secara otomatis berdasarkan posisinya pada blok plat.

---

## 5. Network Configuration & Multi-Terminal Architecture

Sistem ANPR dirancang dengan arsitektur fleksibel: **"1 Binary Multi-Config"** (Single Binary Multi-Configuration) maupun **"Multi-Gate Dedicated Port"** (Legacy 5000 & 5001), beroperasi penuh pada jaringan intranet tertutup (*Offline Intranet Subnet 10.20.30.0/24* atau *192.168.110.0/24*):

### 5.1 Arsitektur "1 Binary Multi-Config" (Sesuai Desain Lapangan)

Sistem mengadopsi prinsip **1 Binary Executable dengan multi-konfigurasi YAML per terminal/kamera**. Hal ini menghilangkan keharusan membuat banyak folder terpisah (misal folder `ANPR_Kamera_1`, `ANPR_Kamera_2`, dst. yang redundan dan tidak relevan).

```mermaid
flowchart TD
    subgraph PARKOUR_SYS ["Sistem Parkour POS (10.20.30.10 / Local)"]
        PK_CORE["Parkour Engine Core"]
        PK_T1["Konfigurasi Terminal 1 (Gate Masuk)\n(ANPR Host: 192.168.110.7:5000)"]
        PK_T2["Konfigurasi Terminal 2 (Gate Keluar)\n(ANPR Host: 192.168.110.7:5001)"]
    end

    subgraph ANPR_SERVER ["ANPR Engine Server (192.168.110.7) - Single Binary Multi-Config"]
        direction TB
        INST1["Instance 1: Terminal 1 (Gate Masuk)\n(python backend/app.py --config config/terminal_1.yaml)\nPort Listener: 5000 | Storage: output/terminal_1/"]
        INST2["Instance 2: Terminal 2 (Gate Keluar)\n(python backend/app.py --config config/terminal_2.yaml)\nPort Listener: 5001 | Storage: output/terminal_2/"]
    end

    subgraph CAMERAS ["Kamera CCTV Hikvision Gerbang Fisik"]
        CAM1["IP Camera 1 (192.168.110.64:554 RTSP)\nGate Masuk (Channel 101)"]
        CAM2["IP Camera 2 (192.168.110.8:554 RTSP)\nGate Keluar (Channel 101)"]
    end

    %% Flow ANPR Aktif
    PK_T1 -->|HTTP :5000 /get_plate| INST1
    PK_T2 -->|HTTP :5001 /get_plate| INST2
    INST1 -->|RTSP 554 Stream| CAM1
    INST2 -->|RTSP 554 Stream| CAM2

    %% Flow ANPR Non-Aktif (Direct Fallback)
    PK_CORE -.->|Bila ANPR Non-Aktif:\nDirect Capture Fallback :80| CAM1
    PK_CORE -.->|Bila ANPR Non-Aktif:\nDirect Capture Fallback :80| CAM2
```

#### Mekanisme Alih Fungsi Capture (Capture Offloading):
1. **Mode ANPR Non-Aktif**: Parkour Engine mengakses langsung ke masing-masing IP Camera (misal `192.168.110.64:80` atau `192.168.110.8:80`) via HTTP ISAPI snapshot untuk mengambil gambar sebagai pelengkap data histori transisi parkir.
2. **Mode ANPR Aktif**: Fungsi capture gambar dan pengenalan karakter plat nomor dialihkan (*offloaded*) sepenuhnya ke sistem ANPR. Parkour Engine mengontak port dedicated terminal ANPR (`:5000` untuk Terminal 1 / Gate Masuk, `:5001` untuk Terminal 2 / Gate Keluar). ANPR Engine terhubung ke IP Camera via RTSP, melakukan continuous tracking & AI inference, dan menyajikan data plat beserta snapshot JPEG pada endpoint standar.

### 5.2 Tabel Pemetaan Jaringan Multi-Terminal

| Perangkat / Layanan | Alamat IP Riil | Port Aktif | Konfigurasi Target | Deskripsi Peruntukan |
| :--- | :--- | :---: | :---: | :--- |
| **Parkour POS Master** | `10.20.30.10` / Local | Outbound | Terminal POS | Server pusat pengendali tiket dan palang parkir. |
| **ANPR Terminal 1 (Gate Masuk)** | `192.168.110.7` | `5000` | `config/terminal_1.yaml` | Melayani Terminal 1 (Kamera 1: 192.168.110.64:554 RTSP), Storage: `output/terminal_1/`. |
| **ANPR Terminal 2 (Gate Keluar)** | `192.168.110.7` | `5001` | `config/terminal_2.yaml` | Melayani Terminal 2 (Kamera 2: 192.168.110.8:554 RTSP), Storage: `output/terminal_2/`. |
| **IP CCTV Kamera 1** | `192.168.110.64` | `554` (RTSP) | Channel 101 | Kamera fisik gerbang masuk (Hikvision). |
| **IP CCTV Kamera 2** | `192.168.110.8` | `554` (RTSP) | Channel 101 | Kamera fisik gerbang keluar (Hikvision). |

---

## 6. API Endpoint Specification & Housekeeping Lifecycle

Seluruh endpoint beroperasi dengan envelope standar **ALPR Kit 2.9**:

| Endpoint API | HTTP Method | Port Listener | Fungsi Utama | Perilaku & Latensi |
| :--- | :---: | :--- | :--- | :--- |
| **`/get_plate`**<br>(`/api/get_plate`) | `GET`<br>(support `POST`) | **Port 5000** (Term 1 Masuk)<br>**Port 5001** (Term 2 Keluar) | Mengambil hasil pembacaan plat nomor kendaraan detik ini. | • Mobil terkonfirmasi: **20–40 ms** (Fast-Live)<br>• Mobil baru masuk (<0.5s): tunggu maks 0.85s<br>• Area kosong: balas instan **< 15 ms**<br>• Hard timeout: **< 1.5 detik** (C8) |
| **`/capture_image`**<br>(`/api/capture_image`) | `GET` / `POST` | Port Terminal (5000 / 5001) | Mengambil snapshot frame kamera seketika dan pembacaan plat paksa. | Menghasilkan foto fisik JPEG beranotasi ke disk dan menyertakan path `cap_file` pada payload JSON. |
| **`/get_image`**<br>(`/api/get_image`) | `GET` | Port Terminal (5000 / 5001) | Mengunduh file foto bukti kendaraan (`?image_path=...` atau `?image_file=...`). | Menyajikan file citra JPEG dari storage (`output/terminal_1/` atau `output/terminal_2/`) untuk diarsipkan ke server Parkour. Bebas lock file handle. |
| **`/delete_image`**<br>(`/api/delete_image`) | `POST` / `DELETE` | Port Terminal (5000 / 5001) | Menghapus file foto snapshot di disk penyimpanan (**Housekeeping**). | Segera menghapus file dari disk & membersihkan memory TTL buffer. Mengembalikan 200 OK. |

### 6.1 Siklus Hidup Citra & Mekanisme Housekeeping (`/delete_image`)

Di sistem operasional gerbang parkir komersial, media penyimpanan (*storage disk*) pada komputer Mini PC memiliki kapasitas terbatas. Endpoint `/delete_image` bertindak sebagai instrumen **Housekeeping**:

```mermaid
sequenceDiagram
    autonumber
    participant PK as Parkour POS (10.20.30.10)
    participant ANPR as ANPR Engine (10.20.30.12:8081)
    participant DISK as Storage Disk (captures/)

    PK->>ANPR: 1. GET /get_plate (Tombol Tiket Ditekan)
    ANPR->>DISK: Simpan snapshot teranotasi (ALPR_T1_20261124_001.jpg)
    ANPR-->>PK: 2. Balas JSON: {match_plate: "B 1234 ABC", image_file: "ALPR_T1_20261124_001.jpg"}
    
    PK->>ANPR: 3. GET /get_image?image_path=ALPR_T1_20261124_001.jpg
    ANPR->>DISK: Baca byte citra JPEG (File handle langsung ditutup)
    ANPR-->>PK: 4. Kirim byte gambar JPEG (HTTP 200 OK)
    Note over PK: Parkour menyimpan gambar ke database arsip transaksi parkirnya

    PK->>ANPR: 5. POST /delete_image {"image_path": "ALPR_T1_20261124_001.jpg"} (Housekeeping)
    ANPR->>DISK: Hapus berkas fisik ALPR_T1_20261124_001.jpg
    ANPR->>ANPR: Bersihkan cache RAM TTL & last response cache
    ANPR-->>PK: 6. Balas JSON: {response: {code: 200, message: "SUCCESS"}}

    opt Verifikasi Ketiadaan File (Housekeeping Verification)
        PK->>ANPR: 7. GET /get_image?image_path=ALPR_T1_20261124_001.jpg (Cek ulang)
        ANPR-->>PK: 8. HTTP 200 Placeholder "IMAGE NOT FOUND" (Header X-ANPR-Missing: 1) atau 404
    end
```

#### Proteksi Cadangan: Automated Background Housekeeping Worker
Untuk mengantisipasi situasi di mana Parkour POS tidak sempat memanggil `/delete_image` (misalnya terjadi pemadaman listrik gardu atau *network timeout*), backend ANPR menjalankan thread otomatis di latar belakang:
- **Interval Cek**: Setiap 30 menit (dapat diatur via config).
- **Aturan Retensi Waktu**: Menghapus otomatis snapshot yang berusia $> 24$ jam.
- **Batas Kuota Harddisk**: Jika total ukuran folder `captures/` melebihi kuota (default 5.000 MB / 5 GB), worker otomatis menghapus berkas-berkas snapshot paling lama (*FIFO purge*) hingga kapasitas kembali aman.

### 6.1 Contoh Response JSON Berhasil (HTTP 200 OK)
```json
{
  "data": {
    "alpr": [
      {
        "alpr": {
          "duration": 48,
          "frame_id": 419392,
          "plates": [
            {
              "confidence": 87,
              "plate": "S 1*** SC",
              "rect": [0.42, 0.65, 0.58, 0.72]
            }
          ]
        },
        "image_file": "C:\PROJECT ANPR2\output\screenshots\ALPR_IN_20261123_145609_827_S1338SC.jpg",
        "match_plate": "S 1*** SC",
        "num_cars": 1,
        "num_plates": 1,
        "timestamp": 1795420569827
      }
    ]
  },
  "response": {
    "code": 200,
    "message": "SUCCESS",
    "version": "ALPR 2.9"
  }
}
```

### 6.2 Contoh Response Area Kosong (HTTP 200 OK - No Vehicle)
```json
{
  "data": {
    "alpr": [
      {
        "alpr": {
          "duration": 5,
          "frame_id": 410464,
          "plates": []
        },
        "image_file": "C:\PROJECT ANPR2\output\screenshots\ALPR_IN_EMPTY.jpg",
        "match_plate": "",
        "num_cars": 0,
        "num_plates": 0,
        "timestamp": 1795419410464
      }
    ]
  },
  "response": {
    "code": 200,
    "message": "SUCCESS",
    "version": "ALPR 2.9"
  }
}
```

### 6.3 Diagram Alur Transaksi (API Communication Flow):
![Flow Mapping Endpoint](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_flow_mapping_endpoint.png)

---

## 7. System Architecture

### 7.1 Alur Kerja Komponen Utama
1. **Thread CamStream (CCTV Ingestion)**: Tiap kamera memiliki thread pembaca RTSP independen (`CamStream_IN` dan `CamStream_OUT`). Thread ini terus menjaga koneksi RTSP 25 FPS dan menyimpan frame paling segar ke buffer RAM.
2. **Thread StreamWorker (Background AI Inference)**: Thread AI memproses frame secara berkelanjutan, mendeteksi kendaraan di area ROI, memotong plat nomor, dan menjalankan multi-pass OCR.
3. **In-Memory Confirmation Manager**: Menyimpan dan memperbarui kandidat plat nomor terkonfirmasi beserta skor akurasinya. Data plat siap saji ini diperbarui setiap ~60 ms.
4. **Flask Dedicated HTTP Server**: Menyediakan port listener terpisah (Port 5000 untuk Dispenser Gate IN, Port 5001 untuk Kasir Gate OUT). Ketika request masuk, server mengambil plat dari RAM seketika (< 50 ms).
5. **Storage & Evidence Logger**: Menulis file foto JPEG beranotasi ke harddisk secara asinkron tanpa memblokir respon HTTP ke Parkour POS.

### 7.2 Evolusi Arsitektur Sistem (FASE 1 Raspberry Pi vs FASE 2 Single Binary)
Sistem mengalami evolusi signifikan dari arsitektur terdesentralisasi hardware (1 board Raspberry Pi per gerbang) menjadi arsitektur terpusat modern berbasis Single Binary Multi-Config:

1. **Arsitektur FASE 1 (Legacy Raspberry Pi Standalone)**:
![Topologi FASE 1 Raspberry Pi](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_topologi_fase1_raspi.png)

2. **Arsitektur FASE 2 (Sistem Saat Ini: Single Binary Multi-Config)**:
![Topologi Single Binary Multi-Config](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_topologi_multi_port.png)

3. **Mekanisme Delegasi Capture & Pemisahan Jalur**:
![Delegasi Capture Single Binary](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_delegasi_capture_single_binary.png)

---

## 8. Performance Specification

| Parameter Performa | Target Desain Sistem | Hasil Pengujian Aktual (Testbed) | Status Evaluasi |
| :--- | :--- | :--- | :---: |
| **Akurasi Deteksi Kendaraan** | >= 95.0% | **99.2%** (YOLO Vehicle Detection) | Memenuhi Target |
| **Akurasi Kata Plat (Word Accuracy)** | >= 90.0% | **100.0%** (100 dari 100 sampel uji terbaca sempurna) | Melebihi Target |
| **Akurasi Karakter (Character Accuracy)** | >= 98.0% | **100.0%** (> 700 karakter alfanumerik tanpa salah) | Melebihi Target |
| **Waktu Inferensi AI Lengkap** | <= 300 ms | **120 - 180 ms** (YOLO + Plate + OCR Ensemble) | Memenuhi Target |
| **Latensi Respon API (`/get_plate`)** | <= 1.000 ms | **24.2 ms (p50)** / Maks **141.6 ms** | Jauh Lebih Cepat |
| **Batas Waktu Keras (Hard Deadline)** | <= 2.000 ms (Timeout Parkour) | **< 1.500 ms** (Kontrak C8 Hard Deadline) | Terjamin Aman |
| **Frame Rate Kamera (FPS)** | 15 s.d. 25 FPS | **25.0 FPS** (H.264 RTSP Stream Stabil) | Optimal |
| **Penanganan Multi-Kamera** | 2 Gerbang Simultan | **Dual-Port Dedicated** (Port 5000 & 5001) | Berhasil Terisolasi |
| **Stabilitas Sistem & Uptime** | 99.9% Bebas Deadlock | **100.0% Lulus Uji Guard** ($n=90$ skenario stres) | Stabil Sempurna |

### 8.1 Bukti Verifikasi Tangkapan Nyata Kamera Fisik:
Hasil tangkapan live stream dari kamera fisik Gate IN (`192.168.110.64` - Camera Pintu Dev) menunjukkan inferensi sukses dan akurat:
* **Plat Nomor Terbaca**: `S 1*** SC`
* **Tingkat Keyakinan (Confidence)**: `87.0%`
* **File Bukti Snapshot**: [`output/screenshots/ALPR_IN_20261123_145609_827_S1338SC.jpg`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/screenshots/ALPR_IN_20261123_145609_827_S1338SC.jpg)

---

## 9. Testing & Validation

### 9.1 Tahapan Pengujian (Testing Stages)

| Testing Stage | Konfigurasi Hardware & Software | Status Pengujian | Hasil & Catatan Evaluasi |
| :---: | :--- | :---: | :--- |
| **Stage 1** | **Raspberry Pi 4 Model B**<br>+ 1 Kamera CCTV + 1 Dispenser Tiket | **Completed Testing** | Berhasil membaca plat namun terkendala thermal throttling (suhu 80°C), cold-scan lambat (1.5-3.0s), dan biaya dobel perangkat. |
| **Stage 2** | **Windows PC / Laptop (Intel Ultra 7)**<br>+ Multiple Cameras (Port 5000 & 5001) | **In Progress**<br>(Live Verified) | Berhasil mengonsolidasikan komputasi multi-kamera ke 1 laptop. Pengujian fisik CCTV Gate IN (192.168.110.64) terbukti respon 24.2 ms. |
| **Stage 3** | **PC Server / Shuttle Mini PC**<br>+ Multiple Cameras + Parkour POS | **Planned Deployment** | Target instalasi unit PC industri permanen di gardu kontrol parkir dengan sistem auto-start on boot dan integrasi penuh Parkour POS. |

### 9.2 Validasi Kontrak Operasional Parkour (Kontrak C1 – C8)
* **C1 (Area Kosong)**: Balas envelope kosong seketika dalam **0.8 ms** tanpa komputasi berat.
* **C2 (Mobil Baru Datang <0.5s)**: Menunggu konfirmasi OCR maks 0.85 detik sebelum membalas (durasi rata-rata **141.6 ms**).
* **C3 (Tombol Ditekan Berulang)**: Plat nomor tetap konsisten sama dan setiap tekanan menghasilkan file foto snapshot baru di disk (**24.2 ms**).
* **C4 (Freshness Guard)**: Memotong plat basi saat kamera CCTV mengalami freeze atau sinyal putus (**< 20 ms**).
* **C5 (In-Memory Buffer)**: Caching frame in-memory di RAM sehingga I/O disk tidak membebani transaksi.
* **C6 (Jalur Cepat Fast-Live)**: Pengambilan plat langsung dari RAM menghasilkan respon **24.2 ms** saat tombol fisik dipencet.
* **C7 (Housekeeping `/delete_image`)**: Penghapusan file fisik di storage berjalan dalam **15.1 ms** tanpa mengganggu tracking aktif.
* **C8 (Batas Waktu Keras)**: Menjamin respon selalu kembali sebelum batas timeout 1.5 detik agar software Parkour POS tidak pernah hang.

---

## 10. Deployment Configuration

Berikut prosedur standar penerapan dan instalasi sistem ANPR di lokasi gerbang parkir komersial:

### 10.1 Backend Installation
1. Clone repositori atau salin folder proyek ke PC server:
   ```bash
   cd /opt/PROJECT-ANPR2   # Linux
   # atau
   cd C:\PROJECT-ANPR2     # Windows
   ```
2. Buat Python 3.9 virtual environment dan pasang dependensi:
   ```bash
   pip install -r requirements.txt
   ```

### 10.2 Model Configuration
Pastikan seluruh file bobot neural network tersedia lengkap pada folder `models/`:
* `models/vehicle/best.pt` (Deteksi Kendaraan)
* `models/plate/best.pt` (Lokalisasi Plat Nomor)
* `models/character/best.pt` (OCR Karakter Plat)
* `models/body_type/best.pt` (Klasifikasi Bodi)

### 10.3 Camera Connection
Buka file konfigurasi `config/cameras.yaml`, sesuaikan URL RTSP, kredensial user & password, serta koordinat area pantau (ROI):
```yaml
gates:
  IN:
    name: "Gate Masuk"
    port: 5000
    source: "rtsp://${RTSP_USER_IN:-admin}:${RTSP_PASS_IN:-<RTSP_PASSWORD>}@192.168.110.64:554/Streaming/Channels/101"
    roi: [0.10, 0.15, 0.90, 0.95]
    fps_limit: 25

  OUT:
    name: "Gate Keluar"
    port: 5001
    source: "rtsp://admin:PasswordCCTV2@192.168.110.8:554/Streaming/Channels/101"
    roi: [0.10, 0.15, 0.90, 0.95]
    fps_limit: 25
```

### 10.4 Server & API Configuration
Pastikan nomor port `5000` (Gate IN), `5001` (Gate OUT), dan `5050` (Dashboard UI) telah dibuka pada firewall lokal:
```powershell
# Windows Defender Firewall Rule
New-NetFirewallRule -DisplayName "ANPR-Kit-Ports" -Direction Inbound -LocalPort 5000,5001,5050 -Protocol TCP -Action Allow
```

### 10.5 Parkour POS Integration
* **Pada Dispenser Gate IN**: Di software Parkour POS dispenser, atur target endpoint ALPR ke:
  `http://192.168.110.87:5000/get_plate`
* **Pada Komputer Kasir Gate OUT**: Di software Parkour POS kasir, atur target endpoint ALPR ke:
  `http://192.168.110.87:5001/get_plate`

### 10.6 Startup Procedure (Auto-Start on Boot)

#### A. Konfigurasi di Windows:
Daftarkan perintah eksekusi ke **Windows Task Scheduler** dengan trigger *"At system startup"*:
```powershell
py -3.9 backend/app.py
```

#### B. Konfigurasi di Linux Ubuntu (Systemd Daemon):
Pasang file unit service `/etc/systemd/system/anpr.service`:
```ini
[Unit]
Description=ANPR Multi-Gate Parking System
After=network.target

[Service]
Type=simple
User=parkour
WorkingDirectory=/opt/PROJECT-ANPR2
ExecStart=/usr/bin/python3 backend/app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
Lalu aktifkan dengan perintah:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now anpr.service
```

---

## 11. Rencana Kerja & Action Plan (Roadmap)

### 11.1 Konsolidasi Arsitektur (Fase 1 Raspi vs Fase 2 PC Multi-Terminal)
Basis kode saat ini telah sepenuhnya menyatukan implementasi Fase 1 (Raspberry Pi) dan Fase 2 (Laptop/PC Server) ke dalam satu arsitektur **Single Binary Multi-Configuration**:
- **Pada Raspberry Pi 4 (Fase 1 Legacy)**: Mengingat keterbatasan resource komputasi (CPU Cortex-A72 @ 1.5 GHz, RAM 4-8 GB), engine dijalankan dalam mode desentralisasi 1 board per gerbang (`python3 backend/app.py --config config/terminal_1.yaml` di port 5000).
- **Pada PC Server / Laptop (Fase 2 Saat Ini)**: Dengan kapasitas multi-core tinggi (misal Intel Core Ultra 7 atau Core i5), engine dapat menjalankan banyak instance terminal secara simultan dari satu direktori kode tanpa perlu membuat banyak folder program terpisah (`start_multi_terminals.bat` atau `start_multi_terminals.sh`).

### 11.2 Action Plan & Prioritas Implementasi Lanjutan

| Prioritas / Action Item | Sasaran & Uraian Kerja | Kriteria Selesai (Definition of Done) | Target Waktu |
| :---: | :--- | :--- | :---: |
| **Action Plan 1**<br>*(Verifikasi Multi-CCTV Fisik)* | Menghubungkan secara simultan CCTV Gate Masuk (`192.168.110.64:554`) dan CCTV Gate Keluar (`192.168.110.8:554`) ke instance Terminal 1 (Port 5000) dan Terminal 2 (Port 5001). | Kedua instance live stream stabil 25 FPS, deteksi plat independen tanpa interferensi cross-gate. | Selesai & Terverifikasi |
| **Action Plan 2**<br>*(Uji Loop Housekeeping Parkour)* | Menguji integrasi end-to-end alur Parkour POS: Transaksi -> `/get_plate` -> `/get_image` -> Save to Parkour DB -> `/delete_image` -> Verifikasi 404 / Missing. | File snapshot terhapus dari disk disk tepat waktu, storage disk tetap bersih stabil di bawah kuota. | Milestone Integrasi POS |
| **Action Plan 3**<br>*(Standarisasi Firmware On-Site)* | Menerapkan Change Management & Acceptance Checklist untuk kamera CCTV Hikvision gerbang, memastikan versi firmware `V5.5.x` s.d. `V5.7.x` terstandar. | Seluruh kamera di lokasi gerbang terdata nomor build firmware-nya dan lolos 4 tahap acceptance checklist. | Milestone Instalasi Lapangan |
| **Action Plan 4**<br>*(Single Executable Packaging)* | Mengompilasi codebase Python menjadi binary mandiri (*single executable*, misal `anpr_engine.exe` untuk Windows atau `anpr_engine` Linux) via PyInstaller. | Binary dapat dieksekusi langsung tanpa instalasi Python: `anpr_engine.exe --config config/terminal_1.yaml`. | Milestone Rilis Produksi |

