# Arsitektur Sistem, Model Threading & Siklus Hidup ANPR Parkour

Dokumen arsitektur ini merangkum desain teknis backend ANPR Parkour, model konkurensi multi-thread, isolasi gerbang fisik, mesin status pelacakan kendaraan (*state machine*), serta alur eksekusi panggilan API `/get_plate`. Seluruh deskripsi didasarkan langsung pada implementasi kode sumber [`backend/app.py`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py) dan [`backend/config.py`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/config.py).

---

## 1. Topologi Jaringan & Multi-Port Middleware

Untuk memastikan **isolasi 100% antar-gerbang fisik** (Gate IN vs Gate OUT) dan mencegah terjadinya interferensi data atau perlombaan memori (*race conditions*), backend mengimplementasikan arsitektur multi-port berbasis WSGI middleware:

```mermaid
flowchart TD
    POS_IN["Aplikasi POS Masuk (Gate IN)"] -->|HTTP Port 5000| MW_IN["MultiGateWSGIMiddleware (Gate IN)"]
    POS_OUT["Aplikasi POS Keluar (Gate OUT)"] -->|HTTP Port 5001| MW_OUT["MultiGateWSGIMiddleware (Gate OUT)"]
    DASH["Browser / Operator Gardu"] -->|HTTP Port 5050| DASH_SRV["Dashboard UI & WebSocket Server"]

    subgraph Memory_Space ["Ruang Memori Backend (Flask Process)"]
        MW_IN -->|Injeksi ANPR_PORT_GATE='IN'| ROUTER["Flask Request Router (/get_plate)"]
        MW_OUT -->|Injeksi ANPR_PORT_GATE='OUT'| ROUTER
        DASH_SRV --> ROUTER

        ROUTER --> CTX_IN["GateContext['IN']\n(csm_in, siw_in, cm_in)"]
        ROUTER --> CTX_OUT["GateContext['OUT']\n(csm_out, siw_out, cm_out)"]
    end
```

### Detail Komponen Isolasi:
1. **`MultiGateWSGIMiddleware`** ([`backend/app.py:8274`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L8274)):
   Mencegat setiap koneksi TCP yang masuk ke Port 5000 atau Port 5001. Memvalidasi IP pengirim terhadap daftar putih `allowed_ips` gerbang terkait, kemudian menyematkan variabel lingkungan WSGI `environ["ANPR_PORT_GATE"] = gate_id`.
2. **`GateContext`** ([`backend/app.py:6250`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6250)):
   Masing-masing gerbang memiliki *instance* mandiri untuk:
   - `camera_stream_manager` (`CameraStreamManager`)
   - `stream_inference_worker` (`StreamInferenceWorker`)
   - `confirmation_manager` (`VehicleConfirmationManager`)
   - `last_alpr_response_image` (Dictionary path foto respons)

---

## 2. Model Threading & Pemisahan Ingest Kamera dari Inferensi AI

Sistem menerapkan prinsip **decoupling asinkron** antara pengambilan frame dari RTSP kamera CCTV dan pemrosesan komputasi AI berbeban berat:

```mermaid
flowchart LR
    RTSP["Kamera CCTV RTSP\n(25 FPS H.264)"] -->|cv2.VideoCapture| CAM_TH["Thread: CamStream_IN\n(CameraStreamManager)"]
    
    subgraph CSM ["CameraStreamManager Buffer"]
        CAM_TH -->|1. Tulis Frame Segar| MEM_FRAME["csm.latest_frame (RAM)\ncsm.latest_frame_time = time.time()"]
        CAM_TH -->|2. Signal Frame Baru| COND["threading.Condition"]
    end

    COND -.->|3. wait_for() bangunkan| WORKER_TH["Thread: StreamWorker_IN\n(StreamInferenceWorker)"]

    subgraph AI_PIPELINE ["Pipeline Inferensi AI Latar Belakang"]
        WORKER_TH -->|4. Salin Frame| INFER["run_anpr(is_stream=True)"]
        INFER --> YOLO_V["Deteksi Kendaraan (YOLO)"]
        YOLO_V --> YOLO_P["Deteksi Plat (YOLO)"]
        YOLO_P --> OCR_ENG["OCR Engine (Paddle / YOLO Char / Rapid)"]
        OCR_ENG --> VCM["VehicleConfirmationManager\n(Asosiasi Track & Konfirmasi)"]
    end
```

