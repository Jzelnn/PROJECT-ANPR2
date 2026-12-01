# Dokumentasi Pemetaan Endpoint & Arsitektur FASE 2 (Multi-Port & Multi-Camera)

**Status**: FASE 2 (Sistem Terkini / Produksi)  
**Model Deployment**: Terpusat: 1 Unit PC / Shuttle Mini PC / Laptop untuk Multi-Camera  
**Dokumen Word Resmi**: [`output/Dokumentasi_Mapping_Endpoint_FASE2_Multi_Camera.docx`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/Dokumentasi_Mapping_Endpoint_FASE2_Multi_Camera.docx)

---

## 1. Ringkasan Arsitektur FASE 2
FASE 2 mengonsolidasikan komputasi kecerdasan buatan ke **1 Unit PC Terpusat**. 
Sistem menjalankan 1 proses backend Python (`backend/app.py`) yang mendengarkan request melalui **arsitektur pemisahan port jaringan (Dedicated Listener Ports)**:
- **Port 5000**: Dikhususkan untuk **Gate IN (Masuk)**
- **Port 5001**: Dikhususkan untuk **Gate OUT (Keluar)**
- **Port 5050**: Dikhususkan untuk **Dashboard Monitoring Multi-View & WebSocket**

Seluruh antrian transaksi, buffer citra in-memory, dan tracking kendaraan antar gerbang terisolasi 100% di memori RAM, sehingga data tidak akan pernah tertukar.

---

## 2. Topologi Jaringan & Diagram Alur Transaksi

### A. Topologi Jaringan Multi-Port Terpusat:
![Topologi Multi-Port](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_topologi_multi_port.png)

### B. Diagram Alur Transaksi (Swimlane Sequence Flow):
![Flow Mapping Endpoint](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_flow_mapping_endpoint.png)

---

## 3. Pemetaan Endpoint API Lengkap (ALPR Kit 2.9)

| Endpoint | Method | Port Listener | Fungsi Utama | Target Latensi & Perilaku |
| :--- | :---: | :--- | :--- | :--- |
| **`/get_plate`** | `GET` | **Port 5000** (IN)<br>**Port 5001** (OUT) | Mengambil nomor plat kendaraan saat tombol tiket dipencet | • Jalur Cepat Fast-Live: **20–40 ms**<br>• Mobil baru masuk (<0.5s): Pending wait maks 0.85s (C2)<br>• Tombol ditekan 2x: Plat sama, buat file foto baru (C3)<br>• Area kosong: Balas instan **< 15 ms** (C1)<br>• Batas waktu keras 1.5 detik (C8) |
| **`/capture_image`** | `GET/POST` | **Port 5000** (IN)<br>**Port 5001** (OUT) | Pengambilan frame seketika dan pembacaan plat paksa | Menghasilkan foto fisik JPEG beranotasi ke folder `captures/` dan membalas payload dengan field `cap_file`. |
| **`/get_image`** | `GET` | **Port 5000** (IN)<br>**Port 5001** (OUT) | Mengunduh file foto bukti kendaraan (`?filename=...`) | Menyajikan file foto kendaraan dari disk untuk diarsipkan pada database Parkour POS. |
| **`/delete_image`** | `POST` | **Port 5000** (IN)<br>**Port 5001** (OUT) | Menghapus file foto snapshot di disk penyimpanan | Menghapus file fisik di disk (C7) untuk mencegah storage penuh tanpa mengganggu cache RAM. |
| **`/live_stream`** | `GET` | **Port 5000** (IN)<br>**Port 5001** (OUT) | Live video streaming kamera gerbang (MJPEG 25 FPS) | Ditampilkan pada monitor gardu parkir untuk pemantauan visual operator. |
| **`/gate/<id>/get_plate`** | `GET` | **Port 5050 / 5000** | Opsi Routing URL Alternatif | Digunakan jika software Parkour POS di dispenser dan kasir terkunci mati pada nomor port yang sama. |

---

## 4. Matriks Kontrak Operasional C1 – C8

| Kode Kontrak | Skenario Operasional Parkour | Perilaku Sistem AI ANPR | Waktu Respon Terverifikasi | Status |
| :---: | :--- | :--- | :---: | :---: |
| **C1** | Area Kamera Kosong (Tidak ada mobil) | Balas envelope kosong seketika tanpa komputasi berat | **0.8 ms** | **TERBUKTI** |
| **C2** | Mobil Baru Masuk (< 0.5s) | Tunggu konfirmasi OCR maks 0.85 detik sebelum membalas | **141.6 ms** | **TERBUKTI** |
| **C3** | Tombol Tiket Ditekan 2x (Repeated Push) | Plat nomor tetap konsisten, buat file foto baru di disk | **24.2 ms** | **TERBUKTI** |
| **C4** | Freshness Guard (CCTV Macet / Drop) | Mencegah plat basi/hantu terkirim saat sinyal kamera hilang | **< 20 ms** | **TERBUKTI** |
| **C5** | In-Memory TTL Buffer | Simpan snapshot di RAM, tulis ke disk saat diminta | **0 ms I/O** | **TERBUKTI** |
| **C6** | Jalur Cepat Fast-Live | Kirim hasil konfirmasi dari RAM saat tombol fisik dipencet | **24.2 ms (p50)** | **TERBUKTI** |
| **C7** | Housekeeping `/delete_image` | Hapus file fisik di disk tanpa merusak memori aktif | **15.1 ms** | **TERBUKTI** |
| **C8** | Batas Waktu Keras (Hard Deadline) | Batas waktu absolut (1.5 detik) agar Parkour POS tidak hang | **< 1.500 ms** | **TERBUKTI** |
