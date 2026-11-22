"""
tools/audit/audit_v2_state.py
Audit V2: State Per Gate & Isolation Verification.
Tests:
  a. Plat yang sama di IN lalu di OUT dalam < 30 dtk: apakah dianggap duplikat?
  b. Dua gate aktif bersamaan: gambar atau plat tertukar antar gate?
  c. Riwayat mencatat gate_id dengan benar; ekspor/tampilan tidak mencampur.
"""

import sys
import os
os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
import time
import unittest
import numpy as np

# Tambahkan backend ke path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

import backend.app as app

class TestAuditV2State(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        # Reset state untuk tes
        app.LAST_RECORDED_PLATES.clear()
        app.LAST_RECORDED_TRACK_IDS.clear()
        app.LATEST_RECORDS.clear()
        if "IN" in app.GATES:
            app.GATES["IN"].latest_records.clear()
            app.GATES["IN"].confirmation_manager.tracks.clear()
            app.GATES["IN"].last_alpr_response_image["path"] = ""
        if "OUT" in app.GATES:
            app.GATES["OUT"].latest_records.clear()
            app.GATES["OUT"].confirmation_manager.tracks.clear()
            app.GATES["OUT"].last_alpr_response_image["path"] = ""

    def test_v2_a_same_plate_in_then_out_within_30s(self):
        """Uji V2(a): Plat yang sama di IN lalu di OUT dalam < 30 detik."""
        # 1. Simpan record plat di Gate IN
        det_in = {
            "license_plate": "B 1234 XYZ",
            "plate_confidence": 0.95,
            "status": "CONFIRMED",
            "track_id": 101,
            "vehicle_type": "car",
            "body_style": "SUV"
        }
        rec_in = app._save_parking_record_internal(det_in, gate_id="IN")
        self.assertIsNotNone(rec_in)
        self.assertEqual(rec_in["gate_id"], "IN")
        self.assertEqual(rec_in["track_id"], 101)

        # 2. 2 detik kemudian, plat yang sama muncul di Gate OUT
        time.sleep(0.05)  # simulasi jeda waktu
        det_out = {
            "license_plate": "B 1234 XYZ",
            "plate_confidence": 0.96,
            "status": "CONFIRMED",
            "track_id": 202,
            "vehicle_type": "car",
            "body_style": "Sedan"
        }
        rec_out = app._save_parking_record_internal(det_out, gate_id="OUT")

        # Periksa apakah rec_out adalah record baru untuk OUT atau duplikat dari IN
        is_duplicate = (rec_out is rec_in or (rec_out and rec_out.get("gate_id") == "IN"))
        print("\n--- HASIL V2(a) ---")
        print(f"Record IN gate_id: {rec_in.get('gate_id')}, track_id: {rec_in.get('track_id')}")
        print(f"Record OUT gate_id: {rec_out.get('gate_id') if rec_out else None}, track_id: {rec_out.get('track_id') if rec_out else None}")
        print(f"Apakah dianggap duplikat oleh cooldown 30 detik? {is_duplicate}")
        print("-------------------\n")

    def test_v2_b_simultaneous_gates_image_and_plate_isolation(self):
        """Uji V2(b): Dua gate aktif bersamaan, verifikasi isolasi gambar dan /get_image."""
        # Setup mock tracks di IN dan OUT
        cm_in = app.GATES["IN"].confirmation_manager
        cm_out = app.GATES["OUT"].confirmation_manager

        _, trk_in = cm_in.get_or_create_track(501, [100, 100, 300, 300])
        trk_in.best_candidate_display = "B 5555 IN"
        trk_in.best_candidate_conf = 0.92
        trk_in.lifecycle_state = "ACTIVE"
        trk_in.last_seen = time.time()

        _, trk_out = cm_out.get_or_create_track(601, [100, 100, 300, 300])
        trk_out.best_candidate_display = "D 6666 OUT"
        trk_out.best_candidate_conf = 0.94
        trk_out.lifecycle_state = "ACTIVE"
        trk_out.last_seen = time.time()

        # Panggil endpoint /gate/IN/get_plate
        res_in = self.client.get("/gate/IN/get_plate")
        self.assertEqual(res_in.status_code, 200)
        data_in = res_in.get_json()
        plate_in = data_in["data"]["alpr"][0]["alpr"]["plates"][0]["text"]
        img_in = data_in["data"]["alpr"][0]["alpr_file"]

        # Panggil endpoint /gate/OUT/get_plate
        res_out = self.client.get("/gate/OUT/get_plate")
        self.assertEqual(res_out.status_code, 200)
        data_out = res_out.get_json()
        plate_out = data_out["data"]["alpr"][0]["alpr"]["plates"][0]["text"]
        img_out = data_out["data"]["alpr"][0]["alpr_file"]

        # Periksa plat dan file respon per gate
        plates_isolated = (plate_in == "B5555IN" and plate_out == "D6666OUT")
        images_isolated = (img_in != img_out and "IN" in img_in and "OUT" in img_out)

        # Sekarang periksa legacy /get_image tanpa path (apa yang dikembalikan?)
        global_last_img = app.LAST_ALPR_RESPONSE_IMAGE.get("path")
        gate_in_last_img = app.GATES["IN"].last_alpr_response_image.get("path")
        gate_out_last_img = app.GATES["OUT"].last_alpr_response_image.get("path")

        print("\n--- HASIL V2(b) ---")
        print(f"Plat IN: {plate_in}, File IN: {os.path.basename(img_in)}")
        print(f"Plat OUT: {plate_out}, File OUT: {os.path.basename(img_out)}")
        print(f"Plat & File terisolasi di respon /get_plate? {plates_isolated and images_isolated}")
        print(f"Global LAST_ALPR_RESPONSE_IMAGE path: {os.path.basename(global_last_img)}")
        print(f"Gate IN last_alpr_response_image: {os.path.basename(gate_in_last_img)}")
        print(f"Gate OUT last_alpr_response_image: {os.path.basename(gate_out_last_img)}")
        print(f"Apakah legacy /get_image tertimpa oleh gate terakhir? {global_last_img == gate_out_last_img}")
        print("-------------------\n")

    def test_v2_c_history_gate_id_and_export(self):
        """Uji V2(c): Riwayat mencatat gate_id dengan benar; ekspor/tampilan mencampur atau tidak."""
        det_in = {
            "license_plate": "B 1111 IN",
            "plate_confidence": 0.90,
            "status": "CONFIRMED",
            "track_id": 701,
            "vehicle_type": "car"
        }
        app._save_parking_record_internal(det_in, gate_id="IN")

        time.sleep(0.01)
        det_out = {
            "license_plate": "D 2222 OUT",
            "plate_confidence": 0.91,
            "status": "CONFIRMED",
            "track_id": 801,
            "vehicle_type": "car"
        }
        app._save_parking_record_internal(det_out, gate_id="OUT")

        # Periksa endpoint /gate/IN/history
        res_h_in = self.client.get("/gate/IN/history")
        data_h_in = res_h_in.get_json()
        recs_in = data_h_in.get("records", [])

        # Periksa endpoint /gate/OUT/history
        res_h_out = self.client.get("/gate/OUT/history")
        data_h_out = res_h_out.get_json()
        recs_out = data_h_out.get("records", [])

        # Periksa endpoint /api/export
        res_exp = self.client.get("/api/export")
        csv_data = res_exp.data.decode("utf-8")
        csv_header = csv_data.strip().split("\n")[0]

        in_contains_out = any(r.get("gate_id") == "OUT" for r in recs_in)
        out_contains_in = any(r.get("gate_id") == "IN" for r in recs_out)
        export_has_gate_id = "gate_id" in csv_header.lower() or "gate" in csv_header.lower()

        print("\n--- HASIL V2(c) ---")
        print(f"/gate/IN/history records count: {len(recs_in)}")
        print(f"Apakah /gate/IN/history memuat record OUT? {in_contains_out}")
        print(f"/gate/OUT/history records count: {len(recs_out)}")
        print(f"Apakah /gate/OUT/history memuat record IN? {out_contains_in}")
        print(f"CSV Header: {csv_header}")
        print(f"Apakah CSV export menyertakan kolom gate_id? {export_has_gate_id}")
        print("-------------------\n")

if __name__ == "__main__":
    unittest.main()

