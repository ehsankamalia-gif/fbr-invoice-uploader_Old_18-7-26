"""Shown after a successful sign-in, until the main window is on screen."""
from __future__ import annotations

import math
import sys
import threading
import time

from PyQt6.QtCore import Qt, QRect, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt_ui.brand_mark import mark_pixmap


def progress_percent(elapsed: float) -> int:
    """How full the bar should be after `elapsed` seconds.

    It climbs on its own and stops just short of full. The last step to
    100 is reserved for the moment the main window is actually ready.
    """
    covered = 92.0 * (1.0 - math.exp(-max(0.0, elapsed) / 2.4))
    return int(covered)


class SignInSplash(QWidget):
    def __init__(self, company_name: str) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(640, 360)
        self._company = (company_name or "Ehsan Trader").strip() or "Ehsan Trader"
        self._status = "Preparing your workspace"
        self._started = time.monotonic()
        self._progress = 0
        self._mark = mark_pixmap(72)
        self._overlay: _TrackOverlay | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._follow_clock)
        self._timer.start()
        self._center()

    def begin_clock(self) -> None:
        """Start the moving bar. The overlay keeps painting while the
        main window is being built, which blocks this window's timer."""
        self._started = time.monotonic()
        self._progress = 0
        self._overlay = _TrackOverlay(self._track_pixels())
        self._overlay.start(self._started)
        self._repaint_now()

    def set_status(self, text: str) -> None:
        self._status = text
        self._follow_clock()
        self._repaint_now()

    def set_progress(self, value: int) -> None:
        self._progress = max(0, min(100, int(value)))
        if self._progress >= 100 and self._overlay is not None:
            self._overlay.stop()
            self._overlay = None
            self._timer.stop()
        self._repaint_now()

    def _follow_clock(self) -> None:
        if self._progress >= 100:
            return
        self._progress = progress_percent(time.monotonic() - self._started)
        self.update()

    def _track_pixels(self) -> tuple[int, int, int, int]:
        """Screen rectangle of the bar, in physical pixels."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                rect = wintypes.RECT()
                ctypes.windll.user32.GetWindowRect(int(self.winId()), ctypes.byref(rect))
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                if width > 0 and height > 0:
                    return (
                        rect.left + int(width * 48 / 640),
                        rect.top + int(height * 258 / 360),
                        max(40, int(width * (640 - 96) / 640)),
                        max(6, int(height * 8 / 360)),
                    )
            except Exception:
                pass
        origin = self.mapToGlobal(self.rect().topLeft())
        return (origin.x() + 48, origin.y() + 258, self.width() - 96, 8)

    def _repaint_now(self) -> None:
        self.update()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#122033"))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 18, 18)
        painter.setBrush(QColor("#c4a36a"))
        painter.drawRoundedRect(0, 18, 8, self.height() - 36, 2, 2)

        painter.drawPixmap(48, 56, self._mark)

        painter.setPen(QColor("#f6f1e7"))
        title = QFont("Georgia", 26)
        title.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title)
        painter.drawText(
            QRect(140, 58, self.width() - 176, 88),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            self._company,
        )

        painter.setPen(QColor("#c4a36a"))
        label = QFont("Segoe UI", 11)
        label.setWeight(QFont.Weight.DemiBold)
        painter.setFont(label)
        painter.drawText(QRect(140, 156, self.width() - 176, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "FBR System")

        painter.setPen(QColor("#c5d0dc"))
        status = QFont("Segoe UI", 13)
        painter.setFont(status)
        painter.drawText(
            QRect(48, 214, self.width() - 96, 28),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._status,
        )

        track = QRect(48, 258, self.width() - 96, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2a3a4e"))
        painter.drawRoundedRect(track, 4, 4)
        filled = int(track.width() * (self._progress / 100.0))
        if filled > 0:
            painter.setBrush(QColor("#c4a36a"))
            painter.drawRoundedRect(QRect(track.x(), track.y(), filled, track.height()), 4, 4)

        painter.setPen(QColor("#8ea0b5"))
        foot = QFont("Segoe UI", 10)
        painter.setFont(foot)
        painter.drawText(
            QRect(48, self.height() - 56, self.width() - 96, 24),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "Please wait while the desk opens.",
        )
        painter.end()

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(geo.center())
        self.move(frame.topLeft())


class _TrackOverlay:
    """A tiny window drawn on its own thread, sitting on the splash bar.

    Building the main window blocks the splash's timer, so that bar would
    otherwise sit still. This window follows the clock on its own.
    """

    def __init__(self, pixels: tuple[int, int, int, int]) -> None:
        self._pixels = pixels
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = 0.0

    def start(self, started: float) -> None:
        if sys.platform != "win32":
            return
        self._started = started
        self._thread = threading.Thread(target=self._run, name="SignInProgress", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _run(self) -> None:
        try:
            self._drive()
        except Exception:
            return

    def _drive(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        kernel32 = ctypes.windll.kernel32
        user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
        user32.FillRect.restype = ctypes.c_int
        gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
        gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        wndproc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )
        state = [0.0]

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [
                ("hdc", wintypes.HDC),
                ("fErase", wintypes.BOOL),
                ("rcPaint", wintypes.RECT),
                ("fRestore", wintypes.BOOL),
                ("fIncUpdate", wintypes.BOOL),
                ("rgbReserved", ctypes.c_char * 32),
            ]

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("message", wintypes.UINT),
                ("wParam", wintypes.WPARAM),
                ("lParam", wintypes.LPARAM),
                ("time", wintypes.DWORD),
                ("pt", wintypes.POINT),
            ]

        track = gdi32.CreateSolidBrush(0x004E3A2A)
        brass = gdi32.CreateSolidBrush(0x006AA3C4)

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == 0x000F:  # WM_PAINT
                paint = PAINTSTRUCT()
                hdc = user32.BeginPaint(hwnd, ctypes.byref(paint))
                full = wintypes.RECT(0, 0, self._pixels[2], self._pixels[3])
                user32.FillRect(hdc, ctypes.byref(full), track)
                filled = int(self._pixels[2] * state[0])
                if filled > 0:
                    part = wintypes.RECT(0, 0, filled, self._pixels[3])
                    user32.FillRect(hdc, ctypes.byref(part), brass)
                user32.EndPaint(hwnd, ctypes.byref(paint))
                return 0
            if msg == 0x0002:  # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        callback = wndproc_type(wndproc)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", wndproc_type),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        instance = kernel32.GetModuleHandleW(None)
        klass = WNDCLASSW()
        klass.lpfnWndProc = callback
        klass.hInstance = instance
        klass.lpszClassName = "EhsanSignInTrack"
        user32.RegisterClassW(ctypes.byref(klass))
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        ex_style = 0x00000008 | 0x00000080 | 0x08000000  # TOPMOST, TOOLWINDOW, NOACTIVATE
        style = 0x80000000 | 0x10000000  # POPUP, VISIBLE
        x, y, width, height = self._pixels
        hwnd = user32.CreateWindowExW(
            ex_style, "EhsanSignInTrack", "", style, x, y, width, height,
            None, None, instance, None,
        )
        if not hwnd:
            gdi32.DeleteObject(track)
            gdi32.DeleteObject(brass)
            return

        def pump() -> bool:
            message = MSG()
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                if message.message == 0x0012:  # WM_QUIT
                    return False
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
            return True

        while not self._stop.is_set():
            state[0] = progress_percent(time.monotonic() - self._started) / 100.0
            user32.InvalidateRect(hwnd, None, False)
            if not pump():
                break
            self._stop.wait(0.04)
        if user32.IsWindow(hwnd):
            user32.DestroyWindow(hwnd)
        pump()
        gdi32.DeleteObject(track)
        gdi32.DeleteObject(brass)
