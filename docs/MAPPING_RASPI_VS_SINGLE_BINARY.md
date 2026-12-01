# PEMETAAN ARSITEKTUR & ENDPOINT ANPR
## Komparasi: Sistem Raspberry Pi (Fase 1) vs Single Binary Multi-Config (Sistem Saat Ini)

**Target Integrasi**: Aplikasi Parkour POS (ALPR Kit 2.9 Contract C1–C8)  
**Dokumen Acuan**: Standard Operating Procedure (SOP) & Laporan Implementasi Sistem  
**Penyusun**: Tim ANPR & Parkour Integration  

---

## 1. Ringkasan Eksekutif & Evolusi Arsitektur

Sistem ANPR (Automatic Number Plate Recognition) mengalami evolusi dari model **Desentralisasi Hardware (Raspberry Pi)** menuju model **Sentralisasi Proses Terisolasi (Single Binary Multi-Config)**:

```
[FASE 1: RASPBERRY PI]                      [FASE FINAL: SINGLE BINARY MULTI-CONFIG]
(Desentralisasi Fisik)                       (Sentralisasi Modern & Terisolasi Penuh)

   +-----------------------+                    +------------------------------------+
   | Raspberry Pi 1 (IN)   |                    | 1 Unit PC / Server Central         |
   | - IP: 192.168.110.10  |                    | - IP Server: 192.168.110.7         |
   | - Port: 5000          |                    |                                    |
   | - MicroSD: Lokal      |                    |   [Instance 1: Terminal 1]         |
   +-----------------------+                    |   - Port: 5000 (Gate Masuk)        |
                                                |   - Config: config/terminal_1.yaml |
   +-----------------------+                    |   - Storage: output/terminal_1/    |
   | Raspberry Pi 2 (OUT)  |                    |                                    |
   | - IP: 192.168.110.11  |                    |   [Instance 2: Terminal 2]         |
   | - Port: 5000          |                    |   - Port: 5001 (Gate Keluar)       |
   | - MicroSD: Lokal      |                    |   - Config: config/terminal_2.yaml |
   +-----------------------+                    |   - Storage: output/terminal_2/    |
                                                +------------------------------------+
```

---

## 2. Tabel Perbandingan Arsitektur: Raspberry Pi vs Single Binary Multi-Config

| Komponen Arsitektur | Sistem Raspberry Pi (Fase 1) | Sistem Single Binary Multi-Config (Saat Ini) | Keuntungan Sistem Saat Ini |
| :--- | :--- | :--- | :--- |
| **Kebutuhan Hardware** | **2 Unit Fisik Terpisah** (1 Raspberry Pi 4 di Gate Masuk + 1 Raspberry Pi 4 di Gate Keluar). | **1 Unit PC / Laptop Server Terpusat** di pos kontrol / server room. | **Efisiensi Biaya**: Menghemat pembelian hardware, adaptor, dan kabel jaringan tambahan. |
| **Lokasi Penempatan** | Di dalam boks dispenser tiket masuk yang panas dan berdebu. | Di ruang kontrol ber-AC / meja kasir yang aman dari cuaca dan getaran. | **Durabilitas Tinggi**: Menghindari overheat, throttling, atau MicroSD corrupt. |
| **Pengalamatan IP & Port** | **IP Berbeda, Port Sama**:<br>- Gate Masuk: `192.168.110.10:5000`<br>- Gate Keluar: `192.168.110.11:5000` | **1 IP Server, Port Berbeda**:<br>- Terminal 1: `192.168.110.7:5000`<br>- Terminal 2: `192.168.110.7:5001` | **Konfigurasi Parkour Jelas**: Cukup mengarahkan ke 1 IP host server dengan port masing-masing gerbang. |
| **Manajemen Kode / Binary** | Mengelola 2 instalasi Linux terpisah di 2 MicroSD berbeda. | **1 Basis Kode Bersama (`backend/app.py`)** yang dijalankan dengan file YAML berbeda. | **Satu Kali Maintenance**: Update model AI atau bugfix cukup dilakukan sekali di PC server. |
| **Isolasi Proses (Fault Tolerance)** | Terisolasi secara fisik hardware. | **Terisolasi secara Process ID (PID)** di sistem operasi Windows/Linux. | Jika CCTV Gate Keluar disconnect, proses Gate Masuk tetap berjalan lancar 100%. |
| **Penyimpanan Foto (Snapshot)** | Tersimpan di MicroSD card masing-masing Raspberry Pi (`output/screenshots`). | Tersimpan rapi di harddisk server per folder:<br>- Gate Masuk: `output/terminal_1/`<br>- Gate Keluar: `output/terminal_2/` | **Penyimpanan Terpisah & Aman**: Kapasitas disk besar (GB/TB), dilengkapi auto-housekeeping. |
| **Performa & Latensi AI** | **~250 ms s/d 500 ms** per plat (terbatas CPU ARM Quad-Core 1.5 GHz). | **⚡ ~15 ms s/d 50 ms** per plat (Didukung prosesor PC x86 Intel/AMD multicore). | **Palang Pintu Membuka Instan**: Pengendara tidak perlu menunggu di depan dispenser tiket. |