### Verifikasi Kode Decoupling:
1. **Thread Penarik Frame Kamera (`CamStream_{gate_id}`)**:
   - Dibuat di [`backend/app.py:1121`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L1121): `threading.Thread(target=self._worker_loop, daemon=True, name=f"CamStream_{self.gate_id}")`.
   - Mengambil frame secara terus menerus (`cap.read()`), memperbarui `self.latest_frame`, mencatat `self.latest_frame_time = time.time()`, dan memanggil `self.condition.notify_all()`. Thread ini **tidak pernah terblokir oleh inferensi AI**.
2. **Thread Worker Inferensi AI (`StreamWorker_{gate_id}`)**:
   - Dibuat di [`backend/app.py:6098`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6098): `threading.Thread(target=self._loop, daemon=True, name=f"StreamWorker_{self.gate_id}")`.
   - Menunggu sinyal frame baru melalui `csm.condition.wait_for(...)` ([`backend/app.py:6126-6129`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L6126)). Jika model AI sedang sibuk memproses frame sebelumnya, thread kamera tetap berjalan menarik frame terbaru, dan worker hanya akan mengambil *latest frame* terbaru saat siap (menghindari antrean frame basi / *zero latency drift*).
3. **Thread Cold Scan (`cold_scan_executor`)**:
   - `ThreadPoolExecutor` di [`backend/app.py:7629`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L7629) yang hanya dipanggil jika background stream tidak aktif, dibatasi batas waktu keras `ANPR_GET_PLATE_DEADLINE_SEC` (1.5 detik).

---

## 3. Siklus Hidup Kendaraan & State Machine

Sistem pelacakan kendaraan ([`backend/app.py:3820-4200`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L3820)) mengelola siklus hidup setiap mobil/motor yang melintasi gerbang:

```mermaid
stateDiagram-v2
    [*] --> NEW: Kendaraan Terdeteksi Pertama Kali di Frame
    
    NEW --> ACTIVE: Masuk Area ROI Dispenser (inside_roi=True)
    NEW --> DISCARDED: Tidak Pernah Masuk ROI / Derau Sensor
    
    ACTIVE --> ANALYZING: OCR Berjalan (Skor < 0.70 / Crop Buram)
    ANALYZING --> CONFIRMED: Plat Terbaca Sah (Single Match conf >= 0.85 ATAU Voting Multi-Frame)
    
    CONFIRMED --> HISTORY_SAVED: Masuk Riwayat Transaksi & Siap Disajikan ke POS
    
    ACTIVE --> EXITING: Bounding Box Bergerak Keluar ROI (frames_missing > 0)
    CONFIRMED --> EXITING: Kendaraan Bergerak Maju Melewati Palang
    
    EXITING --> DEPARTED: Berada di Luar ROI > 2 Frame / Hilang > 1.5 detik
    DEPARTED --> [*]: Track Dihapus dari Memori Aktif (Zero Stale Leakage - Kontrak C4)
```

---

## 4. Diagram Alur Eksekusi Permintaan `/get_plate` (Mermaid Sequence)

Berikut adalah diagram alur lengkap saat aplikasi POS Parkour memanggil endpoint `/get_plate`:

