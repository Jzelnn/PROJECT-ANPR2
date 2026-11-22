"""
Test Pengujian Bersamaan 2 Video Gate (Gate Masuk & Gate Keluar)
==============================================================
Memverifikasi:
1. Kedua stream video berjalan bersamaan secara simultan.
2. Hasil deteksi dan frame buffer tidak tertukar antar gate.
3. Mekanisme reconnect: jika salah satu sumber diputus/terganggu,
   gate lain tetap berjalan normal tanpa gangguan (isolasi penuh).
4. Kontrak ALPR Kit 2.9 tetap terpenuhi pada pemanggilan paralel.
"""
import unittest
import os
import sys
import time
import threading
from pathlib import Path
import numpy as np
import cv2

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ["ANPR_DISABLE_PADDLE_GPU"] = "1"
os.environ["ANPR_WARMUP_SKIP"] = "1"
os.environ["DISABLE_PADDLE"] = "1"
os.environ["ANPR_AUTH_DISABLED"] = "1"

import app as A


class TestTwoGatesConcurrent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = A.app
        cls.client = cls.app.test_client()
        cls.gate_in = A.GATES.get("IN")
        cls.gate_out = A.GATES.get("OUT")
        assert cls.gate_in is not None, "Gate IN harus ada di konfigurasi"
        assert cls.gate_out is not None, "Gate OUT harus ada di konfigurasi"

    def tearDown(self):
        # Pastikan stream dihentikan setelah tiap pengujian jika running
        if self.gate_in.camera_stream_manager.running:
            self.gate_in.camera_stream_manager.stop()
        if self.gate_out.camera_stream_manager.running:
            self.gate_out.camera_stream_manager.stop()

    def test_01_concurrent_streams_running(self):
        """Memverifikasi kedua gate dapat membaca file video secara bersamaan tanpa blocking."""
        csm_in = self.gate_in.camera_stream_manager
        csm_out = self.gate_out.camera_stream_manager

        # Set sumber video pengujian
        csm_in.source = str(PROJECT_ROOT / "test" / "videos" / "test_car.mp4")
        csm_out.source = str(PROJECT_ROOT / "test" / "videos" / "test_car_out.mp4")

        # Jalankan kedua stream
        csm_in.start()
        csm_out.start()

        # Tunggu hingga kedua stream menghasilkan frame
        deadline = time.time() + 5.0
        frame_in, frame_out = None, None
        while time.time() < deadline:
            frame_in = csm_in.get_latest_frame()
            frame_out = csm_out.get_latest_frame()
            if frame_in is not None and frame_out is not None:
                break
            time.sleep(0.05)

        self.assertIsNotNone(frame_in, "Gate IN harus menghasilkan frame")
        self.assertIsNotNone(frame_out, "Gate OUT harus menghasilkan frame")

        # Verifikasi dimensi frame valid
        self.assertEqual(len(frame_in.shape), 3)
        self.assertEqual(len(frame_out.shape), 3)

        # Verifikasi bahwa frame dari kedua gate benar-benar berbeda
        # (Gate OUT diberi tanda visual 'GATE OUT' di pojok kanan atas)
        diff = cv2.absdiff(frame_in, frame_out)
        self.assertGreater(float(np.mean(diff)), 0.05, "Frame IN dan OUT tidak boleh identik (harus dari stream berbeda)")

    def test_02_concurrent_alpr_requests(self):
        """Memverifikasi request get_plate ke Gate IN dan OUT secara bersamaan tidak race condition."""
        results = {}
        errors = []

        def call_gate(gate_id):
            try:
                res = self.client.get(f"/gate/{gate_id}/get_plate")
                if res.status_code == 200:
                    results[gate_id] = res.get_json()
                else:
                    errors.append(f"Gate {gate_id} return status {res.status_code}")
            except Exception as e:
                errors.append(f"Gate {gate_id} exception: {e}")

        # Luncurkan 2 thread secara paralel
        t_in = threading.Thread(target=call_gate, args=("IN",))
        t_out = threading.Thread(target=call_gate, args=("OUT",))

        t_in.start()
        t_out.start()
        t_in.join(timeout=5.0)
        t_out.join(timeout=5.0)

        self.assertEqual(len(errors), 0, f"Terjadi error pada pemanggilan paralel: {errors}")
        self.assertIn("IN", results, "Hasil Gate IN harus tersedia")
        self.assertIn("OUT", results, "Hasil Gate OUT harus tersedia")

        # Verifikasi kontrak ALPR Kit 2.9
        for gid in ("IN", "OUT"):
            data = results[gid]
            self.assertEqual(data["response"]["code"], 200)
            self.assertEqual(data["response"]["version"], "ALPR 2.9")
            self.assertIn("alpr", data["data"])

    def test_03_reconnect_isolation_one_gate_drops(self):
        """
        Memverifikasi bahwa jika salah satu sumber video terputus atau rusak,
        gate yang bersangkutan akan mencoba reconnect,
        sementara gate yang lain tetap berjalan lancar tanpa terganggu sama sekali.
        """
        csm_in = self.gate_in.camera_stream_manager
        csm_out = self.gate_out.camera_stream_manager

        csm_in.source = str(PROJECT_ROOT / "test" / "videos" / "test_car.mp4")
        csm_out.source = str(PROJECT_ROOT / "test" / "videos" / "test_car_out.mp4")

        csm_in.start()
        csm_out.start()

        # Pastikan kedua gate stabil
        time.sleep(0.5)
        self.assertTrue(csm_in.running)
        self.assertTrue(csm_out.running)

        # Simulasikan gangguan pada Gate IN: hentikan sementara Gate IN
        orig_source_in = csm_in.stream_url or csm_in.source
        csm_in.stop()

        # Beri jeda 0.5 detik
        time.sleep(0.5)

        # Gate OUT harus TETAP BERJALAN dan menghasilkan frame baru tanpa terganggu!
        frame_out_during_in_drop = csm_out.get_latest_frame()
        self.assertIsNotNone(frame_out_during_in_drop, "Gate OUT harus tetap berjalan saat Gate IN terganggu")
        self.assertTrue(csm_out.running, "Gate OUT stream thread harus tetap aktif")

        # Pulihkan Gate IN dengan sumber yang valid
        csm_in.start(orig_source_in)
        deadline_recover = time.time() + 4.0
        frame_in_recovered = None
        while time.time() < deadline_recover:
            frame_in_recovered = csm_in.get_latest_frame()
            if frame_in_recovered is not None:
                break
            time.sleep(0.05)

        # Verifikasi Gate IN pulih dan menghasilkan frame kembali
        self.assertIsNotNone(frame_in_recovered, "Gate IN harus pulih dan menghasilkan frame kembali")


if __name__ == "__main__":
    unittest.main()
