"""
Test Suite untuk Multi-Camera (Gate Masuk + Gate Keluar) ANPR Parking System.
Memverifikasi isolasi state, backward compatibility, endpoint per-gate, dan thread safety model bersama.
"""
import unittest
import os
import sys
from pathlib import Path
import json
import numpy as np
import cv2
import threading
import time

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ["ANPR_DISABLE_PADDLE_GPU"] = "1"
os.environ["ANPR_WARMUP_SKIP"] = "1"
os.environ["DISABLE_PADDLE"] = "1"
os.environ["ANPR_AUTH_DISABLED"] = "1"

import app as A


class TestMultiCamera(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = A.app
        cls.client = cls.app.test_client()

    def test_01_gates_configuration_loaded(self):
        """Pastikan gate IN dan OUT terkonfigurasi dan terisolasi."""
        self.assertIn("IN", A.GATES)
        self.assertIn("OUT", A.GATES)
        gate_in = A.GATES["IN"]
        gate_out = A.GATES["OUT"]

        # Verifikasi objek terpisah (tidak ada state yang di-share antar gate)
        self.assertIsNot(gate_in.camera_stream_manager, gate_out.camera_stream_manager)
        self.assertIsNot(gate_in.confirmation_manager, gate_out.confirmation_manager)
        self.assertIsNot(gate_in.stream_inference_worker, gate_out.stream_inference_worker)
        self.assertIsNot(gate_in.latest_records, gate_out.latest_records)
        self.assertIsNot(gate_in.last_alpr_response_image, gate_out.last_alpr_response_image)

    def test_02_api_gates_summary_endpoint(self):
        """Pastikan GET /api/gates mengembalikan kedua gate dengan status lengkap."""
        res = self.client.get("/api/gates")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("gates", data)
        self.assertIn("IN", data["gates"])
        self.assertIn("OUT", data["gates"])
        self.assertEqual(data["gates"]["IN"]["gate_id"], "IN")
        self.assertEqual(data["gates"]["OUT"]["gate_id"], "OUT")

    def test_03_per_gate_status_endpoint(self):
        """Pastikan GET /gate/<gate_id>/status mengembalikan status masing-masing gate."""
        res_in = self.client.get("/gate/IN/status")
        self.assertEqual(res_in.status_code, 200)
        data_in = res_in.get_json()
        self.assertEqual(data_in["gate_id"], "IN")
        self.assertIn("roi", data_in)

        res_out = self.client.get("/gate/OUT/status")
        self.assertEqual(res_out.status_code, 200)
        data_out = res_out.get_json()
        self.assertEqual(data_out["gate_id"], "OUT")
        self.assertIn("roi", data_out)

    def test_04_per_gate_get_plate_contract(self):
        """Pastikan GET /gate/IN/get_plate dan /gate/OUT/get_plate memenuhi kontrak ALPR 2.9."""
        for gid in ("IN", "OUT"):
            res = self.client.get(f"/gate/{gid}/get_plate")
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertIn("response", data)
            self.assertEqual(data["response"]["code"], 200)
            self.assertEqual(data["response"]["version"], "ALPR 2.9")
            self.assertIn("data", data)
            self.assertIn("alpr", data["data"])

    def test_05_state_isolation_between_gates(self):
        """Pastikan deteksi atau record di Gate IN TIDAK bocor atau mempengaruhi Gate OUT."""
        gate_in = A.GATES["IN"]
        gate_out = A.GATES["OUT"]

        # Buat track tiruan di Gate IN
        with gate_in.confirmation_manager.lock:
            tid_in, trk_in = gate_in.confirmation_manager.get_or_create_track(
                raw_tid=99901, bbox=[100, 100, 400, 400], is_stream=True
            )
            trk_in.best_candidate_display = "B1234IN"
            trk_in.status = "CONFIRMED"
            trk_in.lifecycle_state = "ACTIVE"
            trk_in.inside_interest_area = True

        # Pastikan track tersebut HANYA ada di Gate IN, bukan di Gate OUT
        with gate_out.confirmation_manager.lock:
            self.assertNotIn(99901, gate_out.confirmation_manager.tracks)

        # Simpan record untuk Gate IN
        det_in = {
            "track_id": 99901,
            "license_plate": "B 1234 IN",
            "plate_confidence": 0.95,
            "vehicle_type": "car",
            "body_style": "SUV",
            "status": "CONFIRMED",
            "is_newly_confirmed": True
        }
        rec_in = A.save_parking_record(det_in, gate_id="IN")
        self.assertIsNotNone(rec_in)

        # Record harus ada di riwayat Gate IN, tapi TIDAK ada di riwayat Gate OUT
        in_history_plates = [r.get("license_plate_compact") for r in gate_in.latest_records]
        out_history_plates = [r.get("license_plate_compact") for r in gate_out.latest_records]
        self.assertIn("B1234IN", in_history_plates)
        self.assertNotIn("B1234IN", out_history_plates)

    def test_06_concurrent_infer_thread_safety(self):
        """Pastikan pemanggilan inferensi simultan pada Gate IN dan OUT aman tanpa deadlock."""
        dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = {}
        errors = []

        def call_gate(gid):
            try:
                res = A.run_anpr(dummy_frame.copy(), is_stream=False, gate_id=gid)
                results[gid] = res
            except Exception as e:
                errors.append((gid, str(e)))

        t1 = threading.Thread(target=call_gate, args=("IN",))
        t2 = threading.Thread(target=call_gate, args=("OUT",))

        t1.start()
        t2.start()
        t1.join(timeout=10.0)
        t2.join(timeout=10.0)

        self.assertEqual(len(errors), 0, f"Error pada inferensi simultan: {errors}")
        self.assertIn("IN", results)
        self.assertIn("OUT", results)
        self.assertEqual(results["IN"]["gate_id"], "IN")
        self.assertEqual(results["OUT"]["gate_id"], "OUT")


if __name__ == "__main__":
    unittest.main()
