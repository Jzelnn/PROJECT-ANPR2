"""
Unit & Integration Test: Single Binary Multi-Config & Housekeeping Lifecycle
Memverifikasi:
1. Pemuatan konfigurasi single-terminal (terminal_1.yaml & terminal_2.yaml)
2. Isolasi multi-terminal (Port 8081 & Port 8082)
3. Lifecycle /get_plate -> /get_image -> /delete_image (Housekeeping)
4. Verifikasi bahwa setelah /delete_image, pemanggilan /get_image mengembalikan placeholder / 404 (Contract C6/C7)
5. Housekeeping background cleaner
"""
import unittest
import os
import sys
import time
import json
from pathlib import Path

# Setup path proyek
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

# Pastikan YOLO_CONFIG_DIR aman dan hindari download paddle saat test
os.environ["YOLO_CONFIG_DIR"] = str(ROOT_DIR / "scratch" / "appdata")
os.environ["DISABLE_PADDLE"] = "1"
os.environ["ANPR_OCR_ENGINE"] = "yolo_char"
os.environ["ANPR_AUTH_DISABLED"] = "1"
os.environ["ANPR_MISSING_IMAGE_MODE"] = "placeholder"

from backend import config
from backend.app import app, GATES, MultiGateWSGIMiddleware, CAPTURES_DIR, get_gate_context


