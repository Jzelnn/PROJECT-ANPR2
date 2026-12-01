# Dokumentasi API & Peta Endpoint Lengkap ANPR Parkour

Dokumen ini memetakan seluruh antarmuka pemrograman aplikasi (API) yang tersedia di dalam backend ANPR Parkour. Seluruh rute, metode HTTP, skema data, parameter, dan kode status diekstraksi langsung dari kode sumber [`backend/app.py`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py) tanpa rekayasa.

---

## 1. Topologi Jaringan & Port Pendengar

Sistem ANPR Parkour berjalan dengan arsitektur **Multi-Port WSGI Middleware** (`MultiGateWSGIMiddleware` di `backend/app.py:8274-8287`). Masing-masing port TCP didedikasikan untuk entitas yang berbeda guna menjamin isolasi gerbang fisik:

| Port TCP | Gerbang / Layanan Target | Konteks Isolasi | Batasan Akses (Whitelist IP) |
| :--- | :--- | :--- | :--- |
| **5000** | **Gate IN (Masuk)** | Jalur dispenser masuk POS Parkour | `ANPR_ALLOWED_IPS_IN` (`config/cameras.yaml`) |
| **5001** | **Gate OUT (Keluar)** | Jalur dispenser keluar POS Parkour | `ANPR_ALLOWED_IPS_OUT` (`config/cameras.yaml`) |
| **5050** | **Dashboard UI & Admin** | Monitoring real-time, konfigurasi ROI, ekspor riwayat | Session Cookie / `ANPR_API_TOKEN` |

> [!NOTE]
> Permintaan HTTP ke Port 5000 akan otomatis diinjeksi variabel lingkungan WSGI `ANPR_PORT_GATE="IN"`, sedangkan permintaan ke Port 5001 akan diinjeksi `ANPR_PORT_GATE="OUT"` (`backend/app.py:7435-7437`).

---

## 2. Peta Endpoint Inti Integrasi Parkour POS (Format ALPR 2.9)

### 2.1 `/get_plate` & `/gate/<gate_id>/get_plate`
* **Metode HTTP**: `GET`, `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:7729-7730`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7729) & [`backend/app.py:7889-7890`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7889)
* **Deskripsi**: Dipanggil oleh aplikasi POS Parkour saat loop sensor mendeteksi mobil atau tombol tiket ditekan. Mengembalikan hasil pembacaan plat nomor kendaraan aktif di gerbang dalam format JSON ALPR 2.9.
* **Parameter Query / Body**:
  * `stream_url` (opsional, string): URL video/RTSP khusus untuk analisis frame instan (mode diagnostik).
* **Kode Status HTTP**: `200 OK`, `403 Forbidden` (jika IP tidak ada di whitelist), `500 Internal Server Error`.
* **Struktur Skema Respons JSON (Kendaraan Terkonfirmasi)**:
```json
{
  "data": {
    "alpr": [
      {
        "alpr": {
          "plates": [
            {
              "color": 0,
              "confidence": 95.1,
              "country": "",
              "plate_index": 0,
              "source_size": [1920, 1080],
              "text": "B 9*** J**",
              "vehicle_type": 1,
              "vehicle_type_name": "car"
            }
          ]
        },
        "description": "SUCCESS",
        "name": "ALPR 2.9",
        "picture": "C:\\Users\\Lenovo\\Documents\\PROJECT ANPR2\\output\\screenshots\\ALPR_IN_20261123_100000_B902JRN.jpg",
        "result": 1
      }
    ],
    "duration": 15
  },
  "response": {
    "code": 200,
    "message": "SUCCESS",
    "version": "ALPR 2.9"
  }
}
```
* **Struktur Skema Respons JSON (Gerbang Kosong / Belum Terkonfirmasi - Kontrak C1 & C2)**:
```json
{
  "data": {
    "alpr": [
      {
        "alpr": {
          "plates": []
        },
        "description": "SUCCESS",
        "name": "ALPR 2.9",
        "picture": "C:\\Users\\Lenovo\\Documents\\PROJECT ANPR2\\output\\screenshots\\ALPR_IN_20261123_100005_NONE.jpg",
        "result": 1
      }
    ],
    "duration": 5
  },
  "response": {
    "code": 200,
    "message": "SUCCESS",
    "version": "ALPR 2.9"
  }
}
```

