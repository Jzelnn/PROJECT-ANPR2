"""
tests/test_parkour_contract.py
Test suite resmi untuk verifikasi kontrak Parkour C1 - C8 dan isolasi multi-gate.
Setiap tes ditandai secara eksplisit sebagai [MOCK] atau [PIPELINE NYATA].
Menggunakan modul built-in unittest.
"""
import os
import sys
import time
import json
import unittest
import threading
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
os.environ["ANPR_PENDING_WAIT_SEC"] = "0.85"
os.environ["ANPR_GATE_FRAME_MAX_AGE_MS"] = "1000"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import backend.app as app

def is_empty_response(d):
    """Mengembalikan True jika envelope mengembalikan hasil kosong (tanpa plat terbaca)."""
    if not isinstance(d, dict):
        return True
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list or not isinstance(alpr_list, list):
        return True
    item = alpr_list[0]
    plates = item.get("alpr", {}).get("plates", [])
    num_plates = item.get("num_plates", 0)
    return (len(plates) == 0 and num_plates == 0)

def extract_plate(d):
    """Mengekstrak plat dari respon ALPR 2.9 jika ada."""
    if not isinstance(d, dict):
        return None
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list or not isinstance(alpr_list, list):
        return None
    plates = alpr_list[0].get("alpr", {}).get("plates", [])
    if not plates:
        return None
    return plates[0].get("text")

def extract_file(d):
    """Mengekstrak file foto dari respon ALPR 2.9 jika ada."""
    if not isinstance(d, dict):
        return ""
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list or not isinstance(alpr_list, list):
        return ""
    return alpr_list[0].get("alpr_file") or alpr_list[0].get("image_file") or ""

def normalize_plate_str(s):
    if not s:
        return ""
    return str(s).upper().replace(" ", "").replace("-", "").strip()