```mermaid
sequenceDiagram
    autonumber
    actor POS as Parkour POS (Dispenser)
    participant EP as Endpoint /get_plate
    participant FG as Freshness Guard (C4/C5)
    participant RAM as Memory Cache (RAM)
    participant PW as Pending Wait Loop
    participant CS as Cold Scan Executor

    POS->>EP: GET /gate/IN/get_plate
    Note over EP: Catat t_req_start = time.time()
    
    EP->>FG: Periksa Umur Frame Kamera (latest_frame_time)
    alt Frame Kamera Basi (> 600ms) & Tidak Ada Mobil Aktif
        FG-->>POS: Balas stream_empty_fast (< 15ms) [Kontrak C5]
    else Frame Kamera Segar
        EP->>RAM: Cari Live Track Aktif (_find_live_track)
        alt Mobil Aktif & Plat Sudah CONFIRMED
            RAM-->>POS: Balas JSON Plat (< 50ms) [Jalur fast_live]
        else Mobil Aktif Baru Masuk (< 0.5s) & OCR Belum Selesai
            EP->>PW: Masuk Loop Pending Wait (Maks 0.85s)
            loop Polling Tiap 25ms
                PW->>RAM: Cek apakah OCR selesai terkonfirmasi?
            end
            alt OCR Selesai Sebelum Deadline (850ms)
                PW-->>POS: Balas JSON Plat (< 900ms) [Jalur pending_wait]
            else Waktu Tunggu 850ms Habis
                PW-->>POS: Balas stream_empty_fast (Plat Kosong Aman) [Kontrak C2/C8]
            end
        else Tidak Ada Mobil di ROI
            EP-->>POS: Balas stream_empty_fast (< 20ms) [Kontrak C1]
        end
    end
```

---

## 5. Hierarki & Eksekusi Mesin OCR Produksi