---

### 2.2 `/capture_image` & `/gate/<gate_id>/capture_image`
* **Metode HTTP**: `GET`, `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:7692-7693`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7692) & [`backend/app.py:7906-7907`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7906)
* **Deskripsi**: Dipanggil oleh aplikasi POS Parkour untuk memaksa pengambilan frame snapshot resolusi tinggi dari stream kamera gerbang, menjalankan inferensi pembacaan plat secara sinkron/asinkron, dan menyimpannya ke disk. Format respons 100% identik dengan `/get_plate`.
* **Perbedaan dengan `/get_plate`**: Menjamin atribut `is_capture=True` di mana frame kamera aktif selalu disimpan ke direktori snapshot bahkan jika plat tidak terbaca.

---

### 2.3 `/get_image` & `/api/get_image`
* **Metode HTTP**: `GET`, `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:7753-7754`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7753)
* **Deskripsi**: Mengambil berkas citra JPEG fisik dari transaksi / deteksi kendaraan terakhir untuk ditampilkan pada antarmuka kasir atau dicetak di tiket parkir.
* **Parameter Query / Body Form**:
  * `path` / `image_path` / `filename` (opsional, string): Path absolut atau nama berkas citra. Jika tidak diberikan (perilaku umum sistem POS Parkour lawas), backend otomatis mengembalikan foto yang berpasangan dengan plat nomor dari panggilan `/get_plate` terakhir (`backend/app.py:7760-7769`).
* **Header Khusus**:
  * `Content-Type`: `image/jpeg`
  * `X-ANPR-Missing`: Diset `"true"` jika berkas asli hilang dan sistem mengirimkan citra placeholder hitam (`backend/app.py:7809-7815`).
* **Kode Status HTTP**:
  * `200 OK`: Citra berhasil disajikan.
  * `404 Not Found`: Jika berkas tidak ditemukan dan mode `ANPR_MISSING_IMAGE_MODE="404"`.

---

