# -*- coding: utf-8 -*-
"""
CNT Tilt v7.7 — Ultra AI Studio Engine (3 Chế độ Phóng sự cưới / Sự kiện / Kỷ yếu + GeoCalib 512px + Auto-Update)
Upgrades in V5.0:
  1. Smart JPEG File-Size Matching (Fixes 6x file bloat!):
     - Reads original JPEG quantization tables & chroma subsampling directly from source file
     - "smart_match" (default): 0.85x qtables + original subsampling -> ~1.1x-1.25x original MB
       with zero visible generational loss (4.3MB Sony A7R III -> ~4.8-5.3MB instead of 25MB!)
     - "exact_match": 1.0x exact original qtables -> ~1.0x original MB
     - Plus "high_94" (4:2:2), "ultra_98" (4:4:4), "max_100" (4:4:4), PNG/TIFF Lossless
  2. Pause / Resume / Instant Cancel (<0.2s) Export Engine:
     - Shared pause_event & cancel_event checked at every stage
     - Tracks export duration, speed, exported file sizes, and persistent Export History
  3. Fast Thumbnail & 2x2 Project Collage Support:
     - PIL JPEG draft() decoding for ultra-fast square thumbnails across 800+ photo projects
  4. Project Workspace Manager & Studio Presets (System + User Custom Presets)
  5. Full V4.1 Safe-Framing AI Vision + 100% Untouched Original Color + Auto GPU OpenCL
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps, JpegImagePlugin


SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}

# ---------------------------------------------------------------------------
# Version & 1-Click Auto-Update Configuration
# ---------------------------------------------------------------------------
# Trước khi build .exe chia sẻ cho bạn bè, điền link GitHub Releases API của bạn vào đây:
#   Ví dụ: "https://api.github.com/repos/TEN_GITHUB/CNT-Tilt/releases/latest"
# Hoặc link tới file version.json trực tiếp (GitHub Raw / web tĩnh):
#   Ví dụ: "https://raw.githubusercontent.com/TEN_GITHUB/CNT-Tilt/main/version.json"
APP_VERSION_STR = "8.3.0"
DEFAULT_UPDATE_URL = "https://api.github.com/repos/chutoanfoto/CNT-Tilt/releases/latest"



@dataclass
class TransformParams:
    angle_deg: float = 0.0          # Positive = rotate CCW (fixes CW tilt)
    v_tilt: float = 0.0             # Vertical keystone (-20..+20): positive widens top
    h_tilt: float = 0.0             # Horizontal keystone (-20..+20): positive widens right
    crop_mode: str = "keep_aspect"  # "keep_aspect" or "max_area"
    is_manual: bool = False


@dataclass
class WatermarkConfig:
    enabled: bool = False
    logo_path: str = ""
    position: str = "bottom_right"  # bottom_right, bottom_left, top_right, top_left, bottom_center, center
    size_pct: float = 14.0          # % of photo's short edge (5..45) -> consistent on portrait & landscape!
    opacity_pct: float = 85.0       # 10..100
    margin_pct: float = 3.0         # % of short edge (0.5..12)


@dataclass
class AnalysisResult:
    detected_angle: float = 0.0
    detected_v_tilt: float = 0.0
    detected_h_tilt: float = 0.0
    confidence: float = 0.0         # 0.0 .. 1.0
    status: str = "skipped"         # "straightened", "skipped", "warning"
    reason: str = ""
    engine_used: str = "offline_v5" # "geocalib_fusion", "geocalib_ai", "offline_v5", or "hybrid_online"
    pitch_deg: float = 0.0
    vfov_deg: float = 0.0
    asym_deg: float = 0.0
    pass2_delta: float = 0.0
    focal_35mm: float = 0.0
    vertical_lines: List[Tuple[float, float, float, float, bool]] = field(default_factory=list)
    horizontal_lines: List[Tuple[float, float, float, float, bool]] = field(default_factory=list)
    faces_norm: List[Tuple[float, float, float, float]] = field(default_factory=list)
    face_warning: bool = False
    face_warning_msg: str = ""
    crop_loss_pct: float = 0.0
    applied_angle: float = 0.0
    applied_v_tilt: float = 0.0
    applied_h_tilt: float = 0.0
    online_anchor: str = ""
    online_model_used: str = ""


@dataclass
class HardwareProfile:
    cpu_name: str = "CPU"
    cpu_cores: int = 4
    ram_gb: float = 8.0
    os_gpu_names: List[str] = field(default_factory=list)
    ocl_available: bool = False
    ocl_device_name: str = ""
    ocl_vendor: str = ""
    ocl_vram_mb: int = 0
    ocl_compute_units: int = 0
    gpu_warp_ready: bool = False
    gpu_warp_dtype: str = "uint8"
    gpu_ms: float = 0.0
    cpu_ms: float = 0.0
    recommended_backend: str = "cpu"
    recommended_workers: int = 4
    summary_short: str = ""
    summary_detail: str = ""


# ---------------------------------------------------------------------------
# Default Studio Presets (3 Chế Độ Đề Xuất: Phóng Sự Cưới / Sự Kiện / Kỷ Yếu)
# ---------------------------------------------------------------------------

SCENE_PROFILES: Dict[str, Dict[str, Any]] = {
    "wedding": {
        "id": "sys_wedding",
        "name": "Phóng sự cưới",
        "pill": "● PHÓNG SỰ CƯỚI",
        "pill_color": "#be185d",
        "badge": "C",
        "color": "#f43f5e",
        "is_system": True,
        "mode": "wedding",
        "sensitivity": "strict",
        "max_crop_loss_pct": 7,
        "auto_keystone": False,
        "face_safe": True,
        "face_backoff": True,
        "crop_mode": "keep_aspect",
        "short_hint": "An toàn, chống bẫy rèm gia tiên, bảo vệ đầu & vai",
        "desc": "Phóng sự cưới & Gia tiên: Phong cách An toàn, hao ≤7%, tắt đổ dọc tránh méo rèm, bảo vệ mặt & vai.",
    },
    "event": {
        "id": "sys_event",
        "name": "Sự kiện",
        "pill": "● SỰ KIỆN",
        "pill_color": "#0284c7",
        "badge": "S",
        "color": "#38bdf8",
        "is_system": True,
        "mode": "event",
        "sensitivity": "thorough",
        "max_crop_loss_pct": 10,
        "auto_keystone": True,
        "face_safe": True,
        "face_backoff": True,
        "crop_mode": "keep_aspect",
        "short_hint": "Cân sân khấu, màn LED & backdrop, tự đứng cột",
        "desc": "Sự kiện & Hội nghị: Phong cách Triệt để, hao ≤10%, tự chống đổ cột/backdrop sân khấu & bảo vệ người.",
    },
    "graduation": {
        "id": "sys_graduation",
        "name": "Kỷ yếu",
        "pill": "● KỶ YẾU",
        "pill_color": "#d97706",
        "badge": "K",
        "color": "#fbbf24",
        "is_system": True,
        "mode": "graduation",
        "sensitivity": "thorough",
        "max_crop_loss_pct": 6,
        "auto_keystone": False,
        "face_safe": True,
        "face_backoff": True,
        "crop_mode": "max_area",
        "short_hint": "Tập thể đông, giữ tối đa rìa ảnh (hao ≤6%)",
        "desc": "Kỷ yếu & Tập thể lớp: Giữ tối đa diện tích khung (≤6%), bảo vệ người đứng 2 bên mép, tắt kéo đổ dọc.",
    },
}

SYSTEM_PRESETS: List[Dict[str, Any]] = [
    SCENE_PROFILES["wedding"],
    SCENE_PROFILES["event"],
    SCENE_PROFILES["graduation"],
]


def normalize_scene_mode(mode: str) -> str:
    """Maps new 3-scene modes ('wedding', 'event', 'graduation') and legacy modes ('safe', 'architecture')."""
    m = str(mode or "wedding").strip().lower()
    if m in ("event", "architecture"):
        return "event"
    if m in ("graduation", "kyyeu"):
        return "graduation"
    return "wedding"


# ---------------------------------------------------------------------------
# Hardware Auto-Analyzer & GPU OpenCL Acceleration Engine
# ---------------------------------------------------------------------------

_HW_PROFILE: Optional[HardwareProfile] = None
_HW_LOCK = threading.Lock()
_GPU_SEMAPHORE = threading.Semaphore(2)


def _query_windows_hardware() -> Tuple[str, float, List[str]]:
    cpu_name = platform.processor() or "CPU"
    ram_gb = 8.0
    gpus: List[str] = []

    if sys.platform.startswith("win"):
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                ram_gb = round(stat.ullTotalPhys / (1024.0 ** 3), 1)
        except Exception:
            pass

        try:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            ps_cmd = (
                "$c=(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name);"
                "$g=(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name);"
                "Write-Output ('CPU:' + $c);"
                "foreach($x in $g){Write-Output ('GPU:' + $x)}"
            )
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                startupinfo=si,
                timeout=4,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("CPU:") and len(line) > 4:
                    cpu_name = line[4:].strip()
                elif line.startswith("GPU:") and len(line) > 4:
                    gpus.append(line[4:].strip())
        except Exception:
            pass
    else:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for ln in f:
                    if ln.startswith("MemTotal:"):
                        kb = int(ln.split()[1])
                        ram_gb = round(kb / (1024.0 ** 2), 1)
                        break
        except Exception:
            pass

    return cpu_name, ram_gb, gpus


def detect_hardware_and_benchmark(force_refresh: bool = False) -> HardwareProfile:
    global _HW_PROFILE
    with _HW_LOCK:
        if _HW_PROFILE is not None and not force_refresh:
            return _HW_PROFILE

        prof = HardwareProfile()
        prof.cpu_cores = os.cpu_count() or 4
        prof.cpu_name, prof.ram_gb, prof.os_gpu_names = _query_windows_hardware()

        test_img = np.random.default_rng(7).integers(20, 235, size=(1200, 1800, 3), dtype=np.uint8)
        H_test = compute_homography(1800, 1200, angle_deg=2.3, v_tilt=1.5, h_tilt=0.0)

        t0 = time.perf_counter()
        cpu_ref = cv2.warpPerspective(
            test_img.astype(np.float32), H_test, (1700, 1133), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
        )
        cpu_ref_u8 = np.clip(np.rint(cpu_ref), 0, 255).astype(np.uint8)
        prof.cpu_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        try:
            if cv2.ocl.haveOpenCL():
                cv2.ocl.setUseOpenCL(True)
                if cv2.ocl.useOpenCL():
                    dev = cv2.ocl.Device.getDefault()
                    dev_name = dev.name().strip() if hasattr(dev, "name") else ""
                    dev_vendor = dev.vendorName().strip() if hasattr(dev, "vendorName") else ""
                    try:
                        is_gpu = bool(dev.type() & 4)
                    except Exception:
                        is_gpu = "cpu" not in dev_name.lower()

                    if dev_name and is_gpu:
                        prof.ocl_available = True
                        prof.ocl_device_name = dev_name
                        prof.ocl_vendor = dev_vendor
                        try:
                            prof.ocl_vram_mb = int(dev.globalMemSize() / (1024 * 1024))
                        except Exception:
                            prof.ocl_vram_mb = 0
                        try:
                            prof.ocl_compute_units = int(dev.maxComputeUnits())
                        except Exception:
                            prof.ocl_compute_units = 0

                        for dtype_name, arr in [("float32", test_img.astype(np.float32)), ("uint8", test_img)]:
                            try:
                                u_in = cv2.UMat(arr)
                                u_out = cv2.warpPerspective(
                                    u_in, H_test, (1700, 1133), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
                                )
                                _ = u_out.get()

                                tg0 = time.perf_counter()
                                u_in = cv2.UMat(arr)
                                u_out = cv2.warpPerspective(
                                    u_in, H_test, (1700, 1133), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
                                )
                                res_gpu = u_out.get()
                                gpu_dt = (time.perf_counter() - tg0) * 1000.0

                                res_u8 = np.clip(np.rint(res_gpu), 0, 255).astype(np.uint8) if dtype_name == "float32" else res_gpu
                                mae = float(np.mean(np.abs(res_u8.astype(np.float32) - cpu_ref_u8.astype(np.float32))))
                                if mae < 1.5:
                                    prof.gpu_warp_ready = True
                                    prof.gpu_warp_dtype = dtype_name
                                    prof.gpu_ms = round(gpu_dt, 1)
                                    break
                            except Exception:
                                continue
        except Exception:
            pass

        ram_cap = max(2, int(prof.ram_gb // 2.5))
        core_cap = max(2, min(10, prof.cpu_cores - 2 if prof.cpu_cores >= 6 else prof.cpu_cores))
        prof.recommended_workers = max(2, min(core_cap, ram_cap))

        if prof.gpu_warp_ready:
            prof.recommended_backend = "gpu_opencl"
            short_gpu = prof.ocl_device_name[:24]
            prof.summary_short = f"GPU: {short_gpu}"
            prof.summary_detail = (
                f"Phân tích phần cứng máy tính:\n"
                f"• GPU tăng tốc: {prof.ocl_device_name} ({prof.ocl_vendor}, {prof.ocl_vram_mb} MB VRAM)\n"
                f"• CPU: {prof.cpu_name} ({prof.cpu_cores} luồng) | RAM: {prof.ram_gb:.1f} GB\n"
                f"• Tốc độ Lanczos4: GPU {prof.gpu_ms:.1f}ms vs CPU {prof.cpu_ms:.1f}ms\n"
                f"→ Khuyến nghị: Xuất lai GPU OpenCL + {prof.recommended_workers} luồng I/O."
            )
        else:
            prof.recommended_backend = "cpu"
            gpu_txt = ", ".join(prof.os_gpu_names) if prof.os_gpu_names else "Chưa nhận OpenCL GPU"
            prof.summary_short = f"CPU: {prof.cpu_cores} luồng ({prof.ram_gb:.0f}GB)"
            prof.summary_detail = (
                f"Phân tích phần cứng máy tính:\n"
                f"• CPU: {prof.cpu_name} ({prof.cpu_cores} luồng) | RAM: {prof.ram_gb:.1f} GB\n"
                f"• GPU phát hiện: {gpu_txt} (OpenCV chưa nhận OpenCL)\n"
                f"• Tốc độ Lanczos4 CPU: {prof.cpu_ms:.1f}ms\n"
                f"→ Khuyến nghị: CPU đa luồng tối ưu ({prof.recommended_workers} luồng)."
            )

        _HW_PROFILE = prof
        return prof


# ---------------------------------------------------------------------------
# Offline AI Pro Model Manager: GeoCalib (ECCV 2024 ONNX) + OpenCV YuNet Face AI
# ---------------------------------------------------------------------------

AI_MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "geocalib_fields": {
        "filename": "geocalib_fields.onnx",
        "title": "GeoCalib Pro (ETH Zurich, ECCV 2024) — AI Cân Thẳng & Độ Đổ Dọc Mạnh Nhất",
        "desc": "Nhận diện vector trọng lực 3D + đường chân trời từ mọi góc chụp (tiệc cưới, xóa phông bokeh, rèm cửa, kiến trúc) không cần vạch thẳng sắc nét.",
        "size_mb": 60.7,
        "min_bytes": 40_000_000,
        "urls": [
            "https://huggingface.co/strangelab/geocalib-caliscope-fp16-storage/resolve/main/geocalib_fields.onnx",
            "https://huggingface.co/mprib/geocalib-fields-onnx/resolve/main/geocalib_fields.onnx",
        ],
    },
    "yunet_face": {
        "filename": "face_detection_yunet_2023mar.onnx",
        "title": "OpenCV YuNet Face AI — Bảo Vệ Đầu, Mặt & Nhóm Đông Người",
        "desc": "Nhận diện mặt nghiêng, góc tối, tiệc đông chính xác gấp 10 lần Haar Cascade, chống cắt lẹm đầu cô dâu/khách.",
        "size_mb": 0.23,
        "min_bytes": 150_000,
        "urls": [
            "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        ],
    },
}


def get_models_dir() -> str:
    d = os.path.join(get_app_data_dir(), "models")
    os.makedirs(d, exist_ok=True)
    return d


def get_ai_model_path(key: str) -> str:
    fname = AI_MODEL_SPECS[key]["filename"]
    # Check bundled locations first (for PyInstaller .exe / local project folder)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bp = os.path.join(getattr(sys, "_MEIPASS"), fname)
        if os.path.isfile(bp) and os.path.getsize(bp) >= AI_MODEL_SPECS[key]["min_bytes"]:
            return bp
    here_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), fname)
    if os.path.isfile(here_p) and os.path.getsize(here_p) >= AI_MODEL_SPECS[key]["min_bytes"]:
        return here_p
    return os.path.join(get_models_dir(), fname)


def is_ai_model_ready(key: str) -> bool:
    if key not in AI_MODEL_SPECS:
        return False
    p = get_ai_model_path(key)
    return os.path.isfile(p) and os.path.getsize(p) >= AI_MODEL_SPECS[key]["min_bytes"]


def is_onnxruntime_available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def get_ai_models_status() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for k, spec in AI_MODEL_SPECS.items():
        p = get_ai_model_path(k)
        ready = os.path.isfile(p) and os.path.getsize(p) >= spec["min_bytes"]
        actual_mb = round(os.path.getsize(p) / (1024.0 * 1024.0), 2) if os.path.isfile(p) else 0.0
        out[k] = {
            "key": k,
            "filename": spec["filename"],
            "title": spec["title"],
            "desc": spec["desc"],
            "expected_mb": spec["size_mb"],
            "actual_mb": actual_mb,
            "ready": ready,
            "path": p,
        }
    return out


def download_ai_model(
    key: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    if key not in AI_MODEL_SPECS:
        return False, f"Không tồn tại model: {key}"
    spec = AI_MODEL_SPECS[key]
    dst_path = os.path.join(get_models_dir(), spec["filename"])
    tmp_path = dst_path + ".downloading"

    last_err = "Không thể kết nối máy chủ tải model."
    for url in spec["urls"]:
        if cancel_event is not None and cancel_event.is_set():
            return False, "Đã hủy tải."
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CNT-Tilt/7.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(tmp_path, "wb") as out_f:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            out_f.close()
                            if os.path.isfile(tmp_path):
                                try:
                                    os.remove(tmp_path)
                                except Exception:
                                    pass
                            return False, "Đã hủy tải."
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total)
            if os.path.isfile(tmp_path) and os.path.getsize(tmp_path) >= spec["min_bytes"]:
                os.replace(tmp_path, dst_path)
                return True, f"Đã tải xong {spec['filename']} ({os.path.getsize(dst_path)/(1024*1024):.1f} MB)"
            last_err = "File tải về không đủ dung lượng chuẩn."
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        finally:
            if os.path.isfile(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
    return False, f"Tải thất bại: {last_err}"


def _extract_focal_35mm_from_exif(exif_obj: Any) -> Optional[float]:
    """
    Safely extracts 35mm-equivalent focal length from PIL EXIF (for GeoCalib Partial Calibration).
    Supports Tag 41989 (FocalLengthIn35mmFilm) directly, plus Tag 37386 (FocalLength) with camera crop factor.
    """
    if not exif_obj:
        return None
    try:
        sub_ifd = exif_obj.get_ifd(0x8769) if hasattr(exif_obj, "get_ifd") else {}
    except Exception:
        sub_ifd = {}

    def _to_float(val) -> Optional[float]:
        if val is None:
            return None
        try:
            if isinstance(val, (tuple, list)) and len(val) == 2 and float(val[1]) != 0:
                return float(val[0]) / float(val[1])
            return float(val)
        except Exception:
            return None

    # 1. Direct FocalLengthIn35mmFilm (Tag 41989)
    f35 = _to_float(sub_ifd.get(41989) if isinstance(sub_ifd, dict) else None)
    if f35 is None:
        f35 = _to_float(exif_obj.get(41989))
    if f35 is not None and 10.0 <= f35 <= 600.0:
        return round(f35, 1)

    # 2. Fallback: Physical FocalLength (Tag 37386) + crop factor from camera model
    f_phys = _to_float(sub_ifd.get(37386) if isinstance(sub_ifd, dict) else None)
    if f_phys is None:
        f_phys = _to_float(exif_obj.get(37386))
    if f_phys is None or not (8.0 <= f_phys <= 600.0):
        return None

    model = f"{exif_obj.get(271, '')} {exif_obj.get(272, '')}".upper()
    # Full-frame 1.0x camera families
    if any(tok in model for tok in (
        "ILCE-7", "ILCE-9", "ILCE-1", "A7", "FX3", "FX6", "EOS R", "EOS 5D", "EOS 6D", "EOS 1D",
        "NIKON Z 5", "NIKON Z 6", "NIKON Z 7", "NIKON Z 8", "NIKON Z 9", "Z6", "Z7", "Z8", "Z9",
        "D750", "D780", "D810", "D850", "D610", "LUMIX S", "SL2", "M10", "M11",
    )):
        if not any(crop_tok in model for crop_tok in ("R7", "R10", "R50", "R100", "Z50", "Z30", "ZFC")):
            return round(f_phys, 1)
    # APS-C 1.5x camera families
    if any(tok in model for tok in ("ZV-E10", "ILCE-6", "A6", "FUJIFILM", "X-T", "X-S", "X-E", "X-A", "X-H", "X-PRO", "Z50", "Z30")):
        return round(f_phys * 1.5, 1)
    return None


def _solve_geocalib_lm(
    up_pred: np.ndarray,
    up_conf: np.ndarray,
    lat_pred: np.ndarray,
    lat_conf: np.ndarray,
    focal_prior_px: Optional[float] = None,
    max_iter: int = 18,
) -> Tuple[float, float, float, float]:
    """
    Pure-NumPy Cauchy-Weighted Levenberg-Marquardt Solver for GeoCalib (ECCV 2024).
    Supports EXIF Focal-Length Prior (Partial Calibration) to lock pitch & telephoto accuracy!
    Recovers (roll_deg, pitch_deg, vfov_deg, confidence) in < 3 ms on CPU.
    """
    _, H, W = up_pred.shape
    stride = max(1, min(H, W) // 48)
    up_s = up_pred[:, ::stride, ::stride].astype(np.float64)
    uc_s = np.clip(up_conf[::stride, ::stride].astype(np.float64), 0.0, 1.0)
    la_s = lat_pred[::stride, ::stride].astype(np.float64)
    lc_s = np.clip(lat_conf[::stride, ::stride].astype(np.float64), 0.0, 1.0)

    yy, xx = np.mgrid[0:H:stride, 0:W:stride].astype(np.float64)
    cx, cy = (W - 1) * 0.5, (H - 1) * 0.5
    dx = (xx - cx).ravel()
    dy = (yy - cy).ravel()

    ux_t = up_s[0].ravel()
    uy_t = up_s[1].ravel()
    la_t = la_s.ravel()
    wu = uc_s.ravel() ** 2
    wl = lc_s.ravel() ** 2
    wu_sum = float(np.sum(wu)) + 1e-8

    mean_ux = float(np.sum(ux_t * wu) / wu_sum)
    mean_uy = float(np.sum(uy_t * wu) / wu_sum)
    roll = math.atan2(-mean_ux, -mean_uy)

    r2_c = (dx / max(1.0, W * 0.25)) ** 2 + (dy / max(1.0, H * 0.25)) ** 2
    w_center = wl * np.exp(-0.5 * r2_c)
    pitch = float(np.clip(np.sum(la_t * w_center) / (float(np.sum(w_center)) + 1e-8), -1.1, 1.1))

    lf_min, lf_max = math.log(H * 0.25), math.log(H * 12.0)
    has_prior = (focal_prior_px is not None and focal_prior_px > 10.0)
    lf_prior = (
        float(np.clip(math.log(float(focal_prior_px)), lf_min, lf_max))
        if has_prior else math.log(max(32.0, float(H) * 0.95))
    )
    log_f = lf_prior
    # Soft Gaussian prior (~8% sigma on focal length, handles slight crops while stabilizing tele/wide lenses)
    w_fp = (wu_sum * 0.45) / (0.08 ** 2) if has_prior else 0.0

    def _eval_res(r: float, p: float, lf: float):
        f = math.exp(float(np.clip(lf, lf_min, lf_max)))
        sr, cr = math.sin(r), math.cos(r)
        sp, cp = math.sin(p), math.cos(p)
        gx, gy, gz = -sr * cp, -cr * cp, sp
        u, v = dx / f, dy / f

        px = gx - gz * u
        py = gy - gz * v
        pn = np.sqrt(px * px + py * py) + 1e-8
        rx = px / pn - ux_t
        ry = py / pn - uy_t

        rn = np.sqrt(u * u + v * v + 1.0)
        dot = np.clip((u * gx + v * gy + gz) / rn, -1.0 + 1e-6, 1.0 - 1e-6)
        rl = np.arcsin(dot) - la_t
        return rx, ry, rl

    def _cost(rx: np.ndarray, ry: np.ndarray, rl: np.ndarray, lf: float) -> float:
        c_u, c_l = 0.25, 0.20
        lu = np.sum(wu * (c_u ** 2) * np.log1p((rx * rx + ry * ry) / (c_u ** 2)))
        ll = np.sum(wl * 1.44 * (c_l ** 2) * np.log1p((rl * rl) / (c_l ** 2)))
        lp = w_fp * ((lf - lf_prior) ** 2) if has_prior else 0.0
        return float(lu + ll + lp)

    lam, eps = 1e-3, 1e-4
    rx, ry, rl = _eval_res(roll, pitch, log_f)
    cur_cost = _cost(rx, ry, rl, log_f)

    for _ in range(max_iter):
        w_u_rob = wu / (1.0 + (rx * rx + ry * ry) / (0.25 ** 2))
        w_l_rob = (wl * 1.44) / (1.0 + (rl * rl) / (0.20 ** 2))

        J_rx = np.empty((3, len(dx)), dtype=np.float64)
        J_ry = np.empty((3, len(dx)), dtype=np.float64)
        J_rl = np.empty((3, len(dx)), dtype=np.float64)
        params = [roll, pitch, log_f]
        for k in range(3):
            p_p = list(params)
            p_p[k] += eps
            rx1, ry1, rl1 = _eval_res(*p_p)
            J_rx[k] = (rx1 - rx) / eps
            J_ry[k] = (ry1 - ry) / eps
            J_rl[k] = (rl1 - rl) / eps

        H_mat = (J_rx * w_u_rob) @ J_rx.T + (J_ry * w_u_rob) @ J_ry.T + (J_rl * w_l_rob) @ J_rl.T
        g_vec = (J_rx * w_u_rob) @ rx + (J_ry * w_u_rob) @ ry + (J_rl * w_l_rob) @ rl
        if has_prior:
            H_mat[2, 2] += w_fp
            g_vec[2] += w_fp * (log_f - lf_prior)

        H_damp = H_mat + lam * (np.diag(np.diag(H_mat)) + np.eye(3) * 1e-6)
        try:
            delta = -np.linalg.solve(H_damp, g_vec)
        except np.linalg.LinAlgError:
            break

        nr = float(np.clip(roll + delta[0], -1.2, 1.2))
        np_p = float(np.clip(pitch + delta[1], -1.2, 1.2))
        nlf = float(np.clip(log_f + delta[2], lf_min, lf_max))

        rx_n, ry_n, rl_n = _eval_res(nr, np_p, nlf)
        new_cost = _cost(rx_n, ry_n, rl_n, nlf)
        if new_cost < cur_cost:
            roll, pitch, log_f = nr, np_p, nlf
            rx, ry, rl = rx_n, ry_n, rl_n
            cur_cost = new_cost
            lam = max(1e-6, lam * 0.5)
            if float(np.max(np.abs(delta))) < 1e-5:
                break
        else:
            lam = min(1e3, lam * 5.0)

    vf_px = math.exp(log_f)
    vfov_deg = math.degrees(2.0 * math.atan(H / (2.0 * vf_px)))
    mean_uconf = float(np.mean(uc_s))
    med_uerr = float(np.median(np.sqrt(rx * rx + ry * ry)))
    conf = float(np.clip(mean_uconf * (1.0 - med_uerr * 1.65), 0.0, 1.0))
    return math.degrees(roll), math.degrees(pitch), vfov_deg, conf


class GeoCalibRunner:
    """
    Thread-safe lazy singleton for GeoCalib (ECCV 2024) ONNX inference.
    Supports:
      - 'balanced' (Chuẩn): 384px + EXIF Focal Prior
      - 'ultra' (Siêu kỹ): 512px + EXIF Focal Prior + Horizontal Flip-TTA Self-Verification + 2-Pass Residual Check!
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._sess = None
        self._attempted = False
        self._provider_name = "CPU"
        self._input_name = "image"
        self._out_names: List[str] = []

    def reload(self):
        with self._lock:
            self._sess = None
            self._attempted = False

    def _ensure_loaded(self) -> bool:
        with self._lock:
            if self._sess is not None:
                return True
            if self._attempted:
                return False
            self._attempted = True
            if not is_ai_model_ready("geocalib_fields"):
                return False
            try:
                import onnxruntime as ort
                avail = ort.get_available_providers()
                provs = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider") if p in avail]
                if not provs:
                    provs = ["CPUExecutionProvider"]
                so = ort.SessionOptions()
                so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                so.intra_op_num_threads = max(2, min(8, (os.cpu_count() or 4) // 2))
                self._sess = ort.InferenceSession(get_ai_model_path("geocalib_fields"), sess_options=so, providers=provs)
                self._input_name = self._sess.get_inputs()[0].name
                self._out_names = [o.name for o in self._sess.get_outputs()]
                active_p = self._sess.get_providers()[0] if self._sess.get_providers() else "CPU"
                self._provider_name = active_p.replace("ExecutionProvider", "")
                return True
            except Exception:
                self._sess = None
                return False

    def is_ready(self) -> bool:
        return is_ai_model_ready("geocalib_fields") and is_onnxruntime_available()

    def _predict_single(
        self,
        bgr: np.ndarray,
        target_short: int = 384,
        focal_35mm: Optional[float] = None,
    ) -> Optional[Dict[str, float]]:
        try:
            h, w = bgr.shape[:2]
            short_side = min(h, w)
            scale = float(target_short) / float(max(1, short_side))
            nh = max(64, int(round((h * scale) / 32.0)) * 32)
            nw = max(64, int(round((w * scale) / 32.0)) * 32)
            rz = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC)
            rgb = cv2.cvtColor(rz, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            inp = np.transpose(rgb, (2, 0, 1))[None, :, :, :].copy()

            with self._lock:
                outs = self._sess.run(None, {self._input_name: inp})

            out_map = {nm: arr for nm, arr in zip(self._out_names, outs)}
            up_field = out_map.get("up_field", outs[0])[0]
            up_conf = np.squeeze(out_map.get("up_confidence", outs[1]))
            lat_field = np.squeeze(out_map.get("latitude_field", outs[2]))
            lat_conf = np.squeeze(out_map.get("latitude_confidence", outs[3]))

            f_prior_px = None
            if focal_35mm is not None and 10.0 <= float(focal_35mm) <= 600.0:
                f_prior_px = (float(focal_35mm) / 43.2666) * math.hypot(nw, nh)

            roll_deg, pitch_deg, vfov_deg, conf = _solve_geocalib_lm(
                up_field, up_conf, lat_field, lat_conf, focal_prior_px=f_prior_px
            )
            angle_deg = -roll_deg
            v_tilt_raw = (math.tan(math.radians(pitch_deg)) * math.tan(math.radians(vfov_deg * 0.5))) / 0.0085
            return {
                "angle_deg": float(angle_deg),
                "roll_deg": float(roll_deg),
                "pitch_deg": float(pitch_deg),
                "vfov_deg": float(vfov_deg),
                "v_tilt_raw": float(v_tilt_raw),
                "confidence": float(conf),
                "provider": self._provider_name,
            }
        except Exception:
            return None

    def predict(
        self,
        bgr: np.ndarray,
        scan_quality: str = "balanced",
        focal_35mm: Optional[float] = None,
    ) -> Optional[Dict[str, float]]:
        if not self._ensure_loaded():
            return None

        if scan_quality != "ultra":
            res = self._predict_single(bgr, target_short=384, focal_35mm=focal_35mm)
            if res is None:
                return None
            res["asym_deg"] = 0.0
            res["pass2_delta"] = 0.0
            res["scan_quality"] = "balanced"
            return res

        # --- ULTRA DEEP SCAN: 512px + EXIF Focal Prior + Flip-TTA + 2-Pass Residual Check ---
        r1 = self._predict_single(bgr, target_short=512, focal_35mm=focal_35mm)
        if r1 is None:
            return None
        r2 = self._predict_single(cv2.flip(bgr, 1), target_short=512, focal_35mm=focal_35mm)

        if r2 is not None:
            # Horizontally mirroring an image negates roll/angle_deg while keeping pitch unchanged!
            ang_p1 = 0.5 * (r1["angle_deg"] - r2["angle_deg"])
            pitch_p1 = 0.5 * (r1["pitch_deg"] + r2["pitch_deg"])
            vfov_p1 = 0.5 * (r1["vfov_deg"] + r2["vfov_deg"])
            asym_deg = abs(r1["angle_deg"] + r2["angle_deg"])
            base_conf = 0.5 * (r1["confidence"] + r2["confidence"])
            if asym_deg <= 0.25:
                conf_p1 = min(1.0, base_conf * 1.06)
            else:
                sym_pen = max(0.32, 1.0 - max(0.0, asym_deg - 0.25) * 0.42)
                conf_p1 = base_conf * sym_pen
        else:
            ang_p1, pitch_p1, vfov_p1, conf_p1, asym_deg = (
                r1["angle_deg"], r1["pitch_deg"], r1["vfov_deg"], r1["confidence"], 0.0
            )

        # Pass 2 Coarse-to-Fine Residual Verification (448px on cleanly rotated crop)
        final_ang = ang_p1
        final_pitch = pitch_p1
        final_conf = conf_p1
        pass2_delta = 0.0

        if abs(ang_p1) >= 0.35 and conf_p1 >= 0.30 and asym_deg <= 1.25:
            try:
                warped_p1, _, _ = apply_transform(
                    bgr, angle_deg=ang_p1, v_tilt=0.0, h_tilt=0.0,
                    crop_mode="keep_aspect", high_quality=False, fast_interactive=True, use_gpu=False,
                )
                rp2 = self._predict_single(warped_p1, target_short=448, focal_35mm=focal_35mm)
                if rp2 is not None:
                    pass2_delta = float(rp2["angle_deg"])
                    if abs(pass2_delta) <= 1.20:
                        final_ang = ang_p1 + pass2_delta * 0.85
                        final_pitch = 0.65 * pitch_p1 + 0.35 * rp2["pitch_deg"]
                        if abs(pass2_delta) <= 0.25:
                            final_conf = min(1.0, conf_p1 * 1.06)
                    elif abs(pass2_delta) > 1.80:
                        # Pass 2 contradicts Pass 1 -> ambiguous scene, lower confidence
                        final_conf = conf_p1 * 0.72
            except Exception:
                pass

        v_tilt_raw = (math.tan(math.radians(final_pitch)) * math.tan(math.radians(vfov_p1 * 0.5))) / 0.0085
        return {
            "angle_deg": float(final_ang),
            "roll_deg": float(-final_ang),
            "pitch_deg": float(final_pitch),
            "vfov_deg": float(vfov_p1),
            "v_tilt_raw": float(v_tilt_raw),
            "confidence": float(np.clip(final_conf, 0.0, 1.0)),
            "provider": self._provider_name,
            "asym_deg": float(asym_deg),
            "pass2_delta": float(pass2_delta),
            "scan_quality": "ultra",
        }


_GEOCALIB_RUNNER = GeoCalibRunner()


def get_geocalib_runner() -> GeoCalibRunner:
    return _GEOCALIB_RUNNER


def reload_ai_models() -> None:
    _GEOCALIB_RUNNER.reload()
    if hasattr(_TLS, "yunet_det"):
        _TLS.yunet_det = None
    if hasattr(_TLS, "yunet_failed"):
        _TLS.yunet_failed = False


# ---------------------------------------------------------------------------
# Thread-Safe Face Cascade Loader
# ---------------------------------------------------------------------------

_FACE_XML_CACHE: Optional[str] = None
_FACE_XML_LOCK = threading.Lock()
_TLS = threading.local()


def _load_face_xml_string() -> Optional[str]:
    global _FACE_XML_CACHE
    with _FACE_XML_LOCK:
        if _FACE_XML_CACHE is not None:
            return _FACE_XML_CACHE if _FACE_XML_CACHE else None

        candidate_paths = []
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            meipass = getattr(sys, "_MEIPASS")
            candidate_paths.append(os.path.join(meipass, "haarcascade_frontalface_alt2.xml"))
            candidate_paths.append(os.path.join(meipass, "cv2", "data", "haarcascade_frontalface_alt2.xml"))

        here = os.path.dirname(os.path.abspath(__file__))
        candidate_paths.append(os.path.join(here, "haarcascade_frontalface_alt2.xml"))

        if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
            candidate_paths.append(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_alt2.xml"))
            candidate_paths.append(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))

        for xml_path in candidate_paths:
            if os.path.isfile(xml_path):
                try:
                    with open(xml_path, "r", encoding="utf-8") as f:
                        _FACE_XML_CACHE = f.read()
                    return _FACE_XML_CACHE
                except Exception:
                    continue
        _FACE_XML_CACHE = ""
        return None


def _get_thread_face_cascade() -> Optional[cv2.CascadeClassifier]:
    clf = getattr(_TLS, "face_clf", None)
    if clf is not None:
        return clf
    if getattr(_TLS, "face_clf_failed", False):
        return None

    xml_data = _load_face_xml_string()
    if not xml_data:
        _TLS.face_clf_failed = True
        return None
    try:
        fs = cv2.FileStorage(xml_data, cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
        c = cv2.CascadeClassifier()
        if c.read(fs.getFirstTopLevelNode()) and not c.empty():
            _TLS.face_clf = c
            return c
    except Exception:
        pass
    _TLS.face_clf_failed = True
    return None


def clean_zero(val: float, eps: float = 0.049) -> float:
    return 0.0 if abs(val) < eps else float(val)


def is_unchanged_params(params: TransformParams) -> bool:
    return abs(params.angle_deg) < 0.05 and abs(params.v_tilt) < 0.05 and abs(params.h_tilt) < 0.05


# ---------------------------------------------------------------------------
# Color-Accurate Unicode Image I/O + Smart JPEG Quantization Matching
# ---------------------------------------------------------------------------

_SRGB_PROFILE = ImageCms.createProfile("sRGB")


def _convert_pil_to_srgb_for_display(pil_rgb: Image.Image, icc_bytes: Optional[bytes]) -> Image.Image:
    if not icc_bytes:
        return pil_rgb
    try:
        src_prof = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        desc = (ImageCms.getProfileDescription(src_prof) or "").lower()
        if "srgb" in desc and "p3" not in desc and "adobe" not in desc:
            return pil_rgb
        return ImageCms.profileToProfile(
            pil_rgb, src_prof, _SRGB_PROFILE, renderingIntent=ImageCms.Intent.PERCEPTUAL, outputMode="RGB"
        )
    except Exception:
        return pil_rgb


def load_fast_thumbnail(path: str, max_edge: int = 240) -> Optional[np.ndarray]:
    """
    Ultra-fast aspect-preserving BGR thumbnail loader using JPEG libjpeg-turbo draft() decoding.
    Preserves true portrait/landscape aspect ratio so filmstrip & 2x2 collages NEVER stretch!
    """
    try:
        with Image.open(path) as img:
            if img.format == "JPEG":
                try:
                    img.draft("RGB", (max_edge * 2, max_edge * 2))
                except Exception:
                    pass
            icc = img.info.get("icc_profile", None)
            exif_obj = img.getexif()
            orient = int(exif_obj.get(274, 1)) if exif_obj else 1
            if orient != 1:
                img = ImageOps.exif_transpose(img)
            img = img.convert("RGB") if img.mode != "RGB" else img
            w, h = img.size
            if max(w, h) > max_edge:
                scale = max_edge / float(max(w, h))
                img = img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.BILINEAR)
            if icc:
                img = _convert_pil_to_srgb_for_display(img, icc)
            return cv2.cvtColor(np.array(img, dtype=np.uint8), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def load_fast_square_thumbnail(path: str, size: int = 220) -> Optional[np.ndarray]:
    return load_fast_thumbnail(path, max_edge=size)


def inspect_photo_info(path: str) -> Dict[str, str]:
    """Fast header-only inspection of photo dimensions, file size, camera, ICC profile."""
    info: Dict[str, str] = {
        "filename": os.path.basename(path),
        "size_mb": "0 MB",
        "dimensions": "—",
        "camera": "—",
        "icc": "sRGB (Mặc định)",
    }
    try:
        sz = os.path.getsize(path)
        info["size_mb"] = f"{sz / (1024.0 * 1024.0):.2f} MB"
        with Image.open(path) as img:
            ex = img.getexif()
            orient = int(ex.get(274, 1)) if ex else 1
            w, h = img.size
            if orient in (5, 6, 7, 8):
                w, h = h, w
            info["dimensions"] = f"{w} × {h} px"
            make = str(ex.get(271, "")).strip() if ex else ""
            model = str(ex.get(272, "")).strip() if ex else ""
            cam = (f"{make} {model}").strip()
            if cam:
                info["camera"] = cam
            f35 = _extract_focal_35mm_from_exif(ex)
            info["focal"] = f"{f35:.0f}mm (EXIF 35mm)" if f35 else "Tự ước lượng AI"
            icc_bytes = img.info.get("icc_profile")
            if icc_bytes:
                try:
                    desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes)))
                    if desc:
                        info["icc"] = desc.strip()
                except Exception:
                    info["icc"] = f"ICC ({len(icc_bytes)} bytes)"
    except Exception:
        pass
    return info


