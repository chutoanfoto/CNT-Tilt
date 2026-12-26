# -*- coding: utf-8 -*-
"""
CNT Tilt v8.3 Studio Pro — Automated Windows .EXE Builder (Balanced Black Brand + Tilt Emblem Icon)
Usage:
  1) Default (Single standalone file dist\CNT Tilt.exe):
     .venv\Scripts\python.exe build_cnt_tilt.py
  2) Fast-start Portable Folder + ZIP (dist\CNT_Tilt_v8_3_Portable.zip):
     .venv\Scripts\python.exe build_cnt_tilt.py --portable
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


APP_NAME = "CNT Tilt"
APP_VERSION = (8, 3, 0, 0)
COMPANY_NAME = "Chu Toan Foto"
FILE_DESC = "CNT Tilt v8.3 Studio Pro - Can Thang Goc Nghieng AI"
BRAND_LOGO_FILES = ("studio_logo.png", "chutoanfoto2026 logo new.png")


def generate_cnt_tilt_icon(
    out_ico: str,
    out_png: str = "",
    logo_path: str = "",
) -> str:
    """
    CNT Tilt v8.3 Pure Studio Icon (2048x2048 4x supersampled):
      - Single deep obsidian black squircle with studio sheen & metallic rim
      - Centered straightening emblem: cyan tilted ghost frame + 4 white viewfinder corners
        + glowing gold horizon spirit-level bar & center precision reticle
    """
    S = 2048
    pad = int(S * 0.056)
    box = (pad, pad, S - pad, S - pad)
    rad = int((S - 2 * pad) * 0.225)

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=rad, fill=255)

    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / float(S)
    glow_c = np.exp(-(((xx - 0.50) ** 2 + (yy - 0.46) ** 2) / (2.0 * 0.36 ** 2)))
    glow_b = np.exp(-(((xx - 0.50) ** 2 + (yy - 0.70) ** 2) / (2.0 * 0.26 ** 2)))

    R = 6.0 + 10.0 * glow_c + 4.0 * glow_b
    G = 7.0 + 12.0 * glow_c + 3.0 * glow_b
    B = 10.0 + 16.0 * glow_c + 2.0 * glow_b
    bg = np.stack(
        [np.clip(R, 0, 255), np.clip(G, 0, 255), np.clip(B, 0, 255), np.full((S, S), 255.0)],
        axis=-1,
    ).astype(np.uint8)
    img.paste(Image.fromarray(bg, mode="RGBA"), (0, 0), mask)

    glass = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glass).ellipse(
        (-int(S * 0.14), -int(S * 0.42), int(S * 1.14), int(S * 0.38)),
        fill=(255, 255, 255, 18),
    )
    glass = glass.filter(ImageFilter.GaussianBlur(radius=32))
    gm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gm.paste(glass, (0, 0), mask)
    img = Image.alpha_composite(img, gm)

    cx, cy = S // 2, S // 2
    half_w, half_h = int(S * 0.292), int(S * 0.194)

    ghost = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(ghost).rounded_rectangle(
        (cx - half_w + 20, cy - half_h + 12, cx + half_w - 20, cy + half_h - 12),
        radius=38,
        outline=(44, 152, 198, 175),
        width=16,
    )
    img = Image.alpha_composite(img, ghost.rotate(-8.5, resample=Image.Resampling.BICUBIC, center=(cx, cy)))

    vf = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    vfd = ImageDraw.Draw(vf)
    arm, thick = int(S * 0.098), 28
    x0, y0, x1, y1 = cx - half_w, cy - half_h, cx + half_w, cy + half_h
    col_vf = (242, 246, 252, 248)
    for p1, p2, p3 in [
        ((x0, y0 + arm), (x0, y0), (x0 + arm, y0)),
        ((x1 - arm, y0), (x1, y0), (x1, y0 + arm)),
        ((x0, y1 - arm), (x0, y1), (x0 + arm, y1)),
        ((x1 - arm, y1), (x1, y1), (x1, y1 - arm)),
    ]:
        vfd.line([p1, p2, p3], fill=col_vf, width=thick, joint="curve")
        r_c = thick // 2
        for pt in (p1, p2, p3):
            vfd.ellipse((pt[0] - r_c, pt[1] - r_c, pt[0] + r_c, pt[1] + r_c), fill=col_vf)
    img = Image.alpha_composite(img, vf)

    bar_x0, bar_x1 = cx - int(S * 0.345), cx + int(S * 0.345)
    ring_r, gap_r = int(S * 0.068), int(S * 0.068) + 2

    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.line((bar_x0, cy, cx - gap_r, cy), fill=(250, 204, 21, 155), width=42)
    gd.line((cx + gap_r, cy, bar_x1, cy), fill=(250, 204, 21, 155), width=42)
    gd.ellipse((cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r), outline=(250, 204, 21, 185), width=34)
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(radius=30)))

    lvl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lvl)
    gold_core, gold_hi, bw = (252, 211, 45, 255), (255, 246, 198, 255), 26
    ld.rounded_rectangle((bar_x0, cy - bw // 2, cx - gap_r + 6, cy + bw // 2), radius=bw // 2, fill=gold_core)
    ld.rounded_rectangle((cx + gap_r - 6, cy - bw // 2, bar_x1, cy + bw // 2), radius=bw // 2, fill=gold_core)
    ld.rounded_rectangle((bar_x0 + 12, cy - bw // 2 + 4, cx - gap_r - 2, cy - 1), radius=5, fill=gold_hi)
    ld.rounded_rectangle((cx + gap_r + 2, cy - bw // 2 + 4, bar_x1 - 12, cy - 1), radius=5, fill=gold_hi)

    dot_r = int(S * 0.025)
    ld.ellipse((cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r), fill=(7, 9, 13, 250), outline=gold_core, width=20)
    ld.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=(254, 246, 194, 255))
    img = Image.alpha_composite(img, lvl)

    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(box, radius=rad, outline=(120, 128, 142, 115), width=14)
    img = Image.alpha_composite(img, rim)

    if out_png:
        img.resize((512, 512), Image.Resampling.LANCZOS).save(out_png, format="PNG")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.resize((256, 256), Image.Resampling.LANCZOS).save(out_ico, format="ICO", sizes=sizes)
    return out_ico


def generate_version_info(out_txt: str) -> str:
    v_str = ".".join(str(x) for x in APP_VERSION)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={APP_VERSION},
    prodvers={APP_VERSION},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', '{COMPANY_NAME}'),
        StringStruct('FileDescription', '{FILE_DESC}'),
        StringStruct('FileVersion', '{v_str}'),
        StringStruct('InternalName', '{APP_NAME}'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 {COMPANY_NAME}'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', '{APP_NAME}'),
        StringStruct('ProductVersion', '{v_str}')])
      ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write(content)
    return out_txt


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
        print("[OK] PyInstaller da san sang.")
    except ImportError:
        print("[1/4] Dang cai dat PyInstaller...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", "pyinstaller"])


def resolve_or_download_file(target_local: str, urls: list[str], min_bytes: int, label: str) -> str:
    if os.path.isfile(target_local) and os.path.getsize(target_local) >= min_bytes:
        return target_local
    for url in urls:
        try:
            print(f"      -> Dang tu dong tai {label}...")
            req = urllib.request.Request(url, headers={"User-Agent": "CNT-Tilt/8.2"})
            with urllib.request.urlopen(req, timeout=25) as resp, open(target_local, "wb") as f:
                f.write(resp.read())
            if os.path.isfile(target_local) and os.path.getsize(target_local) >= min_bytes:
                return target_local
        except Exception:
            continue
    if os.path.isfile(target_local):
        try:
            os.remove(target_local)
        except Exception:
            pass
    return ""


def resolve_or_download_haar_xml(here: str) -> str:
    target_local = os.path.join(here, "haarcascade_frontalface_alt2.xml")
    if os.path.isfile(target_local) and os.path.getsize(target_local) > 50_000:
        return target_local
    try:
        import cv2
        search_dirs = []
        if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades") and cv2.data.haarcascades:
            search_dirs.append(cv2.data.haarcascades)
        search_dirs.append(os.path.dirname(os.path.abspath(cv2.__file__)))
        for sdir in search_dirs:
            if not os.path.isdir(sdir):
                continue
            for root_d, _, files in os.walk(sdir):
                for pref in ("haarcascade_frontalface_alt2.xml", "haarcascade_frontalface_default.xml"):
                    if pref in files:
                        shutil.copy2(os.path.join(root_d, pref), target_local)
                        return target_local
    except Exception:
        pass
    return resolve_or_download_file(
        target_local,
        [
            "https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades/haarcascade_frontalface_alt2.xml",
            "https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/haarcascade_frontalface_alt2.xml",
        ],
        50_000,
        "Haar Cascade XML du phong",
    )


def build_command(ico_path: str, png_path: str, logo_path: str, ver_path: str, haar_xml: str, yunet_onnx: str, portable: bool = False) -> list[str]:
    sep = ";" if sys.platform.startswith("win") else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", APP_NAME,
        "--icon", ico_path,
        "--add-data", f"{ico_path}{sep}.",
    ]
    if png_path and os.path.isfile(png_path):
        cmd.extend(["--add-data", f"{png_path}{sep}."])
    if logo_path and os.path.isfile(logo_path):
        cmd.extend(["--add-data", f"{logo_path}{sep}."])
    if haar_xml and os.path.isfile(haar_xml):
        cmd.extend(["--add-data", f"{haar_xml}{sep}."])
    if yunet_onnx and os.path.isfile(yunet_onnx):
        cmd.extend(["--add-data", f"{yunet_onnx}{sep}."])

    try:
        import onnxruntime  # noqa: F401
        cmd.extend(["--collect-binaries", "onnxruntime", "--hidden-import", "onnxruntime"])
        print("      -> Da tich hop ONNXRuntime cho GeoCalib ECCV'24 AI!")
    except ImportError:
        print("      -> [Luu y] Chua cai onnxruntime trong .venv (chay: pip install onnxruntime de dung GeoCalib AI).")

    cmd.extend([
        "--hidden-import", "PIL.ImageCms",
        "--hidden-import", "PIL.JpegImagePlugin",
        "--hidden-import", "PIL.ImageOps",
    ])
    if sys.platform.startswith("win") and os.path.isfile(ver_path):
        cmd.extend(["--version-file", ver_path])
    cmd.append("--onedir" if portable else "--onefile")

    for ex in [
        "matplotlib", "scipy", "pandas", "tkinter", "unittest", "pytest", "IPython", "jupyter", "notebook",
        "PIL.ImageTk", "PySide6.QtWebEngine", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DExtras",
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
        "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
        "PySide6.QtSvg", "PySide6.QtSql", "PySide6.QtNetwork", "PySide6.QtBluetooth",
        "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtTest", "PySide6.QtDesigner",
    ]:
        cmd.extend(["--exclude-module", ex])

    cmd.append("app.py")
    return cmd


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    os.chdir(here)
    portable = "--portable" in sys.argv

    print("============================================================")
    print(f"   DONG GOI PHAN MEM: {APP_NAME} v8.3 Studio Pro ({'PORTABLE ZIP' if portable else '1 FILE EXE DOC LAP'})")
    print("============================================================")

    for req in ("app.py", "engine.py", "ui_icons.py"):
        if not os.path.isfile(req):
            print(f"[LOI] Khong tim thay {req} trong thu muc {here}!")
            return 1

    ensure_pyinstaller()

    logo_path = ""

    print("[2/4] Tao Icon Studio Pro v8.3 (cnt_tilt.ico & cnt_tilt_512.png)...")
    ico_path = generate_cnt_tilt_icon(
        os.path.join(here, "cnt_tilt.ico"),
        os.path.join(here, "cnt_tilt_512.png"),
        logo_path=logo_path,
    )
    png_path = os.path.join(here, "cnt_tilt_512.png")
    ver_path = generate_version_info(os.path.join(here, "version_info.txt"))

    haar_xml = resolve_or_download_haar_xml(here)
    yunet_onnx = resolve_or_download_file(
        os.path.join(here, "face_detection_yunet_2023mar.onnx"),
        [
            "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        ],
        150_000,
        "YuNet Face AI (230 KB)",
    )
    if yunet_onnx:
        print(f"      -> Da nhung YuNet Face AI: {yunet_onnx}")

    print("[3/4] Dang bien dich CNT Tilt v8.3 Studio Pro (mat khoang 1 - 2 phut)...")
    cmd = build_command(ico_path, png_path, logo_path, ver_path, haar_xml, yunet_onnx, portable=portable)
    rc = subprocess.call(cmd)
    if rc != 0:
        print(f"[LOI] Dong goi that bai (ma loi {rc}).")
        return rc

    dist_dir = os.path.join(here, "dist")
    if portable:
        folder_out = os.path.join(dist_dir, APP_NAME)
        zip_out = os.path.join(dist_dir, "CNT_Tilt_v8_3_Portable.zip")
        print("[4/4] Dang nen thanh file ZIP de chia se...")
        with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for root_d, _, files in os.walk(folder_out):
                for f in files:
                    full_p = os.path.join(root_d, f)
                    zf.write(full_p, os.path.relpath(full_p, dist_dir))
        print(f"\n[THANH CONG] File chia se: {zip_out} ({os.path.getsize(zip_out)/(1024*1024):.1f} MB)")
    else:
        exe_out = os.path.join(dist_dir, f"{APP_NAME}.exe")
        if os.path.isfile(exe_out):
            print(f"\n[THANH CONG] File doc lap: {exe_out} ({os.path.getsize(exe_out)/(1024*1024):.1f} MB)")
    if sys.platform.startswith("win") and os.path.isdir(dist_dir) and ("--no-open" not in sys.argv):
        try:
            os.startfile(dist_dir)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
