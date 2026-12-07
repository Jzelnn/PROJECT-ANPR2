#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate pure Black-and-White (monochrome, zero color, zero fill shading)
System Architecture and System Workflow diagrams for Technical Documentation.
"""
import os
os.environ["MPLCONFIGDIR"] = os.path.abspath("output/.matplotlib")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyBboxPatch

os.makedirs("scratch", exist_ok=True)


def draw_box(ax, x, y, w, h, title, subtitle="", lw=1.4, fontsize_title=9.5, fontsize_sub=8.0, linestyle="-"):
    rect = Rectangle((x, y), w, h, facecolor="white", edgecolor="black", linewidth=lw, linestyle=linestyle)
    ax.add_patch(rect)
    if subtitle:
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center",
                fontsize=fontsize_title, fontweight="bold", color="black", family="DejaVu Sans")
        ax.text(x + w / 2, y + h * 0.30, subtitle, ha="center", va="center",
                fontsize=fontsize_sub, color="black", family="DejaVu Sans")
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontsize=fontsize_title, fontweight="bold", color="black", family="DejaVu Sans")


def draw_arrow(ax, x1, y1, x2, y2, label="", lx=None, ly=None, fontsize=7.8, style="->"):
    ax.annotate(
        "", xy=(x2, y2), xytext=(x1, y1),
        arrowprops=dict(arrowstyle=style, color="black", lw=1.3, shrinkA=2, shrinkB=2)
    )
    if label:
        tx = (x1 + x2) / 2 if lx is None else lx
        ty = (y1 + y2) / 2 + 0.18 if ly is None else ly
        ax.text(tx, ty, label, ha="center", va="center", fontsize=fontsize, color="black",
                bbox=dict(facecolor="white", edgecolor="none", pad=1.2))


def create_architecture_diagram():
    fig, ax = plt.subplots(figsize=(11, 6.2), dpi=220)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 8.2)
    ax.axis("off")

    ax.text(7.0, 7.85, "SYSTEM ARCHITECTURE — ANPR PARKING SYSTEM (SINGLE BINARY MULTI-TERMINAL)",
            ha="center", va="center", fontsize=11.5, fontweight="bold", color="black")

    # Left column: IP Cameras
    draw_box(ax, 0.3, 5.1, 2.7, 1.5, "IP CCTV Gate Masuk", "Hikvision 192.168.110.64\nRTSP :554 (Ch 101)")
    draw_box(ax, 0.3, 2.3, 2.7, 1.5, "IP CCTV Gate Keluar", "Hikvision 192.168.110.8\nRTSP :554 (Ch 101)")

    # Center container: PC Server ANPR
    outer = Rectangle((3.8, 0.7), 6.2, 6.6, facecolor="white", edgecolor="black", linewidth=1.6, linestyle="--")
    ax.add_patch(outer)
    ax.text(6.9, 7.05, "PC SERVER ANPR (LAN IP: 192.168.110.120 | Host: 0.0.0.0)",
            ha="center", va="center", fontsize=9.2, fontweight="bold", color="black")

    # Two terminal instances
    draw_box(ax, 4.1, 5.2, 2.6, 1.4, "Terminal 1 (Port 5000)", "backend/app.py\n--config terminal_1.yaml")
    draw_box(ax, 4.1, 2.4, 2.6, 1.4, "Terminal 2 (Port 5001)", "backend/app.py\n--config terminal_2.yaml")

    # Shared AI Pipeline box
    draw_box(ax, 7.1, 3.6, 2.6, 3.0, "AI Inference Pipeline",
             "1. OpenCV RTSP Grabber\n2. YOLO Vehicle (best.pt)\n3. Multi-Object Tracking\n4. YOLO Plate (best/legacy)\n5. PaddleOCR + CharOCR\n6. Body Type Classifier",
             fontsize_sub=7.5)

    # Local Storage & Logger box
    draw_box(ax, 4.1, 0.90, 5.6, 1.25, "Local Storage, Daily Rolling Log (10 Hari) & Housekeeping",
             "output/terminal_1/ & output/terminal_2/ (Snapshots & logs/*.log)\noutput/parking_history.json  |  .env (Local RTSP Credentials)",
             fontsize_title=8.8, fontsize_sub=7.6)

    # Right column: Parkour Clients & Dashboard
    draw_box(ax, 10.9, 5.1, 2.8, 1.5, "Parkour POS Dispenser", "Gate Masuk Client\nALPR Kit 2.9 (:5000)")
    draw_box(ax, 10.9, 2.9, 2.8, 1.5, "Parkour POS Kasir", "Gate Keluar Client\nALPR Kit 2.9 (:5001)")
    draw_box(ax, 10.9, 0.95, 2.8, 1.35, "Web Dashboard UI", "Browser Monitoring\nLive Stream & History")

    # Arrows: Camera -> Terminal
    draw_arrow(ax, 3.0, 5.85, 4.1, 5.85, "RTSP", ly=6.1)
    draw_arrow(ax, 3.0, 3.05, 4.1, 3.05, "RTSP", ly=3.3)

    # Arrows: Terminal <-> AI Pipeline
    draw_arrow(ax, 6.7, 5.85, 7.1, 5.55, style="<->")
    draw_arrow(ax, 6.7, 3.10, 7.1, 4.35, style="<->")

    # Arrows: Terminals & AI -> Storage
    draw_arrow(ax, 5.4, 2.4, 5.4, 2.1, style="->")
    draw_arrow(ax, 8.4, 3.6, 8.4, 2.1, "Save Log & Snap", lx=8.95, ly=2.85, fontsize=7.2)

    # Arrows: PC Server <-> Parkour & Dashboard
    draw_arrow(ax, 10.0, 5.85, 10.9, 5.85, "HTTP REST", ly=6.15, style="<->")
    draw_arrow(ax, 10.0, 3.65, 10.9, 3.65, "HTTP REST", ly=3.95, style="<->")
    draw_arrow(ax, 10.0, 1.60, 10.9, 1.60, "MJPEG/JSON", ly=1.90, style="->")

    plt.tight_layout(pad=0.3)
    out = "scratch/diagram_architecture_bw.png"
    plt.savefig(out, dpi=220, facecolor="white")
    plt.close()
    print("[OK] Saved", out)


def create_workflow_diagram():
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=220)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 6.6)
    ax.axis("off")

    ax.text(7.0, 6.25, "SYSTEM WORKFLOW — END-TO-END VEHICLE DETECTION TO PARKOUR TRANSACTION",
            ha="center", va="center", fontsize=11.5, fontweight="bold", color="black")

    # Row 1 (Left to Right): Steps 1 -> 4
    w, h = 2.8, 1.65
    y1 = 3.7
    draw_box(ax, 0.4, y1, w, h, "1. RTSP Video Input", "CCTV 1080p @ 25 FPS\nOpenCV latest-frame\n(frame drop anti-lag)")
    draw_box(ax, 3.8, y1, w, h, "2. ROI & Vehicle Detect", "Filter area gerbang (ROI)\nYOLO Vehicle (best.pt)\n+ Multi-Object Tracking")
    draw_box(ax, 7.2, y1, w, h, "3. Plate Detection", "Crop area plat nomor\nYOLO Plate (best.pt)\nFallback: legacy.pt")
    draw_box(ax, 10.6, y1, w, h, "4. OCR & Validation", "PaddleOCR + CharOCR\nValidasi format plat RI\n+ Body Type Classifier")

    draw_arrow(ax, 3.2, y1 + h/2, 3.8, y1 + h/2)
    draw_arrow(ax, 6.6, y1 + h/2, 7.2, y1 + h/2)
    draw_arrow(ax, 10.0, y1 + h/2, 10.6, y1 + h/2)

    # Connector down from Step 4 to Step 5
    y2 = 0.9
    draw_arrow(ax, 12.0, y1, 12.0, y2 + h, "Confirmed Plate", lx=12.75, ly=3.1)

    # Row 2 (Right to Left): Steps 5 -> 8
    draw_box(ax, 10.6, y2, w, h, "5. Track Buffer (30s)", "Anti-NONE saat diam\ndi dispenser (<=30s).\nOtomatis EXITING bila maju.")
    draw_box(ax, 7.2, y2, w, h, "6. Parkour /get_plate", "Dispenser/Kasir panggil\nGET /get_plate (<50ms)\n+ Fresh Frame Fallback")
    draw_box(ax, 3.8, y2, w, h, "7. Snapshot & /get_image", "Simpan JPEG beranotasi\nParkour unduh foto via\nGET /get_image")
    draw_box(ax, 0.4, y2, w, h, "8. Housekeeping & Log", "POST /delete_image\nAuto-clean 240 jam (10h)\nDaily Rolling Log 10 hari")

    draw_arrow(ax, 10.6, y2 + h/2, 10.0, y2 + h/2)
    draw_arrow(ax, 7.2, y2 + h/2, 6.6, y2 + h/2)
    draw_arrow(ax, 3.8, y2 + h/2, 3.2, y2 + h/2)

    plt.tight_layout(pad=0.3)
    out = "scratch/diagram_workflow_bw.png"
    plt.savefig(out, dpi=220, facecolor="white")
    plt.close()
    print("[OK] Saved", out)


if __name__ == "__main__":
    create_architecture_diagram()
    create_workflow_diagram()