### 2.4 `/delete_image` & `/api/delete_image`
* **Metode HTTP**: `POST`, `DELETE`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:7825-7826`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7825)
* **Deskripsi**: Menghapus berkas snapshot citra dari disk lokal setelah tiket diterbitkan atau kendaraan selesai diproses oleh POS.
* **Parameter Query / Body JSON / Form**:
  * `path` / `image_path` / `filename` (opsional, string): Path citra yang akan dihapus. Jika kosong, menghapus citra dari respon `/get_plate` terakhir.
* **Respons JSON**:
```json
{
  "code": 200,
  "message": "File berhasil dihapus",
  "path": "C:\\Users\\Lenovo\\Documents\\PROJECT ANPR2\\output\\screenshots\\ALPR_IN_20261123_100000_B902JRN.jpg"
}
```

---

## 3. Peta Endpoint Monitoring & Dashboard UI (Port 5050)

### 3.1 `/api/health`
* **Metode HTTP**: `GET`
* **Lokasi Kode**: [`backend/app.py:6675`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6675)
* **Deskripsi**: Health-check sistem untuk monitoring kesiapan engine, status GPU/CPU, status thread worker, dan status stream per gate.
* **Respons JSON**:
```json
{
  "status": "healthy",
  "version": "2.9",
  "branch": "laptop-multicam",
  "commit": "c10f310",
  "device": "cpu",
  "cuda_available": false,
  "ocr_engine": "paddle",
  "gates": {
    "IN": {
      "name": "Gate Masuk",
      "status": "connected",
      "running": true,
      "fps": 24.8,
      "worker_running": true,
      "active_tracks": 1
    },
    "OUT": {
      "name": "Gate Keluar",
      "status": "connected",
      "running": true,
      "fps": 25.0,
      "worker_running": true,
      "active_tracks": 0
    }
  }
}
```

---

### 3.2 `/api/live_stream` & `/gate/<gate_id>/stream`
* **Metode HTTP**: `GET`
* **Lokasi Kode**: [`backend/app.py:6746`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6746) & [`backend/app.py:7929-7930`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7929)
* **Deskripsi**: Menyajikan live streaming video MJPEG berkecepatan tinggi (25 FPS) langsung dari buffer memori `csm.latest_jpeg`.
* **Header Respons**: `Content-Type: multipart/x-mixed-replace; boundary=frame`.

---

### 3.3 `/ws/live` (WebSocket Real-Time Feed)
* **Protokol**: WebSocket (`@sock.route('/ws/live')`)
* **Lokasi Kode**: [`backend/app.py:6352`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6352)
* **Deskripsi**: Menyediakan saluran WebSocket bi-directional berkecepatan tinggi untuk mengirimkan telemetri bounding box kendaraan, kotak plat nomor, status konfirmasi, dan statistik FPS secara real-time ke antarmuka web monitoring.
* **Payload WebSocket JSON**:
```json
{
  "gate_id": "IN",
  "timestamp": 1795403500.123,
  "fps": 24.8,
  "tracks": [
    {
      "track_id": 1,
      "lifecycle_state": "ACTIVE",
      "status": "CONFIRMED",
      "plate": "B 9*** J**",
      "confidence": 0.95,
      "vehicle_type": "car",
      "body_style": "SUV",
      "bbox": [400, 250, 600, 450],
      "plate_bbox": [439, 293, 525, 339],
      "inside_roi": true
    }
  ]
}
```

---

### 3.4 `/api/history` & `/gate/<gate_id>/history`
* **Metode HTTP**: `GET`
* **Lokasi Kode**: [`backend/app.py:6926`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6926) & [`backend/app.py:7968`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7968)
* **Deskripsi**: Mengambil daftar riwayat kendaraan yang telah terkonfirmasi masuk/keluar gerbang (maksimal 100 entri terakhir tersimpan di RAM).
* **Parameter Query**: `gate_id` (`IN` atau `OUT`).

---

### 3.5 `/api/export`
* **Metode HTTP**: `GET`
* **Lokasi Kode**: [`backend/app.py:6940`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6940)
* **Deskripsi**: Mengunduh seluruh riwayat kendaraan ke dalam format berkas CSV (`anpr_history_YYYYMMDD_HHMM.csv`).
* **Header Respons**: `Content-Type: text/csv`, `Content-Disposition: attachment; filename=...`.

---

### 3.6 `/api/detect`
* **Metode HTTP**: `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:6867-6869`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6867)
* **Deskripsi**: Endpoint manual pengujian inferensi citra tunggal (Single-shot inference).
* **Body**: `multipart/form-data` dengan field `image` berisi berkas gambar JPG/PNG.

---

### 3.7 `/api/upload_video`
* **Metode HTTP**: `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:6829`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6829)
* **Deskripsi**: Mengunggah berkas video simulasi (`.mp4`, `.avi`, `.mov`) untuk diuji oleh sistem di lingkungan lab/kantor tanpa CCTV fisik. Video disimpan ke `test/videos/uploaded_test_video.mp4` dan otomatis dihubungkan ke stream gerbang.

---

### 3.8 `/api/config/interest_area`
* **Metode HTTP**: `GET`, `POST`, `OPTIONS`
* **Lokasi Kode**: [`backend/app.py:6535`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6535)
* **Deskripsi**: Membaca (`GET`) atau memperbarui (`POST`) koordinat Region of Interest (ROI) dispenser secara visual dari antarmuka web.
* **Body Request POST JSON**:
```json
{
  "gate_id": "IN",
  "roi": [0.10, 0.15, 0.90, 0.95]
}
```

---

## 4. Keamanan, Autentikasi & Otorisasi

* **Mekanisme Token API**: Panggilan ke endpoint manajemen dilindungi header `Authorization: Bearer <TOKEN>` yang disesuaikan dengan nilai `ANPR_API_TOKEN` (`backend/app.py:5869`).
* **Sesi Login Web**: Login menggunakan cookie sesi terenkripsi AES via `ANPR_SESSION_SECRET` (`backend/app.py:5886`).
* **Bypass Mode**: Jika sistem berjalan di lingkungan offline terisolasi pada gardu fisik, autentikasi dapat dinonaktifkan dengan menyetel `ANPR_AUTH_DISABLED="1"` (`backend/app.py:5873`).
