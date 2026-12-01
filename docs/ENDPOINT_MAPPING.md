# DOKUMEN PEMETAAN ENDPOINT ANPR (ALPR KIT 2.9 & INTERNAL API)
**Commit**: `be2027d` (Tag: `laptop-multicam-audit-v3`)  
**Basis Kode**: `PROJECT-ANPR2` (Cabang `laptop-multicam`)  
**Tanggal**: 20 November 2026  

Dokumen ini disusun untuk supervisor dan tim lapangan (Elmi) guna memetakan seluruh antarmuka HTTP/REST, skema komunikasi, kepatuhan kontrak, dan tingkat verifikasi empiris yang telah dicapai.

---

### 1. Tabel Pemetaan Endpoint ALPR Kit Parkour

| Endpoint | Fungsi | Skema Respons | Perilaku Sistem (Kosong, Pending, Tekan Ulang, Hilang, Timeout) | Port per Gate | Status Bukti (Sumber Data & Tanggal) | Yang Belum Diverifikasi |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`/get_plate`** | Mengambil hasil pembacaan plat nomor kendaraan untuk penerbitan tiket masuk/keluar. | JSON ALPR Kit 2.9 Envelope: `{"data": {"alpr": [{"alpr": {"plates": [{"text": "B 1234 ABC", "confidence": 0.95}], "cap_file": ""}}]}, "status": "success"}` | - **Adegan Kosong (C1)**: Membalas plat kosong cepat (`dur_ms <= 15ms`), tiket tetap terbit.<br>- **Kendaraan Ada, Belum Pasti (C2)**: Menunggu maks `ANPR_PENDING_WAIT_SEC` (0.85s). Jika tetap belum terkonfirmasi, membalas kosong.<br>- **Tekan Berulang (C3)**: Selama mobil sama (track sama), mengembalikan plat yang sama dan membuat snapshot baru di disk.<br>- **Kendaraan Pergi (C4)**: Hysteresis 1.0s; plat lama tidak dipakai lagi setelah mobil keluar.<br>- **Batas Keras Timeout (C8)**: Dipotong maks 1.5 detik (`ANPR_GET_PLATE_DEADLINE_SEC`) agar Parkour tidak hang. | Port 5000 (IN)<br>Port 5001 (OUT)<br>Atau via path `/gate/{IN\|OUT}/get_plate` di port 5000 | **TERBUKTI [NYATA]** di lab laptop Windows:<br>- Uji nyata video `test_car.mp4` & `test_car_out.mp4` (20 Nov 2026)<br>- Log bukti: `output/audit/t2a_pending_unconfirmed_raw.csv` & `t2b_cold_scan_raw.csv`<br>- Kompatibilitas skema didasarkan pada emulator K-129 (`Parkour Uji ALPR/`) | Integrasi fisik dengan software Parkour POS asli di gate lapangan. |
| **`/capture_image`** | Memaksa pengambilan frame kamera, inferensi plat, dan mengembalikan path file snapshot. | JSON ALPR Kit 2.9 Envelope dengan `cap_file` terisi: `{"data": {"alpr": [{"alpr": {"cap_file": "ALPR_IN_...jpg", ...}}]}}` | Menjalankan inferensi dan menyimpan file fisik JPEG ke folder `captures/`. | Port 5000 (IN)<br>Port 5001 (OUT) | **TERBUKTI [NYATA]**:<br>- Unit test `tests/test_parkour_contract.py`<br>- Log verifikasi 20 Nov 2026 | Perilaku timeout di jaringan Wi-Fi/LAN lapangan. |
| **`/get_image`** | Mengunduh file foto bukti kendaraan yang berpasangan dengan tiket. | `image/jpeg` binary stream. Mendukung parameter body JSON `{"image_path": "..."}` atau tanpa parameter. | - **Request tanpa path**: Menyajikan foto snapshot dari respon `/get_plate` terakhir gate terkait.<br>- **Adegan Kosong**: Menyajikan frame dari buffer in-memory TTL (RAM) tanpa membebani disk.<br>- **File Hilang (C6)**: Mengembalikan citra placeholder bertuliskan "IMAGE NOT FOUND" dengan header HTTP `X-ANPR-Missing: 1` dan log peringatan (atau 404 jika `ANPR_MISSING_IMAGE_MODE=404`). | Port 5000 (IN)<br>Port 5001 (OUT) | **TERBUKTI [NYATA]**:<br>- Uji coba request pasangan pada `tests/test_parkour_contract.py` dan `verify_c5_disconnect_leak.py` (20 Nov 2026) | Apakah Parkour POS versi produksi crash jika menerima status 404 atau header missing image. |
| **`/delete_image`** | Menghapus file foto snapshot dari disk setelah tiket selesai diproses. | `{"status": "success", "message": "File deleted"}` | **Isolasi Track (C7)**: Hanya menghapus file fisik di disk (`captures/`). **TIDAK MERESET** track AI kendaraan di memori. Jika tombol ditekan kembali saat mobil masih di dispenser, plat tetap sama dan foto baru dibuat. | Port 5000 (IN)<br>Port 5001 (OUT) | **TERBUKTI [NYATA]**:<br>- Uji pipeline nyata S12 di `tests/test_parkour_contract.py` (20 Nov 2026) | Frekuensi pemanggilan `/delete_image` oleh Parkour POS asli saat transaksi batal. |
| **`/api/stream/capture`** | Endpoint legacy ALPR Kit untuk mengambil frame aktif kamera. | JSON envelope `{"code": 200, "data": {"image_url": "..."}}` | Mengambil snapshot dari `CameraStreamManager` saat ini. | Port 5000 (IN)<br>Port 5001 (OUT) | **TERBUKTI [MOCK]**:<br>- Uji backward compatibility `backend/app.py` baris 7900-7950 | Penggunaan di software Parkour versi lama. |