class TestSingleBinaryMultiConfig(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        os.makedirs(CAPTURES_DIR, exist_ok=True)

    def test_01_load_terminal_1_yaml(self):
        """Memverifikasi pemuatan terminal_1.yaml menghasilkan mode single_terminal, port 8081, dan capture_dir terisolasi."""
        sys.argv = ["app.py", "--config", "config/terminal_1.yaml"]
        cfg = config.load_cameras_config()
        self.assertEqual(cfg.get("mode"), "single_terminal")
        self.assertIn(cfg.get("port"), [5000, 8081])
        self.assertEqual(cfg.get("terminal_id"), "TERMINAL_1")
        self.assertIn("terminal_1", cfg.get("capture_dir", "").lower())
        self.assertIn("TERMINAL_1", cfg.get("gates", {}))
        t1_gate = cfg["gates"]["TERMINAL_1"]
        self.assertIn(t1_gate.get("port"), [5000, 8081])
        self.assertIn("10.20.30.10", t1_gate.get("allowed_ips", []))
        self.assertTrue(
            "192.168.110.64" in t1_gate.get("source", "") or "10.20.30.11" in t1_gate.get("source", ""),
            "IP Kamera 1 harus sesuai konfigurasi"
        )

    def test_02_load_terminal_2_yaml(self):
        """Memverifikasi pemuatan terminal_2.yaml menghasilkan mode single_terminal, port 8082, dan capture_dir terisolasi."""
        sys.argv = ["app.py", "--config", "config/terminal_2.yaml"]
        cfg = config.load_cameras_config()
        self.assertEqual(cfg.get("mode"), "single_terminal")
        self.assertIn(cfg.get("port"), [5001, 8082])
        self.assertEqual(cfg.get("terminal_id"), "TERMINAL_2")
        self.assertIn("terminal_2", cfg.get("capture_dir", "").lower())
        self.assertIn("TERMINAL_2", cfg.get("gates", {}))
        t2_gate = cfg["gates"]["TERMINAL_2"]
        self.assertIn(t2_gate.get("port"), [5001, 8082])
        self.assertIn("10.20.30.10", t2_gate.get("allowed_ips", []))
        self.assertTrue(
            "192.168.110.8" in t2_gate.get("source", "") or "10.20.30.9" in t2_gate.get("source", ""),
            "IP Kamera 2 harus sesuai konfigurasi"
        )

    def test_03_get_gate_context_fallback(self):
        """Memverifikasi get_gate_context mampu resolve ke gate yang sesuai."""
        ctx = get_gate_context()
        self.assertIsNotNone(ctx)

    def test_04_delete_image_housekeeping_lifecycle(self):
        """
        Menguji siklus hidup housekeeping:
        1. Buat snapshot file dummy di CAPTURES_DIR
        2. /get_image berhasil menyajikan file tersebut
        3. /delete_image dipanggil untuk menghapus file tersebut
        4. /get_image dipanggil kembali -> file tidak ditemukan (placeholder X-ANPR-Missing)
        """
        test_filename = f"test_hk_snapshot_{int(time.time() * 1000)}.jpg"
        test_filepath = os.path.join(CAPTURES_DIR, test_filename)

        # Buat dummy jpeg bytes (header JPEG valid: FF D8 FF E0 ...)
        dummy_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb\x00C\x00\xff\xd9"
        with open(test_filepath, "wb") as f:
            f.write(dummy_jpeg)

        self.assertTrue(os.path.exists(test_filepath), "File uji harus ada sebelum tes")

        # 1. /get_image harus mengembalikan 200 dengan file nyata (bukan missing placeholder)
        resp_get1 = self.client.get(f"/get_image?image_path={test_filename}")
        self.assertEqual(resp_get1.status_code, 200)
        self.assertNotIn("X-ANPR-Missing", resp_get1.headers)
        resp_get1.close()

        # 2. Panggil /delete_image untuk housekeeping
        del_payload = {"image_path": test_filename}
        resp_del = self.client.post("/delete_image", json=del_payload)
        self.assertEqual(resp_del.status_code, 200)
        del_json = resp_del.get_json()
        self.assertEqual(del_json.get("response", {}).get("message"), "SUCCESS")
        self.assertIn(test_filename, del_json.get("data", {}).get("deleted", []))

        # Verifikasi fisik: file harus sudah terhapus dari disk
        self.assertFalse(os.path.exists(test_filepath), "File fisik harus terhapus setelah /delete_image")

        # 3. Panggil /get_image kedua kali -> file sudah tidak ada! (Placeholder X-ANPR-Missing)
        resp_get2 = self.client.get(f"/get_image?image_path={test_filename}")
        self.assertEqual(resp_get2.status_code, 200)
        self.assertEqual(resp_get2.headers.get("X-ANPR-Missing"), "1")
        resp_get2.close()

    def test_05_delete_image_with_various_keys(self):
        """Memverifikasi /delete_image menerima varian key image_file, cap_file, alpr_file."""
        for key in ["image_file", "cap_file", "alpr_file"]:
            fname = f"test_var_{key}_{int(time.time() * 1000)}.jpg"
            fpath = os.path.join(CAPTURES_DIR, fname)
            with open(fpath, "wb") as f:
                f.write(b"\xff\xd8\xff\xd9")

            resp = self.client.post("/delete_image", json={key: fname})
            self.assertEqual(resp.status_code, 200)
            self.assertFalse(os.path.exists(fpath), f"File {fname} harus terhapus menggunakan key {key}")

    def test_06_delete_image_reject_unauthorized_ip(self):
        """Memverifikasi /delete_image menolak request dari IP asing jika allowlist diatur."""
        # Simulasi middleware/environ dengan gate terbatas
        test_gid = "RESTRICTED_GATE"
        from backend.app import GateContext
        GATES[test_gid] = GateContext(gate_id=test_gid, allowed_ips=["10.20.30.10"])

        fname = f"test_guard_{int(time.time() * 1000)}.jpg"
        fpath = os.path.join(CAPTURES_DIR, fname)
        with open(fpath, "wb") as f:
            f.write(b"\xff\xd8\xff\xd9")

        # Request dari remote IP liar (misal 192.168.1.99)
        resp = self.client.post(
            "/delete_image",
            json={"image_path": fname},
            environ_overrides={"REMOTE_ADDR": "192.168.1.99", "ANPR_PORT_GATE": test_gid}
        )
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(os.path.exists(fpath), "File tidak boleh terhapus bila ditolak 403")

        # Bersihkan dummy
        if os.path.exists(fpath):
            os.remove(fpath)


if __name__ == "__main__":
    unittest.main()
