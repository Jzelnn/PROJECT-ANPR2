"""
Audit automation script for P6, P7, P8, P10, P11, P12.
"""
import os
import sys
import re
import json

sys.path.insert(0, os.path.abspath("."))
sys.path.insert(0, os.path.abspath("backend"))

os.environ["ANPR_AUTH_DISABLED"] = "1"
os.environ["DISABLE_PADDLE"] = "1"
os.environ["SKIP_WARMUP"] = "1"

def audit_p6_security():
    print("=== AUDIT P6: KEAMANAN ===")
    from backend import app as A
    client = A.app.test_client()

    # 1. Path Traversal Test on /get_image
    traversal_payloads = [
        "../../Windows/win.ini",
        "..\\..\\Windows\\win.ini",
        "../../etc/passwd",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "....//....//Windows/win.ini",
        "%2e%2e%2f%2e%2e%2fWindows%2fwin.ini",
        "safe_name.jpg\x00../../win.ini"
    ]
    traversal_results = []
    for payload in traversal_payloads:
        res = client.get(f"/get_image?filename={payload}")
        traversal_results.append((payload, res.status_code, len(res.data)))
    
    # Also test /captures/<filename>
    static_traversal_results = []
    for payload in traversal_payloads:
        res = client.get(f"/captures/{payload}")
        static_traversal_results.append((payload, res.status_code))

    # 2. Table all routes
    routes = []
    for rule in A.app.url_map.iter_rules():
        methods = ",".join(sorted(rule.methods - {"HEAD", "OPTIONS"}))
        routes.append((rule.rule, methods, rule.endpoint))
    routes.sort()

    return {
        "traversal_get_image": traversal_results,
        "traversal_static_captures": static_traversal_results,
        "routes_count": len(routes),
        "routes": routes
    }

def audit_p7_offline():
    print("=== AUDIT P7: 100% OFFLINE ===")
    # Scan backend/ for external requests
    network_patterns = [
        r'\burllib\.request\b',
        r'\brequests\.(get|post|put|delete)\b',
        r'\baiohttp\b',
        r'\bhttpx\b',
        r'\bdownload_url\b',
        r'\btorch\.hub\.load\b',
        r'\bweights_only\b'
    ]
    findings = []
    for root, dirs, files in os.walk("backend"):
        for f in files:
            if f.endswith(".py"):
                path = os.path.join(root, f)
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    for idx, line in enumerate(fh, 1):
                        for pat in network_patterns:
                            if re.search(pat, line):
                                findings.append((path, idx, line.strip()))
    return findings

def audit_p8_motor():
    print("=== AUDIT P8: LABEL MOTOR DI TIKET ===")
    # Read gate_alpr.py and parkour-gui-alat.cfg
    gate_alpr_path = os.path.join("Parkour Uji ALPR", "Parkour Uji ALPR", "gate_alpr.py")
    cfg_path = os.path.join("Parkour Uji ALPR", "Parkour Uji ALPR", "parkour-gui-alat.cfg")
    
    gate_findings = []
    if os.path.exists(gate_alpr_path):
        with open(gate_alpr_path, "r", encoding="utf-8", errors="ignore") as f:
            for idx, line in enumerate(f, 1):
                if any(k in line.lower() for k in ["motor", "mobil", "vehicle", "ticket_kind", "jenis", "tarif"]):
                    gate_findings.append((idx, line.strip()))
                    
    cfg_findings = []
    if os.path.exists(cfg_path):
        with open(cfg_path, "r", encoding="utf-8", errors="ignore") as f:
            for idx, line in enumerate(f, 1):
                cfg_findings.append((idx, line.strip()))
                
    return {"gate_alpr": gate_findings, "cfg": cfg_findings}

def audit_p10_steps():
    print("=== AUDIT P10: STATUS LANGKAH 3-7 ===")
    from backend import app as A
    results = {}
    
    # Step 3: ANPR_UNREADABLE
    # Check if ANPR_UNREADABLE is in app.py
    with open("backend/app.py", "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()
    
    results["step3_unreadable"] = "ANPR_UNREADABLE" in src
    results["step4_async_body"] = "body_style_executor" in src
    results["step5_imgsz"] = "imgsz=" in src
    results["step6_atomic_history"] = "atomic" in src.lower() or ".tmp" in src
    results["step7_stream_backoff"] = "backoff" in src.lower() or "reconnect" in src.lower()
    
    return results

if __name__ == "__main__":
    p6 = audit_p6_security()
    print("P6 Results:")
    print("Traversal get_image:", p6["traversal_get_image"])
    print("Traversal static:", p6["traversal_static_captures"])
    print("Total routes:", p6["routes_count"])
    for r in p6["routes"]:
        print("  ", r)

    p7 = audit_p7_offline()
    print("P7 Findings:", p7)

    p8 = audit_p8_motor()
    print("P8 Gate ALPR lines:", len(p8["gate_alpr"]))
    for line in p8["gate_alpr"]:
        print("  ", line)
    print("P8 CFG lines:", len(p8["cfg"]))
    for line in p8["cfg"]:
        print("  ", line)

    p10 = audit_p10_steps()
    print("P10 Results:", p10)
