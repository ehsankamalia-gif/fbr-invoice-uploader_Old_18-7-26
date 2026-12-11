"""Shown after a successful sign-in, until the main window is on screen."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt_ui.brand_mark import mark_pixmap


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
        self._mark = mark_pixmap(72)
        self._center()

    def set_status(self, text: str) -> None:
        self._status = text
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

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#c4a36a"))
        painter.drawRoundedRect(48, 214, 120, 3, 1, 1)

        painter.setPen(QColor("#c5d0dc"))
        status = QFont("Segoe UI", 13)
        painter.setFont(status)
        painter.drawText(
            QRect(48, 240, self.width() - 96, 28),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._status,
        )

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