Sistem mengadopsi hierarki mesin OCR berlapis (*ensemble hierarchy*) di [`backend/app.py:2700-2950`](file:///c:/Users/Lenovo/Documents/PROJECT%20ANPR2/backend/app.py#L2700):

| Prioritas | Mesin OCR | Lingkungan Target | Durasi Rata-rata | Karakteristik Operasional |
| :--- | :--- | :--- | :--- | :--- |
| **Pass 0** | **PaddleOCR Native (PP-OCRv4)** | Laptop / Intel x86-64 | $\sim 500 - 800$ ms | Akurasi tertinggi pada font plat standar Indonesia. Dinonaktifkan di ARM untuk stabilitas. |
| **Pass 1** | **YOLO Character Model** | Raspberry Pi 4 / ARM64 & Fast Stream | $\sim 50 - 150$ ms | Deteksi huruf & angka berbasis bounding box. Jika conf $\ge 0.85$, memicu *early exit* (`ANPR_CHAR_SKIP_RAPID`). |
| **Pass 2** | **RapidOCR (ONNX Runtime C++)** | Fallback Akurasi Tinggi | $\sim 150 - 500$ ms | Dieksekusi jika Pass 1 tidak memenuhi ambang batas kualitas atau struktur plat tidak valid. |
| **Pass 3** | **Enhancement (CLAHE / Rectify)** | Plat Miring / Kondisi Buram | $\sim 80 - 200$ ms | Meratakan sudut kemiringan plat miring atau meningkatkan kontras adaptif lokal sebelum inferensi ulang. |

---

## 6. Keterbatasan dan Hal yang Belum Terverifikasi

Secara jujur dan berbasis bukti kode empiris, terdapat beberapa batasan operasional dan aspek yang belum dapat diverifikasi secara penuh di lingkungan produksi lapangan:

1. **Keterbatasan Hardware Target (Mini PC Intel N100 / RK3588 ARMv8)**:
   - Seluruh pengujian empiris saat ini dilakukan pada lingkungan laboratorium menggunakan **Laptop Windows 11 x86-64 (Intel Core Ultra 7 155H, 16 physical cores, 22 logical threads, 16 GB RAM)** dengan pembatasan afinitas proses ke core `[0, 1, 2, 3]`.
   - Perilaku termal, kestabilan FPS jangka panjang, dan potensi penurunan frekuensi jam CPU (*thermal throttling*) pada sasis tertutup tanpa kipas (*fanless*) Mini PC N100 di gardu parkir lapangan belum diuji secara fisik.

2. **Integrasi Langsung dengan Software Parkour POS Produksi**:
   - Pengujian kepatuhan kontrak C1 s.d. C8 saat ini dilakukan menggunakan skrip uji kontrak internal dan emulator perangkat POS K-129 (`Parkour Uji ALPR/`).
   - Integrasi langsung dengan binary aplikasi Parkour POS versi rilis lapangan belum diverifikasi di gardu nyata (apakah aplikasi POS gerbang memiliki *timeout handler* yang berbeda atau *crash* jika menerima header `X-ANPR-Missing: 1`).

3. **Karakteristik Aliran Video CCTV Lapangan (RTSP Real-World)**:
   - Pengujian saat ini menggunakan pemutaran berkas video lokal MP4 (`test/videos/test_car.mp4` dan `test/videos/test_car_out.mp4`).
   - Fluktuasi jaringan IP kamera nyata (seperti *packet loss*, penurunan *bitrate*, *frame stuttering*, re-koneksi TCP/UDP RTSP saat kamera CCTV mati suri atau terputus daya) belum diverifikasi pada kabel switch PoE gardu sebenarnya.

4. **Keragaman Kendaraan dan Format Plat Nomor Lapangan**:
   - Repositori proyek saat ini **hanya memiliki 2 klip video fisik** yang mencakup **1 unit mobil yang sama** (Fortuner Putih Plat `B 902 JRN`).
   - Pengujian dengan variasi plat nomor di luar plat B (seperti plat D, L, AB, AD), plat nomor motor (roda 2 dua baris), kondisi plat kotor, miring ekstrim, atau pencahayaan malam hari dengan sorotan lampu sorot (*glare*) belum diverifikasi secara luas ($n \ge 30$ pada $\ge 3$ rekaman klip berbeda). Status verifikasi untuk aspek ini tetap dinyatakan **SEBAGIAN** hingga tim lapangan (Elmi) menyelesaikan perekaman 3 klip video gerbang tambahan.

---

## 7. Arsitektur Single Binary Multi-Configuration (1 Binary Multi-Config)

Menjawab kebutuhan operasional multi-terminal tanpa menduplikasi folder instalasi (seperti membuat folder `ANPR_1`, `ANPR_2`, dst. yang redundan), backend ANPR mendukung eksekusi single binary dengan multi-konfigurasi YAML:

```mermaid
flowchart TD
    BIN["Single Binary Engine\n(python backend/app.py / anpr_engine.exe)"]
    
    BIN -->|--config config/terminal_1.yaml| PROC1["Instance Terminal 1\n(Port :8081)\nServing IP Cam 1: 10.20.30.11:80"]
    BIN -->|--config config/terminal_2.yaml| PROC2["Instance Terminal 2\n(Port :8082)\nServing IP Cam 2: 10.20.30.9:80"]
    
    PK["Parkour POS (10.20.30.10)"]
    PK -->|HTTP Request ke :8081| PROC1
    PK -->|HTTP Request ke :8082| PROC2
```

### Logika Alih Fungsi Capture (Offloading):
- **Bila ANPR Non-Aktif**: Parkour Engine langsung mengakses kamera gerbang via HTTP port 80 untuk capture foto histori parkir.
- **Bila ANPR Aktif**: Fungsi capture dan pengenalan plat nomor sepenuhnya dialihkan (*offloaded*) ke ANPR Engine. Parkour Engine mengontak ANPR Host pada port yang sesuai (`8081` atau `8082`), dan ANPR yang menangani komunikasi kamera, inferensi AI, dan penyediaan snapshot.

---

## 8. Siklus Hidup Citra & Mekanisme Housekeeping (`/delete_image`)

Endpoint `/delete_image` bertindak sebagai instrumen housekeeping agar disk storage pada PC/Mini PC tidak cepat penuh:
1. Parkour POS memanggil `/get_plate` atau `/capture_image`. ANPR menyimpan snapshot JPEG ke disk dan membalas metadata path gambar.
2. Parkour POS mengunduh citra menggunakan `/get_image?image_path=...` dan memindahkannya ke server Parkour.
3. Setelah berkas tersimpan aman di database Parkour, Parkour POS mengirim request `/delete_image` membawa nama berkas tersebut.
4. ANPR Engine segera menghapus berkas fisik snapshot dari disk storage dan membersihkan referensi cache RAM (TTL empty frame buffer).
5. Jika `/get_image` ditembak ulang untuk file yang telah dihapus, engine memastikan berkas tidak ada dan membalas placeholder `IMAGE NOT FOUND` (Header `X-ANPR-Missing: 1`) atau 404.
6. **Background Housekeeping Cleaner**: Background thread otomatis membersihkan file snapshot yang berusia $> 24$ jam atau bila kapasitas folder melebihi batas kuota (5 GB) sebagai jaring pengaman fail-safe.

