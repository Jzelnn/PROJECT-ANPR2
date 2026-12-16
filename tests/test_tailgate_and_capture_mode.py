"""
tests/test_tailgate_and_capture_mode.py
Verifikasi 3 perbaikan Istiqlal 16 Des 2026:
1. Reset kandidat antrean motor dempet (tailgating) agar tidak mengunci plat kendaraan sebelumnya.
2. Pemisahan foto polos pada GET /capture_image vs foto anotasi ANPR pada GET /get_plate.
3. Stempel tanggal & jam otomatis pada foto hasil /get_plate (result image).
"""
import os
import sys
import time
import tempfile
import unittest
import cv2
import numpy as np

os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
os.environ["ANPR_PENDING_WAIT_SEC"] = "0.2"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import backend.app as app


class TestTailgateAndCaptureMode(unittest.TestCase):

    def _make_track(self, tid=925):
        det = {
            "track_id": tid,
            "bbox": [220, 120, 420, 420],
            "inside_interest_area": True,
            "image_width": 1280,
            "image_height": 720,
            "vehicle_type": "motorcycle",
            "vehicle_confidence": 0.9,
            "ocr_method": "ensemble",
        }
        return app.VehicleTrack(tid, det)

    def test_clearly_different_plate_number_helper(self):
        self.assertTrue(app._is_clearly_different_plate_number("B2322BKC", "B4925BUG"))
        self.assertTrue(app._is_clearly_different_plate_number("E1695SG", "B1581BDB"))
        self.assertFalse(app._is_clearly_different_plate_number("B2322BKC", "B4322BHC"))
        self.assertFalse(app._is_clearly_different_plate_number("B1410TCO", "B1416TCO"))

    def test_tailgate_resets_served_candidate_even_with_lower_conf(self):
        trk = self._make_track(925)
        trk.add_ocr_result(1, "B2322BKC", 0.836, 95.0, ocr_method="hybrid_char_rapidocr")
        self.assertEqual(app.re.sub(r"[^A-Z0-9]", "", trk.best_candidate_display), "B2322BKC")

        # Simulasi sudah dikirim oleh GET /get_plate 3.5 detik lalu
        trk.last_served_time = time.time() - 3.5
        trk.last_served_plate = trk.best_candidate_display

        # Motor #2 dempet terbaca dengan conf lebih kecil (0.64 < 0.836) dan crop_q lebih kecil (70 < 95)
        res = trk.add_ocr_result(2, "B4925BUG", 0.64, 70.0, ocr_method="hybrid_char_rapidocr")
        self.assertIsNotNone(res)
        self.assertEqual(app.re.sub(r"[^A-Z0-9]", "", res["ocr_candidate"]), "B4925BUG")
        self.assertEqual(app.re.sub(r"[^A-Z0-9]", "", trk.best_candidate_display), "B4925BUG")

    def test_same_plate_typo_not_falsely_reset(self):
        trk = self._make_track(926)
        trk.add_ocr_result(1, "B2322BKC", 0.836, 95.0, ocr_method="hybrid_char_rapidocr")
        trk.last_served_time = time.time() - 4.0

        # Typo 1 digit (2322 -> 4322) pada kendaraan yang sama tetap ditolak karena conf lebih lemah
        res = trk.add_ocr_result(2, "B4322BHC", 0.61, 60.0, ocr_method="hybrid_char_rapidocr")
        self.assertIsNotNone(res)
        self.assertEqual(app.re.sub(r"[^A-Z0-9]", "", trk.best_candidate_display), "B2322BKC")

    def test_stale_unconfirmed_candidate_resets_after_4_5s(self):
        trk = self._make_track(928)
        trk.add_ocr_result(1, "B2322BKC", 0.836, 95.0, ocr_method="hybrid_char_rapidocr")
        # Anggap observasi lama basi 5.2 detik lalu tanpa /get_plate
        trk.candidate_best_obs["B2322BKC"]["time"] = time.time() - 5.2

        trk.add_ocr_result(2, "B4925BUG", 0.64, 70.0, ocr_method="hybrid_char_rapidocr")
        self.assertEqual(app.re.sub(r"[^A-Z0-9]", "", trk.best_candidate_display), "B4925BUG")

    def test_capture_image_plain_vs_get_plate_annotated_with_timestamp(self):
        frame = np.full((720, 1280, 3), 120, dtype=np.uint8)
        det = {
            "license_plate": "B1290DOW",
            "plate_confidence": 0.94,
            "vehicle_type": "car",
            "body_style": "hatchback",
            "bbox": [300, 150, 900, 650],
            "plate_bbox": [650, 520, 820, 590],
        }
        roi = {"x_min": 0.15, "y_min": 0.10, "x_max": 0.95, "y_max": 0.90}

        with tempfile.TemporaryDirectory() as tmpdir:
            raw_path = os.path.join(tmpdir, "cap_plain.jpg")
            res_path = os.path.join(tmpdir, "alpr_result.jpg")

            app._save_alpr_snapshot(raw_path, frame, det, roi, is_capture=True, gate_id="TERMINAL_1", now_epoch=1797410000.0)
            app._save_alpr_snapshot(res_path, frame, det, roi, is_capture=False, gate_id="TERMINAL_1", now_epoch=1797410000.0)

            img_cap = cv2.imread(raw_path)
            img_res = cv2.imread(res_path)
            self.assertIsNotNone(img_cap)
            self.assertIsNotNone(img_res)

            # Frame polos /capture_image tetap seragam abu-abu (max deviasi dari 120 kecil, tidak ada kotak hijau/kuning/pill hitam)
            self.assertLess(np.max(np.abs(img_cap.astype(np.int16) - 120)), 5)

            # Frame /get_plate memiliki anotasi kotak (piksel berwarna) DAN kotak hitam timestamp di pojok kanan atas
            self.assertGreater(np.max(np.abs(img_res.astype(np.int16) - 120)), 80)
            top_right_roi = img_res[12:30, 1080:1265]
            self.assertLess(np.min(top_right_roi), 25)

    def test_flask_routes_capture_vs_get_plate(self):
        """Pastikan route GET /capture_image mengirim foto polos dan GET /get_plate mengirim foto anotasi + timestamp."""
        app.app.config["TESTING"] = True
        client = app.app.test_client()

        ctx = app.get_gate_context("IN") or app.get_gate_context("TERMINAL_1")
        cm = ctx.confirmation_manager
        csm = ctx.camera_stream_manager
        orig_running = csm.running
        orig_frame = csm.latest_frame
        orig_ftime = csm.latest_frame_time
        orig_tracks = dict(cm.tracks)

        try:
            frame = np.full((480, 640, 3), 128, dtype=np.uint8)
            csm.running = True
            csm.latest_frame = frame
            csm.latest_frame_time = time.time()

            trk = self._make_track(777)
            trk.lifecycle_state = "ACTIVE"
            trk.best_candidate_display = "B 7777 TES"
            trk.best_candidate_conf = 0.92
            trk.status = "CONFIRMED"
            trk.last_plate_bbox = [240, 280, 340, 320]
            cm.tracks = {777: trk}

            r_cap = client.get("/capture_image?gate=IN").get_json()
            r_plt = client.get("/get_plate?gate=IN").get_json()
            cap_path = r_cap["data"]["capture"]["cap_file"]
            plt_path = r_plt["data"]["alpr"][0]["alpr_file"]

            img_cap = cv2.imread(cap_path)
            img_plt = cv2.imread(plt_path)
            self.assertIsNotNone(img_cap)
            self.assertIsNotNone(img_plt)
            self.assertLess(np.max(np.abs(img_cap.astype(np.int16) - 128)), 5)
            self.assertGreater(np.max(np.abs(img_plt.astype(np.int16) - 128)), 80)

            for p in (cap_path, plt_path):
                if os.path.exists(p):
                    os.remove(p)
        finally:
            csm.running = orig_running
            csm.latest_frame = orig_frame
            csm.latest_frame_time = orig_ftime
            cm.tracks = orig_tracks


if __name__ == "__main__":
    unittest.main(verbosity=2)
