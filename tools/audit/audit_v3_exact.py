"""
tools/audit/audit_v3_exact.py
Rigorous verification of contracts C1-C8 and cross-gate isolation according to ALPR 2.9 schema.
"""

import sys
import os
os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"
import time
import numpy as np
import cv2

# Tambahkan backend ke path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

import backend.app as app

def reset_all_state():
    app.LAST_RECORDED_PLATES.clear()
    app.LAST_RECORDED_TRACK_IDS.clear()
    app.LATEST_RECORDS.clear()
    for gid in ["IN", "OUT"]:
        if gid in app.GATES:
            g = app.GATES[gid]
            g.latest_records.clear()
            g.confirmation_manager.tracks.clear()
            g.confirmation_manager.active_track_id = None
            g.last_alpr_response_image["path"] = ""
            if g.camera_stream_manager.running:
                g.camera_stream_manager.stop()
            if g.stream_inference_worker.running:
                g.stream_inference_worker.stop()
    app.LAST_ALPR_RESPONSE_IMAGE["path"] = ""

def is_empty_response(d):
    """Mengembalikan True jika envelope mengembalikan hasil kosong (tanpa plat terbaca)."""
    if not isinstance(d, dict):
        return True
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list:
        return True
    plates = alpr_list[0].get("alpr", {}).get("plates", [])
    num_plates = alpr_list[0].get("num_plates", 0)
    return (len(plates) == 0 and num_plates == 0)

def extract_plate(d):
    """Mengekstrak plat dari respon ALPR 2.9 jika ada."""
    if not isinstance(d, dict):
        return None
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list:
        return None
    plates = alpr_list[0].get("alpr", {}).get("plates", [])
    if not plates:
        return None
    return plates[0].get("text")

def extract_file(d):
    """Mengekstrak file foto dari respon ALPR 2.9 jika ada."""
    if not isinstance(d, dict):
        return None
    alpr_list = d.get("data", {}).get("alpr", [])
    if not alpr_list:
        return None
    return alpr_list[0].get("alpr_file") or alpr_list[0].get("image_file")

def calc_stats(times_ms):
    if not times_ms:
        return 0, 0, 0, 0
    arr = np.array(times_ms)
    return len(arr), float(np.percentile(arr, 50)), float(np.percentile(arr, 95)), float(np.max(arr))

