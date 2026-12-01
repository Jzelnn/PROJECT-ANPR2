@echo off
title Install ANPR Dependencies
cd /d "%~dp0"

echo ========================================================
echo   Menginstall Dependencies ANPR System di PC Baru
echo ========================================================
echo.

python -m pip install --upgrade pip

echo 1. Menginstall PyTorch (CPU)...
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

echo 2. Menginstall OpenCV, Flask, Ultralytics, dan utilitas...
pip install opencv-python flask flask-cors flask-sock pyyaml requests numpy pillow ultralytics

echo 3. Menginstall PaddlePaddle dan PaddleOCR...
pip install paddlepaddle paddleocr

echo.
echo ========================================================
echo   Instalasi Selesai!
echo ========================================================
pause
