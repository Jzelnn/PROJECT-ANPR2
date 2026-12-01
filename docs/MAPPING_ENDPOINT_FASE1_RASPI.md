# Dokumentasi Pemetaan Endpoint & Arsitektur FASE 1 (Raspberry Pi Standalone)

**Status**: FASE 1 (Legacy / Sistem Lama — Telah Dimigrasi ke FASE 2)  
**Model Deployment**: Desentralisasi Hardware (1 Unit Raspberry Pi 4 Dedicated per Gardu)  
**Dokumen Word Resmi**: [`output/Dokumentasi_Mapping_Endpoint_FASE1_Raspberry_Pi.docx`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/Dokumentasi_Mapping_Endpoint_FASE1_Raspberry_Pi.docx)

---

## 1. Ringkasan Arsitektur FASE 1
Pada FASE 1, integrasi sistem kecerdasan buatan ANPR dengan aplikasi perparkiran Parkour POS mengadopsi pendekatan **desentralisasi penuh**:
- Setiap gardu fisik (Gate Masuk dan Gate Keluar) masing-masing dilengkapi dengan 1 unit komputer *single-board* Raspberry Pi 4 Model B (4GB RAM) mandiri.
- Raspberry Pi terpasang langsung di dalam boks dispenser tiket masuk atau di samping meja komputer kasir keluar.
- Seluruh pemrosesan inferensi video kamera CCTV untuk gerbang tersebut ditangani secara mandiri oleh Raspberry Pi lokal tanpa berbagi sumber daya (*stand-alone*).

---

## 2. Topologi Jaringan & Pembagian Hardware FASE 1

![Topologi FASE 1](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/diagram_topologi_fase1_raspi.png)

### Rincian Hardware per Gardu:
| Lokasi Gardu | Perangkat Pemroses | Kamera CCTV Pengawas | Klien Parkour POS | Alamat IP Standar |
| :--- | :--- | :--- | :--- | :--- |
| **Gardu Masuk (Gate IN)** | Raspberry Pi 4 Model B (4GB RAM)<br>Broadcom BCM2711 4-Core @ 1.5GHz | IP CCTV Masuk (RTSP H.264)<br>1080p @ 15 FPS | Dispenser Tiket Masuk<br>(Pushbutton + Barcode Printer) | Raspberry Pi IN: `192.168.1.10`<br>Dispenser IN: `192.168.1.50`<br>CCTV IN: `192.168.1.101` |
| **Gardu Keluar (Gate OUT)** | Raspberry Pi 4 Model B (4GB RAM)<br>*(Unit Board Ke-2 / Duplikasi)* | IP CCTV Keluar (RTSP H.264)<br>1080p @ 15 FPS | Komputer Kasir Keluar<br>(Layar POS + Barcode Scanner) | Raspberry Pi OUT: `192.168.1.11`<br>Kasir OUT: `192.168.1.51`<br>CCTV OUT: `192.168.1.102` |

---

## 3. Pemetaan Endpoint API FASE 1 (Single-Port Dedicated IP)

Pada FASE 1, kedua Raspberry Pi sama-sama membuka Port 5000 pada alamat IP masing-masing:

| Endpoint URL | Method | Pemanggil (Client) | Fungsi Utama | Perilaku Sistem di Raspberry Pi |
| :--- | :---: | :--- | :--- | :--- |
| `http://192.168.1.10:5000/get_plate` | `GET` | Dispenser Masuk (saat tombol dipencet) | Mengambil nomor plat kendaraan masuk | Menjalankan inferensi YOLO+OCR on-demand dan membalas JSON plat nomor. |
| `http://192.168.1.11:5000/get_plate` | `GET` | Komputer Kasir (saat scan tiket) | Mengambil nomor plat kendaraan keluar | Menjalankan inferensi kamera keluar untuk validasi pencocokan plat. |
| `http://<IP_PI>:5000/capture_image` | `GET/POST` | Parkour POS | Trigger capture paksa | Menyimpan snapshot JPEG fisik ke kartu MicroSD. |
| `http://<IP_PI>:5000/get_image?filename=...` | `GET` | Parkour POS | Download bukti foto kendaraan | Menyajikan file foto kendaraan untuk diarsipkan di database POS. |
| `http://<IP_PI>:5000/delete_image` | `POST` | Parkour POS | Housekeeping storage | Menghapus file fisik di MicroSD untuk mencegah storage penuh. |

---

## 4. Evaluasi Kendala Kritis FASE 1 (Alasan Migrasi ke FASE 2)

1. **Biaya Pengadaan Ganda (Double Hardware Cost)**:
   - Memerlukan 2 unit board Raspberry Pi 4, 2 adaptor power supply resmi USB-C, 2 casing pendingin aktif, dan 2 unit MicroSD Card berkualitas tinggi.
2. **Bottleneck Latensi Komputasi CPU ARM (1.5 – 3.0 Detik)**:
   - Prosesor Broadcom BCM2711 quad-core Cortex-A72 pada Raspberry Pi membutuhkan waktu 1.5–3.0 detik per siklus saat tombol ditekan, yang kerap memicu **HTTP Request Timeout (> 2 detik)** pada dispenser tiket Parkour POS.
3. **Thermal Throttling & Kerentanan MicroSD Card**:
   - Suhu boks dispenser outdoor mencapai 40–50°C memicu penurunan kecepatan CPU (*thermal throttling*). Pemadaman listrik mendadak di area parkir sering membuat kartu MicroSD korup (*file system corruption*).
4. **Fragmentasi Pemeliharaan (Maintenance Overhead)**:
   - Pembaruan model AI dan perbaikan bug harus dilakukan satu per satu ke setiap IP Raspberry Pi di lapangan.