---

## 3. Pemetaan Endpoint REST API (ALPR Kit 2.9 Contract C1–C8)

Parkour POS berkomunikasi dengan engine ANPR melalui protokol HTTP REST API standar:

```
[PARKOUR POS / GATE DISPENSER]
             |
             | 1. POST /get_plate (Tombol Tiket Ditekan)
             v
[ANPR ENGINE TERMINAL 1 (Port 5000)]
             |
             |--- Jepret RTSP Kamera 1 (192.168.110.64)
             |--- Inferensi AI (YOLO Model Kendaraan + Plat + OCR)
             |--- Simpan Foto ke output/terminal_1/ALPR_TERMINAL_1_...jpg
             |
             | 2. Respon JSON {"alpr": [{"plates": [{"text": "B1810BD"}], "cap_file": "ALPR_...jpg"}]}
             v
[PARKOUR POS]
             |
             | 3. GET /get_image?image_path=ALPR_...jpg (Unduh foto bukti untuk database Parkour)
             v
[ANPR ENGINE TERMINAL 1]
             |
             | 4. POST /delete_image {"image_path": "ALPR_...jpg"} (Housekeeping disk engine)
             v
[ANPR ENGINE TERMINAL 1: Hapus file fisik dari output/terminal_1/]
```

### Tabel Perbandingan Pemanggilan Endpoint:

| Endpoint | Fungsi | Pemanggilan di Sistem Raspberry Pi (Fase 1) | Pemanggilan di Single Binary Multi-Config (Saat Ini) |
| :--- | :--- | :--- | :--- |
| **`/get_plate`** | Membaca plat nomor detik tombol ditekan | `POST http://192.168.110.10:5000/get_plate` (Masuk)<br>`POST http://192.168.110.11:5000/get_plate` (Keluar) | `POST http://192.168.110.7:5000/get_plate` (Terminal 1)<br>`POST http://192.168.110.7:5001/get_plate` (Terminal 2) |
| **`/get_image`** | Mengunduh file foto bukti kendaraan | `GET http://192.168.110.10:5000/get_image?image_path=...`<br>`GET http://192.168.110.11:5000/get_image?image_path=...` | `GET http://192.168.110.7:5000/get_image?image_path=...`<br>`GET http://192.168.110.7:5001/get_image?image_path=...` |
| **`/delete_image`** | Menghapus foto setelah disimpan Parkour | `POST http://192.168.110.10:5000/delete_image`<br>Hapus dari MicroSD card Pi terkait. | `POST http://192.168.110.7:5000/delete_image` (Hapus di `output/terminal_1`)<br>`POST http://192.168.110.7:5001/delete_image` (Hapus di `output/terminal_2`) |

---

## 4. Alur "Delegasi Capture" (Mengapa Parkour Sangat Diuntungkan)

Dalam kontrak integrasi perparkiran modern:
1. **Beban RTSP Dialihkan Penuh**: Software Parkour POS tidak perlu mengurus koneksi video RTSP kamera CCTV, parsing H.264, decoding frame, atau manajemen buffer video.
2. **Kamera Ditangani ANPR Engine**: Engine ANPR yang menjaga koneksi CCTV tetap hidup secara background (`auto_reconnect: true`), menyaring area lajur kendaraan (`roi: [0.10, 0.15, 0.90, 0.95]`), dan memastikan frame selalu *fresh* (< 500 ms).
3. **Parkour Cukup Panggil REST API Sederhana**: Parkour hanya perlu menembak HTTP POST `/get_plate` saat sensor dispenser mendeteksi kendaraan, dan menerima hasil plat nomor + nama foto siap pakai.
4. **Housekeeping Disk Terjamin**: Dilengkapi garansi pembersihan ganda:
   - *Jalur Utama*: Parkour memanggil `/delete_image` setelah foto diunduh.
   - *Jalur Pengaman (Safety Fallback)*: Daemon auto-cleaner otomatis menghapus snapshot berumur > 24 jam agar kapasitas disk tidak pernah penuh.

---

## 5. Cara Operasional di Lapangan (Windows Server)

Untuk menyalakan seluruh sistem di komputer server/laptop pos parkir:

1. **Cukup 1-Klik**:
   Double click berkas peluncur:
   ```bash
   start_multi_terminals.bat
   ```
2. **Sistem otomatis membuka 2 window terminal independen**:
   - Window 1: Melayani Gate Masuk (Port 5000 -> CCTV 192.168.110.64)
   - Window 2: Melayani Gate Keluar (Port 5001 -> CCTV 192.168.110.8)
3. **Pemeriksaan Status Service**:
   - Terminal 1: `http://localhost:5000/get_plate`
   - Terminal 2: `http://localhost:5001/get_plate`
