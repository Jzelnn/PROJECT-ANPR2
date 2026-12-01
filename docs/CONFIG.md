# Kamus Konfigurasi & Variabel Lingkungan ANPR Parkour

Dokumen ini mendokumentasikan seluruh variabel lingkungan (*environment variables*) dan parameter konfigurasi yang digunakan di dalam sistem ANPR Parkour. Seluruh data diekstraksi secara presisi dari kode sumber [`backend/config.py`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/config.py) dan [`backend/app.py`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py).

---

## 1. Konfigurasi Threading, Runtime & Perangkat Keras

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_TORCH_THREADS` | Integer | `_DEFAULT_CPU_THREADS` (min 2, max 4) | `backend/app.py:18, 380, 1455` | Mengatur batas thread komputasi PyTorch CPU via `torch.set_num_threads()`. |
| `TORCH_NUM_THREADS` | Integer | Sama dengan `ANPR_TORCH_THREADS` | `backend/app.py:18, 28` | Variabel lingkungan standar PyTorch untuk thread CPU. |
| `OMP_NUM_THREADS` | Integer | `_CONFIGURED_THREADS` | `backend/app.py:25, 2627` | Mengatur jumlah thread OpenMP untuk operasi matriks backend C/C++. |
| `OPENBLAS_NUM_THREADS` | Integer | `_CONFIGURED_THREADS` | `backend/app.py:26` | Mengatur batas worker OpenBLAS. |
| `MKL_NUM_THREADS` | Integer | `_CONFIGURED_THREADS` | `backend/app.py:27` | Mengatur batas worker Intel MKL jika tersedia. |
| `OPENCV_NUM_THREADS` | Integer | `1` (ARM) / `2` (x86) | `backend/app.py:62` | Mengatur jumlah thread internal OpenCV (`cv2.setNumThreads`). |
| `ANPR_PURE_ARM` | Boolean/Str | `""` | `backend/app.py:240`, `backend/config.py:61` | Memaksa sistem berjalan dalam mode murni ARM (Raspberry Pi), menonaktifkan PaddleOCR untuk mencegah crash SIGILL. |
| `ANPR_DEVICE` | String | `"cuda"` jika ada CUDA, else `"cpu"` | `backend/app.py:377` | Menentukan hardware target eksekusi YOLO (`cpu` atau `cuda`). |
| `USE_XNNPACK` | String | `"0"` | `backend/app.py:22` | Flag aktivasi backend XNNPACK PyTorch. |
| `TORCH_DISABLE_XNNPACK` | String | `"1"` | `backend/app.py:23` | Menonaktifkan akselerator XNNPACK pada PyTorch ARM untuk stabilitas inferensi. |

---

## 2. Konfigurasi Model AI & Path Direktori

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_VEHICLE_MODEL` | String/Path | `models/vehicle/best.pt` | `backend/config.py:21` | Path model YOLO deteksi kendaraan (Mobil, Motor, Bus, Truk, Pickup). |
| `ANPR_PLATE_MODEL` | String/Path | `models/plate/best.pt` | `backend/config.py:23` | Path model YOLO deteksi plat nomor & petunjuk sub-tipe bodi (3 kelas). |
| `ANPR_PLATE_LEGACY_MODEL` | String/Path | `models/plate/legacy.pt` | `backend/config.py:25` | Model cadangan deteksi plat 1 kelas untuk plat gelap/kuning/militer. |
| `ANPR_BODY_TYPE_MODEL` | String/Path | `models/body_type/best.pt` | `backend/config.py:27` | Path model klasifikasi sub-tipe bodi mobil (Sedan, SUV, MPV, Hatchback). |
| `ANPR_CHARACTER_MODEL` | String/Path | `models/character/best.pt` | `backend/config.py:29` | Path model YOLO deteksi karakter huruf dan angka (Pass 1 OCR). |
| `ANPR_ALLOW_MODEL_DOWNLOAD` | Boolean/Str | `"0"` | `backend/app.py:2568` | Mengizinkan pengunduhan otomatis bobot model dari internet jika berkas lokal tidak ada. |
| `PADDLE_PDX_CACHE_HOME` | String/Path | `output/.paddlex` | `backend/app.py:287, 291` | Direktori cache model PaddleX dan model detection PP-OCRv4. |
| `PADDLE_HOME` | String/Path | `output/.paddleocr` | `backend/app.py:306, 310` | Direktori cache model PaddleOCR native. |
| `MPLCONFIGDIR` | String/Path | `output/.matplotlib` | `backend/app.py:312` | Direktori konfigurasi dan cache font Matplotlib. |

