# -*- coding: utf-8 -*-
"""
CNT Tilt v8.2 — Pro Dual-Tone 3x Supersampled Vector Icon Engine (Synced with CNT Pick v6.0)
  - Renders razor-sharp 3x supersampled anti-aliased QPainter icons with translucent duotone fills
  - Auto-generates crisp HiDPI 32x32 PNG assets for QSS QCheckBox checkmark & QComboBox chevron
    so Windows Qt6 NEVER renders flat grey square arrows!
"""

from __future__ import annotations

import math
import os
import sys
from typing import Dict, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

_ICON_CACHE: Dict[Tuple[str, str, int], QIcon] = {}
_QSS_ASSET_CACHE: Dict[str, str] = {}


def find_bundled_asset(filename: str) -> Optional[str]:
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(getattr(sys, "_MEIPASS"), filename))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), filename))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def ensure_qss_control_icons(base_dir: str) -> Dict[str, str]:
    """
    Generates crisp 32x32 anti-aliased PNG files for QSS QCheckBox checkmark & QComboBox chevron
    and returns forward-slash paths safe for Qt StyleSheet url(...).
    """
    if "check" in _QSS_ASSET_CACHE and "chevron" in _QSS_ASSET_CACHE:
        p_ck = _QSS_ASSET_CACHE["check"]
        p_ch = _QSS_ASSET_CACHE["chevron"]
        if os.path.isfile(p_ck) and os.path.isfile(p_ch):
            return {"check": p_ck.replace("\\", "/"), "chevron": p_ch.replace("\\", "/")}

    icon_dir = os.path.join(base_dir, "ui_assets")
    os.makedirs(icon_dir, exist_ok=True)

    # 1. Crisp white checkmark for QCheckBox::indicator:checked
    p_ck = os.path.join(icon_dir, "tilt_ui_check.png")
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor("#ffffff"), 3.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPolyline(QPolygonF([QPointF(7.5, 16.5), QPointF(13.5, 22.5), QPointF(25.0, 10.0)]))
    p.end()
    pm.save(p_ck, "PNG")

    # 2. Crisp chevron-down for QComboBox::down-arrow
    p_ch = os.path.join(icon_dir, "tilt_ui_chevron.png")
    pm2 = QPixmap(32, 32)
    pm2.fill(Qt.GlobalColor.transparent)
    p2 = QPainter(pm2)
    p2.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen2 = QPen(QColor("#94a3b8"), 3.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p2.setPen(pen2)
    p2.drawPolyline(QPolygonF([QPointF(8.5, 12.5), QPointF(16.0, 20.5), QPointF(23.5, 12.5)]))
    p2.end()
    pm2.save(p_ch, "PNG")

    _QSS_ASSET_CACHE["check"] = p_ck
    _QSS_ASSET_CACHE["chevron"] = p_ch
    return {"check": p_ck.replace("\\", "/"), "chevron": p_ch.replace("\\", "/")}


def make_icon(name: str, color: str = "#cbd5e1", size: int = 20) -> QIcon:
    key = (name, color, size)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    if name == "logo":
        p_ico = find_bundled_asset("cnt_tilt.ico") or find_bundled_asset("cnt_tilt_512.png")
        if p_ico and os.path.isfile(p_ico):
            ic = QIcon(p_ico)
            if not ic.isNull():
                _ICON_CACHE[key] = ic
                return ic

    s = size * 3  # 3x HiDPI supersampling for razor-sharp studio clarity!
    pm = QPixmap(s, s)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    col_hex = "#a3e635" if (name == "ai" and color == "accent") else color
    c = QColor(col_hex)
    fill_soft = QColor(c.red(), c.green(), c.blue(), 42)
    fill_med = QColor(c.red(), c.green(), c.blue(), 82)
    sw = max(2.8, s * 0.074)
    pen = QPen(c, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    m = s * 0.145
    w = s - 2 * m
    cx, cy = s * 0.5, s * 0.5

    if name == "logo":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#08090c")))
        p.drawRoundedRect(QRectF(2, 2, s - 4, s - 4), s * 0.24, s * 0.24)
        p.setPen(QPen(QColor("#facc15"), sw))
        p.drawLine(QPointF(m, cy), QPointF(s - m, cy))
        p.setBrush(QBrush(QColor("#08090c")))
        p.drawEllipse(QPointF(cx, cy), s * 0.14, s * 0.14)

    elif name in ("ai", "ai_chip"):
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m + w * 0.12, m + w * 0.12, w * 0.76, w * 0.76), s * 0.10, s * 0.10)
        for frac in (0.36, 0.64):
            p.drawLine(QPointF(s * frac, m), QPointF(s * frac, m + w * 0.12))
            p.drawLine(QPointF(s * frac, s - m - w * 0.12), QPointF(s * frac, s - m))
            p.drawLine(QPointF(m, s * frac), QPointF(m + w * 0.12, s * frac))
            p.drawLine(QPointF(s - m - w * 0.12, s * frac), QPointF(s - m, s * frac))
        p.setFont(QFont("Segoe UI", int(s * 0.25), QFont.Weight.Black))
        p.drawText(QRectF(0, 0, s, s), Qt.AlignmentFlag.AlignCenter, "AI")

    elif name == "sparkle":
        scx, scy = cx - w * 0.06, cy + w * 0.04
        r1 = w * 0.42
        pts = QPolygonF([
            QPointF(scx, scy - r1),
            QPointF(scx + r1 * 0.26, scy - r1 * 0.26),
            QPointF(scx + r1, scy),
            QPointF(scx + r1 * 0.26, scy + r1 * 0.26),
            QPointF(scx, scy + r1),
            QPointF(scx - r1 * 0.26, scy + r1 * 0.26),
            QPointF(scx - r1, scy),
            QPointF(scx - r1 * 0.26, scy - r1 * 0.26),
        ])
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(pts)
        mx, my, r2 = s - m - w * 0.16, m + w * 0.16, w * 0.16
        pts2 = QPolygonF([
            QPointF(mx, my - r2), QPointF(mx + r2 * 0.28, my - r2 * 0.28),
            QPointF(mx + r2, my), QPointF(mx + r2 * 0.28, my + r2 * 0.28),
            QPointF(mx, my + r2), QPointF(mx - r2 * 0.28, my + r2 * 0.28),
            QPointF(mx - r2, my), QPointF(mx - r2 * 0.28, my - r2 * 0.28),
        ])
        p.drawPolygon(pts2)

    elif name == "preset":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m + w * 0.18, w * 0.72, w * 0.72), s * 0.10, s * 0.10)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(m + w * 0.26, m + w * 0.04)
        path.lineTo(s - m - s * 0.06, m + w * 0.04)
        path.quadTo(s - m, m + w * 0.04, s - m, m + w * 0.10)
        path.lineTo(s - m, s - m - w * 0.22)
        p.drawPath(path)

    elif name == "sliders":
        for yf, xf in ((0.24, 0.32), (0.50, 0.68), (0.76, 0.42)):
            y = m + w * yf
            p.drawLine(QPointF(m, y), QPointF(s - m, y))
            p.setBrush(QBrush(c))
            p.drawEllipse(QPointF(m + w * xf, y), s * 0.075, s * 0.075)

    elif name == "export":
        tray = QPainterPath()
        tray.moveTo(m, s * 0.64)
        tray.lineTo(m, s - m - s * 0.05)
        tray.quadTo(m, s - m, m + s * 0.06, s - m)
        tray.lineTo(s - m - s * 0.06, s - m)
        tray.quadTo(s - m, s - m, s - m, s - m - s * 0.05)
        tray.lineTo(s - m, s * 0.64)
        p.drawPath(tray)
        p.drawLine(QPointF(cx, s * 0.66), QPointF(cx, m + 2))
        p.drawPolyline(QPolygonF([
            QPointF(cx - w * 0.22, m + w * 0.24),
            QPointF(cx, m + 2),
            QPointF(cx + w * 0.22, m + w * 0.24),
        ]))

    elif name == "download":
        p.drawLine(QPointF(cx, m + 1), QPointF(cx, s * 0.66))
        p.drawPolyline(QPolygonF([
            QPointF(cx - w * 0.24, s * 0.44),
            QPointF(cx, s * 0.66),
            QPointF(cx + w * 0.24, s * 0.44),
        ]))
        p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))

    elif name == "progress":
        p.drawLine(QPointF(m, s * 0.34), QPointF(s - m, s * 0.34))
        p.drawPolyline(QPolygonF([
            QPointF(s - m - w * 0.20, s * 0.19),
            QPointF(s - m, s * 0.34),
            QPointF(s - m - w * 0.20, s * 0.49),
        ]))
        p.drawLine(QPointF(s - m, s * 0.68), QPointF(m, s * 0.68))
        p.drawPolyline(QPolygonF([
            QPointF(m + w * 0.20, s * 0.53),
            QPointF(m, s * 0.68),
            QPointF(m + w * 0.20, s * 0.83),
        ]))

    elif name == "info":
        p.setBrush(QBrush(fill_soft))
        p.drawEllipse(QRectF(m, m, w, w))
        p.drawLine(QPointF(cx, cy - w * 0.04), QPointF(cx, s - m - w * 0.20))
        p.setBrush(QBrush(c))
        p.drawEllipse(QPointF(cx, m + w * 0.26), s * 0.045, s * 0.045)

    elif name in ("folder_plus", "folder_open", "folder"):
        path = QPainterPath()
        r_f = s * 0.075
        y_top = m + w * 0.14
        y_tab = m + w * 0.30
        path.moveTo(m, y_top + r_f)
        path.quadTo(m, y_top, m + r_f, y_top)
        path.lineTo(m + w * 0.36, y_top)
        path.lineTo(m + w * 0.47, y_tab)
        path.lineTo(s - m - r_f, y_tab)
        path.quadTo(s - m, y_tab, s - m, y_tab + r_f)
        path.lineTo(s - m, s - m - r_f)
        path.quadTo(s - m, s - m, s - m - r_f, s - m)
        path.lineTo(m + r_f, s - m)
        path.quadTo(m, s - m, m, s - m - r_f)
        path.closeSubpath()
        p.setBrush(QBrush(fill_soft))
        p.drawPath(path)
        if name == "folder_plus":
            p.setBrush(Qt.BrushStyle.NoBrush)
            py = s * 0.61
            p.drawLine(QPointF(cx - w * 0.14, py), QPointF(cx + w * 0.14, py))
            p.drawLine(QPointF(cx, py - w * 0.14), QPointF(cx, py + w * 0.14))

    elif name == "plus":
        p.drawLine(QPointF(cx - w * 0.32, cy), QPointF(cx + w * 0.32, cy))
        p.drawLine(QPointF(cx, cy - w * 0.32), QPointF(cx, cy + w * 0.32))

    elif name == "grid":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m, w, w), s * 0.09, s * 0.09)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(m + w / 3.0, m), QPointF(m + w / 3.0, s - m))
        p.drawLine(QPointF(m + 2 * w / 3.0, m), QPointF(m + 2 * w / 3.0, s - m))
        p.drawLine(QPointF(m, m + w / 3.0), QPointF(s - m, m + w / 3.0))
        p.drawLine(QPointF(m, m + 2 * w / 3.0), QPointF(s - m, m + 2 * w / 3.0))

    elif name == "split":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m + w * 0.08, w * 0.5, w * 0.84), s * 0.07, s * 0.07)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(m, m + w * 0.08, w, w * 0.84), s * 0.08, s * 0.08)
        p.drawLine(QPointF(cx, m - w * 0.02), QPointF(cx, s - m + w * 0.02))

    elif name == "sbs":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m + w * 0.08, w * 0.42, w * 0.84), s * 0.08, s * 0.08)
        p.drawRoundedRect(QRectF(s - m - w * 0.42, m + w * 0.08, w * 0.42, w * 0.84), s * 0.08, s * 0.08)

    elif name == "full":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m + w * 0.08, w, w * 0.84), s * 0.09, s * 0.09)

    elif name == "fit":
        r = w * 0.35
        p.setBrush(QBrush(fill_soft))
        p.drawEllipse(QPointF(m + r, m + r), r, r)
        p.drawLine(QPointF(m + r * 1.72, m + r * 1.72), QPointF(s - m, s - m))

    elif name == "gpu":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m + w * 0.14, m + w * 0.14, w * 0.72, w * 0.72), s * 0.10, s * 0.10)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for frac in (0.34, 0.50, 0.66):
            p.drawLine(QPointF(s * frac, m), QPointF(s * frac, m + w * 0.14))
            p.drawLine(QPointF(s * frac, s - m - w * 0.14), QPointF(s * frac, s - m))
            p.drawLine(QPointF(m, s * frac), QPointF(m + w * 0.14, s * frac))
            p.drawLine(QPointF(s - m - w * 0.14, s * frac), QPointF(s - m, s * frac))
        p.setBrush(QBrush(fill_med))
        p.drawRoundedRect(QRectF(m + w * 0.32, m + w * 0.32, w * 0.36, w * 0.36), s * 0.05, s * 0.05)

    elif name == "play":
        poly = QPolygonF([
            QPointF(m + w * 0.18, m + w * 0.08),
            QPointF(s - m - w * 0.08, cy),
            QPointF(m + w * 0.18, s - m - w * 0.08),
        ])
        p.setBrush(QBrush(c))
        p.drawPolygon(poly)

    elif name == "pause":
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(m + w * 0.15, m + w * 0.10, w * 0.24, w * 0.80), s * 0.06, s * 0.06)
        p.drawRoundedRect(QRectF(s - m - w * 0.39, m + w * 0.10, w * 0.24, w * 0.80), s * 0.06, s * 0.06)

    elif name == "stop":
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(m + w * 0.14, m + w * 0.14, w * 0.72, w * 0.72), s * 0.10, s * 0.10)

    elif name == "more":
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        for frac in (0.25, 0.50, 0.75):
            p.drawEllipse(QPointF(s * frac, cy), s * 0.065, s * 0.065)

    elif name == "update":
        rect_u = QRectF(m + w * 0.06, m + w * 0.06, w * 0.88, w * 0.88)
        p.drawArc(rect_u, 40 * 16, 285 * 16)
        ax, ay = m + w * 0.86, m + w * 0.26
        p.drawLine(QPointF(ax, ay), QPointF(ax - w * 0.22, ay - w * 0.03))
        p.drawLine(QPointF(ax, ay), QPointF(ax - w * 0.02, ay - w * 0.22))

    elif name == "stamp":
        p.setBrush(QBrush(fill_soft))
        p.drawRoundedRect(QRectF(m, m + w * 0.14, w, w * 0.72), s * 0.10, s * 0.10)
        p.setBrush(QBrush(c))
        p.drawEllipse(QPointF(m + w * 0.30, m + w * 0.40), w * 0.08, w * 0.08)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([
            QPointF(m + w * 0.10, m + w * 0.78),
            QPointF(m + w * 0.44, m + w * 0.50),
            QPointF(m + w * 0.62, m + w * 0.66),
            QPointF(m + w * 0.76, m + w * 0.55),
            QPointF(m + w * 0.90, m + w * 0.78),
        ]))

    elif name == "eye":
        eye_p = QPainterPath()
        eye_p.moveTo(m, cy)
        eye_p.quadTo(cx, m + w * 0.08, s - m, cy)
        eye_p.quadTo(cx, s - m - w * 0.08, m, cy)
        p.setBrush(QBrush(fill_soft))
        p.drawPath(eye_p)
        p.setBrush(QBrush(c))
        p.drawEllipse(QPointF(cx, cy), w * 0.14, w * 0.14)

    elif name == "undo":
        p.drawArc(QRectF(m + w * 0.12, m + w * 0.26, w * 0.76, w * 0.62), 0 * 16, 175 * 16)
        p.drawPolyline(QPolygonF([
            QPointF(m + w * 0.28, m + w * 0.14),
            QPointF(m + w * 0.10, m + w * 0.32),
            QPointF(m + w * 0.28, m + w * 0.50),
        ]))

    elif name == "reset":
        rect_r = QRectF(m + w * 0.08, m + w * 0.08, w * 0.84, w * 0.84)
        p.drawArc(rect_r, 140 * 16, -280 * 16)
        ax, ay = m + w * 0.16, m + w * 0.28
        p.drawLine(QPointF(ax, ay), QPointF(ax + w * 0.22, ay - w * 0.03))
        p.drawLine(QPointF(ax, ay), QPointF(ax + w * 0.02, ay - w * 0.22))

    elif name == "check":
        p.drawPolyline(QPolygonF([
            QPointF(m + w * 0.10, cy + w * 0.04),
            QPointF(cx - w * 0.08, s - m - w * 0.14),
            QPointF(s - m - w * 0.06, m + w * 0.18),
        ]))

    p.end()
    icon = QIcon(pm)
    _ICON_CACHE[key] = icon
    return icon
