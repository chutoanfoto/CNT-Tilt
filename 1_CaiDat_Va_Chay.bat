@echo off
chcp 65001 >nul
title CNT Tilt v8.2 Studio Pro — Chu Toan Foto
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Dang tao moi truong Python .venv...
    python -m venv .venv
    echo [2/2] Dang cai dat thu vien (PySide6, OpenCV, Pillow, ONNXRuntime)...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\pip.exe install -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" app.py