---

## 3. Konfigurasi Mesin OCR (Hierarchy & Fallback)

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_OCR_ENGINE` | String | `"paddle"` (x86) / `"yolo_char"` (ARM) | `backend/config.py:63` | Engine OCR utama yang aktif di gerbang. Opsi: `paddle` atau `yolo_char`. |
| `DISABLE_PADDLE` | Boolean/Str | `"0"` | `backend/app.py:315`, `backend/config.py:64` | Mematikan modul PaddleOCR secara paksa dan mengalihkan seluruh OCR ke YOLO Char + RapidOCR. |
| `ANPR_ALLOW_PADDLE_FALLBACK` | Boolean/Str | `"0"` | `backend/app.py:315` | Mengizinkan fallback ke PaddleOCR saat OCR engine utama diset ke `yolo_char`. |
| `ANPR_CHAR_SKIP_RAPID` | Float | `0.85` | `backend/app.py:2701` | Jika skor konfidensi model karakter YOLO $\ge 0.85$ dan struktur plat valid, eksekusi RapidOCR dilewati (*early exit*). |
| `ANPR_CHAR_CONF` | Float | `0.15` | `backend/app.py:2694` | Ambang batas konfidensi deteksi kotak karakter per huruf. |
| `ANPR_CHAR_IMGSZ` | Integer | `384` | `backend/app.py:1851, 5661` | Resolusi resolusi crop plat untuk input model karakter YOLO. |
| `ANPR_RAPIDOCR` | Boolean/Str | `"1"` | `backend/app.py:2862` | Mengaktifkan/menonaktifkan Pass 2 RapidOCR (PP-OCRv4 ONNX Runtime). |
| `ANPR_RAPID_FULL_DET` | String | `"auto"` | `backend/app.py:2923` | Menentukan kapan RapidOCR menjalankan DBNet detector penuh vs recognizer saja. |
| `ANPR_RAPID_ROW_RATIO` | Float | `0.74` | `backend/app.py:2875` | Rasio batas pemisah baris atas dan baris bawah plat nomor Indonesia. |
| `ANPR_OCR_LONGER_WINS` | Boolean/Str | `"0"` | `backend/app.py:2672` | Kebijakan fusi: jika aktif, teks plat yang lebih panjang diutamakan jika sama-sama valid. |
| `ANPR_COMPACT_PLATE` | Boolean/Str | `"0"` | `backend/app.py:1665` | Jika diaktifkan (`1`), respon plat nomor dihilangkan spasinya (contoh: `B902JRN`). |
| `ANPR_PLATE_SPACE` | Boolean/Str | `"1"` | `backend/app.py:1666` | Kebalikan `ANPR_COMPACT_PLATE`, mengatur apakah plat diberi pemisah spasi standar. |

---

## 4. Konfigurasi Deteksi & Tracking Kendaraan

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_IMG_SIZE` | Integer | `384` | `backend/app.py:369` | Ukuran input resolusi inferensi model kendaraan pada mode foto / cold scan. |
| `ANPR_VEHICLE_STREAM_IMGSZ` | Integer | `384` | `backend/app.py:370, 5149` | Ukuran input resolusi inferensi model kendaraan pada worker background stream. |
| `ANPR_VEHICLE_CONF` | Float | `0.48` | `backend/app.py:371` | Ambang batas awal pembuatan track kendaraan baru di ROI. |
| `ANPR_VEHICLE_CONTINUE_CONF` | Float | `0.38` | `backend/app.py:372` | Ambang batas histeresis untuk mempertahankan pelacakan kendaraan yang sudah ada. |
| `ANPR_MOTOR_CONF` | Float | `0.38` | `backend/app.py:373` | Ambang batas deteksi khusus kendaraan roda dua (sepeda motor). |
| `ANPR_PLATE_CONF` | Float | `0.15` | `backend/app.py:374` | Ambang batas deteksi bounding box plat nomor pada frame kendaraan. |
| `ANPR_IOU_THRESH` | Float | `0.35` | `backend/app.py:375` | Ambang batas IoU asosiasi pelacakan antar-frame (Vehicle Tracker). |
| `ANPR_FRAME_SKIP` | Integer | `1` | `backend/app.py:376` | Rasio pemrosesan frame (1 = semua frame diproses, 2 = proses 1 lewati 1). |
| `ANPR_ROI_XMIN` | Float | `0.18` | `backend/app.py:395` | Batas kiri area minat (*Region of Interest*) bawaan jika tidak ada `cameras.yaml`. |
| `ANPR_ROI_YMIN` | Float | `0.12` | `backend/app.py:396` | Batas atas area minat bawaan. |
| `ANPR_ROI_XMAX` | Float | `0.82` | `backend/app.py:397` | Batas kanan area minat bawaan. |
| `ANPR_ROI_YMAX` | Float | `0.88` | `backend/app.py:398` | Batas bawah area minat bawaan. |
| `ANPR_LOST_TIMEOUT` | Float | `4.5` (detik) | `backend/app.py:409` | Batas waktu toleransi track tidak terlihat sebelum statusnya diubah menjadi `LOST`. |
| `ANPR_LOST_FRAMES` | Integer | `2` (frame) | `backend/app.py:410` | Batas jumlah frame berturut-turut kendaraan berada di luar ROI sebelum ditandai keluar. |
| `ANPR_LIVE_TRACK_MAX_AGE` | Float | `1.5` (detik) | `backend/app.py:7298` | Usia maksimum data track aktif di RAM yang masih boleh disajikan langsung ke `/get_plate`. |