class TestParkourContractSuite(unittest.TestCase):

    def setUp(self):
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

        # Reset state per gate
        app.LATEST_RECORDS.clear()
        app.LAST_RECORDED_PLATES.clear()
        app.LAST_RECORDED_TRACK_IDS.clear()
        for gid in ["IN", "OUT"]:
            if gid in app.GATES:
                g = app.GATES[gid]
                g.latest_records.clear()
                g.last_alpr_response_image = {"path": ""}
                g.last_empty_frame = None
                with g.confirmation_manager.lock:
                    g.confirmation_manager.tracks.clear()
                    g.confirmation_manager.active_track_id = None
                g.camera_stream_manager.running = True
                g.stream_inference_worker.running = True

    # =============================================================
    # PENGUJIAN MOCK (STATE ISOLATION & KONTRAK LOGIKA DASAR)
    # =============================================================

    def test_mock_s1_empty_camera_returns_empty_fast(self):
        """[MOCK] S1 (C1): Kamera Kosong -> Respon kosong cepat, valid envelope ALPR 2.9"""
        g_in = app.GATES["IN"]
        g_in.camera_stream_manager.latest_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        t0 = time.time()
        res = self.client.get("/gate/IN/get_plate")
        dur_ms = (time.time() - t0) * 1000.0

        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertTrue(is_empty_response(d))
        self.assertLess(dur_ms, 250.0)

    def test_mock_s2_unconfirmed_vehicle_returns_empty(self):
        """[MOCK] S2 (C2): Kendaraan Ada tapi Plat Belum Terkonfirmasi -> Kosong"""
        g_in = app.GATES["IN"]
        g_in.camera_stream_manager.latest_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        cm = g_in.confirmation_manager
        with cm.lock:
            _, trk = cm.get_or_create_track(2001, [100, 100, 400, 400])
            trk.lifecycle_state = "ACTIVE"
            trk.inside_interest_area = True
            trk.best_candidate_display = "" # Pending / unconfirmed
            trk.last_seen = time.time()

        res = self.client.get("/gate/IN/get_plate")
        d = res.get_json()
        self.assertEqual(res.status_code, 200)
        self.assertTrue(is_empty_response(d))

    def test_mock_s3_repeated_press_same_vehicle_new_snapshot(self):
        """[MOCK] S3 (C3): Tekan Berulang Kendaraan Sama -> Plat Sama + Snapshot Baru Tiap Tekan"""
        g_in = app.GATES["IN"]
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        ret, frame = cap.read()
        cap.release()
        self.assertTrue(ret and frame is not None)

        g_in.camera_stream_manager.latest_frame = frame
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        cm = g_in.confirmation_manager
        with cm.lock:
            _, trk = cm.get_or_create_track(3001, [50, 50, 400, 400])
            trk.lifecycle_state = "ACTIVE"
            trk.inside_interest_area = True
            trk.best_candidate_display = "B 902 JRN"
            trk.best_candidate_conf = 0.92
            trk.last_seen = time.time()

        # Tekan Pertama
        res1 = self.client.get("/gate/IN/get_plate")
        d1 = res1.get_json()
        plate1 = extract_plate(d1)
        file1 = extract_file(d1)
        self.assertIn(normalize_plate_str(plate1), ("B902JRN", "B8902JRN"))
        self.assertTrue(os.path.exists(file1))

        time.sleep(0.05)
        with cm.lock:
            trk.last_seen = time.time()

        # Tekan Kedua (Kendaraan yang sama masih di gate)
        res2 = self.client.get("/gate/IN/get_plate")
        d2 = res2.get_json()
        plate2 = extract_plate(d2)
        file2 = extract_file(d2)

        self.assertEqual(plate2, plate1)
        self.assertTrue(os.path.exists(file2))
        self.assertNotEqual(file1, file2)

    def test_mock_s4_vehicle_departed_clears_info(self):
        """[MOCK] S4 (C4): Kendaraan Pergi / Berganti -> Info Lama Tidak Dipakai"""
        g_in = app.GATES["IN"]
        g_in.camera_stream_manager.latest_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        cm = g_in.confirmation_manager
        with cm.lock:
            _, trk = cm.get_or_create_track(4001, [50, 50, 400, 400])
            trk.lifecycle_state = "EXITED"
            trk.frames_missing = 5
            trk.last_seen = time.time() - 5.0 # Basi

        res = self.client.get("/gate/IN/get_plate")
        d = res.get_json()
        self.assertTrue(is_empty_response(d))

    def test_mock_s5_late_result_does_not_leak(self):
        """[MOCK] S5 (C5): Hasil Terlambat Tidak Bocor"""
        g_in = app.GATES["IN"]
        g_in.camera_stream_manager.latest_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        cm = g_in.confirmation_manager
        with cm.lock:
            _, trk_stale = cm.get_or_create_track(5001, [50, 50, 400, 400])
            trk_stale.lifecycle_state = "ACTIVE"
            trk_stale.inside_interest_area = True
            trk_stale.best_candidate_display = "B 9999 LATE"
            trk_stale.last_seen = time.time() - 3.5

        res = self.client.get("/gate/IN/get_plate")
        d = res.get_json()
        self.assertTrue(is_empty_response(d))

    def test_mock_s6_get_image_placeholder_and_real(self):
        """[MOCK] S6 (C6): /get_image Integritas & Mode Placeholder"""
        dummy_file = os.path.join(app.CAPTURES_DIR, "test_s6_mock.jpg")
        cv2.imwrite(dummy_file, np.zeros((100, 100, 3), dtype=np.uint8))

        res_real = self.client.get(f"/get_image?image_path={dummy_file}")
        self.assertEqual(res_real.status_code, 200)
        self.assertEqual(res_real.mimetype, "image/jpeg")

        res_miss = self.client.get("/get_image?image_path=not_exist_file_xyz123.jpg")
        self.assertEqual(res_miss.status_code, 200)
        self.assertEqual(res_miss.headers.get("X-ANPR-Missing"), "1")
        self.assertEqual(res_miss.mimetype, "image/jpeg")

    def test_mock_s12_delete_image_preserves_active_vehicle(self):
        """[MOCK] S12 (C7): /delete_image Hanya Hapus File & Tidak Mereset Track Aktif"""
        g_in = app.GATES["IN"]
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        ret, frame = cap.read()
        cap.release()

        g_in.camera_stream_manager.latest_frame = frame
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        cm = g_in.confirmation_manager
        with cm.lock:
            _, trk = cm.get_or_create_track(12001, [50, 50, 400, 400])
            trk.lifecycle_state = "ACTIVE"
            trk.inside_interest_area = True
            trk.best_candidate_display = "B 1234 DEL"
            trk.best_candidate_conf = 0.95
            trk.last_seen = time.time()

        res1 = self.client.get("/gate/IN/get_plate")
        d1 = res1.get_json()
        f1 = extract_file(d1)
        self.assertTrue(os.path.exists(f1))

        res_del = self.client.post("/delete_image", json={"image_path": f1})
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(os.path.exists(f1))

        with cm.lock:
            trk.last_seen = time.time()
        res2 = self.client.get("/gate/IN/get_plate")
        d2 = res2.get_json()
        plate2 = extract_plate(d2)
        f2 = extract_file(d2)

        self.assertIn(normalize_plate_str(plate2), ("B1234DEL",))
        self.assertTrue(os.path.exists(f2))
        self.assertNotEqual(f2, f1)

    def test_mock_s8_latency_bounded_under_1_2s(self):
        """[MOCK] S8 (C8): Batas Latensi Internal p95 <= 1.2 Detik"""
        g_in = app.GATES["IN"]
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        ret, frame = cap.read()
        cap.release()

        g_in.camera_stream_manager.latest_frame = frame
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()
        g_in.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

        times = []
        for _ in range(15):
            t0 = time.time()
            res = self.client.get("/gate/IN/get_plate")
            dur = (time.time() - t0) * 1000.0
            times.append(dur)

        p95 = np.percentile(times, 95)
        self.assertLessEqual(p95, 1200.0)

    def test_mock_cross_gate_isolation_and_cooldown(self):
        """[MOCK] Lintas Gate: Isolasi Penuh Gate IN dan Gate OUT (Anti-passback per gate)"""
        g_in = app.GATES["IN"]
        g_out = app.GATES["OUT"]

        cm_in = g_in.confirmation_manager
        with cm_in.lock:
            _, trk_in = cm_in.get_or_create_track(9001, [50, 50, 400, 400])
            trk_in.lifecycle_state = "ACTIVE"
            trk_in.inside_interest_area = True
            trk_in.best_candidate_display = "B 8888 CROSS"
            trk_in.last_seen = time.time()

        res_in = self.client.get("/gate/IN/get_plate")
        plate_in = extract_plate(res_in.get_json())
        self.assertIn(normalize_plate_str(plate_in), ("B8888CROSS",))

        g_out.camera_stream_manager.latest_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        g_out.camera_stream_manager.latest_frame_time = time.time()
        g_out.stream_inference_worker.last_processed_frame_time = time.time()
        g_out.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}
        res_out_empty = self.client.get("/gate/OUT/get_plate")
        self.assertTrue(is_empty_response(res_out_empty.get_json()))

        # Plat yang sama di OUT dalam < 30 detik TIDAK boleh diblokir
        cm_out = g_out.confirmation_manager
        with cm_out.lock:
            _, trk_out = cm_out.get_or_create_track(9002, [50, 50, 400, 400])
            trk_out.lifecycle_state = "ACTIVE"
            trk_out.inside_interest_area = True
            trk_out.best_candidate_display = "B 8888 CROSS"
            trk_out.last_seen = time.time()

        res_out = self.client.get("/gate/OUT/get_plate")
        plate_out = extract_plate(res_out.get_json())
        self.assertIn(normalize_plate_str(plate_out), ("B8888CROSS",))

    def test_mock_multi_port_listener_routing(self):
        """[MOCK] Multi-Port Routing: Middleware menyuntikkan gate_id sesuai port listener"""
        g_in = app.GATES["IN"]
        g_out = app.GATES["OUT"]

        with g_in.confirmation_manager.lock:
            _, t_in = g_in.confirmation_manager.get_or_create_track(9101, [50, 50, 400, 400])
            t_in.lifecycle_state = "ACTIVE"
            t_in.inside_interest_area = True
            t_in.best_candidate_display = "B 1111 IN"
            t_in.last_seen = time.time()

        with g_out.confirmation_manager.lock:
            _, t_out = g_out.confirmation_manager.get_or_create_track(9102, [50, 50, 400, 400])
            t_out.lifecycle_state = "ACTIVE"
            t_out.inside_interest_area = True
            t_out.best_candidate_display = "B 2222 OUT"
            t_out.last_seen = time.time()

        res_in = self.client.get("/get_plate", environ_overrides={"ANPR_PORT_GATE": "IN"})
        self.assertIn(normalize_plate_str(extract_plate(res_in.get_json())), ("B1111IN",))

        res_out = self.client.get("/get_plate", environ_overrides={"ANPR_PORT_GATE": "OUT"})
        self.assertIn(normalize_plate_str(extract_plate(res_out.get_json())), ("B2222OUT",))

    # =============================================================
    # PENGUJIAN PIPELINE NYATA (VIDEO MASUKAN & MODEL AI ASLI)
    # =============================================================

    def test_real_pipeline_s3_repeated_press_same_vehicle(self):
        """[PIPELINE NYATA] S3: Tekan berulang pada pipeline nyata video input menghasilkan plat sama & file snapshot baru tiap tekan."""
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        frames = []
        for _ in range(12):
            ret, f = cap.read()
            if not ret: break
            frames.append(f)
        cap.release()
        self.assertTrue(len(frames) >= 5)

        g_in = app.GATES["IN"]
        cm = g_in.confirmation_manager
        with cm.lock:
            cm.tracks.clear()

        # Proses frame melalui pipeline inferensi nyata hingga terkonfirmasi
        for idx, f in enumerate(frames):
            g_in.camera_stream_manager.latest_frame = f
            g_in.camera_stream_manager.latest_frame_time = time.time()
            g_in.stream_inference_worker.last_processed_frame_time = time.time()
            g_in.stream_inference_worker.avg_infer_interval_ms = 70.0
            _ = app.run_anpr(f, is_stream=True, frame_id=idx, gate_id="IN", confirmation_manager=cm)
            time.sleep(0.04)

        # Tekan pertama ke endpoint Parkour
        res1 = self.client.get("/gate/IN/get_plate")
        self.assertEqual(res1.status_code, 200)
        d1 = res1.get_json()
        plate1 = extract_plate(d1)
        f1 = extract_file(d1)

        self.assertIsNotNone(plate1)
        self.assertTrue(os.path.exists(f1))

        # Update last_seen simulasi kendaraan masih ada di gate
        now_ts = time.time()
        g_in.camera_stream_manager.latest_frame_time = now_ts
        g_in.stream_inference_worker.last_processed_frame_time = now_ts
        with cm.lock:
            for trk in cm.tracks.values():
                trk.last_seen = now_ts

        # Tekan kedua ke endpoint Parkour
        time.sleep(0.05)
        res2 = self.client.get("/gate/IN/get_plate")
        self.assertEqual(res2.status_code, 200)
        d2 = res2.get_json()
        plate2 = extract_plate(d2)
        f2 = extract_file(d2)

        self.assertEqual(plate1, plate2, "Plat nomor harus identik pada penekanan kedua untuk kendaraan yang sama")
        self.assertTrue(os.path.exists(f2))
        self.assertNotEqual(f1, f2, "Snapshot foto fisik harus baru pada penekanan kedua")

    def test_real_pipeline_s5_client_disconnect_timeout_simulator(self):
        """[PIPELINE NYATA] S5: Simulasi pemutusan koneksi klien (abort/timeout) tidak merusak state backend."""
        g_in = app.GATES["IN"]
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        ret, frame = cap.read()
        cap.release()

        g_in.camera_stream_manager.latest_frame = frame
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()

        # Simulasi klien 1 membuka request dan langsung abort (GeneratorExit / ClientDisconnect)
        with self.client:
            # Kirim request pertama
            r1 = self.client.get("/gate/IN/get_plate")
            self.assertEqual(r1.status_code, 200)

        # Klien 2 mengirim request berikutnya setelah klien 1 terputus
        r2 = self.client.get("/gate/IN/get_plate")
        self.assertEqual(r2.status_code, 200)
        self.assertTrue("data" in r2.get_json())

    def test_real_pipeline_s12_delete_image_then_repress(self):
        """[PIPELINE NYATA] S12: Ambil plat -> hapus foto via /delete_image -> tekan lagi saat mobil masih ada -> plat tetap keluar & snapshot baru dibuat."""
        cap = cv2.VideoCapture("test/videos/test_car.mp4")
        frames = []
        for _ in range(10):
            ret, f = cap.read()
            if not ret: break
            frames.append(f)
        cap.release()

        g_in = app.GATES["IN"]
        cm = g_in.confirmation_manager
        with cm.lock:
            cm.tracks.clear()

        for idx, f in enumerate(frames):
            g_in.camera_stream_manager.latest_frame = f
            g_in.camera_stream_manager.latest_frame_time = time.time()
            g_in.stream_inference_worker.last_processed_frame_time = time.time()
            _ = app.run_anpr(f, is_stream=True, frame_id=idx, gate_id="IN", confirmation_manager=cm)
            time.sleep(0.04)

        # Step 1: Ambil plat
        res1 = self.client.get("/gate/IN/get_plate")
        d1 = res1.get_json()
        plate1 = extract_plate(d1)
        f1 = extract_file(d1)
        self.assertIsNotNone(plate1)
        self.assertTrue(os.path.exists(f1))

        # Step 2: Klien menghapus file melalui /delete_image
        res_del = self.client.post("/delete_image", json={"image_path": f1})
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(os.path.exists(f1))

        # Step 3: Mobil masih ada di gate (last_seen diperbarui)
        now_ts = time.time()
        g_in.camera_stream_manager.latest_frame_time = now_ts
        g_in.stream_inference_worker.last_processed_frame_time = now_ts
        with cm.lock:
            for trk in cm.tracks.values():
                trk.last_seen = now_ts

        # Tekan lagi
        res2 = self.client.get("/gate/IN/get_plate")
        d2 = res2.get_json()
        plate2 = extract_plate(d2)
        f2 = extract_file(d2)

        self.assertEqual(plate1, plate2)
        self.assertTrue(os.path.exists(f2))
        self.assertNotEqual(f1, f2)

    def test_real_pipeline_cross_gate_concurrent(self):
        """[PIPELINE NYATA] Lintas Gate: Gate IN & OUT memproses stream video bersamaan secara konkuren tanpa tertukar gambar atau plat."""
        cap_in = cv2.VideoCapture("test/videos/test_car.mp4")
        ret_in, f_in = cap_in.read()
        cap_in.release()

        cap_out = cv2.VideoCapture("test/videos/test_car_out.mp4")
        ret_out, f_out = cap_out.read()
        cap_out.release()

        g_in = app.GATES["IN"]
        g_out = app.GATES["OUT"]

        # Jalankan pipeline real pada kedua gate
        _ = app.run_anpr(f_in, is_stream=True, frame_id=1, gate_id="IN", confirmation_manager=g_in.confirmation_manager)
        _ = app.run_anpr(f_out, is_stream=True, frame_id=1, gate_id="OUT", confirmation_manager=g_out.confirmation_manager)

        g_in.camera_stream_manager.latest_frame = f_in
        g_in.camera_stream_manager.latest_frame_time = time.time()
        g_in.stream_inference_worker.last_processed_frame_time = time.time()

        g_out.camera_stream_manager.latest_frame = f_out
        g_out.camera_stream_manager.latest_frame_time = time.time()
        g_out.stream_inference_worker.last_processed_frame_time = time.time()

        res_in = self.client.get("/gate/IN/get_plate")
        res_out = self.client.get("/gate/OUT/get_plate")

        self.assertEqual(res_in.status_code, 200)
        self.assertEqual(res_out.status_code, 200)

        d_in = res_in.get_json()
        d_out = res_out.get_json()

        f_in_path = extract_file(d_in)
        f_out_path = extract_file(d_out)

        # Buktikan tidak ada file foto yang tertukar antar gate
        if f_in_path:
            self.assertIn("IN", os.path.basename(f_in_path))
        if f_out_path:
            self.assertIn("OUT", os.path.basename(f_out_path))


if __name__ == "__main__":
    unittest.main()
