# Dokumentasi Log & Panduan Pengujian Sistem ANPR pada Raspberry Pi OS (FASE 1)

**Dokumen Word Resmi**: [`output/Dokumentasi_Log_Pengujian_Raspberry_Pi.docx`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/Dokumentasi_Log_Pengujian_Raspberry_Pi.docx)  
**Perangkat Target**: Raspberry Pi 4 Model B (Broadcom BCM2711 ARMv8 64-bit)  
**Sistem Operasi**: Raspberry Pi OS 64-bit (Debian 11 Bullseye / 12 Bookworm aarch64)  
**Peruntukan**: Standard Operating Procedure (SOP), Lembar Logbook Resmi, dan Panduan untuk Supervisor

---

## 1. Panduan Persiapan Lingkungan Hardware & OS

Sebelum menjalankan pengujian fisik di Raspberry Pi, periksa parameter wajib berikut:

| Komponen Prasyarat | Spesifikasi Wajib | Perintah Verifikasi di Terminal Pi | Indikator Sukses |
| :--- | :--- | :--- | :--- |
| **Arsitektur Kernel** | 64-bit (`aarch64`) | `uname -m` | Wajib muncul `aarch64` (Bukan `armv7l`) |
| **Sistem Operasi** | Raspberry Pi OS 64-bit | `cat /etc/os-release` | Debian GNU/Linux 11 (Bullseye) / 12 (Bookworm) |
| **Catu Daya (Power)** | 5V 3A (Official USB-C) | `vcgencmd get_throttled` | Wajib `throttled=0x0` (Tidak boleh ada under-voltage) |
| **Sistem Pendingin** | Heatsink + Mini Fan 5V | `vcgencmd measure_temp` | Suhu idle `< 55°C`, saat beban inferensi `< 75°C` |
| **Python Runtime** | Python 3.9 s.d. 3.11 (64-bit) | `python3 --version` | Runtime Python 64-bit terpasang |

> [!WARNING]  
> **Peringatan Tegangan Listrik (Under-Voltage)**: Jangan menggunakan charger smartphone biasa (1A/2A). Beban kalkulasi neural network ARM akan menyebabkan penurunan tegangan drastis yang memicu reboot tiba-tiba atau MicroSD card corrupt.

---

## 2. Prosedur Eksekusi & Pengujian di Raspberry Pi

### Langkah 1: Instalasi Dependensi Ringan
Gunakan file `requirements-pi.txt` yang sudah dirancang khusus tanpa framework berat PaddlePaddle:
```bash
# 1. Buat dan aktifkan virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Update pip & install requirements
pip install --upgrade pip
pip install -r requirements-pi.txt
```

### Langkah 2: Uji Diagnostik ARM & Deteksi Crash SIGILL
Jalankan skrip diagnostik dengan opsi `-X faulthandler` untuk memastikan instruksi ARM stabil:
```bash
python3 -X faulthandler tools/audit/pi_diagnostics.py
```
* Skrip akan menguji resize citra, alokasi tensor PyTorch, inferensi YOLO, dan pembacaan RapidOCR ONNX pada 1 s.d. 4 thread.

### Langkah 3: Menjalankan Backend ANPR di Raspberry Pi
Jalankan server menggunakan skrip pelindung memori ARM:
```bash
chmod +x start_backend.sh
./start_backend.sh
```
Skrip ini secara otomatis menyetel variabel lingkungan penting:
* `export OPENBLAS_CORETYPE=ARMV8`
* `export TORCH_NUM_THREADS=1`
* `export DISABLE_PADDLE=1`
* Server berjalan di `http://0.0.0.0:5000` siap menerima tembakan request `/get_plate`.

---

## 3. Lembar Kerja Logbook Pengujian (Documentation Log Sheet)

Lembar logbook ini dapat dicetak atau diisi langsung selama sesi pengujian fisik dispenser parkir:

| No | Waktu Uji | Suhu Pi | Selisih $\Delta t$ | Latensi API | Plat Terdeteksi | Plat Asli Fisik | Status Evaluasi | Catatan Tambahan Supervisor |
|:--:|:---------:|:-------:|:------------------:|:-----------:|:---------------:|:---------------:|:---------------:|:----------------------------|
| 1  | 09:15:20  | 58.2°C  | 3.2 detik          | 1.650 ms    | B 1*** CIC      | B 1*** CIC      | **SESUAI**      | Mobil berhenti normal, karcis langsung keluar. |
| 2  | 09:18:45  | 62.4°C  | 0.8 detik          | 15 ms       | KOSONG          | F 1*** BD       | **KOSONG_C2**   | Pengemudi langsung tekan tombol sebelum OCR selesai. |
| 3  | 09:22:10  | 64.1°C  | 2.5 detik          | 1.820 ms    | S 1*** SC       | S 1*** SC       | **SESUAI**      | Deteksi akurat, palang terbuka lancar. |
| 4  | 09:25:30  | 66.8°C  | 1.5 detik          | 1.740 ms    | B 9*** JRN      | B 9*** JRN      | **SESUAI**      | Kondisi pencahayaan terik matahari. |
| 5  | 09:30:15  | 68.5°C  | 3.0 detik          | 1.910 ms    | D 1*** BZ       | D 1*** BZ       | **SESUAI**      | Suhu mulai meningkat mendekati 70°C. |
| 6  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 7  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 8  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 9  | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |
| 10 | [Isi]     | [Isi]   | [Isi]              | [Isi]       | [Isi]           | [Isi]           | [Isi]           | [Catat kondisi di lapangan] |

---

## 4. Perintah Monitoring & Pengambilan Log (Cheat Sheet)

| Kebutuhan Teknis | Perintah Terminal di Raspberry Pi | Keterangan / Fungsi |
| :--- | :--- | :--- |
| **Merekam Output ke File Log** | `python3 backend/app.py 2>&1 \| tee output/anpr_runtime_pi.log` | Seluruh pesan terminal tersimpan permanen di `anpr_runtime_pi.log`. |
| **Cek Log Service Systemd** | `sudo journalctl -u anpr.service -f -o short-iso` | Melihat log transaksi secara langsung (*live streaming log*). |
| **Pantau Suhu & Throttling** | `watch -n 2 'vcgencmd measure_temp && vcgencmd get_throttled'` | Memantau suhu CPU dan tegangan listrik setiap 2 detik. |
| **Uji Request `/get_plate`** | `curl -w '
Durasi: %{time_total}s
' http://localhost:5000/get_plate` | Menguji respons API langsung dari terminal Raspberry Pi. |
| **Pantau CPU & RAM** | `htop` | Memeriksa beban 4 core ARM Cortex-A72 dan konsumsi RAM. |

---

## 5. Contoh Output Log Terminal Resmi

```text
=== [BOOTUP LOG - RASPBERRY PI OS aarch64] ===
[INFO] Board: Raspberry Pi 4 Model B Rev 1.4 (RAM: 4GB)
[INFO] Hardware Check: Temp=48.2'C, Throttled=0x0 (OK - Stable Power)
[INFO] Loading YOLO Vehicle Model (models/vehicle/best.pt)... Loaded in 1.42s
[INFO] Loading YOLO Plate Model (models/plate/best.pt)... Loaded in 1.25s
[INFO] Loading RapidOCR ONNX Engine... Loaded in 0.88s
[INFO] Connecting to RTSP Stream: rtsp://admin:<RTSP_PASSWORD>@192.168.1.101:554/Streaming/Channels/101
[INFO] CamStream_IN started @ 15 FPS (In-Memory Buffer Active)
[INFO] ANPR Server listening on http://0.0.0.0:5000

=== [TRANSACTION LOG - TOMBOL TIKET DIPENCET] ===
[PARKOUR_REQ] gate=IN method=GET path=/get_plate client=192.168.1.50
[TRACKER] Vehicle detected in ROI (conf=0.88, type=car)
[OCR_ENSEMBLE] Plate localized -> Char YOLO: "B 1*** CIC" (conf=0.91) -> Validated
[PARKOUR_RES_SOURCE] gate=IN source=fast_live dur_ms=1642 plate="B 1*** CIC"
[STORAGE] Snapshot saved: output/screenshots/ALPR_IN_20261123_091520_B1786CIC.jpg
[PARKOUR_RES] code=200 message=SUCCESS duration=1642ms
```

---

## 6. Lembar Pengesahan Pengujian

* **Petugas Penguji Lapangan**: Elmi  
* **Supervisor / Lead Engineer**: [Nama Supervisor]  
* **Tanggal Pelaksanaan**: 23 November 2026  
* **Status Evaluasi**: `Diverifikasi & Disetujui untuk Evaluasi FASE 1`