def load_image_unicode(
    path: str,
    max_dim: Optional[int] = None,
    for_display_preview: bool = False,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Loads image safely with Unicode path support, capturing:
      - Exact original ICC Profile, raw EXIF bytes (MakerNotes), DPI
      - Exact original JPEG quantization tables & chroma subsampling (for Smart Size Matching!)
    """
    with Image.open(path) as img:
        orig_format = img.format or "JPEG"
        if max_dim is not None and orig_format == "JPEG":
            try:
                # 1/2 or 1/4 DCT fast decode directly in libjpeg-turbo (3x-5x faster on 42MP photos!)
                img.draft("RGB", (int(max_dim * 1.4), int(max_dim * 1.4)))
            except Exception:
                pass
        icc_profile = img.info.get("icc_profile", None)
        dpi = img.info.get("dpi", None)
        raw_exif = img.info.get("exif", None)

        # Capture original JPEG compression signature (qtables + subsampling)
        orig_qtables = None
        orig_subsampling = None
        if orig_format == "JPEG":
            try:
                qt = getattr(img, "quantization", None)
                if isinstance(qt, dict) and len(qt) > 0:
                    orig_qtables = {int(k): list(v) for k, v in qt.items()}
                samp = JpegImagePlugin.get_sampling(img)
                if samp in (0, 1, 2):
                    orig_subsampling = int(samp)
            except Exception:
                pass

        exif_obj = img.getexif()
        orientation = int(exif_obj.get(274, 1)) if exif_obj else 1

        if orientation != 1:
            img_transposed = ImageOps.exif_transpose(img)
        else:
            img_transposed = img

        orig_w, orig_h = img_transposed.size

        if max_dim is not None and max(orig_w, orig_h) > max_dim:
            scale = max_dim / float(max(orig_w, orig_h))
            new_w = max(1, int(round(orig_w * scale)))
            new_h = max(1, int(round(orig_h * scale)))
            img_transposed = img_transposed.resize((new_w, new_h), Image.Resampling.LANCZOS)

        img_rgb = img_transposed.convert("RGB") if img_transposed.mode != "RGB" else img_transposed

        if for_display_preview and icc_profile:
            img_rgb = _convert_pil_to_srgb_for_display(img_rgb, icc_profile)

        rgb_np = np.array(img_rgb, dtype=np.uint8)
        bgr_np = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2BGR)

        exif_bytes = None
        if orientation == 1 and raw_exif:
            exif_bytes = raw_exif
        elif exif_obj and len(exif_obj) > 0:
            try:
                exif_obj[274] = 1
                exif_bytes = exif_obj.tobytes()
            except Exception:
                exif_bytes = raw_exif

        focal_35mm = _extract_focal_35mm_from_exif(exif_obj)
        metadata = {
            "format": orig_format,
            "icc_profile": icc_profile,
            "exif_bytes": exif_bytes,
            "dpi": dpi,
            "orig_size": (orig_w, orig_h),
            "qtables": orig_qtables,
            "subsampling": orig_subsampling,
            "focal_35mm": focal_35mm,
        }
        return bgr_np, metadata


def save_image_unicode(
    bgr: np.ndarray,
    out_path: str,
    metadata: Optional[Dict[str, Any]] = None,
    jpg_mode: str = "smart_match",  # "smart_match", "exact_match", "high_94", "ultra_98", "max_100"
    keep_icc: bool = True,
    keep_exif: bool = True,
) -> None:
    """
    Saves BGR array verbatim (zero color conversion), re-attaching original ICC/EXIF/DPI.
    For JPEG: uses Smart Quantization Table Matching by default so file size stays ~1.1-1.25x
    of the original Lightroom/camera file instead of bloating 6x!
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)

    ext = os.path.splitext(out_path)[1].lower()
    save_kwargs: Dict[str, Any] = {}

    if metadata:
        if keep_icc and metadata.get("icc_profile"):
            save_kwargs["icc_profile"] = metadata["icc_profile"]
        if metadata.get("dpi"):
            save_kwargs["dpi"] = metadata["dpi"]
        if keep_exif and metadata.get("exif_bytes") and ext in (".jpg", ".jpeg", ".webp", ".tif", ".tiff"):
            save_kwargs["exif"] = metadata["exif_bytes"]

    if ext in (".jpg", ".jpeg"):
        qtables = metadata.get("qtables") if metadata else None
        orig_samp = metadata.get("subsampling") if metadata else None
        save_kwargs["optimize"] = True

        if jpg_mode == "exact_match" and qtables:
            save_kwargs["qtables"] = qtables
            save_kwargs["subsampling"] = orig_samp if orig_samp in (0, 1, 2) else 2
        elif jpg_mode == "smart_match" and qtables:
            # 0.85x original qtable step -> prevents 2nd-gen artifacting while keeping size ~1.15-1.25x original!
            qt_boost = {k: [max(1, min(255, int(round(v * 0.85)))) for v in vals] for k, vals in qtables.items()}
            save_kwargs["qtables"] = qt_boost
            save_kwargs["subsampling"] = orig_samp if orig_samp in (0, 1, 2) else 2
        elif jpg_mode == "exact_match":
            save_kwargs["quality"] = 88
            save_kwargs["subsampling"] = 2
        elif jpg_mode == "smart_match":
            save_kwargs["quality"] = 92
            save_kwargs["subsampling"] = 1
        elif jpg_mode == "high_94":
            save_kwargs["quality"] = 94
            save_kwargs["subsampling"] = 1  # 4:2:2
        elif jpg_mode == "ultra_98":
            save_kwargs["quality"] = 98
            save_kwargs["subsampling"] = 0  # 4:4:4
        else:  # "max_100"
            save_kwargs["quality"] = 100
            save_kwargs["subsampling"] = 0  # 4:4:4

        try:
            pil_img.save(out_path, format="JPEG", **save_kwargs)
        except Exception:
            # Fallback 1: Strip oversized >64KB camera MakerNotes EXIF while preserving ICC + qtables
            sk2 = dict(save_kwargs)
            sk2.pop("exif", None)
            try:
                pil_img.save(out_path, format="JPEG", **sk2)
            except Exception:
                # Fallback 2: Standard high-quality JPEG
                pil_img.save(out_path, format="JPEG", quality=94, subsampling=1, optimize=True)
    elif ext == ".png":
        save_kwargs["compress_level"] = 3
        pil_img.save(out_path, format="PNG", **save_kwargs)
    elif ext in (".tif", ".tiff"):
        save_kwargs["compression"] = "tiff_adobe_deflate"
        pil_img.save(out_path, format="TIFF", **save_kwargs)
    elif ext == ".webp":
        q_map = {"exact_match": 88, "smart_match": 92, "high_94": 95, "ultra_98": 98, "max_100": 100}
        q = q_map.get(jpg_mode, 92)
        save_kwargs["quality"] = q
        save_kwargs["lossless"] = (q >= 100)
        pil_img.save(out_path, format="WEBP", **save_kwargs)
    else:
        pil_img.save(out_path, **save_kwargs)


