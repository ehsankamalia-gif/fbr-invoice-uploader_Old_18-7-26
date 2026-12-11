"""House mark for the window, the taskbar, and the top bar.

A navy tile with a brass rail, the same two colours as the login
nameplate, and the letters ET. Drawn in code so 16px and 256px stay sharp.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_NAVY = QColor("#122033")
_BRASS = QColor("#c4a36a")
_LETTERS = QColor("#f6ead2")


def _stroke(painter: QPainter, width: float, start: QPointF, end: QPointF) -> None:
    pen = QPen(_LETTERS)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.drawLine(start, end)


def render_mark(size: int) -> QPixmap:
    size = max(16, int(size))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    side = float(size)
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(0.5, 0.5, side - 1.0, side - 1.0), side * 0.22, side * 0.22)
    painter.fillPath(tile, _NAVY)
    painter.setClipPath(tile)

    rail = side * 0.085
    painter.fillRect(QRectF(0, 0, rail, side), _BRASS)

    # ET is drawn as strokes so the mark stays the same at 16px and 256px.
    stroke = max(1.2, side * 0.055)
    left = rail + side * 0.12
    right = side * 0.88
    top = side * 0.22
    bottom = side * 0.62
    gap = side * 0.07
    letter_w = (right - left - gap) / 2.0
    e_left = left
    e_right = left + letter_w
    t_left = e_right + gap
    t_right = right
    mid_y = (top + bottom) / 2.0
    _stroke(painter, stroke, QPointF(e_left, top), QPointF(e_left, bottom))
    _stroke(painter, stroke, QPointF(e_left, top), QPointF(e_right, top))
    _stroke(painter, stroke, QPointF(e_left, mid_y), QPointF(e_left + letter_w * 0.72, mid_y))
    _stroke(painter, stroke, QPointF(e_left, bottom), QPointF(e_right, bottom))
    _stroke(painter, stroke, QPointF(t_left, top), QPointF(t_right, top))
    t_stem = (t_left + t_right) / 2.0
    _stroke(painter, stroke, QPointF(t_stem, top), QPointF(t_stem, bottom))

    rule_w = (right - left) * 0.62
    rule_x = left + ((right - left) - rule_w) / 2.0
    rule_y = side * 0.78
    pen = QPen(_BRASS)
    pen.setWidthF(max(1.3, side * 0.04))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawLine(QPointF(rule_x, rule_y), QPointF(rule_x + rule_w, rule_y))
    painter.end()
    return pixmap


def mark_pixmap(display_size: int) -> QPixmap:
    """A pixmap that paints sharply at `display_size` logical pixels."""
    pixmap = render_mark(display_size * 2)
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def icon_file() -> Path:
    """app_icon.ico at the project root, the same file the installer uses."""
    return Path(__file__).resolve().parents[2] / "app_icon.ico"


_cached_icon: QIcon | None = None


def application_icon() -> QIcon:
    global _cached_icon
    if _cached_icon is None:
        path = icon_file()
        icon = QIcon(str(path)) if path.is_file() else QIcon()
        for size in (16, 20, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(render_mark(size))
        _cached_icon = icon
    return _cached_icon


def claim_taskbar_icon() -> None:
    """Windows otherwise files this process under python.exe and draws
    the Python logo on the taskbar. An explicit app id makes the button
    use this window's icon. Call it before any window is created."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "EhsanTrader.FBRSystem.1"
        )
    except Exception:
        return


def push_taskbar_icon(widget) -> None:
    """Hand the .ico to the native window so the taskbar button updates."""
    if sys.platform != "win32" or widget is None:
        return
    path = icon_file()
    if not path.is_file():
        return
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, ctypes.c_uint,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageW.argtypes = [
            wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = wintypes.LPARAM
        image_icon = 1
        load_from_file = 0x00000010
        hwnd = wintypes.HWND(int(widget.winId()))
        big = user32.LoadImageW(None, str(path), image_icon, 32, 32, load_from_file)
        small = user32.LoadImageW(None, str(path), image_icon, 16, 16, load_from_file)
        wm_seticon = 0x0080
        if big:
            user32.SendMessageW(hwnd, wm_seticon, 1, big)
        if small:
            user32.SendMessageW(hwnd, wm_seticon, 0, small)
    except Exception:
        return
