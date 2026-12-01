#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit Test untuk Daily Rolling Logger (10-Day Retention Window)
Menguji:
1. Pembuatan berkas log harian
2. Pengalihan output via TeeStream
3. Mekanisme pembersihan berkas log lama (contoh: 1-10 hari tetap, hari ke-11 menghapus hari ke-1)
"""

import os
import sys

# Atur YOLO_CONFIG_DIR ke scratch/appdata agar tidak bentrok dengan permission Windows
scratch_appdata = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scratch", "appdata"))
os.makedirs(scratch_appdata, exist_ok=True)
os.environ["YOLO_CONFIG_DIR"] = scratch_appdata

import shutil
import unittest
import datetime
from pathlib import Path

# Pastikan root direktori ada di sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.daily_logger import DailyLogManager, _TeeStream


class TestDailyLogger(unittest.TestCase):
    def setUp(self):
        self.test_log_dir = BASE_DIR / "output" / "test_logs"
        if self.test_log_dir.exists():
            shutil.rmtree(self.test_log_dir)
        self.test_log_dir.mkdir(parents=True, exist_ok=True)
        self.active_mgrs = []

    def tearDown(self):
        for m in self.active_mgrs:
            try:
                m.close()
            except Exception:
                pass
        if self.test_log_dir.exists():
            shutil.rmtree(self.test_log_dir)

    def test_daily_log_creation_and_write(self):
        """Memverifikasi berkas log harian berhasil dibuat dan menerima teks."""
        mgr = DailyLogManager(log_dir=self.test_log_dir, prefix="test_anpr", retention_days=10, console_echo=False)
        self.active_mgrs.append(mgr)
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        expected_file = self.test_log_dir / f"test_anpr_{today_str}.log"

        self.assertTrue(expected_file.exists(), f"Berkas log {expected_file} harus dibuat.")

        # Tulis pesan tes
        test_msg = "[PARKOUR_REQ] GET /get_plate | Remote: 127.0.0.1\n"
        mgr.write(test_msg)
        mgr.flush()

        with open(expected_file, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("ANPR LOG FILE - DATE:", content)
        self.assertIn(test_msg.strip(), content)

    def test_rolling_10_days_retention(self):
        """
        Memverifikasi retensi rolling 10 hari:
        Contoh kasus:
        Buat berkas tanggal 1 s/d 11.
        Hari ini adalah tanggal 11.
        Setelah cleanup, tanggal 1 harus dihapus, tanggal 2 s/d 11 harus tetap ada (total 10 hari).
        """
        today = datetime.date.today()
        created_files = []

        # Buat berkas simulasi dari H-10 s/d H-0 (total 11 hari berturut-turut)
        # H-0 = hari ini
        # H-1 s/d H-10
        for days_ago in range(10, -1, -1):
            file_date = today - datetime.timedelta(days=days_ago)
            d_str = file_date.strftime("%Y-%m-%d")
            fname = f"sim_anpr_{d_str}.log"
            fpath = self.test_log_dir / fname
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(f"Log data for {d_str}\n")
            created_files.append((d_str, fpath))

        # Total ada 11 berkas (misal H-10 = tanggal 1, H-0 = tanggal 11)
        self.assertEqual(len(created_files), 11)

        # Inisialisasi dengan auto_clean=False dulu agar kita bisa mengontrol eksekusi cleanup
        mgr = DailyLogManager(log_dir=self.test_log_dir, prefix="sim_anpr", retention_days=10, console_echo=False, auto_clean=False)
        self.active_mgrs.append(mgr)
        purged = mgr.cleanup_old_logs(retention_days=10)

        # Berkas tertua (H-10) harus masuk daftar yang dihapus
        purged_names = [p[0] for p in purged]
        oldest_date_str = (today - datetime.timedelta(days=10)).strftime("%Y-%m-%d")
        expected_purged_file = f"sim_anpr_{oldest_date_str}.log"

        self.assertIn(expected_purged_file, purged_names)
        self.assertFalse((self.test_log_dir / expected_purged_file).exists(), "Berkas tanggal 1 (H-10) harus terhapus!")

        # Periksa berkas yang tersisa (harus persis 10 hari terakhir: H-9 s/d H-0)
        remaining_files = [e.name for e in os.scandir(self.test_log_dir) if e.name.endswith(".log")]
        self.assertEqual(len(remaining_files), 10, "Harus tersisa tepat 10 berkas log!")

        for days_ago in range(9, -1, -1):
            valid_date_str = (today - datetime.timedelta(days=days_ago)).strftime("%Y-%m-%d")
            valid_fname = f"sim_anpr_{valid_date_str}.log"
            self.assertIn(valid_fname, remaining_files, f"Berkas {valid_fname} harus tetap ada!")


if __name__ == "__main__":
    unittest.main()