# ---------------------------------------------------------------------------
# Geometry: Homography & Exact Zero-Black-Border Inscribed Crop
# ---------------------------------------------------------------------------

def compute_homography(
    w: int,
    h: int,
    angle_deg: float = 0.0,
    v_tilt: float = 0.0,
    h_tilt: float = 0.0,
) -> np.ndarray:
    cx, cy = w / 2.0, h / 2.0
    rot_2x3 = cv2.getRotationMatrix2D((cx, cy), float(angle_deg), 1.0)
    H_rot = np.eye(3, dtype=np.float64)
    H_rot[:2, :] = rot_2x3

    v_strength = float(np.clip(v_tilt, -30.0, 30.0)) * 0.0085
    h_strength = float(np.clip(h_tilt, -30.0, 30.0)) * 0.0085
    if abs(v_strength) < 1e-6 and abs(h_strength) < 1e-6:
        return H_rot

    src_pts = np.array([[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]], dtype=np.float32)
    dst_pts = src_pts.copy()

    dx_v = v_strength * w * 0.5
    dst_pts[0, 0] -= dx_v
    dst_pts[1, 0] += dx_v
    dst_pts[2, 0] -= dx_v
    dst_pts[3, 0] += dx_v

    dy_h = h_strength * h * 0.5
    dst_pts[1, 1] -= dy_h
    dst_pts[2, 1] += dy_h
    dst_pts[0, 1] += dy_h
    dst_pts[3, 1] -= dy_h

    H_persp = cv2.getPerspectiveTransform(src_pts, dst_pts)
    return H_persp @ H_rot


def _transform_points(pts: np.ndarray, H: np.ndarray) -> np.ndarray:
    pts_h = np.hstack([pts, np.ones((pts.shape[0], 1), dtype=np.float64)])
    mapped = (H @ pts_h.T).T
    mapped[:, :2] /= mapped[:, 2:3]
    return mapped[:, :2]


def _quad_to_halfplanes(quad: np.ndarray, margin: float = 2.0) -> List[Tuple[float, float, float]]:
    area = 0.0
    n = len(quad)
    for i in range(n):
        x1, y1 = quad[i]
        x2, y2 = quad[(i + 1) % n]
        area += (x1 * y2 - x2 * y1)
    pts = quad if area > 0 else quad[::-1]
    cx, cy = np.mean(pts, axis=0)
    planes = []
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        nx, ny = dy / length, -dx / length
        c = nx * x1 + ny * y1
        if nx * cx + ny * cy > c:
            nx, ny, c = -nx, -ny, -c
        planes.append((nx, ny, c - margin))
    return planes


def _clip_polygon_halfplane(
    poly: List[Tuple[float, float]], a: float, b: float, c: float
) -> List[Tuple[float, float]]:
    if not poly:
        return []
    out = []
    n = len(poly)
    for i in range(n):
        p1 = poly[i]
        p2 = poly[(i + 1) % n]
        v1 = a * p1[0] + b * p1[1] - c
        v2 = a * p2[0] + b * p2[1] - c
        in1 = v1 <= 1e-9
        in2 = v2 <= 1e-9
        if in1 and in2:
            out.append(p2)
        elif in1 and not in2:
            t = v1 / (v1 - v2)
            out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])))
        elif not in1 and in2:
            t = v1 / (v1 - v2)
            out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])))
            out.append(p2)
    return out


def _feasible_origin_for_size(
    planes: List[Tuple[float, float, float]],
    bbox: Tuple[float, float, float, float],
    rect_w: float,
    rect_h: float,
) -> Optional[Tuple[float, float]]:
    min_x, min_y, max_x, max_y = bbox
    poly = [(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)]
    for a, b, c in planes:
        c_adj = c - max(a, 0.0) * rect_w - max(b, 0.0) * rect_h
        poly = _clip_polygon_halfplane(poly, a, b, c_adj)
        if not poly:
            return None
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _max_rect_for_aspect(
    planes: List[Tuple[float, float, float]],
    bbox: Tuple[float, float, float, float],
    aspect: float,
) -> Tuple[float, float, float, float]:
    min_x, min_y, max_x, max_y = bbox
    lo = 1.0
    hi = min(max_x - min_x, (max_y - min_y) * aspect)
    best_origin = None
    best_w = 0.0

    for _ in range(26):
        mid = 0.5 * (lo + hi)
        origin = _feasible_origin_for_size(planes, bbox, mid, mid / aspect)
        if origin is not None:
            best_w = mid
            best_origin = origin
            lo = mid
        else:
            hi = mid

    if best_origin is None:
        return (min_x, min_y, max_x, max_y)
    x1, y1 = best_origin
    return (x1, y1, x1 + best_w, y1 + best_w / aspect)


def compute_inscribed_crop(
    w: int,
    h: int,
    H: np.ndarray,
    crop_mode: str = "keep_aspect",
    margin: float = 2.0,
) -> Tuple[float, float, float, float]:
    corners = np.array([[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]], dtype=np.float64)
    warped = _transform_points(corners, H)

    min_x, min_y = float(np.min(warped[:, 0])), float(np.min(warped[:, 1]))
    max_x, max_y = float(np.max(warped[:, 0])), float(np.max(warped[:, 1]))
    bbox = (min_x, min_y, max_x, max_y)
    planes = _quad_to_halfplanes(warped, margin=margin)
    orig_aspect = float(w) / float(h)

    if crop_mode == "keep_aspect":
        return _max_rect_for_aspect(planes, bbox, orig_aspect)

    best_rect = _max_rect_for_aspect(planes, bbox, orig_aspect)
    best_area = (best_rect[2] - best_rect[0]) * (best_rect[3] - best_rect[1])
    best_ar = orig_aspect

    for ar in np.linspace(orig_aspect * 0.65, orig_aspect * 1.55, 19):
        rect = _max_rect_for_aspect(planes, bbox, float(ar))
        area = (rect[2] - rect[0]) * (rect[3] - rect[1])
        if area > best_area:
            best_area = area
            best_rect = rect
            best_ar = float(ar)

    step = orig_aspect * 0.05
    for _ in range(6):
        improved = False
        for ar in (best_ar - step, best_ar + step):
            if ar <= 0.1:
                continue
            rect = _max_rect_for_aspect(planes, bbox, float(ar))
            area = (rect[2] - rect[0]) * (rect[3] - rect[1])
            if area > best_area:
                best_area = area
                best_rect = rect
                best_ar = float(ar)
                improved = True
        if not improved:
            step *= 0.5
    return best_rect


# ---------------------------------------------------------------------------
# Pure Color-Neutral Transform Engine (GPU OpenCL + Zero Color Shift)
# ---------------------------------------------------------------------------

def _apply_mtf_luminance_recovery(wf: np.ndarray, strength: float = 0.08) -> np.ndarray:
    if strength <= 1e-4:
        return wf
    y = 0.114 * wf[:, :, 0] + 0.587 * wf[:, :, 1] + 0.299 * wf[:, :, 2]
    y_blur = cv2.GaussianBlur(y, (0, 0), sigmaX=0.70)
    detail = y - y_blur
    soft_mask = np.clip((np.abs(detail) - 2.0) / 3.5, 0.0, 1.0)
    ratio = 1.0 + (float(strength) * detail * soft_mask) / np.maximum(y, 12.0)
    ratio = np.clip(ratio, 0.92, 1.08)
    return wf * ratio[:, :, None]


