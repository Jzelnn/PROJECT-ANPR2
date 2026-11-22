# KONTRAK OPERASIONAL ANPR & PARKOUR (C1 - C8)
**Proyek**: PROJECT-ANPR2  
**Mesin Uji Lab**: Laptop Windows 11 x86-64 (Intel Core Ultra 7 155H, 16 Cores / 22 Threads, 16 GB RAM)  
**Target Platform Produksi**: Mini PC Linux (Intel Celeron / N100 / RK3588 ARMv8)  
**Dokumen Referensi**: ALPR Kit 2.9 & Parkour POS Integration Standard

Dokumen ini mendefinisikan 8 kontrak inti (C1 s.d. C8) antara backend ANPR dan sistem tiket parkir (Parkour). Definisi ini mengikat dan tidak boleh diubah artinya. Setiap ekstensi fungsionalitas baru wajib menggunakan nomor baru (C9, C10, dst.).

---

## 1. Definisi Resmi Kontrak C1 - C8

### **C1: Kosong Cepat, Tiket Tetap Terbit**
- **Definisi**: Saat tidak ada kendaraan di depan kamera atau area ROI kosong, backend wajib mengembalikan respon plat kosong secara instan ($\le 50$ ms, target $< 15$ ms) agar dispenser tiket Parkour dapat langsung mencetak tiket tanpa penundaan (*no stalling/lag*).
- **Format Respons**:
  ```json
  {
    "status": "success",
    "data": {
      "alpr": [
        {
          "alpr": {
            "plates": [{"text": "", "confidence": 0.0}],
            "cap_file": ""
          }
        }
      ]
    }
  }
  ```

### **C2: Kendaraan Ada Tetapi Plat Belum Terkonfirmasi $\implies$ Kosong**
- **Definisi**: Jika kendaraan terdeteksi memasuki area ROI namun pembacaan plat nomor masih dalam proses inferensi atau belum mencapai batas keyakinan konfirmasi temporal, backend menunggu maksimum `ANPR_PENDING_WAIT_SEC` (default 0.85 detik). Jika sampai batas waktu tersebut plat tetap belum terkonfirmasi, backend **wajib membalas plat kosong**. Backend dilarang menebak secara spekulatif atau mengirim kandidat mentah yang belum terverifikasi.

### **C3: Tekan Berulang $\implies$ Plat Sama + Snapshot Baru**
- **Definisi**: Selama kendaraan yang sama masih berada di area dispenser/ROI (track aktif sama, terkonfirmasi, dan berada dalam batas histeresis $\le 1.0$ detik), setiap penekanan tombol berulang oleh pengguna wajib:
  1. Mengembalikan teks plat nomor yang **sama persis**.
  2. Menghasilkan dan menyimpan berkas snapshot JPEG **baru** di disk (nama berkas baru dengan timestamp terkini).

### **C4: Kendaraan Pergi / Berganti $\implies$ Info Lama Tidak Dipakai**
- **Definisi**: Saat kendaraan meninggalkan area ROI atau berganti kendaraan baru (berdasarkan pergerakan spasial dan batas histeresis waktu), seluruh data plat nomor, kandidat OCR, dan foto dari kendaraan sebelumnya wajib segera di-evict/diabaikan. Permintaan baru setelah kendaraan pergi tidak boleh membocorkan informasi kendaraan lama (*no stale track leakage*).

### **C5: Hasil Terlambat Setelah Klien Menyerah Tidak Bocor**
- **Definisi**: Jika pemrosesan inferensi (OCR/bodi) selesai terlambat setelah koneksi klien diputus (*client timeout/disconnect/abort*), hasil inferensi yang tertunda tersebut dilarang keras dibangkitkan kembali (*no late resurrection*) atau disajikan ke transaksi kendaraan berikutnya.

### **C6: `/get_image` Tanpa Gambar Palsu Tanpa Penanda**
- **Definisi**: Endpoint `/get_image` dilarang keras mengembalikan gambar hitam kosong (200 OK) tanpa penanda ketika berkas snapshot fisik tidak ditemukan di disk. Backend wajib:
  1. Mengembalikan citra placeholder yang bertuliskan secara jelas **"IMAGE NOT FOUND"**.
  2. Menyertakan header HTTP khusus: `X-ANPR-Missing: 1`.
  3. Mencatat log peringatan `[WARN] /get_image requested file missing`.
  *(Bila `ANPR_MISSING_IMAGE_MODE=404`, mengembalikan status HTTP 404 Not Found).*