---

### 2. Endpoint Khusus yang Dilindungi IP Allowlist (Non-Token)

Untuk endpoint operasional gate di luar `/api/*`, keamanan ditegakkan melalui filter alamat IP asal:

1. **`/delete_image`**:
   - **Mekanisme Guard**: [backend/app.py baris 7747-7756](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7747-L7756).
   - **Aturan**: Hanya menerima permintaan dari IP yang terdaftar pada `allowed_ips` di konfigurasi kamera masing-masing gate (`config/cameras.yaml`). IP non-allowlist ditolak dengan HTTP `403 Forbidden`.
2. **Multi-Port WSGI Listener (`GatePortWSGIMiddleware`)**:
   - **Mekanisme Guard**: [backend/app.py baris 8098-8120](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L8098-L8120).
   - **Aturan**: Pada port 5000 dan 5001, jika `allowed_ips` dikonfigurasi, semua IP remote selain loopback (`127.0.0.1`, `::1`, `localhost`) dan IP allowlist akan langsung ditolak HTTP `403 Forbidden` pada level socket WSGI sebelum masuk ke aplikasi Flask.

---

### 3. Endpoint yang Mewajibkan Autentikasi Token (`ANPR_API_TOKEN`)

Seluruh endpoint dashboard pemantauan, konfigurasi, dan data historis di bawah rute `/api/*` dilindungi autentikasi ketat via `@app.before_request`:

| Endpoint | Metode | Persyaratan Autentikasi | Catatan Keamanan |
| :--- | :---: | :--- | :--- |
| **`/api/history`** | GET | Header `Authorization: Bearer <TOKEN>` atau Cookie Sesi HttpOnly | Riwayat transaksi kendaraan |
| **`/api/export`** | GET | Header Token atau Cookie Sesi | Ekspor riwayat ke CSV |
| **`/api/cameras`** | GET/POST | Header `Authorization / X-API-Token` (Wajib untuk POST) | Modifikasi data stream CCTV |
| **`/api/live_stream`** | GET | Header Token atau Cookie Sesi | Stream MJPEG live |
| **`/captures/<file>`** | GET | Header Token atau Cookie Sesi | Akses langsung ke file raw snapshot |
| **`/view_result`** | GET | Header Token atau Cookie Sesi | Akses preview hasil annotasi |
| **`/ws/live`** | WebSocket | Parameter URL `?token=<TOKEN>` | Saluran WebSocket realtime telemetry |
| **`/api/auth/session`** | POST | Header `X-API-Token` atau `Authorization` | Endpoint pertukaran token dengan Cookie HttpOnly (dilengkapi brute-force rate limiter 10x gagal / menit) |

---

### 4. Ringkasan Status Bukti & Yang Belum Terverifikasi

1. **Yang SUDAH Terbukti di Lab (Laptop x86-64)**:
   - Pemisahan port per gate (Port 5000 -> IN, Port 5001 -> OUT) berfungsi deterministik.
   - Guard kesegaran adaptif dan pemotongan hard deadline 1.5 detik mematuhi kontrak latensi.
   - Siklus penekanan berulang (C3), isolasi delete image (C7), dan client disconnect (C5) terbukti 100% pada pipeline nyata.
2. **Yang BELUM Bisa Diverifikasi Tanpa Gate Fisik**:
   - Respon Parkour produksi ketika menerima HTTP 404 dari `/get_image`.
   - Perilaku timeout di sisi Parkour POS jika latency jaringan LAN gerbang $> 1.0$ detik.
   - Pengujian fisik switch button dan loop detector hardware di dispenser masuk/keluar.