---

## 5. Kontrak Operasional & Freshness Guard (C1 s.d. C8)

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_GATE_FRAME_MAX_AGE_MS` | Float | `600.0` (ms) | `backend/app.py:6681, 7450` | Toleransi dasar kesegaran frame kamera (Guard C4 & C5). Jika kamera mati $> 600$ms, respon dipotong menjadi kosong. |
| `ANPR_PENDING_WAIT_SEC` | Float | `0.85` (detik) | `backend/app.py:7479` | Batas waktu tunggu saat kendaraan baru masuk ROI dan OCR background sedang berjalan. |
| `ANPR_GET_PLATE_DEADLINE_SEC` | Float | `1.5` (detik) | `backend/app.py:7617` | **Batas Waktu Keras (Hard Deadline C8)**. Endpoint `/get_plate` WAJIB mengembalikan balasan dalam waktu $\le 1.5$ detik. |
| `ANPR_CLIENT_TIMEOUT_SEC` | Float | `2.0` (detik) | `backend/app.py:7684` | Batas batas timeout klien Parkour POS. |
| `ANPR_MISSING_IMAGE_MODE` | String | `"placeholder"` | `backend/app.py:7808` | Perilaku endpoint `/get_image` jika berkas foto tidak ditemukan (`placeholder` atau `404`). |
| `ANPR_DEBUG_AUDIT` | Boolean/Str | `"0"` | `backend/app.py:7406, 7588, 7670` | Menampilkan log detail metrik internal jalur respon (`[PARKOUR_RES_SOURCE]`). |

---

## 6. Jaringan, Keamanan, Multi-Port & CCTV

| Nama Variabel | Tipe Data | Nilai Default | Lokasi Kode | Arti & Perilaku Operasional |
| :--- | :--- | :--- | :--- | :--- |
| `ANPR_BIND_HOST` | String | `127.0.0.1` (Win) / `0.0.0.0` (Linux) | `backend/app.py:8180, 8227` | Alamat IP binding antarmuka jaringan HTTP server. |
| `ANPR_GATE_IN_PORT` | Integer | `5000` | `backend/config.py:104, 121` | Port HTTP khusus dispenser Gate IN (Port 5000). |
| `ANPR_GATE_OUT_PORT` | Integer | `5001` | `backend/config.py:106, 131` | Port HTTP khusus dispenser Gate OUT (Port 5001). |
| `ANPR_DASHBOARD_PORT` | Integer | `5050` | `backend/config.py:110, 142` | Port HTTP untuk Dashboard UI dan Admin Panel. |
| `ANPR_ALLOWED_IPS_IN` | String (CSV) | `""` (Empty = local only) | `backend/config.py:122` | Daftar putih IP yang diizinkan memanggil Port 5000 (Gate IN). |
| `ANPR_ALLOWED_IPS_OUT` | String (CSV) | `""` (Empty = local only) | `backend/config.py:132` | Daftar putih IP yang diizinkan memanggil Port 5001 (Gate OUT). |
| `ANPR_AUTH_DISABLED` | Boolean/Str | `"0"` | `backend/app.py:5873` | Jika diset `"1"`, menonaktifkan autentikasi token/sesi pada Dashboard UI. |
| `ANPR_API_TOKEN` | String | `""` | `backend/app.py:5869` | Token bearer rahasia untuk otorisasi API administratif. |
| `ANPR_SESSION_SECRET` | String | Auto-generated UUID | `backend/app.py:5886` | Kunci rahasia enkripsi cookie sesi Flask. |
| `ANPR_COOKIE_SECURE` | Boolean/Str | `"0"` | `backend/app.py:6032, 6053` | Mewajibkan atribut `Secure` pada cookie sesi HTTPS. |
| `ANPR_CORS_ORIGINS` | String (CSV) | `""` | `backend/app.py:5854` | Daftar domain asal yang diizinkan untuk Cross-Origin Resource Sharing (CORS). |
| `ANPR_CCTV_STREAM_URL` | String/URL | `""` / `test/videos/test_car.mp4` | `backend/app.py:6289, 7087, 8244` | URL RTSP / HTTP stream CCTV utama atau fallback berkas video. |
| `ANPR_CCTV_USER` | String | `""` (Fallback `"admin"`) | `backend/app.py:1179` | Kredensial username autentikasi RTSP CCTV. |
| `ANPR_CCTV_PASSWORD` | String | `""` | `backend/app.py:1180` | Kredensial password autentikasi RTSP CCTV. |
| `ANPR_AUTO_START_GATES` | Boolean/Str | `"1"` | `backend/app.py:8247` | Memulai thread stream seluruh gerbang otomatis saat server dijalankan. |
| `ANPR_AUTO_START_CCTV` | Boolean/Str | `"1"` | `backend/app.py:8249` | Memulai koneksi stream kamera bawaan saat server dijalankan. |

---

## 7. Parameter Konfigurasi File YAML (`config/cameras.yaml`)

Struktur hierarki berkas konfigurasi multi-kamera:
```yaml
gates:
  IN:
    name: "Gate Masuk"              # Nama deskriptif gerbang
    port: 5000                      # Port pendengar TCP gerbang IN
    allowed_ips:                    # Whitelist IP dispenser gerbang IN
      - "127.0.0.1"
      - "192.168.1.100"
    source: "rtsp://admin:pass@192.168.1.64:554/Streaming/Channels/101" # URL RTSP
    roi: [0.10, 0.15, 0.90, 0.95]   # [ymin, xmin, ymax, xmax] normalisasi 0.0 - 1.0
    fps_limit: 25                   # Batas laju konsumsi frame per detik
    auto_reconnect: true            # Reconnect otomatis jika koneksi CCTV terputus
    min_confidence: 0.70            # Ambang batas konfirmasi plat gerbang
  OUT:
    name: "Gate Keluar"
    port: 5001
    allowed_ips: []
    source: "rtsp://admin:pass@192.168.1.65:554/Streaming/Channels/101"
    roi: [0.10, 0.15, 0.90, 0.95]
    fps_limit: 25
    auto_reconnect: true
    min_confidence: 0.70

settings:
  worker_mode: "thread"             # Model concurrency background worker ('thread')
  dashboard_port: 5050              # Port antarmuka web monitoring & admin
  inference_lock: true              # Mutex lock inferensi AI lintas-thread
  compact_plate: true               # Format teks plat (tanpa spasi / dengan spasi)
  auto_start_all: true              # Otomatis start worker stream saat inisialisasi
```
