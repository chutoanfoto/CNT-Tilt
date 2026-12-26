# -*- coding: utf-8 -*-
"""
CNT Tilt v8.3 — Studio Auto Straightening Pro (Synced UI & Dual-Tone 3x Icons with CNT Pick v6.0)
  - Core Engine: Exact v7.7.0 reliable straightening & 3 scene modes (Phóng sự cưới / Sự kiện / Kỷ yếu)
  - Studio Obsidian Liquid Glass UX/UI + Studio Black Brand Icon
  - Live 60fps On-Photo AI Scanning FX (laser sweep, animated viewfinder brackets, glass HUD & snap flash)
  - Non-blocking single & batch AI analysis with zero UI freeze and bulletproof keyboard navigation
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid


def _clean_pyi_env_early() -> dict:
    env = os.environ.copy()
    for k in list(env.keys()):
        if k.startswith("_PYI_") or k.startswith("_MEI") or k in ("TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(k, None)
    return env


def _handle_early_self_update_cli() -> None:
    """Runs BEFORE importing Qt/OpenCV when CNT Tilt.exe.new swaps CNT Tilt.exe silently (0% CMD!)."""
    if "--apply-self-update" not in sys.argv:
        return
    try:
        idx = sys.argv.index("--apply-self-update")
        old_pid = int(sys.argv[idx + 1])
        target_exe = os.path.abspath(sys.argv[idx + 2])
    except Exception:
        os._exit(1)

    cur_new_exe = os.path.abspath(sys.executable)
    bak_exe = target_exe + ".bak"

    if sys.platform.startswith("win") and old_pid > 0:
        try:
            import ctypes
            SYNCHRONIZE = 0x00100000
            PROCESS_TERMINATE = 0x0001
            h_proc = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, old_pid)
            if h_proc:
                WAIT_OBJECT_0 = 0x00000000
                rc = ctypes.windll.kernel32.WaitForSingleObject(h_proc, 7000)
                if rc != WAIT_OBJECT_0:
                    ctypes.windll.kernel32.TerminateProcess(h_proc, 0)
                    ctypes.windll.kernel32.WaitForSingleObject(h_proc, 2500)
                ctypes.windll.kernel32.CloseHandle(h_proc)
        except Exception:
            time.sleep(1.5)
    time.sleep(0.35)

    replaced = False
    for _ in range(30):
        try:
            if os.path.exists(bak_exe):
                try:
                    os.remove(bak_exe)
                except Exception:
                    pass
            if os.path.exists(target_exe):
                os.replace(target_exe, bak_exe)
            shutil.copy2(cur_new_exe, target_exe)
            if os.path.isfile(target_exe) and os.path.getsize(target_exe) >= 1_000_000:
                replaced = True
                break
        except Exception:
            time.sleep(0.30)

    if not replaced:
        if (not os.path.exists(target_exe)) and os.path.exists(bak_exe):
            try:
                os.replace(bak_exe, target_exe)
            except Exception:
                pass
    else:
        try:
            if os.path.exists(bak_exe):
                os.remove(bak_exe)
        except Exception:
            pass

    try:
        relaunch_exe = target_exe if os.path.isfile(target_exe) else cur_new_exe
        args = [relaunch_exe]
        if replaced and os.path.normcase(cur_new_exe) != os.path.normcase(relaunch_exe):
            args.extend(["--cleanup-update", cur_new_exe])
        subprocess.Popen(
            args,
            env=_clean_pyi_env_early(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except Exception:
        pass
    os._exit(0)


_handle_early_self_update_cli()
from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyledItemDelegate,
    QStyle,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import engine
from ui_icons import ensure_qss_control_icons, find_bundled_asset as _find_bundled_asset, make_icon


# ---------------------------------------------------------------------------
# Helpers: NumPy BGR -> QPixmap, Aspect-Preserving Cover Crop & Explorer Open
# ---------------------------------------------------------------------------

def bgr_to_qpixmap(bgr: np.ndarray) -> QPixmap:
    if bgr is None or bgr.size == 0:
        return QPixmap()
    rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    h, w, ch = rgb.shape
    qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def cover_source_rect(src_w: float, src_h: float, dst_w: float, dst_h: float, v_bias: float = 0.28) -> QRectF:
    """
    Computes exact floating-point source QRectF for aspect-preserving center-cover drawing.
    NEVER stretches or squishes any portrait or landscape image!
    v_bias=0.28 favors the upper-center on tall portraits so heads/faces stay cleanly framed.
    """
    if src_w <= 0 or src_h <= 0 or dst_w <= 0 or dst_h <= 0:
        return QRectF(0, 0, src_w, src_h)
    src_ar = src_w / src_h
    dst_ar = dst_w / dst_h
    if src_ar > dst_ar:
        # Source is wider -> crop left/right symmetrically
        cw = src_h * dst_ar
        sx = (src_w - cw) * 0.5
        return QRectF(sx, 0.0, cw, src_h)
    else:
        # Source is taller -> crop top/bottom with head-safe vertical bias
        ch = src_w / dst_ar
        sy = (src_h - ch) * v_bias
        return QRectF(0.0, sy, src_w, ch)


def open_folder_in_explorer(path: str) -> None:
    if not path or not os.path.exists(path):
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(os.path.abspath(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Zero-Clip FitWidthScrollArea (Synced with CNT Pick v6.0)
# ---------------------------------------------------------------------------

class FitWidthScrollArea(QScrollArea):
    """ScrollArea that locks its child widget width to the exact viewport width -> 0px right-edge clipping."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def _sync_child_width(self):
        w = self.widget()
        if w is not None:
            vw = self.viewport().width()
            if vw > 20:
                w.setFixedWidth(vw)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_child_width()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_child_width()


# ---------------------------------------------------------------------------
# Wheel-Locked Controls
# ---------------------------------------------------------------------------

class NoWheelSlider(QSlider):
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event):
        event.ignore()


class NoWheelDoubleSpinBox(QDoubleSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)

    def wheelEvent(self, event):
        event.ignore()


class NoWheelSpinBox(QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def wheelEvent(self, event):
        event.ignore()


class NoWheelComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event):
        event.ignore()


# ---------------------------------------------------------------------------
# High-Contrast Toggle Switch
# ---------------------------------------------------------------------------

class ToggleRow(QWidget):
    toggled = Signal(bool)

    def __init__(self, label_text: str, checked: bool = False, accent: str = "#10b981", parent=None):
        super().__init__(parent)
        self._checked = checked
        self._accent = QColor(accent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(26)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(8)

        self._switch = _PillSwitch(checked=checked, accent=accent)
        self._switch.toggled.connect(self._on_switch_toggled)

        self._label = QLabel(label_text)
        self._label.setWordWrap(True)

        self._state_badge = QLabel("BẬT" if checked else "TẮT")
        self._state_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._state_badge.setFixedWidth(34)

        layout.addWidget(self._switch, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._label, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._state_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self._refresh_style()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool):
        val = bool(val)
        if self._checked != val:
            self._checked = val
            self._switch.setChecked(val)
            self._refresh_style()

    def _on_switch_toggled(self, val: bool):
        self._checked = val
        self._refresh_style()
        self.toggled.emit(val)

    def _refresh_style(self):
        if self._checked:
            self._label.setStyleSheet("color: #f1f5f9; font-weight: 600; font-size: 12px; background: transparent;")
            self._state_badge.setText("BẬT")
            self._state_badge.setStyleSheet(
                f"background-color: {self._accent.name()}; color: #05130e; "
                "border-radius: 4px; font-size: 10px; font-weight: 800; padding: 2px 3px;"
            )
        else:
            self._label.setStyleSheet("color: #8b949e; font-weight: 400; font-size: 12px; background: transparent;")
            self._state_badge.setText("TẮT")
            self._state_badge.setStyleSheet(
                "background-color: #252934; color: #6e7681; "
                "border-radius: 4px; font-size: 10px; font-weight: 700; padding: 2px 3px;"
            )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._switch.toggle()
        super().mousePressEvent(event)


class _PillSwitch(QCheckBox):
    def __init__(self, checked: bool = False, accent: str = "#10b981", parent=None):
        super().__init__(parent)
        self._accent = QColor(accent)
        self.setFixedSize(36, 20)
        self.setChecked(checked)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        r = h / 2.0

        if self.isChecked():
            track_color = self._accent
            border_color = self._accent.lighter(125)
            knob_x = w - h + 3
        else:
            track_color = QColor("#2a2f3c")
            border_color = QColor("#475569")
            knob_x = 3

        p.setPen(QPen(border_color, 1.2))
        p.setBrush(QBrush(track_color))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), r - 1, r - 1)

        knob_d = h - 6
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#ffffff") if self.isChecked() else QColor("#94a3b8")))
        p.drawEllipse(QRectF(knob_x, 3, knob_d, knob_d))


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class ImageRecord:
    path: str
    filename: str
    params: engine.TransformParams
    analysis: Optional[engine.AnalysisResult] = None
    analyzed: bool = False
    exported: bool = False


@dataclass
class ExportJobRecord:
    job_id: str
    project_name: str
    out_dir: str
    started_at: str
    started_ts: float
    total: int
    done: int = 0
    ok: int = 0
    copied_raw: int = 0
    failed: int = 0
    status: str = "running"
    duration_sec: float = 0.0
    backend_txt: str = ""
    current_file: str = ""
    worker: Any = None


# ---------------------------------------------------------------------------
# Turbo Parallel Background Workers
# ---------------------------------------------------------------------------

class HardwareDetectWorker(QThread):
    detected = Signal(object)

    def __init__(self, force_refresh: bool = False):
        super().__init__()
        self.force_refresh = force_refresh

    def run(self):
        self.detected.emit(engine.detect_hardware_and_benchmark(force_refresh=self.force_refresh))


