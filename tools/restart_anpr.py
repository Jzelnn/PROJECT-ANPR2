#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cross-Platform ANPR System Restarter (Linux/Pi & Windows)
Fungsi:
1. Memindai dan mematikan proses yang memegang port 5000, 5001, atau 5050.
2. Menjalankan ulang backend server ANPR secara bersih.
"""

import os
import sys
import time
import subprocess
import platform

PORTS_TO_CLEAR = [5000, 5001, 5050]

def kill_process_on_ports(ports):
    current_os = platform.system().lower()
    print(f"[1/3] Memeriksa proses pada port {ports} ({current_os})...")

    if current_os == "windows":
        for port in ports:
            try:
                cmd = f"netstat -ano | findstr :{port} | findstr LISTENING"
                output = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL)
                for line in output.strip().split("\n"):
                    parts = line.strip().split()
                    if len(parts) >= 5 and "LISTENING" in parts:
                        pid = parts[-1]
                        print(f"  -> Mematikan PID {pid} pada port {port}...")
                        subprocess.run(f"taskkill /F /PID {pid}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except subprocess.CalledProcessError:
                pass
    else:
        # Linux / Raspberry Pi
        for port in ports:
            try:
                subprocess.run(f"fuser -k {port}/tcp", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        try:
            subprocess.run("pkill -f 'python.*backend/app.py'", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    time.sleep(1)
    print("[2/3] Seluruh port jaringan telah bersih.")

def restart_backend():
    current_os = platform.system().lower()
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    os.chdir(base_dir)

    print("[3/3] Menjalankan kembali backend ANPR...")
    if current_os == "windows":
        bat_file = os.path.join(base_dir, "start_anpr.bat")
        if os.path.exists(bat_file):
            subprocess.Popen(["cmd.exe", "/c", bat_file], cwd=base_dir)
        else:
            subprocess.Popen([sys.executable, os.path.join(base_dir, "backend", "app.py")], cwd=base_dir)
    else:
        # Linux / Raspberry Pi
        sh_file = os.path.join(base_dir, "start_backend.sh")
        if os.path.exists(sh_file):
            subprocess.Popen(["/bin/bash", sh_file], cwd=base_dir)
        else:
            subprocess.Popen([sys.executable, os.path.join(base_dir, "backend", "app.py")], cwd=base_dir)

    print("\n[SELESAI] Server ANPR sedang menyala kembali.")
    print("Endpoint Gate IN   : http://localhost:5000/get_plate")
    print("Endpoint Gate OUT  : http://localhost:5001/get_plate")
    print("Dashboard MultiView: http://localhost:5050")

if __name__ == "__main__":
    kill_process_on_ports(PORTS_TO_CLEAR)
    restart_backend()
