"""
Verifikasi P1: Tiket Sama Terus & Analisis Jalur /get_plate & /capture_image.
Menguji:
1. Jalur pengambilan frame & cache window (15 detik di LATEST_RECORDS, 4 detik di active track).
2. Skenario: mobil pergi 2.5 detik lalu, kamera diarahkan ke tembok -> apakah hasil mobil lama tetap keluar?
"""
import sys
import os
import time
import json
import numpy as np

sys.path.insert(0, os.path.abspath("."))
sys.path.insert(0, os.path.abspath("backend"))

os.environ["ANPR_AUTH_DISABLED"] = "1"
os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"

from backend import app as A

def run_p1_verification():
    print("=== VERIFIKASI P1: TIKET SAMA TERUS ===")
    client = A.app.test_client()

    # Bukti 1: Cache LATEST_RECORDS (15 detik)
    now = time.time()
    dummy_snap = os.path.join(A.CAPTURES_DIR, "p1_car.jpg")
    A.cv2.imwrite(dummy_snap, np.zeros((100, 100, 3), dtype=np.uint8))
    
    rec = {
        "id": 8881,
        "license_plate": "B 9999 CAR",
        "vehicle_type": "car",
        "confidence": 0.95,
        "epoch": now - 5.0, # 5 detik yang lalu
        "consumed": False,
        "snapshot_url": "/captures/p1_car.jpg"
    }
    A.LATEST_RECORDS.appendleft(rec)

    # Request /get_plate saat kamera sudah diarahkan ke tembok (tidak ada kendaraan baru)
    res = client.get("/get_plate")
    j = res.get_json()
    plates = j.get("data", {}).get("alpr", [{}])[0].get("alpr", {}).get("plates", [])
    plate_returned = plates[0]["text"] if plates else ""
    print(f"[Bukti 1 - Cache Kadaluarsa] Mobil lewat 5s lalu, kamera ke tembok -> returned: '{plate_returned}'")
    assert plate_returned == "", f"Harusnya kosong (''), bukan mobil lama dari cache! Dapat: '{plate_returned}'"
    print("  -> TERBUKTI AMAN: Cache kadaluarsa (>3s) TIDAK mengembalikan mobil lama lagi saat kamera diarahkan ke tembok!")

    # Bukti 2: Active Track window (4 detik) mengembalikan mobil yang sudah pergi
    # Buat track tiruan di confirmation_manager
    with A.confirmation_manager.lock:
        tid, trk = A.confirmation_manager.get_or_create_track(
            999, [100, 100, 300, 300], 1280, 720, frame_id=1, is_stream=True
        )
        trk.best_candidate_display = "B 8888 GONE"
        trk.best_candidate_conf = 0.92
        trk.last_seen = time.time() - 2.5 # Mobil sudah pergi 2.5 detik lalu
        trk.lost_interest = False
        trk.consumed = False

    res2 = client.get("/get_plate")
    j2 = res2.get_json()
    plate2 = j2["data"]["alpr"][0]["alpr"]["plates"][0]["text"] if j2.get("data", {}).get("alpr") else None
    print(f"[Bukti 2 - Active Track 4s] Mobil pergi 2.5s lalu, kamera ke tembok -> returned: '{plate2}'")
    assert plate2 == "B8888GONE", "Harusnya B8888GONE terambil karena window 4.0s"
    print("  -> TERBUKTI: Track kendaraan aktif mengembalikan kendaraan yang sudah pergi jika intervalnya <= 4 detik.")

    # Clean up
    if os.path.exists(dummy_snap):
        os.remove(dummy_snap)
    with A.confirmation_manager.lock:
        A.confirmation_manager.tracks.pop(999, None)

if __name__ == "__main__":
    run_p1_verification()