class ThumbnailBatchWorker(QThread):
    """6-thread parallel thumbnail decoder (4x-6x faster on 800+ photo projects!)."""
    thumb_ready = Signal(str, QImage)

    def __init__(self, paths: List[str], max_edge: int = 240, max_workers: int = 6):
        super().__init__()
        self.paths = list(paths)
        self.max_edge = max_edge
        self.max_workers = max(2, min(8, max_workers))
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def _decode_one(self, path: str) -> Tuple[str, Optional[QImage]]:
        if self._cancel.is_set():
            return path, None
        bgr = engine.load_fast_thumbnail(path, max_edge=self.max_edge)
        if bgr is None or self._cancel.is_set():
            return path, None
        rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        h, w, ch = rgb.shape
        return path, QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()

    def run(self):
        ex = ThreadPoolExecutor(max_workers=self.max_workers)
        in_flight = set()
        it = iter(self.paths)
        exhausted = False
        window = self.max_workers * 3
        try:
            while not self._cancel.is_set():
                while not exhausted and len(in_flight) < window:
                    if self._cancel.is_set():
                        break
                    try:
                        p = next(it)
                    except StopIteration:
                        exhausted = True
                        break
                    in_flight.add(ex.submit(self._decode_one, p))
                if self._cancel.is_set() or not in_flight:
                    break
                done_futs, in_flight = wait(in_flight, timeout=0.06, return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    if self._cancel.is_set():
                        break
                    try:
                        p, qimg = fut.result()
                        if qimg is not None:
                            self.thumb_ready.emit(p, qimg)
                    except Exception:
                        continue
        finally:
            ex.shutdown(wait=False, cancel_futures=True)


class BatchAnalyzeWorker(QThread):
    item_done = Signal(int, object)
    progress = Signal(int, int, str)
    finished_all = Signal(bool, int, int)

    def __init__(
        self,
        records: List[ImageRecord],
        mode: str,
        sensitivity: str,
        auto_keystone: bool,
        crop_mode: str,
        detect_faces: bool,
        face_safe_backoff: bool,
        max_crop_loss_pct: float,
        online_ai: bool,
        api_key: str,
        online_model: str,
        online_strategy: str = "all",
        ai_engine: str = "ultra",
        max_workers: int = 4,
        indices: Optional[List[int]] = None,
    ):
        super().__init__()
        self.records = records
        self.mode = mode
        self.sensitivity = sensitivity
        self.auto_keystone = auto_keystone
        self.crop_mode = crop_mode
        self.detect_faces = detect_faces
        self.face_safe_backoff = face_safe_backoff
        self.max_crop_loss_pct = max_crop_loss_pct
        self.online_ai = online_ai
        self.api_key = api_key
        self.online_model = online_model
        self.online_strategy = online_strategy
        self.ai_engine = ai_engine
        self.max_workers = 2 if (online_ai and api_key.strip()) else max(1, min(10, int(max_workers)))
        self.indices = indices if indices is not None else list(range(len(records)))
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def _process_one(self, idx: int) -> Tuple[int, str, Optional[engine.AnalysisResult]]:
        rec = self.records[idx]
        if self.cancel_event.is_set():
            return idx, rec.filename, None
        try:
            dec_dim = 1200 if self.ai_engine == "ultra" else 960
            proxy, meta = engine.load_image_unicode(rec.path, max_dim=dec_dim, for_display_preview=False)
            if self.cancel_event.is_set():
                return idx, rec.filename, None
            res = engine.analyze_image(
                proxy,
                mode=self.mode,
                sensitivity=self.sensitivity,
                auto_keystone=self.auto_keystone,
                crop_mode=self.crop_mode,
                detect_faces=self.detect_faces,
                face_safe_backoff=self.face_safe_backoff,
                max_crop_loss_pct=self.max_crop_loss_pct,
                online_ai=self.online_ai,
                api_key=self.api_key,
                online_model=self.online_model,
                online_strategy=self.online_strategy,
                ai_engine=self.ai_engine,
                focal_35mm=meta.get("focal_35mm"),
            )
            return idx, rec.filename, res
        except Exception as exc:
            return idx, rec.filename, engine.AnalysisResult(status="skipped", reason=f"Lỗi đọc ảnh: {exc}")

    def run(self):
        total = len(self.indices)
        done = 0
        cancelled = False
        window_limit = self.max_workers * 2
        ex = ThreadPoolExecutor(max_workers=self.max_workers)
        in_flight = set()
        it = iter(self.indices)
        exhausted = False

        try:
            while True:
                if self.cancel_event.is_set():
                    cancelled = True
                    break
                while not exhausted and len(in_flight) < window_limit:
                    if self.cancel_event.is_set():
                        cancelled = True
                        break
                    try:
                        idx = next(it)
                    except StopIteration:
                        exhausted = True
                        break
                    in_flight.add(ex.submit(self._process_one, idx))

                if cancelled or not in_flight:
                    break

                done_futs, in_flight = wait(in_flight, timeout=0.07, return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    if self.cancel_event.is_set():
                        cancelled = True
                        break
                    try:
                        idx, fname, res = fut.result()
                    except Exception:
                        continue
                    if res is None:
                        continue
                    done += 1
                    self.item_done.emit(idx, res)
                    self.progress.emit(done, total, fname)
        finally:
            ex.shutdown(wait=(not cancelled), cancel_futures=True)

        self.finished_all.emit(cancelled, done, total)


class BatchExportWorker(QThread):
    progress = Signal(str, int, int, str, bool, str)
    finished_export = Signal(str, dict, str)

    def __init__(
        self,
        job_id: str,
        items,
        out_dir: str,
        jpg_mode: str,
        keep_icc: bool,
        keep_exif: bool,
        copy_if_unchanged: bool,
        preserve_sharpness: bool,
        output_format: str,
        use_gpu: bool,
        watermark: Optional[engine.WatermarkConfig],
        max_workers: int,
    ):
        super().__init__()
        self.job_id = job_id
        self.items = items
        self.out_dir = out_dir
        self.jpg_mode = jpg_mode
        self.keep_icc = keep_icc
        self.keep_exif = keep_exif
        self.copy_if_unchanged = copy_if_unchanged
        self.preserve_sharpness = preserve_sharpness
        self.output_format = output_format
        self.use_gpu = use_gpu
        self.watermark = watermark
        self.max_workers = max_workers
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.cancel_event = threading.Event()

    def pause(self):
        self.pause_event.clear()

    def resume(self):
        self.pause_event.set()

    def cancel(self):
        self.cancel_event.set()
        self.pause_event.set()

    def run(self):
        summary = engine.batch_export_files(
            self.items,
            out_dir=self.out_dir,
            jpg_mode=self.jpg_mode,
            keep_icc=self.keep_icc,
            keep_exif=self.keep_exif,
            copy_if_unchanged=self.copy_if_unchanged,
            preserve_sharpness=self.preserve_sharpness,
            output_format=self.output_format,
            use_gpu=self.use_gpu,
            watermark=self.watermark,
            max_workers=self.max_workers,
            progress_cb=lambda d, t, name, ok, msg: self.progress.emit(self.job_id, d, t, name, ok, msg),
            pause_event=self.pause_event,
            cancel_event=self.cancel_event,
        )
        self.finished_export.emit(self.job_id, summary, self.out_dir)


# ---------------------------------------------------------------------------
# Live Logo Watermark Preview Widget (Inside Export Dialog)
# ---------------------------------------------------------------------------

class _ModelDownloadThread(QThread):
    prog = Signal(str, int, int)
    done_one = Signal(str, bool, str)
    done_all = Signal()

    def __init__(self, keys: List[str]):
        super().__init__()
        self.keys = list(keys)
        self.cancel_ev = threading.Event()

    def cancel(self):
        self.cancel_ev.set()

    def run(self):
        for k in self.keys:
            if self.cancel_ev.is_set():
                break
            ok, msg = engine.download_ai_model(
                k,
                progress_cb=lambda d, t, kk=k: self.prog.emit(kk, d, t),
                cancel_event=self.cancel_ev,
            )
            self.done_one.emit(k, ok, msg)
        engine.reload_ai_models()
        self.done_all.emit()


class AIModelsDialog(QDialog):
    """1-click offline AI model manager for GeoCalib (ECCV 2024) & OpenCV YuNet Face AI."""

    def __init__(self, main_win: "MainWindow", parent=None):
        super().__init__(parent)
        self.main_win = main_win
        self._dl_thread: Optional[_ModelDownloadThread] = None
        self.setWindowTitle("Model AI Offline — CNT Tilt")
        self.resize(680, 420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        hdr = QLabel("AI Cân Thẳng & Bảo Vệ Mặt Thế Hệ Mới (Chạy 100% Offline)")
        hdr.setStyleSheet("color: #f8fafc; font-size: 15px; font-weight: 800;")
        lay.addWidget(hdr)

        sub = QLabel(
            "• GeoCalib (ECCV 2024, ~60.7 MB): Ước lượng hướng trọng lực 3D, độ nghiêng Roll & đổ dọc Pitch từ ngữ cảnh ảnh — "
            "hiệu quả cao cả khi ảnh tiệc cưới phông hoa, rèm xếp ly hoặc xóa phông bokeh.\n"
            "• OpenCV YuNet (~0.23 MB): Nhận diện mặt nghiêng, góc tối & nhóm đông để bảo vệ đầu/vai không bị cắt lẹm."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(sub)

        ort_ok = engine.is_onnxruntime_available()
        ort_lbl = QLabel(
            "✓ onnxruntime đã sẵn sàng — có thể chạy GeoCalib AI ngay sau khi tải file."
            if ort_ok else
            "⚠ Chưa phát hiện onnxruntime — hãy chạy lệnh: .venv\\Scripts\\pip.exe install onnxruntime"
        )
        ort_lbl.setStyleSheet(
            f"color: {'#4ade80' if ort_ok else '#fbbf24'}; font-weight: 700; font-size: 11px;"
        )
        lay.addWidget(ort_lbl)

        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(8)
        lay.addLayout(self.cards_box, 1)

        self.pbar = QProgressBar()
        self.pbar.setVisible(False)
        lay.addWidget(self.pbar)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #fde047; font-size: 11px; font-weight: 600;")
        lay.addWidget(self.lbl_status)

        foot = QHBoxLayout()
        btn_dir = QPushButton(" Mở thư mục Model")
        btn_dir.setIcon(make_icon("folder_open", "#7dd3fc", 14))
        btn_dir.clicked.connect(lambda: open_folder_in_explorer(engine.get_models_dir()))
        foot.addWidget(btn_dir)
        foot.addStretch()

        self.btn_cancel = QPushButton("Hủy tải")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(lambda: self._dl_thread.cancel() if self._dl_thread else None)

        self.btn_dl_all = QPushButton("Tải tất cả Model AI")
        self.btn_dl_all.setObjectName("PrimaryBtn")
        self.btn_dl_all.clicked.connect(self._download_all_missing)

        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.accept)

        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_dl_all)
        foot.addWidget(btn_close)
        lay.addLayout(foot)

        self._refresh_cards()

    def _refresh_cards(self):
        while self.cards_box.count():
            it = self.cards_box.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()

        sts = engine.get_ai_models_status()
        missing = [k for k, v in sts.items() if not v["ready"]]
        self.btn_dl_all.setEnabled(len(missing) > 0)
        self.btn_dl_all.setText("✓ Đã đủ Model AI Pro" if not missing else f"Tải {len(missing)} Model còn thiếu")

        for key, info in sts.items():
            c = QFrame()
            c.setObjectName("PanelCard")
            hl = QHBoxLayout(c)
            hl.setContentsMargins(11, 9, 11, 9)
            hl.setSpacing(10)

            vc = QVBoxLayout()
            vc.setSpacing(2)
            t1 = QLabel(info["title"])
            t1.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 12px; border: none; background: transparent;")
            t2 = QLabel(info["desc"])
            t2.setWordWrap(True)
            t2.setStyleSheet("color: #94a3b8; font-size: 10.5px; border: none; background: transparent;")
            t3 = QLabel(f"File: {info['filename']}  •  Dung lượng: ~{info['expected_mb']} MB")
            t3.setStyleSheet("color: #64748b; font-size: 10px; border: none; background: transparent;")
            vc.addWidget(t1)
            vc.addWidget(t2)
            vc.addWidget(t3)
            hl.addLayout(vc, 1)

            if info["ready"]:
                badge = QLabel(f"✓ Sẵn sàng\n({info['actual_mb']} MB)")
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setStyleSheet("color: #4ade80; font-weight: 800; font-size: 11px; border: none; background: transparent;")
                hl.addWidget(badge)
            else:
                b_dl = QPushButton("Tải ngay")
                b_dl.clicked.connect(lambda checked=False, kk=key: self._start_download([kk]))
                hl.addWidget(b_dl)

            self.cards_box.addWidget(c)

    def _download_all_missing(self):
        sts = engine.get_ai_models_status()
        miss = [k for k, v in sts.items() if not v["ready"]]
        if miss:
            self._start_download(miss)

    def _start_download(self, keys: List[str]):
        if self._dl_thread and self._dl_thread.isRunning():
            return
        self.pbar.setVisible(True)
        self.pbar.setMaximum(100)
        self.pbar.setValue(0)
        self.btn_dl_all.setEnabled(False)
        self.btn_cancel.setVisible(True)

        self._dl_thread = _ModelDownloadThread(keys)
        self._dl_thread.prog.connect(self._on_dl_prog)
        self._dl_thread.done_one.connect(self._on_dl_one)
        self._dl_thread.done_all.connect(self._on_dl_done)
        self._dl_thread.start()

    def _on_dl_prog(self, key: str, done_b: int, tot_b: int):
        fname = engine.AI_MODEL_SPECS.get(key, {}).get("filename", key)
        if tot_b > 0:
            self.pbar.setValue(int(done_b * 100 / tot_b))
            self.pbar.setFormat(f"Đang tải {fname}: {done_b/(1024*1024):.1f} / {tot_b/(1024*1024):.1f} MB (%p%)")
        else:
            self.pbar.setFormat(f"Đang tải {fname}: {done_b/(1024*1024):.1f} MB")

    def _on_dl_one(self, key: str, ok: bool, msg: str):
        self.lbl_status.setText(("✓ " if ok else "⚠ ") + msg)
        self._refresh_cards()

    def _on_dl_done(self):
        self.pbar.setVisible(False)
        self.btn_cancel.setVisible(False)
        self._refresh_cards()
        self.main_win.refresh_ai_pro_pill()
        self.main_win._log(self.lbl_status.text() or "Đã cập nhật Model AI.")


class _UpdateCheckThread(QThread):
    checked = Signal(dict)

    def __init__(self, update_url: str):
        super().__init__()
        self.update_url = update_url

    def run(self):
        self.checked.emit(engine.check_for_app_update(self.update_url))


class _UpdateDownloadThread(QThread):
    prog = Signal(int, int, float)
    finished_dl = Signal(bool, str)

    def __init__(self, url: str, dest_path: str, sha256: str = "", verify_exe: bool = True):
        super().__init__()
        self.url = url
        self.dest_path = dest_path
        self.sha256 = sha256
        self.verify_exe = verify_exe
        self.cancel_ev = threading.Event()

    def cancel(self):
        self.cancel_ev.set()

    def run(self):
        ok, msg = engine.download_update_file(
            self.url,
            self.dest_path,
            expected_sha256=self.sha256,
            verify_pe_exe=self.verify_exe,
            progress_cb=lambda d, t, sp: self.prog.emit(d, t, sp),
            cancel_event=self.cancel_ev,
        )
        self.finished_dl.emit(ok, msg)


class UpdateDialog(QDialog):
    """1-Click Silent Zero-CMD Auto-Updater Dialog with TMV-Style Mandatory Restart at 100%."""

    def __init__(self, main_win: "MainWindow", initial_info: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.main_win = main_win
        self._info: Optional[Dict[str, Any]] = initial_info
        self._chk_thread: Optional[_UpdateCheckThread] = None
        self._dl_thread: Optional[_UpdateDownloadThread] = None
        self._must_restart: bool = False
        self._pending_exe_path: str = ""
        self._restart_triggered: bool = False
        self._restart_countdown: int = 3
        self._restart_timer = QTimer(self)
        self._restart_timer.setInterval(1000)
        self._restart_timer.timeout.connect(self._on_restart_tick)

        self.setWindowTitle(f"Cập nhật — CNT Tilt v{engine.APP_VERSION_STR}")
        self.resize(590, 380)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        top = QFrame()
        top.setObjectName("PanelCard")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 12, 14, 12)
        tl.setSpacing(12)

        ico_l = QLabel()
        ico_l.setPixmap(make_icon("logo", "#ffffff", 36).pixmap(36, 36))
        tl.addWidget(ico_l)

        vc = QVBoxLayout()
        vc.setSpacing(2)
        t_main = QLabel(f"CNT Tilt  (v{engine.APP_VERSION_STR})")
        t_main.setStyleSheet("color: #f8fafc; font-weight: 800; font-size: 14px; border: none; background: transparent;")
        self.lbl_state = QLabel("Bấm [Kiểm tra] để tìm phiên bản mới nhất.")
        self.lbl_state.setWordWrap(True)
        self.lbl_state.setStyleSheet("color: #94a3b8; font-size: 11.5px; border: none; background: transparent;")
        vc.addWidget(t_main)
        vc.addWidget(self.lbl_state)
        tl.addLayout(vc, 1)

        self.btn_recheck = QPushButton(" Kiểm tra")
        self.btn_recheck.setIcon(make_icon("update", "#7dd3fc", 14))
        self.btn_recheck.clicked.connect(self._run_check)
        tl.addWidget(self.btn_recheck)
        lay.addWidget(top)

        self.restart_banner = QFrame()
        self.restart_banner.setVisible(False)
        self.restart_banner.setStyleSheet(
            "QFrame { background-color: rgba(16, 185, 129, 0.14); border: 1.5px solid #22c55e; border-radius: 8px; }"
        )
        rbl = QVBoxLayout(self.restart_banner)
        rbl.setContentsMargins(12, 9, 12, 9)
        self.lbl_restart_notice = QLabel(
            "✓ Đã tải xong 100%! Bắt buộc khởi động lại để hoàn tất cập nhật (cài ngầm, không bật cửa sổ CMD)."
        )
        self.lbl_restart_notice.setWordWrap(True)
        self.lbl_restart_notice.setStyleSheet("color: #86efac; font-weight: 800; font-size: 12px; border: none; background: transparent;")
        rbl.addWidget(self.lbl_restart_notice)
        lay.addWidget(self.restart_banner)

        lbl_notes = QLabel("NỘI DUNG BẢN CẬP NHẬT:")
        lbl_notes.setObjectName("SectionTitle")
        lay.addWidget(lbl_notes)

        self.txt_notes = QTextEdit()
        self.txt_notes.setObjectName("LogBox")
        self.txt_notes.setReadOnly(True)
        self.txt_notes.setPlainText(
            "• Dữ liệu dự án, lịch sử và Model AI offline (GeoCalib + YuNet) được giữ nguyên 100%.\n"
            "• Khi tải đủ 100%, phần mềm sẽ bắt buộc khởi động lại và tự cài đặt ngầm (không hiện CMD)."
        )
        lay.addWidget(self.txt_notes, 1)

        self.pbar = QProgressBar()
        self.pbar.setVisible(False)
        lay.addWidget(self.pbar)

        foot = QHBoxLayout()
        self.btn_open_web = QPushButton("Mở trang phát hành")
        self.btn_open_web.setVisible(False)
        self.btn_open_web.clicked.connect(self._open_release_page)
        foot.addWidget(self.btn_open_web)
        foot.addStretch()

        self.btn_cancel_dl = QPushButton("Hủy tải")
        self.btn_cancel_dl.setObjectName("DangerBtn")
        self.btn_cancel_dl.setVisible(False)
        self.btn_cancel_dl.clicked.connect(lambda: self._dl_thread.cancel() if self._dl_thread else None)

        self.btn_apply = QPushButton(" Cập nhật ngay")
        self.btn_apply.setObjectName("ExportHeroBtn")
        self.btn_apply.setIcon(make_icon("update", "#0b0e14", 15))
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._on_apply_or_restart_clicked)

        self.btn_close = QPushButton("Đóng")
        self.btn_close.clicked.connect(self.accept)

        foot.addWidget(self.btn_cancel_dl)
        foot.addWidget(self.btn_apply)
        foot.addWidget(self.btn_close)
        lay.addLayout(foot)

        if initial_info is not None:
            self._apply_check_result(initial_info)
        elif self.main_win.get_update_url().strip():
            self._run_check()

    def reject(self):
        if self._must_restart:
            return
        super().reject()

    def closeEvent(self, event):
        if self._must_restart and not self._restart_triggered:
            event.ignore()
            return
        super().closeEvent(event)

    def _run_check(self):
        if self._must_restart:
            return
        url = self.main_win.get_update_url().strip()
        if not url:
            self.lbl_state.setText("Chưa có link nguồn cập nhật.")
            return
        if self._chk_thread and self._chk_thread.isRunning():
            return
        self.btn_recheck.setEnabled(False)
        self.lbl_state.setText("Đang kiểm tra phiên bản mới...")
        self.lbl_state.setStyleSheet("color: #38bdf8; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
        self._chk_thread = _UpdateCheckThread(url)
        self._chk_thread.checked.connect(self._on_checked)
        self._chk_thread.start()

    def _on_checked(self, info: Dict[str, Any]):
        self.btn_recheck.setEnabled(True)
        self._apply_check_result(info)
        self.main_win.on_update_info_received(info)

    def _apply_check_result(self, info: Dict[str, Any]):
        self._info = info
        if not info.get("ok"):
            self.lbl_state.setText("⚠ " + str(info.get("error") or "Không thể kiểm tra cập nhật."))
            self.lbl_state.setStyleSheet("color: #fbbf24; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
            self.btn_apply.setEnabled(False)
            return

        latest = str(info.get("latest_version", engine.APP_VERSION_STR))
        notes = str(info.get("notes") or "").strip()
        if notes:
            self.txt_notes.setPlainText(notes)
        self.btn_open_web.setVisible(bool(info.get("page_url")))

        if info.get("has_update"):
            sz_mb = float(info.get("asset_size") or 0) / (1024.0 * 1024.0)
            sz_txt = f" (~{sz_mb:.1f} MB)" if sz_mb >= 1.0 else ""
            self.lbl_state.setText(f"● Có bản mới v{latest}{sz_txt} — sẵn sàng cập nhật ngay!")
            self.lbl_state.setStyleSheet("color: #4ade80; font-size: 12px; font-weight: 800; border: none; background: transparent;")
            self.btn_apply.setEnabled(bool(info.get("download_url")))
            self.btn_apply.setText(f" Cập nhật lên v{latest}")
        else:
            self.lbl_state.setText(f"✓ Bạn đang dùng phiên bản mới nhất (v{engine.APP_VERSION_STR}).")
            self.lbl_state.setStyleSheet("color: #4ade80; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
            self.btn_apply.setEnabled(False)
            self.btn_apply.setText(" Đã là bản mới nhất")

    def _open_release_page(self):
        url = str((self._info or {}).get("page_url") or "").strip()
        if url:
            try:
                import webbrowser
                webbrowser.open(url)
            except Exception:
                pass

    def _on_apply_or_restart_clicked(self):
        if self._must_restart:
            self._execute_mandatory_restart()
        else:
            self._start_update_download()

    def _start_update_download(self):
        if not self._info or not self._info.get("download_url"):
            return
        if self._dl_thread and self._dl_thread.isRunning():
            return

        dl_url = str(self._info["download_url"])
        is_exe_asset = dl_url.split("?")[0].lower().endswith(".exe")
        if getattr(sys, "frozen", False) and is_exe_asset:
            dest_dir = os.path.dirname(os.path.abspath(sys.executable))
            dest_path = os.path.join(dest_dir, os.path.basename(sys.executable) + ".new")
            try:
                os.makedirs(dest_dir, exist_ok=True)
                test_f = os.path.join(dest_dir, ".cnt_write_test")
                with open(test_f, "w") as tf:
                    tf.write("ok")
                os.remove(test_f)
            except Exception:
                dest_path = os.path.join(engine.get_app_data_dir(), "CNT_Tilt_New.exe")
        else:
            fname = str(self._info.get("asset_name") or "CNT_Tilt_Update.exe")
            dest_path = os.path.join(engine.get_app_data_dir(), "updates", fname)

        self.pbar.setVisible(True)
        self.pbar.setMaximum(100)
        self.pbar.setValue(0)
        self.btn_apply.setEnabled(False)
        self.btn_recheck.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.btn_cancel_dl.setVisible(True)

        self._dl_thread = _UpdateDownloadThread(
            dl_url, dest_path, sha256=str(self._info.get("sha256") or ""), verify_exe=is_exe_asset
        )
        self._dl_thread.prog.connect(self._on_dl_prog)
        self._dl_thread.finished_dl.connect(self._on_dl_done)
        self._dl_thread.start()

    def _on_dl_prog(self, done_b: int, tot_b: int, speed_mbs: float):
        if tot_b > 0:
            pct = min(99, int(done_b * 100 / tot_b))
            self.pbar.setValue(pct)
            self.pbar.setFormat(
                f"Đang tải: {done_b/(1024*1024):.1f} / {tot_b/(1024*1024):.1f} MB  ({speed_mbs:.1f} MB/s)  %p%"
            )
        else:
            self.pbar.setFormat(f"Đang tải: {done_b/(1024*1024):.1f} MB ({speed_mbs:.1f} MB/s)")

    def _on_dl_done(self, ok: bool, path_or_err: str):
        self.btn_cancel_dl.setVisible(False)
        if not ok:
            self.pbar.setVisible(False)
            self.btn_recheck.setEnabled(True)
            self.btn_close.setEnabled(True)
            self.lbl_state.setText("⚠ " + path_or_err)
            self.lbl_state.setStyleSheet("color: #f87171; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
            self.btn_apply.setEnabled(True)
            return

        if getattr(sys, "frozen", False) and (path_or_err.lower().endswith(".new") or path_or_err.lower().endswith(".exe")):
            latest = str((self._info or {}).get("latest_version") or "")
            self._must_restart = True
            self._pending_exe_path = path_or_err
            self._restart_countdown = 3

            self.pbar.setVisible(True)
            self.pbar.setValue(100)
            self.pbar.setFormat("✓ Đã tải xong 100% — Bắt buộc khởi động lại!")
            self.pbar.setStyleSheet("QProgressBar::chunk { background-color: #22c55e; border-radius: 4px; }")
            self.restart_banner.setVisible(True)
            self.lbl_restart_notice.setText(
                f"✓ Đã tải xong 100% bản v{latest}! Bắt buộc khởi động lại để hoàn tất cập nhật (cài ngầm, không bật cửa sổ CMD)."
            )
            self.lbl_state.setText(f"✓ Tải xong 100% bản v{latest} — Bắt buộc khởi động lại!")
            self.lbl_state.setStyleSheet("color: #4ade80; font-size: 12px; font-weight: 800; border: none; background: transparent;")
            self.btn_recheck.setEnabled(False)
            self.btn_close.setVisible(False)
            self.btn_open_web.setVisible(False)
            self.btn_apply.setEnabled(True)
            self.btn_apply.setText(f" Khởi động lại ngay ({self._restart_countdown}s)")
            self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
            self.show()
            self._restart_timer.start()
        else:
            self.pbar.setVisible(False)
            self.btn_recheck.setEnabled(True)
            self.btn_close.setEnabled(True)
            QMessageBox.information(
                self,
                "Đã tải xong bản cập nhật",
                f"Đã tải bản mới về:\n{path_or_err}\n\n"
                "(Khi chạy từ bản đóng gói CNT Tilt.exe, phần mềm sẽ bắt buộc khởi động lại và tự cập nhật ngầm 0% CMD!)",
            )
            open_folder_in_explorer(os.path.dirname(path_or_err))
            self.accept()

    def _on_restart_tick(self):
        if self._restart_triggered:
            self._restart_timer.stop()
            return
        self._restart_countdown -= 1
        if self._restart_countdown <= 0:
            self._restart_timer.stop()
            self._execute_mandatory_restart()
        else:
            self.btn_apply.setText(f" Khởi động lại ngay ({self._restart_countdown}s)")

    def _execute_mandatory_restart(self):
        if self._restart_triggered:
            return
        self._restart_triggered = True
        self._restart_timer.stop()
        self.btn_apply.setEnabled(False)
        self.btn_apply.setText(" Đang khởi động lại...")

        if self.main_win is not None:
            self.main_win._save_settings_now()
            self.main_win._save_session_now()

        target_ver = str((self._info or {}).get("latest_version") or "")
        ok_swap, msg_swap = engine.launch_windows_exe_self_update(self._pending_exe_path, target_version=target_ver)
        if not ok_swap:
            self._restart_triggered = False
            self._must_restart = False
            self.btn_close.setVisible(True)
            self.btn_close.setEnabled(True)
            self.btn_apply.setEnabled(True)
            self.btn_apply.setText(" Thử khởi động lại")
            QMessageBox.warning(self, "Không thể tự thay file", msg_swap)
            open_folder_in_explorer(os.path.dirname(self._pending_exe_path))
            return

        self.lbl_state.setText("✓ Đang đóng bản cũ và mở bản mới (không hiện CMD)...")
        QApplication.processEvents()
        self._must_restart = False
        self.accept()
        if self.main_win is not None:
            QTimer.singleShot(80, self.main_win.close)
        QTimer.singleShot(380, lambda: os._exit(0))

class LogoPreviewWidget(QWidget):
    def __init__(self, sample_pm: Optional[QPixmap] = None, parent=None):
        super().__init__(parent)
        self.setFixedHeight(190)
        self._sample_pm = sample_pm if (sample_pm and not sample_pm.isNull()) else QPixmap()
        self._logo_pm = QPixmap()
        self._enabled = False
        self._position = "bottom_right"
        self._size_pct = 14.0
        self._opacity_pct = 85.0
        self._margin_pct = 3.0

    def set_logo_path(self, path: str):
        if path and os.path.isfile(path):
            bgra = engine.WatermarkRenderer._load_logo_bgra(path)
            if bgra is not None:
                rgba = np.ascontiguousarray(cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGBA))
                h, w, ch = rgba.shape
                qimg = QImage(rgba.data, w, h, ch * w, QImage.Format.Format_RGBA8888).copy()
                self._logo_pm = QPixmap.fromImage(qimg)
            else:
                self._logo_pm = QPixmap()
        else:
            self._logo_pm = QPixmap()
        self.update()

    def set_params(self, enabled: bool, position: str, size_pct: float, opacity_pct: float, margin_pct: float):
        self._enabled = enabled
        self._position = position
        self._size_pct = size_pct
        self._opacity_pct = opacity_pct
        self._margin_pct = margin_pct
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor("#2c3242"), 1.2))
        p.setBrush(QBrush(QColor("#0f1117")))
        p.drawRoundedRect(outer, 8.0, 8.0)

        # Draw a crisp 3:2 frame inside
        inner_bounds = outer.adjusted(10, 10, -10, -10)
        ar = 1.5
        if not self._sample_pm.isNull() and self._sample_pm.height() > 0:
            ar = self._sample_pm.width() / float(self._sample_pm.height())

        fw = min(inner_bounds.width(), inner_bounds.height() * ar)
        fh = fw / ar
        frame = QRectF(inner_bounds.center().x() - fw / 2.0, inner_bounds.center().y() - fh / 2.0, fw, fh)

        clip = QPainterPath()
        clip.addRoundedRect(frame, 6.0, 6.0)
        p.save()
        p.setClipPath(clip)

        if not self._sample_pm.isNull():
            src = cover_source_rect(self._sample_pm.width(), self._sample_pm.height(), frame.width(), frame.height(), v_bias=0.28)
            p.drawPixmap(frame, self._sample_pm, src)
        else:
            grad = QLinearGradient(frame.topLeft(), frame.bottomRight())
            grad.setColorAt(0.0, QColor("#252a38"))
            grad.setColorAt(1.0, QColor("#151821"))
            p.fillRect(frame, QBrush(grad))
            p.setPen(QColor("#475569"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(frame, Qt.AlignmentFlag.AlignCenter, "Khung xem trước vị trí Logo")

        # Draw Logo Preview
        if self._enabled and not self._logo_pm.isNull():
            short_edge = min(frame.width(), frame.height())
            lw = max(14.0, min(frame.width() * 0.85, short_edge * (self._size_pct / 100.0)))
            lh = lw * (self._logo_pm.height() / max(1.0, float(self._logo_pm.width())))
            if lh > frame.height() * 0.85:
                sc = (frame.height() * 0.85) / lh
                lw *= sc
                lh *= sc
            pad = short_edge * (self._margin_pct / 100.0)

            pos = self._position
            if pos == "bottom_left":
                lx, ly = frame.left() + pad, frame.bottom() - lh - pad
            elif pos == "top_left":
                lx, ly = frame.left() + pad, frame.top() + pad
            elif pos == "top_right":
                lx, ly = frame.right() - lw - pad, frame.top() + pad
            elif pos == "bottom_center":
                lx, ly = frame.center().x() - lw / 2.0, frame.bottom() - lh - pad
            elif pos == "center":
                lx, ly = frame.center().x() - lw / 2.0, frame.center().y() - lh / 2.0
            else:
                lx, ly = frame.right() - lw - pad, frame.bottom() - lh - pad

            p.setOpacity(max(0.05, min(1.0, self._opacity_pct / 100.0)))
            p.drawPixmap(QRectF(lx, ly, lw, lh), self._logo_pm, QRectF(self._logo_pm.rect()))
            p.setOpacity(1.0)
        elif self._enabled and self._logo_pm.isNull():
            p.setPen(QColor("#fbbf24"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(frame, Qt.AlignmentFlag.AlignCenter, "Chưa chọn file Logo PNG")

        p.restore()
        p.setPen(QPen(QColor("#334155"), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(frame, 6.0, 6.0)


# ---------------------------------------------------------------------------
# Dedicated Export Studio Dialog (Opens directly when clicking "Xuất"!)
# ---------------------------------------------------------------------------

class ExportSettingsDialog(QDialog):
    """Streamlined Studio Export Dialog (v8.3) — Prioritizes Original Quality + Collapsible Advanced."""

    def __init__(
        self,
        main_win: "MainWindow",
        default_dir: str,
        selected_count: int,
        total_count: int,
        default_scope: str = "selected",
        project_title: str = "",
        sample_pm: Optional[QPixmap] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.main_win = main_win
        self.default_scope = default_scope
        self.selected_count = selected_count
        self.total_count = total_count
        self.result_config: Optional[Dict[str, Any]] = None

        self.setWindowTitle(f"Xuất ảnh — {project_title or 'CNT Tilt'}")
        self.resize(740, 505)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 15)
        root.setSpacing(12)

        cols = QHBoxLayout()
        cols.setSpacing(14)

        # ============== LEFT COLUMN: Scope, Folder, Simple Quality Preset + Collapsible Advanced ==============
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        # 1. Scope Card (Clean 2-column horizontal pills!)
        if default_scope != "locked_project":
            card_sc = QFrame()
            card_sc.setObjectName("PanelCard")
            scl = QVBoxLayout(card_sc)
            scl.setContentsMargins(11, 10, 11, 10)
            scl.setSpacing(7)
            l_sc = QLabel("PHẠM VI XUẤT")
            l_sc.setObjectName("SectionTitle")
            scl.addWidget(l_sc)

            sc_row = QHBoxLayout()
            sc_row.setSpacing(6)
            self.btn_scope_sel = QPushButton(f"Đang chọn ({selected_count})")
            self.btn_scope_sel.setProperty("sensBtn", True)
            self.btn_scope_sel.setCheckable(True)
            self.btn_scope_sel.setFixedHeight(34)

            self.btn_scope_all = QPushButton(f"Toàn bộ ({total_count} ảnh)")
            self.btn_scope_all.setProperty("sensBtn", True)
            self.btn_scope_all.setCheckable(True)
            self.btn_scope_all.setFixedHeight(34)

            self.scope_grp = QButtonGroup(self)
            self.scope_grp.addButton(self.btn_scope_sel)
            self.scope_grp.addButton(self.btn_scope_all)

            if default_scope == "all" or selected_count <= 0:
                self.btn_scope_all.setChecked(True)
            else:
                self.btn_scope_sel.setChecked(True)
            self.btn_scope_sel.toggled.connect(self._refresh_scope_ui)
            self.btn_scope_all.toggled.connect(self._refresh_scope_ui)
            sc_row.addWidget(self.btn_scope_sel, 1)
            sc_row.addWidget(self.btn_scope_all, 1)
            scl.addLayout(sc_row)
            left_col.addWidget(card_sc)
        else:
            self.btn_scope_sel = None
            self.btn_scope_all = None

        # 2. Output Folder Card
        card_dir = QFrame()
        card_dir.setObjectName("PanelCard")
        cd = QVBoxLayout(card_dir)
        cd.setContentsMargins(11, 10, 11, 10)
        cd.setSpacing(6)
        l_dir = QLabel("THƯ MỤC LƯU ẢNH")
        l_dir.setObjectName("SectionTitle")
        cd.addWidget(l_dir)

        row_d = QHBoxLayout()
        row_d.setSpacing(6)
        self.txt_out_dir = QLineEdit(default_dir)
        self.txt_out_dir.setFixedHeight(30)
        self.txt_out_dir.setPlaceholderText("Chọn thư mục lưu ảnh sau khi xuất...")
        btn_browse = QPushButton(" Chọn...")
        btn_browse.setFixedHeight(30)
        btn_browse.setIcon(make_icon("folder_open", "#7dd3fc", 14))
        btn_browse.clicked.connect(self._browse_out_dir)
        row_d.addWidget(self.txt_out_dir, 1)
        row_d.addWidget(btn_browse)
        cd.addLayout(row_d)
        left_col.addWidget(card_dir)

        # 3. Clean Quality Card (Default = Keep Original Quality!)
        card_q = QFrame()
        card_q.setObjectName("PanelCard")
        cq = QVBoxLayout(card_q)
        cq.setContentsMargins(11, 10, 11, 10)
        cq.setSpacing(7)
        l_q = QLabel("CHẤT LƯỢNG ẢNH XUẤT")
        l_q.setObjectName("SectionTitle")
        cq.addWidget(l_q)

        self.btn_q_orig = QPushButton("✓  Giữ nguyên chất lượng ban đầu (Khuyên dùng)\n     Khớp đúng dung lượng & màu gốc · Ảnh 0° copy thẳng 100%")
        self.btn_q_orig.setProperty("choiceCard", True)
        self.btn_q_orig.setCheckable(True)
        self.btn_q_orig.setChecked(True)

        self.btn_q_studio = QPushButton("    Siêu nét tối đa Studio (Q=98 · 4:4:4)\n     Bù vi nét nhẹ sau khi xoay · Dung lượng lớn hơn gốc")
        self.btn_q_studio.setProperty("choiceCard", True)
        self.btn_q_studio.setCheckable(True)

        self.q_preset_grp = QButtonGroup(self)
        self.q_preset_grp.addButton(self.btn_q_orig)
        self.q_preset_grp.addButton(self.btn_q_studio)
        self.btn_q_orig.clicked.connect(lambda: self._apply_quality_preset("original"))
        self.btn_q_studio.clicked.connect(lambda: self._apply_quality_preset("studio"))
        cq.addWidget(self.btn_q_orig)
        cq.addWidget(self.btn_q_studio)

        # Collapsible Advanced Drawer (Hidden by default so dialog stays clean & effortless!)
        self.btn_adv_toggle = QPushButton("▸  Tùy chọn nâng cao (Định dạng · Nén JPG · GPU)")
        self.btn_adv_toggle.setCheckable(True)
        self.btn_adv_toggle.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #94a3b8; text-align: left; "
            "padding: 4px 2px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { color: #38bdf8; }"
        )
        self.btn_adv_toggle.toggled.connect(self._on_adv_toggled)
        cq.addWidget(self.btn_adv_toggle)

        self.adv_box = QWidget()
        self.adv_box.setVisible(False)
        adv_l = QVBoxLayout(self.adv_box)
        adv_l.setContentsMargins(2, 4, 2, 2)
        adv_l.setSpacing(6)

        row_jpg = QHBoxLayout()
        row_jpg.setSpacing(6)
        row_jpg.addWidget(QLabel("Nén JPG:"))
        self.cmb_jpg_mode = NoWheelComboBox()
        self.cmb_jpg_mode.addItem("Khớp gốc + giữ nét (~1.1x MB) ★", "smart_match")
        self.cmb_jpg_mode.addItem("Bằng đúng MB gốc (~1.0x MB)", "exact_match")
        self.cmb_jpg_mode.addItem("Nét cao cân bằng (Q=94)", "high_94")
        self.cmb_jpg_mode.addItem("Siêu nét (Q=98, 4:4:4)", "ultra_98")
        self.cmb_jpg_mode.addItem("Không nén (Q=100)", "max_100")
        row_jpg.addWidget(self.cmb_jpg_mode, 1)
        adv_l.addLayout(row_jpg)

        row_fmt = QHBoxLayout()
        row_fmt.setSpacing(6)
        row_fmt.addWidget(QLabel("Định dạng:"))
        self.cmb_out_format = NoWheelComboBox()
        self.cmb_out_format.addItem("Như file gốc (JPG)", "same")
        self.cmb_out_format.addItem("PNG Lossless", "png")
        self.cmb_out_format.addItem("TIFF Lossless", "tiff")
        row_fmt.addWidget(self.cmb_out_format, 1)
        adv_l.addLayout(row_fmt)

        row_hw = QHBoxLayout()
        row_hw.setSpacing(6)
        row_hw.addWidget(QLabel("Xử lý:"))
        self.cmb_hw_backend = NoWheelComboBox()
        self.cmb_hw_backend.addItem("Tự động (Ưu tiên GPU)", "auto")
        self.cmb_hw_backend.addItem("GPU (OpenCL)", "gpu_opencl")
        self.cmb_hw_backend.addItem("CPU đa luồng", "cpu")
        row_hw.addWidget(self.cmb_hw_backend, 1)

        row_hw.addWidget(QLabel("Luồng:"))
        self.spin_threads = NoWheelSpinBox()
        self.spin_threads.setRange(1, 16)
        self.spin_threads.setValue(4)
        self.spin_threads.setFixedWidth(48)
        self.spin_threads.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row_hw.addWidget(self.spin_threads)
        adv_l.addLayout(row_hw)

        self.tgl_keep_meta = ToggleRow("Giữ nguyên ICC + EXIF + DPI gốc", checked=True, accent="#10b981")
        self.tgl_copy_raw = ToggleRow("Copy thẳng gốc nếu 0° (0% nén)", checked=True, accent="#10b981")
        self.tgl_preserve_sharp = ToggleRow("Bù vi nét nhẹ sau khi xoay", checked=False, accent="#38bdf8")
        adv_l.addWidget(self.tgl_keep_meta)
        adv_l.addWidget(self.tgl_copy_raw)
        adv_l.addWidget(self.tgl_preserve_sharp)

        cq.addWidget(self.adv_box)
        cq.addStretch()
        left_col.addWidget(card_q, 1)
        cols.addLayout(left_col, 11)

        # ============== RIGHT COLUMN: Logo Watermark + Live Preview ==============
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        card_wm = QFrame()
        card_wm.setObjectName("PanelCard")
        cw = QVBoxLayout(card_wm)
        cw.setContentsMargins(11, 10, 11, 10)
        cw.setSpacing(7)

        l_w = QLabel("THÊM LOGO (WATERMARK PNG)")
        l_w.setObjectName("SectionTitle")
        cw.addWidget(l_w)

        self.tgl_wm_enabled = ToggleRow("Đóng dấu Logo khi xuất ảnh", checked=False, accent="#38bdf8")
        self.tgl_wm_enabled.toggled.connect(self._on_wm_changed)
        cw.addWidget(self.tgl_wm_enabled)

        row_logo = QHBoxLayout()
        row_logo.setSpacing(6)
        self.txt_logo_path = QLineEdit()
        self.txt_logo_path.setFixedHeight(29)
        self.txt_logo_path.setPlaceholderText("Chọn file Logo PNG nền trong suốt...")
        self.txt_logo_path.setReadOnly(True)
        btn_logo = QPushButton(" Chọn Logo")
        btn_logo.setFixedHeight(29)
        btn_logo.setIcon(make_icon("stamp", "#38bdf8", 14))
        btn_logo.clicked.connect(self._browse_logo)
        row_logo.addWidget(self.txt_logo_path, 1)
        row_logo.addWidget(btn_logo)
        cw.addLayout(row_logo)

        self.logo_preview = LogoPreviewWidget(sample_pm=sample_pm)
        cw.addWidget(self.logo_preview)

        lbl_pos = QLabel("Vị trí đặt Logo:")
        lbl_pos.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 700;")
        cw.addWidget(lbl_pos)

        pos_grid = QGridLayout()
        pos_grid.setSpacing(5)
        self.pos_group = QButtonGroup(self)
        self.pos_buttons: Dict[str, QPushButton] = {}
        pos_specs = [
            ("top_left", "Trên trái", 0, 0),
            ("center", "Chính giữa", 0, 1),
            ("top_right", "Trên phải", 0, 2),
            ("bottom_left", "Dưới trái", 1, 0),
            ("bottom_center", "Dưới giữa", 1, 1),
            ("bottom_right", "Dưới phải", 1, 2),
        ]
        for key, label, r, c in pos_specs:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setProperty("sensBtn", True)
            self.pos_group.addButton(b)
            self.pos_buttons[key] = b
            b.clicked.connect(self._on_wm_changed)
            pos_grid.addWidget(b, r, c)
        self.pos_buttons["bottom_right"].setChecked(True)
        cw.addLayout(pos_grid)

        row_wm_p = QHBoxLayout()
        row_wm_p.setSpacing(6)
        row_wm_p.addWidget(QLabel("Cỡ:"))
        self.spin_wm_size = NoWheelSpinBox()
        self.spin_wm_size.setRange(4, 45)
        self.spin_wm_size.setValue(14)
        self.spin_wm_size.setSuffix("%")
        self.spin_wm_size.setFixedWidth(58)
        self.spin_wm_size.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_wm_size.setToolTip("Tỷ lệ Logo theo cạnh ngắn của ảnh")
        self.spin_wm_size.valueChanged.connect(self._on_wm_changed)
        row_wm_p.addWidget(self.spin_wm_size)

        row_wm_p.addWidget(QLabel("Mờ:"))
        self.spin_wm_opacity = NoWheelSpinBox()
        self.spin_wm_opacity.setRange(10, 100)
        self.spin_wm_opacity.setValue(85)
        self.spin_wm_opacity.setSuffix("%")
        self.spin_wm_opacity.setFixedWidth(58)
        self.spin_wm_opacity.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_wm_opacity.valueChanged.connect(self._on_wm_changed)
        row_wm_p.addWidget(self.spin_wm_opacity)

        row_wm_p.addWidget(QLabel("Lề:"))
        self.spin_wm_margin = NoWheelDoubleSpinBox()
        self.spin_wm_margin.setRange(0.5, 12.0)
        self.spin_wm_margin.setDecimals(1)
        self.spin_wm_margin.setSingleStep(0.5)
        self.spin_wm_margin.setValue(3.0)
        self.spin_wm_margin.setSuffix("%")
        self.spin_wm_margin.setFixedWidth(58)
        self.spin_wm_margin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_wm_margin.valueChanged.connect(self._on_wm_changed)
        row_wm_p.addWidget(self.spin_wm_margin)
        row_wm_p.addStretch()
        cw.addLayout(row_wm_p)

        right_col.addWidget(card_wm, 1)
        cols.addLayout(right_col, 10)
        root.addLayout(cols, 1)

        # ============== FOOTER BUTTONS ==============
        foot = QHBoxLayout()
        hw_txt = main_win.hw_profile.summary_short if main_win.hw_profile else "Đang quét phần cứng..."
        lbl_hw = QLabel(f"Tăng tốc: {hw_txt}")
        lbl_hw.setStyleSheet("color: #64748b; font-size: 11px;")
        foot.addWidget(lbl_hw)
        foot.addStretch()

        btn_cancel = QPushButton("Hủy")
        btn_cancel.setFixedHeight(34)
        btn_cancel.clicked.connect(self.reject)

        self.btn_start_export = QPushButton(" Xuất ngay")
        self.btn_start_export.setFixedHeight(34)
        self.btn_start_export.setObjectName("ExportHeroBtn")
        self.btn_start_export.setIcon(make_icon("export", "#0b0e14", 15))
        self.btn_start_export.clicked.connect(self._on_confirm)

        foot.addWidget(btn_cancel)
        foot.addWidget(self.btn_start_export)
        root.addLayout(foot)

        self._load_defaults_from_settings()
        self._refresh_scope_ui()
        self._on_wm_changed()

    def _on_adv_toggled(self, checked: bool):
        self.adv_box.setVisible(checked)
        self.btn_adv_toggle.setText(
            ("▾  " if checked else "▸  ") + "Tùy chọn nâng cao (Định dạng · Nén JPG · GPU)"
        )

    def _apply_quality_preset(self, preset: str):
        is_orig = (preset == "original")
        self.btn_q_orig.setChecked(is_orig)
        self.btn_q_studio.setChecked(not is_orig)
        self.btn_q_orig.setText(
            ("✓  " if is_orig else "    ") + "Giữ nguyên chất lượng ban đầu (Khuyên dùng)\n     Khớp đúng dung lượng & màu gốc · Ảnh 0° copy thẳng 100%"
        )
        self.btn_q_studio.setText(
            ("✓  " if not is_orig else "    ") + "Siêu nét tối đa Studio (Q=98 · 4:4:4)\n     Bù vi nét nhẹ sau khi xoay · Dung lượng lớn hơn gốc"
        )
        idx_j = self.cmb_jpg_mode.findData("smart_match" if is_orig else "ultra_98")
        if idx_j >= 0:
            self.cmb_jpg_mode.setCurrentIndex(idx_j)
        idx_f = self.cmb_out_format.findData("same")
        if idx_f >= 0:
            self.cmb_out_format.setCurrentIndex(idx_f)
        self.tgl_keep_meta.setChecked(True)
        self.tgl_copy_raw.setChecked(True)
        self.tgl_preserve_sharp.setChecked(not is_orig)

    def _load_defaults_from_settings(self):
        s = self.main_win.history_mgr.load_settings()
        jpg_m = str(s.get("jpg_mode", "smart_match"))
        for cmb, key, default in [
            (self.cmb_jpg_mode, "jpg_mode", "smart_match"),
            (self.cmb_out_format, "output_format", "same"),
            (self.cmb_hw_backend, "hw_backend", "auto"),
        ]:
            idx = cmb.findData(s.get(key, default))
            if idx >= 0:
                cmb.setCurrentIndex(idx)

        rec_threads = self.main_win.hw_profile.recommended_workers if self.main_win.hw_profile else 4
        self.spin_threads.setValue(int(s.get("threads", rec_threads)))
        self.tgl_keep_meta.setChecked(bool(s.get("keep_meta", True)))
        self.tgl_copy_raw.setChecked(bool(s.get("copy_raw", True)))
        self.tgl_preserve_sharp.setChecked(bool(s.get("preserve_sharpness", False)))

        is_studio = (jpg_m in ("ultra_98", "max_100"))
        self.btn_q_orig.setChecked(not is_studio)
        self.btn_q_studio.setChecked(is_studio)
        self.btn_q_orig.setText(
            ("✓  " if not is_studio else "    ") + "Giữ nguyên chất lượng ban đầu (Khuyên dùng)\n     Khớp đúng dung lượng & màu gốc · Ảnh 0° copy thẳng 100%"
        )
        self.btn_q_studio.setText(
            ("✓  " if is_studio else "    ") + "Siêu nét tối đa Studio (Q=98 · 4:4:4)\n     Bù vi nét nhẹ sau khi xoay · Dung lượng lớn hơn gốc"
        )

        self.tgl_wm_enabled.setChecked(bool(s.get("wm_enabled", False)))
        lp = str(s.get("wm_logo_path", ""))
        self.txt_logo_path.setText(lp)
        self.logo_preview.set_logo_path(lp)
        pos_key = str(s.get("wm_position", "bottom_right"))
        if pos_key in self.pos_buttons:
            self.pos_buttons[pos_key].setChecked(True)
        self.spin_wm_size.setValue(int(s.get("wm_size_pct", 14)))
        self.spin_wm_opacity.setValue(int(s.get("wm_opacity_pct", 85)))
        self.spin_wm_margin.setValue(float(s.get("wm_margin_pct", 3.0)))

    def _get_wm_position(self) -> str:
        for k, b in self.pos_buttons.items():
            if b.isChecked():
                return k
        return "bottom_right"

    def _refresh_scope_ui(self):
        if self.btn_scope_sel is not None and self.btn_scope_all is not None:
            sel_on = self.btn_scope_sel.isChecked()
            self.btn_scope_sel.setText(("✓ " if sel_on else "") + f"Đang chọn ({self.selected_count})")
            self.btn_scope_all.setText(("✓ " if not sel_on else "") + f"Toàn bộ ({self.total_count} ảnh)")
            n = self.selected_count if sel_on else self.total_count
        else:
            n = self.total_count
        self.btn_start_export.setText(f" Xuất ngay ({n} ảnh)")

    def _browse_out_dir(self):
        cur = self.txt_out_dir.text().strip() or os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu ảnh sau khi xuất", cur)
        if d:
            self.txt_out_dir.setText(d)

    def _browse_logo(self):
        start_dir = os.path.dirname(self.txt_logo_path.text().strip()) if self.txt_logo_path.text().strip() else ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file Logo PNG (nên dùng nền trong suốt)", start_dir, "Ảnh Logo (*.png *.webp *.tif *.tiff *.jpg)"
        )
        if path:
            self.txt_logo_path.setText(path)
            self.logo_preview.set_logo_path(path)
            self.tgl_wm_enabled.setChecked(True)
            self._on_wm_changed()

    def _on_wm_changed(self, *_):
        self.logo_preview.set_params(
            enabled=self.tgl_wm_enabled.isChecked(),
            position=self._get_wm_position(),
            size_pct=float(self.spin_wm_size.value()),
            opacity_pct=float(self.spin_wm_opacity.value()),
            margin_pct=float(self.spin_wm_margin.value()),
        )

    def _on_confirm(self):
        out_dir = self.txt_out_dir.text().strip()
        if not out_dir:
            QMessageBox.warning(self, "Thiếu thư mục lưu", "Hãy chọn thư mục lưu ảnh sau khi xuất.")
            return

        wm_enabled = self.tgl_wm_enabled.isChecked()
        logo_path = self.txt_logo_path.text().strip()
        if wm_enabled and (not logo_path or not os.path.isfile(logo_path)):
            QMessageBox.warning(self, "Chưa chọn Logo", "Bạn đang bật [Đóng dấu Logo] nhưng chưa chọn file Logo PNG hợp lệ.")
            return

        scope = "all"
        if self.btn_scope_sel is not None and self.btn_scope_sel.isChecked():
            scope = "selected"

        wm_cfg = engine.WatermarkConfig(
            enabled=wm_enabled,
            logo_path=logo_path,
            position=self._get_wm_position(),
            size_pct=float(self.spin_wm_size.value()),
            opacity_pct=float(self.spin_wm_opacity.value()),
            margin_pct=float(self.spin_wm_margin.value()),
        )

        s = self.main_win.history_mgr.load_settings()
        s.update({
            "jpg_mode": str(self.cmb_jpg_mode.currentData() or "smart_match"),
            "output_format": str(self.cmb_out_format.currentData() or "same"),
            "hw_backend": str(self.cmb_hw_backend.currentData() or "auto"),
            "threads": self.spin_threads.value(),
            "keep_meta": self.tgl_keep_meta.isChecked(),
            "copy_raw": self.tgl_copy_raw.isChecked(),
            "preserve_sharpness": self.tgl_preserve_sharp.isChecked(),
            "wm_enabled": wm_enabled,
            "wm_logo_path": logo_path,
            "wm_position": wm_cfg.position,
            "wm_size_pct": int(wm_cfg.size_pct),
            "wm_opacity_pct": int(wm_cfg.opacity_pct),
            "wm_margin_pct": float(wm_cfg.margin_pct),
        })
        self.main_win.history_mgr.save_settings(s)
        self.main_win.apply_export_settings_from_dict(s)

        self.result_config = {
            "scope": scope,
            "out_dir": out_dir,
            "jpg_mode": s["jpg_mode"],
            "output_format": s["output_format"],
            "hw_backend": s["hw_backend"],
            "threads": s["threads"],
            "keep_meta": s["keep_meta"],
            "copy_raw": s["copy_raw"],
            "preserve_sharpness": s["preserve_sharpness"],
            "watermark": wm_cfg,
        }
        self.accept()

# ---------------------------------------------------------------------------
# Visual Filmstrip Delegate (ZERO Stretching — Exact Aspect-Preserving Cover!)
# ---------------------------------------------------------------------------

ROLE_REC_INDEX = Qt.ItemDataRole.UserRole + 1
ROLE_DISPLAY_NUM = Qt.ItemDataRole.UserRole + 2
ROLE_PATH = Qt.ItemDataRole.UserRole + 3


class FilmstripDelegate(QStyledItemDelegate):
    def __init__(self, main_win: "MainWindow", parent=None):
        super().__init__(parent)
        self.main_win = main_win

    def sizeHint(self, option, index) -> QSize:
        return QSize(148, 148)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = option.rect.adjusted(6, 4, -6, -4)
        rec_idx = index.data(ROLE_REC_INDEX)
        disp_num = index.data(ROLE_DISPLAY_NUM) or 1
        path = index.data(ROLE_PATH) or ""
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(rect), 8.0, 8.0)

        painter.save()
        painter.setClipPath(clip_path)
        painter.fillRect(rect, QColor("#1a1d24"))

        pm = self.main_win.get_cached_thumb(path)
        if pm is not None and not pm.isNull():
            src_r = cover_source_rect(pm.width(), pm.height(), rect.width(), rect.height(), v_bias=0.28)
            painter.drawPixmap(QRectF(rect), pm, src_r)
        else:
            painter.setPen(QColor("#3b4254"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "...")

        grad = QLinearGradient(rect.left(), rect.bottom() - 34, rect.left(), rect.bottom())
        grad.setColorAt(0.0, QColor(0, 0, 0, 0))
        grad.setColorAt(1.0, QColor(0, 0, 0, 185))
        painter.fillRect(QRect(rect.left(), rect.bottom() - 34, rect.width(), 34), QBrush(grad))
        painter.restore()

        num_txt = str(disp_num)
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        fm = painter.fontMetrics()
        nw = max(20, fm.horizontalAdvance(num_txt) + 10)
        num_rect = QRectF(rect.left() + 6, rect.bottom() - 24, nw, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(15, 18, 24, 195)))
        painter.drawRoundedRect(num_rect, 4.0, 4.0)
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, num_txt)

        if isinstance(rec_idx, int) and 0 <= rec_idx < len(self.main_win.records):
            rec = self.main_win.records[rec_idx]
            ang = engine.clean_zero(rec.params.angle_deg)
            vt = engine.clean_zero(rec.params.v_tilt)
            ht = engine.clean_zero(rec.params.h_tilt)
            changed = (abs(ang) >= 0.05 or abs(vt) >= 0.05 or abs(ht) >= 0.05)

            if changed:
                val_txt = f"{ang:+.1f}°" if abs(ang) >= 0.05 else (f"V{vt:+.1f}" if abs(vt) >= 0.05 else f"H{ht:+.1f}")
                vw = fm.horizontalAdvance(val_txt) + 10
                val_rect = QRectF(rect.right() - vw - 6, rect.bottom() - 24, vw, 18)
                bg_c = QColor(14, 116, 144, 225) if rec.params.is_manual else QColor(5, 150, 105, 225)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(bg_c))
                painter.drawRoundedRect(val_rect, 4.0, 4.0)
                painter.setPen(QColor("#ffffff"))
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.drawText(val_rect, Qt.AlignmentFlag.AlignCenter, val_txt)

            bx = rect.right() - 24
            by = rect.top() + 6
            if rec.analysis and rec.analysis.face_warning:
                self._draw_mini_badge(painter, bx, by, "!", QColor(217, 119, 6, 235), QColor("#ffffff"))
                by += 22
            elif rec.params.is_manual and changed:
                self._draw_mini_badge(painter, bx, by, "✎", QColor(20, 24, 33, 210), QColor("#38bdf8"))
                by += 22
            elif changed:
                self._draw_mini_badge(painter, bx, by, "✓", QColor(20, 24, 33, 210), QColor("#4ade80"))
                by += 22

            if rec.exported:
                self._draw_mini_badge(painter, bx, by, "↗", QColor(6, 95, 70, 230), QColor("#6ee7b7"))

        is_scanning = isinstance(rec_idx, int) and rec_idx in getattr(self.main_win, "_scanning_indices", set())
        if is_scanning:
            pulse = 0.55 + 0.45 * math.sin(time.perf_counter() * 7.5)
            painter.fillRect(QRectF(rect), QColor(14, 165, 233, int(34 * pulse)))
            painter.setPen(QPen(QColor(250, 204, 21, int(190 + 65 * pulse)), 2.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), 8.0, 8.0)
            scan_pill = QRectF(rect.left() + 6, rect.top() + 6, 44, 17)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(8, 12, 22, 225)))
            painter.drawRoundedRect(scan_pill, 4.0, 4.0)
            painter.setPen(QColor("#fde047"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.drawText(scan_pill, Qt.AlignmentFlag.AlignCenter, "AI...")
        elif selected:
            painter.setPen(QPen(QColor("#22d3ee"), 2.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), 8.0, 8.0)
        elif hovered:
            painter.setPen(QPen(QColor("#64748b"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 8.0, 8.0)
        else:
            painter.setPen(QPen(QColor("#262b36"), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(rect), 8.0, 8.0)

        painter.restore()

    def _draw_mini_badge(self, painter: QPainter, x: int, y: int, glyph: str, bg: QColor, fg: QColor):
        r = QRectF(x, y, 18, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg))
        painter.drawRoundedRect(r, 4.0, 4.0)
        painter.setPen(fg)
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, glyph)


# ---------------------------------------------------------------------------
# Project Dashboard Cards (100% Aspect-Preserving 2x2 Photo Collage!)
# ---------------------------------------------------------------------------

class CollagePreviewWidget(QWidget):
    """Draws a pixel-perfect 2x2 photo collage using floating-point cover_source_rect (ZERO stretching!)."""
    def __init__(self, preview_paths: List[str], main_win: "MainWindow", parent=None):
        super().__init__(parent)
        self.preview_paths = preview_paths[:4]
        self.main_win = main_win
        self.setFixedHeight(152)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        r = self.rect()
        path = QPainterPath()
        rad = 10.0
        path.moveTo(r.left(), r.bottom())
        path.lineTo(r.left(), r.top() + rad)
        path.quadTo(r.left(), r.top(), r.left() + rad, r.top())
        path.lineTo(r.right() - rad, r.top())
        path.quadTo(r.right(), r.top(), r.right(), r.top() + rad)
        path.lineTo(r.right(), r.bottom())
        path.closeSubpath()
        p.setClipPath(path)
        p.fillRect(r, QColor("#111318"))

        gap = 2.0
        hw = (r.width() - gap) / 2.0
        hh = (r.height() - gap) / 2.0
        cells = [
            QRectF(r.left(), r.top(), hw, hh),
            QRectF(r.left() + hw + gap, r.top(), r.width() - hw - gap, hh),
            QRectF(r.left(), r.top() + hh + gap, hw, r.height() - hh - gap),
            QRectF(r.left() + hw + gap, r.top() + hh + gap, r.width() - hw - gap, r.height() - hh - gap),
        ]

        for i, cell in enumerate(cells):
            p.fillRect(cell, QColor("#1b1e26"))
            pm = self.main_win.get_cached_thumb(self.preview_paths[i]) if i < len(self.preview_paths) else None
            if pm is not None and not pm.isNull() and pm.width() > 0 and pm.height() > 0:
                src_r = cover_source_rect(pm.width(), pm.height(), cell.width(), cell.height(), v_bias=0.28)
                p.drawPixmap(cell, pm, src_r)
            else:
                p.setPen(QPen(QColor("#303646"), 1.6))
                cx, cy = cell.center().x(), cell.center().y()
                p.drawRoundedRect(QRectF(cx - 11, cy - 9, 22, 18), 3, 3)


class ProjectCardWidget(QFrame):
    clicked_open = Signal(str)
    clicked_export = Signal(str)
    clicked_rename = Signal(str)
    clicked_delete = Signal(str)

    def __init__(self, session_info: Dict[str, Any], main_win: "MainWindow", is_active: bool = False, parent=None):
        super().__init__(parent)
        self.main_win = main_win
        self.session_id = str(session_info.get("session_id", ""))
        self.folder_path = str(session_info.get("folder_path", ""))
        self.folder_name = str(session_info.get("folder_name", "Dự án"))

        self.setObjectName("ProjectCardActive" if is_active else "ProjectCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(238)
        self.setMinimumWidth(210)
        self.setMaximumWidth(285)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 8)
        lay.setSpacing(6)

        self.collage = CollagePreviewWidget(session_info.get("preview_paths", []), main_win)
        lay.addWidget(self.collage)

        body = QVBoxLayout()
        body.setContentsMargins(10, 2, 8, 2)
        body.setSpacing(3)

        row_top = QHBoxLayout()
        row_top.setSpacing(4)
        lbl_name = QLabel(self.folder_name)
        lbl_name.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 13px; background: transparent;")
        lbl_name.setToolTip(self.folder_path)

        btn_more = QPushButton()
        btn_more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_more.setIcon(make_icon("more", "#94a3b8", 16))
        btn_more.setFixedSize(26, 22)
        btn_more.setStyleSheet("background: transparent; border: none;")
        btn_more.clicked.connect(self._open_menu)

        row_top.addWidget(lbl_name, 1)
        row_top.addWidget(btn_more)
        body.addLayout(row_top)

        total = int(session_info.get("total", 0))
        fixed = int(session_info.get("fixed", 0))
        lbl_cnt = QLabel(f"{total} ảnh  •  Đã nắn: {fixed}")
        lbl_cnt.setStyleSheet("color: #94a3b8; font-size: 11px; background: transparent;")
        body.addWidget(lbl_cnt)

        row_bot = QHBoxLayout()
        lbl_time = QLabel(f"Cập nhật: {session_info.get('updated_at', '')}")
        lbl_time.setStyleSheet("color: #64748b; font-size: 10px; background: transparent;")

        btn_exp = QPushButton()
        btn_exp.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_exp.setIcon(make_icon("export", "#94a3b8", 15))
        btn_exp.setFixedSize(26, 24)
        btn_exp.setToolTip("Xuất nhanh dự án này")
        btn_exp.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 5px; } QPushButton:hover { background: #262c3a; }")
        btn_exp.clicked.connect(lambda: self.clicked_export.emit(self.session_id))

        row_bot.addWidget(lbl_time, 1)
        row_bot.addWidget(btn_exp)
        body.addLayout(row_bot)

        lay.addLayout(body)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked_open.emit(self.session_id)
        super().mousePressEvent(event)

    def _open_menu(self):
        menu = QMenu(self)
        act_open = QAction("Mở chỉnh sửa", self)
        act_open.triggered.connect(lambda: self.clicked_open.emit(self.session_id))
        act_exp = QAction("Xuất toàn bộ dự án...", self)
        act_exp.triggered.connect(lambda: self.clicked_export.emit(self.session_id))
        act_ren = QAction("Đổi tên dự án", self)
        act_ren.triggered.connect(lambda: self.clicked_rename.emit(self.session_id))
        act_dir = QAction("Mở thư mục gốc trên máy", self)
        act_dir.triggered.connect(lambda: open_folder_in_explorer(self.folder_path))
        act_del = QAction("Xóa khỏi danh sách dự án", self)
        act_del.triggered.connect(lambda: self.clicked_delete.emit(self.session_id))

        menu.addAction(act_open)
        menu.addAction(act_exp)
        menu.addSeparator()
        menu.addAction(act_ren)
        menu.addAction(act_dir)
        menu.addSeparator()
        menu.addAction(act_del)
        menu.exec(self.cursor().pos())
        QTimer.singleShot(0, self.main_win._restore_workspace_focus)


# ---------------------------------------------------------------------------
# Export Queue & Details Dialog ("Chi tiết xuất")
# ---------------------------------------------------------------------------

class ExportDetailsDialog(QDialog):
    def __init__(self, main_win: "MainWindow", parent=None):
        super().__init__(parent)
        self.main_win = main_win
        self.setWindowTitle("Chi tiết xuất — Quản lý tiến trình")
        self.resize(840, 520)
        self._active_tab = "running"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        tab_box = QFrame()
        tab_box.setStyleSheet("background-color: #14161c; border: 1px solid #262a35; border-radius: 8px;")
        tb_l = QHBoxLayout(tab_box)
        tb_l.setContentsMargins(3, 3, 3, 3)
        tb_l.setSpacing(3)

        self.btn_tab_run = QPushButton("Đang chạy (0)")
        self.btn_tab_run.setCheckable(True)
        self.btn_tab_run.setChecked(True)
        self.btn_tab_run.setProperty("segTab", True)
        self.btn_tab_done = QPushButton("Hoàn tất (0)")
        self.btn_tab_done.setCheckable(True)
        self.btn_tab_done.setProperty("segTab", True)

        self.tab_grp = QButtonGroup(self)
        self.tab_grp.addButton(self.btn_tab_run)
        self.tab_grp.addButton(self.btn_tab_done)
        self.btn_tab_run.clicked.connect(lambda: self._switch_tab("running"))
        self.btn_tab_done.clicked.connect(lambda: self._switch_tab("done"))
        tb_l.addWidget(self.btn_tab_run)
        tb_l.addWidget(self.btn_tab_done)
        top.addWidget(tab_box)

        top.addStretch()

        self.btn_resume_all = QPushButton(" Tiếp tục tất cả")
        self.btn_resume_all.setIcon(make_icon("play", "#e2e8f0", 14))
        self.btn_resume_all.clicked.connect(self.main_win.resume_all_exports)

        self.btn_pause_all = QPushButton(" Tạm dừng tất cả")
        self.btn_pause_all.setIcon(make_icon("pause", "#e2e8f0", 14))
        self.btn_pause_all.clicked.connect(self.main_win.pause_all_exports)

        self.btn_clear_done = QPushButton("Xóa lịch sử xong")
        self.btn_clear_done.setVisible(False)
        self.btn_clear_done.clicked.connect(self.main_win.clear_completed_exports)

        top.addWidget(self.btn_resume_all)
        top.addWidget(self.btn_pause_all)
        top.addWidget(self.btn_clear_done)
        lay.addLayout(top)

        hdr = QFrame()
        hdr.setStyleSheet("border-bottom: 1px solid #2b303d; padding-bottom: 6px;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(10, 2, 10, 4)
        for text, stretch in [("Tên dự án", 3), ("Thời gian xuất", 2), ("Thời lượng", 1), ("Tiến độ", 3), ("Thao tác", 2)]:
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #94a3b8; font-weight: 700; font-size: 12px;")
            hl.addWidget(lbl, stretch)
        lay.addWidget(hdr)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.rows_widget = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 4, 0, 4)
        self.rows_layout.setSpacing(6)
        self.scroll.setWidget(self.rows_widget)
        lay.addWidget(self.scroll, 1)

        self._tick = QTimer(self)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self.refresh_view)
        self._tick.start()

    def _switch_tab(self, tab: str):
        self._active_tab = tab
        self.btn_resume_all.setVisible(tab == "running")
        self.btn_pause_all.setVisible(tab == "running")
        self.btn_clear_done.setVisible(tab == "done")
        self.refresh_view()

    def show_running_tab(self):
        self.btn_tab_run.setChecked(True)
        self._switch_tab("running")

    def show_done_tab(self):
        self.btn_tab_done.setChecked(True)
        self._switch_tab("done")

    def refresh_view(self):
        running_jobs = [j for j in self.main_win.active_export_jobs if j.status in ("running", "paused")]
        done_hist = self.main_win.history_mgr.load_export_history()
        self.btn_tab_run.setText(f"Đang chạy ({len(running_jobs)})")
        self.btn_tab_done.setText(f"Hoàn tất ({len(done_hist)})")

        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if self._active_tab == "running":
            if not running_jobs:
                self._add_empty_state("Không có tiến trình xuất nào đang chạy")
            else:
                for job in running_jobs:
                    self.rows_layout.addWidget(self._build_running_row(job))
                self.rows_layout.addStretch()
        else:
            if not done_hist:
                self._add_empty_state("Không có bản ghi xuất")
            else:
                for rec in done_hist:
                    self.rows_layout.addWidget(self._build_done_row(rec))
                self.rows_layout.addStretch()

    def _add_empty_state(self, msg: str):
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.setContentsMargins(0, 70, 0, 70)
        ico = QLabel()
        ico.setPixmap(make_icon("progress", "#475569", 44).pixmap(44, 44))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl = QLabel(msg)
        lbl.setStyleSheet("color: #64748b; font-size: 13px; margin-top: 8px;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(ico)
        bl.addWidget(lbl)
        self.rows_layout.addWidget(box, 1)

    def _fmt_dur(self, sec: float) -> str:
        s = int(max(0, round(sec)))
        return f"{s}s" if s < 60 else f"{s // 60}p {s % 60:02d}s"

    def _build_running_row(self, job: ExportJobRecord) -> QFrame:
        row = QFrame()
        row.setStyleSheet("QFrame { background-color: #1c1f27; border: 1px solid #2a2f3d; border-radius: 8px; }")
        hl = QHBoxLayout(row)
        hl.setContentsMargins(10, 9, 10, 9)

        name_col = QVBoxLayout()
        l1 = QLabel(job.project_name)
        l1.setStyleSheet("color: #f8fafc; font-weight: 700; border: none;")
        l2 = QLabel(f"{job.backend_txt} • {job.current_file or 'Đang chuẩn bị...'}")
        l2.setStyleSheet("color: #94a3b8; font-size: 11px; border: none;")
        name_col.addWidget(l1)
        name_col.addWidget(l2)
        hl.addLayout(name_col, 3)

        lbl_time = QLabel(job.started_at)
        lbl_time.setStyleSheet("color: #cbd5e1; border: none;")
        hl.addWidget(lbl_time, 2)

        lbl_dur = QLabel(self._fmt_dur(time.perf_counter() - job.started_ts))
        lbl_dur.setStyleSheet("color: #38bdf8; font-weight: 700; border: none;")
        hl.addWidget(lbl_dur, 1)

        prog_col = QVBoxLayout()
        bar = QProgressBar()
        bar.setMaximum(max(1, job.total))
        bar.setValue(job.done)
        bar.setFormat(f"{job.done}/{job.total} ({int(job.done / max(1, job.total) * 100)}%)")
        st_lbl = QLabel("⏸ Đang tạm dừng" if job.status == "paused" else "● Đang xuất...")
        st_lbl.setStyleSheet(f"color: {'#fbbf24' if job.status == 'paused' else '#4ade80'}; font-size: 10px; font-weight: 700; border: none;")
        prog_col.addWidget(bar)
        prog_col.addWidget(st_lbl)
        hl.addLayout(prog_col, 3)

        act_row = QHBoxLayout()
        act_row.setSpacing(5)
        btn_pp = QPushButton(" Tiếp" if job.status == "paused" else " Dừng")
        btn_pp.setIcon(make_icon("play" if job.status == "paused" else "pause", "#4ade80" if job.status == "paused" else "#fbbf24", 13))
        btn_pp.clicked.connect(lambda: self.main_win.toggle_pause_export_job(job.job_id))

        btn_cancel = QPushButton(" Hủy")
        btn_cancel.setIcon(make_icon("stop", "#f87171", 13))
        btn_cancel.setStyleSheet("background-color: #451a1a; border-color: #991b1b; color: #fecaca;")
        btn_cancel.clicked.connect(lambda: self.main_win.cancel_export_job(job.job_id))
        act_row.addWidget(btn_pp)
        act_row.addWidget(btn_cancel)
        hl.addLayout(act_row, 2)
        return row

    def _build_done_row(self, rec: Dict[str, Any]) -> QFrame:
        row = QFrame()
        row.setStyleSheet("QFrame { background-color: #191c24; border: 1px solid #262b38; border-radius: 8px; }")
        hl = QHBoxLayout(row)
        hl.setContentsMargins(10, 8, 10, 8)

        name_col = QVBoxLayout()
        l1 = QLabel(str(rec.get("project_name", "Dự án")))
        l1.setStyleSheet("color: #f8fafc; font-weight: 700; border: none;")
        wm_txt = " • Có Logo" if rec.get("has_logo") else ""
        l2 = QLabel(f"{rec.get('backend', '')}{wm_txt} • Copy gốc 0°: {rec.get('copied_raw', 0)}")
        l2.setStyleSheet("color: #64748b; font-size: 11px; border: none;")
        name_col.addWidget(l1)
        name_col.addWidget(l2)
        hl.addLayout(name_col, 3)

        lbl_time = QLabel(str(rec.get("finished_at", "")))
        lbl_time.setStyleSheet("color: #94a3b8; border: none;")
        hl.addWidget(lbl_time, 2)

        lbl_dur = QLabel(self._fmt_dur(float(rec.get("duration_sec", 0.0))))
        lbl_dur.setStyleSheet("color: #cbd5e1; border: none;")
        hl.addWidget(lbl_dur, 1)

        is_cancelled = bool(rec.get("cancelled", False))
        badge_txt = f"⏹ Đã hủy ({rec.get('ok', 0)}/{rec.get('total', 0)})" if is_cancelled else f"✓ Hoàn tất {rec.get('ok', 0)}/{rec.get('total', 0)} ảnh"
        lbl_prog = QLabel(badge_txt)
        lbl_prog.setStyleSheet(f"color: {'#fbbf24' if is_cancelled else '#4ade80'}; font-weight: 700; border: none;")
        hl.addWidget(lbl_prog, 3)

        out_dir = str(rec.get("out_dir", ""))
        btn_open = QPushButton(" Mở thư mục")
        btn_open.setIcon(make_icon("folder_open", "#7dd3fc", 14))
        btn_open.clicked.connect(lambda: open_folder_in_explorer(out_dir))
        hl.addWidget(btn_open, 2)
        return row


# ---------------------------------------------------------------------------
# Color-Managed Crisp Comparison Viewport
# ---------------------------------------------------------------------------

class CompareViewport(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(340, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._before_pm: QPixmap = QPixmap()
        self._after_pm: QPixmap = QPixmap()
        self._view_mode: str = "split"
        self._peek_before: bool = False
        self._split_ratio: float = 0.5
        self._dragging_split: bool = False
        self._panning: bool = False
        self._last_mouse: QPointF = QPointF()
        self._zoom: float = 1.0
        self._pan: QPointF = QPointF(0.0, 0.0)
        self._warning_text: str = ""
        self._status_badge: str = ""

        # Live 60fps On-Photo AI Scanning Effect & Completion Snap Flash
        self._scanning: bool = False
        self._scan_start_ts: float = 0.0
        self._scan_phase: float = 0.0
        self._scan_title: str = "AI đang phân tích..."
        self._scan_sub: str = ""
        self._scan_done: int = 0
        self._scan_total: int = 0
        self._flash_until_ts: float = 0.0
        self._flash_text: str = ""
        self._flash_color: QColor = QColor("#34d399")

        self._fx_timer = QTimer(self)
        self._fx_timer.setInterval(16)  # Smooth 60fps
        self._fx_timer.timeout.connect(self._on_fx_tick)

    def is_scanning(self) -> bool:
        return bool(self._scanning)

    def start_scan_effect(self, title: str = "AI đang phân tích...", sub: str = "", done: int = 0, total: int = 1):
        was_scanning = self._scanning
        self._scanning = True
        if not was_scanning:
            self._scan_start_ts = time.perf_counter()
        self._scan_title = title
        self._scan_sub = sub
        self._scan_done = max(0, int(done))
        self._scan_total = max(1, int(total))
        self._flash_until_ts = 0.0
        if not self._fx_timer.isActive():
            self._fx_timer.start()
        self.update()

    def update_scan_progress(self, done: int, total: int, filename: str = ""):
        self._scan_done = max(0, int(done))
        self._scan_total = max(1, int(total))
        if self._scan_total > 1:
            self._scan_title = f"AI đang cân {self._scan_done}/{self._scan_total} ảnh"
            self._scan_sub = filename
        else:
            self._scan_title = "AI đang cân thẳng..."
            self._scan_sub = filename
        if self._scanning:
            self.update()

    def stop_scan_effect(self, flash_success: bool = True, flash_text: str = "", is_warning: bool = False):
        self._scanning = False
        if flash_success:
            self._flash_until_ts = time.perf_counter() + 0.55
            self._flash_text = flash_text
            self._flash_color = QColor("#fbbf24") if is_warning else QColor("#34d399")
            if not self._fx_timer.isActive():
                self._fx_timer.start()
        else:
            self._flash_until_ts = 0.0
            self._fx_timer.stop()
        self.update()

    def _on_fx_tick(self):
        now = time.perf_counter()
        if self._scanning:
            self._scan_phase = now - self._scan_start_ts
            self.update()
        elif now < self._flash_until_ts:
            self.update()
        else:
            self._fx_timer.stop()
            self.update()

    def set_images(self, before_pm: QPixmap, after_pm: QPixmap, warning_text: str = "", status_badge: str = ""):
        self._before_pm = before_pm
        self._after_pm = after_pm
        self._warning_text = warning_text
        self._status_badge = status_badge
        self.update()

    def set_view_mode(self, mode: str):
        self._view_mode = mode
        self.update()

    def set_peek_before(self, peek: bool):
        if self._peek_before != peek:
            self._peek_before = peek
            self.update()

    def reset_zoom(self):
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self.update()

    def _compute_image_rect(self, pm: QPixmap, bounds: QRectF) -> QRectF:
        if pm.isNull() or bounds.width() <= 0 or bounds.height() <= 0:
            return QRectF()
        pw, ph = float(pm.width()), float(pm.height())
        scale = min(bounds.width() / pw, bounds.height() / ph) * self._zoom
        dw, dh = pw * scale, ph * scale
        cx = bounds.center().x() + self._pan.x()
        cy = bounds.center().y() + self._pan.y()
        return QRectF(cx - dw / 2.0, cy - dh / 2.0, dw, dh)

    def _draw_pill(
        self,
        painter: QPainter,
        x: float,
        y: float,
        text: str,
        bg: QColor,
        fg: QColor = QColor("#ffffff"),
        border: Optional[QColor] = None,
        mono: bool = False,
    ):
        font = QFont("Cascadia Mono" if mono else "Segoe UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 18
        th = fm.height() + 8
        rect = QRectF(x, y, tw, th)
        painter.setPen(QPen(border, 1.0) if border is not None else Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg))
        painter.drawRoundedRect(rect, th / 2.0, th / 2.0)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_scan_overlay(self, painter: QPainter, img_rect: QRectF):
        """Renders 60fps cinematic AI laser sweep, breathing studio viewfinder brackets & glass HUD directly on the photo."""
        if img_rect.isNull() or img_rect.width() < 24 or img_rect.height() < 24:
            return
        t = self._scan_phase
        # Smooth eased ping-pong vertical sweep (period ~1.85s)
        u = 0.5 - 0.5 * math.cos(t * 3.4)
        going_down = math.sin(t * 3.4) >= 0.0
        beam_y = img_rect.top() + u * img_rect.height()
        pulse = 0.5 + 0.5 * math.sin(t * 6.0)

        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(img_rect, 6.0, 6.0)
        painter.setClipPath(clip)

        # 1. Soft obsidian dim layer so luminous cyan/gold scan beams pop on bright wedding attire
        painter.fillRect(img_rect, QColor(5, 9, 18, 56))

        # 2. Subtle pulsing precision alignment grid
        grid_alpha = int(20 + 24 * pulse)
        painter.setPen(QPen(QColor(56, 189, 248, grid_alpha), 1.0))
        for frac in (0.25, 0.50, 0.75):
            gx = img_rect.left() + img_rect.width() * frac
            gy = img_rect.top() + img_rect.height() * frac
            painter.drawLine(QPointF(gx, img_rect.top()), QPointF(gx, img_rect.bottom()))
            painter.drawLine(QPointF(img_rect.left(), gy), QPointF(img_rect.right(), gy))

        # 3. Trailing luminous scan curtain behind the laser line
        trail_h = max(46.0, img_rect.height() * 0.22)
        if going_down:
            curtain_rect = QRectF(img_rect.left(), beam_y - trail_h, img_rect.width(), trail_h)
            grad = QLinearGradient(0, beam_y - trail_h, 0, beam_y)
            grad.setColorAt(0.0, QColor(34, 211, 238, 0))
            grad.setColorAt(0.65, QColor(34, 211, 238, 36))
            grad.setColorAt(1.0, QColor(250, 204, 21, 108))
        else:
            curtain_rect = QRectF(img_rect.left(), beam_y, img_rect.width(), trail_h)
            grad = QLinearGradient(0, beam_y, 0, beam_y + trail_h)
            grad.setColorAt(0.0, QColor(250, 204, 21, 108))
            grad.setColorAt(0.35, QColor(34, 211, 238, 36))
            grad.setColorAt(1.0, QColor(34, 211, 238, 0))
        painter.fillRect(curtain_rect, QBrush(grad))

        # 4. Crisp glowing dual-layer horizontal laser scan beam (Gold-Cyan studio sheen)
        beam_grad = QLinearGradient(img_rect.left(), beam_y, img_rect.right(), beam_y)
        beam_grad.setColorAt(0.0, QColor(34, 211, 238, 60))
        beam_grad.setColorAt(0.22, QColor(56, 189, 248, 235))
        beam_grad.setColorAt(0.50, QColor(254, 240, 138, 255))
        beam_grad.setColorAt(0.78, QColor(56, 189, 248, 235))
        beam_grad.setColorAt(1.0, QColor(34, 211, 238, 60))
        painter.setPen(QPen(QBrush(beam_grad), 5.5))
        painter.drawLine(QPointF(img_rect.left(), beam_y), QPointF(img_rect.right(), beam_y))
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1.6))
        painter.drawLine(QPointF(img_rect.left(), beam_y), QPointF(img_rect.right(), beam_y))

        # 5. Breathing Studio Viewfinder Corner Brackets
        inset = 14.0 + 4.0 * pulse
        arm = max(18.0, min(34.0, min(img_rect.width(), img_rect.height()) * 0.08))
        x0, y0 = img_rect.left() + inset, img_rect.top() + inset
        x1, y1 = img_rect.right() - inset, img_rect.bottom() - inset
        br_col = QColor(250, 204, 21, int(185 + 65 * pulse))
        painter.setPen(QPen(br_col, 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for p1, p2, p3 in [
            (QPointF(x0, y0 + arm), QPointF(x0, y0), QPointF(x0 + arm, y0)),
            (QPointF(x1 - arm, y0), QPointF(x1, y0), QPointF(x1, y0 + arm)),
            (QPointF(x0, y1 - arm), QPointF(x0, y1), QPointF(x0 + arm, y1)),
            (QPointF(x1 - arm, y1), QPointF(x1, y1), QPointF(x1, y1 - arm)),
        ]:
            painter.drawLine(p1, p2)
            painter.drawLine(p2, p3)

        # 6. Rotating Micro Horizon Reticle at Photo Center
        cx, cy = img_rect.center().x(), img_rect.center().y()
        ret_r = 22.0
        painter.setPen(QPen(QColor(56, 189, 248, int(110 + 90 * pulse)), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), ret_r, ret_r)
        spin_deg = int((t * 240.0) % 360)
        painter.setPen(QPen(QColor(250, 204, 21, 235), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(cx - ret_r, cy - ret_r, ret_r * 2, ret_r * 2), -spin_deg * 16, 105 * 16)
        painter.drawArc(QRectF(cx - ret_r, cy - ret_r, ret_r * 2, ret_r * 2), (-spin_deg + 180) * 16, 105 * 16)

        # 7. Translucent Liquid-Glass Floating Scan HUD Pill (Bottom-Center of Photo)
        has_batch = self._scan_total > 1
        title_txt = self._scan_title
        sub_txt = self._scan_sub
        f_title = QFont("Segoe UI", 10, QFont.Weight.Bold)
        f_sub = QFont("Cascadia Mono", 8.5, QFont.Weight.DemiBold)
        painter.setFont(f_title)
        w_t = painter.fontMetrics().horizontalAdvance(title_txt)
        painter.setFont(f_sub)
        w_s = painter.fontMetrics().horizontalAdvance(sub_txt) if sub_txt else 0
        hud_w = max(210.0, min(img_rect.width() - 32.0, max(w_t, w_s) + 64.0))
        hud_h = 56.0 if (has_batch or sub_txt) else 38.0
        hud_x = cx - hud_w / 2.0
        hud_y = min(img_rect.bottom() - hud_h - 18.0, self.height() - hud_h - 48.0)
        hud_rect = QRectF(hud_x, hud_y, hud_w, hud_h)

        painter.setPen(QPen(QColor(56, 189, 248, 155), 1.3))
        painter.setBrush(QBrush(QColor(9, 12, 20, 224)))
        painter.drawRoundedRect(hud_rect, 12.0, 12.0)

        # Spinning gold ring icon on left of HUD
        ic_x = hud_rect.left() + 22.0
        ic_y = hud_rect.top() + (19.0 if (has_batch or sub_txt) else hud_h / 2.0)
        painter.setPen(QPen(QColor(56, 189, 248, 70), 2.2))
        painter.drawEllipse(QPointF(ic_x, ic_y), 8.0, 8.0)
        painter.setPen(QPen(QColor("#facc15"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(ic_x - 8, ic_y - 8, 16, 16), -int((t * 320.0) % 360) * 16, 130 * 16)

        painter.setFont(f_title)
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(
            QRectF(hud_rect.left() + 38.0, hud_rect.top() + (6.0 if (has_batch or sub_txt) else 0.0), hud_w - 48.0, 24.0 if (has_batch or sub_txt) else hud_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            title_txt,
        )

        if sub_txt:
            painter.setFont(f_sub)
            painter.setPen(QColor("#94a3b8"))
            painter.drawText(
                QRectF(hud_rect.left() + 38.0, hud_rect.top() + 26.0, hud_w - 48.0, 16.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                sub_txt,
            )

        if has_batch:
            bar_r = QRectF(hud_rect.left() + 14.0, hud_rect.bottom() - 9.0, hud_w - 28.0, 4.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 28)))
            painter.drawRoundedRect(bar_r, 2.0, 2.0)
            frac = min(1.0, max(0.04, float(self._scan_done) / float(max(1, self._scan_total))))
            fill_r = QRectF(bar_r.left(), bar_r.top(), bar_r.width() * frac, bar_r.height())
            fg_grad = QLinearGradient(fill_r.left(), 0, fill_r.right(), 0)
            fg_grad.setColorAt(0.0, QColor("#38bdf8"))
            fg_grad.setColorAt(1.0, QColor("#facc15"))
            painter.setBrush(QBrush(fg_grad))
            painter.drawRoundedRect(fill_r, 2.0, 2.0)

        painter.restore()

    def _draw_completion_flash(self, painter: QPainter, img_rect: QRectF):
        """Brief tactile emerald/amber confirmation halo right after AI snaps the image straight."""
        rem = self._flash_until_ts - time.perf_counter()
        if rem <= 0.0 or img_rect.isNull():
            return
        alpha_f = min(1.0, rem / 0.55)
        eased = alpha_f * alpha_f
        painter.save()
        col = QColor(self._flash_color)
        col.setAlpha(int(215 * eased))
        painter.setPen(QPen(col, 3.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(img_rect.adjusted(2, 2, -2, -2), 6.0, 6.0)
        if self._flash_text:
            bg = QColor(9, 14, 22, int(220 * alpha_f))
            fg = QColor(self._flash_color)
            fg.setAlpha(int(255 * alpha_f))
            bd = QColor(self._flash_color)
            bd.setAlpha(int(170 * alpha_f))
            font = QFont("Segoe UI", 9.5, QFont.Weight.Bold)
            painter.setFont(font)
            tw = painter.fontMetrics().horizontalAdvance(self._flash_text) + 26
            self._draw_pill(
                painter,
                img_rect.center().x() - tw / 2.0,
                img_rect.top() + 14.0,
                self._flash_text,
                bg,
                fg,
                border=bd,
            )
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#090b0f"))

        if self._before_pm.isNull() and self._after_pm.isNull():
            painter.setPen(QColor("#64748b"))
            painter.setFont(QFont("Segoe UI", 11))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Chọn một ảnh bên trái hoặc kéo thả thư mục ảnh vào cửa sổ\n"
                "(Giữ Shift / Ctrl + Click để chọn nhiều ảnh • Giữ Space xem ảnh gốc • Phím A cân ảnh • F5 cân toàn bộ)",
            )
            return

        pad = 14.0
        canvas = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        fx_target_rect = QRectF()

        if self._peek_before:
            rect = self._compute_image_rect(self._before_pm, canvas)
            fx_target_rect = rect
            painter.drawPixmap(rect, self._before_pm, QRectF(self._before_pm.rect()))
            self._draw_pill(painter, 18, 18, "ĐANG XEM ẢNH GỐC (Space)", QColor(14, 17, 24, 228), border=QColor("#475569"))
        elif self._view_mode == "after":
            pm = self._after_pm if not self._after_pm.isNull() else self._before_pm
            rect = self._compute_image_rect(pm, canvas)
            fx_target_rect = rect
            painter.drawPixmap(rect, pm, QRectF(pm.rect()))
            self._draw_pill(painter, 18, 18, "SAU KHI NẮN", QColor(6, 78, 59, 225), QColor("#a7f3d0"), border=QColor("#10b981"))
        elif self._view_mode == "side_by_side":
            gap = 10.0
            half_w = (canvas.width() - gap) / 2.0
            left_b = QRectF(canvas.left(), canvas.top(), half_w, canvas.height())
            right_b = QRectF(canvas.left() + half_w + gap, canvas.top(), half_w, canvas.height())

            painter.save()
            painter.setClipRect(left_b)
            painter.fillRect(left_b, QColor("#10131a"))
            r_left = self._compute_image_rect(self._before_pm, left_b)
            if not r_left.isNull():
                painter.drawPixmap(r_left, self._before_pm, QRectF(self._before_pm.rect()))
            painter.restore()
            self._draw_pill(painter, left_b.left() + 8, left_b.top() + 8, "ẢNH GỐC", QColor(14, 17, 24, 225), border=QColor("#334155"))

            painter.save()
            painter.setClipRect(right_b)
            painter.fillRect(right_b, QColor("#10131a"))
            pm_a = self._after_pm if not self._after_pm.isNull() else self._before_pm
            r_right = self._compute_image_rect(pm_a, right_b)
            fx_target_rect = r_right
            if not r_right.isNull():
                painter.drawPixmap(r_right, pm_a, QRectF(pm_a.rect()))
            painter.restore()
            self._draw_pill(painter, right_b.left() + 8, right_b.top() + 8, "SAU KHI NẮN", QColor(6, 78, 59, 225), QColor("#a7f3d0"), border=QColor("#10b981"))
        else:
            pm_b = self._before_pm
            pm_a = self._after_pm if not self._after_pm.isNull() else self._before_pm
            ref_rect = self._compute_image_rect(pm_a, canvas)
            fx_target_rect = ref_rect
            split_x = ref_rect.left() + ref_rect.width() * self._split_ratio

            painter.save()
            painter.setClipRect(QRectF(split_x, 0, self.width() - split_x, self.height()))
            painter.drawPixmap(ref_rect, pm_a, QRectF(pm_a.rect()))
            painter.restore()

            painter.save()
            painter.setClipRect(QRectF(0, 0, split_x, self.height()))
            painter.drawPixmap(ref_rect, pm_b, QRectF(pm_b.rect()))
            painter.restore()

            painter.setPen(QPen(QColor("#22d3ee"), 2.0))
            painter.drawLine(QPointF(split_x, ref_rect.top()), QPointF(split_x, ref_rect.bottom()))

            cy = ref_rect.center().y()
            handle_r = 15.0
            painter.setBrush(QBrush(QColor("#0b1120")))
            painter.setPen(QPen(QColor("#22d3ee"), 2.0))
            painter.drawEllipse(QPointF(split_x, cy), handle_r, handle_r)
            painter.setPen(QColor("#e2e8f0"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(QRectF(split_x - handle_r, cy - handle_r, handle_r * 2, handle_r * 2), Qt.AlignmentFlag.AlignCenter, "◀▶")

            self._draw_pill(painter, max(16.0, ref_rect.left() + 8), max(16.0, ref_rect.top() + 8), "ẢNH GỐC", QColor(14, 17, 24, 220), border=QColor("#334155"))
            self._draw_pill(painter, min(self.width() - 124.0, ref_rect.right() - 114), max(16.0, ref_rect.top() + 8), "SAU KHI NẮN", QColor(6, 78, 59, 225), QColor("#a7f3d0"), border=QColor("#10b981"))

        # Render live AI scan overlay OR completion halo directly on top of the active photo
        if self._scanning:
            self._draw_scan_overlay(painter, fx_target_rect)
        elif time.perf_counter() < self._flash_until_ts:
            self._draw_completion_flash(painter, fx_target_rect)

        if self._status_badge:
            self._draw_pill(
                painter, 16, self.height() - 36, self._status_badge,
                QColor(11, 14, 22, 232), QColor("#cbd5e1"), border=QColor("#252d3f"), mono=True
            )

        if self._warning_text and not self._scanning:
            font = QFont("Segoe UI", 9, QFont.Weight.Bold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = min(self.width() - 32, fm.horizontalAdvance(self._warning_text) + 32)
            rect = QRectF((self.width() - tw) / 2.0, 14.0, tw, 30)
            painter.setPen(QPen(QColor("#f59e0b"), 1.5))
            painter.setBrush(QBrush(QColor(69, 26, 3, 235)))
            painter.drawRoundedRect(rect, 15.0, 15.0)
            painter.setPen(QColor("#fde68a"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "⚠  " + self._warning_text)

    def _split_x_pixel(self) -> float:
        pad = 14.0
        canvas = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        pm = self._after_pm if not self._after_pm.isNull() else self._before_pm
        ref = self._compute_image_rect(pm, canvas)
        return ref.left() + ref.width() * self._split_ratio

    def _update_split_from_x(self, x: float):
        pad = 14.0
        canvas = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        pm = self._after_pm if not self._after_pm.isNull() else self._before_pm
        ref = self._compute_image_rect(pm, canvas)
        if ref.width() > 1:
            self._split_ratio = float(np.clip((x - ref.left()) / ref.width(), 0.02, 0.98))
            self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._view_mode == "split" and not self._peek_before and abs(pos.x() - self._split_x_pixel()) <= 20:
                self._dragging_split = True
                self.setCursor(Qt.CursorShape.SplitHCursor)
                return
            if self._zoom > 1.01:
                self._panning = True
                self._last_mouse = pos
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            elif self._view_mode == "split" and not self._peek_before:
                self._dragging_split = True
                self._update_split_from_x(pos.x())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._dragging_split:
            self._update_split_from_x(pos.x())
            return
        if self._panning:
            self._pan += pos - self._last_mouse
            self._last_mouse = pos
            self.update()
            return
        if self._view_mode == "split" and not self._peek_before and not self._before_pm.isNull():
            if abs(pos.x() - self._split_x_pixel()) <= 16:
                self.setCursor(Qt.CursorShape.SplitHCursor)
            elif self._zoom > 1.01:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._dragging_split = False
        self._panning = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.reset_zoom()
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if self._before_pm.isNull():
            return
        delta = event.angleDelta().y()
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        new_zoom = float(np.clip(self._zoom * factor, 1.0, 6.0))
        if abs(new_zoom - 1.0) < 0.04:
            self._zoom = 1.0
            self._pan = QPointF(0.0, 0.0)
        else:
            self._zoom = new_zoom
        self.update()


# ---------------------------------------------------------------------------
# Modern Studio Obsidian Stylesheet
# ---------------------------------------------------------------------------

def build_studio_qss() -> str:
    """Obsidian Studio Pro Stylesheet synced 1:1 with CNT Pick v6.0 (with crisp HiDPI vector check & chevron PNGs)."""
    assets = ensure_qss_control_icons(engine.get_app_data_dir())
    chk_url = assets["check"]
    chev_url = assets["chevron"]
    return f"""
QMainWindow, QDialog, QWidget {{
    background-color: #08090c;
    color: #f3f4f6;
    font-family: "Segoe UI Variable Text", "Segoe UI", Arial, sans-serif;
    font-size: 12px;
}}
QFrame#TopHeader {{
    background-color: #0b0d11;
    border-bottom: 1px solid #202532;
}}
QFrame#InspectorShell {{
    background-color: #0e1015;
    border-left: 1px solid #202532;
}}
QFrame#IconRail {{
    background-color: #08090c;
    border-left: 1px solid #1b202c;
}}
QFrame#FilmstripShell {{
    background-color: #0e1015;
    border-right: 1px solid #202532;
}}
QFrame#PanelCard {{
    background-color: #14171f;
    border: 1px solid #202532;
    border-radius: 10px;
}}
QFrame#ProjectCard {{
    background-color: #14171f;
    border: 1.5px solid #202532;
    border-radius: 11px;
}}
QFrame#ProjectCard:hover {{
    border: 1.5px solid #38bdf8;
    background-color: #191d27;
}}
QFrame#ProjectCardActive {{
    background-color: #171c26;
    border: 2px solid #eab308;
    border-radius: 11px;
}}
QPushButton#AddProjectTile {{
    background-color: #0e1015;
    border: 1.5px dashed #2d3548;
    border-radius: 11px;
    color: #cbd5e1;
    font-weight: 600;
    font-size: 13px;
}}
QPushButton#AddProjectTile:hover {{
    background-color: #14171f;
    border-color: #38bdf8;
    color: #ffffff;
}}
QLabel {{
    background: transparent;
}}
QLabel#SectionTitle {{
    color: #8b95a5;
    font-family: "Segoe UI Variable Display", "Segoe UI", Arial, sans-serif;
    font-weight: 800;
    font-size: 9.8px;
    letter-spacing: 0.85px;
    background: transparent;
}}
QLabel#InspectorHeader {{
    color: #f8fafc;
    font-family: "Segoe UI Variable Display", "Segoe UI", Arial, sans-serif;
    font-weight: 800;
    font-size: 14px;
    background: transparent;
}}
QCheckBox {{
    spacing: 8px;
    color: #f3f4f6;
    font-size: 11.4px;
    font-weight: 500;
    padding: 3px 5px;
    border-radius: 6px;
    background: transparent;
}}
QCheckBox:hover {{
    background-color: rgba(148, 163, 184, 0.10);
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #3b475e;
    background-color: #0d1118;
}}
QCheckBox::indicator:hover {{
    border-color: #3b82f6;
}}
QCheckBox::indicator:checked {{
    border: 1.5px solid #3b82f6;
    background-color: #3b82f6;
    image: url("{chk_url}");
}}
QPushButton {{
    background-color: #14171f;
    color: #e2e8f0;
    border: 1px solid #202532;
    border-radius: 8px;
    padding: 4px 10px;
    min-height: 20px;
    font-size: 11.4px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #191d27;
    border-color: #2d3548;
    color: #ffffff;
}}
QPushButton:pressed {{
    background-color: #0a0c10;
}}
QPushButton:disabled {{
    background-color: #10131a;
    color: #475569;
    border-color: #1a1f2b;
}}
QPushButton:checked {{
    background-color: #3b82f6;
    border: 1px solid #60a5fa;
    color: #ffffff;
}}
QPushButton[segTab="true"] {{
    background-color: transparent;
    color: #8b95a5;
    border: none;
    border-radius: 6px;
    padding: 4px 12px;
    min-height: 18px;
    font-weight: 700;
    font-size: 11.4px;
}}
QPushButton[segTab="true"]:hover {{
    color: #f3f4f6;
}}
QPushButton[segTab="true"]:checked {{
    background-color: #3b82f6;
    color: #ffffff;
    border: none;
}}
QPushButton[railBtn="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 0px;
}}
QPushButton[railBtn="true"]:hover {{
    background-color: #191d27;
    border-color: #202532;
}}
QPushButton[railBtn="true"]:checked {{
    background-color: rgba(59, 130, 246, 0.18);
    border: 1.5px solid #38bdf8;
}}
QPushButton#ExportHeroBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #facc15, stop:1 #eab308);
    color: #090c10;
    border: 1px solid #fde047;
    border-radius: 8px;
    padding: 4px 13px;
    min-height: 22px;
    font-size: 11.6px;
    font-weight: 800;
}}
QPushButton#ExportHeroBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fde047, stop:1 #facc15);
}}
QPushButton#ProgressPillBtn {{
    background-color: #14171f;
    border: 1px solid #202532;
    border-radius: 8px;
    color: #e2e8f0;
    padding: 4px 11px;
    min-height: 22px;
    font-size: 11.4px;
    font-weight: 600;
}}
QPushButton#ProgressPillBtn:hover {{
    background-color: #191d27;
    border-color: #2d3548;
}}
QPushButton[choiceCard="true"] {{
    background-color: #0d1017;
    color: #94a3b8;
    border: 1.2px solid #202532;
    border-radius: 8px;
    padding: 6px 10px;
    text-align: left;
    font-weight: 600;
    font-size: 11.4px;
}}
QPushButton[choiceCard="true"]:hover {{
    background-color: #151923;
    border-color: #2d3548;
    color: #f8fafc;
}}
QPushButton[choiceCard="true"]:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(37, 99, 235, 0.28), stop:1 rgba(56, 189, 248, 0.20));
    border: 1.5px solid #38bdf8;
    color: #ffffff;
    font-weight: 700;
}}
QPushButton[sensBtn="true"] {{
    background-color: #0d1017;
    color: #94a3b8;
    border: 1.2px solid #202532;
    border-radius: 7px;
    padding: 4px 7px;
    font-weight: 600;
    font-size: 11px;
}}
QPushButton[sensBtn="true"]:hover {{
    border-color: #2d3548;
    color: #f3f4f6;
}}
QPushButton[sensBtn="true"]:checked {{
    background-color: #3b82f6;
    border: 1.2px solid #60a5fa;
    color: #ffffff;
    font-weight: 700;
}}
QPushButton#PrimaryBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #60a5fa, stop:1 #2563eb);
    border: 1px solid #60a5fa;
    color: #ffffff;
    border-radius: 8px;
    padding: 6px 11px;
    font-weight: 700;
}}
QPushButton#PrimaryBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #60a5fa, stop:1 #1d4ed8);
}}
QPushButton#BatchHeroBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #2563eb);
    border: 1px solid #8b5cf6;
    color: #ffffff;
    border-radius: 8px;
    padding: 6px 11px;
    font-weight: 700;
}}
QPushButton#BatchHeroBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #3b82f6);
}}
QPushButton#OnlineBtn {{
    background-color: rgba(124, 58, 237, 0.22);
    border: 1px solid rgba(167, 139, 250, 0.55);
    color: #ddd6fe;
    border-radius: 8px;
    padding: 6px 10px;
    font-weight: 700;
}}
QPushButton#OnlineBtn:hover {{
    background-color: #6d28d9;
    color: #ffffff;
}}
QPushButton#DangerBtn {{
    background-color: #991b1b;
    border: 1px solid #ef4444;
    border-radius: 8px;
    color: #ffffff;
    font-weight: 700;
}}
QPushButton#MiniResetBtn {{
    padding: 2px 5px;
    font-size: 10.5px;
    min-width: 22px;
    max-width: 26px;
}}
QListWidget#FilmstripList {{
    background-color: #08090c;
    border: none;
    outline: none;
}}
QMenu {{
    background-color: #14171f;
    border: 1px solid #3b82f6;
    border-radius: 9px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: #3b82f6;
    color: #ffffff;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #202532;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #3b82f6;
    border: 2px solid #08090c;
    width: 13px;
    height: 13px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{
    background: #facc15;
}}
QSlider::sub-page:horizontal {{
    background: #3b82f6;
    border-radius: 2px;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: #0a0c10;
    color: #f3f4f6;
    border: 1px solid #202532;
    border-radius: 7px;
    padding: 4px 8px;
    min-height: 19px;
    font-size: 11.4px;
    font-weight: 600;
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0px;
    height: 0px;
    border: none;
    background: transparent;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border-color: #2d3548;
}}
QComboBox {{
    padding-right: 24px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{chev_url}");
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: #14171f;
    color: #f3f4f6;
    border: 1px solid #3b82f6;
    border-radius: 7px;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}}
QDoubleSpinBox#ManualInput {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    color: #38bdf8;
    font-weight: 800;
    padding: 2px 5px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: #3b82f6;
}}
QTextEdit#LogBox {{
    background-color: #0a0c10;
    border: 1px solid #202532;
    border-radius: 8px;
    color: #cbd5e1;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10.5px;
    padding: 7px;
}}
QProgressBar {{
    background-color: #0a0c10;
    border: 1px solid #202532;
    border-radius: 5px;
    text-align: center;
    height: 17px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
}}
QProgressBar::chunk {{
    background-color: #3b82f6;
    border-radius: 4px;
}}
QStatusBar {{
    background-color: #0b0d11;
    border-top: 1px solid #202532;
    color: #8b95a5;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10.5px;
}}
QSplitter::handle {{
    background-color: #202532;
}}
QSplitter::handle:hover {{
    background-color: #3b82f6;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 7px;
}}
QScrollBar::handle:vertical {{
    background: #202532;
    min-height: 28px;
    border-radius: 3px;
}}
QScrollBar::handle:vertical:hover {{
    background: #2d3548;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
"""


# ---------------------------------------------------------------------------
# Main Studio Application Window (V6.0)
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CNT Tilt")
        self.setWindowIcon(_load_app_window_icon())
        self.setMinimumSize(1060, 660)
        self.setAcceptDrops(True)

        self.history_mgr = engine.SessionHistoryManager()
        self.hw_profile: Optional[engine.HardwareProfile] = None
        self.records: List[ImageRecord] = []
        self.visible_indices: List[int] = []
        self.current_index: int = -1
        self.current_folder: str = ""
        self.current_project_id: str = ""
        self.current_project_name: str = ""

        # Runtime export/hardware preferences (configured inside Export Dialog!)
        self._hw_backend: str = "auto"
        self._threads: int = 4
        self._preserve_sharpness: bool = False

        # Caches: 1920px preview cache + 240px aspect-preserving thumbnail cache
        self._proxy_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._max_proxy_cache = 24
        self._thumb_cache: Dict[str, QPixmap] = {}
        self._prefetch_pool = ThreadPoolExecutor(max_workers=2)

        self._updating_controls = False
        self._show_overlay = True
        self._filter_mode = "all"
        self._preset_tab = "system"
        self._hw_worker: Optional[HardwareDetectWorker] = None
        self._thumb_worker: Optional[ThumbnailBatchWorker] = None
        self._collage_worker: Optional[ThumbnailBatchWorker] = None
        self._analyze_worker: Optional[BatchAnalyzeWorker] = None
        self._scanning_indices: set[int] = set()
        self._scan_old_states: Dict[int, Tuple[float, float, float, bool]] = {}
        self._scan_done_count: int = 0
        self._scan_batch_total: int = 0
        self._scan_single_target: int = -1
        self._scan_force_online: bool = False
        self._filmstrip_fx_timer = QTimer(self)
        self._filmstrip_fx_timer.setInterval(65)
        self._filmstrip_fx_timer.timeout.connect(lambda: self.file_list.viewport().update() if self._scanning_indices else self._filmstrip_fx_timer.stop())
        self.active_export_jobs: List[ExportJobRecord] = []
        self._export_dialog: Optional[ExportDetailsDialog] = None
        self._update_info: Optional[Dict[str, Any]] = None
        self._update_check_worker: Optional[_UpdateCheckThread] = None

        self._undo_stack: List[Tuple[int, Tuple[float, float, float, bool], Tuple[float, float, float, bool]]] = []
        self._redo_stack: List[Tuple[int, Tuple[float, float, float, bool], Tuple[float, float, float, bool]]] = []
        self._slider_drag_start_state: Optional[Tuple[int, Tuple[float, float, float, bool]]] = None

        self._hq_preview_timer = QTimer(self)
        self._hq_preview_timer.setSingleShot(True)
        self._hq_preview_timer.setInterval(100)
        self._hq_preview_timer.timeout.connect(lambda: self._render_current_preview(fast_interactive=False))

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(350)
        self._autosave_timer.timeout.connect(self._save_session_now)

        self._build_ui()
        self._lock_chrome_no_focus()
        self._bind_shortcuts()
        self._load_saved_settings()
        self._fit_window_to_screen()

        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.installEventFilter(self)
        self.refresh_ai_pro_pill()
        self._start_hardware_scan(force_refresh=False, silent=True)
        self._refresh_projects_dashboard()
        self._auto_recover_last_session()
        QTimer.singleShot(2800, self._check_update_silently)

    def _fit_window_to_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            w = min(avail.width() - 20, max(1120, int(avail.width() * 0.94)))
            h = min(avail.height() - 20, max(700, int(avail.height() * 0.92)))
            self.resize(w, h)
            self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)
            left_w = 186
            right_w = 370
            center_w = max(460, w - left_w - right_w - 20)
            self.edit_splitter.setSizes([left_w, center_w, right_w])

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ============== TOP STUDIO HEADER BAR (Synced 1:1 with CNT Pick v6.0) ==============
        header = QFrame()
        header.setObjectName("TopHeader")
        header.setFixedHeight(48)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 7, 12, 7)
        hl.setSpacing(8)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(make_icon("logo", "#ffffff", 26).pixmap(26, 26))
        brand_txt = QLabel("CNT TILT")
        brand_txt.setStyleSheet(
            'font-family: "Segoe UI Variable Display", "Segoe UI", Arial, sans-serif; '
            'color: #f8fafc; font-weight: 900; font-size: 13.5px; letter-spacing: 0.9px; background: transparent;'
        )
        ver_lbl = QLabel(f"v{engine.APP_VERSION_STR}")
        ver_lbl.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 10px; font-weight: 800; '
            'background-color: rgba(250, 204, 21, 0.14); border: 1px solid rgba(250, 204, 21, 0.40); '
            'color: #fde047; border-radius: 5px; padding: 1px 6px;'
        )
        hl.addWidget(logo_lbl)
        hl.addWidget(brand_txt)
        hl.addWidget(ver_lbl)
        hl.addSpacing(8)

        # Workspace Switcher
        ws_frame = QFrame()
        ws_frame.setStyleSheet("background-color: rgba(128,128,128,0.12); border: 1px solid #202532; border-radius: 7px;")
        wsl = QHBoxLayout(ws_frame)
        wsl.setContentsMargins(3, 3, 3, 3)
        wsl.setSpacing(3)

        self.btn_ws_projects = QPushButton("Dự án")
        self.btn_ws_projects.setCheckable(True)
        self.btn_ws_projects.setChecked(True)
        self.btn_ws_projects.setProperty("segTab", True)

        self.btn_ws_edit = QPushButton("Chỉnh sửa")
        self.btn_ws_edit.setCheckable(True)
        self.btn_ws_edit.setProperty("segTab", True)

        self.ws_group = QButtonGroup(self)
        self.ws_group.addButton(self.btn_ws_projects)
        self.ws_group.addButton(self.btn_ws_edit)
        self.btn_ws_projects.clicked.connect(lambda: self.switch_workspace(0))
        self.btn_ws_edit.clicked.connect(lambda: self.switch_workspace(1))
        wsl.addWidget(self.btn_ws_projects)
        wsl.addWidget(self.btn_ws_edit)
        hl.addWidget(ws_frame)

        # Edit-mode view controls
        self.edit_view_bar = QWidget()
        evl = QHBoxLayout(self.edit_view_bar)
        evl.setContentsMargins(6, 0, 6, 0)
        evl.setSpacing(4)

        self.btn_overlay = QPushButton(" Lưới && Vạch")
        self.btn_overlay.setIcon(make_icon("grid", "#cbd5e1", 14))
        self.btn_overlay.setCheckable(True)
        self.btn_overlay.setChecked(True)
        self.btn_overlay.setToolTip("Bật / tắt lưới căn và vạch nhận diện AI (G)")
        self.btn_overlay.toggled.connect(self._on_toggle_overlay)

        self.btn_view_split = QPushButton(" Kéo rèm")
        self.btn_view_split.setIcon(make_icon("split", "#cbd5e1", 14))
        self.btn_view_split.setCheckable(True)
        self.btn_view_split.setChecked(True)

        self.btn_view_sbs = QPushButton(" Song song")
        self.btn_view_sbs.setIcon(make_icon("sbs", "#cbd5e1", 14))
        self.btn_view_sbs.setCheckable(True)

        self.btn_view_after = QPushButton(" Ảnh sau")
        self.btn_view_after.setIcon(make_icon("full", "#cbd5e1", 14))
        self.btn_view_after.setCheckable(True)

        self.view_group = QButtonGroup(self)
        for b in (self.btn_view_split, self.btn_view_sbs, self.btn_view_after):
            self.view_group.addButton(b)
        self.btn_view_split.clicked.connect(lambda: self.viewport.set_view_mode("split"))
        self.btn_view_sbs.clicked.connect(lambda: self.viewport.set_view_mode("side_by_side"))
        self.btn_view_after.clicked.connect(lambda: self.viewport.set_view_mode("after"))

        self.btn_fit = QPushButton()
        self.btn_fit.setIcon(make_icon("fit", "#cbd5e1", 14))
        self.btn_fit.setToolTip("Vừa khung hình (Nháy đúp vào ảnh)")
        self.btn_fit.setFixedWidth(30)
        self.btn_fit.clicked.connect(lambda: self.viewport.reset_zoom())

        evl.addWidget(self.btn_overlay)
        evl.addWidget(self.btn_view_split)
        evl.addWidget(self.btn_view_sbs)
        evl.addWidget(self.btn_view_after)
        evl.addWidget(self.btn_fit)
        self.edit_view_bar.setVisible(False)
        hl.addWidget(self.edit_view_bar)

        hl.addStretch()

        # Right Header Actions (Clean, spacious, non-crowded): Model AI | Cập nhật | Tiến trình | Xuất
        self.btn_ai_pro_pill = QPushButton(" Tải AI")
        self.btn_ai_pro_pill.setIcon(make_icon("download", "#fde047", 14))
        self.btn_ai_pro_pill.setFixedHeight(30)
        self.btn_ai_pro_pill.setStyleSheet(
            "background-color: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.45); "
            "border-radius: 14px; color: #fde047; padding: 4px 11px; font-size: 11px; font-weight: 800;"
        )
        self.btn_ai_pro_pill.setToolTip("Quản lý & tải Model AI offline (GeoCalib + YuNet)")
        self.btn_ai_pro_pill.clicked.connect(self.open_ai_models_dialog)
        hl.addWidget(self.btn_ai_pro_pill)

        self.btn_update_pill = QPushButton(" Cập nhật")
        self.btn_update_pill.setObjectName("ProgressPillBtn")
        self.btn_update_pill.setIcon(make_icon("update", "#cbd5e1", 14))
        self.btn_update_pill.setToolTip("Kiểm tra & cập nhật phiên bản CNT Tilt mới trong 1 chạm")
        self.btn_update_pill.clicked.connect(self.open_update_dialog)
        hl.addWidget(self.btn_update_pill)

        self.btn_progress_mgr = QPushButton(" Tiến trình")
        self.btn_progress_mgr.setObjectName("ProgressPillBtn")
        self.btn_progress_mgr.setIcon(make_icon("progress", "#e2e8f0", 14))
        self.btn_progress_mgr.clicked.connect(self.open_export_details_dialog)
        hl.addWidget(self.btn_progress_mgr)

        self.btn_export_hero = QPushButton(" Xuất ảnh")
        self.btn_export_hero.setObjectName("ExportHeroBtn")
        self.btn_export_hero.setIcon(make_icon("export", "#0b0e14", 14))
        self.btn_export_hero.clicked.connect(self.open_export_dialog_default)
        hl.addWidget(self.btn_export_hero)

        outer.addWidget(header)

        # ============== WORKSPACE STACK ==============
        self.workspace_stack = QStackedWidget()
        self.page_projects = self._build_projects_page()
        self.page_edit = self._build_edit_page()
        self.workspace_stack.addWidget(self.page_projects)
        self.workspace_stack.addWidget(self.page_edit)
        outer.addWidget(self.workspace_stack, 1)

        # ============== BOTTOM STATUS BAR (Includes Hardware/GPU Pill cleanly!) ==============
        sb = QStatusBar()
        self.setStatusBar(sb)
        self.lbl_autosave_state = QLabel("● Đã tự lưu")
        self.lbl_autosave_state.setStyleSheet("color: #4ade80; font-weight: 700; padding: 0 8px;")
        self.lbl_counter = QLabel("Sẵn sàng • Kéo thả thư mục ảnh để tạo dự án mới")

        self.btn_hw_pill = QPushButton(" Đang quét GPU...")
        self.btn_hw_pill.setIcon(make_icon("gpu", "#93c5fd", 13))
        self.btn_hw_pill.setStyleSheet(
            "background-color: #181c26; border: 1px solid #2b3245; border-radius: 10px; "
            "color: #93c5fd; padding: 2px 9px; font-size: 10.5px; font-weight: 700;"
        )
        self.btn_hw_pill.setToolTip("Bấm để đo lại phần cứng & tăng tốc GPU OpenCL")
        self.btn_hw_pill.clicked.connect(lambda: self._start_hardware_scan(force_refresh=True, silent=False))

        sb.addWidget(self.lbl_autosave_state)
        sb.addWidget(self.lbl_counter, 1)
        sb.addPermanentWidget(self.btn_hw_pill)

    # ------------------------------------------------------------------
    # Page 0: "Tất cả dự án" Dashboard
    # ------------------------------------------------------------------

    def _build_projects_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 18, 24, 16)
        lay.setSpacing(14)

        top = QHBoxLayout()
        self.lbl_proj_count = QLabel("0 dự án")
        self.lbl_proj_count.setStyleSheet("color: #f8fafc; font-size: 16px; font-weight: 800;")
        top.addWidget(self.lbl_proj_count)
        top.addStretch()

        self.txt_proj_search = QLineEdit()
        self.txt_proj_search.setPlaceholderText("Tìm theo tên dự án / thư mục...")
        self.txt_proj_search.setFixedWidth(260)
        self.txt_proj_search.textChanged.connect(self._refresh_projects_dashboard)
        top.addWidget(self.txt_proj_search)

        btn_new_proj = QPushButton(" Mở thư mục mới")
        btn_new_proj.setIcon(make_icon("folder_plus", "#ffffff", 15))
        btn_new_proj.setObjectName("PrimaryBtn")
        btn_new_proj.clicked.connect(self.open_folder)
        top.addWidget(btn_new_proj)
        lay.addLayout(top)

        self.proj_scroll = QScrollArea()
        self.proj_scroll.setWidgetResizable(True)
        self.proj_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.proj_grid_container = QWidget()
        self.proj_grid = QGridLayout(self.proj_grid_container)
        self.proj_grid.setContentsMargins(0, 4, 8, 12)
        self.proj_grid.setSpacing(16)
        self.proj_grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.proj_scroll.setWidget(self.proj_grid_container)
        lay.addWidget(self.proj_scroll, 1)

        self._project_cards: List[ProjectCardWidget] = []
        return page

    def _refresh_projects_dashboard(self):
        while self.proj_grid.count():
            it = self.proj_grid.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        self._project_cards.clear()

        sessions = self.history_mgr.list_sessions()
        q = self.txt_proj_search.text().strip().lower() if hasattr(self, "txt_proj_search") else ""
        filtered = [
            s for s in sessions
            if not q or q in str(s.get("folder_name", "")).lower() or q in str(s.get("folder_path", "")).lower()
        ]
        self.lbl_proj_count.setText(f"{len(filtered)} dự án")

        cols = max(3, min(5, (self.width() - 60) // 255))

        add_tile = QPushButton("\nMở thư mục / Chọn hình ảnh")
        add_tile.setObjectName("AddProjectTile")
        add_tile.setIcon(make_icon("folder_plus", "#94a3b8", 34))
        add_tile.setIconSize(QSize(34, 34))
        add_tile.setFixedHeight(238)
        add_tile.setMinimumWidth(210)
        add_tile.setMaximumWidth(285)
        add_tile.setCursor(Qt.CursorShape.PointingHandCursor)
        add_tile.clicked.connect(self.open_folder)
        self.proj_grid.addWidget(add_tile, 0, 0)

        need_thumbs: List[str] = []
        for idx, s in enumerate(filtered, start=1):
            is_act = (s.get("session_id") == self.current_project_id)
            card = ProjectCardWidget(s, self, is_active=is_act)
            card.clicked_open.connect(self._open_project_by_id)
            card.clicked_export.connect(self._quick_export_project_by_id)
            card.clicked_rename.connect(self._rename_project_by_id)
            card.clicked_delete.connect(self._delete_project_by_id)
            self._project_cards.append(card)
            self.proj_grid.addWidget(card, idx // cols, idx % cols)

            for p in s.get("preview_paths", [])[:4]:
                if p and p not in self._thumb_cache and os.path.isfile(p):
                    need_thumbs.append(p)

        if need_thumbs:
            self._load_collage_thumbs_async(need_thumbs)

    def _load_collage_thumbs_async(self, paths: List[str]):
        if self._collage_worker and self._collage_worker.isRunning():
            self._collage_worker.cancel()
            self._collage_worker.wait(120)
        self._collage_worker = ThumbnailBatchWorker(paths, max_edge=240, max_workers=6)
        self._collage_worker.thumb_ready.connect(self._on_collage_thumb_ready)
        self._collage_worker.start()

    def _on_collage_thumb_ready(self, path: str, qimg: QImage):
        self._thumb_cache[path] = QPixmap.fromImage(qimg)
        for card in self._project_cards:
            card.collage.update()

    # ------------------------------------------------------------------
    # Page 1: "Chỉnh sửa" Studio Editor (Unified AI + Manual + Crop!)
    # ------------------------------------------------------------------

    def _build_edit_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.edit_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.edit_splitter.setHandleWidth(2)

        # ---- Left Column: Visual Thumbnail Filmstrip ----
        film_shell = QFrame()
        film_shell.setObjectName("FilmstripShell")
        film_shell.setMinimumWidth(162)
        film_shell.setMaximumWidth(235)
        fl = QVBoxLayout(film_shell)
        fl.setContentsMargins(6, 8, 6, 8)
        fl.setSpacing(6)

        top_f = QHBoxLayout()
        self.lbl_edit_proj_name = QLabel("Chưa mở dự án")
        self.lbl_edit_proj_name.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 12px;")
        self.lbl_sel_pill = QLabel("0")
        self.lbl_sel_pill.setToolTip("Số ảnh đang chọn (Shift/Ctrl + Click)")
        self.lbl_sel_pill.setStyleSheet(
            "background-color: #164e63; color: #22d3ee; border-radius: 9px; padding: 1px 7px; font-size: 10px; font-weight: 800;"
        )
        top_f.addWidget(self.lbl_edit_proj_name, 1)
        top_f.addWidget(self.lbl_sel_pill)
        fl.addLayout(top_f)

        f_grid = QGridLayout()
        f_grid.setContentsMargins(0, 0, 0, 0)
        f_grid.setSpacing(4)
        self.btn_f_all = QPushButton("Tất cả")
        self.btn_f_ok = QPushButton("Đã cân")
        self.btn_f_skip = QPushButton("Gốc 0°")
        self.btn_f_warn = QPushButton("⚠ Cảnh báo")
        self.filter_group = QButtonGroup(self)
        for idx_f, (btn, key) in enumerate([
            (self.btn_f_all, "all"),
            (self.btn_f_ok, "straightened"),
            (self.btn_f_skip, "skipped"),
            (self.btn_f_warn, "warning"),
        ]):
            btn.setCheckable(True)
            btn.setProperty("sensBtn", True)
            btn.setStyleSheet("padding: 3px 5px; font-size: 10.2px; border-radius: 6px;")
            self.filter_group.addButton(btn)
            btn.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            f_grid.addWidget(btn, idx_f // 2, idx_f % 2)
        self.btn_f_all.setChecked(True)
        fl.addLayout(f_grid)

        self.btn_add_strip = QPushButton()
        self.btn_add_strip.setIcon(make_icon("plus", "#94a3b8", 22))
        self.btn_add_strip.setIconSize(QSize(22, 22))
        self.btn_add_strip.setFixedHeight(42)
        self.btn_add_strip.setToolTip("Thêm ảnh vào dự án hiện tại")
        self.btn_add_strip.setStyleSheet(
            "QPushButton { background-color: #20232d; border: 1px solid #2e3342; border-radius: 8px; } "
            "QPushButton:hover { background-color: #2a2f3d; border-color: #38bdf8; }"
        )
        self.btn_add_strip.clicked.connect(self.add_files)
        fl.addWidget(self.btn_add_strip)

        self.file_list = QListWidget()
        self.file_list.setObjectName("FilmstripList")
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.file_list.setItemDelegate(FilmstripDelegate(self, self.file_list))
        self.file_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self._show_list_context_menu)
        self.file_list.currentRowChanged.connect(self._on_list_row_changed)
        self.file_list.itemSelectionChanged.connect(self._on_selection_changed)
        fl.addWidget(self.file_list, 1)

        # ---- Center Column: Viewport ----
        self.viewport = CompareViewport()

        # ---- Right Column: Single Ultra-Clean Inspector (3-icon rail removed for maximum space!) ----
        right_shell = QFrame()
        right_shell.setObjectName("InspectorShell")
        right_shell.setMinimumWidth(316)
        right_shell.setMaximumWidth(390)
        iw_lay = QVBoxLayout(right_shell)
        iw_lay.setContentsMargins(10, 10, 10, 10)
        iw_lay.setSpacing(8)

        # Always-visible Quick AI Action Strip
        quick_card = QFrame()
        quick_card.setObjectName("PanelCard")
        qc = QVBoxLayout(quick_card)
        qc.setContentsMargins(8, 8, 8, 8)
        qc.setSpacing(6)

        row_qa = QHBoxLayout()
        row_qa.setSpacing(6)
        self.btn_auto_selected = QPushButton(" Cân ảnh này (A)")
        self.btn_auto_selected.setFixedHeight(34)
        self.btn_auto_selected.setIcon(make_icon("sparkle", "#ffffff", 15))
        self.btn_auto_selected.setObjectName("PrimaryBtn")
        self.btn_auto_selected.clicked.connect(self.analyze_selected)

        self.btn_auto_all = QPushButton(" Cân toàn bộ (F5)")
        self.btn_auto_all.setFixedHeight(34)
        self.btn_auto_all.setIcon(make_icon("ai_chip", "#ffffff", 15))
        self.btn_auto_all.setObjectName("BatchHeroBtn")
        self.btn_auto_all.setToolTip("Cân thẳng tự động toàn bộ ảnh trong dự án (Phím F5)")
        self.btn_auto_all.clicked.connect(self.analyze_all)
        row_qa.addWidget(self.btn_auto_selected, 1)
        row_qa.addWidget(self.btn_auto_all, 1)
        qc.addLayout(row_qa)

        self.btn_cancel_analyze = QPushButton(" Hủy phân tích ngay")
        self.btn_cancel_analyze.setIcon(make_icon("stop", "#ffffff", 13))
        self.btn_cancel_analyze.setObjectName("DangerBtn")
        self.btn_cancel_analyze.setVisible(False)
        self.btn_cancel_analyze.clicked.connect(self._cancel_analyze)

        self.analyze_progress = QProgressBar()
        self.analyze_progress.setVisible(False)
        qc.addWidget(self.btn_cancel_analyze)
        qc.addWidget(self.analyze_progress)
        iw_lay.addWidget(quick_card)

        self.rail_buttons: List[QPushButton] = []
        self.inspector_stack = None
        iw_lay.addWidget(self._build_tab_ai_and_manual(), 1)

        self.edit_splitter.addWidget(film_shell)
        self.edit_splitter.addWidget(self.viewport)
        self.edit_splitter.addWidget(right_shell)
        self.edit_splitter.setStretchFactor(0, 0)
        self.edit_splitter.setStretchFactor(1, 1)
        self.edit_splitter.setStretchFactor(2, 0)

        lay.addWidget(self.edit_splitter, 1)
        return page

    def _wrap_scroll_panel(self, widget: QWidget) -> QScrollArea:
        sc = FitWidthScrollArea()
        sc.setWidget(widget)
        return sc

    # --- Single Clean Inspector Panel: AI Presets + 2-Speed Mode + Manual + Crop + Gemini AI Pro ---
    def _build_tab_ai_and_manual(self) -> QWidget:
        box = QWidget()
        rl = QVBoxLayout(box)
        rl.setContentsMargins(0, 2, 2, 6)
        rl.setSpacing(8)

        # Card 1: Scene Presets & Clean 2-Speed Selector (Nhanh / Chuẩn ★)
        card_mode = QFrame()
        card_mode.setObjectName("PanelCard")
        cm = QVBoxLayout(card_mode)
        cm.setContentsMargins(10, 9, 10, 9)
        cm.setSpacing(6)

        hdr_m = QHBoxLayout()
        lbl_m = QLabel("CHẾ ĐỘ CÂN ẢNH")
        lbl_m.setObjectName("SectionTitle")
        self.lbl_active_mode_pill = QLabel("● PHÓNG SỰ CƯỚI")
        self.lbl_active_mode_pill.setStyleSheet(
            "background-color: #be185d; color: #ffffff; border-radius: 4px; padding: 2px 7px; font-size: 9.5px; font-weight: 800;"
        )
        hdr_m.addWidget(lbl_m); hdr_m.addStretch(); hdr_m.addWidget(self.lbl_active_mode_pill)
        cm.addLayout(hdr_m)

        self.btn_mode_wedding = QPushButton("✓  Phóng sự cưới — An toàn, bảo vệ mặt && rèm")
        self.btn_mode_wedding.setProperty("choiceCard", True)
        self.btn_mode_wedding.setCheckable(True)
        self.btn_mode_wedding.setChecked(True)
        self.btn_mode_wedding.setToolTip(engine.SCENE_PROFILES["wedding"]["desc"])

        self.btn_mode_event = QPushButton("    Sự kiện — Sân khấu, backdrop, tự đứng cột")
        self.btn_mode_event.setProperty("choiceCard", True)
        self.btn_mode_event.setCheckable(True)
        self.btn_mode_event.setToolTip(engine.SCENE_PROFILES["event"]["desc"])

        self.btn_mode_graduation = QPushButton("    Kỷ yếu — Tập thể đông, giữ tối đa khung")
        self.btn_mode_graduation.setProperty("choiceCard", True)
        self.btn_mode_graduation.setCheckable(True)
        self.btn_mode_graduation.setToolTip(engine.SCENE_PROFILES["graduation"]["desc"])

        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.btn_mode_wedding)
        self.mode_group.addButton(self.btn_mode_event)
        self.mode_group.addButton(self.btn_mode_graduation)
        self.btn_mode_wedding.clicked.connect(lambda: self._apply_scene_proposal("wedding"))
        self.btn_mode_event.clicked.connect(lambda: self._apply_scene_proposal("event"))
        self.btn_mode_graduation.clicked.connect(lambda: self._apply_scene_proposal("graduation"))
        cm.addWidget(self.btn_mode_wedding)
        cm.addWidget(self.btn_mode_event)
        cm.addWidget(self.btn_mode_graduation)

        # Row A: Phong cách nắn (An toàn / Triệt để) + Hao khung tối đa
        row_style = QHBoxLayout()
        row_style.setSpacing(5)
        self.btn_sens_strict = QPushButton("An toàn")
        self.btn_sens_strict.setToolTip("Chỉ tự nắn khi độ tin cậy cao, ít xoay mạnh")
        self.btn_sens_thorough = QPushButton("Triệt để")
        self.btn_sens_thorough.setToolTip("Cân đủ toàn bộ ảnh nghiêng, bắt cả cột và bàn gỗ nền (khuyên dùng)")
        self.sens_group = QButtonGroup(self)
        for b in (self.btn_sens_strict, self.btn_sens_thorough):
            b.setProperty("sensBtn", True)
            b.setCheckable(True)
            b.setFixedHeight(28)
            self.sens_group.addButton(b)
            b.clicked.connect(self._save_settings_now)
            row_style.addWidget(b, 1)
        self.btn_sens_strict.setChecked(True)

        row_style.addSpacing(4)
        lbl_l = QLabel("Hao ≤")
        lbl_l.setStyleSheet("color: #94a3b8; font-size: 10.8px; font-weight: 700;")
        self.spin_max_loss = NoWheelSpinBox()
        self.spin_max_loss.setRange(3, 25)
        self.spin_max_loss.setValue(7)
        self.spin_max_loss.setSuffix("%")
        self.spin_max_loss.setFixedSize(50, 28)
        self.spin_max_loss.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_max_loss.setToolTip("Giới hạn hao hụt diện tích khung hình tối đa")
        self.spin_max_loss.valueChanged.connect(self._save_settings_now)
        row_style.addWidget(lbl_l)
        row_style.addWidget(self.spin_max_loss)
        cm.addLayout(row_style)

        # Row B: Streamlined 2-Button AI Accuracy Switcher (Nhanh | Chuẩn ★)
        eng_row = QHBoxLayout()
        eng_row.setSpacing(5)
        self.btn_eng_balanced = QPushButton("Nhanh")
        self.btn_eng_balanced.setToolTip("GeoCalib 384px + EXIF + CV — cân tốc độ cao")
        self.btn_eng_ultra = QPushButton("Chuẩn ★")
        self.btn_eng_ultra.setToolTip("GeoCalib 512px + EXIF + Lật gương Flip-TTA + Vòng 2 — chính xác nhất")
        self.eng_group = QButtonGroup(self)
        for b in (self.btn_eng_balanced, self.btn_eng_ultra):
            b.setProperty("sensBtn", True)
            b.setCheckable(True)
            b.setFixedHeight(28)
            self.eng_group.addButton(b)
            b.clicked.connect(self._save_settings_now)
            eng_row.addWidget(b, 1)
        self.btn_eng_ultra.setChecked(True)
        cm.addLayout(eng_row)

        self.tgl_auto_keystone = ToggleRow("Tự chống đổ cột / tường", checked=False, accent="#10b981")
        self.tgl_face_safe = ToggleRow("Bảo vệ đầu & người rìa ảnh", checked=True, accent="#f59e0b")
        self.tgl_face_backoff = ToggleRow("Tự hạ góc tránh cắt người", checked=True, accent="#38bdf8")
        for tgl in (self.tgl_auto_keystone, self.tgl_face_safe, self.tgl_face_backoff):
            tgl.toggled.connect(self._save_settings_now)
            cm.addWidget(tgl)
        self.tgl_face_safe.toggled.connect(lambda _: self._render_current_preview(fast_interactive=False))
        rl.addWidget(card_mode)

        # Card 2: Manual Sliders
        card_man = QFrame()
        card_man.setObjectName("PanelCard")
        cman = QVBoxLayout(card_man)
        cman.setContentsMargins(10, 9, 10, 9)
        cman.setSpacing(5)

        hdr_man = QHBoxLayout()
        lbl_man = QLabel("CHỈNH TAY CHI TIẾT")
        lbl_man.setObjectName("SectionTitle")
        hdr_man.addWidget(lbl_man); hdr_man.addStretch()
        cman.addLayout(hdr_man)

        self.sld_angle, self.spn_angle = self._make_manual_row(cman, "Xoay nghiêng:", -15.0, 15.0, "°", scale=10)
        self.sld_vtilt, self.spn_vtilt = self._make_manual_row(cman, "Đứng cột (Dọc):", -20.0, 20.0, "", scale=10)
        self.sld_htilt, self.spn_htilt = self._make_manual_row(cman, "Mặt phẳng (Ngang):", -20.0, 20.0, "", scale=10)

        row_reset = QHBoxLayout()
        row_reset.setSpacing(5)
        self.btn_reset_zero = QPushButton(" Ảnh gốc (R)")
        self.btn_reset_zero.setIcon(make_icon("reset", "#94a3b8", 13))
        self.btn_reset_zero.clicked.connect(self.reset_selected_to_zero)
        self.btn_restore_ai = QPushButton(" Theo AI")
        self.btn_restore_ai.setIcon(make_icon("sparkle", "#38bdf8", 13))
        self.btn_restore_ai.clicked.connect(self.restore_selected_ai)
        self.btn_undo = QPushButton(" Hoàn tác")
        self.btn_undo.setIcon(make_icon("undo", "#cbd5e1", 13))
        self.btn_undo.clicked.connect(self.undo_edit)
        row_reset.addWidget(self.btn_reset_zero, 1)
        row_reset.addWidget(self.btn_restore_ai, 1)
        row_reset.addWidget(self.btn_undo, 1)
        cman.addLayout(row_reset)
        rl.addWidget(card_man)

        # Card 3: Crop Ratio Switcher
        card_crop = QFrame()
        card_crop.setObjectName("PanelCard")
        cc = QVBoxLayout(card_crop)
        cc.setContentsMargins(10, 8, 10, 9)
        cc.setSpacing(6)
        lbl_c = QLabel("TỶ LỆ KHUNG HÌNH")
        lbl_c.setObjectName("SectionTitle")
        cc.addWidget(lbl_c)

        crop_row = QHBoxLayout()
        crop_row.setSpacing(5)
        self.btn_crop_aspect = QPushButton("✓ Giữ tỷ lệ 3:2")
        self.btn_crop_aspect.setProperty("sensBtn", True)
        self.btn_crop_aspect.setCheckable(True)
        self.btn_crop_aspect.setChecked(True)
        self.btn_crop_aspect.setFixedHeight(28)
        self.btn_crop_aspect.setToolTip("Giữ nguyên tỷ lệ gốc 3:2 / 2:3 của máy ảnh")

        self.btn_crop_max = QPushButton("Mở tối đa")
        self.btn_crop_max.setProperty("sensBtn", True)
        self.btn_crop_max.setCheckable(True)
        self.btn_crop_max.setFixedHeight(28)
        self.btn_crop_max.setToolTip("Mở rộng tối đa diện tích khung để ít hao ảnh nhất")

        self.crop_group = QButtonGroup(self)
        self.crop_group.addButton(self.btn_crop_aspect)
        self.crop_group.addButton(self.btn_crop_max)
        self.btn_crop_aspect.toggled.connect(self._on_crop_mode_changed)
        self.btn_crop_max.toggled.connect(self._on_crop_mode_changed)
        crop_row.addWidget(self.btn_crop_aspect, 1)
        crop_row.addWidget(self.btn_crop_max, 1)
        cc.addLayout(crop_row)
        rl.addWidget(card_crop)

        # Card 4: Upgraded Gemini AI Online Pro Card
        card_on = QFrame()
        card_on.setObjectName("PanelCard")
        co = QVBoxLayout(card_on)
        co.setContentsMargins(10, 8, 10, 9)
        co.setSpacing(6)

        hdr_g = QHBoxLayout()
        hdr_g.setSpacing(6)
        l_g = QLabel("GEMINI AI ONLINE PRO")
        l_g.setObjectName("SectionTitle")
        self.lbl_gemini_status = QLabel("CHƯA BẬT")
        self.lbl_gemini_status.setStyleSheet(
            "background-color: #1f2432; color: #94a3b8; border-radius: 4px; padding: 1px 6px; font-size: 9px; font-weight: 800;"
        )
        hdr_g.addWidget(l_g); hdr_g.addStretch(); hdr_g.addWidget(self.lbl_gemini_status)
        co.addLayout(hdr_g)

        self.tgl_online_ai = ToggleRow("Bật Gemini Vision Pro (1280px · 3 trục)", checked=False, accent="#a855f7")
        self.tgl_online_ai.toggled.connect(self._on_online_toggled)
        co.addWidget(self.tgl_online_ai)

        self.online_box = QWidget()
        ob = QVBoxLayout(self.online_box)
        ob.setContentsMargins(0, 2, 0, 2)
        ob.setSpacing(6)

        key_row = QHBoxLayout()
        key_row.setSpacing(4)
        self.txt_api_key = QLineEdit()
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Dán Gemini API Key (aistudio.google.com)...")
        self.txt_api_key.editingFinished.connect(self._on_api_key_changed)
        self.btn_toggle_key = QPushButton()
        self.btn_toggle_key.setIcon(make_icon("eye", "#94a3b8", 14))
        self.btn_toggle_key.setToolTip("Hiện / ẩn API Key")
        self.btn_toggle_key.setFixedSize(28, 28)
        self.btn_toggle_key.clicked.connect(self._toggle_api_key_visibility)
        btn_test = QPushButton("Test")
        btn_test.setFixedHeight(28)
        btn_test.clicked.connect(self._test_online_api)
        key_row.addWidget(self.txt_api_key, 1)
        key_row.addWidget(self.btn_toggle_key)
        key_row.addWidget(btn_test)
        ob.addLayout(key_row)

        self.cmb_model = NoWheelComboBox()
        for m_id, m_lbl in engine.GEMINI_ONLINE_MODELS:
            self.cmb_model.addItem(m_lbl, m_id)
        self.cmb_model.currentIndexChanged.connect(self._save_settings_now)
        ob.addWidget(self.cmb_model)

        strat_row = QHBoxLayout()
        strat_row.setSpacing(5)
        self.btn_on_smart = QPushButton("Ảnh khó (Tiết kiệm)")
        self.btn_on_smart.setToolTip("Chạy GeoCalib trước, tự gửi ảnh khó/nghi ngờ lên Gemini Pro kiểm tra")
        self.btn_on_all = QPushButton("Toàn bộ (Siêu kỹ ★)")
        self.btn_on_all.setToolTip("Gửi toàn bộ ảnh qua Gemini Vision Pro 1280px (tự dự phòng Flash nếu quá tải)")
        self.on_strat_grp = QButtonGroup(self)
        for bs in (self.btn_on_smart, self.btn_on_all):
            bs.setProperty("sensBtn", True)
            bs.setCheckable(True)
            bs.setFixedHeight(26)
            self.on_strat_grp.addButton(bs)
            bs.clicked.connect(self._save_settings_now)
            strat_row.addWidget(bs, 1)
        self.btn_on_all.setChecked(True)
        ob.addLayout(strat_row)

        self.btn_online_single = QPushButton(" ✦ Cân ảnh này bằng Gemini Pro")
        self.btn_online_single.setObjectName("OnlineBtn")
        self.btn_online_single.setFixedHeight(31)
        self.btn_online_single.clicked.connect(self.analyze_current_online_once)
        ob.addWidget(self.btn_online_single)

        self.online_box.setVisible(False)
        co.addWidget(self.online_box)
        rl.addWidget(card_on)

        # Compact Live AI Reason Strip (replaces old Info/Log tab cleanly without extra chrome!)
        self.lbl_ai_note_compact = QLabel("Sẵn sàng · Nhấn [Cân ảnh này] hoặc [Cân toàn bộ (F5)].")
        self.lbl_ai_note_compact.setWordWrap(True)
        self.lbl_ai_note_compact.setStyleSheet(
            "background-color: #0d1017; border: 1px solid #202532; border-radius: 8px; "
            "color: #94a3b8; font-size: 10.6px; padding: 7px 9px;"
        )
        rl.addWidget(self.lbl_ai_note_compact)

        rl.addStretch()
        return self._wrap_scroll_panel(box)

    # --- Tab 1: Studio Presets ---
    def _build_tab_presets(self) -> QWidget:
        box = QWidget()
        rl = QVBoxLayout(box)
        rl.setContentsMargins(0, 2, 2, 6)
        rl.setSpacing(9)

        hdr = QLabel("Thông số preset")
        hdr.setObjectName("InspectorHeader")
        rl.addWidget(hdr)

        tab_f = QFrame()
        tab_f.setStyleSheet("background-color: #101218; border: 1px solid #262b38; border-radius: 7px;")
        tfl = QHBoxLayout(tab_f)
        tfl.setContentsMargins(3, 3, 3, 3)
        tfl.setSpacing(3)

        self.btn_pre_sys = QPushButton("Hệ thống")
        self.btn_pre_sys.setCheckable(True)
        self.btn_pre_sys.setChecked(True)
        self.btn_pre_sys.setProperty("segTab", True)
        self.btn_pre_usr = QPushButton("Của tôi")
        self.btn_pre_usr.setCheckable(True)
        self.btn_pre_usr.setProperty("segTab", True)

        self.pre_grp = QButtonGroup(self)
        self.pre_grp.addButton(self.btn_pre_sys)
        self.pre_grp.addButton(self.btn_pre_usr)
        self.btn_pre_sys.clicked.connect(lambda: self._switch_preset_tab("system"))
        self.btn_pre_usr.clicked.connect(lambda: self._switch_preset_tab("user"))
        tfl.addWidget(self.btn_pre_sys)
        tfl.addWidget(self.btn_pre_usr)
        rl.addWidget(tab_f)

        btn_save_pre = QPushButton(" Lưu cấu hình hiện tại thành Preset")
        btn_save_pre.setIcon(make_icon("plus", "#a3e635", 14))
        btn_save_pre.clicked.connect(self._save_current_as_preset)
        rl.addWidget(btn_save_pre)

        self.presets_list_layout = QVBoxLayout()
        self.presets_list_layout.setSpacing(6)
        rl.addLayout(self.presets_list_layout)
        rl.addStretch()

        self._refresh_presets_ui()
        return self._wrap_scroll_panel(box)

    def _switch_preset_tab(self, tab: str):
        self._preset_tab = tab
        self._refresh_presets_ui()

    def _refresh_presets_ui(self):
        while self.presets_list_layout.count():
            it = self.presets_list_layout.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()

        presets = engine.SYSTEM_PRESETS if self._preset_tab == "system" else self.history_mgr.load_user_presets()
        if not presets:
            lbl = QLabel("Chưa có preset cá nhân nào.\nChỉnh cấu hình AI rồi bấm [+] để lưu lại dùng nhanh!")
            lbl.setStyleSheet("color: #64748b; padding: 14px 4px;")
            lbl.setWordWrap(True)
            self.presets_list_layout.addWidget(lbl)
            return

        for pre in presets:
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background-color: #1b1e27; border: 1px solid #282d3c; border-radius: 8px; } "
                "QFrame:hover { border-color: #38bdf8; background-color: #202430; }"
            )
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(8, 8, 8, 8)
            hl.setSpacing(9)

            badge = QLabel(str(pre.get("badge", pre.get("name", "P")[:1])).upper())
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(28, 28)
            bcol = str(pre.get("color", "#a3e635"))
            badge.setStyleSheet(
                f"background-color: {bcol}; color: #090d12; border-radius: 5px; font-weight: 900; font-size: 13px; border: none;"
            )
            hl.addWidget(badge)

            txt_col = QVBoxLayout()
            txt_col.setSpacing(1)
            l_name = QLabel(str(pre.get("name", "Preset")))
            l_name.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 12px; border: none; background: transparent;")
            l_desc = QLabel(str(pre.get("desc", f"Hao ≤{pre.get('max_crop_loss_pct', 8)}%")))
            l_desc.setWordWrap(True)
            l_desc.setStyleSheet("color: #8b949e; font-size: 10px; border: none; background: transparent;")
            txt_col.addWidget(l_name)
            txt_col.addWidget(l_desc)
            hl.addLayout(txt_col, 1)

            btn_more = QPushButton()
            btn_more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_more.setIcon(make_icon("more", "#94a3b8", 15))
            btn_more.setFixedSize(26, 26)
            btn_more.setStyleSheet("background: transparent; border: none;")
            btn_more.clicked.connect(lambda checked=False, p=pre: self._open_preset_menu(p))
            hl.addWidget(btn_more)

            card.mousePressEvent = lambda ev, p=pre: self._apply_preset(p) if ev.button() == Qt.MouseButton.LeftButton else None
            self.presets_list_layout.addWidget(card)

    def _open_preset_menu(self, pre: Dict[str, Any]):
        menu = QMenu(self)
        a1 = QAction("Áp dụng thông số preset này", self)
        a1.triggered.connect(lambda: self._apply_preset(pre))
        a2 = QAction("Áp dụng & Cân ảnh đang chọn", self)
        a2.triggered.connect(lambda: (self._apply_preset(pre), self.analyze_selected()))
        menu.addAction(a1)
        menu.addAction(a2)
        if not pre.get("is_system", False):
            menu.addSeparator()
            a3 = QAction("Xóa preset này", self)
            a3.triggered.connect(lambda: self._delete_user_preset(str(pre.get("id", ""))))
            menu.addAction(a3)
        menu.exec(self.cursor().pos())

    def _apply_preset(self, pre: Dict[str, Any]):
        m_norm = engine.normalize_scene_mode(pre.get("mode", "wedding"))
        self.btn_mode_wedding.setChecked(m_norm == "wedding")
        self.btn_mode_event.setChecked(m_norm == "event")
        self.btn_mode_graduation.setChecked(m_norm == "graduation")
        sens = engine._normalize_sensitivity(pre.get("sensitivity", "strict"))
        self.btn_sens_strict.setChecked(sens == "strict")
        self.btn_sens_thorough.setChecked(sens != "strict")
        self.spin_max_loss.setValue(int(pre.get("max_crop_loss_pct", 8)))
        self.tgl_auto_keystone.setChecked(bool(pre.get("auto_keystone", False)))
        self.tgl_face_safe.setChecked(bool(pre.get("face_safe", True)))
        self.tgl_face_backoff.setChecked(bool(pre.get("face_backoff", True)))
        self.btn_crop_max.setChecked(pre.get("crop_mode") == "max_area")
        self.btn_crop_aspect.setChecked(pre.get("crop_mode") != "max_area")
        self._refresh_choice_card_labels()
        self._save_settings_now()
        self._log(f"✓ Đã áp dụng preset [{pre.get('name')}].")

    def _save_current_as_preset(self):
        name, ok = QInputDialog.getText(self, "Lưu Preset mới", "Nhập tên Preset (ví dụ: PSC Chặt 6%, Kỷ yếu):")
        if not ok or not name.strip():
            return
        name = name.strip()
        presets = self.history_mgr.load_user_presets()
        palette = ["#a3e635", "#38bdf8", "#fbbf24", "#f472b6", "#c084fc", "#34d399"]
        new_p = {
            "id": "usr_" + uuid.uuid4().hex[:8],
            "name": name,
            "badge": name[0].upper(),
            "color": palette[len(presets) % len(palette)],
            "is_system": False,
            "mode": self._get_mode(),
            "sensitivity": self._get_sensitivity(),
            "ai_engine": self._get_ai_engine_mode(),
            "max_crop_loss_pct": self.spin_max_loss.value(),
            "auto_keystone": self.tgl_auto_keystone.isChecked(),
            "face_safe": self.tgl_face_safe.isChecked(),
            "face_backoff": self.tgl_face_backoff.isChecked(),
            "crop_mode": self._get_crop_mode(),
            "desc": f"{engine.SCENE_PROFILES[self._get_mode()]['name']} • Hao ≤{self.spin_max_loss.value()}% • {'Có' if self.tgl_auto_keystone.isChecked() else 'Tắt'} đổ dọc",
        }
        presets.insert(0, new_p)
        self.history_mgr.save_user_presets(presets)
        self.btn_pre_usr.setChecked(True)
        self._switch_preset_tab("user")

    def _delete_user_preset(self, pid: str):
        presets = [p for p in self.history_mgr.load_user_presets() if p.get("id") != pid]
        self.history_mgr.save_user_presets(presets)
        self._refresh_presets_ui()

    # --- Tab 2: EXIF Info & Log ---
    def _build_tab_info_log(self) -> QWidget:
        box = QWidget()
        rl = QVBoxLayout(box)
        rl.setContentsMargins(0, 2, 2, 6)
        rl.setSpacing(9)

        hdr = QLabel("Thông Tin Ảnh & Nhật Ký")
        hdr.setObjectName("InspectorHeader")
        rl.addWidget(hdr)

        card_ex = QFrame()
        card_ex.setObjectName("PanelCard")
        ce = QVBoxLayout(card_ex)
        ce.setContentsMargins(9, 9, 9, 9)
        ce.setSpacing(4)
        lbl_i = QLabel("CHI TIẾT FILE ẢNH GỐC")
        lbl_i.setObjectName("SectionTitle")
        ce.addWidget(lbl_i)

        self.lbl_photo_meta = QLabel("Chưa chọn ảnh")
        self.lbl_photo_meta.setWordWrap(True)
        self.lbl_photo_meta.setStyleSheet("color: #cbd5e1; font-size: 11px; line-height: 1.4;")
        ce.addWidget(self.lbl_photo_meta)
        rl.addWidget(card_ex)

        card_log = QFrame()
        card_log.setObjectName("PanelCard")
        cl = QVBoxLayout(card_log)
        cl.setContentsMargins(9, 9, 9, 9)
        cl.setSpacing(5)
        lbl_l = QLabel("NHẬT KÝ PHÂN TÍCH AI")
        lbl_l.setObjectName("SectionTitle")
        cl.addWidget(lbl_l)

        self.log_box = QTextEdit()
        self.log_box.setObjectName("LogBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(200)
        self.log_box.setPlainText(
            "CNT Tilt v8.3 Studio Pro đã sẵn sàng — Lõi cân thẳng v7.7.0 + Hiệu ứng quét trực tiếp trên ảnh!\n"
            "• Bấm nút xanh [Xuất] ở góc trên phải để chọn dung lượng, GPU & thêm Logo.\n"
            "• Toàn bộ công cụ AI, chỉnh tay và cắt khung đã gộp gọn chung 1 bảng."
        )
        cl.addWidget(self.log_box)
        rl.addWidget(card_log, 1)
        return box

    def _make_manual_row(self, parent_layout, title: str, lo: float, hi: float, suffix: str, scale: int = 10):
        top = QHBoxLayout()
        top.setSpacing(5)
        lbl = QLabel(title)
        spn = NoWheelDoubleSpinBox()
        spn.setObjectName("ManualInput")
        spn.setRange(lo, hi)
        spn.setDecimals(2 if suffix == "°" else 1)
        spn.setSingleStep(0.1)
        spn.setSuffix(suffix)
        spn.setFixedWidth(64)
        spn.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_zero = QPushButton("0")
        btn_zero.setObjectName("MiniResetBtn")
        top.addWidget(lbl); top.addStretch(); top.addWidget(spn); top.addWidget(btn_zero)
        parent_layout.addLayout(top)

        sld = NoWheelSlider(Qt.Orientation.Horizontal)
        sld.setRange(int(lo * scale), int(hi * scale))
        sld.setValue(0)
        sld.sliderPressed.connect(self._on_slider_pressed)
        sld.sliderReleased.connect(self._on_slider_released)
        sld.valueChanged.connect(self._on_manual_slider_changed)
        spn.valueChanged.connect(self._on_manual_spinbox_changed)
        btn_zero.clicked.connect(lambda: self._quick_zero_control(sld, spn))
        parent_layout.addWidget(sld)
        return sld, spn

    def _select_inspector_tab(self, idx: int):
        if self.inspector_stack is not None:
            self.inspector_stack.setCurrentIndex(idx)
        if 0 <= idx < len(self.rail_buttons):
            self.rail_buttons[idx].setChecked(True)

    # ------------------------------------------------------------------
    # Bulletproof Zero-Trap Keyboard & Mouse Focus Architecture (v7.7.1)
    # ------------------------------------------------------------------

    def _lock_chrome_no_focus(self):
        """
        Locks FocusPolicy.NoFocus on EVERY non-text control (buttons, sliders, dropdowns, toggles,
        scroll areas, splitters, splitter handles, frames, labels, status bar, read-only log box)
        so clicking ANY control NEVER traps keyboard navigation away from photos!
        """
        for cls in (QPushButton, QComboBox, QSlider, QCheckBox, ToggleRow, QScrollArea, QSplitter, QFrame, QLabel, QStatusBar):
            for w in self.findChildren(cls):
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        for sc in self.findChildren(QScrollArea):
            if sc.viewport() is not None:
                sc.viewport().setFocusPolicy(Qt.FocusPolicy.NoFocus)

        for sp in self.findChildren(QSplitter):
            for idx in range(sp.count()):
                h = sp.handle(idx)
                if h is not None:
                    h.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        if hasattr(self, "log_box") and self.log_box is not None:
            self.log_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        for cmb in self.findChildren(QComboBox):
            cmb.activated.connect(lambda _=0: QTimer.singleShot(0, self._restore_workspace_focus))

        for spn in self.findChildren(QAbstractSpinBox):
            spn.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            spn.editingFinished.connect(lambda: QTimer.singleShot(0, self._restore_workspace_focus))

        for le in (getattr(self, "txt_proj_search", None), getattr(self, "txt_api_key", None)):
            if le is not None:
                le.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
                le.returnPressed.connect(lambda: QTimer.singleShot(0, self._restore_workspace_focus))

    def _is_typing_in_text_input(self) -> bool:
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QDoubleSpinBox, QSpinBox)):
            return True
        if isinstance(fw, QTextEdit) and not fw.isReadOnly():
            return True
        return False

    def _is_inside_editable_input(self, widget) -> bool:
        cur = widget
        while cur is not None:
            if isinstance(cur, (QLineEdit, QDoubleSpinBox, QSpinBox)):
                return True
            if isinstance(cur, QTextEdit) and not cur.isReadOnly():
                return True
            cur = cur.parentWidget()
        return False

    def _restore_workspace_focus(self):
        """Returns keyboard focus immediately to the photo filmstrip/viewport so arrow keys & Space always work."""
        if not self.isVisible():
            return
        fw = QApplication.focusWidget()
        if fw is not None and self.isAncestorOf(fw) and self._is_inside_editable_input(fw):
            fw.clearFocus()
        if self.workspace_stack.currentIndex() == 1:
            self.file_list.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _run_modal_dialog(self, dlg):
        try:
            return dlg.exec()
        finally:
            QTimer.singleShot(0, self._restore_workspace_focus)

    def eventFilter(self, obj, event):
        etype = event.type()

        # 1. Any mouse click in MainWindow outside editable inputs immediately restores photo workspace focus!
        if etype == QEvent.Type.MouseButtonPress and self.isActiveWindow():
            if QApplication.activePopupWidget() is None and isinstance(obj, QWidget):
                if self.isAncestorOf(obj) and not self._is_inside_editable_input(obj):
                    if obj is not self.file_list.viewport() and obj is not self.viewport:
                        QTimer.singleShot(0, self._restore_workspace_focus)

        # 2. Restore focus cleanly whenever MainWindow becomes active (closing dialogs / Explorer / ExportDetails)
        if obj is self and etype == QEvent.Type.WindowActivate:
            if not self._is_typing_in_text_input():
                QTimer.singleShot(0, self._restore_workspace_focus)

        # 3. Global Keyboard Routing (zero stuck button/slider/dropdown focus!)
        if etype == QEvent.Type.KeyPress and self.isActiveWindow():
            key = event.key()
            if self._is_typing_in_text_input():
                if key == Qt.Key.Key_Escape:
                    self._restore_workspace_focus()
                    return True
                return super().eventFilter(obj, event)

            if QApplication.activePopupWidget() is not None:
                return super().eventFilter(obj, event)

            if self.workspace_stack.currentIndex() == 1:
                if key == Qt.Key.Key_Space and not event.isAutoRepeat():
                    self.viewport.set_peek_before(True)
                    return True

                mods = event.modifiers()
                if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and (mods & Qt.KeyboardModifier.ShiftModifier):
                    if not self.file_list.hasFocus():
                        self.file_list.setFocus(Qt.FocusReason.OtherFocusReason)
                        QApplication.sendEvent(self.file_list, event)
                        return True
                    return super().eventFilter(obj, event)

                if key in (Qt.Key.Key_Down, Qt.Key.Key_Right, Qt.Key.Key_PageDown):
                    self._step_selection(1)
                    return True
                if key in (Qt.Key.Key_Up, Qt.Key.Key_Left, Qt.Key.Key_PageUp):
                    self._step_selection(-1)
                    return True
                if key == Qt.Key.Key_Home and self.visible_indices:
                    self.file_list.clearSelection()
                    self.file_list.setCurrentRow(0)
                    return True
                if key == Qt.Key.Key_End and self.visible_indices:
                    self.file_list.clearSelection()
                    self.file_list.setCurrentRow(len(self.visible_indices) - 1)
                    return True

        if etype == QEvent.Type.KeyRelease and self.isActiveWindow():
            if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
                if self.workspace_stack.currentIndex() == 1 and not self._is_typing_in_text_input():
                    self.viewport.set_peek_before(False)
                    return True

        return super().eventFilter(obj, event)

    def switch_workspace(self, idx: int):
        self.workspace_stack.setCurrentIndex(idx)
        self.btn_ws_projects.setChecked(idx == 0)
        self.btn_ws_edit.setChecked(idx == 1)
        self.edit_view_bar.setVisible(idx == 1)
        if idx == 0:
            self._save_session_now()
            self._refresh_projects_dashboard()
        else:
            QTimer.singleShot(0, self._restore_workspace_focus)

    def _guard_shortcut(self, fn):
        if not self._is_typing_in_text_input():
            fn()

    def _bind_shortcuts(self):
        QShortcut(QKeySequence("A"), self, lambda: self._guard_shortcut(self.analyze_selected))
        QShortcut(QKeySequence("F5"), self, lambda: self._guard_shortcut(self.analyze_all))
        QShortcut(QKeySequence("R"), self, lambda: self._guard_shortcut(self.reset_selected_to_zero))
        QShortcut(QKeySequence("G"), self, lambda: self._guard_shortcut(lambda: self.btn_overlay.toggle()))
        QShortcut(QKeySequence("1"), self, lambda: self._guard_shortcut(lambda: (self.btn_view_split.setChecked(True), self.viewport.set_view_mode("split"))))
        QShortcut(QKeySequence("2"), self, lambda: self._guard_shortcut(lambda: (self.btn_view_sbs.setChecked(True), self.viewport.set_view_mode("side_by_side"))))
        QShortcut(QKeySequence("3"), self, lambda: self._guard_shortcut(lambda: (self.btn_view_after.setChecked(True), self.viewport.set_view_mode("after"))))
        QShortcut(QKeySequence("Ctrl+O"), self, self.open_folder)
        QShortcut(QKeySequence("Ctrl+E"), self, self.open_export_dialog_default)
        QShortcut(QKeySequence("Ctrl+Z"), self, lambda: self._guard_shortcut(self.undo_edit))
        QShortcut(QKeySequence("Ctrl+Y"), self, lambda: self._guard_shortcut(self.redo_edit))
        QShortcut(QKeySequence("Ctrl+A"), self, lambda: self._guard_shortcut(self._select_all_visible))

    def keyPressEvent(self, event):
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.workspace_stack.currentIndex() == 0:
            QTimer.singleShot(80, self._refresh_projects_dashboard)

    def closeEvent(self, event):
        self._cancel_analyze()
        for j in self.active_export_jobs:
            if j.worker and j.worker.isRunning():
                j.worker.cancel()
        if self._thumb_worker and self._thumb_worker.isRunning():
            self._thumb_worker.cancel()
        if self._collage_worker and self._collage_worker.isRunning():
            self._collage_worker.cancel()
        self._save_settings_now()
        self._save_session_now()
        try:
            self._prefetch_pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Hardware Scan & GPU OpenCL Backend
    # ------------------------------------------------------------------

    def _start_hardware_scan(self, force_refresh: bool = False, silent: bool = True):
        if self._hw_worker and self._hw_worker.isRunning():
            return
        self._hw_silent = silent
        self.btn_hw_pill.setText(" Đang quét GPU...")
        self._hw_worker = HardwareDetectWorker(force_refresh=force_refresh)
        self._hw_worker.detected.connect(self._on_hardware_detected)
        self._hw_worker.start()

    def _on_hardware_detected(self, prof: engine.HardwareProfile):
        self.hw_profile = prof
        saved = self.history_mgr.load_settings()
        if "threads" not in saved:
            self._threads = prof.recommended_workers
        self._refresh_hw_badge()
        if not self._hw_silent:
            QMessageBox.information(self, "Phân tích phần cứng & GPU", prof.summary_detail)
        self._log(prof.summary_detail)

    def _should_use_gpu(self, backend_override: Optional[str] = None) -> bool:
        mode = backend_override or self._hw_backend
        if mode == "cpu":
            return False
        return bool(self.hw_profile is not None and self.hw_profile.gpu_warp_ready)

    def _refresh_hw_badge(self):
        if not self.hw_profile:
            return
        if self._should_use_gpu():
            self.btn_hw_pill.setText(" " + self.hw_profile.summary_short)
            self.btn_hw_pill.setIcon(make_icon("gpu", "#4ade80", 15))
            self.btn_hw_pill.setStyleSheet(
                "background-color: #052e16; border: 1px solid #16a34a; border-radius: 15px; "
                "color: #86efac; padding: 2px 9px; font-size: 10.5px; font-weight: 800;"
            )
        else:
            self.btn_hw_pill.setText(f" {self.hw_profile.summary_short}")
            self.btn_hw_pill.setIcon(make_icon("gpu", "#93c5fd", 15))
            self.btn_hw_pill.setStyleSheet(
                "background-color: #172554; border: 1px solid #2563eb; border-radius: 15px; "
                "color: #93c5fd; padding: 2px 9px; font-size: 10.5px; font-weight: 700;"
            )

    def apply_export_settings_from_dict(self, s: Dict[str, Any]):
        self._hw_backend = str(s.get("hw_backend", "auto"))
        self._threads = int(s.get("threads", 4))
        self._preserve_sharpness = bool(s.get("preserve_sharpness", False))
        self._refresh_hw_badge()

    # ------------------------------------------------------------------
    # Settings & Crash-Proof Session History
    # ------------------------------------------------------------------

    def _get_mode(self) -> str:
        if hasattr(self, "btn_mode_event") and self.btn_mode_event.isChecked():
            return "event"
        if hasattr(self, "btn_mode_graduation") and self.btn_mode_graduation.isChecked():
            return "graduation"
        return "wedding"

    def _get_ai_engine_mode(self) -> str:
        if hasattr(self, "btn_eng_balanced") and self.btn_eng_balanced.isChecked():
            return "balanced"
        return "ultra"

    def _get_online_model_id(self) -> str:
        data = self.cmb_model.currentData()
        return str(data) if data else engine._normalize_gemini_model_id(self.cmb_model.currentText())

    def _get_online_strategy(self) -> str:
        if hasattr(self, "btn_on_smart") and self.btn_on_smart.isChecked():
            return "smart"
        return "all"

    def refresh_ai_pro_pill(self):
        if not hasattr(self, "btn_ai_pro_pill"):
            return
        gc_ok = engine.is_ai_model_ready("geocalib_fields") and engine.is_onnxruntime_available()
        yn_ok = engine.is_ai_model_ready("yunet_face")
        if gc_ok and yn_ok:
            self.btn_ai_pro_pill.setText(" AI Pro 2/2")
            self.btn_ai_pro_pill.setIcon(make_icon("ai_chip", "#4ade80", 14))
            self.btn_ai_pro_pill.setStyleSheet(
                "background-color: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.45); "
                "border-radius: 14px; color: #6ee7b7; padding: 4px 11px; font-size: 11px; font-weight: 800;"
            )
        elif gc_ok or yn_ok:
            self.btn_ai_pro_pill.setText(" AI Pro 1/2")
            self.btn_ai_pro_pill.setIcon(make_icon("ai_chip", "#38bdf8", 14))
            self.btn_ai_pro_pill.setStyleSheet(
                "background-color: rgba(56, 189, 248, 0.14); border: 1px solid rgba(56, 189, 248, 0.45); "
                "border-radius: 14px; color: #7dd3fc; padding: 4px 11px; font-size: 11px; font-weight: 800;"
            )
        else:
            self.btn_ai_pro_pill.setText(" Tải AI")
            self.btn_ai_pro_pill.setIcon(make_icon("ai", "#fbbf24", 14))
            self.btn_ai_pro_pill.setStyleSheet(
                "background-color: #272212; border: 1px solid #a16207; border-radius: 15px; "
                "color: #fde047; padding: 4px 11px; font-size: 11px; font-weight: 800;"
            )

    def open_ai_models_dialog(self):
        self._run_modal_dialog(AIModelsDialog(self, self))
        self.refresh_ai_pro_pill()

    def get_update_url(self) -> str:
        s = self.history_mgr.load_settings()
        saved_url = str(s.get("update_url", "")).strip()
        return saved_url or engine.DEFAULT_UPDATE_URL.strip()

    def _check_update_silently(self):
        url = self.get_update_url()
        if not url:
            return
        if self._update_check_worker and self._update_check_worker.isRunning():
            return
        self._update_check_worker = _UpdateCheckThread(url)
        self._update_check_worker.checked.connect(self.on_update_info_received)
        self._update_check_worker.start()

    def on_update_info_received(self, info: Dict[str, Any]):
        self._update_info = info
        if not hasattr(self, "btn_update_pill"):
            return
        if info.get("ok") and info.get("has_update"):
            ver = str(info.get("latest_version", ""))
            self.btn_update_pill.setText(f" ● Bản mới v{ver}")
            self.btn_update_pill.setIcon(make_icon("update", "#4ade80", 14))
            self.btn_update_pill.setStyleSheet(
                "background-color: #052e16; border: 1.5px solid #22c55e; border-radius: 16px; "
                "color: #86efac; padding: 5px 13px; font-weight: 800;"
            )
            self.btn_update_pill.setToolTip(f"Đã có phiên bản v{ver}! Bấm để tự cập nhật 1 chạm.")
        else:
            self.btn_update_pill.setText(" Cập nhật")
            self.btn_update_pill.setIcon(make_icon("update", "#cbd5e1", 14))
            self.btn_update_pill.setStyleSheet("")

    def open_update_dialog(self):
        self._run_modal_dialog(UpdateDialog(self, initial_info=self._update_info, parent=self))

    def _get_sensitivity(self) -> str:
        return "strict" if self.btn_sens_strict.isChecked() else "thorough"

    def _get_crop_mode(self) -> str:
        return "keep_aspect" if self.btn_crop_aspect.isChecked() else "max_area"

    def _save_settings_now(self, *_):
        s = self.history_mgr.load_settings()
        s.update({
            "schema_ver": 81,
            "mode": self._get_mode(),
            "sensitivity": self._get_sensitivity(),
            "ai_engine": self._get_ai_engine_mode(),
            "auto_keystone": self.tgl_auto_keystone.isChecked(),
            "face_safe": self.tgl_face_safe.isChecked(),
            "face_backoff": self.tgl_face_backoff.isChecked(),
            "max_crop_loss_pct": self.spin_max_loss.value(),
            "crop_mode": self._get_crop_mode(),
            "online_ai": self.tgl_online_ai.isChecked(),
            "api_key": self.txt_api_key.text().strip(),
            "online_model": self._get_online_model_id(),
            "online_strategy": self._get_online_strategy(),
        })
        self.history_mgr.save_settings(s)

    def _load_saved_settings(self):
        s = self.history_mgr.load_settings()
        if not s:
            self._apply_preset(engine.SCENE_PROFILES["wedding"])
            return
        m_norm = engine.normalize_scene_mode(s.get("mode", "wedding"))
        # Seamless 1-time restore from v8.0 back to exact v7.7.0 Phóng sự cưới defaults
        if int(s.get("schema_ver", 0)) == 8 and m_norm == "wedding":
            wed = engine.SCENE_PROFILES["wedding"]
            s["schema_ver"] = 81
            s["sensitivity"] = wed["sensitivity"]
            s["max_crop_loss_pct"] = wed["max_crop_loss_pct"]
            s["auto_keystone"] = wed["auto_keystone"]
            self.history_mgr.save_settings(s)

        self.btn_mode_wedding.setChecked(m_norm == "wedding")
        self.btn_mode_event.setChecked(m_norm == "event")
        self.btn_mode_graduation.setChecked(m_norm == "graduation")

        sens = engine._normalize_sensitivity(s.get("sensitivity", "strict"))
        self.btn_sens_strict.setChecked(sens == "strict")
        self.btn_sens_thorough.setChecked(sens != "strict")

        eng_m = str(s.get("ai_engine", "ultra"))
        self.btn_eng_balanced.setChecked(eng_m in ("cv_fast", "balanced", "auto"))
        self.btn_eng_ultra.setChecked(eng_m not in ("cv_fast", "balanced", "auto"))

        self.tgl_auto_keystone.setChecked(bool(s.get("auto_keystone", False)))
        self.tgl_face_safe.setChecked(bool(s.get("face_safe", True)))
        self.tgl_face_backoff.setChecked(bool(s.get("face_backoff", True)))
        self.spin_max_loss.setValue(int(s.get("max_crop_loss_pct", 7)))

        self.btn_crop_max.setChecked(s.get("crop_mode") == "max_area")
        self.btn_crop_aspect.setChecked(s.get("crop_mode") != "max_area")
        self._refresh_choice_card_labels()

        self._hw_backend = str(s.get("hw_backend", "auto"))
        self._threads = int(s.get("threads", 4))
        self._preserve_sharpness = bool(s.get("preserve_sharpness", False))

        self.txt_api_key.setText(str(s.get("api_key", "")))
        m_saved = engine._normalize_gemini_model_id(str(s.get("online_model", "gemini-2.5-pro")))
        idx_m = self.cmb_model.findData(m_saved)
        if idx_m >= 0:
            self.cmb_model.setCurrentIndex(idx_m)
        strat = str(s.get("online_strategy", "all"))
        if hasattr(self, "btn_on_smart") and hasattr(self, "btn_on_all"):
            self.btn_on_smart.setChecked(strat == "smart")
            self.btn_on_all.setChecked(strat != "smart")
        on_ai = bool(s.get("online_ai", False))
        self.tgl_online_ai.setChecked(on_ai)
        self.online_box.setVisible(on_ai)
        self._refresh_gemini_status_pill()

    def _schedule_autosave(self):
        if not self.records:
            return
        self.lbl_autosave_state.setText("⏳ Đang lưu...")
        self.lbl_autosave_state.setStyleSheet("color: #fbbf24; font-weight: 700; padding: 0 8px;")
        self._autosave_timer.start()

    def _save_session_now(self):
        if not self.records:
            return
        folder = self.current_folder or os.path.dirname(self.records[0].path)
        items_data = []
        for r in self.records:
            entry: Dict[str, Any] = {
                "path": r.path,
                "angle_deg": r.params.angle_deg,
                "v_tilt": r.params.v_tilt,
                "h_tilt": r.params.h_tilt,
                "crop_mode": r.params.crop_mode,
                "is_manual": r.params.is_manual,
                "analyzed": r.analyzed,
                "exported": r.exported,
            }
            if r.analysis is not None:
                entry["analysis"] = {
                    "detected_angle": r.analysis.detected_angle,
                    "detected_v_tilt": r.analysis.detected_v_tilt,
                    "confidence": r.analysis.confidence,
                    "status": r.analysis.status,
                    "reason": r.analysis.reason,
                    "engine_used": r.analysis.engine_used,
                    "face_warning": r.analysis.face_warning,
                    "face_warning_msg": r.analysis.face_warning_msg,
                    "crop_loss_pct": r.analysis.crop_loss_pct,
                    "applied_angle": r.analysis.applied_angle,
                    "applied_v_tilt": r.analysis.applied_v_tilt,
                    "vertical_lines": r.analysis.vertical_lines[:60],
                    "horizontal_lines": r.analysis.horizontal_lines[:40],
                    "faces_norm": r.analysis.faces_norm,
                }
            items_data.append(entry)

        try:
            sid = self.history_mgr.save_session(
                folder, items_data, current_index=max(0, self.current_index),
                custom_name=self.current_project_name or None,
            )
            self.current_project_id = sid
            self.lbl_autosave_state.setText("● Đã tự lưu")
            self.lbl_autosave_state.setStyleSheet("color: #4ade80; font-weight: 700; padding: 0 8px;")
        except Exception:
            pass

    def _restore_session_payload(self, payload: Dict[str, Any], switch_to_edit: bool = True):
        items = payload.get("items", [])
        if not items:
            return
        self._clear_current_project(save_before=False)
        self.current_folder = str(payload.get("folder_path", ""))
        self.current_project_id = str(payload.get("session_id", ""))
        self.current_project_name = str(payload.get("folder_name", os.path.basename(self.current_folder)))
        self.lbl_edit_proj_name.setText(self.current_project_name)

        missing = 0
        for it in items:
            p = str(it.get("path", ""))
            if not p or not os.path.isfile(p):
                missing += 1
                continue
            params = engine.TransformParams(
                angle_deg=engine.clean_zero(float(it.get("angle_deg", 0.0))),
                v_tilt=engine.clean_zero(float(it.get("v_tilt", 0.0))),
                h_tilt=engine.clean_zero(float(it.get("h_tilt", 0.0))),
                crop_mode=str(it.get("crop_mode", self._get_crop_mode())),
                is_manual=bool(it.get("is_manual", False)),
            )
            a_dict = it.get("analysis")
            analysis = None
            if isinstance(a_dict, dict):
                analysis = engine.AnalysisResult(
                    detected_angle=float(a_dict.get("detected_angle", 0.0)),
                    detected_v_tilt=float(a_dict.get("detected_v_tilt", 0.0)),
                    confidence=float(a_dict.get("confidence", 0.0)),
                    status=str(a_dict.get("status", "skipped")),
                    reason=str(a_dict.get("reason", "")),
                    engine_used=str(a_dict.get("engine_used", "offline_v5")),
                    vertical_lines=[tuple(x) for x in a_dict.get("vertical_lines", [])],
                    horizontal_lines=[tuple(x) for x in a_dict.get("horizontal_lines", [])],
                    faces_norm=[tuple(x) for x in a_dict.get("faces_norm", [])],
                    face_warning=bool(a_dict.get("face_warning", False)),
                    face_warning_msg=str(a_dict.get("face_warning_msg", "")),
                    crop_loss_pct=float(a_dict.get("crop_loss_pct", 0.0)),
                    applied_angle=float(a_dict.get("applied_angle", 0.0)),
                    applied_v_tilt=float(a_dict.get("applied_v_tilt", 0.0)),
                )
            self.records.append(
                ImageRecord(
                    path=p,
                    filename=os.path.basename(p),
                    params=params,
                    analysis=analysis,
                    analyzed=bool(it.get("analyzed", False)),
                    exported=bool(it.get("exported", False)),
                )
            )

        if not self.records:
            return

        saved_idx = max(0, min(len(self.records) - 1, int(payload.get("current_index", 0))))
        self.current_index = saved_idx
        self._rebuild_file_list(select_first=False)
        self._start_filmstrip_thumbnail_loader()

        if switch_to_edit:
            self.switch_workspace(1)
        miss_txt = f" (bỏ qua {missing} file không còn tồn tại)" if missing else ""
        self._log(f"📂 Đã mở dự án [{self.current_project_name}]: {len(self.records)} ảnh{miss_txt}.")

    def _auto_recover_last_session(self):
        latest = self.history_mgr.load_latest_session()
        if latest:
            self._restore_session_payload(latest, switch_to_edit=True)

    # ------------------------------------------------------------------
    # Project Dashboard Callbacks
    # ------------------------------------------------------------------

    def _open_project_by_id(self, sid: str):
        if sid == self.current_project_id and self.records:
            self.switch_workspace(1)
            return
        self._save_session_now()
        payload = self.history_mgr.load_session(sid)
        if payload:
            self._restore_session_payload(payload, switch_to_edit=True)

    def _rename_project_by_id(self, sid: str):
        payload = self.history_mgr.load_session(sid)
        old_name = str(payload.get("folder_name", "")) if payload else ""
        new_name, ok = QInputDialog.getText(self, "Đổi tên dự án", "Nhập tên hiển thị mới cho dự án:", text=old_name)
        if ok and new_name.strip():
            self.history_mgr.rename_session(sid, new_name.strip())
            if sid == self.current_project_id:
                self.current_project_name = new_name.strip()
                self.lbl_edit_proj_name.setText(self.current_project_name)
            self._refresh_projects_dashboard()

    def _delete_project_by_id(self, sid: str):
        ans = QMessageBox.question(
            self,
            "Xóa dự án khỏi danh sách",
            "Bạn muốn xóa dự án này khỏi màn hình quản lý?\n(Ảnh gốc trên ổ cứng hoàn toàn KHÔNG bị xóa.)",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.history_mgr.delete_session(sid)
            if sid == self.current_project_id:
                self._clear_current_project(save_before=False)
            self._refresh_projects_dashboard()

    def _quick_export_project_by_id(self, sid: str):
        payload = self.history_mgr.load_session(sid)
        if not payload:
            return
        items_data = payload.get("items", [])
        target_pairs = []
        for it in items_data:
            p = str(it.get("path", ""))
            if p and os.path.isfile(p):
                params = engine.TransformParams(
                    angle_deg=float(it.get("angle_deg", 0.0)),
                    v_tilt=float(it.get("v_tilt", 0.0)),
                    h_tilt=float(it.get("h_tilt", 0.0)),
                    crop_mode=str(it.get("crop_mode", self._get_crop_mode())),
                )
                target_pairs.append((p, params))
        if not target_pairs:
            QMessageBox.warning(self, "Không tìm thấy ảnh", "Các file ảnh trong dự án này không còn tồn tại ở đường dẫn cũ.")
            return

        proj_name = str(payload.get("folder_name", "Dự án"))
        default_dir = os.path.join(os.path.dirname(target_pairs[0][0]), "_Straightened")
        sample_pm = self.get_cached_thumb(target_pairs[0][0])

        dlg = ExportSettingsDialog(
            self, default_dir=default_dir, selected_count=len(target_pairs), total_count=len(target_pairs),
            default_scope="locked_project", project_title=proj_name, sample_pm=sample_pm, parent=self,
        )
        if self._run_modal_dialog(dlg) == QDialog.DialogCode.Accepted and dlg.result_config:
            self._launch_export_job(target_pairs, project_name=proj_name, cfg=dlg.result_config)

    # ------------------------------------------------------------------
    # Drag & Drop + File Loading + 6-Thread Parallel Thumbnails
    # ------------------------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = []
        folder = ""
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if os.path.isdir(local):
                folder = local
                for name in sorted(os.listdir(local)):
                    full = os.path.join(local, name)
                    if os.path.isfile(full) and os.path.splitext(name)[1].lower() in engine.SUPPORTED_EXTENSIONS:
                        paths.append(full)
            elif os.path.isfile(local) and os.path.splitext(local)[1].lower() in engine.SUPPORTED_EXTENSIONS:
                paths.append(local)
        if paths:
            if folder:
                self._save_session_now()
                self._clear_current_project(save_before=False)
                self.current_folder = folder
                self.current_project_name = os.path.basename(folder.rstrip("\\/")) or folder
                self.lbl_edit_proj_name.setText(self.current_project_name)
            self._append_image_paths(paths)
            self._save_session_now()
            self.switch_workspace(1)

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục ảnh tạo dự án", self.current_folder)
        if not folder:
            return
        paths = []
        for name in sorted(os.listdir(folder)):
            full = os.path.join(folder, name)
            if os.path.isfile(full) and os.path.splitext(name)[1].lower() in engine.SUPPORTED_EXTENSIONS:
                paths.append(full)
        if not paths:
            QMessageBox.information(self, "Không tìm thấy ảnh", "Thư mục không chứa ảnh JPG/PNG/TIFF/WEBP hợp lệ.")
            return
        self._save_session_now()
        self._clear_current_project(save_before=False)
        self.current_folder = folder
        self.current_project_name = os.path.basename(folder.rstrip("\\/")) or folder
        self.lbl_edit_proj_name.setText(self.current_project_name)
        self._append_image_paths(paths)
        self._save_session_now()
        self.switch_workspace(1)

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Thêm ảnh vào dự án", self.current_folder, "Ảnh (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp)"
        )
        if files:
            if not self.current_folder:
                self.current_folder = os.path.dirname(files[0])
                self.current_project_name = os.path.basename(self.current_folder) or "Dự án mới"
                self.lbl_edit_proj_name.setText(self.current_project_name)
            self._append_image_paths(files)
            self._save_session_now()
            self.switch_workspace(1)

    def _clear_current_project(self, save_before: bool = True):
        if save_before and self.records:
            self._save_session_now()
        self._cancel_analyze()
        if self._thumb_worker and self._thumb_worker.isRunning():
            self._thumb_worker.cancel()
        self.records.clear()
        self.visible_indices.clear()
        with self._cache_lock:
            self._proxy_cache.clear()
        self._undo_stack.clear()
        self._redo_stack.clear()
        self.current_index = -1
        self.current_project_id = ""
        self.current_project_name = ""
        self.lbl_edit_proj_name.setText("Chưa mở dự án")
        self.file_list.clear()
        self.viewport.set_images(QPixmap(), QPixmap())
        self._on_selection_changed()

    def _append_image_paths(self, paths: List[str]):
        existing = {r.path for r in self.records}
        crop_mode = self._get_crop_mode()
        added = 0
        for p in paths:
            if p not in existing:
                self.records.append(
                    ImageRecord(path=p, filename=os.path.basename(p), params=engine.TransformParams(crop_mode=crop_mode))
                )
                existing.add(p)
                added += 1
        if added > 0:
            self._rebuild_file_list(select_first=(self.current_index < 0))
            self._start_filmstrip_thumbnail_loader()

    def get_cached_thumb(self, path: str) -> Optional[QPixmap]:
        return self._thumb_cache.get(path)

    def _start_filmstrip_thumbnail_loader(self):
        # Prioritize photos near current_index so visible thumbnails pop in immediately!
        all_missing = [r.path for r in self.records if r.path not in self._thumb_cache]
        if not all_missing:
            return
        if 0 <= self.current_index < len(self.records):
            ci = self.current_index
            ordered = sorted(
                range(len(self.records)),
                key=lambda i: abs(i - ci),
            )
            all_missing = [self.records[i].path for i in ordered if self.records[i].path not in self._thumb_cache]

        if self._thumb_worker and self._thumb_worker.isRunning():
            self._thumb_worker.cancel()
            self._thumb_worker.wait(100)
        self._thumb_worker = ThumbnailBatchWorker(all_missing, max_edge=240, max_workers=6)
        self._thumb_worker.thumb_ready.connect(self._on_filmstrip_thumb_ready)
        self._thumb_worker.start()

    def _on_filmstrip_thumb_ready(self, path: str, qimg: QImage):
        self._thumb_cache[path] = QPixmap.fromImage(qimg)
        self.file_list.viewport().update()

    def _set_filter(self, key: str):
        self._filter_mode = key
        self._rebuild_file_list(select_first=True)

    def _rebuild_file_list(self, select_first: bool = False):
        prev_idx = self.current_index
        self.file_list.blockSignals(True)
        self.file_list.clear()
        self.visible_indices.clear()

        disp_num = 0
        for i, rec in enumerate(self.records):
            unchanged = engine.is_unchanged_params(rec.params)
            if self._filter_mode == "straightened" and unchanged:
                continue
            elif self._filter_mode == "skipped" and not unchanged:
                continue
            elif self._filter_mode == "warning" and not (rec.analysis and rec.analysis.face_warning):
                continue

            disp_num += 1
            self.visible_indices.append(i)
            item = QListWidgetItem()
            item.setData(ROLE_REC_INDEX, i)
            item.setData(ROLE_DISPLAY_NUM, disp_num)
            item.setData(ROLE_PATH, rec.path)
            item.setToolTip(f"{rec.filename}  |  Xoay: {rec.params.angle_deg:+.1f}°")
            self.file_list.addItem(item)

        self.file_list.blockSignals(False)
        self._update_counter_label()

        if self.visible_indices:
            target_row = 0
            if not select_first and prev_idx in self.visible_indices:
                target_row = self.visible_indices.index(prev_idx)
            self.file_list.setCurrentRow(target_row)
            self._on_list_row_changed(target_row)
            self._on_selection_changed()
        else:
            self.current_index = -1
            self.viewport.set_images(QPixmap(), QPixmap())
            self._on_selection_changed()

    def _update_single_list_row(self, rec_idx: int):
        if rec_idx in self.visible_indices:
            row = self.visible_indices.index(rec_idx)
            item = self.file_list.item(row)
            if item:
                rec = self.records[rec_idx]
                item.setToolTip(f"{rec.filename}  |  Xoay: {rec.params.angle_deg:+.1f}°")
            self.file_list.viewport().update()

    def _update_counter_label(self):
        total = len(self.records)
        n_ok = sum(1 for r in self.records if not engine.is_unchanged_params(r.params))
        n_skip = total - n_ok
        n_warn = sum(1 for r in self.records if r.analysis and r.analysis.face_warning)
        if hasattr(self, "btn_f_all"):
            self.btn_f_all.setText(f"Tất cả ({total})" if total else "Tất cả")
            self.btn_f_ok.setText(f"Đã cân ({n_ok})" if total else "Đã cân")
            self.btn_f_skip.setText(f"Gốc 0° ({n_skip})" if total else "Gốc 0°")
            self.btn_f_warn.setText(f"⚠ Lệch ({n_warn})" if n_warn else "⚠ Cảnh báo")
        if total == 0:
            self.lbl_counter.setText("Chưa có ảnh • Kéo thả hoặc mở thư mục ảnh để bắt đầu")
            return
        pos = (self.visible_indices.index(self.current_index) + 1) if self.current_index in self.visible_indices else 0
        self.lbl_counter.setText(
            f"{self.current_project_name}   |   Ảnh {pos}/{len(self.visible_indices)}   •   Tổng: {total}   •   Đã cân: {n_ok}   •   Gốc 0°: {n_skip}   •   ⚠ {n_warn}"
        )

    def _step_selection(self, delta: int):
        if not self.visible_indices:
            return
        row = self.file_list.currentRow()
        if row < 0:
            row = 0
        new_row = max(0, min(len(self.visible_indices) - 1, row + delta))
        self.file_list.clearSelection()
        self.file_list.setCurrentRow(new_row)

    def _on_list_row_changed(self, row: int):
        if row < 0 or row >= len(self.visible_indices):
            return
        self.current_index = self.visible_indices[row]
        rec = self.records[self.current_index]
        self._sync_controls_from_record(rec)
        self._render_current_preview(fast_interactive=False)
        self._sync_viewport_scan_state()
        self._update_counter_label()
        self._prefetch_neighbors(row)

        info = engine.inspect_photo_info(rec.path)
        if hasattr(self, "lbl_photo_meta"):
            self.lbl_photo_meta.setText(
            f"• Tên file: {info['filename']}\n"
            f"• Dung lượng gốc: {info['size_mb']}\n"
            f"• Kích thước: {info['dimensions']}\n"
            f"• Máy ảnh: {info['camera']}\n"
            f"• Tiêu cự: {info.get('focal', 'Tự ước lượng AI')}\n"
            f"• Hồ sơ màu: {info['icc']}"
        )
        if rec.analysis:
            self._log(f"[{rec.filename}]\n{rec.analysis.reason}")
        self._schedule_autosave()

    # ------------------------------------------------------------------
    # Multi-Selection & Context Menu
    # ------------------------------------------------------------------

    def _get_selected_record_indices(self) -> List[int]:
        rows = sorted({idx.row() for idx in self.file_list.selectedIndexes()})
        res = [self.visible_indices[r] for r in rows if 0 <= r < len(self.visible_indices)]
        if not res and 0 <= self.current_index < len(self.records):
            res = [self.current_index]
        return res

    def _select_all_visible(self):
        if self.workspace_stack.currentIndex() == 1:
            self.file_list.selectAll()

    def _on_selection_changed(self):
        sel = self._get_selected_record_indices()
        n = len(sel)
        self.lbl_sel_pill.setText(f"{n}")
        if n > 1:
            self.btn_auto_selected.setText(f" Cân {n} ảnh (A)")
            self.btn_reset_zero.setText(f"Ảnh gốc ({n})")
        else:
            self.btn_auto_selected.setText(" Cân ảnh này (A)")
            self.btn_reset_zero.setText("Ảnh gốc (R)")

    def _show_list_context_menu(self, pos: QPoint):
        sel = self._get_selected_record_indices()
        if not sel:
            return
        n = len(sel)
        menu = QMenu(self)
        a1 = QAction(f"Cân tự động {n} ảnh đang chọn", self)
        a1.triggered.connect(self.analyze_selected)
        a2 = QAction(f"Xuất {n} ảnh đang chọn (tùy chọn Logo & chất lượng)...", self)
        a2.triggered.connect(lambda: self.open_export_dialog(default_scope="selected"))
        a3 = QAction(f"Đặt về gốc 0° ({n} ảnh)", self)
        a3.triggered.connect(self.reset_selected_to_zero)
        a4 = QAction(f"Khôi phục thông số AI ({n} ảnh)", self)
        a4.triggered.connect(self.restore_selected_ai)
        a5 = QAction("Chọn tất cả ảnh (Ctrl+A)", self)
        a5.triggered.connect(self._select_all_visible)

        menu.addAction(a1)
        menu.addAction(a2)
        menu.addSeparator()
        menu.addAction(a3)
        menu.addAction(a4)
        menu.addSeparator()
        menu.addAction(a5)
        menu.exec(self.file_list.viewport().mapToGlobal(pos))
        QTimer.singleShot(0, self._restore_workspace_focus)

    # ------------------------------------------------------------------
    # Fast Color-Managed Proxy Preview & Manual Controls
    # ------------------------------------------------------------------

    def _get_proxy(self, path: str) -> np.ndarray:
        with self._cache_lock:
            if path in self._proxy_cache:
                self._proxy_cache.move_to_end(path)
                return self._proxy_cache[path]
        # Uses turbo JPEG draft() decode -> 3x-4x faster browsing!
        bgr, _ = engine.load_image_unicode(path, max_dim=1800, for_display_preview=True)
        with self._cache_lock:
            self._proxy_cache[path] = bgr
            while len(self._proxy_cache) > self._max_proxy_cache:
                self._proxy_cache.popitem(last=False)
        return bgr

    def _prefetch_neighbors(self, current_row: int):
        for offset in (1, 2, -1):
            r = current_row + offset
            if 0 <= r < len(self.visible_indices):
                path = self.records[self.visible_indices[r]].path
                with self._cache_lock:
                    already = path in self._proxy_cache
                if not already:
                    self._prefetch_pool.submit(self._safe_prefetch, path)

    def _safe_prefetch(self, path: str):
        try:
            self._get_proxy(path)
        except Exception:
            pass

    def _sync_controls_from_record(self, rec: ImageRecord):
        self._updating_controls = True
        self.sld_angle.setValue(int(round(rec.params.angle_deg * 10)))
        self.sld_vtilt.setValue(int(round(rec.params.v_tilt * 10)))
        self.sld_htilt.setValue(int(round(rec.params.h_tilt * 10)))
        self.spn_angle.setValue(rec.params.angle_deg)
        self.spn_vtilt.setValue(rec.params.v_tilt)
        self.spn_htilt.setValue(rec.params.h_tilt)
        self._updating_controls = False

    def _render_current_preview(self, fast_interactive: bool = False):
        if self.current_index < 0 or self.current_index >= len(self.records):
            return
        rec = self.records[self.current_index]
        try:
            proxy = self._get_proxy(rec.path)
        except Exception as exc:
            self._log(f"Không mở được ảnh {rec.filename}: {exc}")
            return

        rec.params.crop_mode = self._get_crop_mode()
        before_vis = engine.draw_overlay(
            proxy, analysis=rec.analysis, show_grid=self._show_overlay,
            show_lines=self._show_overlay, show_faces=self._show_overlay and self.tgl_face_safe.isChecked(),
        )
        after_bgr, _, loss_pct = engine.apply_transform(
            proxy, angle_deg=rec.params.angle_deg, v_tilt=rec.params.v_tilt, h_tilt=rec.params.h_tilt,
            crop_mode=rec.params.crop_mode, high_quality=(not fast_interactive),
            preserve_sharpness=self._preserve_sharpness,
            fast_interactive=fast_interactive, use_gpu=self._should_use_gpu(),
        )
        after_vis = engine.draw_overlay(
            after_bgr, analysis=None, show_grid=self._show_overlay, show_lines=False, show_faces=False
        )

        warn_msg = ""
        if self.tgl_face_safe.isChecked() and rec.analysis and rec.analysis.faces_norm:
            ph, pw = proxy.shape[:2]
            w_hit, w_txt, _ = engine.check_face_safe_crop(
                pw, ph, rec.analysis.faces_norm, rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt,
                crop_mode=rec.params.crop_mode,
            )
            if w_hit:
                warn_msg = w_txt
            elif rec.analysis.face_warning and not rec.params.is_manual:
                warn_msg = rec.analysis.face_warning_msg

        badge = (
            f"{rec.filename}  |  Xoay: {rec.params.angle_deg:+.2f}°  "
            f"Đổ dọc: {rec.params.v_tilt:+.1f}  Ngang: {rec.params.h_tilt:+.1f}  |  Hao khung: {loss_pct:.1f}%"
        )
        self.viewport.set_images(bgr_to_qpixmap(before_vis), bgr_to_qpixmap(after_vis), warn_msg, badge)

    def _on_toggle_overlay(self, checked: bool):
        self._show_overlay = checked
        self._render_current_preview(fast_interactive=False)

    def _refresh_choice_card_labels(self):
        cur_m = self._get_mode()
        self.btn_mode_wedding.setText(("✓  " if cur_m == "wedding" else "    ") + "Phóng sự cưới — An toàn, bảo vệ mặt && rèm")
        self.btn_mode_event.setText(("✓  " if cur_m == "event" else "    ") + "Sự kiện — Sân khấu, backdrop, tự đứng cột")
        self.btn_mode_graduation.setText(("✓  " if cur_m == "graduation" else "    ") + "Kỷ yếu — Tập thể đông, giữ tối đa khung")

        prof = engine.SCENE_PROFILES.get(cur_m, engine.SCENE_PROFILES["wedding"])
        self.lbl_active_mode_pill.setText(prof["pill"])
        self.lbl_active_mode_pill.setStyleSheet(
            f"background-color: {prof['pill_color']}; color: #ffffff; "
            "border-radius: 4px; padding: 2px 6px; font-size: 9.5px; font-weight: 800;"
        )
        ar_on = self.btn_crop_aspect.isChecked()
        self.btn_crop_aspect.setText(("✓ " if ar_on else "") + "Giữ tỷ lệ 3:2")
        self.btn_crop_max.setText(("✓ " if not ar_on else "") + "Mở tối đa")

    def _apply_scene_proposal(self, scene_key: str):
        prof = engine.SCENE_PROFILES.get(scene_key, engine.SCENE_PROFILES["wedding"])
        self._apply_preset(prof)
        # Update crop_mode on current loaded records so preview reflects immediately
        cm = self._get_crop_mode()
        for rec in self.records:
            rec.params.crop_mode = cm
        self._render_current_preview(fast_interactive=False)
        self._schedule_autosave()

    def _on_crop_mode_changed(self):
        self._refresh_choice_card_labels()
        cm = self._get_crop_mode()
        for rec in self.records:
            rec.params.crop_mode = cm
        self._render_current_preview(fast_interactive=False)
        self._save_settings_now()
        self._schedule_autosave()

    def _refresh_gemini_status_pill(self):
        if not hasattr(self, "lbl_gemini_status"):
            return
        on = self.tgl_online_ai.isChecked()
        has_k = bool(self.txt_api_key.text().strip())
        if on and has_k:
            self.lbl_gemini_status.setText("● SẴN SÀNG")
            self.lbl_gemini_status.setStyleSheet(
                "background-color: rgba(168, 85, 247, 0.25); color: #e9d5ff; border: 1px solid #a855f7; "
                "border-radius: 4px; padding: 1px 6px; font-size: 9px; font-weight: 800;"
            )
        elif on:
            self.lbl_gemini_status.setText("CẦN API KEY")
            self.lbl_gemini_status.setStyleSheet(
                "background-color: rgba(245, 158, 11, 0.20); color: #fde68a; border: 1px solid #f59e0b; "
                "border-radius: 4px; padding: 1px 6px; font-size: 9px; font-weight: 800;"
            )
        else:
            self.lbl_gemini_status.setText("OFFLINE")
            self.lbl_gemini_status.setStyleSheet(
                "background-color: #1f2432; color: #94a3b8; border-radius: 4px; padding: 1px 6px; font-size: 9px; font-weight: 800;"
            )

    def _on_api_key_changed(self):
        self._refresh_gemini_status_pill()
        self._save_settings_now()

    def _on_online_toggled(self, checked: bool):
        self.online_box.setVisible(checked)
        self._refresh_gemini_status_pill()
        self._save_settings_now()

    def _toggle_api_key_visibility(self):
        self.txt_api_key.setEchoMode(
            QLineEdit.EchoMode.Normal if self.txt_api_key.echoMode() == QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password
        )

    def _test_online_api(self):
        key = self.txt_api_key.text().strip()
        model = self._get_online_model_id()
        self._refresh_gemini_status_pill()
        self._save_settings_now()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok, msg = engine.test_gemini_api_key(key, model)
        finally:
            QApplication.restoreOverrideCursor()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Kiểm tra Gemini AI Pro", msg)

    # --- Manual Edits + Undo / Redo ---
    def _snap_params(self, rec: ImageRecord) -> Tuple[float, float, float, bool]:
        return (rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt, rec.params.is_manual)

    def _push_undo(self, idx: int, old_state, new_state):
        if old_state != new_state:
            self._undo_stack.append((idx, old_state, new_state))
            if len(self._undo_stack) > 80:
                self._undo_stack.pop(0)
            self._redo_stack.clear()

    def _on_slider_pressed(self):
        if self.current_index >= 0:
            self._slider_drag_start_state = (self.current_index, self._snap_params(self.records[self.current_index]))

    def _on_slider_released(self):
        if self._slider_drag_start_state is not None:
            idx, old_st = self._slider_drag_start_state
            if 0 <= idx < len(self.records):
                self._push_undo(idx, old_st, self._snap_params(self.records[idx]))
            self._slider_drag_start_state = None
            self._hq_preview_timer.start()
            self._schedule_autosave()

    def _quick_zero_control(self, sld: QSlider, spn: QDoubleSpinBox):
        if self.current_index < 0:
            return
        old_st = self._snap_params(self.records[self.current_index])
        self._updating_controls = True
        sld.setValue(0); spn.setValue(0.0)
        self._updating_controls = False
        self._apply_manual_values_from_spinboxes(push_undo_from=old_st, fast_interactive=False)

    def _on_manual_slider_changed(self):
        if self._updating_controls or self.current_index < 0:
            return
        rec = self.records[self.current_index]
        ang = engine.clean_zero(round(self.sld_angle.value() / 10.0, 2))
        vt = engine.clean_zero(round(self.sld_vtilt.value() / 10.0, 1))
        ht = engine.clean_zero(round(self.sld_htilt.value() / 10.0, 1))

        self._updating_controls = True
        self.spn_angle.setValue(ang); self.spn_vtilt.setValue(vt); self.spn_htilt.setValue(ht)
        self._updating_controls = False

        rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt, rec.params.is_manual = ang, vt, ht, True
        self._update_single_list_row(self.current_index)
        self._update_counter_label()
        self._render_current_preview(fast_interactive=True)
        self._hq_preview_timer.start()
        self._schedule_autosave()

    def _on_manual_spinbox_changed(self):
        if self._updating_controls or self.current_index < 0:
            return
        old_st = self._snap_params(self.records[self.current_index])
        self._apply_manual_values_from_spinboxes(push_undo_from=old_st, fast_interactive=False)

    def _apply_manual_values_from_spinboxes(self, push_undo_from=None, fast_interactive: bool = False):
        rec = self.records[self.current_index]
        ang = engine.clean_zero(round(float(self.spn_angle.value()), 2))
        vt = engine.clean_zero(round(float(self.spn_vtilt.value()), 1))
        ht = engine.clean_zero(round(float(self.spn_htilt.value()), 1))

        self._updating_controls = True
        self.sld_angle.setValue(int(round(ang * 10)))
        self.sld_vtilt.setValue(int(round(vt * 10)))
        self.sld_htilt.setValue(int(round(ht * 10)))
        self._updating_controls = False

        rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt, rec.params.is_manual = ang, vt, ht, True
        if push_undo_from is not None:
            self._push_undo(self.current_index, push_undo_from, self._snap_params(rec))
        self._update_single_list_row(self.current_index)
        self._update_counter_label()
        self._render_current_preview(fast_interactive=fast_interactive)
        self._schedule_autosave()

    def undo_edit(self):
        if not self._undo_stack:
            return
        idx, old_st, new_st = self._undo_stack.pop()
        if 0 <= idx < len(self.records):
            self._redo_stack.append((idx, old_st, new_st))
            rec = self.records[idx]
            rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt, rec.params.is_manual = old_st
            self._update_single_list_row(idx)
            if idx == self.current_index:
                self._sync_controls_from_record(rec)
                self._render_current_preview(fast_interactive=False)
            self._update_counter_label()
            self._schedule_autosave()

    def redo_edit(self):
        if not self._redo_stack:
            return
        idx, old_st, new_st = self._redo_stack.pop()
        if 0 <= idx < len(self.records):
            self._undo_stack.append((idx, old_st, new_st))
            rec = self.records[idx]
            rec.params.angle_deg, rec.params.v_tilt, rec.params.h_tilt, rec.params.is_manual = new_st
            self._update_single_list_row(idx)
            if idx == self.current_index:
                self._sync_controls_from_record(rec)
                self._render_current_preview(fast_interactive=False)
            self._update_counter_label()
            self._schedule_autosave()

    def reset_selected_to_zero(self):
        sel = self._get_selected_record_indices()
        if not sel:
            return
        for idx in sel:
            rec = self.records[idx]
            old_st = self._snap_params(rec)
            rec.params.angle_deg = rec.params.v_tilt = rec.params.h_tilt = 0.0
            rec.params.is_manual = True
            self._push_undo(idx, old_st, self._snap_params(rec))
            self._update_single_list_row(idx)
        if self.current_index in sel:
            self._sync_controls_from_record(self.records[self.current_index])
            self._render_current_preview(fast_interactive=False)
        self._update_counter_label()
        self._schedule_autosave()

    def restore_selected_ai(self):
        sel = self._get_selected_record_indices()
        if not sel:
            return
        if len(sel) == 1 and self.records[sel[0]].analysis is None:
            self.analyze_selected()
            return
        for idx in sel:
            rec = self.records[idx]
            if rec.analysis is None:
                continue
            old_st = self._snap_params(rec)
            rec.params.angle_deg = engine.clean_zero(rec.analysis.applied_angle)
            rec.params.v_tilt = engine.clean_zero(rec.analysis.applied_v_tilt)
            rec.params.h_tilt = 0.0
            rec.params.is_manual = False
            self._push_undo(idx, old_st, self._snap_params(rec))
            self._update_single_list_row(idx)
        if self.current_index in sel:
            self._sync_controls_from_record(self.records[self.current_index])
            self._render_current_preview(fast_interactive=False)
        self._update_counter_label()
        self._schedule_autosave()

    # ------------------------------------------------------------------
    # Selective & Batch AI Analysis
    # ------------------------------------------------------------------

    def analyze_selected(self):
        sel = self._get_selected_record_indices()
        if not sel:
            QMessageBox.information(self, "Chưa chọn ảnh", "Hãy chọn 1 hoặc nhiều ảnh để phân tích.")
            return
        self._start_batch_analyze(sel, force_online=False)

    def analyze_current_online_once(self):
        if self.current_index >= 0:
            if not self.txt_api_key.text().strip():
                QMessageBox.warning(self, "Thiếu API Key", "Hãy dán Gemini API Key để dùng AI Online.")
                return
            self._start_batch_analyze([self.current_index], force_online=True)

    def _apply_analysis_to_record(self, idx: int, res: engine.AnalysisResult):
        rec = self.records[idx]
        rec.analysis = res
        rec.analyzed = True
        rec.params.angle_deg = engine.clean_zero(res.applied_angle)
        rec.params.v_tilt = engine.clean_zero(res.applied_v_tilt)
        rec.params.h_tilt = engine.clean_zero(getattr(res, "applied_h_tilt", 0.0))
        rec.params.crop_mode = self._get_crop_mode()
        rec.params.is_manual = False
        self._update_single_list_row(idx)
        self._update_counter_label()

    def analyze_all(self):
        if not self.records:
            QMessageBox.information(self, "Chưa có ảnh", "Hãy mở dự án trước khi phân tích hàng loạt.")
            return
        self._start_batch_analyze(list(range(len(self.records))), force_online=False)

    def _format_photo_flash_text(self, rec: ImageRecord) -> Tuple[str, bool]:
        is_warn = bool(rec.analysis and rec.analysis.face_warning)
        if abs(rec.params.angle_deg) >= 0.05 or abs(rec.params.v_tilt) >= 0.05:
            vt_s = f" • V{rec.params.v_tilt:+.1f}" if abs(rec.params.v_tilt) >= 0.1 else ""
            return f"✓ Đã cân {rec.params.angle_deg:+.2f}°{vt_s}", is_warn
        return "✓ Giữ nguyên ảnh gốc (0°)", is_warn

    def _sync_viewport_scan_state(self):
        """Shows on-photo laser scan FX ONLY while the currently viewed photo is still being analyzed."""
        if 0 <= self.current_index < len(self.records) and self.current_index in self._scanning_indices:
            rec = self.records[self.current_index]
            if self._scan_batch_total <= 1:
                title = "AI Online đang cân..." if self._scan_force_online else "AI đang cân thẳng..."
            else:
                title = f"AI đang cân {self._scan_done_count}/{self._scan_batch_total} ảnh"
            self.viewport.start_scan_effect(
                title=title,
                sub=rec.filename,
                done=self._scan_done_count,
                total=max(1, self._scan_batch_total),
            )
        elif self.viewport.is_scanning():
            # Already finished (or not queued) -> hide scan effect immediately for clear viewing!
            self.viewport.stop_scan_effect(flash_success=False)

    def _start_batch_analyze(self, indices: List[int], force_online: bool = False):
        if self._analyze_worker and self._analyze_worker.isRunning():
            return
        if not indices:
            return
        api_key = self.txt_api_key.text().strip()
        use_online = (force_online or self.tgl_online_ai.isChecked()) and bool(api_key)

        self._scan_done_count = 0
        self._scan_batch_total = len(indices)
        self._scan_single_target = indices[0] if len(indices) == 1 else -1
        self._scan_force_online = force_online
        self._scanning_indices = set(indices)
        self._scan_old_states = {i: self._snap_params(self.records[i]) for i in indices if 0 <= i < len(self.records)}

        # Only show laser scan on viewport if the currently viewed photo is in this scan batch!
        self._sync_viewport_scan_state()
        self._filmstrip_fx_timer.start()

        self.analyze_progress.setVisible(len(indices) > 1)
        self.analyze_progress.setMaximum(len(indices))
        self.analyze_progress.setValue(0)
        self.btn_cancel_analyze.setVisible(True)
        self.btn_cancel_analyze.setEnabled(True)
        self.btn_auto_selected.setEnabled(False)
        self.btn_auto_all.setEnabled(False)

        self._analyze_worker = BatchAnalyzeWorker(
            records=self.records, mode=self._get_mode(), sensitivity=self._get_sensitivity(),
            auto_keystone=self.tgl_auto_keystone.isChecked(), crop_mode=self._get_crop_mode(),
            detect_faces=self.tgl_face_safe.isChecked(), face_safe_backoff=self.tgl_face_backoff.isChecked(),
            max_crop_loss_pct=float(self.spin_max_loss.value()),
            online_ai=use_online, api_key=api_key, online_model=self._get_online_model_id(), online_strategy=("all" if force_online else self._get_online_strategy()),
            max_workers=self._threads, indices=indices, ai_engine=self._get_ai_engine_mode(),
        )
        self._analyze_worker.item_done.connect(self._on_batch_analyze_item)
        self._analyze_worker.progress.connect(self._on_batch_analyze_progress)
        self._analyze_worker.finished_all.connect(self._on_batch_analyze_finished)
        self._analyze_worker.start()

    def _on_batch_analyze_item(self, idx: int, res: engine.AnalysisResult):
        self._scanning_indices.discard(idx)
        old_st = self._scan_old_states.pop(idx, None)
        self._apply_analysis_to_record(idx, res)
        if old_st is not None and 0 <= idx < len(self.records):
            self._push_undo(idx, old_st, self._snap_params(self.records[idx]))
        if idx == self.current_index:
            rec = self.records[idx]
            self._sync_controls_from_record(rec)
            self._render_current_preview(fast_interactive=False)
            # Disappear scan effect IMMEDIATELY on this finished photo with a brief snap flash!
            flash_txt, is_warn = self._format_photo_flash_text(rec)
            self.viewport.stop_scan_effect(flash_success=True, flash_text=flash_txt, is_warning=is_warn)
            self._log(f"[{rec.filename}]\n{res.reason}")

    def _on_batch_analyze_progress(self, done: int, total: int, filename: str):
        self._scan_done_count = done
        self.analyze_progress.setValue(done)
        self.analyze_progress.setFormat(f"Phân tích {done}/{total} — {filename}")
        if self.viewport.is_scanning():
            cur_name = self.records[self.current_index].filename if 0 <= self.current_index < len(self.records) else filename
            self.viewport.update_scan_progress(done, total, cur_name)
        if done % 16 == 0:
            self._save_session_now()

    def _on_batch_analyze_finished(self, cancelled: bool, done: int, total: int):
        self._scanning_indices.clear()
        self._scan_old_states.clear()
        self._scan_done_count = 0
        self._scan_batch_total = 0
        self._filmstrip_fx_timer.stop()
        self.file_list.viewport().update()

        self.analyze_progress.setVisible(False)
        self.btn_cancel_analyze.setVisible(False)
        self.btn_auto_selected.setEnabled(True)
        self.btn_auto_all.setEnabled(True)

        if self.viewport.is_scanning():
            self.viewport.stop_scan_effect(flash_success=False)

        self._save_session_now()
        if total > 1 or cancelled:
            self._log(f"{'⏹ Đã hủy' if cancelled else '✓ Hoàn tất'} phân tích {done}/{total} ảnh (đã tự lưu dự án).")

    def _cancel_analyze(self):
        if self._analyze_worker and self._analyze_worker.isRunning():
            self.btn_cancel_analyze.setEnabled(False)
            self._analyze_worker.cancel()

    # ------------------------------------------------------------------
    # Export Studio Modal & Queue Manager
    # ------------------------------------------------------------------

    def open_export_dialog_default(self):
        if not self.records:
            QMessageBox.information(self, "Chưa mở dự án", "Hãy mở một dự án ảnh trước khi bấm Xuất.")
            return
        sel = self._get_selected_record_indices()
        # Smart default: if user selected > 1 photos (Shift/Ctrl), default to "selected"; else default to "all"
        def_scope = "selected" if len(sel) > 1 else "all"
        self.open_export_dialog(default_scope=def_scope)

    def open_export_dialog(self, default_scope: str = "all"):
        if not self.records:
            return
        sel = self._get_selected_record_indices()
        base_dir = os.path.dirname(self.records[0].path)
        default_out = os.path.join(base_dir, "_Straightened")

        sample_pm = None
        if 0 <= self.current_index < len(self.records):
            sample_pm = self.get_cached_thumb(self.records[self.current_index].path)
        if sample_pm is None:
            sample_pm = self.get_cached_thumb(self.records[0].path)

        dlg = ExportSettingsDialog(
            self,
            default_dir=default_out,
            selected_count=len(sel),
            total_count=len(self.records),
            default_scope=default_scope,
            project_title=self.current_project_name or "Dự án",
            sample_pm=sample_pm,
            parent=self,
        )
        if self._run_modal_dialog(dlg) != QDialog.DialogCode.Accepted or not dlg.result_config:
            return

        cfg = dlg.result_config
        if cfg["scope"] == "selected" and sel:
            pairs = [(self.records[i].path, self.records[i].params) for i in sel]
            label = f"{self.current_project_name} ({len(sel)} ảnh chọn)"
        else:
            pairs = [(r.path, r.params) for r in self.records]
            label = self.current_project_name or "Dự án"

        self._launch_export_job(pairs, project_name=label, cfg=cfg)

    def _launch_export_job(self, items: List[Tuple[str, engine.TransformParams]], project_name: str, cfg: Dict[str, Any]):
        if not items:
            return
        self._save_session_now()
        out_dir = str(cfg["out_dir"])

        # Protect original files if user typed/picked exact source directory
        src_dirs = {os.path.normcase(os.path.abspath(os.path.dirname(p))) for p, _ in items}
        if os.path.normcase(os.path.abspath(out_dir)) in src_dirs:
            out_dir = os.path.join(out_dir, "_Straightened")

        job_id = uuid.uuid4().hex[:10]
        use_gpu = self._should_use_gpu(cfg.get("hw_backend"))
        n_threads = int(cfg.get("threads", self._threads))
        backend_txt = "GPU OpenCL" if use_gpu else f"CPU {n_threads} luồng"
        wm_cfg: Optional[engine.WatermarkConfig] = cfg.get("watermark")

        worker = BatchExportWorker(
            job_id=job_id,
            items=items,
            out_dir=out_dir,
            jpg_mode=str(cfg.get("jpg_mode", "smart_match")),
            keep_icc=bool(cfg.get("keep_meta", True)),
            keep_exif=bool(cfg.get("keep_meta", True)),
            copy_if_unchanged=bool(cfg.get("copy_raw", True)),
            preserve_sharpness=bool(cfg.get("preserve_sharpness", False)),
            output_format=str(cfg.get("output_format", "same")),
            use_gpu=use_gpu,
            watermark=wm_cfg,
            max_workers=n_threads,
        )
        job = ExportJobRecord(
            job_id=job_id,
            project_name=project_name,
            out_dir=out_dir,
            started_at=datetime.now().strftime("%H:%M:%S %d/%m"),
            started_ts=time.perf_counter(),
            total=len(items),
            backend_txt=backend_txt,
            worker=worker,
        )
        self.active_export_jobs.insert(0, job)

        worker.progress.connect(self._on_export_job_progress)
        worker.finished_export.connect(self._on_export_job_finished)
        worker.start()

        self._update_progress_pill()
        self.open_export_details_dialog(tab="running")

    def open_export_details_dialog(self, tab: Optional[str] = None):
        if self._export_dialog is None:
            self._export_dialog = ExportDetailsDialog(self, self)
        if tab == "running":
            self._export_dialog.show_running_tab()
        elif tab == "done":
            self._export_dialog.show_done_tab()
        else:
            self._export_dialog.refresh_view()
        self._export_dialog.show()
        self._export_dialog.raise_()
        self._export_dialog.activateWindow()

    def _find_job(self, job_id: str) -> Optional[ExportJobRecord]:
        for j in self.active_export_jobs:
            if j.job_id == job_id:
                return j
        return None

    def _on_export_job_progress(self, job_id: str, done: int, total: int, filename: str, ok: bool, msg: str):
        job = self._find_job(job_id)
        if job:
            job.done = done
            job.current_file = filename
            if ok:
                job.ok += 1
        if ok:
            for idx, r in enumerate(self.records):
                if r.filename == filename:
                    r.exported = True
                    self._update_single_list_row(idx)
                    break
        self._update_progress_pill()
        if self._export_dialog and self._export_dialog.isVisible():
            self._export_dialog.refresh_view()

    def _on_export_job_finished(self, job_id: str, summary: dict, out_dir: str):
        job = self._find_job(job_id)
        if job:
            job.status = "cancelled" if summary.get("cancelled") else "done"
            job.duration_sec = float(summary.get("duration_sec", 0.0))
            has_logo = bool(job.worker and job.worker.watermark and job.worker.watermark.enabled)
            self.history_mgr.add_export_record({
                "job_id": job.job_id,
                "project_name": job.project_name,
                "out_dir": out_dir,
                "finished_at": datetime.now().strftime("%H:%M:%S %d/%m/%Y"),
                "duration_sec": job.duration_sec,
                "total": summary.get("total", job.total),
                "ok": summary.get("ok", 0),
                "copied_raw": summary.get("copied_raw", 0),
                "failed": summary.get("failed", 0),
                "cancelled": bool(summary.get("cancelled", False)),
                "backend": job.backend_txt,
                "has_logo": has_logo,
            })
        self._save_session_now()
        self._update_progress_pill()
        if self._export_dialog and self._export_dialog.isVisible():
            still_running = any(j.status in ("running", "paused") for j in self.active_export_jobs)
            if not still_running:
                self._export_dialog.show_done_tab()
            else:
                self._export_dialog.refresh_view()

    def toggle_pause_export_job(self, job_id: str):
        job = self._find_job(job_id)
        if not job or not job.worker:
            return
        if job.status == "paused":
            job.worker.resume()
            job.status = "running"
        else:
            job.worker.pause()
            job.status = "paused"
        if self._export_dialog:
            self._export_dialog.refresh_view()

    def cancel_export_job(self, job_id: str):
        job = self._find_job(job_id)
        if job and job.worker:
            job.worker.cancel()

    def pause_all_exports(self):
        for j in self.active_export_jobs:
            if j.status == "running" and j.worker:
                j.worker.pause()
                j.status = "paused"
        if self._export_dialog:
            self._export_dialog.refresh_view()

    def resume_all_exports(self):
        for j in self.active_export_jobs:
            if j.status == "paused" and j.worker:
                j.worker.resume()
                j.status = "running"
        if self._export_dialog:
            self._export_dialog.refresh_view()

    def clear_completed_exports(self):
        self.history_mgr.clear_export_history()
        if self._export_dialog:
            self._export_dialog.refresh_view()

    def _update_progress_pill(self):
        running = [j for j in self.active_export_jobs if j.status in ("running", "paused")]
        if running:
            tot = sum(j.total for j in running)
            dn = sum(j.done for j in running)
            self.btn_progress_mgr.setText(f" Tiến trình ({dn}/{tot})")
            self.btn_progress_mgr.setStyleSheet(
                "background-color: #164e63; border: 1.5px solid #22d3ee; border-radius: 16px; "
                "color: #ffffff; padding: 5px 13px; font-weight: 800;"
            )
        else:
            self.btn_progress_mgr.setText(" Tiến trình")
            self.btn_progress_mgr.setStyleSheet("")

    def _log(self, text: str):
        if hasattr(self, "log_box"):
            self.log_box.setPlainText(text)
        if hasattr(self, "lbl_ai_note_compact"):
            self.lbl_ai_note_compact.setText(text.strip())


def _load_app_window_icon() -> QIcon:
    """Loads bundled cnt_tilt.ico when packaged as .exe or local, falling back to crisp vector logo."""
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(getattr(sys, "_MEIPASS"), "cnt_tilt.ico"))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, "cnt_tilt.ico"))
    for p in candidates:
        if os.path.isfile(p):
            ico = QIcon(p)
            if not ico.isNull():
                return ico
    return make_icon("logo", "#ffffff", 32)


def main():
    if "--cleanup-update" in sys.argv:
        try:
            ci = sys.argv.index("--cleanup-update")
            p_del = sys.argv[ci + 1] if (ci + 1 < len(sys.argv)) else ""
            if p_del:
                def _bg_del(fp: str):
                    for _ in range(20):
                        time.sleep(0.5)
                        try:
                            if os.path.isfile(fp):
                                os.remove(fp)
                            if not os.path.exists(fp):
                                break
                        except Exception:
                            pass
                threading.Thread(target=_bg_del, args=(p_del,), daemon=True).start()
        except Exception:
            pass

    # Ensure Windows 11 taskbar displays the custom CNT Tilt icon cleanly
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ChuToanFoto.CNTTilt.8")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("CNT Tilt")
    app.setApplicationDisplayName("CNT Tilt")
    app.setOrganizationName("Chu Toan Foto")
    app.setWindowIcon(_load_app_window_icon())
    app.setStyleSheet(build_studio_qss())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
