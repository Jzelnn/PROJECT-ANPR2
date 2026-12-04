#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Daily Rolling Logger with 10-Day Retention Window
Sistem Pengelolaan Log Harian Otomatis ANPR Parkour

Fitur:
1. Menghasilkan berkas log baru setiap hari (anpr_YYYY-MM-DD.log).
2. Menangkap seluruh output terminal (print / stdout / stderr) dan logging framework.
3. Menerapkan Rolling Window Retensi 10 Hari:
   - Contoh: Rentang tanggal 1 - 10 tersimpan.
   - Saat tanggal 11 tiba, berkas tanggal 1 otomatis dihapus (rentang menjadi 2 - 11).
4. Thread-safe & Non-blocking dengan proteksi mutex.
5. Mendukung pembersihan otomatis berkala di latar belakang.
"""

import os
import sys
import re
import time
import datetime
import threading
from pathlib import Path


class DailyLogManager:
    """
    Manajer berkas log harian dengan mekanisme auto-rotation dan pembersihan
    berkas lama berdasarkan batas waktu retensi (default 10 hari).
    """

    def __init__(self, log_dir="output/logs", prefix="anpr", retention_days=10, console_echo=True, auto_clean=True):
        self.log_dir = Path(log_dir).resolve()
        self.prefix = prefix
        self.retention_days = int(retention_days)
        self.console_echo = console_echo

        self.lock = threading.RLock()
        self._current_date_str = None
        self._current_file = None
        self._rotation_thread = None
        self._running = False
        self._original_stdout = None
        self._original_stderr = None

        # Pastikan direktori log tersedia
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Inisialisasi berkas log hari ini
        self._ensure_log_file()

        # Jalankan pembersihan awal saat startup jika diaktifkan
        self.last_purged = []
        if auto_clean:
            self.last_purged = self.cleanup_old_logs()

    def _get_today_str(self):
        return datetime.date.today().strftime("%Y-%m-%d")

    def get_current_log_file(self):
        """Mengembalikan path lengkap berkas log aktif hari ini."""
        return str(self.log_dir / f"{self.prefix}_{self._get_today_str()}.log")

    def _ensure_log_file(self):
        """Memastikan berkas log aktif sesuai tanggal hari ini."""
        today_str = self._get_today_str()
        with self.lock:
            if self._current_date_str != today_str or self._current_file is None:
                if self._current_file:
                    try:
                        self._current_file.flush()
                        self._current_file.close()
                    except Exception:
                        pass

                self._current_date_str = today_str
                filename = f"{self.prefix}_{today_str}.log"
                file_path = self.log_dir / filename

                # Buka dengan mode append ('a'), encoding utf-8
                self._current_file = open(file_path, "a", encoding="utf-8", buffering=1, errors="replace")
                
                # Header berkas jika baru dibuat
                if file_path.stat().st_size == 0:
                    start_header = (
                        f"================================================================================\n"
                        f"ANPR LOG FILE - DATE: {today_str}\n"
                        f"Log Directory: {self.log_dir}\n"
                        f"Retention Policy: Rolling Window {self.retention_days} Days\n"
                        f"Started at: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                        f"================================================================================\n"
                    )
                    self._current_file.write(start_header)
                    self._current_file.flush()

    def write(self, data):
        """Menulis baris teks ke berkas log hari ini (Thread-safe)."""
        if not data:
            return

        with self.lock:
            # Cek rotasi tengah malam
            today_str = self._get_today_str()
            if today_str != self._current_date_str:
                self._ensure_log_file()
                self.cleanup_old_logs()

            if self._current_file:
                try:
                    self._current_file.write(data)
                except Exception:
                    pass

    def flush(self):
        """Memastikan seluruh buffer tertulis ke disk."""
        with self.lock:
            if self._current_file:
                try:
                    self._current_file.flush()
                except Exception:
                    pass

    def close(self):
        """Menutup berkas log dan menghentikan thread cleaner."""
        self._running = False
        with self.lock:
            if self._current_file:
                try:
                    self._current_file.flush()
                    self._current_file.close()
                except Exception:
                    pass
                self._current_file = None

    def cleanup_old_logs(self, retention_days=None):
        """
        Membersihkan berkas log yang lebih tua dari batas retensi (Rolling Window).
        Contoh retention_days = 10:
        Jika hari ini tanggal 11, berkas tanggal 1 dihapus (menyisakan tanggal 2 s/d 11).
        """
        if retention_days is None:
            retention_days = self.retention_days

        today = datetime.date.today()
        # Cutoff date: hari ini dikurangi N hari.
        # Berkas dengan tanggal <= cutoff_date akan dihapus.
        cutoff_date = today - datetime.timedelta(days=retention_days)

        purged_files = []
        with self.lock:
            if not self.log_dir.exists():
                return purged_files

            # Pola pencarian tanggal YYYY-MM-DD dalam nama berkas
            date_pattern = re.compile(r"(\d{4}-\d{2}-\d{2})")

            for entry in os.scandir(self.log_dir):
                if not entry.is_file():
                    continue

                fname = entry.name
                if not fname.endswith(".log"):
                    continue

                # 1. Cek berdasarkan tanggal pada nama berkas (metode paling akurat)
                match = date_pattern.search(fname)
                should_delete = False
                reason = ""

                if match:
                    try:
                        file_date = datetime.datetime.strptime(match.group(1), "%Y-%m-%d").date()
                        if file_date <= cutoff_date:
                            should_delete = True
                            reason = f"Tanggal log ({file_date}) sudah melewati retensi {retention_days} hari (cutoff: {cutoff_date})"
                    except Exception:
                        pass

                # 2. Fallback berdasarkan usia modifikasi berkas (mtime) jika nama file tidak berpola tanggal
                if not match:
                    try:
                        mtime = entry.stat().st_mtime
                        age_days = (time.time() - mtime) / 86400.0
                        if age_days > retention_days:
                            should_delete = True
                            reason = f"Usia file ({age_days:.1f} hari) melebihi batas {retention_days} hari"
                    except Exception:
                        pass

                if should_delete:
                    # Jangan hapus berkas log yang sedang aktif dibuka hari ini
                    if fname == f"{self.prefix}_{self._current_date_str}.log":
                        continue

                    try:
                        os.remove(entry.path)
                        purged_files.append((fname, reason))
                        msg = f"[LOG_HOUSEKEEPING] Auto-purged old log: {fname} -> {reason}\n"
                        if self._current_file:
                            self._current_file.write(msg)
                            self._current_file.flush()
                        if self.console_echo and self._original_stdout:
                            self._original_stdout.write(msg)
                            self._original_stdout.flush()
                    except Exception as e_del:
                        err_msg = f"[WARN] Gagal menghapus berkas log lama {fname}: {e_del}\n"
                        if self.console_echo and self._original_stdout:
                            self._original_stdout.write(err_msg)

        return purged_files

    def start_background_cleaner(self, check_interval_sec=3600):
        """Menjalankan thread latar belakang untuk rotasi harian dan pembersihan otomatis."""
        if self._running:
            return

        self._running = True

        def _cleaner_loop():
            while self._running:
                try:
                    time.sleep(check_interval_sec)
                    today_str = self._get_today_str()
                    if today_str != self._current_date_str:
                        self._ensure_log_file()
                    self.cleanup_old_logs()
                except Exception:
                    pass

        self._rotation_thread = threading.Thread(
            target=_cleaner_loop, daemon=True, name="DailyLogCleaner"
        )
        self._rotation_thread.start()

    def install_tee(self):
        """
        Mengarahkan sys.stdout dan sys.stderr ke TeeStream agar SEMUA print()
        dan log dari library pihak ketiga otomatis tertulis ke console DAN berkas log harian.
        """
        if self._original_stdout is not None:
            return  # Sudah terpasang

        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr

        sys.stdout = _TeeStream(self._original_stdout, self, is_err=False)
        sys.stderr = _TeeStream(self._original_stderr, self, is_err=True)

    def uninstall_tee(self):
        """Mengembalikan sys.stdout dan sys.stderr ke kondisi semula."""
        if self._original_stdout is not None:
            sys.stdout = self._original_stdout
            sys.stderr = self._original_stderr
            self._original_stdout = None
            self._original_stderr = None


class _TeeStream:
    """Stream wrapper yang menggandakan output ke stream asli dan ke DailyLogManager dengan stempel waktu otomatis."""

    _TS_RE = re.compile(r"^\s*\[(?:\d{4}-\d{2}-\d{2}\s+)?\d{2}:\d{2}:\d{2}\]")

    def __init__(self, original_stream, log_manager, is_err=False):
        self.original_stream = original_stream
        self.log_manager = log_manager
        self.is_err = is_err
        self._at_line_start = True

    def _add_timestamps(self, data):
        if not data:
            return data
        ts_prefix = f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
        out_parts = []
        for chunk in data.splitlines(True):
            if self._at_line_start:
                stripped = chunk.strip()
                if stripped and not self._TS_RE.match(chunk):
                    out_parts.append(ts_prefix + chunk)
                else:
                    out_parts.append(chunk)
            else:
                out_parts.append(chunk)
            self._at_line_start = chunk.endswith("\n") or chunk.endswith("\r")
        return "".join(out_parts)

    def write(self, data):
        stamped = self._add_timestamps(data)

        # 1. Tampilkan ke console asli
        if self.log_manager.console_echo and self.original_stream:
            try:
                self.original_stream.write(stamped)
                self.original_stream.flush()
            except Exception:
                pass

        # 2. Simpan ke berkas log harian
        try:
            self.log_manager.write(stamped)
        except Exception:
            pass

    def flush(self):
        if self.original_stream:
            try:
                self.original_stream.flush()
            except Exception:
                pass
        try:
            self.log_manager.flush()
        except Exception:
            pass

    def isatty(self):
        return getattr(self.original_stream, "isatty", lambda: False)()

    def fileno(self):
        return getattr(self.original_stream, "fileno", lambda: 1)()


# Global singleton instance
_GLOBAL_LOG_MANAGER = None
_INIT_LOCK = threading.Lock()


def setup_daily_logging(log_dir=None, prefix="anpr", retention_days=10, console_echo=True):
    """
    Fungsi inisialisasi utama sistem logging harian.
    Dapat dipanggil di awal startup aplikasi.
    """
    global _GLOBAL_LOG_MANAGER
    with _INIT_LOCK:
        if _GLOBAL_LOG_MANAGER is not None:
            return _GLOBAL_LOG_MANAGER

        if log_dir is None:
            # Default ke folder output/logs
            base_dir = Path(__file__).resolve().parent.parent
            log_dir = base_dir / "output" / "logs"

        _GLOBAL_LOG_MANAGER = DailyLogManager(
            log_dir=log_dir,
            prefix=prefix,
            retention_days=retention_days,
            console_echo=console_echo
        )
        _GLOBAL_LOG_MANAGER.install_tee()
        _GLOBAL_LOG_MANAGER.start_background_cleaner(check_interval_sec=1800)
        return _GLOBAL_LOG_MANAGER


def get_daily_log_manager():
    """Mengembalikan instance aktif DailyLogManager."""
    return _GLOBAL_LOG_MANAGER