def apply_transform(
    bgr: np.ndarray,
    angle_deg: float = 0.0,
    v_tilt: float = 0.0,
    h_tilt: float = 0.0,
    crop_mode: str = "keep_aspect",
    high_quality: bool = True,
    preserve_sharpness: bool = False,
    fast_interactive: bool = False,
    use_gpu: bool = False,
) -> Tuple[np.ndarray, Tuple[float, float, float, float], float]:
    h, w = bgr.shape[:2]
    if abs(angle_deg) < 0.05 and abs(v_tilt) < 0.05 and abs(h_tilt) < 0.05:
        return bgr.copy(), (0.0, 0.0, float(w), float(h)), 0.0

    H = compute_homography(w, h, angle_deg, v_tilt, h_tilt)
    margin = 3.0 if high_quality else 2.0
    x1, y1, x2, y2 = compute_inscribed_crop(w, h, H, crop_mode=crop_mode, margin=margin)

    out_w = max(16, int(math.floor(x2 - x1)))
    out_h = max(16, int(math.floor(y2 - y1)))

    T_shift = np.array([[1.0, 0.0, -x1], [0.0, 1.0, -y1], [0.0, 0.0, 1.0]], dtype=np.float64)
    H_final = T_shift @ H

    hw = _HW_PROFILE
    can_gpu = bool(use_gpu and hw is not None and hw.gpu_warp_ready)

    if fast_interactive:
        warped = cv2.warpPerspective(
            bgr, H_final, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )
    elif high_quality:
        warped = None
        if can_gpu:
            try:
                with _GPU_SEMAPHORE:
                    if hw.gpu_warp_dtype == "float32":
                        u_in = cv2.UMat(bgr.astype(np.float32))
                        u_out = cv2.warpPerspective(
                            u_in, H_final, (out_w, out_h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
                        )
                        wf = u_out.get()
                        if preserve_sharpness:
                            wf = _apply_mtf_luminance_recovery(wf, strength=0.08)
                        warped = np.clip(np.rint(wf), 0.0, 255.0).astype(np.uint8)
                    else:
                        u_in = cv2.UMat(bgr)
                        u_out = cv2.warpPerspective(
                            u_in, H_final, (out_w, out_h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
                        )
                        w_u8 = u_out.get()
                        if preserve_sharpness:
                            wf = _apply_mtf_luminance_recovery(w_u8.astype(np.float32), strength=0.08)
                            warped = np.clip(np.rint(wf), 0.0, 255.0).astype(np.uint8)
                        else:
                            warped = w_u8
            except Exception:
                warped = None

        if warped is None:
            wf = cv2.warpPerspective(
                bgr.astype(np.float32), H_final, (out_w, out_h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
            )
            if preserve_sharpness:
                wf = _apply_mtf_luminance_recovery(wf, strength=0.08)
            warped = np.clip(np.rint(wf), 0.0, 255.0).astype(np.uint8)
    else:
        warped = cv2.warpPerspective(
            bgr, H_final, (out_w, out_h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE
        )

    orig_area = float(w * h)
    corners = np.array([[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]], dtype=np.float64)
    w_corners = _transform_points(corners, H)
    quad_area = 0.5 * abs(
        np.dot(w_corners[:, 0], np.roll(w_corners[:, 1], -1))
        - np.dot(w_corners[:, 1], np.roll(w_corners[:, 0], -1))
    )
    crop_area = float(out_w * out_h)
    loss_pct = max(0.0, min(95.0, (1.0 - crop_area / max(quad_area, orig_area, 1.0)) * 100.0))
    return warped, (x1, y1, x2, y2), loss_pct


# ---------------------------------------------------------------------------
# Face, Shoulder & 4-Edge Subject Protection (Safe-Framing)
# ---------------------------------------------------------------------------

def _get_thread_yunet_detector():
    det = getattr(_TLS, "yunet_det", None)
    if det is not None:
        return det
    if getattr(_TLS, "yunet_failed", False):
        return None
    if not is_ai_model_ready("yunet_face") or not hasattr(cv2, "FaceDetectorYN"):
        _TLS.yunet_failed = True
        return None
    try:
        model_p = get_ai_model_path("yunet_face")
        det = cv2.FaceDetectorYN.create(model_p, "", (640, 640), 0.62, 0.35, 300)
        _TLS.yunet_det = det
        return det
    except Exception:
        _TLS.yunet_failed = True
        return None


def detect_faces_norm(bgr: np.ndarray) -> List[Tuple[float, float, float, float]]:
    h, w = bgr.shape[:2]
    if max(w, h) > 640:
        scale = 640.0 / max(w, h)
        small = cv2.resize(bgr, (max(32, int(w * scale)), max(32, int(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        small = bgr
    sh, sw = small.shape[:2]

    # 1. Primary: OpenCV YuNet Neural Face AI (handles tilted heads, side profiles, wedding crowds!)
    yn = _get_thread_yunet_detector()
    if yn is not None:
        try:
            yn.setInputSize((sw, sh))
            _, raw_faces = yn.detect(small)
            if raw_faces is not None and len(raw_faces) > 0:
                out_f = []
                for row in raw_faces:
                    fx, fy, fw, fh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                    if fw >= 14.0 and fh >= 14.0:
                        out_f.append((
                            max(0.0, fx / sw),
                            max(0.0, fy / sh),
                            min(1.0, fw / sw),
                            min(1.0, fh / sh),
                        ))
                return out_f
            return []
        except Exception:
            pass

    # 2. Fallback: Thread-safe Haar Cascade XML
    clf = _get_thread_face_cascade()
    if clf is None:
        return []
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    min_face = max(22, int(min(sh, sw) * 0.035))
    faces = clf.detectMultiScale(gray, scaleFactor=1.10, minNeighbors=5, minSize=(min_face, min_face))
    return [(fx / sw, fy / sh, fw / sw, fh / sh) for (fx, fy, fw, fh) in faces]


def compute_edge_subject_risk(bgr: np.ndarray) -> Dict[str, float]:
    h, w = bgr.shape[:2]
    scale = min(1.0, 400.0 / float(max(w, h)))
    sw, sh = max(64, int(w * scale)), max(64, int(h * scale))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)

    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1].astype(np.float32) / 255.0
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_mag = np.clip(np.hypot(gx, gy) / 140.0, 0.0, 1.0)

    ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    skin = (cv2.inRange(ycrcb, (45, 133, 77), (245, 175, 127)) > 0).astype(np.float32)
    sal = np.clip(0.55 * edge_mag + 0.35 * sat + 0.70 * skin, 0.0, 1.0)

    bx = max(4, int(sw * 0.055))
    by = max(4, int(sh * 0.055))
    mean_sal = max(0.12, float(np.mean(sal)))

    def _strip_risk(strip: np.ndarray, skin_strip: np.ndarray) -> float:
        p85 = float(np.percentile(strip, 85))
        skin_ratio = float(np.mean(skin_strip))
        rel = p85 / mean_sal
        risk = max(0.0, (rel - 1.15) * 0.45) + min(0.85, skin_ratio * 4.5)
        return float(np.clip(risk, 0.0, 1.0))

    return {
        "left": _strip_risk(sal[by:sh-by, :bx], skin[by:sh-by, :bx]),
        "right": _strip_risk(sal[by:sh-by, sw-bx:], skin[by:sh-by, sw-bx:]),
        "top": _strip_risk(sal[:by, bx:sw-bx], skin[:by, bx:sw-bx]),
        "bottom": _strip_risk(sal[sh-by:, bx:sw-bx], skin[sh-by:, bx:sw-bx]),
    }


def _compute_crop_loss_and_edge_cuts(
    w: int, h: int, angle_deg: float, v_tilt: float, h_tilt: float, crop_mode: str = "keep_aspect"
) -> Tuple[float, Dict[str, float]]:
    if abs(angle_deg) < 0.05 and abs(v_tilt) < 0.05 and abs(h_tilt) < 0.05:
        return 0.0, {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
    H = compute_homography(w, h, angle_deg, v_tilt, h_tilt)
    x1, y1, x2, y2 = compute_inscribed_crop(w, h, H, crop_mode=crop_mode, margin=2.0)
    crop_area = max(1.0, (x2 - x1) * (y2 - y1))
    loss_pct = max(0.0, min(95.0, (1.0 - crop_area / float(w * h)) * 100.0))

    try:
        H_inv = np.linalg.inv(H)
        c_pts = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float64)
        orig_pts = _transform_points(c_pts, H_inv)
        cut_l = max(0.0, float(np.max(orig_pts[[0, 3], 0])) / w)
        cut_r = max(0.0, (w - float(np.min(orig_pts[[1, 2], 0]))) / w)
        cut_t = max(0.0, float(np.max(orig_pts[[0, 1], 1])) / h)
        cut_b = max(0.0, (h - float(np.min(orig_pts[[2, 3], 1]))) / h)
    except Exception:
        cut_l = max(0.0, x1 / w)
        cut_r = max(0.0, (w - x2) / w)
        cut_t = max(0.0, y1 / h)
        cut_b = max(0.0, (h - y2) / h)

    return loss_pct, {"left": cut_l, "right": cut_r, "top": cut_t, "bottom": cut_b}


def check_face_safe_crop(
    w: int,
    h: int,
    faces_norm: List[Tuple[float, float, float, float]],
    angle_deg: float,
    v_tilt: float,
    h_tilt: float,
    crop_mode: str = "keep_aspect",
    edge_risk: Optional[Dict[str, float]] = None,
) -> Tuple[bool, str, int]:
    if abs(angle_deg) < 0.05 and abs(v_tilt) < 0.05 and abs(h_tilt) < 0.05:
        return False, "", 0

    H = compute_homography(w, h, angle_deg, v_tilt, h_tilt)
    x1, y1, x2, y2 = compute_inscribed_crop(w, h, H, crop_mode=crop_mode, margin=2.0)

    clipped_top = 0
    clipped_side = 0
    clipped_body = 0

    for (fxn, fyn, fwn, fhn) in (faces_norm or []):
        fx, fy, fw, fh = fxn * w, fyn * h, fwn * w, fhn * h
        head_top = max(0.0, fy - 0.58 * fh)
        head_bot = min(float(h), fy + 1.05 * fh)
        head_left = max(0.0, fx - 0.18 * fw)
        head_right = min(float(w), fx + 1.18 * fw)

        orig_safe_top = fy > 0.005 * h
        orig_safe_left = fx > 0.005 * w
        orig_safe_right = (fx + fw) < 0.995 * w

        pts_head = np.array([
            [head_left, head_top], [head_right, head_top],
            [head_right, head_bot], [head_left, head_bot],
        ], dtype=np.float64)
        m_head = _transform_points(pts_head, H)

        if orig_safe_top and float(np.min(m_head[:, 1])) < y1 + 2.0:
            clipped_top += 1
        elif (orig_safe_left and float(np.min(m_head[:, 0])) < x1 + 2.0) or (orig_safe_right and float(np.max(m_head[:, 0])) > x2 - 2.0):
            clipped_side += 1
        else:
            sh_left = fx - 0.85 * fw
            sh_right = fx + 1.85 * fw
            sh_top = fy + 1.05 * fh
            sh_bot = min(float(h), fy + 3.20 * fh)
            if sh_left > 0.008 * w and sh_right < 0.992 * w and sh_top < 0.95 * h:
                pts_sh = np.array([
                    [sh_left, sh_top], [sh_right, sh_top],
                    [sh_right, sh_bot], [sh_left, sh_bot],
                ], dtype=np.float64)
                m_sh = _transform_points(pts_sh, H)
                if float(np.min(m_sh[:, 0])) < x1 + 2.0 or float(np.max(m_sh[:, 0])) > x2 - 2.0:
                    clipped_body += 1

    edge_hit = False
    if edge_risk:
        _, cuts = _compute_crop_loss_and_edge_cuts(w, h, angle_deg, v_tilt, h_tilt, crop_mode)
        for side, cut_depth in cuts.items():
            r = edge_risk.get(side, 0.0)
            max_safe_cut = 0.036 - 0.018 * r
            if r >= 0.42 and cut_depth > max_safe_cut:
                edge_hit = True
                break

    total = clipped_top + clipped_side + clipped_body
    if total == 0 and not edge_hit:
        return False, "", 0
    if clipped_top > 0:
        msg = f"Cảnh báo: Khung cắt có thể chạm đỉnh đầu ({total} người) — hãy kiểm tra lại!"
    elif clipped_side > 0:
        msg = f"Cảnh báo: Khung cắt sát mép khuôn mặt ({total} người) — nên kiểm tra lại!"
    elif clipped_body > 0:
        msg = f"Cảnh báo: Khung cắt có thể lẹm vai/tay áo ({clipped_body} người đứng rìa)!"
    else:
        msg = "Cảnh báo: Khung cắt ăn sâu vào chủ thể/chữ sát mép ảnh!"
    return True, msg, max(1, total)


# ---------------------------------------------------------------------------
# AI Vision V4/V5 Core (Bokeh-Aware 3-Scale + Gradient Gravity + Projective VP)
# ---------------------------------------------------------------------------

def _build_foreground_suppression_map(proxy: np.ndarray, faces_norm: List[Tuple[float, float, float, float]]) -> np.ndarray:
    ph, pw = proxy.shape[:2]
    scale = min(1.0, 260.0 / float(max(pw, ph)))
    mw, mh = max(32, int(pw * scale)), max(32, int(ph * scale))
    small = cv2.resize(proxy, (mw, mh), interpolation=cv2.INTER_AREA)

    wmap = np.ones((mh, mw), dtype=np.float32)
    wmap[: int(mh * 0.42), :] *= 1.22
    wmap[:, : int(mw * 0.22)] *= 1.18
    wmap[:, int(mw * 0.78) :] *= 1.18

    ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    skin_mask = cv2.inRange(ycrcb, (45, 133, 77), (245, 175, 127))
    skin_mask = cv2.dilate(skin_mask, np.ones((7, 7), np.uint8), iterations=1)
    wmap[skin_mask > 0] *= 0.35

    for (fx, fy, fw, fh) in faces_norm:
        x1 = max(0, int((fx - 1.15 * fw) * mw))
        x2 = min(mw, int((fx + 2.15 * fw) * mw))
        y1 = max(0, int((fy - 0.30 * fh) * mh))
        y2 = min(mh, int((fy + 5.80 * fh) * mh))
        wmap[y1:y2, x1:x2] *= 0.18

    return np.clip(wmap, 0.12, 1.35)


def _compute_coherence_map(gray_f: np.ndarray) -> np.ndarray:
    sh, sw = gray_f.shape[:2]
    scale = min(1.0, 280.0 / float(max(sh, sw)))
    small = cv2.resize(gray_f, (max(32, int(sw * scale)), max(32, int(sh * scale))), interpolation=cv2.INTER_AREA)
    gx = cv2.Sobel(small, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(small, cv2.CV_32F, 0, 1, ksize=3)
    jxx = cv2.GaussianBlur(gx * gx, (9, 9), 2.0)
    jyy = cv2.GaussianBlur(gy * gy, (9, 9), 2.0)
    jxy = cv2.GaussianBlur(gx * gy, (9, 9), 2.0)
    num = np.sqrt((jxx - jyy) ** 2 + 4.0 * jxy * jxy)
    den = jxx + jyy + 1e-4
    return np.clip(num / den, 0.0, 1.0)


def _estimate_gradient_gravity_prior(
    l_eq: np.ndarray,
    fg_map: np.ndarray,
    coh_map: np.ndarray,
    search_limit: float,
) -> Tuple[float, float]:
    h, w = l_eq.shape[:2]
    scale = min(1.0, 360.0 / float(max(w, h)))
    sw, sh = max(48, int(w * scale)), max(48, int(h * scale))
    small = cv2.resize(l_eq, (sw, sh), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (3, 3), 0.8)

    gx = cv2.Scharr(small, cv2.CV_32F, 1, 0)
    gy = cv2.Scharr(small, cv2.CV_32F, 0, 1)
    mag = np.hypot(gx, gy)
    mag[:3, :] = 0; mag[-3:, :] = 0; mag[:, :3] = 0; mag[:, -3:] = 0
    thresh = float(np.percentile(mag, 72))
    valid = mag > max(thresh, 18.0)
    if np.sum(valid) < 80:
        return 0.0, 0.0

    fg_s = cv2.resize(fg_map, (sw, sh), interpolation=cv2.INTER_LINEAR)
    coh_s = cv2.resize(coh_map, (sw, sh), interpolation=cv2.INTER_LINEAR)
    pix_w = mag * fg_s * (coh_s ** 2)

    v_mask = valid & (np.abs(gx) > np.abs(gy) * 2.5)
    h_mask = valid & (np.abs(gy) > np.abs(gx) * 2.5)

    bins = np.linspace(-search_limit, search_limit, int(search_limit * 20) + 1)
    hist = np.zeros(len(bins) - 1, dtype=np.float64)

    if np.any(v_mask):
        va = np.degrees(np.arctan(gy[v_mask] / (gx[v_mask] + 1e-9)))
        vw = pix_w[v_mask] * 1.35
        in_rng = np.abs(va) <= search_limit
        if np.any(in_rng):
            hv, _ = np.histogram(va[in_rng], bins=bins, weights=vw[in_rng])
            hist += hv

    if np.any(h_mask):
        ha = np.degrees(np.arctan(-gx[h_mask] / (gy[h_mask] + 1e-9)))
        hw = pix_w[h_mask] * 0.85
        in_rng = np.abs(ha) <= search_limit
        if np.any(in_rng):
            hh, _ = np.histogram(ha[in_rng], bins=bins, weights=hw[in_rng])
            hist += hh

    total_h = float(np.sum(hist))
    if total_h < 1e-6:
        return 0.0, 0.0

    k = np.arange(-12, 13)
    kern = np.exp(-(k * k) / (2.0 * 4.5 * 4.5))
    kern /= np.sum(kern)
    smooth = np.convolve(hist, kern, mode="same")

    peak_idx = int(np.argmax(smooth))
    centers = 0.5 * (bins[:-1] + bins[1:])
    peak_angle = float(centers[peak_idx])
    in_peak = np.abs(centers - peak_angle) <= 1.0
    peak_ratio = float(np.sum(hist[in_peak]) / total_h)
    strength = float(np.clip((peak_ratio - 0.16) / 0.42, 0.0, 1.0))
    return peak_angle, strength


def _merge_collinear_segments(
    segs: List[Tuple[float, float, float, float, float, float, float]],
    is_vertical: bool,
    pw: int,
    ph: int,
) -> List[Tuple[float, float, float, float, float, float, float]]:
    if len(segs) < 2:
        return segs

    order = sorted(range(len(segs)), key=lambda i: -segs[i][5])
    used = [False] * len(segs)
    merged_out = []
    perp_tol = max(7.0, 0.009 * min(pw, ph))
    gap_tol = max(45.0, 0.15 * max(pw, ph))

    for i in order:
        if used[i]:
            continue
        used[i] = True
        x1, y1, x2, y2, ang, length, wmul = segs[i]
        dx, dy = x2 - x1, y2 - y1
        ln = max(math.hypot(dx, dy), 1e-6)
        ux, uy = dx / ln, dy / ln
        t_min, t_max = 0.0, ln
        total_len = ln
        sum_wmul = wmul * ln
        pts_x = [x1, x2]
        pts_y = [y1, y2]

        for j in order:
            if used[j]:
                continue
            bx1, by1, bx2, by2, bang, blen, bwmul = segs[j]
            if abs(bang - ang) > 1.35:
                continue
            d1 = abs(-(bx1 - x1) * uy + (by1 - y1) * ux)
            d2 = abs(-(bx2 - x1) * uy + (by2 - y1) * ux)
            if max(d1, d2) > perp_tol:
                continue
            tb1 = (bx1 - x1) * ux + (by1 - y1) * uy
            tb2 = (bx2 - x1) * ux + (by2 - y1) * uy
            lo_b, hi_b = min(tb1, tb2), max(tb1, tb2)
            if hi_b < t_min - gap_tol or lo_b > t_max + gap_tol:
                continue
            used[j] = True
            t_min = min(t_min, lo_b)
            t_max = max(t_max, hi_b)
            total_len += blen
            sum_wmul += bwmul * blen
            pts_x.extend([bx1, bx2])
            pts_y.extend([by1, by2])

        if len(pts_x) > 2:
            nx1 = x1 + t_min * ux
            ny1 = y1 + t_min * uy
            nx2 = x1 + t_max * ux
            ny2 = y1 + t_max * uy
            px = np.array(pts_x, dtype=np.float64)
            py = np.array(pts_y, dtype=np.float64)
            mx_p, my_p = np.mean(px), np.mean(py)
            cov = np.cov(px - mx_p, py - my_p)
            _, evecs = np.linalg.eigh(cov)
            v_main = evecs[:, 1]
            if is_vertical:
                if v_main[1] < 0:
                    v_main = -v_main
                new_ang = math.degrees(math.atan2(-v_main[0], v_main[1]))
            else:
                if v_main[0] < 0:
                    v_main = -v_main
                new_ang = math.degrees(math.atan2(v_main[1], v_main[0]))
            span_len = math.hypot(nx2 - nx1, ny2 - ny1)
            eff_len = max(total_len, span_len * 0.85)
            merged_out.append((nx1, ny1, nx2, ny2, new_ang, eff_len, sum_wmul / max(total_len, 1e-6)))
        else:
            merged_out.append((x1, y1, x2, y2, ang, length, wmul))

    return merged_out


def _extract_bokeh_aware_segments_v4(
    proxy: np.ndarray, min_len: float, sensitivity: str = "medium"
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    ph, pw = proxy.shape[:2]
    lab = cv2.cvtColor(proxy, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, _ = cv2.split(lab)

    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    l_blur = cv2.GaussianBlur(l_eq, (3, 3), 0.65)
    coh_map = _compute_coherence_map(l_eq.astype(np.float32))

    lsd_main = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    lsd_fast = cv2.createLineSegmentDetector(cv2.LSD_REFINE_NONE)
    all_segs = []

    raw_1 = lsd_main.detect(l_blur)[0]
    if raw_1 is not None and len(raw_1) > 0:
        all_segs.append(np.asarray(raw_1, dtype=np.float64).reshape(-1, 4))

    for s_pyr in (0.58, 0.30):
        sw, sh = max(64, int(pw * s_pyr)), max(64, int(ph * s_pyr))
        l_s = cv2.resize(l_eq, (sw, sh), interpolation=cv2.INTER_AREA)
        l_s = cv2.GaussianBlur(l_s, (3, 3), 0.55)
        raw_s = lsd_fast.detect(l_s)[0]
        if raw_s is not None and len(raw_s) > 0:
            all_segs.append(np.asarray(raw_s, dtype=np.float64).reshape(-1, 4) / s_pyr)

    if sensitivity in ("medium", "high"):
        s_a = 0.65
        a_s = cv2.resize(a_ch, (max(64, int(pw * s_a)), max(64, int(ph * s_a))), interpolation=cv2.INTER_AREA)
        a_s = cv2.GaussianBlur(a_s, (3, 3), 0.7)
        raw_a = lsd_fast.detect(a_s)[0]
        if raw_a is not None and len(raw_a) > 0:
            all_segs.append(np.asarray(raw_a, dtype=np.float64).reshape(-1, 4) / s_a)

    med = float(np.median(l_blur))
    low_t = int(max(15, 0.55 * med))
    high_t = int(min(240, max(low_t + 30, 1.35 * med)))
    edges = cv2.Canny(l_blur, low_t, high_t, apertureSize=3)
    hough_thresh = 40 if sensitivity == "high" else (52 if sensitivity == "medium" else 68)
    max_gap = 16 if sensitivity == "high" else 11
    h_lines = cv2.HoughLinesP(
        edges, rho=1.0, theta=np.pi / 360.0, threshold=hough_thresh,
        minLineLength=max(16.0, min_len * 1.15), maxLineGap=max_gap,
    )
    if h_lines is not None and len(h_lines) > 0:
        all_segs.append(np.asarray(h_lines, dtype=np.float64).reshape(-1, 4))

    if not all_segs:
        return np.zeros((0, 4), dtype=np.float64), l_eq, coh_map

    merged = np.vstack(all_segs)
    lengths = np.hypot(merged[:, 2] - merged[:, 0], merged[:, 3] - merged[:, 1])
    merged = merged[lengths >= min_len]
    if len(merged) == 0:
        return merged, l_eq, coh_map

    lengths = np.hypot(merged[:, 2] - merged[:, 0], merged[:, 3] - merged[:, 1])
    merged = merged[np.argsort(-lengths)]

    kept = []
    seen = set()
    for seg in merged:
        x1, y1, x2, y2 = seg
        mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        key = (int(mx / max(10.0, pw * 0.014)), int(my / max(10.0, ph * 0.014)), int(ang / 2.5))
        if key in seen:
            continue
        seen.add(key)
        kept.append(seg)
        if len(kept) >= 560:
            break

    return np.array(kept, dtype=np.float64), l_eq, coh_map


def _weighted_gaussian_mode_angle(
    angles: np.ndarray, weights: np.ndarray, sigma: float = 0.48
) -> Tuple[float, np.ndarray, float]:
    if len(angles) == 0:
        return 0.0, np.zeros(0, dtype=bool), 0.0

    lo, hi = float(np.min(angles)), float(np.max(angles))
    grid = np.linspace(lo, hi, max(61, int((hi - lo) * 10) + 1))
    diff = angles[:, None] - grid[None, :]
    inv_2s2 = 1.0 / (2.0 * sigma * sigma)
    scores = np.sum(weights[:, None] * np.exp(-(diff * diff) * inv_2s2), axis=0)
    best_center = float(grid[int(np.argmax(scores))])

    fine_grid = np.linspace(best_center - 0.4, best_center + 0.4, 41)
    f_diff = angles[:, None] - fine_grid[None, :]
    f_scores = np.sum(weights[:, None] * np.exp(-(f_diff * f_diff) * inv_2s2), axis=0)
    best_center = float(fine_grid[int(np.argmax(f_scores))])

    inliers = np.abs(angles - best_center) <= (sigma * 2.1)
    if not np.any(inliers):
        return 0.0, inliers, 0.0

    iw = weights[inliers]
    est = float(np.sum(angles[inliers] * iw) / np.sum(iw))
    ratio = float(np.sum(iw) / max(float(np.sum(weights)), 1e-9))
    return est, inliers, ratio


def _projective_zenith_vp_regression(
    x_norms: np.ndarray,
    angles: np.ndarray,
    weights: np.ndarray,
    prior_angle: float = 0.0,
    prior_strength: float = 0.0,
    inlier_thresh: float = 0.88,
) -> Tuple[float, float, np.ndarray, float]:
    n = len(angles)
    if n < 2:
        return (float(angles[0]) if n == 1 else 0.0), 0.0, np.ones(n, dtype=bool), (1.0 if n == 1 else 0.0)

    order = np.argsort(-weights)
    top_k = order[:min(n, 45)]

    mode_a, _, _ = _weighted_gaussian_mode_angle(angles, weights, sigma=0.50)
    diff0 = np.abs(angles - mode_a)
    best_score = float(np.sum(weights[diff0 <= inlier_thresh] * np.exp(-(diff0[diff0 <= inlier_thresh] ** 2) / (2 * 0.52**2))))
    if prior_strength > 0.25:
        best_score *= (1.0 + 0.14 * prior_strength * math.exp(-((mode_a - prior_angle) ** 2) / 2.5))
    best_roll = mode_a
    best_slope = 0.0

    for idx_i in range(len(top_k)):
        i = top_k[idx_i]
        for idx_j in range(idx_i + 1, len(top_k)):
            j = top_k[idx_j]
            dx = x_norms[j] - x_norms[i]
            if abs(dx) < 0.35:
                continue
            slope = (angles[j] - angles[i]) / dx
            if abs(slope) > 8.5:
                continue
            roll = angles[i] - slope * x_norms[i]
            if abs(roll) > 15.0:
                continue
            pred = roll + slope * x_norms
            err = np.abs(angles - pred)
            m = err <= inlier_thresh
            if not np.any(m):
                continue
            score = float(np.sum(weights[m] * np.exp(-(err[m] ** 2) / (2 * 0.52**2))))
            if prior_strength > 0.25:
                score *= (1.0 + 0.14 * prior_strength * math.exp(-((roll - prior_angle) ** 2) / 2.5))
            if abs(slope) > 0.4:
                score *= 0.96
            if score > best_score:
                best_score = score
                best_roll = float(roll)
                best_slope = float(slope)

    pred = best_roll + best_slope * x_norms
    inliers = np.abs(angles - pred) <= (inlier_thresh * 1.25)
    if np.sum(inliers) >= 2:
        xi = x_norms[inliers]
        yi = angles[inliers]
        wi = weights[inliers]
        has_left = np.any(xi < -0.15)
        has_right = np.any(xi > 0.15)
        span = float(np.max(xi) - np.min(xi))

        if has_left and has_right and span >= 0.50:
            s00 = float(np.sum(wi))
            s01 = float(np.sum(wi * xi))
            s11 = float(np.sum(wi * xi * xi))
            t0 = float(np.sum(wi * yi))
            t1 = float(np.sum(wi * xi * yi))
            det = s00 * s11 - s01 * s01
            if abs(det) > 1e-8:
                best_roll = (s11 * t0 - s01 * t1) / det
                best_slope = (s00 * t1 - s01 * t0) / det
        else:
            best_slope = 0.0
            best_roll = float(np.sum(yi * wi) / np.sum(wi))

    inlier_ratio = float(np.sum(weights[inliers]) / max(float(np.sum(weights)), 1e-9))
    return float(best_roll), float(best_slope), inliers, inlier_ratio


# ---------------------------------------------------------------------------
# Optional Online AI Boost (Google Gemini Vision API)
# ---------------------------------------------------------------------------

def _parse_json_from_llm(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


GEMINI_ONLINE_MODELS: List[Tuple[str, str]] = [
    ("gemini-2.5-pro",        "Gemini 2.5 Pro — Siêu chính xác ★"),
    ("gemini-2.5-flash",      "Gemini 2.5 Flash — Nhanh & chuẩn"),
    ("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite — Tiết kiệm"),
]


def _normalize_gemini_model_id(model: str) -> str:
    raw = str(model or "gemini-2.5-pro").strip()
    if " — " in raw:
        raw = raw.split(" — ", 1)[0].strip()
    if raw.startswith("models/"):
        raw = raw[7:].strip()
    return raw or "gemini-2.5-pro"


def test_gemini_api_key(api_key: str, model: str = "gemini-2.5-pro") -> Tuple[bool, str]:
    if not api_key or not api_key.strip():
        return False, "Chưa nhập Gemini API Key."
    m_id = _normalize_gemini_model_id(model)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_id}:generateContent?key={api_key.strip()}"
    payload = {
        "contents": [{"parts": [{"text": "Reply with only OK"}]}],
        "generationConfig": {"maxOutputTokens": 12, "temperature": 0.0},
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=14) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if "candidates" in body:
                ms = int((time.perf_counter() - t0) * 1000)
                return True, f"Kết nối thành công tới {m_id} ({ms} ms)! Gemini AI Online Pro đã sẵn sàng."
            return False, "Phản hồi không hợp lệ từ Gemini API."
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="ignore")[:240]
        if e.code == 400 and "API_KEY_INVALID" in err_msg:
            return False, "API Key không hợp lệ — hãy kiểm tra lại key lấy từ aistudio.google.com."
        if e.code == 429:
            return False, f"Model {m_id} đang chạm giới hạn tốc độ (HTTP 429). Bạn có thể chuyển sang gemini-2.5-flash."
        return False, f"Lỗi HTTP {e.code} ({m_id}): {err_msg}"
    except Exception as e:
        return False, f"Không thể kết nối mạng: {e}"


def query_online_ai_refine(
    proxy_bgr: np.ndarray,
    cv_angle: float,
    cv_v_tilt: float,
    cv_conf: float,
    mode: str,
    api_key: str,
    model: str = "gemini-2.5-pro",
    auto_keystone: bool = False,
    faces_norm: Optional[List[Tuple[float, float, float, float]]] = None,
    max_angle_limit: float = 5.0,
) -> Optional[Dict[str, Any]]:
    """
    Gemini AI Vision Pro Straightening Engine:
      - Sends crisp 1280px Q=88 image + scene context, face edge-proximity telemetry & offline GeoCalib baseline
      - Returns precise 3-axis geometry (roll, vertical keystone, horizontal perspective) + anchor feature + Vietnamese reason
      - Automatic smart retry & graceful fallback (gemini-2.5-pro -> gemini-2.5-flash) on HTTP 429/500/503!
    """
    if not api_key or not api_key.strip():
        return None
    h, w = proxy_bgr.shape[:2]
    cap_dim = 1280
    if max(w, h) > cap_dim:
        s = float(cap_dim) / float(max(w, h))
        thumb = cv2.resize(proxy_bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    else:
        thumb = proxy_bgr
    ok_enc, buf = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok_enc:
        return None
    b64_img = base64.b64encode(buf.tobytes()).decode("ascii")

    mode_norm = normalize_scene_mode(mode)
    mode_desc = {
        "wedding":    f"Wedding Photojournalism (protect faces/heads/veils/dresses; ignore draped curtains & leaning guests; max roll ±{max_angle_limit:.1f}°)",
        "event":      f"Event / Stage / Architectural Backdrop (align stage pillars, LED screens, doorframes cleanly; max roll ±{max_angle_limit:.1f}°)",
        "graduation": f"Graduation Group Photo (strictly protect people at left/right/top edges; minimal crop loss; max roll ±{max_angle_limit:.1f}°)",
    }.get(mode_norm, f"Studio Photo Straightening (max roll ±{max_angle_limit:.1f}°)")

    n_faces = len(faces_norm or [])
    near_edge_faces = 0
    for fx, fy, fw, fh in (faces_norm or []):
        if fx < 0.09 or (fx + fw) > 0.91 or fy < 0.08:
            near_edge_faces += 1

    keystone_rule = (
        "Vertical keystone & subtle horizontal perspective ARE enabled (v_tilt/h_tilt in -10..+10; use 0 if unnecessary)."
        if auto_keystone else
        "Keystone is OFF — set recommended_v_tilt=0.0 and recommended_h_tilt=0.0 unless critical."
    )

    prompt = (
        "You are a Master Wedding & Architectural Photo Straightening Vision AI (CNT Tilt Pro).\n"
        f"Scene Profile: {mode_desc}\n"
        f"Image: {w}x{h} ({'Portrait' if h > w else 'Landscape'}), detected_faces={n_faces} (near_edges={near_edge_faces}).\n"
        f"Offline GeoCalib+CV Baseline: roll_angle={cv_angle:+.2f} deg "
        f"(SIGN CONVENTION: POSITIVE angle rotates image COUNTER-CLOCKWISE to fix a clockwise tilt; "
        f"NEGATIVE angle rotates image CLOCKWISE to fix a counter-clockwise tilt), "
        f"v_tilt={cv_v_tilt:+.2f}, offline_confidence={cv_conf:.2f}.\n"
        f"{keystone_rule}\n"
        "TASK:\n"
        "1. Identify true gravity verticals (wall edges, door/window frames, pillars, backdrop edges, table legs) "
        "or true horizontal references (horizon, stage floor, backdrop top bar). Ignore curved curtains, diagonal stairs, tilted heads, or foreground people.\n"
        "2. Verify if the offline GeoCalib angle is accurate or wrong (especially wrong sign or over-rotation!). "
        "If the photo is already level (< 0.30 deg) or is an intentional Dutch-angle artistic shot, set should_straighten=false.\n"
        "3. Return ONLY strict JSON:\n"
        '{"should_straighten": true/false, "use_cv_angle": true/false, '
        '"recommended_angle_deg": float, "recommended_v_tilt": float, "recommended_h_tilt": float, '
        '"anchor_feature": "short Vietnamese anchor name e.g. Cột tường / Khung backdrop / Chân trời", '
        '"confidence": float_0_to_1, "reason_vi": "1 câu giải thích ngắn gọn, dễ hiểu bằng tiếng Việt"}'
    )

    primary_model = _normalize_gemini_model_id(model)
    fallback_chain = [primary_model]
    if primary_model != "gemini-2.5-flash":
        fallback_chain.append("gemini-2.5-flash")

    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}]}],
        "generationConfig": {
            "temperature": 0.08,
            "maxOutputTokens": 380,
            "responseMimeType": "application/json",
        },
    }
    raw_payload = json.dumps(payload).encode("utf-8")

    for m_idx, m_try in enumerate(fallback_chain):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_try}:generateContent?key={api_key.strip()}"
        max_attempts = 2 if m_idx == 0 else 1
        for attempt in range(max_attempts):
            req = urllib.request.Request(
                url, data=raw_payload, headers={"Content-Type": "application/json"}, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=22) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                    cand = (body.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    text = "".join(str(pt.get("text", "")) for pt in parts if isinstance(pt, dict))
                    parsed = _parse_json_from_llm(text)
                    if isinstance(parsed, dict):
                        parsed["_model_used"] = m_try
                        return parsed
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(0.8 * (attempt + 1))
                    continue
                break
            except Exception:
                time.sleep(0.5)
                continue
    return None


# ---------------------------------------------------------------------------
# Main Analysis Pipeline V5 (Safe-Framing + Bokeh AI + Hard Crop Cap)
# ---------------------------------------------------------------------------

def _normalize_sensitivity(sens: str) -> str:
    """Normalizes 2-option ('strict' / 'thorough') and legacy 3-option ('low'/'medium'/'high')."""
    s = str(sens or "strict").strip().lower()
    if s in ("strict", "low"):
        return "strict"
    return "thorough"


def analyze_image(
    bgr: np.ndarray,
    mode: str = "wedding",
    sensitivity: str = "strict",
    auto_keystone: bool = False,
    crop_mode: str = "keep_aspect",
    detect_faces: bool = True,
    face_safe_backoff: bool = True,
    max_crop_loss_pct: float = 8.0,
    online_ai: bool = False,
    api_key: str = "",
    online_model: str = "gemini-2.5-pro",
    online_strategy: str = "all",  # "all" (every photo via Gemini Pro) or "smart" (escalate uncertain/skipped photos)
    ai_engine: str = "ultra",   # "ultra" (512px+EXIF+Flip-TTA+2-Pass), "balanced"/"auto" (384px+EXIF), "cv_fast"
    focal_35mm: Optional[float] = None,
    min_angle_deg: float = 0.35,
    max_angle_safe: float = 4.5,
    max_angle_arch: float = 8.5,
) -> AnalysisResult:
    res = AnalysisResult()
    if focal_35mm is not None and 10.0 <= float(focal_35mm) <= 600.0:
        res.focal_35mm = round(float(focal_35mm), 1)

    mode_norm = normalize_scene_mode(mode)
    sens_norm = _normalize_sensitivity(sensitivity)
    # Map 2-option sensitivity cleanly into internal CV parameters
    cv_sens = "low" if sens_norm == "strict" else "high"
    is_ultra = (ai_engine == "ultra")
    h, w = bgr.shape[:2]

    # Ultra Deep Scan uses higher 1200px proxy so thin architectural lines & far faces stay crisp
    proxy_cap = 1200 if is_ultra else 920
    max_edge = max(w, h)
    if max_edge > proxy_cap:
        scale = float(proxy_cap) / float(max_edge)
        proxy = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        proxy = bgr
    ph, pw = proxy.shape[:2]

    faces = detect_faces_norm(proxy) if detect_faces else []
    res.faces_norm = faces
    fg_map = _build_foreground_suppression_map(proxy, faces)
    fh_m, fw_m = fg_map.shape[:2]
    edge_risk = compute_edge_subject_risk(proxy) if detect_faces else None

    len_factor = 0.036 if sens_norm == "strict" else 0.020
    min_len = max(16.0, len_factor * min(pw, ph))
    segments_4, l_eq, coh_map = _extract_bokeh_aware_segments_v4(proxy, min_len=min_len, sensitivity=cv_sens)
    ch, cw = coh_map.shape[:2]

    if mode_norm == "event":
        search_limit = 11.5 if sens_norm == "strict" else 14.0
        max_allowed_angle = 5.0 if sens_norm == "strict" else 7.0
    elif mode_norm == "graduation":
        search_limit = 9.0 if sens_norm == "strict" else 11.5
        max_allowed_angle = 3.5 if sens_norm == "strict" else 5.0
    else:  # wedding
        search_limit = 8.5 if sens_norm == "strict" else 10.5
        max_allowed_angle = 3.2 if sens_norm == "strict" else max_angle_safe

    prior_angle, prior_strength = _estimate_gradient_gravity_prior(l_eq, fg_map, coh_map, search_limit=search_limit)

    raw_v, raw_h = [], []
    total_diag_weight, total_vh_weight = 0.0, 0.0

    for seg in segments_4:
        x1, y1, x2, y2 = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
        length = math.hypot(x2 - x1, y2 - y1)
        if length < min_len:
            continue
        mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        if mx < 0.008 * pw or mx > 0.992 * pw or my < 0.008 * ph or my > 0.992 * ph:
            continue

        c_sum, fg_sum = 0.0, 0.0
        for t in (0.25, 0.50, 0.75):
            px_t = x1 + t * (x2 - x1)
            py_t = y1 + t * (y2 - y1)
            c_sum += float(coh_map[int(np.clip(py_t / ph * (ch - 1), 0, ch - 1)), int(np.clip(px_t / pw * (cw - 1), 0, cw - 1))])
            fg_sum += float(fg_map[int(np.clip(py_t / ph * (fh_m - 1), 0, fh_m - 1)), int(np.clip(px_t / pw * (fw_m - 1), 0, fw_m - 1))])

        w_mult = (0.18 + 1.15 * ((c_sum / 3.0) ** 1.4)) * (fg_sum / 3.0)

        vx1, vy1, vx2, vy2 = (x2, y2, x1, y1) if y2 < y1 else (x1, y1, x2, y2)
        v_angle = math.degrees(math.atan2(-(vx2 - vx1), vy2 - vy1))
        hx1, hy1, hx2, hy2 = (x2, y2, x1, y1) if x2 < x1 else (x1, y1, x2, y2)
        h_angle = math.degrees(math.atan2(hy2 - hy1, hx2 - hx1))

        base_w = ((length / float(min(pw, ph))) ** 1.55) * w_mult
        if abs(v_angle) <= search_limit:
            raw_v.append((vx1, vy1, vx2, vy2, v_angle, length, w_mult))
            total_vh_weight += base_w
        elif abs(h_angle) <= search_limit:
            raw_h.append((hx1, hy1, hx2, hy2, h_angle, length, w_mult))
            total_vh_weight += base_w
        else:
            total_diag_weight += base_w

    merged_v = _merge_collinear_segments(raw_v, is_vertical=True, pw=pw, ph=ph)
    merged_h = _merge_collinear_segments(raw_h, is_vertical=False, pw=pw, ph=ph)

    v_segments = [
        (x1 / pw, y1 / ph, x2 / pw, y2 / ph, (0.5 * (x1 + x2) - 0.5 * pw) / (0.5 * pw), ang, ((eff_len / float(min(pw, ph))) ** 1.60) * wmul)
        for (x1, y1, x2, y2, ang, eff_len, wmul) in merged_v
    ]
    h_segments = [
        (x1 / pw, y1 / ph, x2 / pw, y2 / ph, ang, ((eff_len / float(min(pw, ph))) ** 1.60) * wmul)
        for (x1, y1, x2, y2, ang, eff_len, wmul) in merged_h
    ]

    v_roll, v_slope, v_inliers, v_inlier_ratio, v_total_w = 0.0, 0.0, np.zeros(0, dtype=bool), 0.0, 0.0
    if len(v_segments) >= 2:
        v_x = np.array([s[4] for s in v_segments], dtype=np.float64)
        v_a = np.array([s[5] for s in v_segments], dtype=np.float64)
        v_w = np.array([s[6] for s in v_segments], dtype=np.float64)
        v_total_w = float(np.sum(v_w))
        if auto_keystone and len(v_segments) >= 4:
            v_roll, v_slope, v_inliers, v_inlier_ratio = _projective_zenith_vp_regression(
                v_x, v_a, v_w, prior_angle=prior_angle, prior_strength=prior_strength
            )
        else:
            v_roll, v_inliers, v_inlier_ratio = _weighted_gaussian_mode_angle(v_a, v_w)

    h_roll, h_inliers, h_inlier_ratio, h_total_w = 0.0, np.zeros(0, dtype=bool), 0.0, 0.0
    if len(h_segments) >= 2:
        h_a = np.array([s[4] for s in h_segments], dtype=np.float64)
        h_w = np.array([s[5] for s in h_segments], dtype=np.float64)
        h_total_w = float(np.sum(h_w))
        h_roll, h_inliers, h_inlier_ratio = _weighted_gaussian_mode_angle(h_a, h_w)

    for idx, s in enumerate(v_segments[:130]):
        res.vertical_lines.append((s[0], s[1], s[2], s[3], bool(v_inliers[idx]) if idx < len(v_inliers) else False))
    for idx, s in enumerate(h_segments[:80]):
        res.horizontal_lines.append((s[0], s[1], s[2], s[3], bool(h_inliers[idx]) if idx < len(h_inliers) else False))

    v_conf = v_inlier_ratio * min(1.0, float(np.sum(v_inliers)) / 4.0) if len(v_inliers) > 0 else 0.0
    h_conf = h_inlier_ratio * min(1.0, float(np.sum(h_inliers)) / 3.0) if len(h_inliers) > 0 else 0.0
    v_score = v_total_w * v_inlier_ratio * 1.50
    h_score = h_total_w * h_inlier_ratio * 0.82

    final_angle, confidence, used_bokeh_fallback = 0.0, 0.0, False
    if v_score > 0 and h_score > 0:
        if abs(v_roll - h_roll) <= 2.2:
            final_angle = (v_roll * v_score + h_roll * h_score) / (v_score + h_score)
            confidence = min(1.0, max(v_conf, h_conf) * 1.15)
        elif v_score >= h_score * 0.80 and v_conf >= 0.40:
            final_angle, confidence = v_roll, v_conf * 0.92
        elif h_score > v_score * 1.8 and h_conf >= 0.50:
            final_angle, confidence = h_roll, h_conf * 0.85
        elif prior_strength >= 0.35 and abs(v_roll - prior_angle) < abs(h_roll - prior_angle):
            final_angle, confidence = v_roll, max(v_conf, prior_strength * 0.75)
        elif prior_strength >= 0.35:
            final_angle, confidence = h_roll, max(h_conf, prior_strength * 0.75)
        else:
            final_angle = v_roll if v_score >= h_score else h_roll
            confidence = max(v_conf, h_conf) * 0.55
    elif v_score > 0:
        final_angle, confidence = v_roll, v_conf
    elif h_score > 0:
        final_angle, confidence = h_roll, h_conf
    elif prior_strength >= 0.55:
        final_angle, confidence, used_bokeh_fallback = prior_angle, prior_strength * 0.82, True

    if not used_bokeh_fallback and prior_strength >= 0.35:
        if abs(final_angle - prior_angle) <= 1.2:
            confidence = min(1.0, confidence + 0.14 * prior_strength)
            final_angle = final_angle * 0.88 + prior_angle * 0.12
        elif confidence < 0.48 and prior_strength >= 0.65:
            confidence *= 0.82

    # Anti-Curtain Keystone Gate
    detected_v_tilt = 0.0
    if auto_keystone and len(v_segments) >= 6 and int(np.sum(v_inliers)) >= 6:
        long_l, long_r, resids = 0, 0, []
        for idx, s in enumerate(v_segments):
            if idx < len(v_inliers) and v_inliers[idx]:
                if abs(s[3] - s[1]) >= 0.14:
                    if s[4] < -0.15:
                        long_l += 1
                    elif s[4] > 0.15:
                        long_r += 1
                resids.append(abs(s[5] - (v_roll + v_slope * s[4])))
        mean_resid = float(np.mean(resids)) if resids else 9.9
        is_event = (mode_norm == "event")
        is_rigid = (long_l >= 2 and long_r >= 2 and mean_resid <= (0.62 if is_event else 0.48))
        min_slope = 0.78 if is_event else (1.20 if sens_norm == "strict" else 0.90)
        min_vconf = 0.50 if is_event else (0.66 if sens_norm == "strict" else 0.55)
        if is_rigid and abs(v_slope) >= min_slope and v_conf >= min_vconf:
            aspect = float(pw) / float(ph)
            raw_vtilt = -math.tan(math.radians(v_slope)) / (0.0085 * max(aspect, 0.4))
            if is_event:
                damp = 0.68 if sens_norm == "strict" else 0.80
                max_vt = 6.0 if sens_norm == "strict" else 9.0
            else:
                damp = 0.48 if sens_norm == "strict" else 0.64
                max_vt = 2.8 if sens_norm == "strict" else 4.8
            detected_v_tilt = float(np.clip(raw_vtilt * damp, -max_vt, max_vt))
            if abs(detected_v_tilt) < 0.85:
                detected_v_tilt = 0.0

    diag_ratio = total_diag_weight / max(total_diag_weight + total_vh_weight, 1e-9)
    max_diag_ratio = (0.64 if sens_norm == "strict" else 0.82) + (0.06 if mode_norm == "event" else 0.0)
    min_conf = (0.46 if sens_norm == "strict" else 0.28) - (0.05 if mode_norm == "event" else 0.0)

    offline_skip_reason = ""
    if not used_bokeh_fallback and (len(v_segments) + len(h_segments) < 3):
        offline_skip_reason = "Quá ít đường thẳng kiến trúc tin cậy — giữ nguyên 100% ảnh gốc."
    elif not used_bokeh_fallback and diag_ratio > max_diag_ratio:
        offline_skip_reason = f"Cảnh nhiều đường xiên/hoa lá ({int(diag_ratio*100)}%) — Cổng An Toàn tự giữ nguyên."
    elif confidence < min_conf:
        offline_skip_reason = f"Độ tin cậy thấp ({int(confidence*100)}%) — Cổng An Toàn tự giữ nguyên."

    # --- GeoCalib (ECCV 2024) Deep Neural Gravity + EXIF Focal + Flip-TTA + 2-Pass Fusion ---
    gc_note = ""
    if ai_engine != "cv_fast" and _GEOCALIB_RUNNER.is_ready():
        scan_q = "ultra" if is_ultra else "balanced"
        gc = _GEOCALIB_RUNNER.predict(proxy, scan_quality=scan_q, focal_35mm=focal_35mm)
        if gc is not None:
            gc_ang = float(gc["angle_deg"])
            gc_pitch = float(gc["pitch_deg"])
            gc_vfov = float(gc["vfov_deg"])
            gc_conf = float(gc["confidence"])
            gc_asym = float(gc.get("asym_deg", 0.0))
            gc_p2 = float(gc.get("pass2_delta", 0.0))
            res.pitch_deg = round(gc_pitch, 2)
            res.vfov_deg = round(gc_vfov, 1)
            res.asym_deg = round(gc_asym, 2)
            res.pass2_delta = round(gc_p2, 2)

            min_gc_conf = 0.42 if sens_norm == "strict" else 0.26
            max_gc_asym = 0.90 if sens_norm == "strict" else 1.45
            cv_reliable = (not offline_skip_reason) and (confidence >= 0.45) and (len(v_segments) + len(h_segments) >= 4)

            if is_ultra and gc_asym > max_gc_asym and not cv_reliable:
                # Mirror Flip-TTA caught an asymmetric / ambiguous scene -> Safety Gate protects original!
                offline_skip_reason = f"Lật gương AI chênh {gc_asym:.2f}° (bố cục mập mờ) — tự giữ nguyên ảnh gốc."
                confidence = min(confidence, gc_conf * 0.65)
            elif gc_conf >= min_gc_conf:
                exif_tag = f" • EXIF {focal_35mm:.0f}mm" if (focal_35mm is not None and focal_35mm > 0) else f" • vFoV {gc_vfov:.0f}°"
                ultra_tag = f" • Gương ±{gc_asym:.2f}°" if is_ultra else ""
                p2_tag = f" • V2 {gc_p2:+.2f}°" if (is_ultra and abs(gc_p2) >= 0.02) else ""
                mode_lbl = "GeoCalib Siêu kỹ" if is_ultra else "GeoCalib Chuẩn"

                if cv_reliable and abs(final_angle - gc_ang) <= 1.25:
                    w_gc = 0.68 if (is_ultra or gc_conf >= confidence) else 0.52
                    final_angle = final_angle * (1.0 - w_gc) + gc_ang * w_gc
                    confidence = min(1.0, max(confidence, gc_conf) * 1.08)
                    res.engine_used = "geocalib_fusion"
                    gc_note = f" [{mode_lbl} + CV{exif_tag}{ultra_tag}{p2_tag}]"
                else:
                    final_angle = gc_ang
                    confidence = gc_conf
                    offline_skip_reason = ""
                    res.engine_used = "geocalib_ai"
                    gc_note = f" [{mode_lbl} • Pitch {gc_pitch:+.1f}°{exif_tag}{ultra_tag}{p2_tag}]"

                if auto_keystone and abs(gc_pitch) >= (1.5 if mode_norm == "event" else 2.1):
                    raw_vt = float(gc["v_tilt_raw"])
                    if mode_norm == "event":
                        damp = 0.68 if sens_norm == "strict" else 0.82
                        max_vt = 6.2 if sens_norm == "strict" else 9.5
                    else:
                        damp = 0.48 if sens_norm == "strict" else 0.64
                        max_vt = 2.8 if sens_norm == "strict" else 4.8
                    vt_gc = float(np.clip(raw_vt * damp, -max_vt, max_vt))
                    detected_v_tilt = vt_gc if abs(vt_gc) >= 0.80 else 0.0

    detected_h_tilt = 0.0
    online_note = gc_note
    need_online_call = False
    if online_ai and api_key.strip():
        if str(online_strategy or "all").lower() == "smart":
            # Smart Pro Escalation: only query Gemini on low-confidence, skipped, or larger-angle frames
            need_online_call = bool(offline_skip_reason) or (confidence < 0.74) or (abs(final_angle) >= 2.2)
        else:
            need_online_call = True

    if need_online_call:
        ai_json = query_online_ai_refine(
            proxy,
            final_angle,
            detected_v_tilt,
            confidence,
            mode,
            api_key,
            online_model,
            auto_keystone=auto_keystone,
            faces_norm=faces,
            max_angle_limit=max_allowed_angle,
        )
        if ai_json is not None:
            res.engine_used = "hybrid_online"
            m_used = str(ai_json.get("_model_used") or _normalize_gemini_model_id(online_model))
            res.online_model_used = m_used
            res.online_anchor = str(ai_json.get("anchor_feature") or "").strip()
            should_fix = bool(ai_json.get("should_straighten", True))
            ai_reason = str(ai_json.get("reason_vi", "")).strip()
            ai_conf = float(np.clip(float(ai_json.get("confidence", 0.80)), 0.0, 1.0))
            short_m = "Gemini Pro" if "pro" in m_used.lower() else "Gemini Flash"
            if not should_fix:
                res.detected_angle = clean_zero(round(final_angle, 2), 0.01)
                res.detected_v_tilt = clean_zero(round(detected_v_tilt, 2), 0.01)
                res.detected_h_tilt = 0.0
                res.confidence = round(ai_conf, 3)
                res.status = "skipped"
                res.reason = f"[{short_m}] Giữ nguyên: {ai_reason or 'Ảnh đã thẳng hoặc không cần xoay.'}"
                return res
            else:
                rec_ang = float(np.clip(float(ai_json.get("recommended_angle_deg", final_angle)), -max_allowed_angle, max_allowed_angle))
                if not (bool(ai_json.get("use_cv_angle", True)) and not offline_skip_reason):
                    final_angle = rec_ang
                else:
                    # Blend slightly if both agree on sign & are within 0.8 deg
                    if (final_angle * rec_ang > 0) and abs(final_angle - rec_ang) <= 0.85:
                        final_angle = 0.65 * final_angle + 0.35 * rec_ang
                if auto_keystone:
                    max_vt = 9.5 if mode_norm == "event" else 5.0
                    detected_v_tilt = float(np.clip(float(ai_json.get("recommended_v_tilt", detected_v_tilt)), -max_vt, max_vt))
                    raw_ht = float(ai_json.get("recommended_h_tilt", 0.0))
                    detected_h_tilt = float(np.clip(raw_ht, -6.0, 6.0)) if abs(raw_ht) >= 0.9 else 0.0
                confidence = max(confidence, ai_conf)
                offline_skip_reason = ""
                anc_tag = f" ({res.online_anchor})" if res.online_anchor else ""
                online_note = f" [{short_m}{anc_tag}: {ai_reason}]" if ai_reason else f" [{short_m}{anc_tag}]"

    res.detected_angle = clean_zero(round(final_angle, 2), 0.01)
    res.detected_v_tilt = clean_zero(round(detected_v_tilt, 2), 0.01)
    res.detected_h_tilt = clean_zero(round(detected_h_tilt, 2), 0.01)
    res.confidence = round(float(np.clip(confidence, 0.0, 1.0)), 3)

    if offline_skip_reason:
        res.status = "skipped"
        res.reason = offline_skip_reason
        return res
    if abs(res.detected_angle) > max_allowed_angle:
        res.status = "skipped"
        res.reason = f"Góc nghiêng ({res.detected_angle:+.2f}°) vượt ngưỡng an toàn (±{max_allowed_angle:.1f}°) — giữ nguyên."
        return res
    if abs(res.detected_angle) < min_angle_deg and abs(res.detected_v_tilt) < 0.85:
        res.status = "skipped"
        res.reason = f"Ảnh đã thẳng sẵn (lệch {res.detected_angle:+.2f}°) — giữ nguyên 100% file gốc."
        return res

    applied_angle = 0.0 if abs(res.detected_angle) < 0.12 else res.detected_angle
    applied_v_tilt = res.detected_v_tilt
    applied_h_tilt = res.detected_h_tilt

    # Hard Max-Crop-Loss Cap
    dampened_by_cap = False
    cap_pct = float(max(3.0, min(30.0, max_crop_loss_pct)))
    cur_loss, _ = _compute_crop_loss_and_edge_cuts(pw, ph, applied_angle, applied_v_tilt, 0.0, crop_mode=crop_mode)
    if cur_loss > cap_pct:
        if abs(applied_v_tilt) > 0.1:
            lo_v, hi_v, best_v = 0.0, 1.0, 0.0
            for _ in range(9):
                mid_v = 0.5 * (lo_v + hi_v)
                l_m, _ = _compute_crop_loss_and_edge_cuts(pw, ph, applied_angle, applied_v_tilt * mid_v, 0.0, crop_mode=crop_mode)
                if l_m <= cap_pct:
                    best_v, lo_v = mid_v, mid_v
                else:
                    hi_v = mid_v
            applied_v_tilt = clean_zero(round(applied_v_tilt * best_v, 2), 0.25)
            cur_loss, _ = _compute_crop_loss_and_edge_cuts(pw, ph, applied_angle, applied_v_tilt, 0.0, crop_mode=crop_mode)
            dampened_by_cap = True
        if cur_loss > cap_pct:
            lo_a, hi_a, best_a = 0.0, 1.0, 0.0
            for _ in range(10):
                mid_a = 0.5 * (lo_a + hi_a)
                l_m, _ = _compute_crop_loss_and_edge_cuts(pw, ph, applied_angle * mid_a, applied_v_tilt * mid_a, 0.0, crop_mode=crop_mode)
                if l_m <= cap_pct:
                    best_a, lo_a = mid_a, mid_a
                else:
                    hi_a = mid_a
            applied_angle = clean_zero(round(applied_angle * best_a, 2), 0.10)
            applied_v_tilt = clean_zero(round(applied_v_tilt * best_a, 2), 0.25)
            dampened_by_cap = True

    # Full-Body + Edge-Subject Safe Crop Guard
    if detect_faces:
        warn, msg, _ = check_face_safe_crop(pw, ph, faces, applied_angle, applied_v_tilt, 0.0, crop_mode=crop_mode, edge_risk=edge_risk)
        if warn and face_safe_backoff:
            lo, hi, best_s = 0.0, 1.0, 0.0
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                w_m, _, _ = check_face_safe_crop(pw, ph, faces, applied_angle * mid, applied_v_tilt * mid, 0.0, crop_mode=crop_mode, edge_risk=edge_risk)
                if not w_m:
                    best_s, lo = mid, mid
                else:
                    hi = mid
            applied_angle = clean_zero(round(applied_angle * best_s, 2), 0.10)
            applied_v_tilt = clean_zero(round(applied_v_tilt * best_s, 2), 0.25)
            if abs(applied_angle) < min_angle_deg and abs(applied_v_tilt) < 0.85:
                res.status = "warning"
                res.applied_angle, res.applied_v_tilt = 0.0, 0.0
                res.face_warning = True
                res.face_warning_msg = "Đã tự giữ nguyên ảnh gốc để không lẹm chủ thể / mép ảnh."
                res.reason = res.face_warning_msg
                return res
            else:
                res.face_warning = True
                res.face_warning_msg = f"Đã tự giảm góc xuống {applied_angle:+.2f}° để bảo vệ chủ thể sát mép."
        elif warn:
            res.face_warning = True
            res.face_warning_msg = msg

    res.applied_angle = clean_zero(applied_angle, 0.05)
    res.applied_v_tilt = clean_zero(applied_v_tilt, 0.05)
    res.applied_h_tilt = clean_zero(applied_h_tilt, 0.05)
    final_loss, _ = _compute_crop_loss_and_edge_cuts(pw, ph, res.applied_angle, res.applied_v_tilt, res.applied_h_tilt, crop_mode=crop_mode)
    res.crop_loss_pct = round(final_loss, 1)
    if dampened_by_cap and not res.face_warning:
        online_note += f" [Hãm trần {cap_pct:.0f}%]"

    n_v_in = sum(1 for l in res.vertical_lines if l[4])
    n_h_in = sum(1 for l in res.horizontal_lines if l[4])
    bokeh_tag = " [Bokeh AI]" if used_bokeh_fallback else ""

    if res.face_warning:
        res.status = "warning"
        res.reason = res.face_warning_msg + online_note
    else:
        res.status = "straightened"
        vt_txt = f" | Đổ dọc: {res.applied_v_tilt:+.1f}" if abs(res.applied_v_tilt) >= 0.5 else ""
        res.reason = (
            f"Đã cân thẳng{bokeh_tag}: Xoay {res.applied_angle:+.2f}°{vt_txt} "
            f"(Tin cậy {int(res.confidence*100)}%, bám {n_v_in} dọc / {n_h_in} ngang, hao {res.crop_loss_pct:.1f}%)"
            + online_note
        )
    return res


# ---------------------------------------------------------------------------
# Overlay Drawing
# ---------------------------------------------------------------------------

def draw_overlay(
    bgr: np.ndarray,
    analysis: Optional[AnalysisResult] = None,
    show_grid: bool = True,
    show_lines: bool = True,
    show_faces: bool = True,
) -> np.ndarray:
    out = bgr.copy()
    h, w = out.shape[:2]

    if show_grid:
        overlay = out.copy()
        for i in range(1, 4):
            x = int(w * i / 4.0)
            y = int(h * i / 4.0)
            cv2.line(overlay, (x, 0), (x, h), (180, 215, 255), 1, cv2.LINE_AA)
            cv2.line(overlay, (0, y), (w, y), (180, 215, 255), 1, cv2.LINE_AA)
        out = cv2.addWeighted(overlay, 0.24, out, 0.76, 0)

    if analysis and show_lines:
        thickness = max(1, int(round(min(w, h) / 480.0)))
        line_layer = out.copy()
        for (x1, y1, x2, y2, is_in) in analysis.vertical_lines:
            if not is_in:
                cv2.line(line_layer, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (70, 145, 155), 1, cv2.LINE_AA)
        for (x1, y1, x2, y2, is_in) in analysis.horizontal_lines:
            if not is_in:
                cv2.line(line_layer, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (115, 125, 85), 1, cv2.LINE_AA)
        out = cv2.addWeighted(line_layer, 0.38, out, 0.62, 0)

        for (x1, y1, x2, y2, is_in) in analysis.vertical_lines:
            if is_in:
                cv2.line(out, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (50, 255, 225), thickness + 1, cv2.LINE_AA)
        for (x1, y1, x2, y2, is_in) in analysis.horizontal_lines:
            if is_in:
                cv2.line(out, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (255, 210, 60), thickness + 1, cv2.LINE_AA)

    if analysis and show_faces and analysis.faces_norm:
        for (fx, fy, fw, fh) in analysis.faces_norm:
            x1, y1 = int(fx * w), int(max(0.0, fy - 0.50 * fh) * h)
            x2, y2 = int((fx + fw) * w), int((fy + fh) * h)
            color = (0, 185, 255) if analysis.face_warning else (120, 220, 255)
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2, cv2.LINE_AA)

    return out



# ---------------------------------------------------------------------------
# Ultra-Fast Transparent PNG Logo Watermark Compositor (Zero Color Shift!)
# ---------------------------------------------------------------------------

class WatermarkRenderer:
    """
    Pre-decodes a transparent PNG logo ONCE per batch and caches resized BGRA variants
    by target width so compositing onto 800+ 42MP photos takes < 3ms per photo!
    """
    def __init__(self, cfg: Optional[WatermarkConfig]):
        self.cfg = cfg
        self.logo_bgra: Optional[np.ndarray] = None
        self._resized_cache: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
        self._lock = threading.Lock()
        if cfg and cfg.enabled and cfg.logo_path and os.path.isfile(cfg.logo_path):
            self.logo_bgra = self._load_logo_bgra(cfg.logo_path)

    @property
    def active(self) -> bool:
        return self.logo_bgra is not None and self.cfg is not None and self.cfg.enabled

    @staticmethod
    def _load_logo_bgra(path: str) -> Optional[np.ndarray]:
        try:
            with Image.open(path) as im:
                rgba = im.convert("RGBA")
                # Trim fully transparent excess borders so positioning/margins are exact!
                bbox = rgba.getbbox()
                if bbox:
                    rgba = rgba.crop(bbox)
                arr = np.array(rgba, dtype=np.uint8)
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA)
        except Exception:
            return None

    def _get_scaled_logo(self, target_w: int) -> Tuple[np.ndarray, np.ndarray]:
        target_w = max(16, int(target_w))
        with self._lock:
            cached = self._resized_cache.get(target_w)
            if cached is not None:
                return cached
        lh, lw = self.logo_bgra.shape[:2]
        scale = target_w / float(lw)
        target_h = max(8, int(round(lh * scale)))
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LANCZOS4
        resized = cv2.resize(self.logo_bgra, (target_w, target_h), interpolation=interp)
        bgr = resized[:, :, :3].astype(np.float32)
        op = float(np.clip(self.cfg.opacity_pct, 5.0, 100.0)) / 100.0
        alpha = (resized[:, :, 3:4].astype(np.float32) / 255.0) * op
        with self._lock:
            self._resized_cache[target_w] = (bgr, alpha)
        return bgr, alpha

    def apply(self, bgr: np.ndarray) -> np.ndarray:
        """Composites logo directly on ROI slice -> untouched pixels outside logo stay 100% bit-identical!"""
        if not self.active:
            return bgr
        h, w = bgr.shape[:2]
        short_edge = min(w, h)
        size_frac = float(np.clip(self.cfg.size_pct, 3.0, 60.0)) / 100.0
        margin_frac = float(np.clip(self.cfg.margin_pct, 0.0, 15.0)) / 100.0

        target_w = max(24, int(round(short_edge * size_frac)))
        # Never exceed 85% of image width
        target_w = min(target_w, int(w * 0.85))
        logo_bgr, logo_alpha = self._get_scaled_logo(target_w)
        lh, lw = logo_bgr.shape[:2]
        if lh > int(h * 0.85):
            # Re-scale if logo is very tall
            target_w = max(16, int(target_w * (h * 0.85) / float(lh)))
            logo_bgr, logo_alpha = self._get_scaled_logo(target_w)
            lh, lw = logo_bgr.shape[:2]

        pad = int(round(short_edge * margin_frac))
        pos = self.cfg.position

        if pos == "bottom_left":
            x1, y1 = pad, h - lh - pad
        elif pos == "top_left":
            x1, y1 = pad, pad
        elif pos == "top_right":
            x1, y1 = w - lw - pad, pad
        elif pos == "bottom_center":
            x1, y1 = (w - lw) // 2, h - lh - pad
        elif pos == "center":
            x1, y1 = (w - lw) // 2, (h - lh) // 2
        else:  # bottom_right
            x1, y1 = w - lw - pad, h - lh - pad

        x1 = max(0, min(w - lw, x1))
        y1 = max(0, min(h - lh, y1))
        x2, y2 = x1 + lw, y1 + lh

        out = bgr.copy()
        roi = out[y1:y2, x1:x2].astype(np.float32)
        blended = roi * (1.0 - logo_alpha) + logo_bgr * logo_alpha
        out[y1:y2, x1:x2] = np.clip(np.rint(blended), 0.0, 255.0).astype(np.uint8)
        return out


# ---------------------------------------------------------------------------
# Pause / Resume / Instant-Cancel Batch Export Engine
# ---------------------------------------------------------------------------

def _wait_if_paused(pause_event: Optional[threading.Event], cancel_event: Optional[threading.Event]) -> bool:
    """Blocks smoothly while paused (pause_event is cleared); returns True if cancelled."""
    if pause_event is None:
        return bool(cancel_event is not None and cancel_event.is_set())
    while not pause_event.is_set():
        if cancel_event is not None and cancel_event.is_set():
            return True
        time.sleep(0.06)
    return bool(cancel_event is not None and cancel_event.is_set())


def export_single_file(
    src_path: str,
    out_dir: str,
    params: TransformParams,
    jpg_mode: str = "smart_match",
    keep_icc: bool = True,
    keep_exif: bool = True,
    copy_if_unchanged: bool = True,
    preserve_sharpness: bool = False,
    output_format: str = "same",
    use_gpu: bool = False,
    watermark_renderer: Optional[WatermarkRenderer] = None,
    pause_event: Optional[threading.Event] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[str, str, bool, str]:
    if _wait_if_paused(pause_event, cancel_event):
        return src_path, "", False, "Đã hủy"

    base_name = os.path.basename(src_path)
    stem, _ = os.path.splitext(base_name)
    out_name = (stem + ".png") if output_format == "png" else ((stem + ".tif") if output_format == "tiff" else base_name)
    out_path = os.path.join(out_dir, out_name)

    try:
        os.makedirs(out_dir, exist_ok=True)
        unchanged = is_unchanged_params(params)
        has_wm = bool(watermark_renderer is not None and watermark_renderer.active)

        if unchanged and copy_if_unchanged and output_format == "same" and not has_wm:
            shutil.copy2(src_path, out_path)
            return src_path, out_path, True, "Copy thẳng file gốc (100% nguyên bản)"

        if _wait_if_paused(pause_event, cancel_event):
            return src_path, out_path, False, "Đã hủy"

        bgr, meta = load_image_unicode(src_path, max_dim=None, for_display_preview=False)

        if _wait_if_paused(pause_event, cancel_event):
            return src_path, out_path, False, "Đã hủy"

        if unchanged:
            out_bgr = bgr
        else:
            out_bgr, _, _ = apply_transform(
                bgr,
                angle_deg=params.angle_deg,
                v_tilt=params.v_tilt,
                h_tilt=params.h_tilt,
                crop_mode=params.crop_mode,
                high_quality=True,
                preserve_sharpness=preserve_sharpness,
                fast_interactive=False,
                use_gpu=use_gpu,
            )

        if has_wm and watermark_renderer is not None:
            out_bgr = watermark_renderer.apply(out_bgr)

        if _wait_if_paused(pause_event, cancel_event):
            return src_path, out_path, False, "Đã hủy"

        save_image_unicode(out_bgr, out_path, metadata=meta, jpg_mode=jpg_mode, keep_icc=keep_icc, keep_exif=keep_exif)
        sz_mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
        return src_path, out_path, True, f"Đã xuất ({out_bgr.shape[1]}×{out_bgr.shape[0]}, {sz_mb:.1f} MB)"
    except Exception as exc:
        return src_path, out_path, False, f"Lỗi: {exc}"


def batch_export_files(
    items: List[Tuple[str, TransformParams]],
    out_dir: str,
    jpg_mode: str = "smart_match",
    keep_icc: bool = True,
    keep_exif: bool = True,
    copy_if_unchanged: bool = True,
    preserve_sharpness: bool = False,
    output_format: str = "same",
    use_gpu: bool = False,
    watermark: Optional[WatermarkConfig] = None,
    max_workers: int = 4,
    progress_cb: Optional[Callable[[int, int, str, bool, str], None]] = None,
    pause_event: Optional[threading.Event] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Dict[str, Any]:
    t_start = time.perf_counter()
    wm_renderer = WatermarkRenderer(watermark) if (watermark and watermark.enabled) else None
    total = len(items)
    done, ok_count, fail_count, copied_count = 0, 0, 0, 0
    cancelled = False

    n_workers = max(1, int(max_workers))
    window_limit = n_workers * 2
    ex = ThreadPoolExecutor(max_workers=n_workers)
    in_flight = set()
    idx_iter = iter(items)
    exhausted = False

    try:
        while True:
            if _wait_if_paused(pause_event, cancel_event):
                cancelled = True
                break

            while not exhausted and len(in_flight) < window_limit:
                if _wait_if_paused(pause_event, cancel_event):
                    cancelled = True
                    break
                try:
                    src_path, params = next(idx_iter)
                except StopIteration:
                    exhausted = True
                    break
                fut = ex.submit(
                    export_single_file,
                    src_path, out_dir, params, jpg_mode, keep_icc, keep_exif,
                    copy_if_unchanged, preserve_sharpness, output_format, use_gpu,
                    wm_renderer, pause_event, cancel_event,
                )
                in_flight.add(fut)

            if cancelled or not in_flight:
                break

            done_futs, in_flight = wait(in_flight, timeout=0.07, return_when=FIRST_COMPLETED)
            for fut in done_futs:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                try:
                    src_path, out_path, ok, msg = fut.result()
                except Exception as exc:
                    src_path, ok, msg = "", False, str(exc)
                if msg == "Đã hủy":
                    continue
                done += 1
                if ok:
                    ok_count += 1
                    if "Copy thẳng" in msg:
                        copied_count += 1
                else:
                    fail_count += 1
                if progress_cb:
                    progress_cb(done, total, os.path.basename(src_path), ok, msg)
    finally:
        ex.shutdown(wait=(not cancelled), cancel_futures=True)

    return {
        "total": total,
        "done": done,
        "ok": ok_count,
        "copied_raw": copied_count,
        "failed": fail_count,
        "cancelled": cancelled,
        "duration_sec": round(time.perf_counter() - t_start, 1),
    }


# ---------------------------------------------------------------------------
# Crash-Proof Project Workspace, Preset & Export History Manager
# ---------------------------------------------------------------------------

def get_app_data_dir() -> str:
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = os.path.join(base, "CNT_Tilt")
        old_path = os.path.join(base, "ChinhNghiengAI")
        os.makedirs(path, exist_ok=True)
        # One-time seamless migration from legacy ChinhNghiengAI folder if CNT_Tilt is brand new
        if os.path.isdir(old_path) and not os.path.isfile(os.path.join(path, "settings.json")) and not os.path.isfile(os.path.join(path, "history_index.json")):
            try:
                for fname in ("settings.json", "history_index.json", "user_presets.json", "export_history.json"):
                    src_f = os.path.join(old_path, fname)
                    dst_f = os.path.join(path, fname)
                    if os.path.isfile(src_f) and not os.path.isfile(dst_f):
                        shutil.copy2(src_f, dst_f)
                old_sess = os.path.join(old_path, "sessions")
                new_sess = os.path.join(path, "sessions")
                if os.path.isdir(old_sess):
                    os.makedirs(new_sess, exist_ok=True)
                    for sname in os.listdir(old_sess):
                        sf = os.path.join(old_sess, sname)
                        df = os.path.join(new_sess, sname)
                        if os.path.isfile(sf) and not os.path.isfile(df):
                            shutil.copy2(sf, df)
            except Exception:
                pass
    else:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_app_data_cnt_tilt")
        os.makedirs(path, exist_ok=True)
    return path


def _atomic_write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


class SessionHistoryManager:
    def __init__(self, base_dir: Optional[str] = None, max_sessions: int = 40):
        self.base_dir = base_dir or get_app_data_dir()
        self.sessions_dir = os.path.join(self.base_dir, "sessions")
        self.index_path = os.path.join(self.base_dir, "history_index.json")
        self.settings_path = os.path.join(self.base_dir, "settings.json")
        self.presets_path = os.path.join(self.base_dir, "user_presets.json")
        self.exports_path = os.path.join(self.base_dir, "export_history.json")
        self.max_sessions = max_sessions
        os.makedirs(self.sessions_dir, exist_ok=True)

    # --- Settings ---
    def load_settings(self) -> Dict[str, Any]:
        if not os.path.isfile(self.settings_path):
            return {}
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_settings(self, settings: Dict[str, Any]) -> None:
        try:
            _atomic_write_json(self.settings_path, settings)
        except Exception:
            pass

    # --- User Presets ---
    def load_user_presets(self) -> List[Dict[str, Any]]:
        if not os.path.isfile(self.presets_path):
            return []
        try:
            with open(self.presets_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_user_presets(self, presets: List[Dict[str, Any]]) -> None:
        try:
            _atomic_write_json(self.presets_path, presets)
        except Exception:
            pass

    # --- Export Jobs History ---
    def load_export_history(self) -> List[Dict[str, Any]]:
        if not os.path.isfile(self.exports_path):
            return []
        try:
            with open(self.exports_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []

    def add_export_record(self, rec: Dict[str, Any]) -> None:
        hist = self.load_export_history()
        hist.insert(0, rec)
        hist = hist[:50]
        try:
            _atomic_write_json(self.exports_path, hist)
        except Exception:
            pass

    def clear_export_history(self) -> None:
        try:
            _atomic_write_json(self.exports_path, [])
        except Exception:
            pass

    # --- Projects / Sessions ---
    def _compute_session_id(self, folder_label: str) -> str:
        norm = os.path.normcase(os.path.abspath(folder_label)) if os.path.exists(folder_label) else folder_label
        return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]

    def list_sessions(self) -> List[Dict[str, Any]]:
        if not os.path.isfile(self.index_path):
            return []
        try:
            with open(self.index_path, "r", encoding="utf-8") as f:
                items = json.load(f)
                return items if isinstance(items, list) else []
        except Exception:
            return []

    def save_session(
        self,
        folder_path: str,
        items_data: List[Dict[str, Any]],
        current_index: int = 0,
        custom_name: Optional[str] = None,
    ) -> str:
        if not items_data:
            return ""
        sid = self._compute_session_id(folder_path)
        now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
        n_total = len(items_data)
        n_fixed = sum(
            1 for it in items_data
            if abs(float(it.get("angle_deg", 0.0))) >= 0.05 or abs(float(it.get("v_tilt", 0.0))) >= 0.05
        )
        n_manual = sum(1 for it in items_data if it.get("is_manual", False))

        # Preserve user-renamed project title if already exists
        existing_list = self.list_sessions()
        prev_name = None
        for x in existing_list:
            if x.get("session_id") == sid:
                prev_name = x.get("folder_name")
                break
        proj_name = custom_name or prev_name or os.path.basename(folder_path.rstrip("\\/")) or folder_path

        # Up to 4 preview paths for the 2x2 Project Card collage!
        preview_paths = [str(it.get("path", "")) for it in items_data[:4] if it.get("path")]

        session_payload = {
            "session_id": sid,
            "folder_path": folder_path,
            "folder_name": proj_name,
            "updated_at": now_str,
            "updated_ts": time.time(),
            "current_index": int(current_index),
            "preview_paths": preview_paths,
            "items": items_data,
        }
        sess_file = os.path.join(self.sessions_dir, f"{sid}.json")
        _atomic_write_json(sess_file, session_payload)

        index = [x for x in existing_list if x.get("session_id") != sid]
        index.insert(0, {
            "session_id": sid,
            "folder_path": folder_path,
            "folder_name": proj_name,
            "updated_at": now_str,
            "updated_ts": session_payload["updated_ts"],
            "total": n_total,
            "fixed": n_fixed,
            "manual": n_manual,
            "preview_paths": preview_paths,
        })

        for old in index[self.max_sessions:]:
            old_file = os.path.join(self.sessions_dir, f"{old.get('session_id')}.json")
            if os.path.isfile(old_file):
                try:
                    os.remove(old_file)
                except Exception:
                    pass
        index = index[:self.max_sessions]
        _atomic_write_json(self.index_path, index)
        return sid

    def rename_session(self, session_id: str, new_name: str) -> None:
        new_name = new_name.strip()
        if not new_name:
            return
        index = self.list_sessions()
        for x in index:
            if x.get("session_id") == session_id:
                x["folder_name"] = new_name
        _atomic_write_json(self.index_path, index)
        payload = self.load_session(session_id)
        if payload:
            payload["folder_name"] = new_name
            _atomic_write_json(os.path.join(self.sessions_dir, f"{session_id}.json"), payload)

    def load_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        sess_file = os.path.join(self.sessions_dir, f"{session_id}.json")
        if not os.path.isfile(sess_file):
            return None
        try:
            with open(sess_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def load_latest_session(self) -> Optional[Dict[str, Any]]:
        sessions = self.list_sessions()
        if not sessions:
            return None
        return self.load_session(sessions[0]["session_id"])

    def delete_session(self, session_id: str) -> None:
        index = [x for x in self.list_sessions() if x.get("session_id") != session_id]
        _atomic_write_json(self.index_path, index)
        sess_file = os.path.join(self.sessions_dir, f"{session_id}.json")
        if os.path.isfile(sess_file):
            try:
                os.remove(sess_file)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 1-Click In-App Auto-Updater (GitHub Releases API + version.json + Safe EXE Swap)
# ---------------------------------------------------------------------------

def parse_semver(ver_str: str) -> Tuple[int, ...]:
    nums = re.findall(r"\d+", str(ver_str or "0"))
    if not nums:
        return (0, 0, 0)
    parts = [int(x) for x in nums[:4]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(remote_ver: str, local_ver: str = APP_VERSION_STR) -> bool:
    return parse_semver(remote_ver) > parse_semver(local_ver)


def check_for_app_update(update_url: str, timeout: int = 10) -> Dict[str, Any]:
    """
    Checks for a newer CNT Tilt release from either:
      1) GitHub Releases API (https://api.github.com/repos/<user>/<repo>/releases/latest)
      2) Direct JSON manifest ({"version": "7.7.0", "download_url": "...", "notes": "...", "sha256": ""})
    Returns a structured dict with 'ok', 'has_update', 'latest_version', 'download_url', 'notes', etc.
    """
    url = (update_url or "").strip()
    if not url:
        return {
            "ok": False,
            "configured": False,
            "has_update": False,
            "current_version": APP_VERSION_STR,
            "error": "Chưa cấu hình link máy chủ cập nhật (GitHub Releases hoặc version.json).",
        }

    headers = {
        "User-Agent": f"CNT-Tilt/{APP_VERSION_STR}",
        "Accept": "application/vnd.github+json, application/json",
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
    except urllib.error.HTTPError as e:
        return {
            "ok": False,
            "configured": True,
            "has_update": False,
            "current_version": APP_VERSION_STR,
            "error": f"Máy chủ báo lỗi HTTP {e.code}. Kiểm tra lại link hoặc quyền Public của repo.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "configured": True,
            "has_update": False,
            "current_version": APP_VERSION_STR,
            "error": f"Không thể kết nối kiểm tra cập nhật: {exc}",
        }

    # Mode A: GitHub Releases API response
    if isinstance(data, dict) and "tag_name" in data and "assets" in data:
        latest_ver = str(data.get("tag_name", "")).lstrip("vV ").strip()
        notes = str(data.get("body") or "Bản cập nhật mới cải thiện AI và hiệu năng.").strip()
        html_url = str(data.get("html_url") or "")
        dl_url = ""
        asset_name = ""
        asset_size = 0
        for asset in data.get("assets", []) or []:
            nm = str(asset.get("name", ""))
            if nm.lower().endswith(".exe"):
                dl_url = str(asset.get("browser_download_url", ""))
                asset_name = nm
                asset_size = int(asset.get("size") or 0)
                break
        if not dl_url:
            for asset in data.get("assets", []) or []:
                nm = str(asset.get("name", ""))
                if nm.lower().endswith(".zip"):
                    dl_url = str(asset.get("browser_download_url", ""))
                    asset_name = nm
                    asset_size = int(asset.get("size") or 0)
                    break
        return {
            "ok": True,
            "configured": True,
            "has_update": is_newer_version(latest_ver, APP_VERSION_STR),
            "current_version": APP_VERSION_STR,
            "latest_version": latest_ver or APP_VERSION_STR,
            "download_url": dl_url,
            "asset_name": asset_name,
            "asset_size": asset_size,
            "sha256": "",
            "notes": notes,
            "page_url": html_url,
            "error": "",
        }

    # Mode B: Custom version.json manifest
    if isinstance(data, dict) and "version" in data:
        latest_ver = str(data.get("version", "")).lstrip("vV ").strip()
        dl_url = str(data.get("download_url") or data.get("url") or "").strip()
        notes = str(data.get("notes") or data.get("changelog") or "Bản cập nhật mới.").strip()
        return {
            "ok": True,
            "configured": True,
            "has_update": is_newer_version(latest_ver, APP_VERSION_STR),
            "current_version": APP_VERSION_STR,
            "latest_version": latest_ver or APP_VERSION_STR,
            "download_url": dl_url,
            "asset_name": os.path.basename(dl_url.split("?")[0]) or "CNT Tilt.exe",
            "asset_size": int(data.get("size_bytes") or 0),
            "sha256": str(data.get("sha256") or "").strip().lower(),
            "notes": notes,
            "page_url": str(data.get("page_url") or ""),
            "error": "",
        }

    return {
        "ok": False,
        "configured": True,
        "has_update": False,
        "current_version": APP_VERSION_STR,
        "error": "Định dạng JSON cập nhật không hợp lệ (cần GitHub Releases API hoặc version.json).",
    }


def download_update_file(
    download_url: str,
    dest_path: str,
    expected_sha256: str = "",
    verify_pe_exe: bool = True,
    progress_cb: Optional[Callable[[int, int, float], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """
    Downloads the new CNT Tilt binary cleanly with speed reporting, PE 'MZ' header verification,
    and optional SHA-256 verification so an error page can NEVER overwrite a working app!
    """
    if not download_url:
        return False, "Không có link tải file cài đặt trong bản phát hành."

    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    tmp_path = dest_path + ".part"
    h_sha = hashlib.sha256()
    t0 = time.perf_counter()

    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": f"CNT-Tilt/{APP_VERSION_STR}"})
        with urllib.request.urlopen(req, timeout=35) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            first_bytes = b""
            with open(tmp_path, "wb") as f:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        f.close()
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass
                        return False, "Đã hủy tải bản cập nhật."
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    if len(first_bytes) < 4:
                        first_bytes += chunk[: 4 - len(first_bytes)]
                    f.write(chunk)
                    h_sha.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        dt = max(0.05, time.perf_counter() - t0)
                        speed_mbs = (downloaded / (1024.0 * 1024.0)) / dt
                        progress_cb(downloaded, total, speed_mbs)

        if verify_pe_exe:
            if not first_bytes.startswith(b"MZ"):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                return False, "File tải về không phải file .exe hợp lệ (link có thể trả về trang web lỗi)."
            if os.path.getsize(tmp_path) < 8_000_000:
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                return False, "File .exe tải về quá nhỏ / bị lỗi đường truyền."

        if expected_sha256:
            got = h_sha.hexdigest().lower()
            if got != expected_sha256.strip().lower():
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                return False, "Sai mã kiểm tra toàn vẹn SHA-256 — đã hủy để bảo vệ phần mềm."

        os.replace(tmp_path, dest_path)
        return True, dest_path
    except Exception as exc:
        if os.path.isfile(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return False, f"Lỗi tải bản cập nhật: {exc}"


def clean_pyinstaller_env() -> Dict[str, str]:
    """Strips PyInstaller _MEI/_PYI env vars so a freshly spawned EXE runs as an isolated top-level app."""
    env = os.environ.copy()
    for k in list(env.keys()):
        if k.startswith("_PYI_") or k.startswith("_MEI") or k in ("TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(k, None)
    return env


def _build_hidden_ps_update_b64(cur_exe: str, new_exe: str, bak_exe: str, pid: int) -> str:
    """Builds a UTF-16LE Base64 PowerShell command (zero temp .bat/.ps1 files, full Vietnamese path safe)."""
    def _ps_q(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    ps_script = (
        f"$pidOld = {int(pid)}; "
        f"$cur = {_ps_q(cur_exe)}; "
        f"$new = {_ps_q(new_exe)}; "
        f"$bak = {_ps_q(bak_exe)}; "
        "try { Wait-Process -Id $pidOld -Timeout 7 -ErrorAction SilentlyContinue } catch {}; "
        "try { $p = Get-Process -Id $pidOld -ErrorAction SilentlyContinue; if ($p) { Stop-Process -Id $pidOld -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 450 } } catch {}; "
        "Start-Sleep -Milliseconds 350; "
        "$ok = $false; "
        "for ($i = 0; $i -lt 30; $i++) { "
        "  try { "
        "    if (Test-Path -LiteralPath $bak) { Remove-Item -LiteralPath $bak -Force -ErrorAction SilentlyContinue }; "
        "    if (Test-Path -LiteralPath $cur) { Move-Item -LiteralPath $cur -Destination $bak -Force }; "
        "    Move-Item -LiteralPath $new -Destination $cur -Force; "
        "    if (Test-Path -LiteralPath $cur) { $ok = $true; break }; "
        "  } catch { Start-Sleep -Milliseconds 300 } "
        "}; "
        "if ($ok) { "
        "  if (Test-Path -LiteralPath $bak) { Remove-Item -LiteralPath $bak -Force -ErrorAction SilentlyContinue }; "
        "  Start-Process -FilePath $cur; "
        "} else { "
        "  if ((-not (Test-Path -LiteralPath $cur)) -and (Test-Path -LiteralPath $bak)) { Move-Item -LiteralPath $bak -Destination $cur -Force -ErrorAction SilentlyContinue }; "
        "  if (Test-Path -LiteralPath $cur) { Start-Process -FilePath $cur }; "
        "}"
    )
    return base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")


def launch_windows_exe_self_update(new_exe_path: str, target_version: str = "") -> Tuple[bool, str]:
    """
    100% Silent, Zero-CMD-Window Windows Self-Updater (Windows 10 & Windows 11 Terminal safe):
      - Primary (v8.3.0+): Launches the newly downloaded GUI-subsystem EXE with `--apply-self-update <pid> <cur_exe>`
        so Windows NEVER opens any CMD or terminal window!
      - Fallback: Hidden PowerShell `-EncodedCommand` with ONLY `CREATE_NO_WINDOW` + `SW_HIDE`.
    """
    if not sys.platform.startswith("win"):
        return False, "Tự thay thế file .exe chỉ hỗ trợ trên Windows."
    if not getattr(sys, "frozen", False):
        return False, "Đang chạy từ mã nguồn Python (.py). Đóng gói .exe bằng 1_NUT_BUILD_EXE_VA_DAY_GITHUB.bat để dùng tự cập nhật."
    if not os.path.isfile(new_exe_path):
        return False, "Không tìm thấy file bản mới vừa tải."

    cur_exe = os.path.abspath(sys.executable)
    new_exe = os.path.abspath(new_exe_path)
    bak_exe = cur_exe + ".bak"
    pid = os.getpid()
    clean_env = clean_pyinstaller_env()

    use_gui_self = (not target_version) or (parse_semver(target_version) >= (8, 3, 0))
    if use_gui_self:
        try:
            subprocess.Popen(
                [new_exe, "--apply-self-update", str(pid), cur_exe],
                env=clean_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            return True, "Đang cài đặt bản mới ngầm (không hiện CMD) và khởi động lại..."
        except Exception:
            pass

    try:
        enc_cmd = _build_hidden_ps_update_b64(cur_exe, new_exe, bak_exe, pid)
        CREATE_NO_WINDOW = 0x08000000
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle", "Hidden",
                "-ExecutionPolicy", "Bypass",
                "-EncodedCommand", enc_cmd,
            ],
            env=clean_env,
            startupinfo=si,
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        return True, "Đang cài đặt bản mới ngầm (không hiện CMD) và khởi động lại..."
    except Exception as exc:
        return False, f"Không thể khởi chạy trình thay thế bản mới: {exc}"