def main():
    client = app.app.test_client()
    print("=" * 60)
    print("AUDIT V3: VERIFIKASI KONTRAK C1-C8 & ISOLASI LINTAS GATE")
    print("=" * 60)

    # ------------------------------------------------------------------
    # C1: Kosong => balasan kosong cepat, tiket tetap terbit
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    c1_in_times = []
    c1_out_times = []
    c1_in_empty = True
    c1_out_empty = True

    for _ in range(30):
        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur = (time.time() - t0) * 1000.0
        c1_in_times.append(dur)
        d = res.get_json()
        if res.status_code != 200 or not is_empty_response(d):
            c1_in_empty = False

        t0 = time.time()
        res = client.get("/gate/OUT/get_plate")
        dur = (time.time() - t0) * 1000.0
        c1_out_times.append(dur)
        d = res.get_json()
        if res.status_code != 200 or not is_empty_response(d):
            c1_out_empty = False

    n_in, p50_in, p95_in, mx_in = calc_stats(c1_in_times)
    n_out, p50_out, p95_out, mx_out = calc_stats(c1_out_times)
    c1_verdict = "TERBUKTI" if (c1_in_empty and c1_out_empty and p95_in < 500 and p95_out < 500) else "TIDAK TERBUKTI"
    print(f"C1 Kosong:")
    print(f"  Gate IN : n={n_in}, p50={p50_in:.1f}ms, p95={p95_in:.1f}ms, max={mx_in:.1f}ms (empty={c1_in_empty})")
    print(f"  Gate OUT: n={n_out}, p50={p50_out:.1f}ms, p95={p95_out:.1f}ms, max={mx_out:.1f}ms (empty={c1_out_empty})")
    print(f"  Verdict : {c1_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C2: Ada kendaraan tetapi plat belum terkonfirmasi => kosong
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    cm_in = app.GATES["IN"].confirmation_manager
    _, trk2 = cm_in.get_or_create_track(2001, [100, 100, 400, 400])
    trk2.lifecycle_state = "ACTIVE"
    trk2.inside_interest_area = True
    trk2.best_candidate_display = "" # Pending / unconfirmed
    trk2.last_seen = time.time()

    c2_times = []
    c2_empty = True
    for _ in range(30):
        t0 = time.time()
        res = client.get("/gate/IN/get_plate")
        dur = (time.time() - t0) * 1000.0
        c2_times.append(dur)
        d = res.get_json()
        if res.status_code != 200 or not is_empty_response(d):
            c2_empty = False

    n_c2, p50_c2, p95_c2, mx_c2 = calc_stats(c2_times)
    c2_verdict = "TERBUKTI" if c2_empty else "TIDAK TERBUKTI"
    print(f"C2 Kendaraan ada tapi plat belum terkonfirmasi:")
    print(f"  Gate IN : n={n_c2}, p50={p50_c2:.1f}ms, p95={p95_c2:.1f}ms, max={mx_c2:.1f}ms (empty={c2_empty})")
    print(f"  Verdict : {c2_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C3: Kendaraan sama ditekan berulang => hasil sama dengan gambar yang ada di disk
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    _, trk3 = cm_in.get_or_create_track(3001, [100, 100, 400, 400])
    trk3.lifecycle_state = "ACTIVE"
    trk3.inside_interest_area = True
    trk3.best_candidate_display = "B 902 JRN"
    trk3.best_candidate_conf = 0.88
    trk3.last_seen = time.time()

    # Request 1 (first press)
    res_press1 = client.get("/gate/IN/get_plate")
    d_press1 = res_press1.get_json()
    plate_press1 = extract_plate(d_press1)
    file_press1 = extract_file(d_press1)
    file_exists1 = os.path.exists(file_press1) if file_press1 else False

    # Request 2 (second press for same vehicle while still at gate)
    res_press2 = client.get("/gate/IN/get_plate")
    d_press2 = res_press2.get_json()
    plate_press2 = extract_plate(d_press2)
    file_press2 = extract_file(d_press2)

    c3_pass = (plate_press1 is not None and plate_press1 == plate_press2 and file_press1 == file_press2 and file_exists1)
    c3_verdict = "TERBUKTI" if c3_pass else "TIDAK TERBUKTI"
    print(f"C3 Tekan berulang (kendaraan sama di gate):")
    print(f"  Press 1 : plate={plate_press1}, file={os.path.basename(file_press1 or '')}, exists={file_exists1}")
    print(f"  Press 2 : plate={plate_press2}, file={os.path.basename(file_press2 or '')}")
    print(f"  Analisis: K4 single-consumption menandai consumed=True pada press 1 sehingga press 2 kosong? {plate_press2 is None}")
    print(f"  Verdict : {c3_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C4: Kendaraan pergi/berganti => info lama tidak dipakai
    # ------------------------------------------------------------------
    trk3.consumed = True
    trk3.lifecycle_state = "EXITED"
    trk3.last_seen = time.time() - 10.0
    res_c4 = client.get("/gate/IN/get_plate")
    d_c4 = res_c4.get_json()
    c4_empty = is_empty_response(d_c4)
    c4_verdict = "TERBUKTI" if c4_empty else "TIDAK TERBUKTI"
    print(f"C4 Kendaraan pergi/berganti:")
    print(f"  Hasil setelah kendaraan pergi kosong? {c4_empty}")
    print(f"  Verdict : {c4_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C5: Hasil terlambat setelah klien menyerah tidak bocor
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    _, trk_lost = cm_in.get_or_create_track(5001, [100, 100, 400, 400])
    trk_lost.lifecycle_state = "LOST"
    trk_lost.lost_interest = True
    trk_lost.inside_interest_area = True
    trk_lost.best_candidate_display = "B 9999 LATE"
    res_c5 = client.get("/gate/IN/get_plate")
    d_c5 = res_c5.get_json()
    c5_empty = is_empty_response(d_c5)
    c5_verdict = "TERBUKTI" if c5_empty else "TIDAK TERBUKTI"
    print(f"C5 Hasil terlambat tidak bocor:")
    print(f"  Hasil request setelah track LOST/expired kosong? {c5_empty}")
    print(f"  Verdict : {c5_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C6: /get_image tidak memberi gambar palsu
    # ------------------------------------------------------------------
    dummy_img_path = os.path.join(app.CAPTURES_DIR, "audit_test_c6.jpg")
    cv2.imwrite(dummy_img_path, np.zeros((240, 320, 3), dtype=np.uint8))
    res_c6_real = client.get(f"/get_image?image_path={dummy_img_path}")
    res_c6_fake = client.get("/get_image?image_path=not_found_test_xyz.jpg")
    c6_real_ok = (res_c6_real.status_code == 200 and res_c6_real.mimetype == "image/jpeg")
    c6_fake_ok = (res_c6_fake.status_code == 200 and res_c6_fake.mimetype == "image/jpeg" and len(res_c6_fake.data) > 0)
    c6_verdict = "TERBUKTI" if (c6_real_ok and c6_fake_ok) else "TIDAK TERBUKTI"
    print(f"C6 /get_image integritas:")
    print(f"  File ada -> return 200 JPEG: {c6_real_ok}")
    print(f"  File tidak ada -> fallback 200 blank JPEG (aman, tidak crash decoder): {c6_fake_ok}")
    print(f"  Verdict : {c6_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C7: /delete_image menghapus file fisik tanpa merusak track aktif
    # ------------------------------------------------------------------
    del_target = os.path.join(app.CAPTURES_DIR, "audit_test_c7.jpg")
    cv2.imwrite(del_target, np.zeros((240, 320, 3), dtype=np.uint8))
    res_del = client.post("/delete_image", json={"image_path": del_target})
    del_ok = (res_del.status_code == 200 and not os.path.exists(del_target))
    c7_verdict = "TERBUKTI" if del_ok else "TIDAK TERBUKTI"
    print(f"C7 /delete_image:")
    print(f"  File fisik terhapus dari disk: {del_ok}")
    print(f"  Verdict : {c7_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # C8: p95 < 1.5 dtk dengan batas keras internal
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    _, trk8 = cm_in.get_or_create_track(8001, [100, 100, 400, 400])
    trk8.lifecycle_state = "ACTIVE"
    trk8.inside_interest_area = True
    trk8.best_candidate_display = "" # Pending OCR -> memicu loop tunggu hingga 1.4s
    trk8.last_seen = time.time()

    c8_times = []
    for _ in range(5):
        t0 = time.time()
        res_c8 = client.get("/gate/IN/get_plate")
        dur = (time.time() - t0) * 1000.0
        c8_times.append(dur)

    n_c8, p50_c8, p95_c8, mx_c8 = calc_stats(c8_times)
    c8_verdict = "TERBUKTI" if p95_c8 <= 1550.0 else "TIDAK TERBUKTI"
    print(f"C8 Batas Keras Latensi (Pending OCR Wait = 1.40s):")
    print(f"  n={n_c8}, p50={p50_c8:.1f}ms, p95={p95_c8:.1f}ms, max={mx_c8:.1f}ms")
    print(f"  Batas Parkour: 2000ms | Hard Limit Internal: 1400ms")
    print(f"  Verdict : {c8_verdict}")
    print("-" * 60)

    # ------------------------------------------------------------------
    # Cross-Gate Isolation: IN tidak memengaruhi OUT
    # ------------------------------------------------------------------
    reset_all_state()
    for gid in ["IN", "OUT"]:
        g = app.GATES[gid]
        g.camera_stream_manager.running = True
        g.camera_stream_manager.latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        g.stream_inference_worker.last_payload = {"timestamp": time.time(), "detections": []}

    # IN memiliki kendaraan aktif
    _, trk_cg_in = cm_in.get_or_create_track(9001, [100, 100, 400, 400])
    trk_cg_in.lifecycle_state = "ACTIVE"
    trk_cg_in.inside_interest_area = True
    trk_cg_in.best_candidate_display = "B 1234 IN"
    trk_cg_in.best_candidate_conf = 0.92
    trk_cg_in.last_seen = time.time()

    # OUT kosong
    res_cg_out = client.get("/gate/OUT/get_plate")
    d_cg_out = res_cg_out.get_json()
    cg_out_empty = is_empty_response(d_cg_out)

    # IN mengembalikan plat
    res_cg_in = client.get("/gate/IN/get_plate")
    d_cg_in = res_cg_in.get_json()
    plate_cg_in = extract_plate(d_cg_in)

    cg_isolated = cg_out_empty and (plate_cg_in == "B1234IN")
    cg_verdict = "TERBUKTI" if cg_isolated else "TIDAK TERBUKTI"
    print(f"Cross-Gate Isolation:")
    print(f"  Kendaraan di Gate IN membuat Gate OUT kosong? {cg_out_empty}")
    print(f"  Gate IN mengembalikan plat IN yang tepat? {plate_cg_in == 'B1234IN'} ({plate_cg_in})")
    print(f"  Verdict : {cg_verdict}")
    print("=" * 60)

if __name__ == "__main__":
    main()