### **C7: `/delete_image` Hanya Hapus File**
- **Definisi**: Pemanggilan `/delete_image` oleh sistem Parkour hanya menghapus berkas fisik foto snapshot di disk penyimpanan (`captures/`). Pemanggilan ini **tidak boleh mereset track kendaraan aktif di memori** atau membatalkan status konfirmasi kendaraan yang sedang berada di depan gerbang.

### **C8: Respons < 1.5 Detik dengan Batas Keras (*Hard Deadline*)**
- **Definisi**: Seluruh permintaan pemrosesan plat nomor (`/get_plate` dan `/capture_image`) wajib menyelesaikan eksekusi di bawah batas keras `ANPR_GET_PLATE_DEADLINE_SEC` (default 1.5 detik, toleransi maksimum $\le 1.5$ detik) dalam kondisi apa pun (termasuk saat inferensi dingin, antrean padat, atau kegagalan kamera) guna mencegah timeout 2.0 detik pada aplikasi Parkour POS. Bila sisa waktu tidak mencukupi untuk inferensi, sistem wajib memotong proses secara dini (*early abort*) dan mengembalikan amplop kosong cepat.

---

## 2. Tabel Pemetaan Port Jaringan

Sistem multi-gate beroperasi dengan konfigurasi port berikut:

| Layanan / Gate | Port Default | Protokol | Format URL Utama | Keterangan |
| :--- | :---: | :---: | :--- | :--- |
| **Gate IN (Masuk)** | **5000** | HTTP / REST | `http://<IP>:5000/get_plate` | Dispenser Tiket Masuk Parkour |
| **Gate OUT (Keluar)**| **5001** | HTTP / REST | `http://<IP>:5001/get_plate` | Kasir / Gate Barrier Keluar |
| **Dashboard UI & API**| **5050** | HTTP / WS | `http://<IP>:5050/` | Antarmuka monitoring multi-view |

*Catatan: Endpoint dengan penanda eksplisit `/gate/IN/...` dan `/gate/OUT/...` dapat diakses secara agnostik di seluruh port pendengar.*

---

## 3. Ketentuan Pengujian & Verdict
1. **TERBUKTI**: Wajib lolos pada pengujian pipeline nyata (video/stream nyata, bukan mock data), $n \ge 30$, dengan kondisi dan spesifikasi perangkat yang tercatat lengkap.
2. **SEBAGIAN**: Memenuhi aspek logika fungsional dasar namun belum teruji penuh pada perangkat target (misal baru di laptop, belum di Mini PC) atau memiliki batasan kondisi operasional khusus (misal mode degradasi).
3. **TERIMPLEMENTASI, BELUM TERVERIFIKASI**: Logika telah diterapkan di kode backend, namun verifikasi integrasi end-to-end membutuhkan interaksi perangkat fisik atau software pihak ketiga (Parkour POS).
4. **TIDAK DIVERIFIKASI**: Belum dilakukan pengujian empiris kuantitatif yang valid.

---

## 4. Checklist Verifikasi Lapangan & Lokasi Ground Truth
1. **Lembar Kontak Ground Truth**:
   - Berkas HTML lembar kontak berada di: [`output/contact_sheet.html`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/output/contact_sheet.html)
   - Berkas target pengisian label manual oleh tim lapangan (Elmi): `ground_truth.local.csv`
   - *Catatan Penting*: Folder `data/plates_test/` **bukan** sumber label ground truth resmi dan diabaikan dari pelacakan git.
2. **Perekaman Video Gerbang Tambahan**:
   - Membutuhkan 3 klip video CCTV gerbang fisik baru ($\ge 10$ detik, resolusi 720p/1080p) untuk melengkapi variasi dataset video uji ($\ge 5$ klip).
3. **Uji Coba Integrasi Fisik Parkour POS**:
   - Verifikasi respon gambar placeholder `"IMAGE NOT FOUND"` (HTTP 200 + header `X-ANPR-Missing: 1`) saat pemanggilan `/get_image` untuk berkas yang tidak ada.
4. **Verifikasi Kinerja Mini PC di Lapangan**:
   - Menjalankan suite audit kapasitas di perangkat fisik target (Intel N100 / RK3588) untuk mengonfirmasi stabilitas suhu dan FPS riil.
