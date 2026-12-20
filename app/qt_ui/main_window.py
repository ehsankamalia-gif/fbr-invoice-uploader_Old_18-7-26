from __future__ import annotations

from typing import Dict, List, Callable, Optional, Tuple
from dataclasses import dataclass

import io
import re
import requests
import qrcode
import base64
import datetime as dt
import threading
import os
import sys
import subprocess
from PIL import Image
from tenacity import RetryError

from PyQt6.QtCore import (
    Qt, 
    QAbstractTableModel, 
    QModelIndex, 
    QItemSelectionModel,
    QStringListModel, 
    QTimer, 
    QDate, 
    pyqtSignal, 
    QObject, 
    QEvent,
    QThread,
    QPoint,
    QSize
)
from PyQt6.QtGui import QPixmap, QKeySequence, QShortcut, QCursor
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QSizePolicy,
    QTableView,
    QLineEdit,
    QComboBox,
    QScrollArea,
    QGridLayout,
    QSpinBox,
    QDoubleSpinBox,
    QMessageBox,
    QPushButton,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QHeaderView,
    QApplication,
    QFrame,
    QDateEdit,
    QButtonGroup,
    QCheckBox,
    QTextEdit,
    QPlainTextEdit,
    QFileDialog,
    QTableWidget,
    QTableWidgetItem,
    QProgressDialog,
    QSplitter,
    QMenu,
    QMenuBar,
    QStyleFactory,
)

from sqlalchemy import or_
from sqlalchemy.orm import joinedload, Session

from app.core import config
from app.core.config import settings
from app.db.session import SessionLocal, close_all_db_connections
from app.utils.string_utils import to_uppercase_preserving
from app.db.models import (
    Motorcycle,
    ProductModel,
    Price,
    Customer,
    Invoice,
    InvoiceItem,
    SpareLedgerTransaction,
    CustomerType,
    CapturedData,
    AdvanceBooking,
)
from app.api.schemas import InvoiceCreate, InvoiceItemCreate
from app.services.invoice_service import invoice_service
from app.services.price_service import price_service
from app.services.settings_service import settings_service
from app.services.api_server_manager import get_api_server_status, start_api_server, stop_api_server
from app.services.dealer_service import dealer_service
from app.services.customer_service import customer_service
from app.services.advance_booking_service import advance_booking_service
from app.services.quotation_service import quotation_service
from app.services.form_capture_service import form_capture_service
from app.services.backup_service import backup_service
from app.services.print_service_v2 import print_service_v2
from app.qt_ui.dealer_search_dialog import DealerSearchDialog
from app.qt_ui.recent_customers_dialog import RecentCustomersDialog
from app.qt_ui.web_import_dialog import WebImportDialog
from app.qt_ui.settings_modals import (
    FBRSecurityDialog, 
    BusinessPreferencesDialog, 
    DatabaseSettingsDialog, 
    BackupSettingsDialog,
    AppUpdatesDialog,
    SMSConfigDialog,
    AddressShortcodeDialog,
    UrduFontDialog,
    FontCustomizationDialog,
    CompanyManagementDialog,
    StaffManagementDialog,
    ChangePasswordDialog
)
from app.qt_ui.auto_scroll_manager import AutoScrollManager
from app.qt_ui import invoice_style
from app.qt_ui import completer_style
from app.qt_ui import combo_style
from app.qt_ui import dashboard_widgets
from app.qt_ui.blank_spinbox import BlankZeroDoubleSpinBox
from app.qt_ui import form_validation
from app.qt_ui import notice_dialog
from app.core.signals import booking_signals
from app.core.logger import logger
from app.core.version_manager import VersionManager
from app.services.auth_session import auth_session
from app.core.staff_modules import STAFF_MODULE_CODES
from app.updater.updater_manager import UpdaterManager
from app.qt_ui.whatsapp_campaign_widget import WhatsAppCampaignWidget

# Navigation chrome switch: True shows the Excel/Office-style top ribbon
# (MainWindow._build_ribbon_navigation), False shows the original left
# sidebar (MainWindow._build_sidebar_navigation). Both implementations are
# kept side-by-side in this file - to revert to the sidebar, set this back
# to False and restart the app. No other change is required.
USE_TOP_RIBBON_MENU = True


@dataclass
class CampaignRow:
    id: int
    name: str
    status: str
    sent: int
    failed: int
    total: int
    created_at: dt.datetime
    channel: str = "SMS"
    error_message: str = ""


class BackupWorker(QObject):
    """Professional worker for background backup operations."""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, output_format: str | None = None):
        super().__init__()
        self.output_format = output_format

    def run(self):
        try:
            logger.info("BackupWorker started manual backup process.")
            result = backup_service.create_backup(is_manual=True, output_format=self.output_format)
            self.finished.emit(result)
        except Exception as e:
            logger.error(f"BackupWorker encountered a critical error: {e}", exc_info=True)
            self.error.emit(str(e))


class MySQLRestoreWorker(QObject):
    """Professional worker for background MySQL restore operations."""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, backup_path: str):
        super().__init__()
        self.backup_path = backup_path

    def run(self):
        try:
            logger.info("MySQLRestoreWorker started background restore.")
            result = backup_service.restore_backup(self.backup_path)
            self.finished.emit(result)
        except Exception as e:
            logger.error(f"MySQLRestoreWorker failed: {e}", exc_info=True)
            self.error.emit(str(e))


class PanScrollArea(QScrollArea):
    """
    Custom QScrollArea with professional Auto Scroll feature (like web browsers)
    Features:
    - Middle mouse button activates auto-scroll
    - Cursor changes to auto-scroll indicator
    - Scrolling speed depends on distance from activation point
    - Vertical and horizontal scrolling
    - Second click or key press deactivates
    """
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Initialize auto scroll manager
        self.auto_scroll = AutoScrollManager(self)
        # Install on self (since it's a QAbstractScrollArea, AutoScrollManager will handle the viewport)
        self.auto_scroll.install_on_widget(self)
        
    def __del__(self):
        """Cleanup auto scroll manager when scroll area is destroyed"""
        self.auto_scroll.uninstall_from_widget()


class _CurrentPageStackedWidget(QStackedWidget):
    """A QStackedWidget that sizes itself off only the currently visible
    page, not the union of every page ever added to it.

    Qt's default QStackedWidget computes its minimumSizeHint/sizeHint as
    the max across ALL child pages, even ones that are hidden - in this
    app, Credit Ledger System alone needs a 661px-tall minimum, which
    silently became a floor under the WHOLE application's window height:
    no page could ever be shown in a shorter window, even one like
    Invoice that only needs ~320px. This is why a screen-aware initial
    window size still got silently overridden back up to 661px regardless
    of which page was actually showing. Overriding these two methods to
    defer to the current widget only is the standard fix for this
    well-known Qt limitation, and makes every page's own layout (e.g. the
    Invoice form's scrollable body + fixed button bar) the thing that
    actually determines how small that page's window can get."""

    def sizeHint(self) -> QSize:
        current = self.currentWidget()
        return current.sizeHint() if current is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        current = self.currentWidget()
        return current.minimumSizeHint() if current is not None else super().minimumSizeHint()


class ClearableDateEdit(QDateEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_date = QDate(1900, 1, 1)
        self._digit_buffer = ""
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd-MM-yyyy")
        self.setDateRange(self._empty_date, QDate(2100, 12, 31))
        self.setSpecialValueText(" ")
        self.setDate(QDate.currentDate())
        le = self.lineEdit()
        if le:
            le.setClearButtonEnabled(True)
            le.setPlaceholderText("DD-MM-YYYY")
            le.textChanged.connect(self._on_text_changed)
        self.editingFinished.connect(self._normalize_date_text)

    def clear_date(self) -> None:
        self.setDate(self._empty_date)
        le = self.lineEdit()
        if le:
            le.setText("")
        self.setStyleSheet("")

    def is_empty(self) -> bool:
        return self.date() == self._empty_date

    def focusInEvent(self, event) -> None:
        self._reset_digit_buffer()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._reset_digit_buffer()
        super().focusOutEvent(event)

    def textFromDateTime(self, dt_value) -> str:
        try:
            if dt_value and dt_value.date() == self._empty_date:
                return ""
        except Exception:
            pass
        return super().textFromDateTime(dt_value)

    def _reset_digit_buffer(self) -> None:
        self._digit_buffer = ""

    def _render_digit_buffer(self) -> str:
        d = self._digit_buffer[0:2]
        m = self._digit_buffer[2:4]
        y = self._digit_buffer[4:8]
        if len(self._digit_buffer) <= 2:
            return d
        if len(self._digit_buffer) <= 4:
            return f"{d}-{m}"
        return f"{d}-{m}-{y}"

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        txt = event.text() or ""

        if txt.isdigit():
            if not self._digit_buffer:
                le = self.lineEdit()
                if le:
                    if le.hasSelectedText() or self.is_empty():
                        self.clear_date()
            if len(self._digit_buffer) < 8:
                self._digit_buffer += txt
            le = self.lineEdit()
            if le:
                le.blockSignals(True)
                le.setText(self._render_digit_buffer())
                le.setCursorPosition(len(le.text()))
                le.blockSignals(False)

            if len(self._digit_buffer) == 8:
                d = int(self._digit_buffer[0:2])
                m = int(self._digit_buffer[2:4])
                y = int(self._digit_buffer[4:8])
                parsed = QDate(y, m, d)
                if parsed.isValid():
                    self.setDate(parsed)
                    self.setStyleSheet("")
                else:
                    self.setStyleSheet("QDateEdit { border: 2px solid #e74c3c; background-color: #fff; }")
                self._reset_digit_buffer()
            return

        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            if self._digit_buffer:
                self._digit_buffer = self._digit_buffer[:-1]
                le = self.lineEdit()
                if le:
                    le.blockSignals(True)
                    le.setText(self._render_digit_buffer())
                    le.setCursorPosition(len(le.text()))
                    le.blockSignals(False)
                if not self._digit_buffer:
                    self.setStyleSheet("")
                return
            le = self.lineEdit()
            if mods == Qt.KeyboardModifier.ControlModifier or (le and le.hasSelectedText()) or (le and not (le.text() or "").strip()):
                self.clear_date()
                return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_T:
            self.setDate(QDate.currentDate())
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_Y:
            self.setDate(QDate.currentDate().addDays(-1))
            return
        if key == Qt.Key.Key_F4:
            self.showPopup()
            return
        if mods == Qt.KeyboardModifier.AltModifier and key == Qt.Key.Key_Down:
            self.showPopup()
            return
        super().keyPressEvent(event)

    def _parse_user_date(self, raw: str) -> QDate | None:
        s = (raw or "").strip()
        if not s:
            return None

        for fmt in ("dd-MM-yyyy", "dd/MM/yyyy", "dd.MM.yyyy", "yyyy-MM-dd", "yyyy/MM/dd", "yyyy.MM.dd"):
            dt_parsed = QDate.fromString(s, fmt)
            if dt_parsed.isValid():
                return dt_parsed

        digits = "".join(ch for ch in s if ch.isdigit())
        if len(digits) == 8:
            y_first = int(digits[0:4])
            if 1900 <= y_first <= 2100:
                y = y_first
                m = int(digits[4:6])
                d = int(digits[6:8])
                dt_parsed = QDate(y, m, d)
                if dt_parsed.isValid():
                    return dt_parsed
            d = int(digits[0:2])
            m = int(digits[2:4])
            y = int(digits[4:8])
            dt_parsed = QDate(y, m, d)
            if dt_parsed.isValid():
                return dt_parsed

        parts = re.split(r"[^0-9]", s)
        parts = [p for p in parts if p]
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            a = int(parts[0])
            b = int(parts[1])
            c = int(parts[2])

            if len(parts[0]) == 4:
                y, m, d = a, b, c
                dt_parsed = QDate(y, m, d)
                if dt_parsed.isValid():
                    return dt_parsed

            d, m, y = a, b, c
            if a <= 12 and b <= 12:
                d, m = a, b
            elif a <= 12 and b > 12:
                m, d = a, b
            else:
                d, m = a, b

            if y < 100:
                y = 2000 + y
            dt_parsed = QDate(y, m, d)
            if dt_parsed.isValid():
                return dt_parsed

        return None

    def _on_text_changed(self, text: str) -> None:
        raw = (text or "").strip()
        if not raw:
            self.setStyleSheet("")
            return

        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits and len(digits) < 8:
            self.setStyleSheet("")
            return

        parsed = self._parse_user_date(raw)
        if parsed and parsed.isValid():
            self.setStyleSheet("")
            return
        self.setStyleSheet("QDateEdit { border: 2px solid #e74c3c; background-color: #fff; }")

    def _normalize_date_text(self) -> None:
        le = self.lineEdit()
        if not le:
            return
        raw = (le.text() or "").strip()
        if not raw:
            self.clear_date()
            return

        parsed = self._parse_user_date(raw)
        if parsed and parsed.isValid():
            self.setDate(parsed)
            self.setStyleSheet("")
        else:
            self.clear_date()


class InvoiceSubmissionWorker(QThread):
    """Background worker for invoice creation and sync to prevent UI freezing."""
    finished = pyqtSignal(int) # Returns invoice ID
    error = pyqtSignal(str)
    
    def __init__(self, invoice_in: InvoiceCreate):
        super().__init__()
        self.invoice_in = invoice_in
        
    def run(self):
        db = SessionLocal()
        try:
            logger.info(f"Background SubmissionWorker started for invoice {self.invoice_in.invoice_number}")
            created = invoice_service.create_invoice(db, self.invoice_in)
            self.finished.emit(created.id)
        except Exception as e:
            logger.error(f"Background SubmissionWorker failed: {e}", exc_info=True)
            self.error.emit(str(e))
        finally:
            db.close()


class PartyConversionWorker(QThread):
    """Runs a Dealer <-> Customer conversion off the UI thread."""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, cnic: str, changed_by: str, to_dealer: bool = False, business_name: str | None = None):
        super().__init__()
        self.cnic = cnic
        self.changed_by = changed_by
        self.to_dealer = to_dealer
        self.business_name = business_name

    def run(self):
        from app.services import party_conversion_service as pcs
        db = SessionLocal()
        try:
            party = db.query(Customer).filter(Customer.cnic == self.cnic).first()
            if party is None:
                raise pcs.PartyConversionError("Dealer record not found.")
            party_id = party.id
        except Exception as e:
            db.close()
            self.error.emit(str(e))
            return
        db.close()
        try:
            if self.to_dealer:
                result = pcs.convert_customer_to_dealer(
                    party_id, self.changed_by, business_name=self.business_name
                )
            else:
                result = pcs.convert_dealer_to_customer(party_id, self.changed_by)
            self.finished.emit(result)
        except pcs.PartyConversionError as e:
            self.error.emit(str(e))
        except Exception as e:
            logger.error(f"Dealer conversion failed: {e}", exc_info=True)
            self.error.emit(f"The conversion could not be completed and nothing was changed.\n\n{e}")

@dataclass
class CapturedDataRow:
    id: int
    chassis_number: str
    engine_number: str
    model: str
    color: str
    name: str
    cnic: str
    created_at: dt.datetime

class CapturedDataTableModel(QAbstractTableModel):
    def __init__(self, rows: List[CapturedDataRow] | None = None) -> None:
        super().__init__()
        self._rows = rows or []
        self._headers = ["CHASSIS", "ENGINE", "MODEL", "COLOR", "CUSTOMER", "CNIC", "CAPTURED AT"]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self._headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> any:
        if not index.isValid():
            return None
            
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        if role != Qt.ItemDataRole.DisplayRole:
            return None
        
        row = self._rows[index.row()]
        col = index.column()
        
        if col == 0: return str(row.chassis_number or "")
        if col == 1: return str(row.engine_number or "")
        if col == 2: return str(row.model or "")
        if col == 3: return str(row.color or "")
        if col == 4: return str(row.name or "")
        if col == 5: return str(row.cnic or "")
        if col == 6: return row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else ""
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self._headers[section]
        return None

    def update_rows(self, rows: List[CapturedData]) -> None:
        self.beginResetModel()
        self._rows = [
            CapturedDataRow(
                id=r.id,
                chassis_number=r.chassis_number,
                engine_number=r.engine_number,
                model=r.model,
                color=r.color,
                name=r.name,
                cnic=r.cnic,
                created_at=r.created_at
            ) for r in rows
        ]
        self.endResetModel()

class _ClickableFilter(QObject):
    """Event filter to make any widget clickable by emitting a callback on left-click release."""
    def __init__(self, parent: QWidget, callback: Callable, target):
        super().__init__(parent)
        self._callback = callback
        self._target = target
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonRelease:
            if event.button() == Qt.MouseButton.LeftButton:
                self._callback(self._target)
                return True
        return super().eventFilter(obj, event)

class BookingCard(QFrame):
    """Dynamic card displaying real-time booking quantity for a specific model."""
    def __init__(self, model_name: str, count: int = 0, color: str = "#3498db", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model_name = model_name
        self.count = max(0, int(count)) # Prevent negative quantities
        self.color = color
        
        self.setObjectName("bookingCard")
        self.setMinimumHeight(110)
        self.setMinimumWidth(180)
        self.setStyleSheet(f"""
            QFrame#bookingCard {{
                border-top: 4px solid {color};
                background-color: white;
                border-radius: 8px;
            }}
            QLabel#modelTitle {{
                color: #7f8c8d;
                font-size: 11px;
                font-weight: bold;
                letter-spacing: 0.5px;
            }}
            QLabel#countValue {{
                color: {color};
                font-size: 28px;
                font-weight: bold;
            }}
            QLabel#countLabel {{
                color: #95a5a6;
                font-size: 12px;
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(2)

        self.title_lbl = QLabel(model_name.upper())
        self.title_lbl.setObjectName("modelTitle")
        self.title_lbl.setWordWrap(True)
        
        self.val_lbl = QLabel(str(self.count))
        self.val_lbl.setObjectName("countValue")
        
        self.footer_lbl = QLabel("UNITS BOOKED")
        self.footer_lbl.setObjectName("countLabel")
        
        layout.addWidget(self.title_lbl)
        layout.addWidget(self.val_lbl)
        layout.addWidget(self.footer_lbl)
        layout.addStretch(1)
        
        # Connect to booking signals for real-time updates
        booking_signals.booking_updated.connect(self._on_booking_updated)

    def update_quantity(self, count: int) -> None:
        """Manually update the displayed quantity."""
        self.count = max(0, int(count))
        self.val_lbl.setText(str(self.count))
        
        # Highlight update with a quick flash effect (optional, but good for UX)
        self.val_lbl.setStyleSheet(f"color: {self.color}; font-size: 32px; font-weight: bold;")
        QTimer.singleShot(500, lambda: self.val_lbl.setStyleSheet(f"color: {self.color}; font-size: 28px; font-weight: bold;"))

    def _on_booking_updated(self, model_name: str, count: int) -> None:
        """Handle real-time update if this card belongs to the updated model."""
        if model_name.upper() == self.model_name.upper():
            self.update_quantity(count)

# Sidebar design tokens - the single place to retheme the Side Menu as a
# whole. Shared by NavigationButton, GroupHeaderButton, and the sidebar
# chrome built in MainWindow._init_ui/apply_sidebar_font_settings. Kept as
# module-level constants (not instance state) since NavigationButton and
# GroupHeaderButton are standalone classes, not MainWindow methods.
_SB_BG_TOP = "#1b2531"
_SB_BG_BOTTOM = "#223047"
_SB_HEADER_BG = "#141b24"
_SB_BORDER = "rgba(255, 255, 255, 0.07)"
_SB_TEXT_MUTED = "#8a96a8"
_SB_TEXT = "#c3cbd6"
_SB_TEXT_BRIGHT = "#ffffff"
_SB_HOVER_BG = "rgba(255, 255, 255, 0.07)"
_SB_ACTIVE_BG = "rgba(52, 152, 219, 0.20)"
_SB_ACCENT = "#3498db"
_SB_ACCENT_HOVER = "#2980b9"
_SB_DANGER = "#e8747c"
_SB_DANGER_HOVER_BG = "#e74c3c"
# Menu chrome, matched to the login nameplate: navy titles, a brass mark
# for the section you are in, and a paper dropdown so the page names read
# like a ledger rather than white type on a dark panel.
_MENU_INK = "#1a2433"
_MENU_PAPER = "#fbf8f2"
_MENU_HOVER = "#f3ead6"
_MENU_RULE = "#d9d0bf"
_MENU_BRASS = "#c4a36a"
_MENU_TITLE = "#f4efe6"
_MENU_TITLE_ACTIVE = "#f8edd4"
_MENU_ACTIVE_BG = "#243044"


class NavigationButton(QPushButton):
    def __init__(
        self,
        icon_text: str,
        title: str,
        page_key: str,
        parent: QWidget | None = None,
        expanded_font_size: int = 15,
        collapsed_font_size: int = 18,
    ) -> None:
        super().__init__(parent)
        self.icon_text = icon_text
        self.title = title
        self.page_key = page_key
        self.expanded_font_size = int(expanded_font_size)
        self.collapsed_font_size = int(collapsed_font_size)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setText(f"{icon_text}  {title}")

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed:
            self.setText(self.icon_text)
            self.setToolTip(self.title)
            self.setStyleSheet(f"""
                NavigationButton {{
                    background-color: transparent;
                    color: {_SB_TEXT};
                    border: none;
                    text-align: center;
                    padding: 11px 0px;
                    margin: 1px 6px;
                    font-size: {self.collapsed_font_size}px;
                    border-radius: 9px;
                }}
                NavigationButton:hover {{
                    background-color: {_SB_HOVER_BG};
                    color: {_SB_TEXT_BRIGHT};
                }}
                NavigationButton:checked {{
                    background-color: {_SB_ACTIVE_BG};
                    color: {_SB_TEXT_BRIGHT};
                    font-weight: 600;
                }}
            """)
        else:
            self.setText(f"{self.icon_text}   {self.title}")
            self.setToolTip("")
            self.setStyleSheet(f"""
                NavigationButton {{
                    background-color: transparent;
                    color: {_SB_TEXT};
                    border: none;
                    border-left: 3px solid transparent;
                    text-align: left;
                    padding: 11px 16px;
                    margin: 1px 10px 1px 0px;
                    font-size: {self.expanded_font_size}px;
                    border-top-right-radius: 10px;
                    border-bottom-right-radius: 10px;
                }}
                NavigationButton:hover {{
                    background-color: {_SB_HOVER_BG};
                    color: {_SB_TEXT_BRIGHT};
                }}
                NavigationButton:checked {{
                    background-color: {_SB_ACTIVE_BG};
                    color: {_SB_TEXT_BRIGHT};
                    border-left: 3px solid {_SB_ACCENT};
                    font-weight: 600;
                }}
            """)

    def set_font_sizes(self, expanded_font_size: int, collapsed_font_size: int) -> None:
        self.expanded_font_size = int(expanded_font_size)
        self.collapsed_font_size = int(collapsed_font_size)


class GroupHeaderButton(QPushButton):
    def __init__(self, arrow: str, group_name: str, parent: QWidget | None = None, font_size: int = 12) -> None:
        super().__init__(parent)
        self.arrow = arrow
        self.group_name = group_name
        self.font_size = int(font_size)
        self.setCheckable(True)
        self.setChecked(True) # Expanded by default
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText(f"{arrow}  {group_name}")
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {_SB_TEXT_MUTED};
                border: none;
                text-align: left;
                padding: 18px 20px 8px 20px;
                font-size: {self.font_size}px;
                font-weight: 700;
                letter-spacing: 1.2px;
            }}
            QPushButton:hover {{
                color: {_SB_TEXT_BRIGHT};
            }}
        """)

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed:
            self.setText("") # Hide group headers in collapsed mode
            self.setMaximumHeight(0)
        else:
            self.setText(f"{self.arrow}  {self.group_name}")
            self.setMaximumHeight(16777215)

    def set_font_size(self, font_size: int) -> None:
        self.font_size = int(font_size)
        self._apply_style()


class AutocompleteLineEdit(QLineEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.is_navigating = False
        self.on_completion_accept: Callable[[str], None] | None = None
    
    def setCompleter(self, completer: QCompleter | None) -> None:
        if self.completer() is not None:
            self.completer().activated.disconnect()
        super().setCompleter(completer)
        if completer is not None:
            completer.activated.connect(self._on_completer_activated)
    
    def _on_completer_activated(self, text: str) -> None:
        if self.on_completion_accept is not None:
            self.on_completion_accept(text)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            completer = self.completer()
            popup = completer.popup() if completer is not None else None
            if completer is not None and popup is not None and popup.isVisible():
                self.is_navigating = True
                QApplication.sendEvent(popup, event)
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            completer = self.completer()
            if completer is not None:
                popup = completer.popup()
                if popup is not None and popup.isVisible():
                    index = popup.currentIndex()
                    if index.isValid():
                        value = index.data(Qt.ItemDataRole.DisplayRole)
                        if isinstance(value, str) and self.on_completion_accept is not None:
                            self.on_completion_accept(value)
                    popup.hide()
                    # Explicitly emit returnPressed after completion
                    self.returnPressed.emit()
                    event.accept()
                    return
            
            # Allow the Enter key to trigger returnPressed for navigation
            super().keyPressEvent(event)
            return

        # Handle all other keys normally to allow typing
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.is_navigating = False
        super().keyReleaseEvent(event)


class AddressShortcodeLineEdit(QLineEdit):
    """
    A PyQt6 QLineEdit for address fields that supports auto-expansion of shortcodes.
    Example: Typing 'KT' and pressing Space expands to 'Tehsil Kamalia District Toba Tek Singh'.
    """
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

    def keyReleaseEvent(self, event) -> None:
        # Trigger expansion on space, comma, or return
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Comma):
            self._check_expansion(event.key())
        
        # Also force uppercase if it's not already (common pattern in this app)
        val = self.text()
        if val != val.upper():
            pos = self.cursorPosition()
            self.setText(val.upper())
            self.setCursorPosition(pos)
        
        super().keyReleaseEvent(event)

    def _check_expansion(self, key):
        content = self.text()
        if not content:
            return
            
        # Get latest shortcodes
        try:
            shortcodes = settings_service.get_address_shortcodes()
        except Exception as e:
            logger.error(f"Failed to fetch shortcodes: {e}")
            return
            
        if not shortcodes:
            return
            
        # text_to_check is the content before the last key press was processed
        # For Return, it's the whole text. For Space/Comma, it's the text minus the last char.
        text_to_check = content.strip()
        if not text_to_check:
            return
            
        words = text_to_check.split()
        if not words:
            return
            
        # Strip trailing comma if present on the last word for matching
        last_word_raw = words[-1].upper()
        last_word = last_word_raw.rstrip(',')
        
        if last_word in shortcodes:
            expansion = shortcodes[last_word].upper()
            
            # Reconstruct the text
            prefix = " ".join(words[:-1])
            
            if prefix:
                new_content = prefix + " " + expansion
            else:
                new_content = expansion
                
            # Add back comma if it was stripped from last_word_raw
            if last_word_raw.endswith(','):
                new_content += ","
                
            # Add back the delimiter if it wasn't Return
            if key == Qt.Key.Key_Space:
                new_content += " "
            elif key == Qt.Key.Key_Comma:
                if not new_content.endswith(','):
                    new_content += ","
                new_content += " "
                
            self.setText(new_content)
            self.setCursorPosition(len(new_content))
            logger.info(f"Expanded shortcode '{last_word}' to '{expansion}'")


class MainWindow(QMainWindow):
    sms_result_signal = pyqtSignal(bool, str)
    conn_test_result_signal = pyqtSignal(bool, str) # Added for connection tests
    campaign_progress_signal = pyqtSignal(int, int, int, int) # camp_id, sent, failed, total
    campaign_complete_signal = pyqtSignal(int, bool, str) # camp_id, success, message

    def __init__(self, parent: QWidget | None = None, db_status: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Ehsan Trader FBR System")
        from app.qt_ui.brand_mark import application_icon
        self.setWindowIcon(application_icon())
        # A fixed 1100x700 open size doesn't fit every screen - on a
        # display whose usable height (after the taskbar) is shorter than
        # that, the window opens anchored at the top with its bottom edge
        # (e.g. the Invoice form's button bar) rendered below the visible
        # screen, invisible until the window is manually resized or
        # maximized. Clamp to the actual available screen geometry and
        # center the window within it, so the whole window - title bar to
        # bottom edge - is always on-screen from first launch.
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            # A ceiling, not a floor: never request more than the screen
            # actually has room for. If this ends up smaller than the
            # Invoice page's own minimum layout size, Qt's layout engine
            # bumps the window back up to that true minimum on its own
            # (already verified) - so this never fights with that.
            target_width = min(1100, avail.width() - 40)
            target_height = min(700, avail.height() - 40)
            self.resize(target_width, target_height)
            frame = self.frameGeometry()
            frame.moveCenter(avail.center())
            self.move(frame.topLeft())
        else:
            self.resize(1100, 700)
        self.db_status = db_status # Store DB status to show warning if missing

        self._pages: Dict[str, QWidget] = {}
        self._nav_buttons: Dict[str, NavigationButton] = {}
        self._dealer_completer_map: Dict[str, int] = {}
        self._is_dealer_selected: bool = False
        # Last values looked up from the invoice form, so a completed CNIC/NTN is
        # queried once instead of on every subsequent keystroke.
        self._last_cnic_toast: str | None = None
        self._last_cnic_autofill: str | None = None
        self._last_ntn_lookup: str | None = None
        self._upload_status_style: str | None = None
        self._is_sidebar_collapsed: bool = False # Track sidebar state
        self._ab_last_width = 0  # Track last width for advance booking page responsive layouts
        self._api_server_launch_in_progress = False
        self._api_server_stop_in_progress = False
        self.api_server_status_badge = None
        self.api_server_status_label = None
        self.api_server_detail_label = None
        self.api_server_launch_button = None
        self.api_server_stop_button = None

        # SMS Signal connection
        self.sms_result_signal.connect(self._handle_sms_result)
        self.conn_test_result_signal.connect(self._handle_conn_test_result)
        self.campaign_progress_signal.connect(self._handle_campaign_progress)
        self.campaign_complete_signal.connect(self._handle_campaign_complete)

        # Auto-refresh timer for Captured Data
        self._captured_data_timer = QTimer(self)
        self._captured_data_timer.setInterval(3000) # Faster refresh: 3 seconds
        self._captured_data_timer.timeout.connect(self._reload_captured_data)

        # Auto-refresh timer for SMS Campaigns
        self._sms_campaigns_timer = QTimer(self)
        self._sms_campaigns_timer.setInterval(5000) # Every 5 seconds
        self._sms_campaigns_timer.timeout.connect(self._auto_refresh_campaigns)

        # API server status timer
        self._api_server_status_timer = QTimer(self)
        self._api_server_status_timer.setInterval(3000)
        self._api_server_status_timer.timeout.connect(self._refresh_api_server_status)

        # Register Data Capture Callback
        form_capture_service.on_data_captured = self._on_browser_data_captured

        # Initialize Professional Updater
        self._init_updater()

        self._init_ui()

        self._settings_subscription_token = settings_service.subscribe(self._on_settings_event)
        self._active_fbr_settings_snapshot = settings_service.get_active_settings()
        self._last_settings_revision = settings_service.get_revision()
        self._refresh_api_server_status()
        # The timer is started only while the Settings page is open. Its status probe
        # is a blocking socket connect (0.75s when the port is closed) on the GUI
        # thread, which stalled typing everywhere else in the app.

        self._update_app_branding(self._get_active_branding_name())
        try:
            from app.services.sync_service import sync_service
            self._sync_service = sync_service
            self._sync_service.start()
        except Exception as e:
            logger.error(f"Failed to start background sync service: {e}", exc_info=True)

    def _on_settings_event(self, event: dict) -> None:
        QTimer.singleShot(0, lambda e=event: self._apply_settings_event(e))

    def _apply_settings_event(self, event: dict) -> None:
        try:
            event_type = event.get("type")
            if event_type not in ("fbr_settings_saved", "fbr_active_environment_changed"):
                return

            revision = int(event.get("revision") or 0)
            last_rev = int(getattr(self, "_last_settings_revision", 0) or 0)
            if revision and revision <= last_rev:
                logger.info(f"Ignoring stale settings event: type={event_type} revision={revision} last={last_rev}")
                return
            if revision:
                self._last_settings_revision = revision

            new_active_settings = settings_service.get_active_settings()
            old_active_settings = getattr(self, "_active_fbr_settings_snapshot", {}) or {}
            changed_keys = [
                k for k in new_active_settings.keys()
                if old_active_settings.get(k) != new_active_settings.get(k)
            ]
            self._active_fbr_settings_snapshot = dict(new_active_settings)

            self._sync_invoice_page_with_fbr_settings(old_active_settings, new_active_settings, changed_keys)
            logger.info(f"FBR settings event applied: type={event_type} revision={revision} changed={changed_keys}")
        except Exception as e:
            logger.error(f"Failed to apply settings event: {e}", exc_info=True)

    def resizeEvent(self, event) -> None:
        """Handle window resize for responsive layouts."""
        super().resizeEvent(event)
        
        # Update advance booking page layouts if width changed significantly
        current_width = event.size().width()
        if abs(current_width - self._ab_last_width) > 100:  # Only update if change > 100px
            self._ab_last_width = current_width
            # Update advance booking page layouts if we have them
            self._update_stats_layout()
            self._update_model_cards_layout()
            self._update_form_layout()

        # Top ribbon only: collapse the menu bar into a single hamburger
        # button below ~900px so every page and utility action stays
        # reachable at any window width. hasattr-guarded so this is a
        # no-op in sidebar mode (where these attributes don't exist).
        if hasattr(self, "ribbon_tab_row"):
            is_narrow = current_width < 900
            self.ribbon_tab_row.setVisible(not is_narrow)
            self.ribbon_hamburger_btn.setVisible(is_narrow)
            if hasattr(self, "ribbon_active_label"):
                current = self.stack.currentWidget()
                current_key = next((k for k, w in self._pages.items() if w is current), None)
                if current_key is not None:
                    self._update_ribbon_active_indicator(current_key)

    def _sync_invoice_page_with_fbr_settings(self, before: dict, after: dict, changed_keys: list[str]) -> None:
        try:
            if hasattr(self, "invoice_env_value_label") and hasattr(self, "invoice_env_badge"):
                active_env = settings_service.get_active_environment()
                self.invoice_env_value_label.setText(active_env.upper())
                color = "#d9700f" if active_env.upper() == "SANDBOX" else "#17934d"
                self.invoice_env_badge.setStyleSheet(invoice_style.env_badge_qss(color))

            if hasattr(self, "invoice_number_input"):
                from app.services.settings_service import should_regenerate_invoice_number
                current_inv = self.invoice_number_input.text()
                if should_regenerate_invoice_number(current_inv, before.get("usin") or "", changed_keys):
                    self._generate_invoice_number()

            if "tax_rate" in changed_keys and getattr(self, "_invoice_current_price", None) is None:
                if hasattr(self, "_recalculate_invoice_totals"):
                    self._recalculate_invoice_totals()

            if hasattr(self, "_refresh_invoice_pct_label") and ("pct_code" in changed_keys or not changed_keys):
                self._refresh_invoice_pct_label()
        except Exception as e:
            logger.error(f"Invoice page sync failed: {e}", exc_info=True)

    def _on_manual_update_check(self):
        """Triggered manually by user from Settings page or Sidebar Footer."""
        if hasattr(self, 'manual_update_btn'):
            self.manual_update_btn.setEnabled(False)
            self.manual_update_btn.setText("⌛ Checking...")
        if hasattr(self, 'footer_update_btn'):
            self.footer_update_btn.setEnabled(False)
            self.footer_update_btn.setText("⌛ Checking...")
            
        self.updater_manager.check_for_updates_async()

    def _handle_no_update(self):
        """Restores UI state and shows an 'Up to Date' toast."""
        if hasattr(self, 'manual_update_btn'):
            self.manual_update_btn.setEnabled(True)
            self.manual_update_btn.setText("🔄 Check for Updates Now")
        if hasattr(self, 'footer_update_btn'):
            self.footer_update_btn.setEnabled(True)
            # Icon-only in ribbon mode or a collapsed sidebar - see
            # apply_sidebar_font_settings for the same compact/expanded rule.
            if self._is_sidebar_collapsed or hasattr(self, "ribbon_tab_row"):
                self.footer_update_btn.setText("↻")
            else:
                self.footer_update_btn.setText("🔄  Check for Updates")
        
        # Show a professional toast for 'Up to Date' status
        from app.updater.toast_notification import ToastNotification
        toast = ToastNotification(
            title="System Up to Date",
            message="You are already using the latest version of the FBR Invoice Uploader.",
            show_action=False, # No details button needed for "Up to Date"
            bg_color="#27ae60", # Professional green for success
            duration_ms=5000,
            parent=self
        )
        toast.show_notification()

    def _handle_update_error(self, error_msg: str):
        """Restores UI state and shows error when update check fails."""
        if hasattr(self, 'manual_update_btn'):
            self.manual_update_btn.setEnabled(True)
            self.manual_update_btn.setText("🔄 Check for Updates Now")
        if hasattr(self, 'footer_update_btn'):
            self.footer_update_btn.setEnabled(True)
            if self._is_sidebar_collapsed or hasattr(self, "ribbon_tab_row"):
                self.footer_update_btn.setText("↻")
            else:
                self.footer_update_btn.setText("🔄  Check for Updates")

        # Show a professional toast for 'Error' status
        from app.updater.toast_notification import ToastNotification
        toast = ToastNotification(
            title="Update Check Failed",
            message=f"Unable to reach the update server. Please check your internet connection.",
            show_action=False,
            bg_color="#c0392b", # Professional red for errors
            duration_ms=6000,
            parent=self
        )
        toast.show_notification()
        logger.error(f"Update check failed: {error_msg}")

    def _init_updater(self):
        """Initializes the professional update system."""
        current_v = VersionManager.get_current_version()
        
        # Safely handle different version formats
        if "major" in current_v:
            version_str = f"{current_v['major']}.{current_v['minor']}.{current_v['patch']}"
        elif "latest_version" in current_v:
            version_str = current_v["latest_version"]
        else:
            version_str = "1.0.0"
        
        # Get the GitHub repo (and optional token, for a private repo) from settings
        github_repo = config.settings.APP_UPDATE_GITHUB_REPO
        github_token = config.settings.APP_UPDATE_GITHUB_TOKEN

        if not github_repo:
            logger.info("Update check skipped: No APP_UPDATE_GITHUB_REPO configured.")
            return

        self.updater_manager = UpdaterManager(
            current_version=version_str,
            repo=github_repo,
            github_token=github_token or None,
            parent=self
        )
        
        # Connect additional signals for UI feedback
        self.updater_manager.no_update_signal.connect(self._handle_no_update)
        self.updater_manager.update_error_signal.connect(self._handle_update_error)
        
        # Check for updates immediately on startup (async)
        self.updater_manager.check_for_updates_async()
        
        # Also setup a periodic check every 4 hours
        self._update_check_timer = QTimer(self)
        self._update_check_timer.setInterval(4 * 60 * 60 * 1000)
        self._update_check_timer.timeout.connect(self.updater_manager.check_for_updates_async)
        self._update_check_timer.start()

        # Start backup scheduler if enabled
        backup_service.start_scheduler()
        
        # Professional Auto-Backup on Startup (if it hasn't been done in the last 24h)
        self._perform_startup_backup()

    def _perform_startup_backup(self):
        """Background backup on startup to ensure data safety."""
        def run_backup():
            try:
                # Check if we should backup (last backup date)
                backups = backup_service.list_backups()
                should_backup = True
                if backups:
                    last_backup_date = dt.datetime.strptime(backups[0]["date"], "%Y-%m-%d %H:%M:%S")
                    if (dt.datetime.now() - last_backup_date).total_seconds() < 12 * 3600: # 12 hours
                        should_backup = False
                
                if should_backup:
                    logger.info("Performing professional startup backup...")
                    backup_service.create_backup(is_manual=False)
            except Exception as e:
                logger.error(f"Startup backup failed: {e}")

        threading.Thread(target=run_backup, daemon=True).start()

    def _init_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        self._ui_cfg = settings_service.get_app_config() or {}

        # Global Stylesheet for professional look
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f8f9fa;
            }
            #navWidget {
                /* Matches the _SB_BG_TOP/_SB_BG_BOTTOM tokens above
                   NavigationButton - kept as a literal here since this is
                   the one sidebar rule living in the app-wide stylesheet
                   string, not an f-string. */
                background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b2531, stop:1 #223047);
                border-right: 1px solid rgba(0, 0, 0, 0.12);
                min-width: 200px;
            }
            #pageHeader {
                font-size: 24px;
                font-weight: bold;
                color: #2c3e50;
                margin-bottom: 10px;
            }
            QLabel {
                font-size: 13px;
                color: #495057;
            }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                padding: 8px;
                border: 1px solid #ced4da;
                border-radius: 4px;
                background-color: white;
                selection-background-color: #3498db;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #3498db;
            }
            QPushButton {
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            #primaryButton {
                background-color: #3498db;
                color: white;
                border: none;
            }
            #primaryButton:hover {
                background-color: #2980b9;
            }
            #primaryButton:disabled {
                background-color: #bdc3c7;
            }
            #resetButton {
                background-color: #f8f9fa;
                color: #6c757d;
                border: 1px solid #dee2e6;
            }
            #resetButton:hover {
                background-color: #e2e6ea;
            }
            QFrame#formGroup {
                background-color: white;
                border: 1px solid #e9ecef;
                border-radius: 8px;
            }
            QLabel#groupTitle {
                font-weight: bold;
                color: #34495e;
                font-size: 14px;
                text-transform: uppercase;
                letter-spacing: 1px;
                margin-bottom: 5px;
            }
            QScrollArea {
                border: none;
                background-color: transparent;
            }
            QScrollBar:vertical {
                border: none;
                background: #f1f1f1;
                width: 10px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #ccc;
                min-height: 20px;
                border-radius: 5px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        # self.stack and the 18 _add_page(...)/nav_icons/menu_groups below
        # are shared, unbranched state - built exactly once regardless of
        # which navigation chrome (ribbon or sidebar) is active, so the
        # two chrome implementations can never drift out of sync on which
        # pages exist.
        self.stack = _CurrentPageStackedWidget(central)

        self._add_page("dashboard", self._create_dashboard_page(), "Dashboard")
        self._add_page("reports", self._create_reports_page(), "Reports")
        self._add_page("invoice", self._create_invoice_page(), "Invoice")
        self._add_page("print_document", self._create_print_document_page(), "Print Document")
        self._add_page("inventory", self._create_inventory_page(), "Inventory")
        self._add_page("captured_data", self._create_captured_data_page(), "Captured Data")
        self._add_page("prices", self._create_prices_page(), "Prices")
        self._add_page("customers", self._create_customers_page(), "Customers")
        self._add_page("dealers", self._create_dealers_page(), "Dealers")
        self._add_page("advance_booking", self._create_advance_booking_page(), "Advance Booking")
        self._add_page("quotation", self._create_quotation_page(), "Quotation")
        self._add_page("credit_ledger", self._create_credit_ledger_page(), "Credit Ledger System")
        self._add_page("spare_ledger", self._create_spare_ledger_page(), "Spare Ledger")
        self._add_page("sms", self._create_sms_page(), "SMS Module")
        self._add_page("whatsapp", self._create_whatsapp_page(), "Whatsapp Module")
        self._add_page("settings", self._create_settings_page(), "Settings")
        self._add_page("welcome", self._create_welcome_page(), "Welcome")
        self._add_page("portal_accounts", self._create_portal_accounts_page(), "Portal Accounts")
        self._add_page("spare_parts", self._create_spare_parts_page(), "Spare Parts")

        self.nav_icons = {
            "dashboard": "📊",
            "reports": "📈",
            "invoice": "📝",
            "inventory": "📦",
            "prices": "💰",
            "customers": "👥",
            "dealers": "🏢",
            "advance_booking": "📅",
            "quotation": "📋",
            "credit_ledger": "🧾",
            "spare_ledger": "📒",
            "sms": "💬",
            "whatsapp": "📱",
            "settings": "⚙️",
            "welcome": "👋",
            "captured_data": "📁",
            "print_document": "🖨️",
            "portal_accounts": "🔑",
            "spare_parts": "🔧",
        }

        self.menu_groups = {
            "GENERAL": ["dashboard", "welcome"],
            "SALES": ["invoice", "reports", "advance_booking", "quotation", "print_document"],
            "INVENTORY": ["inventory", "prices", "spare_ledger", "captured_data"],
            "DIRECTORY": ["customers", "dealers"],
            "PORTAL": ["portal_accounts", "credit_ledger"],
            "SYSTEM": ["sms", "whatsapp", "settings"],
            # Independent module (spare_parts/) - its own top-level group so
            # it's never implied to be related to motorcycle INVENTORY/SALES.
            "SPARE PARTS": ["spare_parts"],
        }

        # Navigation chrome: both branches populate the same shared state
        # (self._nav_buttons, self._group_headers, self._group_buttons)
        # using the same page/group data above, so _select_page and
        # apply_sidebar_font_settings work identically either way. See
        # USE_TOP_RIBBON_MENU (top of file) to switch/revert.
        if USE_TOP_RIBBON_MENU:
            self._build_ribbon_navigation(central)
        else:
            self._build_sidebar_navigation(central)

        self.apply_sidebar_font_settings(self._ui_cfg)

        self._select_page("welcome")
        self._update_fbr_submitted_counter() # Initial load of counter state
        self._update_today_submitted_counter()
        self._update_month_submitted_counter()
        self._update_pending_counter()

        # The ribbon's active-menu underline needs the menu bar's real
        # laid-out geometry, which isn't final yet this early (before the
        # window is first shown) - the _select_page call above already
        # positioned it best-effort, this corrects it once layout settles.
        if hasattr(self, "ribbon_active_label"):
            QTimer.singleShot(0, lambda: self._update_ribbon_active_indicator("welcome"))

        # Connect global focus signal to automatic scrolling logic
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

        # Ensure the dashboard and welcome stats refresh their data once the application is fully ready
        QTimer.singleShot(100, self._refresh_dashboard)
        QTimer.singleShot(100, self._refresh_welcome_stats)
        
        # --- Handle Missing Database Notification ---
        if self.db_status == "DATABASE_MISSING":
            QTimer.singleShot(500, self._show_db_missing_warning)

    def _visible_pages_in_group(self, group_name: str) -> List[Tuple[str, str, str]]:
        """(key, icon, title) for every page in this menu_groups group
        that the current session is allowed to see - the same
        STAFF_MODULE_CODES/has_permission filter the sidebar has always
        applied, factored out so the ribbon's tabs, action rows, and
        narrow-window hamburger menu all agree with it (and each other)."""
        result: List[Tuple[str, str, str]] = []
        for key in self.menu_groups.get(group_name, []):
            if auth_session.is_logged_in() and key in STAFF_MODULE_CODES and not auth_session.has_permission(key):
                continue
            widget = self._pages.get(key)
            if widget is None:
                continue
            result.append((key, self.nav_icons.get(key, "🔹"), widget.windowTitle()))
        return result

    def _build_sidebar_navigation(self, central: QWidget) -> None:
        """Original left-sidebar navigation chrome - unchanged behavior
        and styling from before the top-ribbon redesign. Active when
        USE_TOP_RIBBON_MENU is False (flip that flag, top of file, and
        restart to revert from the ribbon back to this)."""
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.nav_widget = QWidget(central)
        self.nav_widget.setObjectName("navWidget")
        self.nav_widget.setFixedWidth(200) # Set initial fixed width
        nav_layout = QVBoxLayout(self.nav_widget)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)

        # Nav Header
        nav_header_container = QWidget()
        nav_header_container.setStyleSheet(f"background-color: {_SB_HEADER_BG}; border-bottom: 1px solid {_SB_BORDER};")
        self.nav_header_layout = QHBoxLayout(nav_header_container)
        self.nav_header_layout.setContentsMargins(16, 16, 16, 16)
        self.nav_header_layout.setSpacing(10)

        # Toggle Button (Hamburger Menu)
        self.sidebar_toggle_btn = QPushButton("☰")
        self.sidebar_toggle_btn.setFixedSize(38, 38) # Slightly larger
        self.sidebar_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {_SB_TEXT_BRIGHT};
                border: none;
                font-size: 20px;
                font-weight: 600;
                border-radius: 9px;
            }}
            QPushButton:hover {{
                background-color: {_SB_HOVER_BG};
            }}
        """)
        self.sidebar_toggle_btn.clicked.connect(self._toggle_sidebar)
        self.nav_header_layout.addWidget(self.sidebar_toggle_btn)

        from app.qt_ui.brand_mark import mark_pixmap
        self.sidebar_brand_mark = QLabel()
        self.sidebar_brand_mark.setPixmap(mark_pixmap(26))
        self.sidebar_brand_mark.setFixedSize(26, 26)
        self.sidebar_brand_mark.setStyleSheet("background: transparent; border: none;")
        self.nav_header_layout.addWidget(self.sidebar_brand_mark)

        self.nav_header_label = QLabel("EHSAN TRADER")
        self.nav_header_label.setStyleSheet(
            f"color: {_SB_TEXT_BRIGHT}; font-weight: 700; letter-spacing: 0.5px; border: none;"
        )

        self.nav_header_layout.addWidget(self.nav_header_label, 1)
        nav_layout.addWidget(nav_header_container)

        # Menu items (group headers + nav buttons) live in their own
        # scrollable area, with the header above and the footer (session
        # card / version / update / exit) below both pinned outside it.
        # The sidebar previously had no scrolling at all, so its natural
        # stacked height (every group + every visible item + the whole
        # footer, all at once) became a hard floor under the WHOLE
        # window's minimum height - taller than some screens can show,
        # which was hiding bottom content (e.g. the Invoice form's button
        # bar) no matter how that page's own layout was optimized. This
        # mirrors the same scrollable-body/pinned-footer pattern already
        # used elsewhere in this app (e.g. the Quotation edit dialog).
        self.sidebar_scroll_area = QScrollArea(self.nav_widget)
        self.sidebar_scroll_area.setObjectName("sidebarScrollArea")
        self.sidebar_scroll_area.setWidgetResizable(True)
        self.sidebar_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.sidebar_scroll_area.setStyleSheet(f"""
            QScrollArea#sidebarScrollArea {{ background-color: transparent; border: none; }}
            QScrollArea#sidebarScrollArea QWidget {{ background-color: transparent; }}
            QScrollArea#sidebarScrollArea QScrollBar:vertical {{
                border: none; background: transparent; width: 8px; margin: 0px;
            }}
            QScrollArea#sidebarScrollArea QScrollBar::handle:vertical {{
                background: rgba(255, 255, 255, 0.18); min-height: 24px; border-radius: 4px;
            }}
            QScrollArea#sidebarScrollArea QScrollBar::add-line:vertical,
            QScrollArea#sidebarScrollArea QScrollBar::sub-line:vertical {{ height: 0px; }}
        """)
        nav_items_host = QWidget()
        nav_items_layout = QVBoxLayout(nav_items_host)
        nav_items_layout.setContentsMargins(0, 0, 0, 0)
        nav_items_layout.setSpacing(2)
        self.sidebar_scroll_area.setWidget(nav_items_host)
        nav_layout.addWidget(self.sidebar_scroll_area, 1)

        root_layout.addWidget(self.nav_widget)
        root_layout.addWidget(self.stack, 1)

        nav_items_layout.addSpacing(10)

        self._group_headers: Dict[str, GroupHeaderButton] = {}
        self._group_buttons: Dict[str, List[NavigationButton]] = {}
        self._group_header_manager = QButtonGroup(self)
        self._group_header_manager.setExclusive(False) # We'll handle exclusivity manually for more control

        for i, (group_name, keys) in enumerate(self.menu_groups.items()):
            # Group Header
            is_first = (i == 0)
            arrow = "▼" if is_first else "▶"
            header = GroupHeaderButton(
                arrow,
                group_name,
                self.nav_widget,
                font_size=int(self._ui_cfg.get("sidebar_group_font_size", 12) or 12),
            )
            header.setChecked(is_first)
            header.clicked.connect(self._on_group_header_clicked)
            self._group_header_manager.addButton(header)
            nav_items_layout.addWidget(header)
            self._group_headers[group_name] = header
            self._group_buttons[group_name] = []

            for key in keys:
                # Company-specific module access: a logged-in Staff account
                # only sees nav entries for modules its Admin has granted
                # (app/core/staff_modules.py). Admins and anything not in
                # that fixed module list (e.g. "welcome") are unaffected.
                if auth_session.is_logged_in() and key in STAFF_MODULE_CODES and not auth_session.has_permission(key):
                    continue
                title = self._pages[key].windowTitle()
                icon = self.nav_icons.get(key, "🔹")
                button = NavigationButton(
                    icon,
                    title,
                    key,
                    self.nav_widget,
                    expanded_font_size=int(self._ui_cfg.get("sidebar_font_size", 15) or 15),
                    collapsed_font_size=int(self._ui_cfg.get("sidebar_collapsed_font_size", 18) or 18),
                )
                button.set_collapsed(self._is_sidebar_collapsed)
                button.clicked.connect(self._on_nav_clicked)  # type: ignore[arg-type]
                button.setVisible(is_first) # Only first group visible by default
                nav_items_layout.addWidget(button)
                self._nav_buttons[key] = button
                self._group_buttons[group_name].append(button)

        nav_items_layout.addStretch(1)

        # Logged-in-as card - shows the current desktop session's identity
        # (account, role) and lets them log out without exiting the app,
        # right above the version badge it visually groups with.
        if auth_session.is_logged_in():
            session_card = QFrame()
            session_card.setStyleSheet(f"""
                QFrame {{ background-color: rgba(255, 255, 255, 0.04); border-top: 1px solid {_SB_BORDER}; }}
            """)
            session_layout = QVBoxLayout(session_card)
            session_layout.setContentsMargins(18, 14, 18, 10)
            session_layout.setSpacing(3)

            role_text = "Admin" if auth_session.is_admin() else "Staff"
            identity_label = QLabel(f"{auth_session.current_full_name()} · {role_text}")
            identity_label.setStyleSheet(f"color: {_SB_TEXT_BRIGHT}; font-size: 12px; font-weight: 600;")
            identity_label.setWordWrap(True)
            session_layout.addWidget(identity_label)

            self.logout_btn = QPushButton("⏻  Log Out")
            self.logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.logout_btn.setStyleSheet("""
                QPushButton { background-color: transparent; color: #e8a23e; border: none;
                              text-align: left; padding: 7px 0 0 0; font-size: 12px; font-weight: 600; }
                QPushButton:hover { color: #f5b958; }
            """)
            self.logout_btn.clicked.connect(self._on_logout_clicked)
            session_layout.addWidget(self.logout_btn)

            nav_layout.addWidget(session_card)

        # Version Badge - replaces the old plain status-bar text label with a
        # small pill badge in the sidebar, right above the update/exit
        # actions it's most relevant to.
        version_row = QHBoxLayout()
        version_row.setContentsMargins(16, 10, 16, 12)
        version_row.addStretch(1)
        self.sidebar_version_label = QLabel(f"●  {VersionManager.get_version_string()}")
        self.sidebar_version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sidebar_version_label.setToolTip("Installed application version")
        self.sidebar_version_label.setStyleSheet(f"""
            QLabel {{
                color: #7fd97f;
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {_SB_BORDER};
                border-radius: 11px;
                padding: 5px 16px;
                font-size: 11px;
                font-weight: 600;
                letter-spacing: 0.5px;
            }}
        """)
        version_row.addWidget(self.sidebar_version_label)
        version_row.addStretch(1)
        nav_layout.addLayout(version_row)

        # Update Button (Footer)
        self.footer_update_btn = QPushButton("🔄  Check for Updates")
        self.footer_update_btn.setToolTip("Check for latest version and new features")
        self.footer_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.footer_update_btn.setStyleSheet(
            self._sidebar_footer_btn_qss(int(self._ui_cfg.get("sidebar_footer_font_size", 15) or 15), False)
        )
        self.footer_update_btn.clicked.connect(self._on_manual_update_check)
        nav_layout.addWidget(self.footer_update_btn)

        # Exit Button
        self.exit_btn = QPushButton("⏻  Exit Application")
        self.exit_btn.setStyleSheet(
            self._sidebar_exit_btn_qss(int(self._ui_cfg.get("sidebar_exit_font_size", 16) or 16), False)
        )
        self.exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exit_btn.clicked.connect(self.close)
        nav_layout.addWidget(self.exit_btn)

    def _ribbon_menu_bar_qss(self, font_size: int) -> str:
        return f"""
            QMenuBar#ribbonMenuBar {{
                background-color: transparent;
                border: none;
                padding: 0px;
                spacing: 2px;
            }}
            QMenuBar#ribbonMenuBar::item {{
                background-color: transparent;
                color: {_MENU_TITLE};
                padding: 8px 16px;
                margin: 0px 1px;
                border-radius: 8px;
                font-size: {font_size}px;
                font-weight: 600;
                letter-spacing: 0.8px;
            }}
            QMenuBar#ribbonMenuBar::item:selected, QMenuBar#ribbonMenuBar::item:pressed {{
                background-color: rgba(196, 163, 106, 0.22);
                color: {_MENU_TITLE_ACTIVE};
            }}
        """

    def _ribbon_dropdown_qss(self, font_size: int) -> str:
        return f"""
            QMenu {{
                background-color: {_MENU_PAPER};
                color: {_MENU_INK};
                border: 1px solid {_MENU_RULE};
                border-radius: 10px;
                padding: 6px;
            }}
            QMenu::item {{
                background-color: transparent;
                color: {_MENU_INK};
                padding: 8px 28px 8px 14px;
                margin: 2px 4px;
                border-radius: 6px;
                font-size: {font_size}px;
                font-weight: 600;
            }}
            QMenu::item:selected {{
                background-color: {_MENU_HOVER};
                color: {_MENU_INK};
                border-left: 3px solid {_MENU_BRASS};
                padding-left: 11px;
            }}
            QMenu::item:disabled {{
                color: #8d97a3;
            }}
            QMenu::separator {{
                height: 1px;
                background: {_MENU_RULE};
                margin: 6px 12px;
            }}
        """

    def _ribbon_active_qss(self, font_size: int) -> str:
        # No text and no fill. A second copy of the title was painted over
        # the real menu item and clipped it (SALES showed as a broken word).
        # The menu bar already draws the name; this label is only the brass
        # line under the section that is open.
        return f"""
            QLabel {{
                background-color: transparent;
                color: transparent;
                padding: 0px;
                margin: 0px;
                font-size: {font_size}px;
                border: none;
                border-bottom: 3px solid {_MENU_BRASS};
                border-radius: 0px;
            }}
        """

    def _style_ribbon_menu(self, menu: QMenu, font_size: int) -> None:
        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            menu.setStyle(fusion)
        menu.setStyleSheet(self._ribbon_dropdown_qss(font_size))

    def _build_ribbon_navigation(self, central: QWidget) -> None:
        """Excel/Office-style top ribbon - alternative to the left
        sidebar. Active when USE_TOP_RIBBON_MENU is True (flip that flag,
        top of file, and restart to go back to _build_sidebar_navigation).

        Everything lives in one slim top strip: the menu bar (one item
        per sidebar group, hover-opens its dropdown) on the left, the
        identity/Log Out/version/Check for Updates/Exit/hamburger cluster
        on the right, then self.stack below. See eventFilter (installed
        on each menu-bar button and its QMenu) and _open_ribbon_menu/
        _ribbon_maybe_close_menu for the hover-open/hover-close logic.
        """
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top strip: menu bar (left) + utility cluster (right), one line ---
        top_strip = QWidget(central)
        top_strip.setObjectName("ribbonTopStrip")
        top_strip.setStyleSheet(f"""
            QWidget#ribbonTopStrip {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_SB_BG_TOP}, stop:1 {_SB_BG_BOTTOM});
                border-bottom: 1px solid {_SB_BORDER};
            }}
        """)
        # Ignored (not the default Preferred) so this row's natural content
        # width never becomes a floor under the WHOLE WINDOW's minimum
        # width - the same class of bug fixed earlier for the
        # sidebar/invoice page (see _CurrentPageStackedWidget). Fixed
        # vertically so it can never stretch taller on resize.
        top_strip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        top_layout = QHBoxLayout(top_strip)
        # Minimal top/bottom margins so this strip's height tracks its
        # content as tightly as possible. Every addWidget below passes
        # AlignVCenter so the menu bar (left) and utility cluster (right)
        # sit on one visually centered line.
        top_layout.setContentsMargins(10, 2, 12, 2)
        top_layout.setSpacing(10)

        from app.qt_ui.brand_mark import mark_pixmap
        self.ribbon_brand_mark = QLabel(top_strip)
        self.ribbon_brand_mark.setPixmap(mark_pixmap(28))
        self.ribbon_brand_mark.setFixedSize(28, 28)
        self.ribbon_brand_mark.setToolTip("Ehsan Trader")
        self.ribbon_brand_mark.setStyleSheet("background: transparent; border: none;")
        top_layout.addWidget(self.ribbon_brand_mark, 0, Qt.AlignmentFlag.AlignVCenter)

        # --- Menu bar (left side): a native QMenuBar, one QMenu per
        # sidebar group. A previous hand-rolled version (separate
        # QPushButtons + manual Enter/Leave event filtering + a QTimer)
        # looked right in isolated testing but broke in real use: once a
        # QMenu's popup() takes its internal mouse grab, Qt stops
        # delivering genuine Enter/Leave events to sibling widgets, so
        # hovering a different button never re-opened anything (only a
        # click did, and even then the previous button's QSS :hover state
        # could get stuck since it never received a matching Leave).
        # QMenuBar/QMenu are Qt's own paired implementation for exactly
        # this interaction - click a top-level item once to open it, then
        # hovering any other top-level item switches menus instantly and
        # reliably, with no custom event tracking needed.
        self.ribbon_tab_row = QMenuBar(top_strip)
        self.ribbon_tab_row.setObjectName("ribbonMenuBar")
        self.ribbon_tab_row.setNativeMenuBar(False)
        # Minimum (not Ignored) here: top_layout is horizontal, so this is
        # the layout's MAIN axis - Ignored on the main axis tells Qt to
        # collapse this widget to zero width instead of just excluding it
        # from the WINDOW's minimum-size floor (that protection still
        # comes from top_strip's own Ignored policy below, where the
        # surrounding root_layout is vertical - Ignored only behaves as a
        # "don't count toward minimum" hint on the layout's cross axis).
        self.ribbon_tab_row.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        tab_font_size = int(self._ui_cfg.get("sidebar_group_font_size", 12) or 12) + 1
        self.ribbon_tab_row.setStyleSheet(self._ribbon_menu_bar_qss(tab_font_size))

        self._group_headers: Dict[str, QMenu] = {}
        menu_item_font_size = max(8, int(self._ui_cfg.get("sidebar_font_size", 15) or 15) - 2)
        for group_name in self.menu_groups:
            items = self._visible_pages_in_group(group_name)
            if not items:
                continue

            menu = self.ribbon_tab_row.addMenu(group_name)
            menu.setObjectName("ribbonDropdownMenu")
            self._style_ribbon_menu(menu, menu_item_font_size)
            # Selecting an item (or dismissing the menu any other way)
            # closes it, but Qt leaves the menu bar's own top-level item
            # painted as "active" until the cursor physically moves off
            # it - if the mouse happens to still be sitting over e.g.
            # SALES after picking something from its dropdown, SALES
            # keeps showing the highlighted/pressed look. Explicitly
            # clearing the active action on close makes it drop the
            # highlight immediately, regardless of where the cursor is.
            menu.aboutToHide.connect(
                lambda: QTimer.singleShot(0, lambda: self.ribbon_tab_row.setActiveAction(None))
            )
            for key, icon, title in items:
                action = menu.addAction(f"{icon}  {title}")
                action.triggered.connect(lambda checked=False, k=key: self._select_page(k))
                self._nav_buttons[key] = action
            self._group_headers[group_name] = menu

        top_layout.addWidget(self.ribbon_tab_row, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addStretch(1)

        # --- Utility cluster (right side) ---
        if auth_session.is_logged_in():
            role_text = "Admin" if auth_session.is_admin() else "Staff"
            full_name = auth_session.current_full_name() or "?"
            initial = next((c for c in full_name.strip() if c.isalnum()), "?").upper()

            identity_chip = QWidget(top_strip)
            identity_layout = QHBoxLayout(identity_chip)
            identity_layout.setContentsMargins(0, 0, 0, 0)
            identity_layout.setSpacing(8)

            avatar_label = QLabel(initial)
            avatar_label.setFixedSize(26, 26)
            avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            avatar_label.setStyleSheet(f"""
                QLabel {{
                    background-color: {_SB_ACCENT};
                    color: {_SB_TEXT_BRIGHT};
                    border-radius: 13px;
                    font-size: 12px;
                    font-weight: 700;
                    border: none;
                }}
            """)
            identity_layout.addWidget(avatar_label)

            # Rich text (QLabel auto-detects the HTML) so the name reads
            # brighter/bolder than the role next to it, in one widget.
            identity_label = QLabel(
                f"<span style='color:{_SB_TEXT_BRIGHT}; font-weight:700;'>{full_name}</span>"
                f"<span style='color:{_SB_TEXT_MUTED};'> · {role_text}</span>"
            )
            identity_label.setStyleSheet("font-size: 12px; border: none; background: transparent;")
            identity_layout.addWidget(identity_label)

            top_layout.addWidget(identity_chip, 0, Qt.AlignmentFlag.AlignVCenter)

            self.logout_btn = QPushButton("⏻  Log Out")
            self.logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.logout_btn.setStyleSheet("""
                QPushButton {
                    background-color: rgba(232, 162, 62, 0.16);
                    color: #f5b958;
                    border: 1px solid rgba(232, 162, 62, 0.45);
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 700;
                    border-radius: 14px;
                }
                QPushButton:hover {
                    background-color: rgba(232, 162, 62, 0.30);
                    border: 1px solid #f5b958;
                }
            """)
            self.logout_btn.clicked.connect(self._on_logout_clicked)
            top_layout.addWidget(self.logout_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.sidebar_version_label = QLabel(f"●  {VersionManager.get_version_string()}")
        self.sidebar_version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sidebar_version_label.setToolTip("Installed application version")
        self.sidebar_version_label.setStyleSheet(f"""
            QLabel {{
                color: #7fd97f;
                background-color: rgba(127, 217, 127, 0.12);
                border: 1px solid rgba(127, 217, 127, 0.35);
                border-radius: 10px;
                padding: 3px 12px;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }}
        """)
        top_layout.addWidget(self.sidebar_version_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # Update Button - solid circular chip (see _ribbon_icon_btn_qss
        # for why this is used instead of the sidebar's flat/hover-only
        # style); apply_sidebar_font_settings keeps it this style in
        # ribbon mode via the same horizontal=ribbon-mode check.
        self.footer_update_btn = QPushButton("↻")
        self.footer_update_btn.setToolTip("Check for Updates")
        self.footer_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        # setFixedSize must be (re-)applied AFTER addWidget too: adding a
        # styled widget to a layout triggers Qt to re-polish/recompute its
        # stylesheet-driven box size (merging the app-wide QPushButton
        # rule's 8px/16px padding with this button's own QSS), which
        # silently widened it back out to its much larger natural content
        # size, undoing the setFixedSize call made just before addWidget.
        self.footer_update_btn.setFixedSize(30, 30)
        self.footer_update_btn.setStyleSheet(
            self._ribbon_icon_btn_qss(16, _SB_ACCENT, _SB_ACCENT_HOVER)
        )
        self.footer_update_btn.clicked.connect(self._on_manual_update_check)
        top_layout.addWidget(self.footer_update_btn)
        self.footer_update_btn.setFixedSize(30, 30)

        # Exit Button - solid circular chip, same reasoning as above.
        self.exit_btn = QPushButton("✕")
        self.exit_btn.setToolTip("Exit Application")
        self.exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exit_btn.setFixedSize(30, 30)
        self.exit_btn.setStyleSheet(
            self._ribbon_icon_btn_qss(16, _SB_DANGER_HOVER_BG, "#c0392b")
        )
        self.exit_btn.clicked.connect(self.close)
        top_layout.addWidget(self.exit_btn)
        self.exit_btn.setFixedSize(30, 30)

        # Hamburger button - hidden until resizeEvent narrows the window
        # past the responsive threshold (see resizeEvent).
        self.ribbon_hamburger_btn = QPushButton("☰ Menu")
        self.ribbon_hamburger_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ribbon_hamburger_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent; color: {_SB_TEXT_BRIGHT};
                border: 1px solid {_SB_BORDER}; border-radius: 6px;
                padding: 4px 12px; font-size: 13px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {_SB_HOVER_BG}; }}
        """)
        self.ribbon_hamburger_btn.clicked.connect(self._show_ribbon_hamburger_menu)
        self.ribbon_hamburger_btn.setVisible(False)
        top_layout.addWidget(self.ribbon_hamburger_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # Persistent "you are here" mark: a brass line under the top-level
        # menu whose group contains the current page. It draws no text.
        # Covering the menu item with a second copy of its title clipped
        # the name. Mouse events pass through so the real item still opens.
        self.ribbon_active_label = QLabel("", top_strip)
        self.ribbon_active_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.ribbon_active_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ribbon_active_label.setStyleSheet(self._ribbon_active_qss(tab_font_size))
        self.ribbon_active_label.setVisible(False)

        root_layout.addWidget(top_strip)
        root_layout.addWidget(self.stack, 1)

        # The window's first show() triggers Qt's one-time stylesheet
        # "polish" pass, which recomputes these two buttons' box size
        # from the cascaded QSS (app-wide QPushButton padding + this
        # button's own rule) and silently overrides the setFixedSize
        # calls made above - even though they're correct at construction
        # time, they get undone the moment the window actually appears.
        # Re-asserting once on the next event-loop tick (after that first
        # polish has already happened) is what makes it stick.
        QTimer.singleShot(0, lambda: self.footer_update_btn.setFixedSize(30, 30))
        QTimer.singleShot(0, lambda: self.exit_btn.setFixedSize(30, 30))

    def _update_ribbon_active_indicator(self, key: str) -> None:
        """Places the brass underline under the top-level menu that
        contains `key`. The label stays empty so the menu bar's own
        title remains the only text. Harmless no-op if the menu bar
        hasn't been laid out yet."""
        for group_name, keys in self.menu_groups.items():
            if key not in keys:
                continue
            menu = self._group_headers.get(group_name)
            if menu is None:
                return
            rect = self.ribbon_tab_row.actionGeometry(menu.menuAction())
            if rect.isNull() or not self.ribbon_tab_row.isVisible():
                self.ribbon_active_label.setVisible(False)
                return
            top_left = self.ribbon_tab_row.mapTo(self.ribbon_tab_row.parentWidget(), rect.topLeft())
            inset = 8
            width = max(12, rect.width() - inset * 2)
            self.ribbon_active_label.setText("")
            self.ribbon_active_label.setGeometry(
                top_left.x() + inset, top_left.y(), width, rect.height()
            )
            self.ribbon_active_label.setVisible(True)
            self.ribbon_active_label.raise_()
            return
        self.ribbon_active_label.setVisible(False)

    def _show_ribbon_hamburger_menu(self) -> None:
        """Narrow-window fallback for the top ribbon: every page and
        every utility action the tab/action rows normally expose, in one
        dropdown, built fresh each click from the same permission-filtered
        data (_visible_pages_in_group) so it can never disagree with them."""
        menu = QMenu(self)
        menu_font = max(8, int(self._ui_cfg.get("sidebar_font_size", 15) or 15) - 2)
        self._style_ribbon_menu(menu, menu_font)
        for group_name in self.menu_groups:
            items = self._visible_pages_in_group(group_name)
            if not items:
                continue
            submenu = menu.addMenu(group_name)
            self._style_ribbon_menu(submenu, menu_font)
            for key, icon, title in items:
                action = submenu.addAction(f"{icon}  {title}")
                action.triggered.connect(lambda checked=False, k=key: self._select_page(k))

        menu.addSeparator()
        if auth_session.is_logged_in():
            logout_action = menu.addAction("⏻  Log Out")
            logout_action.triggered.connect(self._on_logout_clicked)
        update_action = menu.addAction("🔄  Check for Updates")
        update_action.triggered.connect(self._on_manual_update_check)
        exit_action = menu.addAction("⏻  Exit Application")
        exit_action.triggered.connect(self.close)

        menu.exec(self.ribbon_hamburger_btn.mapToGlobal(self.ribbon_hamburger_btn.rect().bottomLeft()))

    def _show_db_missing_warning(self):
        """Professionally warns the user that the selected database does not exist."""
        QMessageBox.warning(
            self,
            "Database Not Found",
            "The database specified in your settings does not exist on the server.\n\n"
            "Please go to Settings > Database Connection and select an existing database or check your connection details.",
        )
        self._select_page("settings")

    def _on_nav_clicked(self, checked: bool) -> None:
        button = self.sender()
        if not isinstance(button, NavigationButton):
            return
        self._select_page(button.page_key)

    def _toggle_sidebar(self) -> None:
        """Toggles the sidebar between collapsed and expanded states."""
        self._is_sidebar_collapsed = not self._is_sidebar_collapsed
        
        # Target width
        width = 60 if self._is_sidebar_collapsed else 200
        
        # Update Nav Widget Width
        self.nav_widget.setFixedWidth(width)
        
        # Update Nav Header Label visibility
        self.nav_header_label.setVisible(not self._is_sidebar_collapsed)
        if hasattr(self, "sidebar_brand_mark"):
            self.sidebar_brand_mark.setVisible(not self._is_sidebar_collapsed)
        
        # Adjust Header Margins for Centering
        if self._is_sidebar_collapsed:
            self.nav_header_layout.setContentsMargins(0, 15, 0, 15)
            self.nav_header_layout.setSpacing(0)
            self.nav_header_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            self.nav_header_layout.setContentsMargins(15, 15, 15, 15)
            self.nav_header_layout.setSpacing(10)
            self.nav_header_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.apply_sidebar_font_settings(self._ui_cfg)

        # Update Group Headers and Nav Buttons
        for group_name, header in self._group_headers.items():
            header.set_collapsed(self._is_sidebar_collapsed)
            
            # Update buttons in this group
            for btn in self._group_buttons[group_name]:
                btn.set_collapsed(self._is_sidebar_collapsed)
                
                if self._is_sidebar_collapsed:
                    # Show all icons when collapsed
                    btn.setVisible(True)
                else:
                    # Restore group-based visibility when expanded
                    btn.setVisible(header.isChecked())

    def _sidebar_footer_btn_qss(self, font_size: int, collapsed: bool) -> str:
        """Shared style for the sidebar's 'Check for Updates' footer
        button, used both at initial build and whenever
        apply_sidebar_font_settings re-applies font/collapsed state. The
        top ribbon uses its own _ribbon_icon_btn_qss instead."""
        align = "center" if collapsed else "left"
        padding = "14px 0px" if collapsed else "14px 20px"
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {_SB_TEXT};
                border: none;
                border-left: 3px solid transparent;
                text-align: {align};
                padding: {padding};
                font-size: {font_size}px;
                border-radius: 0;
            }}
            QPushButton:hover {{
                background-color: {_SB_HOVER_BG};
                color: {_SB_TEXT_BRIGHT};
                border-left: 3px solid {_SB_ACCENT};
            }}
        """

    def _sidebar_exit_btn_qss(self, font_size: int, collapsed: bool) -> str:
        """Shared style for the sidebar's Exit button - see
        _sidebar_footer_btn_qss for why this is a shared helper. The top
        ribbon uses its own _ribbon_icon_btn_qss instead."""
        align = "center" if collapsed else "left"
        padding = "14px 0px" if collapsed else "14px 20px"
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {_SB_DANGER};
                border: none;
                text-align: {align};
                padding: {padding};
                font-size: {font_size}px;
                font-weight: 600;
                border-radius: 0;
            }}
            QPushButton:hover {{
                background-color: {_SB_DANGER_HOVER_BG};
                color: {_SB_TEXT_BRIGHT};
            }}
        """

    def _ribbon_icon_btn_qss(self, font_size: int, bg_color: str, hover_color: str) -> str:
        """Solid, circular icon-button style for the top ribbon's utility
        cluster (Check for Updates / Exit). The sidebar's equivalent
        buttons (_sidebar_footer_btn_qss/_sidebar_exit_btn_qss) are
        flat/transparent until hovered, which reads fine as part of a
        tall vertical list but was barely visible as a lone icon in the
        ribbon's single-line top strip - a filled, colored chip is
        clearly visible and reads as a real button at a glance."""
        return f"""
            QPushButton {{
                background-color: {bg_color};
                color: {_SB_TEXT_BRIGHT};
                border: none;
                border-radius: 15px;
                min-width: 30px;
                max-width: 30px;
                min-height: 30px;
                max-height: 30px;
                font-size: {font_size}px;
                font-weight: 700;
                padding: 0px;
            }}
            QPushButton:hover {{
                background-color: {hover_color};
            }}
        """

    def apply_sidebar_font_settings(self, cfg: dict) -> None:
        self._ui_cfg = {**(getattr(self, "_ui_cfg", {}) or {}), **(cfg or {})}
        sidebar_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_font_size", 15) or 15)))
        sidebar_group_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_group_font_size", 12) or 12)))
        sidebar_header_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_header_font_size", 18) or 18)))
        sidebar_footer_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_footer_font_size", 15) or 15)))
        sidebar_exit_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_exit_font_size", 16) or 16)))
        sidebar_collapsed_font_size = max(8, min(24, int(self._ui_cfg.get("sidebar_collapsed_font_size", 18) or 18)))

        if hasattr(self, "nav_header_label"):
            self.nav_header_label.setStyleSheet(
                f"color: {_SB_TEXT_BRIGHT}; font-size: {sidebar_header_font_size}px; font-weight: 700; letter-spacing: 0.5px; border: none;"
            )

        for header in getattr(self, "_group_headers", {}).values():
            if hasattr(header, "set_font_size"):
                header.set_font_size(sidebar_group_font_size)

        # Top ribbon only: _group_headers holds QMenu objects there (one
        # per QMenuBar entry), which have no set_font_size of their own -
        # the menu bar's item font size lives in the QMenuBar's own QSS.
        if hasattr(self, "ribbon_tab_row"):
            tab_font_size = sidebar_group_font_size + 1
            self.ribbon_tab_row.setStyleSheet(self._ribbon_menu_bar_qss(tab_font_size))
            if hasattr(self, "ribbon_active_label"):
                self.ribbon_active_label.setStyleSheet(self._ribbon_active_qss(tab_font_size))
            for header in getattr(self, "_group_headers", {}).values():
                if isinstance(header, QMenu):
                    self._style_ribbon_menu(header, max(8, sidebar_font_size - 2))

        for btn in getattr(self, "_nav_buttons", {}).values():
            if hasattr(btn, "set_font_sizes"):
                btn.set_font_sizes(sidebar_font_size, sidebar_collapsed_font_size)
            if hasattr(btn, "set_collapsed"):
                btn.set_collapsed(self._is_sidebar_collapsed)

        # The top ribbon's top strip has no expanded/collapsed sidebar
        # concept of its own - its footer/exit buttons are always the
        # compact, icon-only style (set at build time in
        # _build_ribbon_navigation), just re-sized by the same sliders.
        footer_exit_collapsed = self._is_sidebar_collapsed or hasattr(self, "ribbon_tab_row")
        footer_exit_horizontal = hasattr(self, "ribbon_tab_row")

        if hasattr(self, "footer_update_btn"):
            if footer_exit_horizontal:
                self.footer_update_btn.setText("↻")
                self.footer_update_btn.setToolTip("Check for Updates")
                self.footer_update_btn.setStyleSheet(
                    self._ribbon_icon_btn_qss(16, _SB_ACCENT, _SB_ACCENT_HOVER)
                )
                # See _build_ribbon_navigation: re-styling an already-laid-
                # out widget can re-trigger Qt's stylesheet box-size
                # polish and widen it back out, so the fixed size is
                # re-asserted every time this style is (re-)applied.
                self.footer_update_btn.setFixedSize(30, 30)
            elif footer_exit_collapsed:
                self.footer_update_btn.setText("↻")
                self.footer_update_btn.setToolTip("Check for Updates")
                self.footer_update_btn.setStyleSheet(
                    self._sidebar_footer_btn_qss(sidebar_collapsed_font_size, True)
                )
            else:
                self.footer_update_btn.setText("🔄  Check for Updates")
                self.footer_update_btn.setToolTip("")
                self.footer_update_btn.setStyleSheet(
                    self._sidebar_footer_btn_qss(sidebar_footer_font_size, False)
                )

        if hasattr(self, "exit_btn"):
            if footer_exit_horizontal:
                self.exit_btn.setText("✕")
                self.exit_btn.setToolTip("Exit Application")
                self.exit_btn.setStyleSheet(
                    self._ribbon_icon_btn_qss(16, _SB_DANGER_HOVER_BG, "#c0392b")
                )
                self.exit_btn.setFixedSize(30, 30)
            elif footer_exit_collapsed:
                self.exit_btn.setText("✕")
                self.exit_btn.setToolTip("Exit Application")
                self.exit_btn.setStyleSheet(
                    self._sidebar_exit_btn_qss(sidebar_collapsed_font_size, True)
                )
            else:
                self.exit_btn.setText("⏻  Exit Application")
                self.exit_btn.setToolTip("")
                self.exit_btn.setStyleSheet(
                    self._sidebar_exit_btn_qss(sidebar_exit_font_size, False)
                )

    def _select_page(self, key: str) -> None:
        if key not in self._pages:
            return
        self.stack.setCurrentWidget(self._pages[key])
        
        # Ensure the group containing this page is expanded (Accordion behavior)
        for group_name, keys in self.menu_groups.items():
            if key in keys:
                header = self._group_headers.get(group_name)
                if header and not header.isChecked():
                    # Clicking the header would trigger the toggle logic
                    header.setChecked(True)
                    self._expand_group(header)
                break

        for k, btn in self._nav_buttons.items():
            btn.setChecked(k == key)
        
        # Always stop auto-refresh unless we are on captured_data page
        if hasattr(self, "_captured_data_timer"):
            self._captured_data_timer.stop()

        # Same for the API server probe: it only feeds widgets on the Settings page.
        if hasattr(self, "_api_server_status_timer"):
            if key == "settings":
                self._refresh_api_server_status()
                self._api_server_status_timer.start()
            else:
                self._api_server_status_timer.stop()

        # Trigger refresh if page has a refresh method
        if key == "welcome":
            self._refresh_welcome_stats()
        elif key == "dashboard":
            self._refresh_dashboard()
        elif key == "reports":
            self._reload_sales()
        elif key == "inventory":
            self._reload_inventory()
        elif key == "customers":
            self._reload_customers()
        elif key == "dealers":
            self._reload_dealers()
        elif key == "captured_data":
            self._reload_captured_data()
            self._captured_data_timer.start() # Start auto-refresh while on this page

    def _on_focus_changed(self, old: QWidget | None, now: QWidget | None) -> None:
        """Automatically scrolls the invoice form to ensure the focused widget is visible."""
        if not now:
            return
            
        # Check if the invoice page is currently active
        if self.stack.currentWidget() != self._pages.get("invoice"):
            return
            
        # Check if the focused widget is a child of the invoice scroll area
        if hasattr(self, "invoice_scroll_area") and self.invoice_scroll_area.widget():
            # isAncestorOf is more reliable for nested widgets (like QComboBox's line edit)
            if self.invoice_scroll_area.widget().isAncestorOf(now):
                # Scroll to the widget with a 100px vertical margin for better context.
                # Chassis Number used to be a special case that forced the
                # Pricing Summary group into view on every focus, which
                # yanked the form upward out from under the user the moment
                # they clicked/selected a chassis - jarring during data
                # entry and not something they asked for. It's now treated
                # like every other field: ensureWidgetVisible is a no-op if
                # the field is already on screen, which it always is right
                # after being clicked/selected.
                self.invoice_scroll_area.ensureWidgetVisible(now, 50, 100)

    def _add_page(self, key: str, widget: QWidget, title: str) -> None:
        widget.setWindowTitle(title)
        index = self.stack.addWidget(widget)
        self._pages[key] = widget
        if index == 0:
            self.stack.setCurrentIndex(0)

    def _create_dashboard_page(self) -> QWidget:
        """Dashboard: quick actions, FBR upload status, today at a glance, sales trend, needs-attention,
        then the existing bike-booking cards and recent submissions. Look lives in dashboard_widgets.py,
        numbers in app/services/dashboard_insights.py; the widget names other code relies on are unchanged."""
        page = QWidget(self)
        page.setObjectName("dashboardPage")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = PanScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(30, 26, 30, 30)
        layout.setSpacing(20)

        # Header
        header_layout = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        header = QLabel("Dashboard")
        header.setObjectName("pageHeader")
        self.dash_subtitle_label = QLabel(dt.datetime.now().strftime("%A, %d %B %Y"))
        self.dash_subtitle_label.setStyleSheet("color: #6b7a8b; font-size: 13px; background: transparent;")
        titles.addWidget(header)
        titles.addWidget(self.dash_subtitle_label)
        header_layout.addLayout(titles)
        header_layout.addStretch(1)

        retry_failed_btn = QPushButton("\U0001f501 Retry All Failed")
        retry_failed_btn.setObjectName("resetButton")
        retry_failed_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        retry_failed_btn.clicked.connect(self._retry_all_failed_invoices)
        header_layout.addWidget(retry_failed_btn)

        delete_failed_btn = QPushButton("\U0001f5d1\ufe0f Delete Failed")
        delete_failed_btn.setObjectName("dangerButton")
        delete_failed_btn.setStyleSheet(
            "QPushButton#dangerButton {"
            "  background-color: #e74c3c; color: white; border: none;"
            "  border-radius: 8px; font-weight: bold; padding: 8px 16px;"
            "}"
            "QPushButton#dangerButton:hover { background-color: #c0392b; }"
        )
        delete_failed_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_failed_btn.clicked.connect(self._delete_failed_invoices)
        header_layout.addWidget(delete_failed_btn)

        refresh_btn = QPushButton("Refresh Data")
        refresh_btn.setObjectName("resetButton")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._refresh_dashboard)
        header_layout.addWidget(refresh_btn)
        layout.addLayout(header_layout)

        # Quick actions (a shortcut is hidden when a Staff account has no access to that module)
        layout.addWidget(dashboard_widgets.section_title("QUICK ACTIONS"))
        self.dash_quick_actions = dashboard_widgets.QuickActions(allowed=self._dashboard_action_allowed)
        self.dash_quick_actions.triggered.connect(self._select_page)
        layout.addWidget(self.dash_quick_actions)

        # FBR upload status (same four numbers as before; Synced / Pending / Failed open their lists)
        layout.addWidget(dashboard_widgets.section_title("FBR UPLOAD STATUS"))
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(20)
        self.dash_total_card = dashboard_widgets.build_kpi_card("TOTAL INVOICES", "fa5s.file-alt", "#2578b5")
        self.dash_synced_card = dashboard_widgets.build_kpi_card(
            "SYNCED (FBR)", "fa5s.check-circle", "#17934d", clickable=True)
        self.dash_pending_card = dashboard_widgets.build_kpi_card(
            "PENDING SYNC", "fa5s.clock", "#d9730d", clickable=True)
        self.dash_failed_card = dashboard_widgets.build_kpi_card(
            "FAILED SYNC", "fa5s.exclamation-triangle", "#c0392b", clickable=True)
        invoice_style.make_clickable(
            self.dash_synced_card, lambda: self._show_submitted_invoices("all"),
            "Click to view the invoices uploaded to FBR")
        invoice_style.make_clickable(
            self.dash_pending_card, lambda: self._show_submitted_invoices("pending"),
            "Click to view the invoices waiting for FBR")
        invoice_style.make_clickable(
            self.dash_failed_card, self._open_failed_invoices_dialog,
            "Click to review, retry or delete failed uploads")
        for card in (self.dash_total_card, self.dash_synced_card, self.dash_pending_card, self.dash_failed_card):
            stats_layout.addWidget(card)
        layout.addLayout(stats_layout)

        # Today at a glance
        layout.addWidget(dashboard_widgets.section_title("TODAY AT A GLANCE"))
        glance_layout = QHBoxLayout()
        glance_layout.setSpacing(18)
        self.dash_glance_invoices = dashboard_widgets.GlanceTile("INVOICES TODAY", "fa5s.calendar-day", "#2578b5")
        self.dash_glance_sales = dashboard_widgets.GlanceTile("SALES TODAY", "fa5s.coins", "#17934d")
        self.dash_glance_month_invoices = dashboard_widgets.GlanceTile(
            "INVOICES THIS MONTH", "fa5s.calendar-alt", "#8340a0")
        self.dash_glance_month_sales = dashboard_widgets.GlanceTile("SALES THIS MONTH", "fa5s.chart-line", "#b4540a")
        for tile in (self.dash_glance_invoices, self.dash_glance_sales,
                     self.dash_glance_month_invoices, self.dash_glance_month_sales):
            glance_layout.addWidget(tile, 1)
        layout.addLayout(glance_layout)

        # Sales trend + needs attention
        middle = QHBoxLayout()
        middle.setSpacing(20)
        self.dash_trend_card = dashboard_widgets.TrendCard()
        self.dash_trend_card.setMinimumHeight(330)
        self.dash_trend_card.days_changed.connect(self._on_dash_trend_days_changed)
        self.dash_attention = dashboard_widgets.AttentionPanel()
        self.dash_attention.setMinimumWidth(400)
        self.dash_attention.retry_requested.connect(self._retry_invoice_upload)
        self.dash_attention.edit_requested.connect(self._edit_failed_invoice)
        self.dash_attention.view_pending_requested.connect(lambda: self._show_submitted_invoices("pending"))
        self.dash_attention.view_failed_requested.connect(self._open_failed_invoices_dialog)
        middle.addWidget(self.dash_trend_card, 3)
        middle.addWidget(self.dash_attention, 2)
        layout.addLayout(middle)

        # Real-time Bike Booking Cards
        booking_section = QWidget()
        booking_section_layout = QVBoxLayout(booking_section)
        booking_section_layout.setContentsMargins(0, 0, 0, 0)
        booking_section_layout.setSpacing(25)

        booking_label = QLabel("BIKE BOOKING STATUS (BY MODEL)")
        booking_label.setObjectName("groupTitle")
        booking_section_layout.addWidget(booking_label)

        self.dash_booking_host = QWidget()
        self.dash_booking_grid = QGridLayout(self.dash_booking_host)
        self.dash_booking_grid.setContentsMargins(0, 0, 0, 0)
        self.dash_booking_grid.setHorizontalSpacing(20)
        self.dash_booking_grid.setVerticalSpacing(20)
        self._dash_booking_card_widgets: Dict[str, BookingCard] = {}
        booking_section_layout.addWidget(self.dash_booking_host)
        booking_section_layout.addStretch(1)

        # Recent Invoices Section
        recent_section = QWidget()
        recent_section_layout = QVBoxLayout(recent_section)
        recent_section_layout.setContentsMargins(0, 0, 0, 0)
        recent_section_layout.setSpacing(10)

        recent_label = QLabel("RECENT SUBMISSIONS")
        recent_label.setObjectName("groupTitle")
        recent_section_layout.addWidget(recent_label)

        self.dash_table_model = SalesTableModel()
        self.dash_table_view = QTableView()
        self.dash_table_view.setModel(self.dash_table_model)
        self.dash_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.dash_table_view.horizontalHeader().setStretchLastSection(True)
        self.dash_table_view.setAlternatingRowColors(True)
        self.dash_table_view.verticalHeader().setVisible(False)
        self.dash_table_view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.dash_table_view.doubleClicked.connect(self._on_dash_row_double_clicked)
        # Install Auto Scroll Manager
        self.dash_table_auto_scroll = AutoScrollManager(self)
        self.dash_table_auto_scroll.install_on_widget(self.dash_table_view)

        recent_section_layout.addWidget(self.dash_table_view, 1)

        # Splitter lets the user drag the handle to expand the Recent
        # Submissions table (shrinking the booking cards area above it)
        # instead of being stuck with a fixed, cramped table height.
        dash_splitter = QSplitter(Qt.Orientation.Vertical)
        dash_splitter.addWidget(booking_section)
        dash_splitter.addWidget(recent_section)
        dash_splitter.setStretchFactor(0, 0)
        dash_splitter.setStretchFactor(1, 1)
        dash_splitter.setSizes([1, 1])
        dash_splitter.setHandleWidth(8)
        dash_splitter.setStyleSheet(
            "QSplitter::handle {"
            "  background-color: #dfe4ea;"
            "  border-radius: 3px;"
            "}"
            "QSplitter::handle:hover { background-color: #b2bec3; }"
        )
        dash_splitter.setMinimumHeight(560)       # the page scrolls; this keeps the table readable
        layout.addWidget(dash_splitter)

        return page

    def _dashboard_action_allowed(self, key: str) -> bool:
        """Quick-action shortcuts follow the same permission rule as the sidebar."""
        try:
            if auth_session.is_logged_in() and key in STAFF_MODULE_CODES:
                return bool(auth_session.has_permission(key))
        except Exception:
            pass
        return True

    def _on_dash_trend_days_changed(self, days: int) -> None:
        """7 / 30 day switch on the sales-trend chart: reload just the series."""
        if not hasattr(self, "dash_trend_card"):
            return
        from app.services import dashboard_insights
        db = SessionLocal()
        try:
            self.dash_trend_card.set_series(dashboard_insights.daily_series(db, days))
        except Exception as e:
            logger.error("Dashboard trend refresh error: %s", e, exc_info=True)
        finally:
            db.close()

    def _refresh_dashboard_insights(self, db) -> None:
        """Fills the new panels (glance tiles, trend chart, needs-attention). Presentation only."""
        if not hasattr(self, "dash_trend_card"):
            return
        from app.services import dashboard_insights as di

        g = di.glance(db)
        today, yesterday = g["today"], g["yesterday"]
        month, last_month = g["month"], g["last_month_same_span"]
        self.dash_glance_invoices.set_value(f"{today.count:,}")
        self.dash_glance_invoices.set_trend(di.trend(today.count, yesterday.count), "vs yesterday")
        self.dash_glance_sales.set_value(dashboard_widgets.format_money(today.amount))
        self.dash_glance_sales.set_trend(di.trend(today.amount, yesterday.amount), "vs yesterday")
        self.dash_glance_month_invoices.set_value(f"{month.count:,}")
        self.dash_glance_month_invoices.set_trend(di.trend(month.count, last_month.count), "vs last month")
        self.dash_glance_month_sales.set_value(dashboard_widgets.format_money(month.amount))
        self.dash_glance_month_sales.set_trend(di.trend(month.amount, last_month.amount), "vs last month")

        self.dash_trend_card.set_series(di.daily_series(db, self.dash_trend_card.days()))
        attention = di.attention(db)
        self.dash_attention.set_attention(attention.failed, attention.pending, attention.rows)
        self.dash_subtitle_label.setText(dt.datetime.now().strftime("%A, %d %B %Y"))

    def _create_stat_card(self, title: str, value: str, color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("formGroup")
        card.setMinimumHeight(120)
        card.setStyleSheet(f"""
            QFrame#formGroup {{
                border-top: 4px solid {color};
                background-color: white;
            }}
        """)
        
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 15, 20, 15)
        layout.setSpacing(5)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("color: #7f8c8d; font-size: 11px; font-weight: bold; letter-spacing: 0.5px;")
        
        val_lbl = QLabel(value)
        val_lbl.setObjectName("statValue")
        val_lbl.setStyleSheet(f"color: {color}; font-size: 28px; font-weight: bold;")
        
        subtitle_lbl = QLabel("")
        subtitle_lbl.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        
        layout.addWidget(title_lbl)
        layout.addWidget(val_lbl)
        layout.addWidget(subtitle_lbl)
        layout.addStretch(1)
        
        # Store label references on the card object for easy updating
        card.value_label = val_lbl
        card.subtitle_label = subtitle_lbl
        return card

    def _refresh_dashboard(self) -> None:
        db = SessionLocal()
        try:
            # Fetch counts for stats cards
            total = db.query(Invoice).count()
            synced = db.query(Invoice).filter(Invoice.fbr_invoice_number != None).count()
            # Pending are those not fiscalized and not failed
            pending = db.query(Invoice).filter(
                Invoice.fbr_invoice_number == None,
                Invoice.sync_status != "FAILED"
            ).count()
            # Failed are those with explicit failed status
            failed = db.query(Invoice).filter(Invoice.sync_status == "FAILED").count()

            # Update UI labels
            self.dash_total_card.value_label.setText(str(total))
            self.dash_synced_card.value_label.setText(str(synced))
            self.dash_pending_card.value_label.setText(str(pending))
            self.dash_failed_card.value_label.setText(str(failed))
            self.dash_total_card.subtitle_label.setText("All saved invoices")
            self.dash_synced_card.subtitle_label.setText(
                f"{synced / total * 100:.0f}% of all invoices" if total else "Uploaded to FBR")
            self.dash_pending_card.subtitle_label.setText("Waiting for FBR \u00b7 click to view")
            self.dash_failed_card.subtitle_label.setText(
                "Click to review & retry" if failed else "Nothing failed")

            # New panels: today at a glance, sales trend, needs attention (never lets a problem here
            # stop the rest of the dashboard from refreshing)
            try:
                self._refresh_dashboard_insights(db)
            except Exception as e:
                logger.error(f"Dashboard insights error: {e}", exc_info=True)

            # Update Recent Table (Top 10)
            rows = (
                db.query(Invoice)
                .options(
                    joinedload(Invoice.customer),
                    joinedload(Invoice.items).joinedload(InvoiceItem.motorcycle),
                )
                .order_by(Invoice.datetime.desc())
                .limit(10)
                .all()
            )
            
            data: List[SalesRow] = []
            for inv in rows:
                if inv.fbr_invoice_number:
                    status = "Synced"
                elif inv.sync_status == "FAILED":
                    status = "Failed"
                else:
                    status = "Pending"

                buyer = inv.customer.name if getattr(inv, "customer", None) else "N/A"

                chassis_list: List[str] = []
                engine_list: List[str] = []
                for item in getattr(inv, "items", []) or []:
                    mc = getattr(item, "motorcycle", None)
                    if mc:
                        if mc.chassis_number:
                            chassis_list.append(mc.chassis_number)
                        if mc.engine_number:
                            engine_list.append(mc.engine_number)

                data.append(
                    SalesRow(
                        date_value=inv.datetime,
                        invoice_number=inv.invoice_number or "",
                        fbr_invoice_number=inv.fbr_invoice_number or "",
                        buyer=buyer,
                        chassis=", ".join(chassis_list),
                        engine=", ".join(engine_list),
                        total=float(inv.total_amount or 0),
                        status=status,
                    )
                )

            self.dash_table_model.update_rows(data)
            
            # Also update the FBR counter in header if we're here
            if hasattr(self, "invoice_fbr_stat_value"):
                self.invoice_fbr_stat_value.setText(str(synced))

            # Update Dynamic Booking Cards on Dashboard
            if hasattr(self, "dash_booking_grid"):
                booking_counts = advance_booking_service.get_active_counts_by_model(db, limit=8)
                
                # Check for model changes to rebuild layout if needed
                current_dash_models = set(self._dash_booking_card_widgets.keys())
                new_dash_models = set(m for m, c in booking_counts)
                
                if current_dash_models != new_dash_models:
                    while self.dash_booking_grid.count():
                        item = self.dash_booking_grid.takeAt(0)
                        w = item.widget()
                        if w: w.setParent(None)
                    self._dash_booking_card_widgets.clear()
                    
                    cols = 4
                    for i, (model_name, count) in enumerate(booking_counts):
                        card = BookingCard(model_name or "-", count, "#3498db")
                        self.dash_booking_grid.addWidget(card, i // cols, i % cols)
                        self._dash_booking_card_widgets[model_name] = card
                else:
                    for model_name, count in booking_counts:
                        if model_name in self._dash_booking_card_widgets:
                            self._dash_booking_card_widgets[model_name].update_quantity(count)

        except Exception as e:
            logger.error(f"Dashboard refresh error: {e}", exc_info=True)
        finally:
            db.close()

    def _on_dash_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        row_data = self.dash_table_model._rows[index.row()]
        self._open_invoice_detail_dialog(row_data)

    def _create_print_document_page(self) -> QWidget:
        """Creates a standalone page for printing existing FBR-submitted invoices by Chassis Number."""
        # Create a scroll area to allow scrolling
        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setStyleSheet("QScrollArea { background-color: #f4f4f4; }")
        
        # Create content widget that goes inside the scroll area
        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(25)

        # Header
        header = QLabel("Print Documents")
        header.setObjectName("pageHeader")
        layout.addWidget(header)

        # Search Card
        search_card = QFrame()
        search_card.setObjectName("formGroup")
        search_card.setStyleSheet("QFrame#formGroup { background-color: white; border-radius: 12px; }")
        search_layout = QVBoxLayout(search_card)
        search_layout.setContentsMargins(30, 25, 30, 25)
        search_layout.setSpacing(15)

        title = QLabel("SEARCH BY CHASSIS NUMBER")
        title.setObjectName("groupTitle")
        search_layout.addWidget(title)

        input_layout = QHBoxLayout()
        self.print_search_input = QLineEdit()
        self.print_search_input.setPlaceholderText("Enter Chassis Number...")
        self.print_search_input.setMinimumHeight(45)
        self.print_search_input.setStyleSheet("""
            QLineEdit {
                font-size: 16px;
                padding: 0 15px;
                border: 2px solid #e0e0e0;
                border-radius: 8px;
                background-color: #ffffff;
            }
            QLineEdit:focus {
                border: 2px solid #3498db;
                outline: none;
            }
        """)
        self.print_search_input.returnPressed.connect(self._on_print_search_clicked)

        # Autocomplete: only chassis numbers with an FBR-uploaded invoice,
        # matching the exact same filter _on_print_search_clicked uses to
        # actually search - so nothing shown here can come back "Not Found".
        self._print_search_completer_model = QStringListModel(self)
        self.print_search_completer = QCompleter(self._print_search_completer_model, self)
        self.print_search_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.print_search_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.print_search_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.print_search_completer.setMaxVisibleItems(10)
        self.print_search_input.setCompleter(self.print_search_completer)
        completer_style.style_completer(self.print_search_completer, "fa5s.motorcycle")
        self.print_search_input.textEdited.connect(self._on_print_search_input_changed)

        self._print_search_completer_timer = QTimer(self)
        self._print_search_completer_timer.setSingleShot(True)
        self._print_search_completer_timer.setInterval(200)
        self._print_search_completer_timer.timeout.connect(self._perform_print_search_chassis_search)

        search_btn = QPushButton("🔍 Search Invoice")
        search_btn.setObjectName("primaryButton")
        search_btn.setMinimumHeight(45)
        search_btn.setFixedWidth(200)
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._on_print_search_clicked)
        
        input_layout.addWidget(self.print_search_input, 1)
        input_layout.addWidget(search_btn)
        search_layout.addLayout(input_layout)
        
        layout.addWidget(search_card)

        # Results Area (Initially Hidden)
        self.print_results_card = QFrame()
        self.print_results_card.setObjectName("formGroup")
        self.print_results_card.setStyleSheet("QFrame#formGroup { background-color: white; border-radius: 12px; }")
        self.print_results_card.setVisible(False)
        results_layout = QVBoxLayout(self.print_results_card)
        results_layout.setContentsMargins(30, 25, 30, 25)
        results_layout.setSpacing(20)

        # "Editable" Form Fields
        form_grid = QGridLayout()
        form_grid.setSpacing(15)

        def add_field(row, col, label_text, widget_factory=QLineEdit):
            lbl = QLabel(label_text)
            lbl.setStyleSheet("font-weight: 600; color: #555; font-size: 14px;")
            edit = widget_factory()
            edit.setMinimumHeight(40)
            edit.setStyleSheet("""
                QLineEdit, QComboBox {
                    background-color: #f8f9fa;
                    border: 1px solid #dee2e6;
                    border-radius: 6px;
                    padding: 8px 12px;
                    font-size: 14px;
                    color: #333;
                }
                QLineEdit:focus, QComboBox:focus {
                    border: 1px solid #3498db;
                    background-color: #ffffff;
                    outline: none;
                }
                QLineEdit:disabled, QComboBox:disabled {
                    color: #666;
                    background-color: #e9ecef;
                }
            """)
            form_grid.addWidget(lbl, row, col)
            form_grid.addWidget(edit, row + 1, col)
            return edit

        self.print_field_invoice = add_field(0, 0, "Invoice Number")
        self.print_field_fbr = add_field(0, 1, "FBR Generated ID")
        self.print_field_date = add_field(2, 0, "Date")
        self.print_field_customer = add_field(2, 1, "Customer Name")
        self.print_field_cnic = add_field(4, 0, "Customer CNIC")
        father_lbl = QLabel("Father / Husband Name")
        father_lbl.setStyleSheet("font-weight: 600; color: #555; font-size: 14px;")
        form_grid.addWidget(father_lbl, 4, 1)
        father_row = QWidget()
        father_row_layout = QHBoxLayout(father_row)
        father_row_layout.setContentsMargins(0, 0, 0, 0)
        father_row_layout.setSpacing(10)
        self.print_field_relation = QComboBox()
        self.print_field_relation.addItems(["S/O", "D/O", "W/O"])
        self.print_field_relation.setMinimumHeight(40)
        self.print_field_relation.setFixedWidth(90)
        self.print_field_relation.setStyleSheet("""
            QComboBox {
                background-color: #f8f9fa;
                border: 1px solid #dee2e6;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
                color: #333;
            }
            QComboBox:focus {
                border: 1px solid #3498db;
                background-color: #ffffff;
                outline: none;
            }
            QComboBox::drop-down {
                border: none;
                width: 30px;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #555;
                margin-right: 8px;
            }
        """)
        self.print_field_father = QLineEdit()
        self.print_field_father.setMinimumHeight(40)
        self.print_field_father.setStyleSheet("""
            QLineEdit {
                background-color: #f8f9fa;
                border: 1px solid #dee2e6;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
                color: #333;
            }
            QLineEdit:focus {
                border: 1px solid #3498db;
                background-color: #ffffff;
                outline: none;
            }
        """)
        father_row_layout.addWidget(self.print_field_relation)
        father_row_layout.addWidget(self.print_field_father, 1)
        form_grid.addWidget(father_row, 5, 1)
        self.print_field_address = add_field(6, 0, "Address", AddressShortcodeLineEdit)
        self.print_field_model = add_field(6, 1, "Manufacture Year")
        self.print_field_color = add_field(8, 0, "Color")

        qr_lbl = QLabel("FBR Generated ID QR Code")
        qr_lbl.setStyleSheet("font-weight: 600; color: #555; font-size: 14px;")
        self.print_field_qr = QLabel("")
        self.print_field_qr.setMinimumHeight(120)
        self.print_field_qr.setMinimumWidth(120)
        self.print_field_qr.setFixedSize(160, 160)
        self.print_field_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.print_field_qr.setStyleSheet("""
            QLabel {
                background-color: #ffffff;
                border: 1px solid #dee2e6;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        form_grid.addWidget(qr_lbl, 8, 1)
        form_grid.addWidget(self.print_field_qr, 9, 1)
        
        results_layout.addLayout(form_grid)

        # Action Buttons for Printing
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(15)
        
        self.print_page_inv_btn = QPushButton("🖨️ Print Invoice")
        self.print_page_inv_btn.setObjectName("primaryButton")
        self.print_page_inv_btn.setMinimumHeight(50)
        self.print_page_inv_btn.setStyleSheet("""
            QPushButton#primaryButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 15px;
                font-weight: 600;
                padding: 10px 20px;
            }
            QPushButton#primaryButton:hover {
                background-color: #2980b9;
            }
            QPushButton#primaryButton:pressed {
                background-color: #1f6aa5;
            }
        """)
        
        self.print_page_al_btn = QPushButton("📄 Authority Letter")
        self.print_page_al_btn.setObjectName("primaryButton")
        self.print_page_al_btn.setMinimumHeight(50)
        self.print_page_al_btn.setStyleSheet("""
            QPushButton#primaryButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 15px;
                font-weight: 600;
                padding: 10px 20px;
            }
            QPushButton#primaryButton:hover {
                background-color: #2980b9;
            }
            QPushButton#primaryButton:pressed {
                background-color: #1f6aa5;
            }
        """)
        
        btn_layout.addWidget(self.print_page_inv_btn)
        btn_layout.addWidget(self.print_page_al_btn)
        btn_layout.addStretch(1)
        results_layout.addLayout(btn_layout)

        layout.addWidget(self.print_results_card)
        layout.addStretch(1)

        # Set the content widget inside the scroll area and return the scroll area
        scroll_area.setWidget(content_widget)
        return scroll_area

    def _on_print_search_input_changed(self, text: str) -> None:
        chassis = text.strip()
        if not chassis:
            self._print_search_completer_model.setStringList([])
            return
        self._print_search_query = chassis
        self._print_search_completer_timer.start()

    def _perform_print_search_chassis_search(self) -> None:
        query_text = getattr(self, "_print_search_query", "").strip()
        if not query_text:
            self._print_search_completer_model.setStringList([])
            return

        db = SessionLocal()
        try:
            # Same join + filter as _on_print_search_clicked's actual search,
            # so every suggestion here is guaranteed to be findable.
            results = (
                db.query(Motorcycle.chassis_number)
                .join(InvoiceItem, InvoiceItem.motorcycle_id == Motorcycle.id)
                .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
                .filter(
                    Invoice.fbr_invoice_number.isnot(None),
                    Motorcycle.chassis_number.ilike(f"%{query_text}%"),
                )
                .distinct()
                .limit(10)
                .all()
            )
            suggestions = [r[0] for r in results if r[0]]
            self._print_search_completer_model.setStringList(suggestions)
            if suggestions:
                popup = self.print_search_completer.popup()
                if popup is not None:
                    popup.setMinimumWidth(self.print_search_input.width())
                self.print_search_completer.complete()
        except Exception as e:
            logger.error(f"Print search chassis autocomplete error: {e}")
        finally:
            db.close()

    def _on_print_search_clicked(self) -> None:
        """Handles searching for an invoice by chassis number for printing."""
        chassis = self.print_search_input.text().strip().upper()
        
        if not chassis:
            self._show_error("Validation Error", "Please enter a Chassis Number.")
            return

        db = SessionLocal()
        try:
            # Search for invoice item with matching chassis that belongs to an FBR submitted invoice
            # We use joinedload to eagerly load related customer, items, and motorcycles
            # This prevents "DetachedInstanceError" when the session is closed.
            query = db.query(Invoice).join(InvoiceItem).join(Motorcycle).options(
                joinedload(Invoice.customer),
                joinedload(Invoice.items).joinedload(InvoiceItem.motorcycle).joinedload(Motorcycle.product_model)
            ).filter(
                Motorcycle.chassis_number == chassis,
                Invoice.fbr_invoice_number.isnot(None)
            ).order_by(Invoice.datetime.desc())
            
            invoice = query.first()
            
            if not invoice:
                self.print_results_card.setVisible(False)
                self._show_error("Not Found", f"No FBR-submitted invoice found for chassis: {chassis}")
                return

            # Display Results in "Editable" fields
            self.current_print_invoice = invoice # Store for button actions
            cust = invoice.customer
            first_item = invoice.items[0] if invoice.items else None
            bike = first_item.motorcycle if first_item else None

            self.print_field_invoice.setText(invoice.invoice_number or "")
            self.print_field_fbr.setText(invoice.fbr_invoice_number or "")
            self.print_field_date.setText(invoice.datetime.strftime('%Y-%m-%d %H:%M') if invoice.datetime else "")
            self.print_field_customer.setText(cust.name if cust else "")
            self.print_field_cnic.setText(cust.cnic if cust else "")
            self.print_field_father.setText((cust.father_name if cust else "") or "")
            if hasattr(self, "print_field_relation"):
                idx = self.print_field_relation.findText("S/O")
                if idx >= 0:
                    self.print_field_relation.setCurrentIndex(idx)
            self.print_field_address.setText((cust.address if cust else "") or "")
            self.print_field_model.setText(str(bike.year) if bike and bike.year else "")
            self.print_field_color.setText((bike.color if bike else "") or "")

            self._print_doc_qr_base64 = ""
            self.print_field_qr.setPixmap(QPixmap())
            fbr_id = (invoice.fbr_invoice_number or "").strip()
            if fbr_id:
                try:
                    qr = qrcode.QRCode(version=1, box_size=8, border=2)
                    qr.add_data(fbr_id)
                    qr.make(fit=True)
                    img = qr.make_image(fill_color="black", back_color="white")
                    buffered = io.BytesIO()
                    img.save(buffered, format="PNG")
                    png_bytes = buffered.getvalue()
                    self._print_doc_qr_base64 = base64.b64encode(png_bytes).decode()
                    pixmap = QPixmap()
                    pixmap.loadFromData(png_bytes, "PNG")
                    self.print_field_qr.setPixmap(
                        pixmap.scaled(
                            self.print_field_qr.size(),
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                except Exception:
                    self._print_doc_qr_base64 = ""
            
            # Connect actions (disconnect first to avoid multiple triggers)
            try: self.print_page_inv_btn.clicked.disconnect()
            except: pass
            try: self.print_page_al_btn.clicked.disconnect()
            except: pass
            
            self.print_page_inv_btn.clicked.connect(self._on_print_page_print_invoice)
            self.print_page_al_btn.clicked.connect(self._on_print_page_print_authority_letter)
            
            self.print_results_card.setVisible(True)

        except Exception as e:
            logger.error(f"Search error: {e}", exc_info=True)
            self._show_error("Search Error", f"An error occurred while searching: {e}")
        finally:
            db.close()

    def _get_print_page_overrides(self) -> Dict[str, str]:
        fbr_invoice_number = self.print_field_fbr.text().strip() if hasattr(self, "print_field_fbr") else ""
        relation_prefix = ""
        if hasattr(self, "print_field_relation"):
            relation_prefix = self.print_field_relation.currentText().strip()
        return {
            "invoice_number": self.print_field_invoice.text().strip() if hasattr(self, "print_field_invoice") else "",
            "date": self.print_field_date.text().strip() if hasattr(self, "print_field_date") else "",
            "customer_name": self.print_field_customer.text().strip() if hasattr(self, "print_field_customer") else "",
            "customer_cnic": self.print_field_cnic.text().strip() if hasattr(self, "print_field_cnic") else "",
            "father_name": self.print_field_father.text().strip() if hasattr(self, "print_field_father") else "",
            "relation_prefix": relation_prefix,
            "customer_address": self.print_field_address.text().strip() if hasattr(self, "print_field_address") else "",
            "model": self.print_field_model.text().strip() if hasattr(self, "print_field_model") else "",
            "color": self.print_field_color.text().strip() if hasattr(self, "print_field_color") else "",
            "fbr_invoice_number": fbr_invoice_number,
            "qr_code_base64": getattr(self, "_print_doc_qr_base64", "") or "",
        }

    def _on_print_page_print_invoice(self) -> None:
        invoice = getattr(self, "current_print_invoice", None)
        if not invoice:
            self._show_error("Error", "No invoice selected for printing.")
            return
        self._print_invoice_standalone(invoice, overrides=self._get_print_page_overrides())

    def _on_print_page_print_authority_letter(self) -> None:
        invoice = getattr(self, "current_print_invoice", None)
        if not invoice:
            self._show_error("Error", "No invoice selected for printing.")
            return
        self._print_authority_letter_standalone(invoice, overrides=self._get_print_page_overrides())

    def _create_reports_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        # Global Page Style
        page.setStyleSheet("""
            QWidget {
                background-color: #f4f6fa;
            }
            QFrame#headerBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #3a4a9f, stop:1 #5a6fd8);
                border-radius: 16px;
            }
            QLabel#pageHeader {
                font-size: 24px;
                font-weight: bold;
                color: white;
                background: transparent;
            }
            QLabel#pageIcon {
                background-color: rgba(255, 255, 255, 0.18);
                border-radius: 22px;
                font-size: 22px;
                qproperty-alignment: AlignCenter;
            }
            QFrame#filterCard {
                background-color: white;
                border: 1px solid #e8eaf0;
                border-radius: 14px;
            }
            QFrame#statCard {
                border: none;
                border-radius: 14px;
            }
            QLabel.filterLabel {
                color: #7f8c8d;
                font-weight: bold;
                font-size: 11px;
                text-transform: uppercase;
                letter-spacing: 1px;
            }
            QLineEdit, QComboBox, QDateEdit {
                padding: 10px 15px;
                border: 1px solid #dee2e6;
                border-radius: 8px;
                background-color: #ffffff;
                font-size: 13px;
                min-width: 140px;
            }
            QLineEdit:hover, QComboBox:hover, QDateEdit:hover {
                border: 1px solid #bdc3c7;
            }
            QLineEdit:focus, QComboBox:focus, QDateEdit:focus {
                border: 2px solid #5a6fd8;
                background-color: #ffffff;
            }
            QPushButton#primaryButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #3a4a9f, stop:1 #5a6fd8);
                color: white;
                border: none;
                border-radius: 8px;
                font-weight: bold;
                padding: 10px 20px;
                font-size: 13px;
            }
            QPushButton#primaryButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #333f87, stop:1 #4c5fc0);
            }
            QPushButton#resetButton {
                background-color: white;
                color: #3a4a9f;
                border: 1px solid #dde2f3;
                border-radius: 8px;
                font-weight: bold;
                padding: 10px 20px;
                font-size: 13px;
            }
            QPushButton#resetButton:hover {
                background-color: #eef0fb;
                border: 1px solid #c7cdf0;
            }
            QTableView {
                background-color: white;
                border: 1px solid #e8eaf0;
                border-radius: 14px;
                gridline-color: #f1f2f6;
                outline: 0;
                font-size: 13px;
                selection-background-color: #e3e8fd;
                selection-color: #3a4a9f;
                alternate-background-color: #f9fafc;
            }
            QTableView::item {
                padding: 4px 2px;
            }
            QHeaderView::section {
                background-color: #eef1fb;
                color: #4a5578;
                padding: 15px;
                font-weight: bold;
                text-transform: uppercase;
                font-size: 11px;
                border: none;
                border-bottom: 2px solid #dde2f3;
            }
            QScrollBar:vertical {
                border: none;
                background: #f1f1f1;
                width: 8px;
                margin: 0px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: #bdc3c7;
                min-height: 20px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #95a5a6;
            }
        """)

        from PyQt6.QtWidgets import QGraphicsDropShadowEffect
        from PyQt6.QtGui import QColor

        def _soft_shadow(widget: QWidget, blur: int = 24, y_offset: int = 6, alpha: int = 28) -> None:
            shadow = QGraphicsDropShadowEffect(widget)
            shadow.setBlurRadius(blur)
            shadow.setXOffset(0)
            shadow.setYOffset(y_offset)
            shadow.setColor(QColor(30, 40, 90, alpha))
            widget.setGraphicsEffect(shadow)

        # Header Banner
        header_banner = QFrame()
        header_banner.setObjectName("headerBanner")
        header_layout = QHBoxLayout(header_banner)
        header_layout.setContentsMargins(26, 22, 26, 22)
        header_layout.setSpacing(16)

        icon_badge = QLabel("\U0001F4CA")  # 📊
        icon_badge.setObjectName("pageIcon")
        icon_badge.setFixedSize(44, 44)
        header_layout.addWidget(icon_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        header_v_box = QVBoxLayout()
        header_v_box.setSpacing(2)
        header = QLabel("Sales & FBR Submission Report")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)

        self.report_company_label = QLabel("")
        self.report_company_label.setStyleSheet("color: rgba(255,255,255,0.85); font-size: 13px; font-weight: 500; background: transparent;")
        header_v_box.addWidget(self.report_company_label)

        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)

        self.report_total_count_label = QLabel("Total Records: 0")
        self.report_total_count_label.setStyleSheet("""
            color: #3a4a9f;
            font-weight: bold;
            font-size: 12px;
            background: white;
            padding: 10px 22px;
            border-radius: 18px;
        """)
        header_layout.addWidget(self.report_total_count_label, 0, Qt.AlignmentFlag.AlignVCenter)

        _soft_shadow(header_banner, blur=28, y_offset=8, alpha=45)
        layout.addWidget(header_banner)

        # Summary Cards - each with its own accent color/icon so the page
        # reads at a glance, not just as a wall of numbers.
        cards_row = QHBoxLayout()
        cards_row.setSpacing(15)
        self._report_stat_cards: Dict[str, QLabel] = {}
        card_specs = [
            ("total_invoices", "Total Invoices", "\U0001F9FE", "#3a4a9f", "#eef0fb"),   # 🧾 indigo
            ("total_amount", "Total Amount (Rs.)", "\U0001F4B0", "#7b3fd4", "#f3edfb"),  # 💰 violet
            ("avg_amount", "Avg. Invoice (Rs.)", "\U0001F4C8", "#0f9b8e", "#e6f7f5"),    # 📈 teal
            ("synced", "Synced", "✅", "#27ae60", "#e9f8ef"),                        # ✅ green
            ("pending", "Pending", "⏳", "#e8932a", "#fdf3e3"),                       # ⏳ amber
            ("failed", "Failed", "❌", "#e05252", "#fcebea"),                         # ❌ red
        ]
        for key, title, icon, accent, tint in card_specs:
            card = QFrame()
            card.setObjectName("statCard")
            card.setStyleSheet(f"""
                QFrame#statCard {{
                    background-color: {tint};
                    border-left: 4px solid {accent};
                }}
            """)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 14, 16, 14)
            card_layout.setSpacing(6)

            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            icon_lbl = QLabel(icon)
            icon_lbl.setStyleSheet("font-size: 16px; border: none; background: transparent;")
            top_row.addWidget(icon_lbl)
            title_lbl = QLabel(title.upper())
            title_lbl.setStyleSheet(f"color: {accent}; font-size: 10px; font-weight: bold; letter-spacing: 1px; border: none; background: transparent;")
            top_row.addWidget(title_lbl)
            top_row.addStretch(1)
            card_layout.addLayout(top_row)

            value_lbl = QLabel("0")
            value_lbl.setStyleSheet("color: #212736; font-size: 22px; font-weight: 800; border: none; background: transparent;")
            card_layout.addWidget(value_lbl)

            _soft_shadow(card, blur=18, y_offset=4, alpha=22)
            cards_row.addWidget(card)
            self._report_stat_cards[key] = value_lbl
        layout.addLayout(cards_row)

        # Filter Card
        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filter_main = QVBoxLayout(filter_card)
        filter_main.setContentsMargins(25, 20, 25, 20)
        filter_main.setSpacing(14)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(20)

        def _labeled(label_text: str, widget: QWidget) -> QVBoxLayout:
            box = QVBoxLayout()
            box.setSpacing(8)
            lbl = QLabel(label_text)
            lbl.setProperty("class", "filterLabel")
            box.addWidget(lbl)
            box.addWidget(widget)
            return box

        self.sales_search_input = QLineEdit()
        self.sales_search_input.setPlaceholderText("Invoice, FBR no., buyer, chassis, engine")
        self.sales_search_input.setClearButtonEnabled(True)
        self.sales_search_input.setMinimumWidth(320)
        self.sales_search_input.setToolTip(
            "Finds an invoice by its number, FBR invoice number, buyer name, chassis, or engine."
        )
        self._sales_search_timer = QTimer(self)
        self._sales_search_timer.setSingleShot(True)
        self._sales_search_timer.setInterval(250)
        self._sales_search_timer.timeout.connect(self._on_sales_filters_changed)
        self.sales_search_input.textChanged.connect(self._sales_search_timer.start)
        filter_row.addLayout(_labeled("Search Keywords", self.sales_search_input), 2)

        self.sales_status_combo = QComboBox()
        self.sales_status_combo.addItems(["All Statuses", "Synced", "Pending", "Failed"])
        self.sales_status_combo.currentTextChanged.connect(self._on_sales_filters_changed)
        filter_row.addLayout(_labeled("Submission Status", self.sales_status_combo))

        self.sales_period_combo = QComboBox()
        self.sales_period_combo.addItems(["All Time", "Today", "This Week", "This Month", "This Year", "Custom Range"])
        self.sales_period_combo.currentTextChanged.connect(self._on_sales_period_changed)
        filter_row.addLayout(_labeled("Time Period", self.sales_period_combo))

        self.sales_from_date = ClearableDateEdit()
        self.sales_from_date.setCalendarPopup(True)
        self.sales_from_date.setDate(QDate.currentDate().addMonths(-1))
        self.sales_from_date.dateChanged.connect(self._on_sales_filters_changed)
        self.sales_to_date = ClearableDateEdit()
        self.sales_to_date.setCalendarPopup(True)
        self.sales_to_date.setDate(QDate.currentDate())
        self.sales_to_date.dateChanged.connect(self._on_sales_filters_changed)

        self.sales_custom_range_widget = QWidget()
        custom_range_row = QHBoxLayout(self.sales_custom_range_widget)
        custom_range_row.setContentsMargins(0, 0, 0, 0)
        custom_range_row.setSpacing(20)
        custom_range_row.addLayout(_labeled("From Date", self.sales_from_date))
        custom_range_row.addLayout(_labeled("To Date", self.sales_to_date))
        self.sales_custom_range_widget.setVisible(False)
        filter_row.addWidget(self.sales_custom_range_widget)

        filter_row.addStretch(1)
        filter_main.addLayout(filter_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.setObjectName("resetButton")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_sales)
        action_row.addWidget(refresh_btn)

        clear_btn = QPushButton("Clear Filters")
        clear_btn.setObjectName("resetButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_sales_clear_filters)
        action_row.addWidget(clear_btn)

        columns_btn = QPushButton("Columns")
        columns_btn.setObjectName("resetButton")
        columns_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        columns_btn.clicked.connect(self._on_sales_columns_menu)
        action_row.addWidget(columns_btn)

        action_row.addStretch(1)

        export_csv_btn = QPushButton("Export CSV")
        export_csv_btn.setObjectName("resetButton")
        export_csv_btn.clicked.connect(lambda: self._on_sales_export("csv"))
        action_row.addWidget(export_csv_btn)

        export_xlsx_btn = QPushButton("Export Excel")
        export_xlsx_btn.setObjectName("resetButton")
        export_xlsx_btn.clicked.connect(lambda: self._on_sales_export("xlsx"))
        action_row.addWidget(export_xlsx_btn)

        export_pdf_btn = QPushButton("Export PDF")
        export_pdf_btn.setObjectName("resetButton")
        export_pdf_btn.clicked.connect(lambda: self._on_sales_export("pdf"))
        action_row.addWidget(export_pdf_btn)

        print_btn = QPushButton("Print")
        print_btn.setObjectName("primaryButton")
        print_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        print_btn.clicked.connect(self._on_sales_print)
        action_row.addWidget(print_btn)

        filter_main.addLayout(action_row)
        _soft_shadow(filter_card, blur=20, y_offset=4, alpha=18)
        layout.addWidget(filter_card)

        # Table Section
        table_container = QFrame()
        table_container.setStyleSheet("background-color: white; border: 1px solid #e8eaf0; border-radius: 14px;")
        _soft_shadow(table_container, blur=22, y_offset=5, alpha=18)
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(1, 1, 1, 1)

        self.sales_table_view = QTableView()
        self.sales_table_model = SalesTableModel()

        from PyQt6.QtCore import QSortFilterProxyModel
        self.sales_proxy_model = QSortFilterProxyModel()
        self.sales_proxy_model.setSourceModel(self.sales_table_model)
        self.sales_proxy_model.setSortRole(Qt.ItemDataRole.EditRole)
        self.sales_table_view.setModel(self.sales_proxy_model)
        self.sales_table_view.setSortingEnabled(True)
        self.sales_table_view.horizontalHeader().setSortIndicatorShown(True)
        self.sales_table_view.horizontalHeader().setSectionsMovable(True)

        self.sales_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.sales_table_view.setAlternatingRowColors(True)
        self.sales_table_view.horizontalHeader().setStretchLastSection(True)
        self.sales_table_view.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        self.sales_table_view.verticalHeader().setVisible(False)
        self.sales_table_view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.sales_table_view.setShowGrid(False)
        self.sales_table_view.setMouseTracking(True)
        self.sales_table_view.doubleClicked.connect(self._on_sales_row_double_clicked)
        # Install Auto Scroll Manager
        self.sales_table_auto_scroll = AutoScrollManager(self)
        self.sales_table_auto_scroll.install_on_widget(self.sales_table_view)

        # Adjust column widths
        self.sales_table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.sales_table_view.horizontalHeader().resizeSection(0, 140) # Date
        self.sales_table_view.horizontalHeader().resizeSection(1, 120) # Invoice
        self.sales_table_view.horizontalHeader().resizeSection(2, 140) # FBR Invoice #
        self.sales_table_view.horizontalHeader().resizeSection(3, 200) # Buyer
        self.sales_table_view.horizontalHeader().resizeSection(4, 150) # Chassis
        self.sales_table_view.horizontalHeader().resizeSection(5, 150) # Engine
        self.sales_table_view.horizontalHeader().resizeSection(6, 120) # Total

        table_layout.addWidget(self.sales_table_view)
        layout.addWidget(table_container, 1)

        # Pagination row
        page_row = QHBoxLayout()
        page_row.setSpacing(10)

        page_row.addWidget(QLabel("Rows per page:"))
        self.sales_page_size_combo = QComboBox()
        self.sales_page_size_combo.addItems(["50", "100", "200", "500"])
        self.sales_page_size_combo.setCurrentText("100")
        self.sales_page_size_combo.currentTextChanged.connect(self._on_sales_page_size_changed)
        page_row.addWidget(self.sales_page_size_combo)

        page_row.addStretch(1)

        self.sales_prev_btn = QPushButton("‹ Prev")
        self.sales_prev_btn.setObjectName("resetButton")
        self.sales_prev_btn.clicked.connect(self._on_sales_page_prev)
        page_row.addWidget(self.sales_prev_btn)

        self.sales_page_label = QLabel("Page 1 of 1")
        self.sales_page_label.setStyleSheet("color: #7f8c8d; font-weight: bold;")
        page_row.addWidget(self.sales_page_label)

        self.sales_next_btn = QPushButton("Next ›")
        self.sales_next_btn.setObjectName("resetButton")
        self.sales_next_btn.clicked.connect(self._on_sales_page_next)
        page_row.addWidget(self.sales_next_btn)

        layout.addLayout(page_row)

        self._sales_current_page = 0
        self._reload_sales()

        return page

    def _on_sales_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        source_index = self.sales_proxy_model.mapToSource(index) if hasattr(self, "sales_proxy_model") else index
        row_data = self.sales_table_model._rows[source_index.row()]
        self._open_invoice_detail_dialog(row_data)

    def _open_invoice_detail_dialog(self, row_data: SalesRow) -> None:
        # We need the full invoice object to show details
        db = SessionLocal()
        try:
            invoice = db.query(Invoice).filter(Invoice.invoice_number == row_data.invoice_number).first()
            if not invoice:
                self._show_error("Error", "Could not find invoice details in database.")
                return

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Invoice Detail - {invoice.invoice_number}")
            # Resizable: minimize / maximize buttons, drag any edge or the corner grip, and an
            # opening size that always fits the screen (a fixed 700x800 minimum used to push
            # the bottom off small screens and made the window impossible to shrink).
            dialog.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
            dialog.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
            dialog.setSizeGripEnabled(True)
            dialog.setMinimumSize(520, 420)
            _screen = self.screen().availableGeometry() if self.screen() else None
            dialog.resize(
                min(760, int(_screen.width() * 0.92)) if _screen else 760,
                min(820, int(_screen.height() * 0.90)) if _screen else 820,
            )
            dialog.setStyleSheet("""
                QDialog {
                    background-color: #f8f9fa;
                }
                QLabel#dialogHeader {
                    font-size: 22px;
                    font-weight: bold;
                    color: #2c3e50;
                }
                QFrame.detailCard {
                    background-color: white;
                    border: 1px solid #e0e0e0;
                    border-radius: 12px;
                    padding: 20px;
                }
                QLabel.sectionTitle {
                    font-weight: bold;
                    font-size: 14px;
                    color: #34495e;
                    text-transform: uppercase;
                    letter-spacing: 1px;
                    margin-bottom: 10px;
                }
                QLabel.fieldLabel {
                    color: #7f8c8d;
                    font-weight: bold;
                    font-size: 12px;
                }
                QLabel.fieldValue {
                    color: #2c3e50;
                    font-size: 13px;
                }
                QPushButton#closeButton {
                    background-color: #3498db;
                    color: white;
                    border: none;
                    border-radius: 8px;
                    font-weight: bold;
                    padding: 10px 20px;
                }
            """)

            main_layout = QVBoxLayout(dialog)
            main_layout.setContentsMargins(30, 30, 30, 30)
            main_layout.setSpacing(20)

            # Header with Status Badge
            header_layout = QHBoxLayout()
            header_lbl = QLabel(f"Invoice #{invoice.invoice_number}")
            header_lbl.setObjectName("dialogHeader")
            header_layout.addWidget(header_lbl)
            header_layout.addStretch(1)
            
            status_text = "Synced" if invoice.fbr_invoice_number else "Pending"
            if invoice.sync_status == "FAILED": status_text = "Failed"
            
            status_color = "#2ecc71" if status_text == "Synced" else "#f39c12"
            if status_text == "Failed": status_color = "#e74c3c"
            
            status_badge = QLabel(status_text.upper())
            status_badge.setStyleSheet(f"""
                background-color: {status_color};
                color: white;
                font-weight: bold;
                font-size: 10px;
                padding: 5px 15px;
                border-radius: 12px;
            """)
            header_layout.addWidget(status_badge)
            main_layout.addLayout(header_layout)

            # Scroll Area for content
            scroll = PanScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
            content_widget = QWidget()
            content_layout = QVBoxLayout(content_widget)
            content_layout.setContentsMargins(0, 0, 10, 0)
            content_layout.setSpacing(20)
            scroll.setWidget(content_widget)
            main_layout.addWidget(scroll)

            # --- Customer & General Info Card ---
            info_card = QFrame()
            info_card.setProperty("class", "detailCard")
            info_card.setObjectName("detailCard")
            info_card.setStyleSheet("QFrame#detailCard { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
            info_layout = QVBoxLayout(info_card)
            
            info_title = QLabel("General Information")
            info_title.setProperty("class", "sectionTitle")
            info_layout.addWidget(info_title)
            
            info_grid = QGridLayout()
            info_grid.setSpacing(15)
            
            def add_detail(label, value, row, col):
                lbl = QLabel(label)
                lbl.setProperty("class", "fieldLabel")
                val = QLabel(str(value) if value else "N/A")
                val.setProperty("class", "fieldValue")
                info_grid.addWidget(lbl, row, col)
                info_grid.addWidget(val, row, col + 1)

            add_detail("Date/Time:", invoice.datetime.strftime("%Y-%m-%d %H:%M") if invoice.datetime else "N/A", 0, 0)
            effective_usin = getattr(invoice, "fbr_invoice_number", None) or getattr(invoice, "usin", "") or ""
            add_detail("USIN:", effective_usin if effective_usin else "Not Synced", 0, 2)
            add_detail("FBR Invoice No:", invoice.fbr_invoice_number if invoice.fbr_invoice_number else "N/A", 1, 0)
            add_detail("Buyer Name:", invoice.customer.name if invoice.customer else "N/A", 1, 2)
            add_detail("CNIC:", invoice.customer.cnic if invoice.customer else "N/A", 2, 0)
            add_detail("Phone:", invoice.customer.phone if invoice.customer else "N/A", 2, 2)
            add_detail("NTN:", invoice.customer.ntn if invoice.customer else "N/A", 3, 0)
            
            info_layout.addLayout(info_grid)
            content_layout.addWidget(info_card)

            # --- Action Buttons Card ---
            action_card = QFrame()
            action_card.setProperty("class", "detailCard")
            action_card.setObjectName("actionCard")
            action_card.setStyleSheet("QFrame#actionCard { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
            action_layout = QHBoxLayout(action_card)
            action_layout.setContentsMargins(20, 15, 20, 15)
            action_layout.setSpacing(15)
            
            print_inv_btn = QPushButton("🖨️ Print Invoice")
            print_inv_btn.setObjectName("primaryButton")
            print_inv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            print_inv_btn.clicked.connect(lambda: self._print_invoice_standalone(invoice))
            
            print_al_btn = QPushButton("📄 Authority Letter")
            print_al_btn.setObjectName("primaryButton")
            print_al_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            print_al_btn.clicked.connect(lambda: self._print_authority_letter_standalone(invoice))

            action_layout.addWidget(print_inv_btn)
            action_layout.addWidget(print_al_btn)

            # Not yet fiscalized (Pending or Failed) - offer a manual retry so a
            # FAILED invoice isn't stuck forever (the background upload queue
            # only ever picks up PENDING invoices).
            if invoice.sync_status == "FAILED":
                edit_btn = QPushButton("✎ Edit before Retry")
                edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                edit_btn.setStyleSheet(
                    "QPushButton { background-color: #1f4e79; color: white; border: none; "
                    "border-radius: 8px; font-weight: bold; padding: 10px 20px; }"
                    "QPushButton:hover { background-color: #163a5a; }"
                )
                edit_btn.clicked.connect(lambda: self._edit_failed_invoice(invoice.id, dialog))
                action_layout.addWidget(edit_btn)

            if not invoice.fbr_invoice_number:
                retry_btn = QPushButton("🔄 Retry FBR Upload")
                retry_btn.setObjectName("resetButton")
                retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                retry_btn.clicked.connect(lambda: self._retry_invoice_upload(invoice.id, dialog))
                action_layout.addWidget(retry_btn)

            # Only a terminally FAILED invoice can be deleted - a PENDING one
            # is still being retried automatically, and a fiscalized one must
            # stay in sync with FBR's own record (invoice_service.delete_invoice
            # refuses that case too, this just keeps the button from appearing).
            if invoice.sync_status == "FAILED":
                delete_btn = QPushButton("🗑️ Delete Invoice")
                delete_btn.setObjectName("dangerButton")
                delete_btn.setStyleSheet(
                    "QPushButton#dangerButton {"
                    "  background-color: #e74c3c; color: white; border: none;"
                    "  border-radius: 8px; font-weight: bold; padding: 10px 20px;"
                    "}"
                    "QPushButton#dangerButton:hover { background-color: #c0392b; }"
                )
                delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                delete_btn.clicked.connect(
                    lambda: self._delete_invoice(invoice.id, invoice.invoice_number, dialog)
                )
                action_layout.addWidget(delete_btn)

            action_layout.addStretch(1)

            content_layout.addWidget(action_card)

            # --- Product Details Card ---
            items_card = QFrame()
            items_card.setProperty("class", "detailCard")
            items_card.setObjectName("itemsCard")
            items_card.setStyleSheet("QFrame#itemsCard { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
            items_layout = QVBoxLayout(items_card)
            
            items_title = QLabel("Product Details")
            items_title.setProperty("class", "sectionTitle")
            items_layout.addWidget(items_title)
            
            for item in invoice.items:
                mc = item.motorcycle
                item_box = QFrame()
                item_box.setStyleSheet("background-color: #f8f9fa; border-radius: 8px; padding: 12px; border: 1px solid #f1f1f1;")
                item_layout = QGridLayout(item_box)
                
                model_name = mc.product_model.model_name if mc and mc.product_model else 'Motorcycle'
                name_lbl = QLabel(model_name)
                name_lbl.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
                item_layout.addWidget(name_lbl, 0, 0, 1, 2)
                
                if mc:
                    def add_mc_detail(l, v, r, c):
                        lbl = QLabel(l)
                        lbl.setStyleSheet("color: #7f8c8d; font-size: 11px; font-weight: bold;")
                        val = QLabel(str(v))
                        val.setStyleSheet("color: #2c3e50; font-size: 12px;")
                        item_layout.addWidget(lbl, r, c)
                        item_layout.addWidget(val, r, c+1)

                    add_mc_detail("CHASSIS:", mc.chassis_number, 1, 0)
                    add_mc_detail("ENGINE:", mc.engine_number, 1, 2)
                    add_mc_detail("COLOR:", mc.color, 2, 0)
                    add_mc_detail("QTY:", item.quantity, 2, 2)
                
                items_layout.addWidget(item_box)
            
            content_layout.addWidget(items_card)

            # --- Financial Summary Card ---
            price_card = QFrame()
            price_card.setProperty("class", "detailCard")
            price_card.setObjectName("priceCard")
            price_card.setStyleSheet("QFrame#priceCard { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
            price_layout = QVBoxLayout(price_card)
            
            price_title = QLabel("Financial Summary")
            price_title.setProperty("class", "sectionTitle")
            price_layout.addWidget(price_title)
            
            price_grid = QGridLayout()
            price_grid.setSpacing(12)
            
            def add_price_row(label, value, row, is_bold=False):
                lbl = QLabel(label)
                lbl.setStyleSheet("color: #7f8c8d;" if not is_bold else "color: #2c3e50; font-weight: bold;")
                val = QLabel(f"Rs. {float(value or 0):,.2f}")
                val.setStyleSheet("color: #2c3e50;" if not is_bold else "color: #2c3e50; font-weight: bold; font-size: 15px;")
                val.setAlignment(Qt.AlignmentFlag.AlignRight)
                price_grid.addWidget(lbl, row, 0)
                price_grid.addWidget(val, row, 1)

            add_price_row("Sale Value (Excl. Tax):", invoice.total_sale_value, 0)
            add_price_row("Sales Tax:", invoice.total_tax_charged, 1)
            add_price_row("Further Tax:", invoice.total_further_tax, 2)
            
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            line.setStyleSheet("background-color: #f1f1f1;")
            price_grid.addWidget(line, 3, 0, 1, 2)
            
            add_price_row("Total Payable Amount:", invoice.total_amount, 4, True)
            
            price_layout.addLayout(price_grid)
            content_layout.addWidget(price_card)

            # Footer Actions
            footer_layout = QHBoxLayout()
            footer_layout.addStretch(1)
            
            close_btn = QPushButton("Close Details")
            close_btn.setObjectName("primaryButton")
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.clicked.connect(dialog.accept)
            footer_layout.addWidget(close_btn)
            
            main_layout.addLayout(footer_layout)

            dialog.exec()

        finally:
            db.close()

    def _edit_failed_invoice(self, invoice_id: int, dialog: QDialog | None = None) -> bool:
        """Open the failed invoice, save corrections on that same record, then optionally retry it."""
        from app.qt_ui.failed_invoice_edit_dialog import FailedInvoiceEditDialog

        db = SessionLocal()
        try:
            details = invoice_service.failed_invoice_editor_data(db, invoice_id)
        except ValueError as exc:
            self._show_error("Cannot Edit", str(exc))
            return False
        finally:
            db.close()

        editor = FailedInvoiceEditDialog(details, self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return False

        db = SessionLocal()
        try:
            invoice_service.update_failed_invoice(db, invoice_id, editor.changes())
        except ValueError as exc:
            self._show_error("Cannot Save", str(exc))
            return False
        except Exception as exc:
            logger.error("Error saving failed invoice %s: %s", invoice_id, exc, exc_info=True)
            self._show_error("Cannot Save", "The invoice could not be saved.")
            return False
        finally:
            db.close()

        if editor.retry_after_save:
            self._retry_invoice_upload(invoice_id, dialog)
            return True

        self._show_success(
            "Invoice Updated",
            "The corrections were saved on this invoice. Retry it when you are ready to upload.",
        )
        if dialog is not None:
            dialog.accept()
        self._refresh_dashboard()
        self._update_invoice_upload_status()
        return True

    def _retry_invoice_upload(self, invoice_id: int, dialog: QDialog | None = None) -> None:
        """Manually re-queues a Pending/Failed invoice for FBR upload.

        An UNKNOWN invoice is not sent again. The FBR client has no status
        lookup, so the operator has to say what the FBR portal shows first.
        """
        db = SessionLocal()
        try:
            invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
            status = invoice.sync_status if invoice else None
            number = invoice.invoice_number if invoice else ""
        finally:
            db.close()
        if status == "UNKNOWN":
            self._reconcile_unknown_invoice(invoice_id, number, dialog)
            return
        try:
            from app.services.sync_service import sync_service
            sync_service.queue_invoice_for_upload(invoice_id)
            sync_service.trigger_sync_now()
            self._show_success(
                "Retry Queued",
                "This invoice has been re-queued for FBR upload and will be retried "
                "automatically within a few seconds.",
            )
        except Exception as e:
            logger.error(f"Error queuing invoice {invoice_id} for retry: {e}", exc_info=True)
            self._show_error("Retry Error", f"Could not queue this invoice for retry: {e}")
        finally:
            if dialog is not None:
                dialog.accept()
            self._refresh_dashboard()
            self._update_invoice_upload_status()

    def _reconcile_unknown_invoice(self, invoice_id: int, invoice_number: str, dialog: QDialog | None = None) -> None:
        """Ask what the FBR portal shows, then update this same invoice."""
        reply = QMessageBox.question(
            self,
            "Reconcile with FBR",
            f"FBR did not confirm invoice {invoice_number}.\n\n"
            "Does the FBR portal already show this invoice as accepted?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return
        accepted = reply == QMessageBox.StandardButton.Yes
        fbr_number = None
        if accepted:
            fbr_number, ok = QInputDialog.getText(
                self, "FBR Invoice Number", "Enter the FBR invoice number shown on the portal:"
            )
            if not ok:
                return
        db = SessionLocal()
        try:
            invoice_service.reconcile_unknown_submission(db, invoice_id, accepted, fbr_number)
            if not accepted:
                from app.services.sync_service import sync_service
                sync_service.queue_invoice_for_upload(invoice_id)
                sync_service.trigger_sync_now()
        except Exception as e:
            logger.error(f"Error reconciling invoice {invoice_id}: {e}", exc_info=True)
            self._show_error("Reconcile Error", str(e))
            return
        finally:
            db.close()
        if accepted:
            self._show_success("Reconciled", f"Invoice {invoice_number} is marked accepted. The frame stays sold.")
        else:
            self._show_success(
                "Reconciled",
                f"Invoice {invoice_number} was not on the FBR portal. This same invoice has been queued again.",
            )
        if dialog is not None:
            dialog.accept()
        self._refresh_dashboard()
        self._update_invoice_upload_status()

    def _retry_all_failed_invoices(self) -> None:
        """Bulk version of _retry_invoice_upload for the Dashboard's FAILED SYNC card:
        wires up SequentialUploadService.reset_failed_uploads(), also previously unused."""
        db = SessionLocal()
        try:
            failed_count = db.query(Invoice).filter(Invoice.sync_status == "FAILED").count()
        finally:
            db.close()

        if failed_count == 0:
            self._show_success("No Failed Invoices", "There are no failed invoices to retry.")
            return

        reply = QMessageBox.question(
            self,
            "Retry All Failed",
            f"This will re-queue {failed_count} failed invoice(s) for FBR upload. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            from app.services.sync_service import sync_service
            sync_service.reset_failed_uploads()
            sync_service.trigger_sync_now()
            self._show_success("Retry Queued", f"{failed_count} invoice(s) re-queued for FBR upload.")
        except Exception as e:
            logger.error(f"Error retrying failed invoices: {e}", exc_info=True)
            self._show_error("Retry Error", f"Could not retry failed invoices: {e}")
        finally:
            self._refresh_dashboard()
            self._update_invoice_upload_status()

    def _delete_invoice(self, invoice_id: int, invoice_number: str, dialog: QDialog | None = None, confirm: bool = True) -> bool:
        """Deletes a single FAILED invoice (see invoice_service.delete_invoice).

        confirm=False skips the Yes/No prompt - used by the chassis-recovery
        dialog (_check_stuck_chassis_recovery), which already shows its own
        explicit "Release This Chassis" choice and would otherwise confirm
        twice. Returns whether the invoice was actually deleted, so callers
        can decide whether to proceed with follow-up UI state (e.g. clearing
        the chassis field) only on real success."""
        if confirm:
            reply = QMessageBox.question(
                self,
                "Delete Invoice",
                f"Permanently delete invoice {invoice_number}? This cannot be undone.\n\n"
                "Any motorcycle it marked as SOLD will be restored to resale (IN_STOCK).",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False

        db = SessionLocal()
        deleted = False
        try:
            deleted = invoice_service.delete_invoice(db, invoice_id)
            if deleted:
                self._show_success("Invoice Deleted", f"Invoice {invoice_number} has been deleted.")
        except ValueError as e:
            self._show_error("Cannot Delete", str(e))
        except Exception as e:
            logger.error(f"Error deleting invoice {invoice_number}: {e}", exc_info=True)
            self._show_error("Delete Error", f"Could not delete invoice {invoice_number}: {e}")
        finally:
            db.close()
            if dialog is not None:
                dialog.accept()
            self._refresh_dashboard()
            self._update_invoice_upload_status()
        return deleted

    def _delete_failed_invoices(self) -> None:
        """Bulk-delete FAILED invoices for the Dashboard's FAILED SYNC card.
        Lets the user choose how many (oldest first) to delete, rather than
        forcing an all-or-nothing choice."""
        db = SessionLocal()
        try:
            failed_count = db.query(Invoice).filter(Invoice.sync_status == "FAILED").count()
        finally:
            db.close()

        if failed_count == 0:
            self._show_success("No Failed Invoices", "There are no failed invoices to delete.")
            return

        from PyQt6.QtWidgets import QInputDialog

        count, ok = QInputDialog.getInt(
            self,
            "Delete Failed Invoices",
            f"There are {failed_count} failed invoice(s).\n"
            "How many of the oldest failed invoices do you want to delete?",
            failed_count,  # default: all of them
            0,
            failed_count,
        )
        if not ok or count == 0:
            return

        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Permanently delete the {count} oldest failed invoice(s)? This cannot be undone.\n\n"
            "Any motorcycles they marked as SOLD will be restored to resale (IN_STOCK).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()
        try:
            deleted = invoice_service.delete_failed_invoices(db, limit=count)
        except Exception as e:
            logger.error(f"Error deleting failed invoices: {e}", exc_info=True)
            self._show_error("Delete Error", f"Could not delete failed invoices: {e}")
            db.close()
            self._refresh_dashboard()
            self._update_invoice_upload_status()
            return
        finally:
            db.close()

        self._show_success("Invoices Deleted", f"Deleted {deleted} failed invoice(s).")
        self._refresh_dashboard()
        self._update_invoice_upload_status()

    def _open_failed_invoices_dialog(self) -> None:
        """Invoice page's "Retry" button: a working list of every FAILED
        invoice, each with its own Retry/Delete - the per-invoice actions
        already built for the single-invoice detail view (_retry_invoice_upload/
        _delete_invoice) reachable without leaving the invoice form or
        digging through Reports/Dashboard. Deliberately scoped to exactly
        the per-row actions requested - no new bulk controls (those already
        exist on the Dashboard's FAILED SYNC card via _retry_all_failed_invoices/
        _delete_failed_invoices)."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Failed Invoices")
        dialog.setMinimumSize(650, 500)
        dialog.resize(700, 550)

        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(15)

        header = QLabel("Failed Invoices")
        header.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
        outer.addWidget(header)

        scroll = QScrollArea(dialog)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)

        rows_container = QWidget()
        rows_layout = QVBoxLayout(rows_container)
        rows_layout.setContentsMargins(0, 0, 10, 0)
        rows_layout.setSpacing(10)
        scroll.setWidget(rows_container)

        close_btn = QPushButton("Close")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(dialog.accept)
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_row.addWidget(close_btn)
        outer.addLayout(close_row)

        def refresh_rows() -> None:
            while rows_layout.count():
                item = rows_layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()

            db = SessionLocal()
            try:
                failed = (
                    db.query(Invoice)
                    .options(joinedload(Invoice.customer))
                    .filter(Invoice.sync_status == "FAILED")
                    .order_by(Invoice.datetime.desc())
                    .all()
                )
                rows_data = [
                    (
                        inv.id,
                        inv.invoice_number,
                        inv.datetime.strftime("%Y-%m-%d %H:%M") if inv.datetime else "N/A",
                        inv.customer.name if inv.customer else "N/A",
                        inv.fbr_response_message or "Unknown error",
                    )
                    for inv in failed
                ]
            finally:
                db.close()

            if not rows_data:
                empty_label = QLabel("No failed invoices ✓")
                empty_label.setStyleSheet("color: #27ae60; font-size: 14px; padding: 30px;")
                empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                rows_layout.addWidget(empty_label)
                rows_layout.addStretch(1)
                return

            for inv_id, inv_num, dt_str, buyer_name, error_msg in rows_data:
                row = QFrame()
                row.setObjectName("formGroup")
                row_layout = QVBoxLayout(row)
                row_layout.setContentsMargins(15, 12, 15, 12)
                row_layout.setSpacing(6)

                top_line = QLabel(f"<b>{inv_num}</b>  •  {dt_str}  •  {buyer_name}")
                top_line.setStyleSheet("color: #2c3e50; font-size: 13px;")
                row_layout.addWidget(top_line)

                error_line = QLabel(error_msg)
                error_line.setStyleSheet("color: #e74c3c; font-size: 11px;")
                error_line.setWordWrap(True)
                row_layout.addWidget(error_line)

                btn_row = QHBoxLayout()
                btn_row.addStretch(1)

                row_retry_btn = QPushButton("\U0001f504 Retry")
                row_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                row_retry_btn.setStyleSheet(
                    "QPushButton { background-color: #3498db; color: white; border: none; "
                    "border-radius: 6px; font-weight: bold; padding: 6px 16px; }"
                    "QPushButton:hover { background-color: #2980b9; }"
                )
                # No `dialog` passed through - unlike the single-invoice detail
                # view's retry/delete buttons, this list must stay open so
                # the user can work through multiple failed invoices in one
                # sitting; refresh_rows() re-queries afterward instead.
                row_edit_btn = QPushButton("✎ Edit")
                row_edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                row_edit_btn.setStyleSheet(
                    "QPushButton { background-color: #1f4e79; color: white; border: none; "
                    "border-radius: 6px; font-weight: bold; padding: 6px 16px; }"
                    "QPushButton:hover { background-color: #163a5a; }"
                )
                row_edit_btn.clicked.connect(
                    lambda checked=False, iid=inv_id: (self._edit_failed_invoice(iid), refresh_rows())
                )
                btn_row.addWidget(row_edit_btn)

                row_retry_btn.clicked.connect(
                    lambda checked=False, iid=inv_id: (self._retry_invoice_upload(iid), refresh_rows())
                )
                btn_row.addWidget(row_retry_btn)

                row_delete_btn = QPushButton("\U0001f5d1️ Delete")
                row_delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                row_delete_btn.setStyleSheet(
                    "QPushButton { background-color: #e74c3c; color: white; border: none; "
                    "border-radius: 6px; font-weight: bold; padding: 6px 16px; }"
                    "QPushButton:hover { background-color: #c0392b; }"
                )
                row_delete_btn.clicked.connect(
                    lambda checked=False, iid=inv_id, inum=inv_num: (self._delete_invoice(iid, inum), refresh_rows())
                )
                btn_row.addWidget(row_delete_btn)

                row_layout.addLayout(btn_row)
                rows_layout.addWidget(row)

            rows_layout.addStretch(1)

        refresh_rows()
        dialog.exec()

    def _create_invoice_page(self) -> QWidget:
        page = QWidget(self)
        # All look-and-feel of this page lives in app/qt_ui/invoice_style.py and
        # is scoped to #invoicePage, so no other screen is affected.
        page.setObjectName("invoicePage")
        page.setStyleSheet(invoice_style.build_invoice_page_qss())
        root_layout = QVBoxLayout(page)
        root_layout.setContentsMargins(30, 30, 30, 30)
        root_layout.setSpacing(20)

        # Header layout to include title and counter
        header_widget = QWidget(page)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("Create New Invoice")
        header.setObjectName("pageHeader")
        header_layout.addWidget(header)
        header_layout.addStretch(1)

        # Header KPI cards (one consistent family - see invoice_style.build_stat_card).
        # The value labels keep their original attribute names; other code only
        # calls .setText(...) on them.
        fbr_stat_widget, self.invoice_fbr_stat_value = invoice_style.build_stat_card(
            header_widget, "fbrStatBox", "FBR SUBMITTED", "fa5s.cloud-upload-alt", "#17934d", clickable=True)
        header_layout.addWidget(fbr_stat_widget)

        self.invoice_env_badge, self.invoice_env_value_label = invoice_style.build_env_card(header_widget)

        # "Submitted Today" / "Submitted This Month" - read-only counts shown next
        # to the environment so the cashier sees today's progress and which FBR
        # environment it is going to.
        self.invoice_today_stat_widget, self.invoice_today_stat_value = invoice_style.build_stat_card(
            header_widget, "todayStatBox", "SUBMITTED TODAY", "fa5s.calendar-day", "#2578b5", clickable=True)
        self.invoice_month_stat_widget, self.invoice_month_stat_value = invoice_style.build_stat_card(
            header_widget, "monthStatBox", "SUBMITTED THIS MONTH", "fa5s.calendar-alt", "#8340a0", clickable=True)
        invoice_style.equalize_cards(
            fbr_stat_widget, self.invoice_env_badge,
            self.invoice_today_stat_widget, self.invoice_month_stat_widget)
        # Clicking a count card opens the list of invoices behind that number.
        invoice_style.make_clickable(
            self.invoice_today_stat_widget, lambda: self._show_submitted_invoices("today"),
            "Click to view the invoices submitted today")
        invoice_style.make_clickable(
            self.invoice_month_stat_widget, lambda: self._show_submitted_invoices("month"),
            "Click to view the invoices submitted this month")
        invoice_style.make_clickable(
            fbr_stat_widget, lambda: self._show_submitted_invoices("all"),
            "Click to view all invoices submitted to FBR")

        # Insert before the FBR stat widget
        header_layout.insertWidget(2, self.invoice_env_badge)
        # Then insert the Today counter to the left of the Environment badge
        header_layout.insertWidget(2, self.invoice_today_stat_widget)
        # Then insert the Month counter directly adjacent (right) of Today
        header_layout.insertWidget(3, self.invoice_month_stat_widget)

        # Round PENDING ball at the right end: invoices saved locally that FBR has not accepted
        # yet. Click -> list with attempts, next retry and the last message.
        self.invoice_pending_ball = invoice_style.build_pending_ball(header_widget)
        header_layout.addSpacing(8)
        header_layout.addWidget(self.invoice_pending_ball)
        invoice_style.make_clickable(
            self.invoice_pending_ball, lambda: self._show_submitted_invoices("pending"),
            "Pending: saved invoices not yet accepted by FBR - click to view them")

        root_layout.addWidget(header_widget)

        self.invoice_scroll_area = PanScrollArea(page)
        self.invoice_scroll_area.setWidgetResizable(True)
        # Caps how much minimum height the form fields can demand, so on a
        # short/non-maximized window the scroll area is what shrinks (with
        # its own scrollbar) instead of pushing the button bar below the
        # window's visible bounds - see button_bar's Fixed size policy
        # below, which is the other half of this fix.
        self.invoice_scroll_area.setMinimumHeight(120)
        root_layout.addWidget(self.invoice_scroll_area, 1)

        container = QWidget()
        container.setObjectName("invoiceFormContainer")
        self.invoice_scroll_area.setWidget(container)
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 10, 0)
        container_layout.setSpacing(20)

        # --- Group 1: Invoice & Customer Info ---
        group1 = QFrame()
        group1.setObjectName("formGroup")
        invoice_style.tag_section(group1, "customer")
        group1_layout = QGridLayout(group1)
        group1_layout.setContentsMargins(20, 25, 20, 20)
        group1_layout.setHorizontalSpacing(20)
        group1_layout.setVerticalSpacing(15)

        g1_title = QLabel("Invoice & Customer Information")
        g1_title.setObjectName("groupTitle")
        group1_layout.addWidget(g1_title, 0, 0, 1, 4)

        self.invoice_preserve_info_checkbox = QCheckBox("Preserve invoice and customer information")
        self.invoice_preserve_info_checkbox.setStyleSheet("font-weight: bold; color: #2c3e50;")
        group1_layout.addWidget(self.invoice_preserve_info_checkbox, 1, 0, 1, 4)

        # Invoice Number
        group1_layout.addWidget(QLabel("Invoice Number"), 2, 0)
        inv_num_layout = QHBoxLayout()
        inv_num_layout.setSpacing(0)
        self.invoice_number_input = QLineEdit()
        self.invoice_number_input.setReadOnly(True)
        self.invoice_number_input.setPlaceholderText("Generating...")
        self.invoice_number_input.setStyleSheet(invoice_style.JOINED_LINEEDIT_QSS)
        
        generate_btn = QPushButton("↺")
        generate_btn.setFixedSize(40, 36)
        generate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        generate_btn.setToolTip("Generate New Number")
        generate_btn.setStyleSheet(invoice_style.joined_button_qss(20))
        generate_btn.clicked.connect(self._generate_invoice_number)  # type: ignore[arg-type]
        inv_num_layout.addWidget(self.invoice_number_input)
        inv_num_layout.addWidget(generate_btn)
        group1_layout.addLayout(inv_num_layout, 2, 1)

        # QR Code & FBR Invoice Number Layout
        qr_fbr_layout = QHBoxLayout()
        qr_fbr_layout.setSpacing(15)
        qr_fbr_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # QR Code Placeholder
        self.invoice_qr_label = QLabel()
        self.invoice_qr_label.setFixedSize(100, 100)
        self.invoice_qr_label.setStyleSheet(invoice_style.QR_PLACEHOLDER_QSS)
        self.invoice_qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.invoice_qr_label.setText("QR CODE")
        qr_fbr_layout.addWidget(self.invoice_qr_label)

        # FBR Invoice Number Display (Red Rectangle Area)
        self.invoice_fbr_number_display = QLabel("")
        self.invoice_fbr_number_display.setStyleSheet(invoice_style.FBR_NUMBER_DISPLAY_QSS)
        self.invoice_fbr_number_display.setMinimumWidth(250)
        self.invoice_fbr_number_display.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        qr_fbr_layout.addWidget(self.invoice_fbr_number_display)
        
        group1_layout.addLayout(qr_fbr_layout, 2, 3)

        # CNIC
        group1_layout.addWidget(QLabel('ID Card (CNIC) <span style="color:#e74c3c;">*</span>'), 3, 0)
        self.invoice_buyer_cnic_input = QLineEdit()
        self.invoice_buyer_cnic_input.setPlaceholderText("12345-1234567-1")
        group1_layout.addWidget(self.invoice_buyer_cnic_input, 3, 1)

        # Persistent "existing customer" indicator - unlike the toast below
        # (which auto-hides after 5s), this stays visible for as long as the
        # typed CNIC matches someone, and clears the instant it stops
        # matching (edited further, or cleared).
        self.invoice_cnic_match_label = QLabel("")
        self.invoice_cnic_match_label.setWordWrap(True)
        self.invoice_cnic_match_label.setStyleSheet("color: #27ae60; font-size: 11px;")
        group1_layout.addWidget(self.invoice_cnic_match_label, 3, 4)

        def format_invoice_cnic_input():
            text = self.invoice_buyer_cnic_input.text()
            digits = "".join(c for c in text if c.isdigit())
            formatted = digits
            if len(digits) > 5:
                formatted = digits[:5] + "-" + digits[5:]
            if len(digits) > 12:
                formatted = formatted[:13] + "-" + formatted[13:]
            if len(formatted) > 15:
                formatted = formatted[:15]
            if len(formatted) != 15:
                # Leaving a complete CNIC re-arms the check for the next one.
                self._last_cnic_toast = None
                # Runs on every keystroke (unlike the debounced block below),
                # so the persistent indicator never lags behind an
                # incomplete/edited CNIC.
                self.invoice_cnic_match_label.clear()
            if formatted != text:
                # Signals stay blocked: an unblocked setText re-emits textChanged and
                # runs every slot on this field a second time for one keystroke.
                self.invoice_buyer_cnic_input.blockSignals(True)
                self.invoice_buyer_cnic_input.setText(formatted)
                self.invoice_buyer_cnic_input.blockSignals(False)

            # Real-time CNIC validation for invoice.
            # Guarded so a complete CNIC is checked once, not on every later keystroke.
            if len(formatted) == 15 and formatted != self._last_cnic_toast:
                self._last_cnic_toast = formatted
                db_check = SessionLocal()
                try:
                    existing = db_check.query(Customer).filter(Customer.cnic == formatted).first()
                    if existing:
                        self.invoice_cnic_match_label.setText(f"✓ Existing customer: {existing.name}")
                        from app.updater.toast_notification import ToastNotification
                        msg = f"A {existing.type.lower()} named '{existing.name}' with this CNIC already exists."
                        toast = ToastNotification(
                                title="Existing Customer Found",
                                message=msg,
                                parent=self,
                                duration_ms=5000,
                                show_action=True,
                                action_text="Load Customer",
                                bg_color="#3498db", # Informative Blue
                                position="top-right"
                            )
                        # Kept referenced on self so the Python wrapper can't
                        # be GC'd before the user clicks the action button -
                        # the previous toast's would-be reference (if any)
                        # is simply replaced, which is fine - each toast
                        # also has its own auto-hide timer regardless.
                        self._cnic_duplicate_toast = toast
                        toast.clicked.connect(
                            lambda cnic=formatted: self._on_load_customer_toast_clicked(cnic)
                        )
                        toast.show_notification()
                    else:
                        # Covers editing a middle digit of an already-complete
                        # CNIC straight into a different, unmatched one - the
                        # length never dips below 15 along the way, so the
                        # per-keystroke clear() above never fires for this
                        # transition.
                        self.invoice_cnic_match_label.clear()
                finally:
                    db_check.close()

        self.invoice_buyer_cnic_input.textChanged.connect(format_invoice_cnic_input)

        # NTN
        group1_layout.addWidget(QLabel("NTN (Optional)"), 3, 2)
        self.invoice_buyer_ntn_input = QLineEdit()

        self.invoice_buyer_ntn_input.setPlaceholderText("1234567-8")

        def format_invoice_ntn_input():
            text = self.invoice_buyer_ntn_input.text()
            stripped = text.strip()
            # A dash stands in for "no NTN" and must stay in the field.
            if stripped == "" or set(stripped) <= {"-"}:
                filtered = "-" if "-" in stripped else ""
            else:
                digits = "".join(c for c in text if c.isdigit())[:8]
                filtered = digits if len(digits) <= 7 else digits[:7] + "-" + digits[7]
            if filtered != text:
                # Blocked (not left open like phone's formatter): NTN has a
                # second textChanged consumer below (_on_invoice_ntn_changed,
                # a DB-lookup autofill) that must see the cleaned text once,
                # not run twice for one keystroke.
                self.invoice_buyer_ntn_input.blockSignals(True)
                self.invoice_buyer_ntn_input.setText(filtered)
                self.invoice_buyer_ntn_input.blockSignals(False)

        self.invoice_buyer_ntn_input.textChanged.connect(format_invoice_ntn_input)
        self.invoice_buyer_ntn_input.textChanged.connect(self._on_invoice_ntn_changed)
        group1_layout.addWidget(self.invoice_buyer_ntn_input, 3, 3)

        # Buyer Name & Father Name (Side by Side)
        group1_layout.addWidget(QLabel('Buyer Name <span style="color:#e74c3c;">*</span>'), 4, 0)
        
        buyer_name_layout = QHBoxLayout()
        buyer_name_layout.setSpacing(0)
        self.invoice_buyer_name_input = AutocompleteLineEdit()
        self.invoice_buyer_name_input.setPlaceholderText("Full Name (F2 to search dealers)")
        self.invoice_buyer_name_input.setStyleSheet(invoice_style.JOINED_LINEEDIT_QSS)
        buyer_name_layout.addWidget(self.invoice_buyer_name_input)
        
        # Allow only alphabetics and spaces for name
        def format_invoice_name_input():
            text = self.invoice_buyer_name_input.text()
            filtered = "".join(c for c in text if c.isalpha() or c.isspace())
            if filtered != text:
                self.invoice_buyer_name_input.setText(filtered)
        self.invoice_buyer_name_input.textChanged.connect(format_invoice_name_input)

        search_dealer_btn = QPushButton("🔍")
        search_dealer_btn.setFixedSize(40, 36)
        search_dealer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_dealer_btn.setToolTip("Search Dealers (F2)")
        search_dealer_btn.setStyleSheet(invoice_style.joined_button_qss(18))
        search_dealer_btn.clicked.connect(self._open_dealer_search_dialog)
        buyer_name_layout.addWidget(search_dealer_btn)

        recent_customers_btn = QPushButton("🕘")
        recent_customers_btn.setFixedSize(40, 36)
        recent_customers_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        recent_customers_btn.setToolTip("Recent Customers (F3)")
        recent_customers_btn.setStyleSheet(invoice_style.STANDALONE_ICON_BUTTON_QSS)
        recent_customers_btn.clicked.connect(self._open_recent_customers_dialog)
        buyer_name_layout.addWidget(recent_customers_btn)

        group1_layout.addLayout(buyer_name_layout, 4, 1)

        group1_layout.addWidget(QLabel('Father Name <span style="color:#e74c3c;">*</span>'), 4, 2)
        self.invoice_buyer_father_input = QLineEdit()
        group1_layout.addWidget(self.invoice_buyer_father_input, 4, 3)

        # Allow only alphabetics and spaces for father name
        def format_invoice_father_input():
            text = self.invoice_buyer_father_input.text()
            filtered = "".join(c for c in text if c.isalpha() or c.isspace())
            if filtered != text:
                self.invoice_buyer_father_input.setText(filtered)
        self.invoice_buyer_father_input.textChanged.connect(format_invoice_father_input)

        # Phone & Address
        group1_layout.addWidget(QLabel('Cell (Phone) <span style="color:#e74c3c;">*</span>'), 5, 0)
        self.invoice_buyer_phone_input = QLineEdit()
        self.invoice_buyer_phone_input.setPlaceholderText("03021234567")
        group1_layout.addWidget(self.invoice_buyer_phone_input, 5, 1)
        
        # Auto-format Phone Number as user types
        def format_invoice_phone_input():
            text = self.invoice_buyer_phone_input.text()
            # Allow only digits and limit to 11
            digits = "".join(c for c in text if c.isdigit())
            if len(digits) > 11:
                digits = digits[:11]
            if digits != text:
                self.invoice_buyer_phone_input.setText(digits)

        self.invoice_buyer_phone_input.textChanged.connect(format_invoice_phone_input)

        group1_layout.addWidget(QLabel('Address <span style="color:#e74c3c;">*</span>'), 5, 2)
        self.invoice_buyer_address_input = AddressShortcodeLineEdit()
        group1_layout.addWidget(self.invoice_buyer_address_input, 5, 3)

        def uppercase_invoice_address():
            text = self.invoice_buyer_address_input.text()
            normalized = to_uppercase_preserving(text)
            if normalized != text:
                pos = self.invoice_buyer_address_input.cursorPosition()
                self.invoice_buyer_address_input.blockSignals(True)
                self.invoice_buyer_address_input.setText(normalized)
                self.invoice_buyer_address_input.setCursorPosition(min(pos, len(normalized)))
                self.invoice_buyer_address_input.blockSignals(False)
                self._check_invoice_form_completeness()

        self.invoice_buyer_address_input.textChanged.connect(uppercase_invoice_address)
        self.invoice_buyer_address_input.editingFinished.connect(uppercase_invoice_address)

        container_layout.addWidget(group1)

        # --- Group 2: Product & Payment ---
        group2 = QFrame()
        group2.setObjectName("formGroup")
        invoice_style.tag_section(group2, "product")
        group2_layout = QGridLayout(group2)
        group2_layout.setContentsMargins(20, 25, 20, 20)
        group2_layout.setHorizontalSpacing(20)
        group2_layout.setVerticalSpacing(15)

        g2_title = QLabel("Product & Payment Details")
        g2_title.setObjectName("groupTitle")
        group2_layout.addWidget(g2_title, 0, 0, 1, 4)

        # Model & Color
        group2_layout.addWidget(QLabel('Model <span style="color:#e74c3c;">*</span>'), 1, 0)
        self.invoice_model_combo = QComboBox()
        group2_layout.addWidget(self.invoice_model_combo, 1, 1)

        group2_layout.addWidget(QLabel('Color <span style="color:#e74c3c;">*</span>'), 1, 2)
        self.invoice_color_combo = QComboBox()
        group2_layout.addWidget(self.invoice_color_combo, 1, 3)

        # Live IN_STOCK count for the selected Model+Color, updated by
        # _update_invoice_stock_hint (called from _on_invoice_model_changed
        # and _on_invoice_color_changed). Informational only - never blocks
        # submission, same as the existing out-of-stock soft-note in
        # _validate_invoice_form which this complements, not replaces.
        self.invoice_stock_hint_label = QLabel("")
        self.invoice_stock_hint_label.setStyleSheet("font-size: 11px;")
        group2_layout.addWidget(self.invoice_stock_hint_label, 1, 4)

        # Chassis & Engine
        group2_layout.addWidget(QLabel('Chassis Number <span style="color:#e74c3c;">*</span>'), 2, 0)
        self.invoice_chassis_input = AutocompleteLineEdit()
        group2_layout.addWidget(self.invoice_chassis_input, 2, 1)

        group2_layout.addWidget(QLabel('Engine Number <span style="color:#e74c3c;">*</span>'), 2, 2)
        self.invoice_engine_input = QLineEdit()
        group2_layout.addWidget(self.invoice_engine_input, 2, 3)

        # Payment Mode & Quantity
        group2_layout.addWidget(QLabel("Payment Mode"), 3, 0)
        self.invoice_payment_mode_combo = QComboBox()
        self.invoice_payment_mode_combo.addItems([
            "Cash",          # 1
            "Card",          # 2
            "Gift Voucher",  # 3
            "Loyalty Card",  # 4
            "Mixed",         # 5
            "Cheque",        # 6
        ])
        group2_layout.addWidget(self.invoice_payment_mode_combo, 3, 1)

        group2_layout.addWidget(QLabel("Quantity"), 3, 2)
        self.invoice_quantity_spin = QSpinBox()
        self.invoice_quantity_spin.setRange(1, 1)
        self.invoice_quantity_spin.setValue(1)
        self.invoice_quantity_spin.setDisabled(True)
        group2_layout.addWidget(self.invoice_quantity_spin, 3, 3)

        container_layout.addWidget(group2)

        # --- Group 2.5: Advanced FBR Fields (collapsible - hidden/shown by
        # the user, the fields and their values are completely unaffected
        # either way, so this cannot change what gets sent to FBR) ---
        group_fbr = QFrame()
        group_fbr.setObjectName("formGroup")
        invoice_style.tag_section(group_fbr, "advanced")
        group_fbr_outer = QVBoxLayout(group_fbr)
        group_fbr_outer.setContentsMargins(28, 20, 28, 24)
        group_fbr_outer.setSpacing(0)

        # A clickable header (styled identically to the plain QLabel groupTitle
        # it replaces) toggling the content below - same expand/collapse
        # pattern already used for the sidebar's group headers.
        self.invoice_fbr_advanced_toggle = QPushButton("▶  ADVANCED FBR FIELDS (OPTIONAL)")
        self.invoice_fbr_advanced_toggle.setObjectName("groupTitleToggle")
        self.invoice_fbr_advanced_toggle.setCheckable(True)
        self.invoice_fbr_advanced_toggle.setChecked(False)  # Collapsed by default
        self.invoice_fbr_advanced_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.invoice_fbr_advanced_toggle.setStyleSheet(invoice_style.ADVANCED_TOGGLE_QSS)
        group_fbr_outer.addWidget(self.invoice_fbr_advanced_toggle)

        gfbr_content = QWidget()
        gfbr_content.setVisible(False)  # Matches the toggle's collapsed default above
        group_fbr_layout = QGridLayout(gfbr_content)
        group_fbr_layout.setContentsMargins(0, 10, 0, 0)
        group_fbr_layout.setHorizontalSpacing(20)
        group_fbr_layout.setVerticalSpacing(15)

        # Invoice Type & Ref USIN
        group_fbr_layout.addWidget(QLabel("Invoice Type"), 0, 0)
        self.invoice_type_combo = QComboBox()
        self.invoice_type_combo.addItems([
            "1 - New (Standard)",
            "2 - Debit Note",
            "3 - Credit Note",
            "11 - 3rd Schedule New",
            "12 - 3rd Schedule Credit",
        ])
        self.invoice_type_combo.setCurrentIndex(3)  # Default to "11 - 3rd Schedule New"
        group_fbr_layout.addWidget(self.invoice_type_combo, 0, 1)

        group_fbr_layout.addWidget(QLabel("Reference USIN (RefUSIN)"), 0, 2)
        self.invoice_ref_usin_input = QLineEdit()
        self.invoice_ref_usin_input.setPlaceholderText("Required for Debit/Credit notes. Leave blank for New invoices.")
        group_fbr_layout.addWidget(self.invoice_ref_usin_input, 0, 3)

        group_fbr_outer.addWidget(gfbr_content)

        def _toggle_advanced_fbr_fields(expanded: bool) -> None:
            gfbr_content.setVisible(expanded)
            arrow = "▼" if expanded else "▶"
            self.invoice_fbr_advanced_toggle.setText(f"{arrow}  ADVANCED FBR FIELDS (OPTIONAL)")

        self.invoice_fbr_advanced_toggle.toggled.connect(_toggle_advanced_fbr_fields)

        container_layout.addWidget(group_fbr)

        # --- Group 3: Pricing & Summary ---
        self.invoice_pricing_group = QFrame()
        self.invoice_pricing_group.setObjectName("formGroup")
        invoice_style.tag_section(self.invoice_pricing_group, "pricing")
        group3_layout = QGridLayout(self.invoice_pricing_group)
        group3_layout.setContentsMargins(20, 25, 20, 20)
        group3_layout.setHorizontalSpacing(20)
        group3_layout.setVerticalSpacing(15)

        g3_title = QLabel("Pricing Summary")
        g3_title.setObjectName("groupTitle")
        group3_layout.addWidget(g3_title, 0, 0, 1, 4)

        # Amount & Tax
        group3_layout.addWidget(QLabel("Amount (Excl. Tax)"), 1, 0)
        self.invoice_amount_spin = QDoubleSpinBox()
        self.invoice_amount_spin.setRange(0, 99999999)
        self.invoice_amount_spin.valueChanged.connect(self._recalculate_invoice_totals)
        group3_layout.addWidget(self.invoice_amount_spin, 1, 1)

        group3_layout.addWidget(QLabel("Sale Tax"), 1, 2)
        self.invoice_tax_spin = QDoubleSpinBox()
        self.invoice_tax_spin.setRange(0, 99999999)
        self.invoice_tax_spin.valueChanged.connect(self._recalculate_invoice_totals)
        group3_layout.addWidget(self.invoice_tax_spin, 1, 3)

        # Further Tax & Total
        group3_layout.addWidget(QLabel("Further Tax"), 2, 0)
        self.invoice_further_tax_spin = QDoubleSpinBox()
        self.invoice_further_tax_spin.setRange(0, 99999999)
        self.invoice_further_tax_spin.valueChanged.connect(self._recalculate_invoice_totals)
        group3_layout.addWidget(self.invoice_further_tax_spin, 2, 1)

        group3_layout.addWidget(QLabel("Total Price (Incl. Tax)"), 2, 2)
        self.invoice_total_spin = QDoubleSpinBox()
        self.invoice_total_spin.setRange(0, 99999999)
        self.invoice_total_spin.setReadOnly(True)
        self.invoice_total_spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.invoice_total_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.invoice_total_spin.setStyleSheet(invoice_style.TOTAL_SPIN_QSS)
        self.invoice_total_spin.setToolTip("Amount + sales tax + further tax. Further tax is kept on this invoice and is not sent to FBR.")
        group3_layout.addWidget(self.invoice_total_spin, 2, 3)

        self.invoice_bill_formula_label = QLabel(
            "Bill sent to FBR = (Amount + Further tax) + Sales tax. Further tax is added into the amount on FBR, not sent as its own field."
        )
        self.invoice_bill_formula_label.setStyleSheet("color: #5c6b7a; font-size: 12px;")
        group3_layout.addWidget(self.invoice_bill_formula_label, 3, 0, 1, 2)

        self.invoice_pct_label = QLabel("")
        self.invoice_pct_label.setWordWrap(True)
        group3_layout.addWidget(self.invoice_pct_label, 3, 2, 1, 2)
        self._refresh_invoice_pct_label()

        container_layout.addWidget(self.invoice_pricing_group)

        # One shared grid across all form cards (aligned label/input columns).
        invoice_style.polish_form_layouts(
            group1_layout, group2_layout, group_fbr_layout, group3_layout,
            card_margins={
                group1_layout: (28, 26, 28, 24),
                group2_layout: (28, 26, 28, 24),
                group3_layout: (28, 26, 28, 24),
            },
        )
        self.invoice_bill_formula_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.invoice_pct_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # Bottom Button Bar
        button_bar = QWidget(page)
        # Fixed (not Preferred) so this row keeps its natural height even
        # when the window is short - the scroll area above it is what
        # shrinks instead, so Reset Form / Submit to FBR / the status
        # label stay visible without maximizing the window.
        button_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        button_layout = QHBoxLayout(button_bar)
        button_layout.setContentsMargins(0, 10, 0, 0)
        button_layout.setSpacing(15)
        
        self.invoice_fbr_label = QLabel("Ready to submit")
        self.invoice_fbr_label.setStyleSheet("color: #7f8c8d; font-style: italic;")
        button_layout.addWidget(self.invoice_fbr_label)

        # Separate from invoice_fbr_label on purpose: that label is
        # already triple-duty (static caption / out-of-stock notice from
        # _validate_invoice_form / post-submission FBR confirmation from
        # _display_invoice_qr) - reusing it here would let this label's
        # own updates stomp the FBR confirmation the instant it appears.
        # This one has exactly one job: explain why Submit is disabled.
        self.invoice_validation_hint_label = QLabel("")
        self.invoice_validation_hint_label.setStyleSheet("color: #e67e22; font-size: 11px;")
        self.invoice_validation_hint_label.setWordWrap(True)
        button_layout.addWidget(self.invoice_validation_hint_label)
        # Superseded by the inline validation (red fields + summary banner + the
        # Submit button's tooltip). Kept (the code still fills it in) but hidden so
        # the bottom bar isn't a four-line orange block that repeats the banner.
        self.invoice_validation_hint_label.setVisible(False)

        button_layout.addStretch(1)
        
        reset_btn = QPushButton("Reset Form")
        reset_btn.setObjectName("resetButton")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self._on_invoice_reset_clicked)  # type: ignore[arg-type]
        button_layout.addWidget(reset_btn)

        self.invoice_submit_btn = QPushButton("Submit to FBR")
        self.invoice_submit_btn.setObjectName("primaryButton")
        self.invoice_submit_btn.setMinimumWidth(180)
        self.invoice_submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.invoice_submit_btn.setEnabled(False)
        self.invoice_submit_btn.clicked.connect(self._submit_invoice)  # type: ignore[arg-type]
        button_layout.addWidget(self.invoice_submit_btn)
        
        # Upload queue status indicator
        self.invoice_upload_status_label = QLabel("")
        self.invoice_upload_status_label.setStyleSheet("""
            QLabel {
                font-size: 11px; 
                color: #6c757d;
                padding: 4px 8px;
                border-radius: 4px;
                background-color: #f8f9fa;
                border: 1px solid #e9ecef;
                min-width: 120px;
            }
        """)
        self.invoice_upload_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        button_layout.addWidget(self.invoice_upload_status_label)

        retry_failed_invoices_btn = QPushButton("\U0001f504 Retry")
        retry_failed_invoices_btn.setObjectName("resetButton")
        retry_failed_invoices_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        retry_failed_invoices_btn.setToolTip("Review and retry/delete failed FBR uploads")
        retry_failed_invoices_btn.clicked.connect(self._open_failed_invoices_dialog)
        button_layout.addWidget(retry_failed_invoices_btn)

        root_layout.addWidget(button_bar)

        # Autocomplete setup for Buyer Name
        self._dealer_completer_model = QStringListModel(self)
        self.invoice_dealer_completer = QCompleter(self._dealer_completer_model, self)
        self.invoice_dealer_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.invoice_dealer_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.invoice_dealer_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.invoice_dealer_completer.setMaxVisibleItems(10)
        self.invoice_buyer_name_input.setCompleter(self.invoice_dealer_completer)
        completer_style.style_completer(self.invoice_dealer_completer, "fa5s.building")
        self.invoice_buyer_name_input.on_completion_accept = self._on_dealer_business_selected

        self._dealer_completer_timer = QTimer(self)
        self._dealer_completer_timer.setSingleShot(True)
        self._dealer_completer_timer.setInterval(200)
        self._dealer_completer_timer.timeout.connect(self._perform_dealer_search)

        dealer_search_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F2), self.invoice_buyer_name_input)
        dealer_search_shortcut.activated.connect(self._open_dealer_search_dialog)

        recent_customers_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F3), self.invoice_buyer_name_input)
        recent_customers_shortcut.activated.connect(self._open_recent_customers_dialog)

        # Autocomplete setup for Chassis
        self._chassis_completer_model = QStringListModel(self)
        self.invoice_chassis_completer = QCompleter(self._chassis_completer_model, self)
        self.invoice_chassis_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.invoice_chassis_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.invoice_chassis_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.invoice_chassis_completer.setMaxVisibleItems(10)
        self.invoice_chassis_input.setCompleter(self.invoice_chassis_completer)
        completer_style.style_completer(self.invoice_chassis_completer, "fa5s.motorcycle")
        self.invoice_chassis_input.on_completion_accept = self._on_chassis_selected

        self._chassis_completer_timer = QTimer(self)
        self._chassis_completer_timer.setSingleShot(True)
        self._chassis_completer_timer.setInterval(200)
        self._chassis_completer_timer.timeout.connect(self._perform_chassis_search)
        
        # Upload status refresh timer
        self._upload_status_timer = QTimer(self)
        self._upload_status_timer.setInterval(5000)  # Refresh every 5 seconds
        self._upload_status_timer.timeout.connect(self._update_invoice_upload_status)
        self._upload_status_timer.start()
        self._upload_queue_snapshot = None
        
        # Initial status update
        self._update_invoice_upload_status()

        # Connect all fields to live validation
        for widget in [
            self.invoice_buyer_cnic_input,
            self.invoice_buyer_name_input,
            self.invoice_buyer_father_input,
            self.invoice_buyer_phone_input,
            self.invoice_buyer_address_input,
            self.invoice_chassis_input,
            self.invoice_engine_input
        ]:
            widget.textChanged.connect(self._check_invoice_form_completeness)

        self.invoice_model_combo.currentTextChanged.connect(self._on_invoice_model_changed)  # type: ignore[arg-type]
        self.invoice_model_combo.currentTextChanged.connect(self._check_invoice_form_completeness)
        self.invoice_color_combo.currentTextChanged.connect(self._on_invoice_color_changed)  # type: ignore[arg-type]
        self.invoice_color_combo.currentTextChanged.connect(self._check_invoice_form_completeness)
        self.invoice_payment_mode_combo.currentTextChanged.connect(self._check_invoice_form_completeness)
        # Quantity spin box is disabled (fixed to 1), so no need for valueChanged connection
        self.invoice_amount_spin.valueChanged.connect(self._recalculate_invoice_totals)  # type: ignore[arg-type]
        self.invoice_buyer_name_input.textEdited.connect(self._on_invoice_buyer_name_changed)  # type: ignore[arg-type]
        self.invoice_chassis_input.textEdited.connect(self._on_invoice_chassis_changed)  # type: ignore[arg-type]
        self.invoice_buyer_father_input.textChanged.connect(self._on_invoice_father_name_changed)  # type: ignore[arg-type]
        self.invoice_buyer_phone_input.textChanged.connect(self._on_invoice_cell_changed)  # type: ignore[arg-type]
        self.invoice_buyer_cnic_input.textChanged.connect(self._on_invoice_cnic_changed)  # type: ignore[arg-type]

        # ENTER KEY NAVIGATION (CNIC to Engine Number)
        def setup_enter_nav(widget: QWidget):
            if isinstance(widget, QLineEdit):
                widget.returnPressed.connect(self.focusNextChild)
            elif isinstance(widget, QComboBox):
                # QComboBox needs a custom filter or event override to handle Enter
                widget.installEventFilter(self)

        for widget in [
            self.invoice_buyer_cnic_input,
            self.invoice_buyer_ntn_input,
            self.invoice_buyer_name_input,
            self.invoice_buyer_father_input,
            self.invoice_buyer_phone_input,
            self.invoice_buyer_address_input,
            self.invoice_model_combo,
            self.invoice_color_combo,
            self.invoice_payment_mode_combo,
            self.invoice_chassis_input,
            self.invoice_engine_input,
        ]:
            setup_enter_nav(widget)

        # Trigger data lookup when Enter is pressed on Chassis input
        self.invoice_chassis_input.returnPressed.connect(lambda: self._on_chassis_selected(self.invoice_chassis_input.text()))

        # Engine Number triggers submission to FBR when Enter is pressed
        try:
            self.invoice_engine_input.returnPressed.disconnect()
        except:
            pass
        self.invoice_engine_input.returnPressed.connect(self._submit_invoice)  # type: ignore[arg-type]

        # Set explicit Tab Order for the entire invoice form (Visual top-to-bottom, left-to-right)
        self.setTabOrder(self.invoice_buyer_cnic_input, self.invoice_buyer_ntn_input)
        self.setTabOrder(self.invoice_buyer_ntn_input, self.invoice_buyer_name_input)
        self.setTabOrder(self.invoice_buyer_name_input, self.invoice_buyer_father_input)
        self.setTabOrder(self.invoice_buyer_father_input, self.invoice_buyer_phone_input)
        self.setTabOrder(self.invoice_buyer_phone_input, self.invoice_buyer_address_input)
        self.setTabOrder(self.invoice_buyer_address_input, self.invoice_model_combo)
        self.setTabOrder(self.invoice_model_combo, self.invoice_color_combo)
        # Move from Color (Row 1 Right) to Chassis (Row 2 Left)
        self.setTabOrder(self.invoice_color_combo, self.invoice_chassis_input)
        self.setTabOrder(self.invoice_chassis_input, self.invoice_engine_input)
        # Move from Engine (Row 2 Right) to Payment Mode (Row 3 Left)
        self.setTabOrder(self.invoice_engine_input, self.invoice_payment_mode_combo)
        self.setTabOrder(self.invoice_payment_mode_combo, self.invoice_quantity_spin)
        # Pricing fields were previously skipped entirely - reachable only
        # by mouse click for a manual override. Pure tab-order metadata;
        # no change to any value/default/computation.
        self.setTabOrder(self.invoice_quantity_spin, self.invoice_amount_spin)
        self.setTabOrder(self.invoice_amount_spin, self.invoice_tax_spin)
        self.setTabOrder(self.invoice_tax_spin, self.invoice_further_tax_spin)
        self.setTabOrder(self.invoice_further_tax_spin, self.invoice_total_spin)
        self.setTabOrder(self.invoice_total_spin, self.invoice_submit_btn)

        self._invoice_current_price = None
        self._load_invoice_models()
        self._generate_invoice_number()

        # Set initial environment badge
        active_env = settings_service.get_active_environment()
        self.invoice_env_value_label.setText(active_env.upper())
        color = "#d9700f" if active_env.upper() == "SANDBOX" else "#17934d"
        self.invoice_env_badge.setStyleSheet(invoice_style.env_badge_qss(color))

        # --- Inline validation -------------------------------------------------------
        # Presentation of the SAME rules this form always enforced (same regexes and
        # messages as _validate_invoice_form / _check_invoice_form_completeness):
        # red field + short message, a summary banner, errors only after you leave a
        # field. It never enables/disables anything - Submit gating is unchanged.
        validation_banner = form_validation.ValidationBanner()
        container_layout.insertWidget(0, validation_banner)
        self._invoice_validation = form_validation.FormValidator(
            self, scroll_area=self.invoice_scroll_area, banner=validation_banner)
        _v = self._invoice_validation
        _req = form_validation.required
        _v.add_line_edit(self.invoice_buyer_cnic_input, "CNIC", form_validation.cnic_rule)
        _v.add_line_edit(self.invoice_buyer_ntn_input, "NTN", form_validation.ntn_rule, form_validation.ntn_note)
        _v.add_line_edit(self.invoice_buyer_name_input, "Buyer Name", form_validation.person_name_rule("Buyer name"))
        _v.add_line_edit(self.invoice_buyer_father_input, "Father Name", form_validation.person_name_rule("Father name"))
        _v.add_line_edit(self.invoice_buyer_phone_input, "Cell (Phone)", form_validation.phone_rule)
        _v.add_line_edit(self.invoice_buyer_address_input, "Address", form_validation.address_rule)
        _v.add_combo(self.invoice_model_combo, "Model", _req("Model is required."))
        _v.add_combo(self.invoice_color_combo, "Color", _req("Color is required."))
        _v.add_line_edit(self.invoice_chassis_input, "Chassis Number", form_validation.machine_number_rule("Chassis number"))
        _v.add_line_edit(self.invoice_engine_input, "Engine Number", form_validation.machine_number_rule("Engine number"))
        _v.add_line_edit(
            self.invoice_ref_usin_input, "Reference USIN",
            lambda text: form_validation.reference_usin_rule(self.invoice_type_combo.currentText(), text),
        )
        _v.add_spin(self.invoice_amount_spin, "Amount (Excl. Tax)", form_validation.amount_rule)
        self.invoice_type_combo.currentTextChanged.connect(self._on_invoice_type_changed)
        self.invoice_ref_usin_input.textChanged.connect(self._check_invoice_form_completeness)
        _v.changed.connect(self._update_invoice_submit_tooltip)
        self._update_invoice_submit_tooltip()

        return page

    def _update_invoice_submit_tooltip(self) -> None:
        """The disabled Submit button explains what is still needed."""
        validation = getattr(self, "_invoice_validation", None)
        if validation is not None and hasattr(self, "invoice_submit_btn"):
            self.invoice_submit_btn.setToolTip(validation.summary_tooltip())

    def _show_inline_validation(self, errors: list) -> list:
        """Paint field errors on the form. Each item is (widget, message), or a
        bare message when it has no field (the invoice number, the PCT code).
        Returns the messages that still need the dialog."""
        validation = getattr(self, "_invoice_validation", None)
        unmapped: list[str] = []
        mapped: list[tuple] = []
        for item in errors:
            if isinstance(item, tuple):
                widget, err = item
            else:
                widget, err = None, item
            if widget is None:
                unmapped.append(err)
            else:
                mapped.append((widget, err))
        if validation is None:
            return [err if isinstance(err, str) else err[1] for err in errors]
        if mapped:
            validation.reveal_all(focus_first=False)
            for widget, err in mapped:
                if widget is getattr(self, "invoice_ref_usin_input", None):
                    toggle = getattr(self, "invoice_fbr_advanced_toggle", None)
                    if toggle is not None:
                        toggle.setChecked(True)
                validation.show_error(widget, err)
            validation.focus_first_invalid()
        return unmapped

    def _create_settings_page(self) -> QWidget:
        """Dashboard-style settings page with category launchers."""
        page = QScrollArea(self)
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background-color: transparent;")
        page.setWidget(scroll_content)

        root_layout = QVBoxLayout(scroll_content)
        root_layout.setContentsMargins(40, 40, 40, 40)
        root_layout.setSpacing(30)

        header_layout = QHBoxLayout()
        header = QLabel("Settings Dashboard")
        header.setObjectName("pageHeader")
        header.setStyleSheet("font-size: 28px; color: #2c3e50; font-weight: bold;")
        header_layout.addWidget(header)
        header_layout.addStretch(1)
        root_layout.addLayout(header_layout)

        api_card = QFrame()
        api_card.setObjectName("formGroup")
        api_card.setStyleSheet("""
            QFrame#formGroup {
                background-color: white;
                border: 1px solid #dfe6e9;
                border-radius: 14px;
                padding: 22px;
            }
        """)
        api_layout = QVBoxLayout(api_card)
        api_layout.setSpacing(14)

        api_title_row = QHBoxLayout()
        api_title = QLabel("Persistent API Server")
        api_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
        api_title_row.addWidget(api_title)

        self.api_server_status_badge = QLabel("Checking")
        self.api_server_status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.api_server_status_badge.setMinimumWidth(96)
        self.api_server_status_badge.setStyleSheet(
            "background-color: #f39c12; color: white; font-weight: bold; "
            "border-radius: 12px; padding: 6px 12px;"
        )
        api_title_row.addWidget(self.api_server_status_badge)
        api_title_row.addStretch(1)
        api_layout.addLayout(api_title_row)

        api_desc = QLabel(
            "Launch the FastAPI server as a detached background process. "
            "It will stay active independently of this application and automatically "
            "recover if the server process exits unexpectedly."
        )
        api_desc.setWordWrap(True)
        api_desc.setStyleSheet("color: #5f6b77; font-size: 13px;")
        api_layout.addWidget(api_desc)

        self.api_server_status_label = QLabel("Checking API server status...")
        self.api_server_status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #2c3e50;")
        api_layout.addWidget(self.api_server_status_label)

        self.api_server_detail_label = QLabel("URL: http://127.0.0.1:8000/docs")
        self.api_server_detail_label.setWordWrap(True)
        self.api_server_detail_label.setStyleSheet("font-size: 13px; color: #7f8c8d;")
        api_layout.addWidget(self.api_server_detail_label)

        api_actions = QHBoxLayout()
        self.api_server_launch_button = QPushButton("Launch API Server")
        self.api_server_launch_button.setMinimumHeight(42)
        self.api_server_launch_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.api_server_launch_button.setStyleSheet("""
            QPushButton {
                background-color: #2d8cff;
                color: white;
                border: none;
                border-radius: 10px;
                padding: 10px 18px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1f78e0;
            }
            QPushButton:disabled {
                background-color: #b9c3cf;
            }
        """)
        self.api_server_launch_button.clicked.connect(self._start_api_server_from_settings)
        api_actions.addWidget(self.api_server_launch_button)

        self.api_server_stop_button = QPushButton("API Server Stopped")
        self.api_server_stop_button.setMinimumHeight(42)
        self.api_server_stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.api_server_stop_button.setStyleSheet("""
            QPushButton {
                background-color: #bdc3c7;
                color: white;
                border: none;
                border-radius: 10px;
                padding: 10px 18px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #a7b0b5;
            }
            QPushButton:disabled {
                background-color: #d7dde2;
                color: #7f8c8d;
            }
        """)
        self.api_server_stop_button.clicked.connect(self._stop_api_server_from_settings)
        api_actions.addWidget(self.api_server_stop_button)
        api_actions.addStretch(1)
        api_layout.addLayout(api_actions)

        root_layout.addWidget(api_card)

        # Grid for settings categories
        grid_container = QWidget()
        grid_layout = QGridLayout(grid_container)
        grid_layout.setSpacing(25)
        
        categories = [
            ("Security & FBR API", "🔒", "Configure FBR credentials, tokens, and environments.", self._open_fbr_security),
            ("Business Preferences", "🏢", "Set tax rules, PCT codes, and business identity.", self._open_business_prefs),
            ("Database Connection", "🗄️", "Manage MySQL server, credentials, and connectivity.", self._open_db_settings),
            ("Backup & Maintenance", "💾", "Schedule backups, restore data, and manage storage.", self._open_backup_settings),
            ("System Updates", "🔄", "Check for software updates and view version info.", self._open_app_updates),
            ("SMS & Whatsapp Features", "💬", "Configure SMS gateways, WhatsApp, and bulk campaigns.", self._open_sms_settings),
            ("Address Shortcodes", "⌨️", "Manage address shortcuts for faster data entry.", self._open_address_shortcodes),
            ("Urdu Font", "ا", "Enable Urdu Noori Nastaleeq font for Urdu text entry.", self._open_urdu_font_settings),
            ("Font Customization", "🔤", "Customize fonts and sizes for UI and sidebar (accessibility).", self._open_font_customization),
        ]

        # My Account (change own password) is available to every logged-in
        # user - Admin and Staff alike - unlike Company Information/Staff
        # Accounts below, which are Admin-only.
        if auth_session.is_logged_in():
            categories.append(("My Account", "🔑", "Change your own login password.", self._open_change_password))

        # Company Management and Staff Accounts are implicit Admin-only
        # capabilities - never grantable to Staff via STAFF_MODULES, and
        # hidden here regardless of whether a Staff account has been given
        # the general "settings" module permission.
        if auth_session.is_admin() or not auth_session.is_logged_in():
            categories.append(("Company Information", "🏬", "View and edit your company's own profile.", self._open_company_management))
            categories.append(("Staff Accounts", "🧑‍💼", "Create Staff accounts and manage their module permissions.", self._open_staff_management))

        for i, (title, icon, desc, callback) in enumerate(categories):
            card = QFrame()
            card.setObjectName("formGroup")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setMinimumHeight(160)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            card.setStyleSheet("""
                QFrame#formGroup {
                    background-color: white;
                    border: 1px solid #e0e0e0;
                    border-radius: 12px;
                    padding: 20px;
                }
                QFrame#formGroup:hover {
                    border: 1px solid #3498db;
                    background-color: #f8fbff;
                }
            """)
            
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(20, 20, 20, 20)
            card_layout.setSpacing(8)
            
            icon_lbl = QLabel(icon)
            icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            icon_lbl.setStyleSheet("font-size: 36px; margin-bottom: 5px;")
            card_layout.addWidget(icon_lbl)
            
            title_lbl = QLabel(title)
            title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
            card_layout.addWidget(title_lbl)
            
            desc_lbl = QLabel(desc)
            desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            desc_lbl.setWordWrap(True)
            desc_lbl.setStyleSheet("color: #7f8c8d; font-size: 13px; margin-top: 5px;")
            card_layout.addWidget(desc_lbl)
            
            card_layout.addStretch(1)

            # Wrap the callback so exceptions are surfaced (not swallowed silently in pythonw.exe)
            def _safe_open(cb=callback, _title=title):
                try:
                    cb()
                except Exception as _err:
                    logger.error(f"Failed to open settings dialog '{_title}': {_err}", exc_info=True)
                    try:
                        from PyQt6.QtWidgets import QMessageBox
                        QMessageBox.critical(
                            card,
                            "Settings Error",
                            f"Could not open '{_title}' dialog.\n\n"
                            f"Error: {type(_err).__name__}: {_err}\n\n"
                            "Check application logs for full traceback."
                        )
                    except Exception:
                        pass

            # Make card AND all its visible children (icon, title, description labels)
            # clickable using the EXACT same event-filter pattern used by the Ledger
            # credit-card card (line ~8600): callback fires, event filter returns True.
            from PyQt6.QtCore import QObject, QEvent

            class _SettingsCardClickFilter(QObject):
                def __init__(self, target_callback):
                    super().__init__()
                    self._target_cb = target_callback

                def eventFilter(self, obj, event):
                    if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                        from PyQt6.QtCore import QTimer
                        QTimer.singleShot(0, self._target_cb)
                        return True
                    return super().eventFilter(obj, event)

            _click_filter = _SettingsCardClickFilter(_safe_open)
            card.installEventFilter(_click_filter)
            icon_lbl.installEventFilter(_click_filter)
            title_lbl.installEventFilter(_click_filter)
            desc_lbl.installEventFilter(_click_filter)

            # IMPORTANT: keep the filter on MainWindow instance attributes so it's never GC'd.
            # The working CreditCardClickFilter pattern stores on self._xxx (see ledger page).
            if not hasattr(self, "_settings_card_click_filters"):
                self._settings_card_click_filters = []
            self._settings_card_click_filters.append(_click_filter)
            
            grid_layout.addWidget(card, i // 3, i % 3)

        root_layout.addWidget(grid_container)
        root_layout.addStretch(1)
        self._refresh_api_server_status()

        return page

    def _refresh_api_server_status(self) -> None:
        if not self.api_server_status_label or not self.api_server_detail_label or not self.api_server_status_badge:
            return

        try:
            status = get_api_server_status()
        except Exception as e:
            logger.error(f"Failed to fetch API server status: {e}", exc_info=True)
            status = {
                "running": False,
                "state": "stopped",
                "message": f"Unable to read API server status: {e}",
                "docs_url": "http://127.0.0.1:8000/docs",
                "log_file": "",
            }

        state = status.get("state", "stopped")
        message = status.get("message", "API server is not running.")
        docs_url = status.get("docs_url", "http://127.0.0.1:8000/docs")
        log_file = status.get("log_file", "")

        if state == "running":
            badge_text = "Running"
            badge_style = "background-color: #27ae60; color: white; font-weight: bold; border-radius: 12px; padding: 6px 12px;"
            detail_text = f"{message} Docs: {docs_url}"
        elif state in {"starting", "restart_scheduled"}:
            badge_text = "Starting"
            badge_style = "background-color: #f39c12; color: white; font-weight: bold; border-radius: 12px; padding: 6px 12px;"
            detail_text = message
            if log_file:
                detail_text = f"{detail_text} Log: {log_file}"
        elif state == "stopping":
            badge_text = "Stopping"
            badge_style = "background-color: #e67e22; color: white; font-weight: bold; border-radius: 12px; padding: 6px 12px;"
            detail_text = message
            if log_file:
                detail_text = f"{detail_text} Log: {log_file}"
        else:
            badge_text = "Stopped"
            badge_style = "background-color: #c0392b; color: white; font-weight: bold; border-radius: 12px; padding: 6px 12px;"
            detail_text = f"{message} Launch it to make Swagger available at {docs_url}"

        self.api_server_status_badge.setText(badge_text)
        self.api_server_status_badge.setStyleSheet(badge_style)
        self.api_server_status_label.setText(message)
        self.api_server_detail_label.setText(detail_text)

        if self.api_server_launch_button:
            button_busy = self._api_server_launch_in_progress or self._api_server_stop_in_progress or state in {"starting", "restart_scheduled", "stopping"}
            self.api_server_launch_button.setEnabled(not button_busy and not bool(status.get("running")))
            if state == "running":
                self.api_server_launch_button.setText("API Server Running")
            elif button_busy:
                self.api_server_launch_button.setText("Starting API Server..." if state != "stopping" else "Start Disabled During Stop")
            else:
                self.api_server_launch_button.setText("Launch API Server")

        if self.api_server_stop_button:
            stop_enabled = not self._api_server_launch_in_progress and not self._api_server_stop_in_progress and bool(status.get("running"))
            self.api_server_stop_button.setEnabled(stop_enabled)
            if state == "running":
                self.api_server_stop_button.setText("Stop API Server")
                self.api_server_stop_button.setStyleSheet("""
                    QPushButton {
                        background-color: #e74c3c;
                        color: white;
                        border: none;
                        border-radius: 10px;
                        padding: 10px 18px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background-color: #d63d2d;
                    }
                    QPushButton:disabled {
                        background-color: #d7dde2;
                        color: #7f8c8d;
                    }
                """)
            elif state == "stopping" or self._api_server_stop_in_progress:
                self.api_server_stop_button.setText("Stopping API Server...")
                self.api_server_stop_button.setStyleSheet("""
                    QPushButton {
                        background-color: #f39c12;
                        color: white;
                        border: none;
                        border-radius: 10px;
                        padding: 10px 18px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background-color: #e08f10;
                    }
                    QPushButton:disabled {
                        background-color: #f5c97d;
                        color: white;
                    }
                """)
            else:
                self.api_server_stop_button.setText("API Server Stopped")
                self.api_server_stop_button.setStyleSheet("""
                    QPushButton {
                        background-color: #95a5a6;
                        color: white;
                        border: none;
                        border-radius: 10px;
                        padding: 10px 18px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background-color: #869596;
                    }
                    QPushButton:disabled {
                        background-color: #d7dde2;
                        color: #7f8c8d;
                    }
                """)

        if status.get("running"):
            self._api_server_launch_in_progress = False
        if not status.get("running") or state == "stopped":
            self._api_server_stop_in_progress = False

    def _start_api_server_from_settings(self) -> None:
        if self._api_server_launch_in_progress:
            return

        self._api_server_launch_in_progress = True
        self._refresh_api_server_status()

        try:
            result = start_api_server()
            self._refresh_api_server_status()

            if result.get("already_running"):
                QMessageBox.information(self, "API Server", result.get("message", "API server is already running."))
                self._api_server_launch_in_progress = False
                self._refresh_api_server_status()
                return

            if not result.get("started"):
                self._api_server_launch_in_progress = False
                self._refresh_api_server_status()
                QMessageBox.warning(self, "API Server", result.get("message", "Failed to launch the API server."))
                return

            QMessageBox.information(
                self,
                "API Server",
                (
                    "API server launch has been requested successfully.\n\n"
                    "It will keep running in the background even after this application closes."
                ),
            )
            QTimer.singleShot(2000, self._refresh_api_server_status)
            QTimer.singleShot(5000, self._refresh_api_server_status)
        except Exception as e:
            logger.error(f"Failed to start API server from settings: {e}", exc_info=True)
            self._api_server_launch_in_progress = False
            self._refresh_api_server_status()
            QMessageBox.critical(self, "API Server", f"Failed to launch the API server:\n{e}")

    def _collect_unsaved_text_edits(self) -> list[str]:
        labels: list[str] = []

        for line_edit in self.findChildren(QLineEdit):
            if not line_edit.isVisibleTo(self) or line_edit.isReadOnly() or not line_edit.isModified():
                continue
            label = (line_edit.placeholderText() or line_edit.objectName() or "Edited text field").strip()
            labels.append(label)

        for text_edit in self.findChildren(QTextEdit):
            if not text_edit.isVisibleTo(self) or text_edit.isReadOnly():
                continue
            if text_edit.document().isModified():
                label = (text_edit.placeholderText() or text_edit.objectName() or "Edited text area").strip()
                labels.append(label)

        for text_edit in self.findChildren(QPlainTextEdit):
            if not text_edit.isVisibleTo(self) or text_edit.isReadOnly():
                continue
            if text_edit.document().isModified():
                label = (text_edit.placeholderText() or text_edit.objectName() or "Edited text area").strip()
                labels.append(label)

        deduped: list[str] = []
        for label in labels:
            if label not in deduped:
                deduped.append(label)
        return deduped[:6]

    def _confirm_api_server_stop(self) -> bool:
        unsaved_labels = self._collect_unsaved_text_edits()
        if unsaved_labels:
            details = "\n".join(f"- {label}" for label in unsaved_labels)
            if len(unsaved_labels) == 6:
                details += "\n- Additional edited fields may also be pending."

            reply = QMessageBox.question(
                self,
                "Unsaved Work Detected",
                (
                    "Some visible text fields appear to have unsaved edits.\n\n"
                    f"{details}\n\n"
                    "Stopping the API server will gracefully close active API connections, "
                    "but these edits in the application will still remain unsaved.\n\n"
                    "Do you want to stop the API server anyway?"
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            return reply == QMessageBox.StandardButton.Yes

        reply = QMessageBox.question(
            self,
            "Stop API Server",
            (
                "This will gracefully stop the background API server, close active API connections, "
                "and update the application to the stopped state.\n\n"
                "Do you want to continue?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _stop_api_server_from_settings(self) -> None:
        if self._api_server_stop_in_progress:
            return

        if not self._confirm_api_server_stop():
            return

        self._api_server_stop_in_progress = True
        self._refresh_api_server_status()

        try:
            result = stop_api_server()
            self._refresh_api_server_status()

            if result.get("already_stopped"):
                self._api_server_stop_in_progress = False
                self._refresh_api_server_status()
                QMessageBox.information(self, "API Server", result.get("message", "API server is already stopped."))
                return

            if not result.get("stopped"):
                self._api_server_stop_in_progress = False
                self._refresh_api_server_status()
                QMessageBox.warning(self, "API Server", result.get("message", "Failed to stop the API server cleanly."))
                return

            self._api_server_stop_in_progress = False
            self._refresh_api_server_status()
            QMessageBox.information(
                self,
                "API Server",
                "API server stopped successfully. The background API service is now offline.",
            )
            QTimer.singleShot(1500, self._refresh_api_server_status)
        except Exception as e:
            logger.error(f"Failed to stop API server from settings: {e}", exc_info=True)
            self._api_server_stop_in_progress = False
            self._refresh_api_server_status()
            QMessageBox.critical(self, "API Server", f"Failed to stop the API server:\n{e}")

    def _create_portal_accounts_page(self) -> QWidget:
        from app.qt_ui.portal_account_page import PortalAccountPage
        return PortalAccountPage(self)

    def _create_spare_parts_page(self) -> QWidget:
        """The one integration point for the fully independent Spare Parts
        module (spare_parts/ at the repo root - its own package, own
        sp_-prefixed tables, no imports from this app). Deleting that
        folder and removing this method plus its _add_page/nav_icons/
        menu_groups entries below is the complete, clean removal path -
        see spare_parts/__init__.py. The import is deliberately lazy and
        wrapped so a missing/broken spare_parts/ only disables this one
        page instead of preventing the whole app from starting."""
        try:
            from spare_parts.ui.main_widget import SparePartsModuleWidget
            return SparePartsModuleWidget(self)
        except Exception as e:
            logger.error(f"Spare Parts module failed to load: {e}", exc_info=True)
            placeholder = QWidget(self)
            placeholder_layout = QVBoxLayout(placeholder)
            placeholder_label = QLabel("Spare Parts module is unavailable.\nSee logs for details.")
            placeholder_label.setStyleSheet("color: #e74c3c; padding: 40px; font-size: 14px;")
            placeholder_layout.addWidget(placeholder_label)
            return placeholder

    def _open_fbr_security(self):
        dialog = FBRSecurityDialog(self)
        dialog.exec()

    def _open_business_prefs(self):
        dialog = BusinessPreferencesDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._active_fbr_settings_snapshot = settings_service.get_active_settings()
            self._update_app_branding(self._get_active_branding_name())

    def _open_db_settings(self):
        dialog = DatabaseSettingsDialog(self)
        dialog.exec()

    def _open_backup_settings(self):
        dialog = BackupSettingsDialog(self)
        dialog.exec()

    def _open_app_updates(self):
        dialog = AppUpdatesDialog(self)
        dialog.exec()

    def _open_sms_settings(self):
        dialog = SMSConfigDialog(self)
        dialog.exec()

    def _open_address_shortcodes(self):
        dialog = AddressShortcodeDialog(self)
        dialog.exec()

    def _open_urdu_font_settings(self):
        dialog = UrduFontDialog(self)
        dialog.exec()

    def _open_font_customization(self):
        dialog = FontCustomizationDialog(self)
        dialog.exec()

    def _open_company_management(self):
        dialog = CompanyManagementDialog(self)
        dialog.exec()
        self._update_app_branding(self._get_active_branding_name())

    def _open_staff_management(self):
        dialog = StaffManagementDialog(self)
        dialog.exec()

    def _open_change_password(self):
        dialog = ChangePasswordDialog(self)
        dialog.exec()

    def _on_logout_clicked(self):
        if QMessageBox.question(
            self, "Log Out",
            f"Log out of {auth_session.current_full_name()}'s account?"
        ) != QMessageBox.StandardButton.Yes:
            return
        # Simplest robust way to return to a clean login screen: restart the
        # whole process rather than tearing down this window's many
        # background threads/timers in place. auth_session is in-memory
        # only, so the new process starts logged out, exactly as on a fresh
        # launch.
        import sys
        from PyQt6.QtCore import QProcess
        QProcess.startDetached(sys.executable, sys.argv)
        self._exit_confirmed = True
        QApplication.instance().quit()

    def _get_active_branding_name(self) -> str:
        """The Company's name drives the window title/sidebar branding.
        Falls back to the FBR "Business Name" setting (Business
        Preferences) only if no company is configured yet, e.g. a fresh
        install."""
        try:
            company = settings_service.get_company()
        except Exception as e:
            logger.warning(f"Failed to resolve company for branding: {e}")
            company = None
        if company and company.get("name"):
            return company["name"]
        snapshot = getattr(self, "_active_fbr_settings_snapshot", {}) or {}
        return snapshot.get("business_name", "Ehsan Trader")

    def _update_app_branding(self, business_name: str) -> None:
        """Dynamically update window title, sidebar, and dashboard welcome
        banner branding."""
        self.setWindowTitle(f"{business_name} FBR System")
        if hasattr(self, "ribbon_brand_mark"):
            self.ribbon_brand_mark.setToolTip(business_name)
        if hasattr(self, "sidebar_brand_mark"):
            self.sidebar_brand_mark.setToolTip(business_name)
        if hasattr(self, "nav_header_label"):
            self.nav_header_label.setText(business_name.upper())
        if hasattr(self, "welcome_title_label"):
            self.welcome_title_label.setText(f"Welcome back to {business_name} FBR System")

    def _create_welcome_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("welcomePage")
        page.setStyleSheet("QWidget#welcomePage { background-color: #f3f5f8; }")

        main_layout = QVBoxLayout(page)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = PanScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background-color: transparent;")
        layout = QVBoxLayout(scroll_content)
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setSpacing(22)

        banner = QFrame()
        banner.setObjectName("welcomeBanner")
        banner.setStyleSheet("""
            QFrame#welcomeBanner {
                background-color: #122033;
                border: none;
                border-radius: 16px;
            }
        """)
        banner_row = QHBoxLayout(banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        banner_row.setSpacing(0)
        rail = QFrame()
        rail.setFixedWidth(7)
        rail.setStyleSheet(
            "background-color: #c4a36a; border: none;"
            "border-top-left-radius: 16px; border-bottom-left-radius: 16px;"
        )
        banner_row.addWidget(rail)
        banner_body = QWidget()
        banner_body.setStyleSheet("background: transparent;")
        banner_layout = QVBoxLayout(banner_body)
        banner_layout.setContentsMargins(28, 26, 32, 26)
        banner_layout.setSpacing(8)

        title = QLabel(f"Welcome back to {self.windowTitle()}")
        title.setStyleSheet("""
            color: #f6f1e7;
            font-family: Georgia;
            font-size: 26px;
            font-weight: 600;
            background: transparent;
            border: none;
        """)
        title.setWordWrap(True)
        # Kept so a company change still rewrites this line.
        self.welcome_title_label = title

        subtitle = QLabel("Invoices, stock, and FBR submissions for this desk.")
        subtitle.setStyleSheet("""
            color: #c5d0dc;
            font-size: 14px;
            background: transparent;
            border: none;
        """)
        subtitle.setWordWrap(True)
        banner_layout.addWidget(title)
        banner_layout.addWidget(subtitle)
        banner_row.addWidget(banner_body, 1)
        layout.addWidget(banner)

        actions_header = QLabel("Open")
        actions_header.setStyleSheet(
            "font-size: 15px; font-weight: 600; color: #122033; background: transparent;"
        )
        layout.addWidget(actions_header)

        actions_container = QWidget()
        actions_container.setStyleSheet("background: transparent;")
        actions_grid = QGridLayout(actions_container)
        actions_grid.setContentsMargins(0, 0, 0, 0)
        actions_grid.setSpacing(16)
        actions_grid.addWidget(self._create_action_card("fa5s.file-alt", "Create Invoice", "Start a new tax invoice", "invoice"), 0, 0)
        actions_grid.addWidget(self._create_action_card("fa5s.motorcycle", "Inventory", "Frames in stock", "inventory"), 0, 1)
        actions_grid.addWidget(self._create_action_card("fa5s.chart-line", "Sales Reports", "Invoices sent to FBR", "reports"), 0, 2)
        actions_grid.addWidget(self._create_action_card("fa5s.cog", "Settings", "Business and connection", "settings"), 0, 3)
        for i in range(4):
            actions_grid.setColumnStretch(i, 1)
        layout.addWidget(actions_container)

        stats_header = QLabel("At a glance")
        stats_header.setStyleSheet(
            "font-size: 15px; font-weight: 600; color: #122033; background: transparent;"
        )
        layout.addWidget(stats_header)

        stats_container = QWidget()
        stats_container.setStyleSheet("background: transparent;")
        stats_grid = QGridLayout(stats_container)
        stats_grid.setContentsMargins(0, 0, 0, 0)
        stats_grid.setSpacing(16)
        self.welcome_total_invoices_lbl = QLabel("0")
        stats_grid.addWidget(self._create_stat_widget("Total invoices", self.welcome_total_invoices_lbl), 0, 0)
        self.welcome_fbr_synced_lbl = QLabel("0")
        stats_grid.addWidget(self._create_stat_widget("FBR synced", self.welcome_fbr_synced_lbl), 0, 1)
        self.welcome_pending_sync_lbl = QLabel("0")
        stats_grid.addWidget(self._create_stat_widget("Pending sync", self.welcome_pending_sync_lbl), 0, 2)
        for i in range(3):
            stats_grid.setColumnStretch(i, 1)
        layout.addWidget(stats_container)

        info_frame = QFrame()
        info_frame.setObjectName("welcomeStatus")
        info_frame.setStyleSheet("""
            QFrame#welcomeStatus {
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 12px;
            }
        """)
        info_layout = QHBoxLayout(info_frame)
        info_layout.setContentsMargins(18, 12, 18, 12)
        status_dot = QLabel("●")
        status_dot.setStyleSheet("color: #c4a36a; font-size: 10px; background: transparent; border: none;")
        active_env = settings_service.get_active_environment()
        status_text = QLabel(f"Online  ·  {active_env}")
        status_text.setStyleSheet("color: #1a2433; font-size: 13px; background: transparent; border: none;")
        info_layout.addWidget(status_dot)
        info_layout.addWidget(status_text)
        info_layout.addStretch()
        layout.addWidget(info_frame)
        layout.addStretch()

        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll)
        return page

    def _create_action_card(self, icon_name: str, title: str, desc: str, page_key: str) -> QFrame:
        from app.qt_ui.icons import icon as load_icon

        card = QFrame()
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setFixedHeight(168)
        card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 14px;
            }
            QFrame:hover {
                border: 1px solid #c4a36a;
                background-color: #fbf8f2;
            }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 20, 18, 18)
        layout.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(load_icon(icon_name, "#122033").pixmap(26, 26))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            "font-size: 15px; font-weight: 600; color: #122033; border: none; background: transparent;"
        )
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        desc_lbl = QLabel(desc)
        desc_lbl.setStyleSheet(
            "font-size: 12px; color: #5c6b7a; border: none; background: transparent;"
        )
        desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_lbl.setWordWrap(True)
        desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout.addWidget(icon_lbl)
        layout.addWidget(title_lbl)
        layout.addWidget(desc_lbl)
        card.installEventFilter(_ClickableFilter(card, self._select_page, page_key))
        return card

    def _create_stat_widget(self, title: str, val_lbl: QLabel) -> QFrame:
        card = QFrame()
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setFixedHeight(118)
        card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 14px;
            }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)
        rule = QFrame()
        rule.setFixedSize(28, 3)
        rule.setStyleSheet("background-color: #c4a36a; border: none; border-radius: 1px;")
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            "color: #5c6b7a; font-size: 13px; font-weight: 600; border: none; background: transparent;"
        )
        val_lbl.setStyleSheet(
            "color: #122033; font-size: 28px; font-weight: 600; border: none; background: transparent;"
        )
        layout.addWidget(rule)
        layout.addWidget(title_lbl)
        layout.addWidget(val_lbl)
        return card

    def _refresh_welcome_stats(self) -> None:
        """Update statistics on the welcome page."""
        if not hasattr(self, "welcome_total_invoices_lbl"):
            return
            
        db = SessionLocal()
        try:
            # Show all-time statistics (matching dashboard) instead of today only
            total = db.query(Invoice).count()
            synced = db.query(Invoice).filter(Invoice.fbr_invoice_number != None).count()
            pending = db.query(Invoice).filter(
                Invoice.fbr_invoice_number == None,
                Invoice.sync_status != "FAILED"
            ).count()
            
            self.welcome_total_invoices_lbl.setText(str(total))
            self.welcome_fbr_synced_lbl.setText(str(synced))
            self.welcome_pending_sync_lbl.setText(str(pending))
            
        except Exception as e:
            logger.error(f"Error refreshing welcome stats: {e}")
        finally:
            db.close()

    def _create_sms_page(self) -> QWidget:
        """Creates the SMS management page with tabs for Config and Bulk SMS."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Tab Header Container
        tab_header = QWidget()
        tab_header.setStyleSheet("background-color: white; border-bottom: 1px solid #dee2e6;")
        tab_header_layout = QHBoxLayout(tab_header)
        tab_header_layout.setContentsMargins(30, 0, 30, 0)
        tab_header_layout.setSpacing(0)

        self.sms_tab_stack = QStackedWidget()
        
        def create_tab_btn(text, target_index):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedSize(150, 50)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    color: #7f8c8d;
                    border: none;
                    border-bottom: 3px solid transparent;
                    font-weight: bold;
                    font-size: 13px;
                }
                QPushButton:hover { color: #2c3e50; }
                QPushButton:checked {
                    color: #3498db;
                    border-bottom: 3px solid #3498db;
                }
            """)
            btn.clicked.connect(lambda: self._on_sms_tab_clicked(btn, target_index))
            return btn

        self.sms_config_tab_btn = create_tab_btn("⚙️ CONFIGURATION", 0)
        self.sms_bulk_tab_btn = create_tab_btn("📤 BULK SMS", 1)
        self.sms_campaigns_tab_btn = create_tab_btn("📋 CAMPAIGNS", 2)
        
        self.sms_tab_group = QButtonGroup(self)
        self.sms_tab_group.addButton(self.sms_config_tab_btn)
        self.sms_tab_group.addButton(self.sms_bulk_tab_btn)
        self.sms_tab_group.addButton(self.sms_campaigns_tab_btn)
        self.sms_config_tab_btn.setChecked(True)

        tab_header_layout.addWidget(self.sms_config_tab_btn)
        tab_header_layout.addWidget(self.sms_bulk_tab_btn)
        tab_header_layout.addWidget(self.sms_campaigns_tab_btn)
        tab_header_layout.addStretch(1)
        
        layout.addWidget(tab_header)
        layout.addWidget(self.sms_tab_stack, 1)

        # Add Sub-pages
        self.sms_tab_stack.addWidget(self._create_sms_config_subpage())
        self.sms_tab_stack.addWidget(self._create_sms_bulk_subpage())
        self.sms_tab_stack.addWidget(self._create_sms_campaigns_subpage())

        return page

    def _on_sms_tab_clicked(self, btn, index):
        self.sms_tab_stack.setCurrentIndex(index)
        if index == 2:
            self._reload_sms_campaigns()
            self._sms_campaigns_timer.start()
        else:
            self._sms_campaigns_timer.stop()

    def _auto_refresh_campaigns(self):
        """Timer-based refresh for the campaigns table."""
        # Only refresh if the Campaigns tab is visible
        if self.sms_tab_stack.currentIndex() == 2:
            self._reload_sms_campaigns()

    def _create_sms_config_subpage(self) -> QWidget:
        """The original SMS configuration UI."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 20, 30, 30)
        layout.setSpacing(20)
        
        # Main Content Scroll Area
        scroll = PanScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setSpacing(20)

        # 1. WiFi Gateway Settings
        wifi_group = QFrame()
        wifi_group.setObjectName("formGroup")
        wifi_group.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        wifi_layout = QVBoxLayout(wifi_group)
        wifi_layout.setContentsMargins(20, 20, 20, 20)
        wifi_layout.setSpacing(15)

        wifi_title = QLabel("SMS Gateway Configuration")
        wifi_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        wifi_layout.addWidget(wifi_title)

        self.sms_enabled_check = QCheckBox("Enable SMS Module")
        self.sms_enabled_check.setStyleSheet("font-weight: bold; color: #2c3e50;")
        wifi_layout.addWidget(self.sms_enabled_check)

        # Gateway Type Switcher
        type_layout = QHBoxLayout()
        type_layout.addWidget(QLabel("Gateway Type:"))
        self.sms_gateway_type = QComboBox()
        self.sms_gateway_type.addItems(["WIFI", "CLOUD"])
        self.sms_gateway_type.currentTextChanged.connect(self._on_gateway_type_changed)
        type_layout.addWidget(self.sms_gateway_type)
        type_layout.addStretch(1)
        wifi_layout.addLayout(type_layout)

        # ----------------- WiFi Specific Fields -----------------
        self.wifi_settings_widget = QWidget()
        wifi_fields_layout = QGridLayout(self.wifi_settings_widget)
        wifi_fields_layout.setContentsMargins(0, 0, 0, 0)
        
        wifi_fields_layout.addWidget(QLabel("Phone IP Address:"), 0, 0)
        self.sms_gateway_ip = QLineEdit()
        self.sms_gateway_ip.setPlaceholderText("e.g. 192.168.1.10")
        wifi_fields_layout.addWidget(self.sms_gateway_ip, 0, 1)

        wifi_fields_layout.addWidget(QLabel("Gateway Port:"), 1, 0)
        self.sms_gateway_port = QLineEdit()
        self.sms_gateway_port.setPlaceholderText("e.g. 8080")
        self.sms_gateway_port.setFixedWidth(100)
        wifi_fields_layout.addWidget(self.sms_gateway_port, 1, 1)

        wifi_fields_layout.addWidget(QLabel("Gateway Username:"), 2, 0)
        self.sms_gateway_username = QLineEdit()
        self.sms_gateway_username.setPlaceholderText("Username for the Gateway App")
        wifi_fields_layout.addWidget(self.sms_gateway_username, 2, 1)

        wifi_fields_layout.addWidget(QLabel("Gateway Password:"), 3, 0)
        self.sms_gateway_password = QLineEdit()
        self.sms_gateway_password.setPlaceholderText("Password for the Gateway App")
        self.sms_gateway_password.setEchoMode(QLineEdit.EchoMode.Password)
        wifi_fields_layout.addWidget(self.sms_gateway_password, 3, 1)

        self.sms_use_https = QCheckBox("Use HTTPS (for public IP/Secured Gateways)")
        wifi_fields_layout.addWidget(self.sms_use_https, 4, 1)
        
        wifi_layout.addWidget(self.wifi_settings_widget)

        # ----------------- Cloud Specific Fields -----------------
        self.cloud_settings_widget = QWidget()
        cloud_fields_layout = QGridLayout(self.cloud_settings_widget)
        cloud_fields_layout.setContentsMargins(0, 0, 0, 0)
        
        cloud_fields_layout.addWidget(QLabel("Cloud API URL:"), 0, 0)
        self.sms_cloud_url = QLineEdit()
        self.sms_cloud_url.setPlaceholderText("https://api.yourgateway.com/v1/send")
        cloud_fields_layout.addWidget(self.sms_cloud_url, 0, 1)

        cloud_fields_layout.addWidget(QLabel("Cloud Username:"), 1, 0)
        self.sms_cloud_username = QLineEdit()
        self.sms_cloud_username.setPlaceholderText("Username for Cloud API")
        cloud_fields_layout.addWidget(self.sms_cloud_username, 1, 1)

        cloud_fields_layout.addWidget(QLabel("Cloud Password:"), 2, 0)
        password_container = QWidget()
        password_layout = QHBoxLayout(password_container)
        password_layout.setContentsMargins(0, 0, 0, 0)
        password_layout.setSpacing(5)
        
        self.sms_cloud_password = QLineEdit()
        self.sms_cloud_password.setPlaceholderText("Password for Cloud API")
        self.sms_cloud_password.setEchoMode(QLineEdit.EchoMode.Password)
        password_layout.addWidget(self.sms_cloud_password)
        
        self.show_cloud_pwd_btn = QPushButton("👁️")
        self.show_cloud_pwd_btn.setCheckable(True)
        self.show_cloud_pwd_btn.setFixedWidth(40)
        self.show_cloud_pwd_btn.setStyleSheet("padding: 5px; background-color: #f1f1f1; border: 1px solid #ced4da; border-radius: 4px;")
        self.show_cloud_pwd_btn.clicked.connect(self._toggle_cloud_password_visibility)
        password_layout.addWidget(self.show_cloud_pwd_btn)
        
        cloud_fields_layout.addWidget(password_container, 2, 1)

        cloud_fields_layout.addWidget(QLabel("API Key / Bearer Token:"), 3, 0)
        self.sms_api_key = QLineEdit()
        self.sms_api_key.setPlaceholderText("Enter API Key or Token if required")
        cloud_fields_layout.addWidget(self.sms_api_key, 3, 1)
        
        wifi_layout.addWidget(self.cloud_settings_widget)

        # ----------------- Common Fields (Bulk Delay) -----------------
        common_layout = QGridLayout()
        common_layout.addWidget(QLabel("Bulk Delay (Seconds):"), 0, 0)
        self.sms_bulk_delay = QSpinBox()
        self.sms_bulk_delay.setRange(1, 120)
        self.sms_bulk_delay.setValue(5)
        self.sms_bulk_delay.setFixedWidth(100)
        common_layout.addWidget(self.sms_bulk_delay, 0, 1)
        
        wifi_layout.addLayout(common_layout)
        
        self.test_conn_btn = QPushButton("🔌 Test Connection")
        self.test_conn_btn.setFixedWidth(150)
        self.test_conn_btn.clicked.connect(self._on_test_sms_connection)
        wifi_layout.addWidget(self.test_conn_btn)

        container_layout.addWidget(wifi_group)

        # 2. SMS Templates
        template_group = QFrame()
        template_group.setObjectName("formGroup")
        template_group.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        template_layout = QVBoxLayout(template_group)
        template_layout.setContentsMargins(20, 20, 20, 20)
        template_layout.setSpacing(15)

        template_title = QLabel("SMS Templates")
        template_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        template_layout.addWidget(template_title)

        # Owner phone number (used for Spare Ledger alerts)
        owner_phone_row = QHBoxLayout()
        owner_phone_row.addWidget(QLabel("Owner Phone (Spare Ledger Alerts):"))
        self.sms_owner_phone = QLineEdit()
        self.sms_owner_phone.setPlaceholderText("03XXXXXXXXX (for Spare Ledger / internal alerts)")
        owner_phone_row.addWidget(self.sms_owner_phone, 1)
        template_layout.addLayout(owner_phone_row)

        template_layout.addSpacing(8)

        # INVOICE MESSAGE TEMPLATE — with enable checkbox
        inv_header = QHBoxLayout()
        inv_header.addWidget(QLabel("INVOICE MESSAGE TEMPLATE"))
        inv_header.addStretch(1)
        self.sms_invoice_enabled = QCheckBox("Enable Invoice SMS")
        self.sms_invoice_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        inv_header.addWidget(self.sms_invoice_enabled)
        template_layout.addLayout(inv_header)

        self.sms_invoice_template = QTextEdit()
        self.sms_invoice_template.setMaximumHeight(80)
        self.sms_invoice_template.setPlaceholderText("Enter message template... (Placeholders: {customer}, {invoice_no})")
        self.sms_invoice_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_invoice_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px;
                line-height: 1.6;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_invoice_template)
        
        template_hint = QLabel("Placeholders: {customer}, {invoice_no}, {amount}, {fbr_id}")
        template_hint.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(template_hint)

        # BOOKING MESSAGE TEMPLATE — with enable checkbox
        template_layout.addSpacing(10)
        bk_header = QHBoxLayout()
        bk_header.addWidget(QLabel("BOOKING MESSAGE TEMPLATE"))
        bk_header.addStretch(1)
        self.sms_booking_enabled = QCheckBox("Enable Booking SMS")
        self.sms_booking_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        bk_header.addWidget(self.sms_booking_enabled)
        template_layout.addLayout(bk_header)

        self.sms_booking_template = QTextEdit()
        self.sms_booking_template.setMaximumHeight(80)
        self.sms_booking_template.setPlaceholderText("Enter message template... (Placeholders: {customer}, {model}, {color}, {booking_no})")
        self.sms_booking_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_booking_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px;
                line-height: 1.6;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_booking_template)
        
        booking_template_hint = QLabel("Placeholders: {customer}, {model}, {color}, {booking_no}, {paid}, {balance}")
        booking_template_hint.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(booking_template_hint)

        # SPARE LEDGER CREDIT MESSAGE TEMPLATE — enable checkbox
        template_layout.addSpacing(10)
        spc_header = QHBoxLayout()
        spc_header.addWidget(QLabel("SPARE LEDGER CREDIT MESSAGE TEMPLATE"))
        spc_header.addStretch(1)
        self.sms_spare_credit_enabled = QCheckBox("Enable Spare Ledger Credit SMS")
        self.sms_spare_credit_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        spc_header.addWidget(self.sms_spare_credit_enabled)
        template_layout.addLayout(spc_header)

        self.sms_spare_credit_template = QTextEdit()
        self.sms_spare_credit_template.setMaximumHeight(80)
        self.sms_spare_credit_template.setPlaceholderText("Placeholders: {amount}, {source}, {reference}, {description}")
        self.sms_spare_credit_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_spare_credit_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_spare_credit_template)
        spc_hint = QLabel("Placeholders: {amount}, {source}, {reference}, {description}, {balance}")
        spc_hint.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(spc_hint)

        # SPARE LEDGER DEBIT/ORDER MESSAGE TEMPLATE — enable checkbox
        template_layout.addSpacing(10)
        spd_header = QHBoxLayout()
        spd_header.addWidget(QLabel("SPARE LEDGER DEBIT/ORDER MESSAGE TEMPLATE"))
        spd_header.addStretch(1)
        self.sms_spare_debit_enabled = QCheckBox("Enable Spare Ledger Debit/Order SMS")
        self.sms_spare_debit_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        spd_header.addWidget(self.sms_spare_debit_enabled)
        template_layout.addLayout(spd_header)

        self.sms_spare_debit_template = QTextEdit()
        self.sms_spare_debit_template.setMaximumHeight(80)
        self.sms_spare_debit_template.setPlaceholderText("Placeholders: {amount}, {source}, {reference}, {description}")
        self.sms_spare_debit_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_spare_debit_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_spare_debit_template)
        spd_hint = QLabel("Placeholders: {amount}, {source}, {reference}, {description}, {balance}")
        spd_hint.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(spd_hint)

        # CREDIT LEDGER (SALE + PAYMENT) MESSAGE TEMPLATES — enable checkbox
        template_layout.addSpacing(10)
        cred_header = QHBoxLayout()
        cred_header.addWidget(QLabel("CREDIT LEDGER MESSAGE TEMPLATES (Sale + Installment)"))
        cred_header.addStretch(1)
        self.sms_credit_sale_payment_enabled = QCheckBox("Enable Credit Sale/Payment SMS")
        self.sms_credit_sale_payment_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        cred_header.addWidget(self.sms_credit_sale_payment_enabled)
        template_layout.addLayout(cred_header)

        template_layout.addWidget(QLabel("Credit Sale SMS Template:"))
        self.sms_credit_sale_template = QTextEdit()
        self.sms_credit_sale_template.setMaximumHeight(80)
        self.sms_credit_sale_template.setPlaceholderText("Placeholders: {customer}, {model}, {chassis}, {credit_price}, {advance}, {balance}")
        self.sms_credit_sale_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_credit_sale_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_credit_sale_template)
        cred_hint1 = QLabel("Placeholders: {customer}, {model}, {chassis}, {credit_price}, {advance}, {balance}")
        cred_hint1.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(cred_hint1)

        template_layout.addSpacing(6)
        template_layout.addWidget(QLabel("Credit Installment Received SMS Template:"))
        self.sms_credit_payment_template = QTextEdit()
        self.sms_credit_payment_template.setMaximumHeight(80)
        self.sms_credit_payment_template.setPlaceholderText("Placeholders: {customer}, {amount}, {penalty}, {discount}, {balance}")
        self.sms_credit_payment_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_credit_payment_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_credit_payment_template)
        cred_hint2 = QLabel("Placeholders: {customer}, {amount}, {penalty}, {discount}, {balance}")
        cred_hint2.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(cred_hint2)

        # FINANCE LEDGER (SALE + INSTALLMENT) MESSAGE TEMPLATES — enable checkbox
        template_layout.addSpacing(10)
        fin_header = QHBoxLayout()
        fin_header.addWidget(QLabel("FINANCE LEDGER MESSAGE TEMPLATES (Account + Installment)"))
        fin_header.addStretch(1)
        self.sms_finance_sale_installment_enabled = QCheckBox("Enable Finance Sale/Installment SMS")
        self.sms_finance_sale_installment_enabled.setStyleSheet("font-weight: bold; color: #16a085;")
        fin_header.addWidget(self.sms_finance_sale_installment_enabled)
        template_layout.addLayout(fin_header)

        template_layout.addWidget(QLabel("Finance Sale SMS Template:"))
        self.sms_finance_sale_template = QTextEdit()
        self.sms_finance_sale_template.setMaximumHeight(80)
        self.sms_finance_sale_template.setPlaceholderText("Placeholders: {customer}, {sale_id}, {model}, {chassis}, {credit_price}, {down}, {balance}")
        self.sms_finance_sale_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_finance_sale_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_finance_sale_template)
        fin_hint1 = QLabel("Placeholders: {customer}, {sale_id}, {model}, {chassis}, {credit_price}, {down}, {balance}")
        fin_hint1.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(fin_hint1)

        template_layout.addSpacing(6)
        template_layout.addWidget(QLabel("Finance Installment Received SMS Template:"))
        self.sms_finance_installment_template = QTextEdit()
        self.sms_finance_installment_template.setMaximumHeight(80)
        self.sms_finance_installment_template.setPlaceholderText("Placeholders: {customer}, {amount}, {sale_id}, {balance}")
        self.sms_finance_installment_template.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.sms_finance_installment_template.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px; line-height: 1.6; padding: 10px;
                border: 1px solid #ced4da; border-radius: 4px;
            }
        """)
        template_layout.addWidget(self.sms_finance_installment_template)
        fin_hint2 = QLabel("Placeholders: {customer}, {amount}, {sale_id}, {balance}")
        fin_hint2.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(fin_hint2)

        container_layout.addWidget(template_group)

        # 3. Test SMS
        test_group = QFrame()
        test_group.setObjectName("formGroup")
        test_group.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        test_layout = QVBoxLayout(test_group)
        test_layout.setContentsMargins(20, 20, 20, 20)
        test_layout.setSpacing(15)

        test_title = QLabel("Test SMS")
        test_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        test_layout.addWidget(test_title)

        test_inputs = QHBoxLayout()
        self.sms_test_phone = QLineEdit()
        self.sms_test_phone.setPlaceholderText("Enter Phone Number (e.g. 03001234567)")
        test_inputs.addWidget(self.sms_test_phone)
        
        self.send_test_btn = QPushButton("📤 Send Test SMS")
        self.send_test_btn.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 10px;")
        self.send_test_btn.clicked.connect(self._on_send_test_sms)
        test_inputs.addWidget(self.send_test_btn)
        test_layout.addLayout(test_inputs)

        container_layout.addWidget(test_group)
        
        # Save Button
        save_sms_btn = QPushButton("💾 Save SMS Configuration")
        save_sms_btn.setObjectName("primaryButton")
        save_sms_btn.setFixedHeight(45)
        save_sms_btn.clicked.connect(self._on_save_sms_config)
        container_layout.addWidget(save_sms_btn)

        container_layout.addStretch(1)
        scroll.setWidget(container)
        layout.addWidget(scroll)

        # Load initial config
        self._load_sms_config()
        
        return page

    def _create_sms_bulk_subpage(self) -> QWidget:
        """UI for uploading Excel and mapping bulk SMS."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 20, 30, 30)
        layout.setSpacing(20)
        
        # 1. Excel Upload Card
        upload_card = QFrame()
        upload_card.setObjectName("formGroup")
        upload_card.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        upload_layout = QVBoxLayout(upload_card)
        upload_layout.setContentsMargins(20, 20, 20, 20)
        
        upload_title = QLabel("Step 1: Upload Excel File")
        upload_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        upload_layout.addWidget(upload_title)
        
        upload_h_box = QHBoxLayout()
        self.bulk_file_path_input = QLineEdit()
        self.bulk_file_path_input.setReadOnly(True)
        self.bulk_file_path_input.setPlaceholderText("Select .xlsx or .xlsm file...")
        upload_h_box.addWidget(self.bulk_file_path_input)
        
        browse_btn = QPushButton("📂 Browse File")
        browse_btn.clicked.connect(self._on_bulk_browse_clicked)
        upload_h_box.addWidget(browse_btn)

        download_template_btn = QPushButton("📥 Download Template")
        # Add a more descriptive object name for styling if needed
        download_template_btn.setObjectName("secondaryButton") 
        download_template_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        download_template_btn.clicked.connect(self._on_download_template_clicked)
        upload_h_box.addWidget(download_template_btn)

        upload_layout.addLayout(upload_h_box)

        # Sheet Selector (Newly Added)
        sheet_layout = QHBoxLayout()
        sheet_layout.addWidget(QLabel("Select Sheet:"))
        self.bulk_sheet_selector = QComboBox()
        self.bulk_sheet_selector.setPlaceholderText("Select Excel file first")
        self.bulk_sheet_selector.setEnabled(False)
        sheet_layout.addWidget(self.bulk_sheet_selector)
        upload_layout.addLayout(sheet_layout)
        
        self.bulk_file_info_lbl = QLabel("No file selected.")
        self.bulk_file_info_lbl.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        upload_layout.addWidget(self.bulk_file_info_lbl)
        
        layout.addWidget(upload_card)
        
        # 2. Template Mapping Card
        template_card = QFrame()
        template_card.setObjectName("formGroup")
        template_card.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        template_layout = QVBoxLayout(template_card)
        template_layout.setContentsMargins(20, 20, 20, 20)
        template_layout.setSpacing(15)
        
        template_title = QLabel("Step 2: Message Template")
        template_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        template_layout.addWidget(template_title)
        
        self.bulk_template_input = QTextEdit()
        self.bulk_template_input.setPlaceholderText("Enter template... (Placeholders: {name}, {reg_no})")
        self.bulk_template_input.setMaximumHeight(100)
        self.bulk_template_input.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.bulk_template_input.setStyleSheet("""
            QTextEdit {
                font-family: 'Jameel Noori Nastaleeq', 'Urdu Typesetting', 'Tahoma', 'Arial';
                font-size: 18px;
                line-height: 1.6;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 8px;
            }
        """)
        template_layout.addWidget(self.bulk_template_input)
        
        template_hint = QLabel("Available Placeholders: {name}, {reg_no}, {phone} or any {Column Name} from Excel")
        template_hint.setStyleSheet("color: #7f8c8d; font-size: 11px; font-style: italic;")
        template_layout.addWidget(template_hint)
        
        layout.addWidget(template_card)
        
        # 3. Validation & Start Card
        start_card = QFrame()
        start_card.setObjectName("formGroup")
        start_card.setStyleSheet("QFrame#formGroup { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }")
        start_layout = QVBoxLayout(start_card)
        start_layout.setContentsMargins(20, 20, 20, 20)
        
        self.bulk_validation_lbl = QLabel("Validation summary will appear here.")
        self.bulk_validation_lbl.setStyleSheet("color: #2c3e50; font-weight: bold;")
        start_layout.addWidget(self.bulk_validation_lbl)
        
        # Channel Selection
        channel_layout = QHBoxLayout()
        channel_layout.addWidget(QLabel("Select Channel:"))
        self.bulk_channel_selector = QComboBox()
        self.bulk_channel_selector.addItems(["SMS"])
        self.bulk_channel_selector.setFixedHeight(35)
        self.bulk_channel_selector.setStyleSheet("""
            QComboBox { font-weight: bold; padding-left: 10px; }
            QComboBox:item:selected { background-color: #3498db; color: white; }
        """)
        channel_layout.addWidget(self.bulk_channel_selector)
        channel_layout.addStretch(1)
        start_layout.addLayout(channel_layout)
        
        self.bulk_start_btn = QPushButton("🚀 Create Campaign & Start Sending")
        self.bulk_start_btn.setObjectName("primaryButton")
        self.bulk_start_btn.setFixedHeight(50)
        self.bulk_start_btn.setEnabled(False)
        self.bulk_start_btn.clicked.connect(self._on_bulk_start_clicked)
        start_layout.addWidget(self.bulk_start_btn)
        
        layout.addWidget(start_card)
        layout.addStretch(1)

        # Connect sheet selector change to re-validation
        self.bulk_sheet_selector.currentTextChanged.connect(self._on_sheet_selected)
        
        return page

    def _create_sms_campaigns_subpage(self) -> QWidget:
        """UI for viewing previous and active campaigns."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 20, 30, 30)
        layout.setSpacing(20)
        
        # Campaigns Table
        self.campaigns_table_model = CampaignsTableModel()
        self.campaigns_table_view = QTableView()
        self.campaigns_table_view.setModel(self.campaigns_table_model)
        self.campaigns_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.campaigns_table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.campaigns_table_view.verticalHeader().setVisible(False)
        self.campaigns_table_view.setAlternatingRowColors(True)
        
        layout.addWidget(self.campaigns_table_view, 1)
        
        # Actions
        btn_bar = QHBoxLayout()
        refresh_btn = QPushButton("↻ Refresh Campaigns")
        refresh_btn.clicked.connect(self._reload_sms_campaigns)
        btn_bar.addWidget(refresh_btn)

        self.delete_campaign_btn = QPushButton("🗑️ Delete Selected Campaign")
        self.delete_campaign_btn.setStyleSheet("background-color: #e74c3c; color: white; font-weight: bold;")
        self.delete_campaign_btn.clicked.connect(self._on_delete_campaign)
        btn_bar.addWidget(self.delete_campaign_btn)

        self.view_campaign_details_btn = QPushButton("View Details")
        self.view_campaign_details_btn.clicked.connect(self._on_view_campaign_details)
        btn_bar.addWidget(self.view_campaign_details_btn)

        btn_bar.addStretch(1)
        layout.addLayout(btn_bar)
        
        return page

    def _on_view_campaign_details(self):
        from app.services.bulk_sms_service import bulk_sms_service
        from .campaign_details_dialog import CampaignDetailsDialog

        selected = self.campaigns_table_view.selectionModel().selectedRows()
        if not selected:
            QMessageBox.warning(self, "Selection Required", "Please select a campaign to view details.")
            return

        row_idx = selected[0].row()
        campaign = self.campaigns_table_model._rows[row_idx]

        details = bulk_sms_service.get_campaign_details(campaign.id)
        if details:
            dialog = CampaignDetailsDialog(details, self)
            dialog.retry_requested.connect(self._on_retry_campaign)
            dialog.exec()
        else:
            QMessageBox.critical(self, "Error", "Failed to load campaign details.")

    def _on_retry_campaign(self, campaign_id: int):
        from app.services.bulk_sms_service import bulk_sms_service

        success, message = bulk_sms_service.retry_failed_messages(campaign_id)
        if success:
            QMessageBox.information(self, "Success", message)
            self._reload_sms_campaigns()
            # Optionally, restart the campaign worker
            bulk_sms_service.start_campaign(campaign_id)
        else:
            QMessageBox.critical(self, "Error", message)

    def _create_whatsapp_page(self) -> QWidget:
        """Creates the WhatsApp management page using the WhatsAppCampaignWidget."""
        return WhatsAppCampaignWidget()

    def _on_bulk_browse_clicked(self):
        from PyQt6.QtWidgets import QFileDialog
        from app.services.excel_processing_service import ExcelProcessingService

        file_path, _ = QFileDialog.getOpenFileName(self, "Select Excel File", "", "Excel Files (*.xlsx *.xls *.xlsm)")
        if file_path:
            self.bulk_file_path_input.setText(file_path)
            
            # Reset UI elements
            self.bulk_sheet_selector.clear()
            self.bulk_sheet_selector.setEnabled(False)
            self.bulk_validation_lbl.setText("Processing...")
            self.bulk_start_btn.setEnabled(False)

            try:
                service = ExcelProcessingService()
                sheet_names = service.get_sheet_names(file_path)
                
                if not sheet_names:
                    self.bulk_file_info_lbl.setText("Error: No sheets found in the Excel file.")
                    return

                self.bulk_sheet_selector.addItems(sheet_names)
                self.bulk_sheet_selector.setEnabled(True)
                
                # Automatically trigger validation for the first sheet
                self._validate_bulk_excel(file_path, sheet_names[0])

            except Exception as e:
                self.bulk_file_info_lbl.setText(f"Error reading Excel file: {e}")
                logger.error(f"Failed to read Excel sheets: {e}", exc_info=True)

    def _on_sheet_selected(self, sheet_name: str):
        """Triggered when the user selects a different sheet from the dropdown."""
        file_path = self.bulk_file_path_input.text()
        if file_path and sheet_name:
            self._validate_bulk_excel(file_path, sheet_name)

    def _validate_bulk_excel(self, file_path: str, sheet_name: str):
        from app.services.excel_processing_service import ExcelProcessingService
        service = ExcelProcessingService()
        try:
            # Now read the specific sheet
            data, headers = service.read_excel(file_path, sheet_name=sheet_name)
            validation = service.validate_data(data, headers)
            
            if not validation["success"]:
                self.bulk_validation_lbl.setText(f"❌ Error: {validation['error']}")
                self.bulk_validation_lbl.setStyleSheet("color: #e74c3c; font-weight: bold;")
                self.bulk_start_btn.setEnabled(False)
            else:
                self.bulk_file_info_lbl.setText(f"File: {file_path.split('/')[-1]} | Sheet: {sheet_name} | Rows: {len(data)}")
                self.bulk_validation_lbl.setText(f"✅ Ready: {validation['valid_count']} valid recipients found ({validation['invalid_count']} skipped)")
                self.bulk_validation_lbl.setStyleSheet("color: #27ae60; font-weight: bold;")
                self.bulk_start_btn.setEnabled(validation['valid_count'] > 0)
                self._current_bulk_data = validation["valid_data"]

        except Exception as e:
            self.bulk_validation_lbl.setText(f"❌ Failed to process sheet '{sheet_name}': {str(e)}")
            self.bulk_start_btn.setEnabled(False)
            logger.error(f"Error validating Excel sheet '{sheet_name}': {e}", exc_info=True)

    def _on_bulk_start_clicked(self):
        from app.services.bulk_sms_service import bulk_sms_service
        from PyQt6.QtWidgets import QInputDialog
        from app.db.session import SessionLocal
        from app.db.models import SMSConfiguration

        # Check if SMS module is enabled before starting
        db = SessionLocal()
        channel = self.bulk_channel_selector.currentText()
        try:
            config = db.query(SMSConfiguration).first()
            if not config or not config.is_enabled:
                QMessageBox.warning(self, "SMS Module Disabled", 
                    "The SMS Module is currently disabled.\n\n"
                    "Please go to the 'CONFIGURATION' tab, check 'Enable SMS Module', and save.")
                self.sms_config_tab_btn.click()
                return
        finally:
            db.close()
        
        campaign_name, ok = QInputDialog.getText(self, "Campaign Name", f"Enter a name for this {channel} campaign:")
        if not ok or not campaign_name:
            return
            
        template = self.bulk_template_input.toPlainText().strip()
        if not template:
            QMessageBox.warning(self, "Template Required", "Please enter a message template.")
            return
            
        try:
            # Create campaign in database
            campaign_id = bulk_sms_service.create_campaign(
                campaign_name,
                template,
                self._current_bulk_data,
                channel=channel
            )
            
            # Start worker
            def on_progress(sent, failed, total):
                self.campaign_progress_signal.emit(campaign_id, sent, failed, total)
                
            def on_complete(success, msg):
                self.campaign_complete_signal.emit(campaign_id, success, msg)
                
            bulk_sms_service.start_campaign(
                campaign_id,
                on_progress=on_progress,
                on_complete=on_complete
            )
            
            QMessageBox.information(self, "Campaign Started", 
                f"Campaign '{campaign_name}' has been created and started.\n"
                "You can track progress in the Campaigns tab.")
            
            # Clear fields after success
            self._clear_bulk_sms_fields()
            
            # Switch to campaigns tab
            self.sms_campaigns_tab_btn.click()
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to start campaign: {e}")

    def _clear_bulk_sms_fields(self):
        """Clears all input fields in the Bulk SMS creation page."""
        self.bulk_file_path_input.clear()
        self.bulk_sheet_selector.clear()
        self.bulk_sheet_selector.setEnabled(False)
        self.bulk_template_input.clear()
        self.bulk_file_info_lbl.setText("No file selected.")
        self.bulk_validation_lbl.setText("Validation summary will appear here.")
        self.bulk_validation_lbl.setStyleSheet("color: #2c3e50; font-weight: bold;")
        self.bulk_start_btn.setEnabled(False)
        if hasattr(self, '_current_bulk_data'):
            self._current_bulk_data = []

    def _on_download_template_clicked(self):
        from PyQt6.QtWidgets import QFileDialog
        from openpyxl import Workbook

        file_path, _ = QFileDialog.getSaveFileName(self, "Save Template File", "sms_template.xlsx", "Excel Files (*.xlsx)")

        if file_path:
            try:
                headers = ["phone", "name", "reg_no", "custom_field_1", "custom_field_2"]
                sample_rows = [
                    ["03001234567", "John Doe", "ABC-123", "Value1", "ValueA"],
                    ["03219876543", "Jane Smith", "XYZ-789", "Value2", "ValueB"],
                ]

                wb = Workbook()
                ws = wb.active
                ws.title = "Sheet1"
                ws.append(headers)
                for row in sample_rows:
                    ws.append(row)
                wb.save(file_path)

                self._show_success("Template Saved", f"The SMS template has been saved to:\n{file_path}")

            except Exception as e:
                self._show_error("Save Error", f"Failed to save the template file: {e}")
                logger.error(f"Error saving SMS template: {e}", exc_info=True)

    def _reload_sms_campaigns(self):
        """Reloads campaigns list from database."""
        # Preserve current selection before reload
        selected_ids = set()
        try:
            selection_model = self.campaigns_table_view.selectionModel()
            selected_rows = selection_model.selectedRows()
            for index in selected_rows:
                row_idx = index.row()
                if 0 <= row_idx < len(self.campaigns_table_model._rows):
                    selected_ids.add(self.campaigns_table_model._rows[row_idx].id)
        except Exception as e:
            logger.debug(f"Could not preserve campaign selection: {e}")

        from app.db.models import SMSCampaign
        from app.db.session import SessionLocal
        
        db = SessionLocal()
        try:
            campaigns = db.query(SMSCampaign).order_by(SMSCampaign.created_at.desc()).all()
            
            rows = [
                 CampaignRow(
                     id=c.id,
                     name=c.name,
                     status=c.status,
                     sent=c.sent_count,
                     failed=c.failed_count,
                     total=c.total_recipients,
                     created_at=c.created_at,
                     channel=getattr(c, 'channel', 'SMS'),
                     error_message=c.error_message
                 ) for c in campaigns
             ]
            
            self.campaigns_table_model.update_rows(rows)

            # Restore selection after reload
            if selected_ids:
                def restore_selection():
                    selection_model = self.campaigns_table_view.selectionModel()
                    for i, row in enumerate(self.campaigns_table_model._rows):
                        if row.id in selected_ids:
                            index = self.campaigns_table_model.index(i, 0)
                            selection_model.select(index, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
                
                # Use QTimer to ensure selection happens after view updates
                QTimer.singleShot(0, restore_selection)
            
        except Exception as e:
            logger.error(f"Error reloading campaigns: {e}")
        finally:
            db.close()

    def _on_delete_campaign(self):
        """Deletes the selected campaign(s) after confirmation."""
        from app.services.bulk_sms_service import bulk_sms_service
        
        selected = self.campaigns_table_view.selectionModel().selectedRows()
        if not selected:
            QMessageBox.warning(self, "Selection Required / انتخاب ضروری ہے", "Please select one or more campaigns to delete.")
            return
            
        campaigns_to_delete = []
        for index in selected:
            row_idx = index.row()
            if 0 <= row_idx < len(self.campaigns_table_model._rows):
                campaigns_to_delete.append(self.campaigns_table_model._rows[row_idx])

        if len(campaigns_to_delete) == 1:
            msg = f"Are you sure you want to delete campaign '{campaigns_to_delete[0].name}'?"
        else:
            msg = f"Are you sure you want to delete {len(campaigns_to_delete)} selected campaigns?"

        reply = QMessageBox.question(self, "Confirm Delete / تصدیق کریں", 
                                   f"{msg}\n\n"
                                   "This will also delete all message history for the selected campaign(s).",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                                   
        if reply == QMessageBox.StandardButton.Yes:
            success_count = 0
            for campaign in campaigns_to_delete:
                try:
                    if bulk_sms_service.delete_campaign(campaign.id):
                        success_count += 1
                except Exception as e:
                    logger.error(f"Error deleting campaign {campaign.id}: {e}")

            if success_count > 0:
                self._reload_sms_campaigns()
                self._show_success("Deleted / حذف کر دیا گیا", f"{success_count} campaign(s) have been deleted.")
            
            if success_count < len(campaigns_to_delete):
                self._show_error("Error / غلطی", f"Failed to delete {len(campaigns_to_delete) - success_count} campaign(s).")

    def _on_gateway_type_changed(self, gateway_type: str) -> None:
        """Shows/hides relevant fields based on gateway type."""
        is_wifi = gateway_type == "WIFI"
        self.wifi_settings_widget.setVisible(is_wifi)
        self.cloud_settings_widget.setVisible(not is_wifi)

    def _toggle_cloud_password_visibility(self, checked: bool) -> None:
        """Toggles the visibility of the cloud password field."""
        if checked:
            self.sms_cloud_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.show_cloud_pwd_btn.setText("🔒")
        else:
            self.sms_cloud_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.show_cloud_pwd_btn.setText("👁️")

    def _load_sms_config(self) -> None:
        db = SessionLocal()
        try:
            from app.db.models import SMSConfiguration
            config = db.query(SMSConfiguration).first()
            if not config:
                config = SMSConfiguration(is_enabled=False, gateway_type="WIFI")
                db.add(config)
                db.commit()
            
            self.sms_enabled_check.setChecked(config.is_enabled)
            self.sms_gateway_type.setCurrentText(getattr(config, 'gateway_type', 'WIFI'))
            self._on_gateway_type_changed(self.sms_gateway_type.currentText())
            
            self.sms_gateway_ip.setText(config.gateway_ip or "")
            self.sms_gateway_port.setText(config.gateway_port or "8080")
            
            self.sms_use_https.setChecked(getattr(config, 'use_https', False))
            self.sms_cloud_url.setText(getattr(config, 'api_url', '') or "")
            self.sms_cloud_username.setText(getattr(config, 'cloud_username', '') or "")
            self.sms_cloud_password.setText(getattr(config, 'cloud_password', '') or "")
            
            self.sms_gateway_username.setText(config.gateway_username or "")
            self.sms_gateway_password.setText(config.gateway_password or "")
            self.sms_api_key.setText(config.api_key or "")
            self.sms_bulk_delay.setValue(config.delay_seconds or 5)
            self.sms_invoice_template.setPlainText(config.invoice_template)
            self.sms_booking_template.setPlainText(getattr(config, 'booking_template', '') or "")
            # Owner phone
            self.sms_owner_phone.setText(getattr(config, 'owner_phone_number', '') or "")
            # Spare ledger templates
            self.sms_spare_credit_template.setPlainText(getattr(config, 'spare_ledger_credit_template', '') or "")
            self.sms_spare_debit_template.setPlainText(getattr(config, 'spare_ledger_debit_template', '') or "")
            # Credit/finance templates
            self.sms_credit_sale_template.setPlainText(getattr(config, 'credit_sale_template', '') or "")
            self.sms_credit_payment_template.setPlainText(getattr(config, 'credit_payment_template', '') or "")
            self.sms_finance_sale_template.setPlainText(getattr(config, 'finance_sale_template', '') or "")
            self.sms_finance_installment_template.setPlainText(getattr(config, 'finance_installment_template', '') or "")
            # Per-feature enable toggles (default True if column/row not yet set)
            self.sms_invoice_enabled.setChecked(bool(getattr(config, 'invoice_sms_enabled', True)))
            self.sms_booking_enabled.setChecked(bool(getattr(config, 'booking_sms_enabled', True)))
            self.sms_spare_credit_enabled.setChecked(bool(getattr(config, 'spare_credit_sms_enabled', True)))
            self.sms_spare_debit_enabled.setChecked(bool(getattr(config, 'spare_debit_sms_enabled', True)))
            self.sms_credit_sale_payment_enabled.setChecked(bool(getattr(config, 'credit_sale_payment_sms_enabled', True)))
            self.sms_finance_sale_installment_enabled.setChecked(bool(getattr(config, 'finance_sale_installment_sms_enabled', True)))
                    
        except Exception as e:
            logger.error(f"Error loading SMS config: {e}")
        finally:
            db.close()

    def _on_save_sms_config(self) -> None:
        db = SessionLocal()
        try:
            from app.db.models import SMSConfiguration
            config = db.query(SMSConfiguration).first()
            config.is_enabled = self.sms_enabled_check.isChecked()
            config.gateway_type = self.sms_gateway_type.currentText()
            config.gateway_ip = self.sms_gateway_ip.text().strip()
            config.gateway_port = self.sms_gateway_port.text().strip()
            
            config.use_https = self.sms_use_https.isChecked()
            config.api_url = self.sms_cloud_url.text().strip()
            config.cloud_username = self.sms_cloud_username.text().strip()
            config.cloud_password = self.sms_cloud_password.text().strip()
            
            config.gateway_username = self.sms_gateway_username.text().strip()
            config.gateway_password = self.sms_gateway_password.text().strip()
            config.api_key = self.sms_api_key.text().strip()
            config.delay_seconds = self.sms_bulk_delay.value()
            config.invoice_template = self.sms_invoice_template.toPlainText().strip()
            config.booking_template = self.sms_booking_template.toPlainText().strip()
            # Owner phone
            config.owner_phone_number = self.sms_owner_phone.text().strip()
            # Spare ledger templates
            config.spare_ledger_credit_template = self.sms_spare_credit_template.toPlainText().strip()
            config.spare_ledger_debit_template = self.sms_spare_debit_template.toPlainText().strip()
            # Credit/finance templates
            config.credit_sale_template = self.sms_credit_sale_template.toPlainText().strip()
            config.credit_payment_template = self.sms_credit_payment_template.toPlainText().strip()
            config.finance_sale_template = self.sms_finance_sale_template.toPlainText().strip()
            config.finance_installment_template = self.sms_finance_installment_template.toPlainText().strip()
            # Per-feature enable toggles
            config.invoice_sms_enabled = bool(self.sms_invoice_enabled.isChecked())
            config.booking_sms_enabled = bool(self.sms_booking_enabled.isChecked())
            config.spare_credit_sms_enabled = bool(self.sms_spare_credit_enabled.isChecked())
            config.spare_debit_sms_enabled = bool(self.sms_spare_debit_enabled.isChecked())
            config.credit_sale_payment_sms_enabled = bool(self.sms_credit_sale_payment_enabled.isChecked())
            config.finance_sale_installment_sms_enabled = bool(self.sms_finance_sale_installment_enabled.isChecked())
            db.commit()
            self._show_success("SMS Saved", "SMS Gateway configuration updated successfully.")
        except Exception as e:
            logger.error(f"Error saving SMS config: {e}")
            self._show_error("Save Error", str(e))
        finally:
            db.close()

    def _on_test_sms_connection(self) -> None:
        """Tests connectivity to the selected SMS Gateway (WiFi or Cloud) in a background thread."""
        import threading
        gateway_type = self.sms_gateway_type.currentText()
        
        # Feedback: Disable the button and show testing state
        self.test_conn_btn.setEnabled(False)
        self.test_conn_btn.setText("⌛ Testing...")
        
        def run_test():
            try:
                if gateway_type == "WIFI":
                    self._test_wifi_connection()
                else:
                    self._test_cloud_connection()
            except Exception as e:
                logger.error(f"Error in run_test thread: {e}")
                self.conn_test_result_signal.emit(False, f"Test Error: {str(e)}")
                
        threading.Thread(target=run_test, daemon=True).start()

    def _test_wifi_connection(self) -> None:
        """Tests if the PC can reach the Android Gateway app via WiFi or Public IP (runs in thread)."""
        ip = self.sms_gateway_ip.text().strip()
        port = self.sms_gateway_port.text().strip()
        user = self.sms_gateway_username.text().strip()
        pwd = self.sms_gateway_password.text().strip()
        use_https = self.sms_use_https.isChecked()

        if not ip or not port:
            self.conn_test_result_signal.emit(False, "Please enter Phone IP and Port.")
            return
            
        try:
            import base64
            import socket
            
            # 0. Context-aware Timeout and IP detection
            is_public = "." in ip and not ip.startswith(("192.", "10.", "172.16."))
            sock_timeout = 5.0 if is_public else 3.0
            protocol = "https" if use_https else "http"
            
            # Fast socket check first
            logger.info(f"Test WiFi: Fast socket check for {ip}:{port} (Timeout: {sock_timeout}s)")
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(sock_timeout)
            result = sock.connect_ex((ip, int(port)))
            sock.close()
            
            if result != 0:
                if is_public:
                    msg = (f"The Public IP {ip} is unreachable on port {port}.\n\n"
                           f"1. Ensure Port Forwarding is enabled on your router for port {port}.\n"
                           "2. Ensure the SMS Gateway app is running on your phone.\n"
                           "3. Verify your Public IP has not changed.")
                else:
                    msg = (f"The Local IP {ip} is unreachable on port {port}.\n\n"
                           "1. Ensure your phone and PC are on the SAME WiFi.\n"
                           "2. Ensure the SMS Gateway app is open and running on your phone.")
                self.conn_test_result_signal.emit(False, msg)
                return

            endpoints = ["/message", "/sms", "/send", "/"]
            found = []
            
            # Prepare auth variants for testing
            auth_variants = [({}, {})] 
            if user and pwd:
                auth_str = base64.b64encode(f"{user}:{pwd}".encode()).decode()
                auth_variants.append(({"Authorization": f"Basic {auth_str}"}, {}))

            # Test both protocols if the primary fails (Adaptive Discovery)
            protocols_to_try = [protocol]
            if protocol == "https": protocols_to_try.append("http")
            else: protocols_to_try.append("https")

            for proto in protocols_to_try:
                for path in endpoints:
                    url = f"{proto}://{ip}:{port}{path}"
                    path_found = False
                    
                    for headers, params in auth_variants:
                        try:
                            # Increase timeout for public IP
                            req_timeout = 4 if is_public else 2
                            response = requests.post(url, headers=headers, params=params, timeout=req_timeout)
                            if response.status_code in [200, 201, 202, 401, 403]:
                                found.append(f"{path} ({proto.upper()}, Status {response.status_code})")
                                path_found = True
                                break
                        except: continue
                    
                    if not path_found:
                        try:
                            req_timeout = 4 if is_public else 2
                            response = requests.get(url, timeout=req_timeout)
                            if response.status_code in [200, 401, 403, 405]:
                                found.append(f"{path} ({proto.upper()}, Status {response.status_code})")
                        except: continue
                
                if found: break # Stop if we found anything on the first protocol

            if found:
                self.conn_test_result_signal.emit(True, f"Found active endpoints at {ip}:{port}:\n" + "\n".join(found))
            else:
                self.conn_test_result_signal.emit(False, f"Could not find any active SMS service at {ip}:{port} via HTTP or HTTPS.")
        except Exception as e:
            self.conn_test_result_signal.emit(False, f"Error: {e}")

    def _test_cloud_connection(self) -> None:
        """Tests if the PC can reach the Cloud SMS API URL (runs in thread)."""
        url = self.sms_cloud_url.text().strip()
        user = self.sms_cloud_username.text().strip()
        pwd = self.sms_cloud_password.text().strip()
        api_key = self.sms_api_key.text().strip()

        if not url:
            self.conn_test_result_signal.emit(False, "Please enter the Cloud API URL.")
            return
            
        try:
            import base64
            headers = {"Content-Type": "application/json", "User-Agent": "FBR-Uploader/2.0"}
            
            # 1. Prepare Authentication (Additive approach)
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
                headers["X-API-KEY"] = api_key
            
            # Use Username/Password for both Basic Auth and custom headers
            if user and pwd:
                auth_str = base64.b64encode(f"{user}:{pwd}".encode()).decode()
                if "Authorization" not in headers:
                    headers["Authorization"] = f"Basic {auth_str}"
                headers["X-USERNAME"] = user
                headers["X-PASSWORD"] = pwd

            logger.info(f"Test Cloud: Checking {url}")
            # Try to include credentials in parameters as well for maximum compatibility
            params = {}
            if user and pwd:
                params.update({"username": user, "password": pwd, "user": user, "pass": pwd})
            if api_key:
                params.update({"api_key": api_key, "apikey": api_key})

            # Try POST first to truly test authentication
            test_payload = {"to": "0000000000", "message": "Connection Test", "sender": "TEST"}
            logger.info(f"Test Cloud: Trying POST to {url} with test payload...")
            response = requests.post(url, headers=headers, json=test_payload, params=params, timeout=10.0)
            
            # If POST is not allowed, try GET
            if response.status_code == 405:
                logger.info("Test Cloud: POST not allowed, trying GET...")
                response = requests.get(url, headers=headers, params=params, timeout=10.0)

            # 200 OK can still mean an error in the response body for some SMS APIs
            response_text = response.text.lower()
            auth_errors = ["invalid", "error", "failed", "unauthorized", "wrong", "mismatch", "denied"]
            
            # 200, 201, 202 means success, but ONLY if the body doesn't contain an error
            if response.status_code in [200, 201, 202]:
                is_actually_error = any(err in response_text for err in auth_errors)
                if is_actually_error:
                    msg = (f"The cloud server responded with Status 200 OK, but the message says:\n\n"
                           f"\"{response.text[:200]}\"\n\n"
                           "Please check your Username, Password, or API Key.")
                    self.conn_test_result_signal.emit(False, msg)
                else:
                    msg = (f"Successfully connected and authenticated with the cloud server.\n"
                           f"Result: Status {response.status_code} OK")
                    self.conn_test_result_signal.emit(True, msg)
            
            # 401 or 403 means authentication failure
            elif response.status_code in [401, 403]:
                msg = (f"The cloud server rejected your credentials (Status {response.status_code}).\n\n"
                       "Please check your Username, Password, or API Key.")
                self.conn_test_result_signal.emit(False, msg)
            
            else:
                self.conn_test_result_signal.emit(False, f"Server responded with error status: {response.status_code}")
                
        except Exception as e:
            self.conn_test_result_signal.emit(False, f"Could not reach the cloud server.\nError: {str(e)}")

    def _handle_conn_test_result(self, success: bool, message: str) -> None:
        """Safely handle the connection test result in the UI thread."""
        self.test_conn_btn.setEnabled(True)
        self.test_conn_btn.setText("🔌 Test Connection")
        
        if success:
            self._show_success("Connection Success", message)
        else:
            self._show_error("Connection Failed", message)

    def _handle_sms_result(self, success: bool, result_msg: str) -> None:
        """Handle the result of an SMS send operation from a background thread."""
        if hasattr(self, '_sms_safety_timer') and self._sms_safety_timer.isActive():
            self._sms_safety_timer.stop()
        
        btn = self.send_test_btn
        # If button was already re-enabled by safety timer, don't show another message
        if btn.isEnabled() and btn.text() != "⌛ Sending...":
            return

        btn.setEnabled(True)
        btn.setText("📤 Send Test SMS") # Reset to original text
        
        if success:
            gateway = self.sms_gateway_type.currentText()
            self._show_success("SMS Sent", f"Test SMS has been sent via {gateway} Gateway.\n\nResult: {result_msg}")
        else:
            self._show_error("SMS Failed", f"Failed to send SMS.\n\nError: {result_msg}")

    def _handle_campaign_progress(self, camp_id: int, sent: int, failed: int, total: int) -> None:
        """Update the campaign row in the table when progress is reported."""
        self._reload_sms_campaigns()

    def _handle_campaign_complete(self, camp_id: int, success: bool, message: str) -> None:
        """Handle campaign completion."""
        self._reload_sms_campaigns()
        if success:
            self._show_success("Campaign Finished", message)
        else:
            self._show_error("Campaign Failed", message)

    def _on_send_test_sms(self) -> None:
        import threading
        from app.services.sms_service import sms_service
        
        phone = self.sms_test_phone.text().strip()
        gateway_type = self.sms_gateway_type.currentText()
        
        # WiFi Config
        ip = self.sms_gateway_ip.text().strip()
        port = self.sms_gateway_port.text().strip()
        wifi_user = self.sms_gateway_username.text().strip()
        wifi_pwd = self.sms_gateway_password.text().strip()
        
        # Cloud Config
        api_url = self.sms_cloud_url.text().strip()
        cloud_user = self.sms_cloud_username.text().strip()
        cloud_pwd = self.sms_cloud_password.text().strip()
        
        # Shared Config
        api_key = self.sms_api_key.text().strip()

        if not phone:
            QMessageBox.warning(self, "Input Required", "Please enter a recipient phone number.")
            return

        if gateway_type == "WIFI" and (not ip or not port):
            QMessageBox.warning(self, "Input Required", "Please ensure WiFi IP and Port are set.")
            return
            
        if gateway_type == "CLOUD" and not api_url:
            QMessageBox.warning(self, "Input Required", "Please ensure Cloud API URL is set.")
            return

        # UI feedback: Disable button and show sending state
        btn = self.send_test_btn
        btn.setEnabled(False)
        btn.setText("⌛ Sending...")
        
        # Robustness: Safety timer to re-enable button if thread hangs
        self._sms_safety_timer = QTimer(self)
        self._sms_safety_timer.setSingleShot(True)
        
        def on_safety_timeout():
            if not btn.isEnabled():
                logger.error("SMS safety timeout reached. Re-enabling button.")
                btn.setEnabled(True)
                btn.setText("📤 Send Test SMS")
                self._show_error("SMS Timeout", 
                    f"The {gateway_type} sending process exceeded 30 seconds and was aborted.")
        
        self._sms_safety_timer.timeout.connect(on_safety_timeout)
        self._sms_safety_timer.start(30000) # 30 seconds

        def run_send():
            try:
                if gateway_type == "WIFI":
                    success, result_msg = sms_service.send_sms_via_wifi(
                        ip, port, phone, "Test SMS from FBR WiFi Gateway.", 
                        api_key=api_key, username=wifi_user, password=wifi_pwd,
                        use_https=self.sms_use_https.isChecked(),
                        total_timeout=30.0
                    )
                else:
                    success, result_msg = sms_service.send_sms_via_cloud(
                        api_url, phone, "Test SMS from FBR Cloud Gateway.",
                        api_key=api_key, username=cloud_user, password=cloud_pwd
                    )
                self.sms_result_signal.emit(success, result_msg)
            except Exception as e:
                logger.error(f"Error in run_send thread: {e}")
                self.sms_result_signal.emit(False, f"Exception: {str(e)}")

        threading.Thread(target=run_send, daemon=True).start()

    def _create_inventory_page(self) -> QWidget:
        from app.qt_ui.icons import icon as load_icon

        page = QWidget(self)
        page.setObjectName("inventoryPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        page.setStyleSheet("""
            QWidget#inventoryPage { background-color: #f3f5f8; }
            QLabel#pageHeader { font-size: 24px; font-weight: 700; color: #122033; background: transparent; }
            QLabel#pageSubtitle { font-size: 13px; color: #5c6b7a; background: transparent; }
            QLabel#inventoryCountBadge {
                background-color: #122033;
                color: #f6f1e7;
                border: 1px solid #c4a36a;
                border-radius: 14px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QFrame#filterCard {
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 12px;
            }
            QLabel.filterLabel {
                color: #5c6b7a;
                font-weight: 700;
                font-size: 11px;
                text-transform: uppercase;
                letter-spacing: 0.8px;
                background: transparent;
            }
            QFrame#filterCard QLineEdit, QFrame#filterCard QComboBox {
                padding: 8px 12px;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                background-color: #ffffff;
                color: #122033;
                font-size: 13px;
                min-height: 20px;
            }
            QFrame#filterCard QLineEdit:focus, QFrame#filterCard QComboBox:focus {
                border: 1px solid #122033;
            }
            QFrame#inventoryTableCard {
                background-color: #ffffff;
                border: 1px solid #dfe4ea;
                border-radius: 12px;
            }
            QTableView#inventoryTableView {
                background-color: #ffffff;
                border: none;
                border-top-left-radius: 11px;
                border-top-right-radius: 11px;
                alternate-background-color: #f9fafc;
                selection-background-color: #e6eef8;
                selection-color: #122033;
                font-size: 13px;
                outline: none;
            }
            QTableView#inventoryTableView::item {
                padding: 0px 14px;
                border: none;
                border-bottom: 1px solid #eef1f5;
            }
            QTableView#inventoryTableView::item:hover { background-color: #f7f3ea; }
            QTableView#inventoryTableView::item:selected {
                background-color: #e6eef8;
                color: #122033;
            }
            QTableView#inventoryTableView QHeaderView::section {
                background-color: #122033;
                color: #f6f1e7;
                padding: 12px 14px;
                font-weight: 700;
                text-transform: uppercase;
                font-size: 11px;
                letter-spacing: 0.7px;
                border: none;
                border-right: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: 2px solid #c4a36a;
            }
            QTableView#inventoryTableView QHeaderView::section:hover { background-color: #1b2f49; }
            QFrame#inventoryTableFooter {
                background-color: #f8fafc;
                border: none;
                border-top: 1px solid #e6eaf0;
                border-bottom-left-radius: 11px;
                border-bottom-right-radius: 11px;
            }
            QPushButton.inventorySecondaryBtn {
                background-color: #ffffff;
                color: #122033;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 16px;
            }
            QPushButton.inventorySecondaryBtn:hover {
                background-color: #f6f3ec;
                border-color: #c4a36a;
            }
            QPushButton#inventorySyncBtn {
                background-color: #1f4068;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 16px;
            }
            QPushButton#inventorySyncBtn:hover { background-color: #163050; }
            QPushButton#inventoryCaptureBtn {
                background-color: #0f766e;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 16px;
            }
            QPushButton#inventoryCaptureBtn:hover { background-color: #0c5f59; }
            QPushButton#inventoryAddBtn {
                background-color: #1e7e4c;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#inventoryAddBtn:hover { background-color: #17663d; }
            QPushButton#inventoryEditBtn {
                background-color: #1f4068;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#inventoryEditBtn:hover { background-color: #163050; }
            QPushButton#inventoryDeleteBtn {
                background-color: #c0392b;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#inventoryDeleteBtn:hover { background-color: #a93226; }
        """)

        header_widget = QWidget()
        header_widget.setObjectName("inventoryHeader")
        header_widget.setStyleSheet("QWidget#inventoryHeader { background: transparent; }")
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header_v_box = QVBoxLayout()
        header_v_box.setSpacing(4)
        header = QLabel("Inventory Management")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)
        header_subtitle = QLabel("Find frames by chassis, engine, model, or color. Click a summary chip to filter.")
        header_subtitle.setObjectName("pageSubtitle")
        header_v_box.addWidget(header_subtitle)
        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)

        self.inventory_count_badge = QLabel("0 Frames")
        self.inventory_count_badge.setObjectName("inventoryCountBadge")
        header_layout.addWidget(self.inventory_count_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        sync_capture_btn = QPushButton(" Sync & Capture")
        sync_capture_btn.setObjectName("inventorySyncBtn")
        sync_capture_btn.setIcon(load_icon("fa5s.sync-alt", "#ffffff"))
        sync_capture_btn.setIconSize(QSize(13, 13))
        sync_capture_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sync_capture_btn.setToolTip("Import stock from the dealer portal, then open the capture browser.")
        sync_capture_btn.clicked.connect(self._on_sync_and_capture_clicked)
        header_layout.addWidget(sync_capture_btn)

        view_cap_btn = QPushButton(" View Captured")
        view_cap_btn.setObjectName("inventoryCaptureBtn")
        view_cap_btn.setIcon(load_icon("fa5s.folder-open", "#ffffff"))
        view_cap_btn.setIconSize(QSize(13, 13))
        view_cap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_cap_btn.clicked.connect(self._on_view_captured_clicked)
        header_layout.addWidget(view_cap_btn)
        layout.addWidget(header_widget)

        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(18, 14, 18, 14)
        filter_layout.setSpacing(14)

        search_box = QVBoxLayout()
        search_box.setSpacing(6)
        search_lbl = QLabel("Search Stock")
        search_lbl.setProperty("class", "filterLabel")
        search_box.addWidget(search_lbl)
        self.inventory_search_input = QLineEdit()
        self.inventory_search_input.setPlaceholderText("Chassis, engine, model or color")
        self.inventory_search_input.setClearButtonEnabled(True)
        self.inventory_search_input.setMinimumWidth(260)
        self.inventory_search_input.textChanged.connect(self._reload_inventory)
        search_box.addWidget(self.inventory_search_input)
        filter_layout.addLayout(search_box, 2)

        status_box = QVBoxLayout()
        status_box.setSpacing(6)
        status_lbl = QLabel("Stock Status")
        status_lbl.setProperty("class", "filterLabel")
        status_box.addWidget(status_lbl)
        self.inventory_status_combo = QComboBox()
        self.inventory_status_combo.addItems(["All Statuses", "In Stock", "Sold"])
        self.inventory_status_combo.setMinimumWidth(130)
        self.inventory_status_combo.currentTextChanged.connect(self._reload_inventory)
        status_box.addWidget(self.inventory_status_combo)
        filter_layout.addLayout(status_box)

        model_box = QVBoxLayout()
        model_box.setSpacing(6)
        model_lbl = QLabel("Model")
        model_lbl.setProperty("class", "filterLabel")
        model_box.addWidget(model_lbl)
        self.inventory_model_filter = QComboBox()
        self.inventory_model_filter.addItem("All Models")
        self.inventory_model_filter.setMinimumWidth(150)
        self.inventory_model_filter.currentTextChanged.connect(self._reload_inventory)
        model_box.addWidget(self.inventory_model_filter)
        filter_layout.addLayout(model_box)

        color_box = QVBoxLayout()
        color_box.setSpacing(6)
        color_lbl = QLabel("Color")
        color_lbl.setProperty("class", "filterLabel")
        color_box.addWidget(color_lbl)
        self.inventory_color_filter = QComboBox()
        self.inventory_color_filter.addItem("All Colors")
        self.inventory_color_filter.setMinimumWidth(130)
        self.inventory_color_filter.currentTextChanged.connect(self._reload_inventory)
        color_box.addWidget(self.inventory_color_filter)
        filter_layout.addLayout(color_box)

        filter_layout.addStretch(1)

        clear_btn = QPushButton("Clear Filters")
        clear_btn.setProperty("class", "inventorySecondaryBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_inventory_filters)
        filter_layout.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignBottom)

        refresh_btn = QPushButton(" Reload")
        refresh_btn.setIcon(load_icon("fa5s.sync-alt", "#122033"))
        refresh_btn.setIconSize(QSize(13, 13))
        refresh_btn.setProperty("class", "inventorySecondaryBtn")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_inventory)
        filter_layout.addWidget(refresh_btn, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(filter_card)

        # Summary strip: totals + clickable model chips (filters the table)
        summary_card = QFrame()
        summary_card.setObjectName("filterCard")
        summary_card_layout = QVBoxLayout(summary_card)
        summary_card_layout.setContentsMargins(18, 12, 18, 12)
        summary_card_layout.setSpacing(8)
        summary_title = QLabel("Stock Summary")
        summary_title.setProperty("class", "filterLabel")
        summary_card_layout.addWidget(summary_title)

        self.inventory_summary_scroll = QScrollArea()
        self.inventory_summary_scroll.setWidgetResizable(True)
        self.inventory_summary_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.inventory_summary_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inventory_summary_scroll.setFixedHeight(58)
        self.inventory_summary_scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        self.inventory_summary_content = QWidget()
        self.inventory_summary_content.setStyleSheet("background-color: transparent;")
        self.inventory_summary_layout = QHBoxLayout(self.inventory_summary_content)
        self.inventory_summary_layout.setContentsMargins(0, 0, 0, 0)
        self.inventory_summary_layout.setSpacing(10)
        self.inventory_summary_layout.addStretch(1)
        self.inventory_summary_scroll.setWidget(self.inventory_summary_content)
        summary_card_layout.addWidget(self.inventory_summary_scroll)
        layout.addWidget(summary_card)

        table_container = QFrame()
        table_container.setObjectName("inventoryTableCard")
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        self.inventory_table_model = InventoryTableModel()
        self.inventory_table_view = QTableView()
        self.inventory_table_view.setObjectName("inventoryTableView")
        self.inventory_table_view.setModel(self.inventory_table_model)
        self.inventory_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.inventory_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.inventory_table_view.setAlternatingRowColors(True)
        self.inventory_table_view.setShowGrid(False)
        self.inventory_table_view.setWordWrap(False)
        self.inventory_table_view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.inventory_table_view.setSortingEnabled(True)
        self.inventory_table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.inventory_table_view.customContextMenuRequested.connect(self._show_inventory_context_menu)
        self.inventory_table_view.doubleClicked.connect(self._on_inventory_row_double_clicked)
        self.inventory_table_auto_scroll = AutoScrollManager(self)
        self.inventory_table_auto_scroll.install_on_widget(self.inventory_table_view)

        h_header = self.inventory_table_view.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setHighlightSections(False)
        h_header.setSortIndicatorShown(True)
        h_header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h_header.setMinimumSectionSize(90)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col_idx, col_width in ((2, 160), (3, 120), (4, 120)):
            h_header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Interactive)
            self.inventory_table_view.setColumnWidth(col_idx, col_width)
        v_header = self.inventory_table_view.verticalHeader()
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(44)
        v_header.setMinimumSectionSize(40)
        table_layout.addWidget(self.inventory_table_view, 1)

        footer = QFrame()
        footer.setObjectName("inventoryTableFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 9, 16, 9)
        footer_layout.setSpacing(20)
        self.inventory_footer_status = QLabel("Showing 0 frames")
        self.inventory_footer_status.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600; background: transparent;")
        footer_layout.addWidget(self.inventory_footer_status)
        footer_layout.addStretch(1)
        hint_lbl = QLabel("Click headers to sort  |  Double-click to edit  |  Right-click for actions  |  List shows up to 500 rows")
        hint_lbl.setStyleSheet("color: #7b8794; font-size: 11px; background: transparent;")
        footer_layout.addWidget(hint_lbl)
        table_layout.addWidget(footer)
        layout.addWidget(table_container, 1)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(12)

        add_btn = QPushButton(" Add Motorcycle")
        add_btn.setObjectName("inventoryAddBtn")
        add_btn.setIcon(load_icon("fa5s.plus", "#ffffff"))
        add_btn.setIconSize(QSize(12, 12))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_inventory_clicked)

        export_btn = QPushButton(" Export to Excel")
        export_btn.setIcon(load_icon("fa5s.download", "#122033"))
        export_btn.setIconSize(QSize(13, 13))
        export_btn.setProperty("class", "inventorySecondaryBtn")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.clicked.connect(self._on_export_inventory_clicked)

        edit_btn = QPushButton(" Edit Record")
        edit_btn.setObjectName("inventoryEditBtn")
        edit_btn.setIcon(load_icon("fa5s.pen", "#ffffff"))
        edit_btn.setIconSize(QSize(12, 12))
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(self._on_edit_inventory_clicked)

        delete_btn = QPushButton(" Delete Record")
        delete_btn.setObjectName("inventoryDeleteBtn")
        delete_btn.setIcon(load_icon("fa5s.trash-alt", "#ffffff"))
        delete_btn.setIconSize(QSize(12, 12))
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.clicked.connect(self._on_delete_inventory_clicked)

        action_bar.addWidget(add_btn)
        action_bar.addWidget(export_btn)
        action_bar.addStretch(1)
        action_bar.addWidget(edit_btn)
        action_bar.addWidget(delete_btn)
        layout.addLayout(action_bar)

        self._reload_inventory()
        return page

    def _on_sync_and_capture_clicked(self) -> None:
        """Sequential workflow: Import inventory then launch capture browser."""
        # Step 1: Open the Import Dialog
        dialog = WebImportDialog(self)
        dialog.exec()
        
        # Step 2: Automatically trigger capture browser launch after import
        self._on_launch_capture_clicked()

    def _on_launch_capture_clicked(self) -> None:
        """Launches the background capture browser."""
        try:
            # Default to Atlas Honda Portal base URL
            target_url = "https://dealers.ahlportal.com"
            form_capture_service.start_capture_session(target_url)
            QMessageBox.information(self, "Browser Launched", "Capture browser has been launched.\nNavigate to the portal to begin capturing data.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to launch browser: {e}")

    def _on_view_captured_clicked(self) -> None:
        """Switches to the captured data page."""
        self._select_page("captured_data")

    def _on_browser_data_captured(self, chassis: str) -> None:
        """Callback from background service when data is captured."""
        # Use QTimer to ensure this runs on main thread
        QTimer.singleShot(0, lambda: self._handle_background_capture(chassis))

    def _handle_background_capture(self, chassis: str) -> None:
        if not self.isVisible():
            return
            
        # If we are on invoice page, try to auto-fill
        if self.stack.currentWidget() == self._pages.get("invoice"):
            if chassis:
                logger.info(f"DEBUG [bg_capture] Auto-filling chassis: '{chassis}'")
                self.invoice_chassis_input.setText(chassis)
                self._on_chassis_selected(chassis)
                QMessageBox.information(self, "Data Captured", f"Imported details for chassis: {chassis}")
            else:
                QMessageBox.information(self, "Data Captured", "New data was captured from the browser.")
        elif self.stack.currentWidget() == self._pages.get("captured_data"):
            self._reload_captured_data()
            
    def _create_captured_data_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(25)

        # Header
        header_widget = QWidget()
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)
        
        header_v_box = QVBoxLayout()
        header = QLabel("Captured Customer Data")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)
        
        self.captured_last_updated_label = QLabel("Last updated: Never")
        self.captured_last_updated_label.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        header_v_box.addWidget(self.captured_last_updated_label)
        
        header_subtitle = QLabel("Review and manage data captured from the browser sessions.")
        header_subtitle.setStyleSheet("color: #7f8c8d; font-size: 13px;")
        header_v_box.addWidget(header_subtitle)
        
        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)
        
        back_btn = QPushButton("← Back to Inventory")
        back_btn.setObjectName("resetButton")
        back_btn.clicked.connect(lambda: self._select_page("inventory"))
        header_layout.addWidget(back_btn)
        
        layout.addWidget(header_widget)

        # Table
        self.captured_table_model = CapturedDataTableModel()
        self.captured_table_view = QTableView()
        self.captured_table_view.setModel(self.captured_table_model)
        self.captured_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.captured_table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.captured_table_view.verticalHeader().setVisible(False)
        self.captured_table_view.setAlternatingRowColors(True)
        self.captured_table_view.setShowGrid(True)
        self.captured_table_view.setStyleSheet("""
            QTableView { 
                background-color: white; 
                border: 1px solid #e0e0e0; 
                border-radius: 12px; 
                gridline-color: #f1f1f1;
                color: #2c3e50;
            }
            QHeaderView::section {
                background-color: #f8f9fa;
                color: #5a6268;
                padding: 10px;
                border: none;
                border-bottom: 2px solid #e9ecef;
                font-weight: bold;
            }
        """)
        # Install Auto Scroll Manager
        self.captured_table_auto_scroll = AutoScrollManager(self)
        self.captured_table_auto_scroll.install_on_widget(self.captured_table_view)
        
        layout.addWidget(self.captured_table_view, 1)

        # Actions
        btn_bar = QHBoxLayout()
        btn_bar.addStretch(1)
        
        refresh_btn = QPushButton("↻ Refresh List")
        refresh_btn.clicked.connect(self._reload_captured_data)
        btn_bar.addWidget(refresh_btn)
        
        delete_btn = QPushButton("🗑 Delete Selected")
        delete_btn.setStyleSheet("background-color: #e74c3c; color: white;")
        delete_btn.clicked.connect(self._on_delete_captured_clicked)
        btn_bar.addWidget(delete_btn)
        
        layout.addLayout(btn_bar)
        
        return page

    def _reload_captured_data(self) -> None:
        db = SessionLocal()
        try:
            # Query the correct model
            rows = db.query(CapturedData).filter(CapturedData.is_deleted == False).order_by(CapturedData.created_at.desc()).all()
            
            # Diagnostic logging (using print to ensure it shows up in some contexts)
            # print(f"DEBUG: Reloading captured data. Found {len(rows)} records. Timer active: {self._captured_data_timer.isActive()}")
            
            # Update the model and notify the view
            self.captured_table_model.update_rows(rows)
            
            # Ensure the table is visible and updating
            self.captured_table_view.viewport().update()
            
            # Update last updated label
            if hasattr(self, "captured_last_updated_label"):
                now = dt.datetime.now().strftime("%H:%M:%S")
                self.captured_last_updated_label.setText(f"Auto-refreshing: {now}")
                self.captured_last_updated_label.setStyleSheet("color: #27ae60; font-weight: bold; font-size: 11px;") # Green color when active
            
        except Exception as e:
            logger.error(f"CRITICAL: Failed to reload captured data: {e}", exc_info=True)
            if hasattr(self, "captured_last_updated_label"):
                self.captured_last_updated_label.setText(f"Refresh Error: {e}")
                self.captured_last_updated_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
        finally:
            db.close()

    def _on_delete_captured_clicked(self) -> None:
        selection = self.captured_table_view.selectionModel().selectedRows()
        if not selection:
            return
            
        row = selection[0].row()
        record = self.captured_table_model._rows[row]
        
        reply = QMessageBox.question(self, "Confirm Delete", f"Delete captured data for {record.chassis_number}?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                db.query(CapturedData).filter(CapturedData.id == record.id).update({"is_deleted": True})
                db.commit()
                self._reload_captured_data()
            finally:
                db.close()

    def _create_prices_page(self) -> QWidget:
        from app.qt_ui.icons import icon as load_icon

        page = QWidget(self)
        page.setObjectName("pricesPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)

        page.setStyleSheet("""
            QWidget#pricesPage { background-color: #f3f5f8; }
            QLabel#pageHeader { font-size: 24px; font-weight: 700; color: #122033; background: transparent; }
            QLabel#pageSubtitle { font-size: 13px; color: #5c6b7a; background: transparent; }
            QLabel#pricesCountBadge {
                background-color: #122033;
                color: #f6f1e7;
                border: 1px solid #c4a36a;
                border-radius: 14px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QFrame#filterCard {
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 12px;
            }
            QLabel.filterLabel {
                color: #5c6b7a;
                font-weight: 700;
                font-size: 11px;
                text-transform: uppercase;
                letter-spacing: 0.8px;
                background: transparent;
            }
            QFrame#filterCard QLineEdit, QFrame#filterCard QComboBox {
                padding: 8px 12px;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                background-color: #ffffff;
                color: #122033;
                font-size: 13px;
                min-height: 20px;
            }
            QFrame#filterCard QLineEdit:focus, QFrame#filterCard QComboBox:focus {
                border: 1px solid #122033;
            }
            QFrame#pricesTableCard {
                background-color: #ffffff;
                border: 1px solid #dfe4ea;
                border-radius: 12px;
            }
            QTableView#pricesTableView {
                background-color: #ffffff;
                border: none;
                border-top-left-radius: 11px;
                border-top-right-radius: 11px;
                alternate-background-color: #f9fafc;
                selection-background-color: #e6eef8;
                selection-color: #122033;
                font-size: 13px;
                outline: none;
            }
            QTableView#pricesTableView::item {
                padding: 0px 14px;
                border: none;
                border-bottom: 1px solid #eef1f5;
            }
            QTableView#pricesTableView::item:hover {
                background-color: #f7f3ea;
            }
            QTableView#pricesTableView::item:selected {
                background-color: #e6eef8;
                color: #122033;
            }
            QTableView#pricesTableView QHeaderView::section {
                background-color: #122033;
                color: #f6f1e7;
                padding: 12px 14px;
                font-weight: 700;
                text-transform: uppercase;
                font-size: 11px;
                letter-spacing: 0.7px;
                border: none;
                border-right: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: 2px solid #c4a36a;
            }
            QTableView#pricesTableView QHeaderView::section:hover {
                background-color: #1b2f49;
            }
            QFrame#pricesTableFooter {
                background-color: #f8fafc;
                border: none;
                border-top: 1px solid #e6eaf0;
                border-bottom-left-radius: 11px;
                border-bottom-right-radius: 11px;
            }
            QPushButton.pricesSecondaryBtn {
                background-color: #ffffff;
                color: #122033;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 16px;
            }
            QPushButton.pricesSecondaryBtn:hover {
                background-color: #f6f3ec;
                border-color: #c4a36a;
            }
            QPushButton#pricesAddBtn {
                background-color: #1e7e4c;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#pricesAddBtn:hover { background-color: #17663d; }
            QPushButton#pricesEditBtn {
                background-color: #1f4068;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#pricesEditBtn:hover { background-color: #163050; }
            QPushButton#pricesDeleteBtn {
                background-color: #c0392b;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }
            QPushButton#pricesDeleteBtn:hover { background-color: #a93226; }
        """)

        # Header
        header_widget = QWidget()
        header_widget.setObjectName("pricesHeader")
        header_widget.setStyleSheet("QWidget#pricesHeader { background: transparent; }")
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header_v_box = QVBoxLayout()
        header_v_box.setSpacing(4)
        header = QLabel("Motorcycle Price List")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)

        header_subtitle = QLabel("Configure and manage base prices and tax structures for each model.")
        header_subtitle.setObjectName("pageSubtitle")
        header_v_box.addWidget(header_subtitle)

        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)

        self.prices_count_badge = QLabel("0 Active Models")
        self.prices_count_badge.setObjectName("pricesCountBadge")
        header_layout.addWidget(self.prices_count_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_widget)

        # Filter Card
        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(20, 16, 20, 16)
        filter_layout.setSpacing(16)

        search_box = QVBoxLayout()
        search_box.setSpacing(6)
        search_lbl = QLabel("Search Models or Colors")
        search_lbl.setProperty("class", "filterLabel")
        search_box.addWidget(search_lbl)
        self.prices_search_input = QLineEdit()
        self.prices_search_input.setPlaceholderText("Model name or color (e.g. CD70, BLACK)...")
        self.prices_search_input.setClearButtonEnabled(True)
        self.prices_search_input.setMinimumWidth(320)
        self.prices_search_input.textChanged.connect(self._reload_prices)
        search_box.addWidget(self.prices_search_input)
        filter_layout.addLayout(search_box)

        color_box = QVBoxLayout()
        color_box.setSpacing(6)
        color_lbl = QLabel("Color Filter")
        color_lbl.setProperty("class", "filterLabel")
        color_box.addWidget(color_lbl)
        self.prices_color_filter = QComboBox()
        self.prices_color_filter.addItem("All Colors")
        self.prices_color_filter.setMinimumWidth(160)
        self.prices_color_filter.currentTextChanged.connect(self._reload_prices)
        color_box.addWidget(self.prices_color_filter)
        filter_layout.addLayout(color_box)

        filter_layout.addStretch(1)

        clear_btn = QPushButton("Clear Filters")
        clear_btn.setProperty("class", "pricesSecondaryBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_price_filters)
        filter_layout.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignBottom)

        refresh_btn = QPushButton(" Reload")
        refresh_btn.setIcon(load_icon("fa5s.sync-alt", "#122033"))
        refresh_btn.setIconSize(QSize(13, 13))
        refresh_btn.setProperty("class", "pricesSecondaryBtn")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_prices)
        filter_layout.addWidget(refresh_btn, 0, Qt.AlignmentFlag.AlignBottom)

        layout.addWidget(filter_card)

        # Table Section
        table_container = QFrame()
        table_container.setObjectName("pricesTableCard")
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        self.prices_table_model = PricesTableModel()
        self.prices_table_view = QTableView()
        self.prices_table_view.setObjectName("pricesTableView")
        self.prices_table_view.setModel(self.prices_table_model)
        self.prices_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.prices_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.prices_table_view.setAlternatingRowColors(True)
        self.prices_table_view.setShowGrid(False)
        self.prices_table_view.setWordWrap(False)
        self.prices_table_view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.prices_table_view.setSortingEnabled(True)
        self.prices_table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.prices_table_view.customContextMenuRequested.connect(self._show_price_context_menu)
        self.prices_table_view.doubleClicked.connect(self._on_price_row_double_clicked)

        # Balanced column widths so Model Name & Color never clip and Effective Date doesn't waste half the table
        h_header = self.prices_table_view.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setHighlightSections(False)
        h_header.setSortIndicatorShown(True)
        h_header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h_header.setMinimumSectionSize(110)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col_idx, col_width in ((2, 138), (3, 128), (4, 134), (5, 146), (6, 140)):
            h_header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Interactive)
            self.prices_table_view.setColumnWidth(col_idx, col_width)

        v_header = self.prices_table_view.verticalHeader()
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(44)
        v_header.setMinimumSectionSize(40)

        table_layout.addWidget(self.prices_table_view, 1)

        # Table Footer Strip
        footer = QFrame()
        footer.setObjectName("pricesTableFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 9, 16, 9)
        footer_layout.setSpacing(20)

        self.prices_footer_status = QLabel("Showing 0 models")
        self.prices_footer_status.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600; background: transparent;")
        footer_layout.addWidget(self.prices_footer_status)

        footer_layout.addStretch(1)

        self.prices_footer_range = QLabel("")
        self.prices_footer_range.setStyleSheet("color: #5c6b7a; font-size: 12px; background: transparent;")
        footer_layout.addWidget(self.prices_footer_range)

        hint_lbl = QLabel("Click headers to sort  |  Double-click to edit  |  Right-click for actions")
        hint_lbl.setStyleSheet("color: #7b8794; font-size: 11px; background: transparent;")
        footer_layout.addWidget(hint_lbl)

        table_layout.addWidget(footer)
        layout.addWidget(table_container, 1)

        # Action Buttons
        action_bar = QHBoxLayout()
        action_bar.setSpacing(12)

        export_btn = QPushButton(" Export to Excel")
        export_btn.setIcon(load_icon("fa5s.download", "#122033"))
        export_btn.setIconSize(QSize(13, 13))
        export_btn.setProperty("class", "pricesSecondaryBtn")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.clicked.connect(self._on_export_prices_clicked)

        import_btn = QPushButton(" Import from Excel")
        import_btn.setIcon(load_icon("fa5s.upload", "#122033"))
        import_btn.setIconSize(QSize(13, 13))
        import_btn.setProperty("class", "pricesSecondaryBtn")
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.clicked.connect(self._on_import_prices_clicked)

        add_btn = QPushButton(" New Price")
        add_btn.setObjectName("pricesAddBtn")
        add_btn.setIcon(load_icon("fa5s.plus", "#ffffff"))
        add_btn.setIconSize(QSize(12, 12))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_price_clicked)

        edit_btn = QPushButton(" Edit Price")
        edit_btn.setObjectName("pricesEditBtn")
        edit_btn.setIcon(load_icon("fa5s.pen", "#ffffff"))
        edit_btn.setIconSize(QSize(12, 12))
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(self._on_edit_price_clicked)

        delete_btn = QPushButton(" Delete Price")
        delete_btn.setObjectName("pricesDeleteBtn")
        delete_btn.setIcon(load_icon("fa5s.trash-alt", "#ffffff"))
        delete_btn.setIconSize(QSize(12, 12))
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.clicked.connect(self._on_delete_price_clicked)

        action_bar.addWidget(export_btn)
        action_bar.addWidget(import_btn)
        action_bar.addStretch(1)
        action_bar.addWidget(add_btn)
        action_bar.addWidget(edit_btn)
        action_bar.addWidget(delete_btn)
        layout.addLayout(action_bar)

        self._reload_prices()

        return page

    def _clear_price_filters(self) -> None:
        if hasattr(self, "prices_search_input"):
            self.prices_search_input.blockSignals(True)
            self.prices_search_input.clear()
            self.prices_search_input.blockSignals(False)
        if hasattr(self, "prices_color_filter"):
            self.prices_color_filter.blockSignals(True)
            self.prices_color_filter.setCurrentIndex(0)
            self.prices_color_filter.blockSignals(False)
        self._reload_prices()

    def _show_price_context_menu(self, pos: QPoint) -> None:
        index = self.prices_table_view.indexAt(pos)
        if not index.isValid():
            return
        self.prices_table_view.selectRow(index.row())
        row_data = self.prices_table_model._rows[index.row()]

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                padding: 4px;
                color: #122033;
                font-size: 13px;
            }
            QMenu::item {
                padding: 7px 20px 7px 14px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background-color: #f3ead6;
                color: #122033;
            }
            QMenu::separator {
                height: 1px;
                background: #e6eaf0;
                margin: 4px 8px;
            }
        """)
        edit_act = menu.addAction("Edit Price")
        copy_act = menu.addAction("Copy Price Summary")
        new_act = menu.addAction("New Price")
        menu.addSeparator()
        del_act = menu.addAction("Delete Price")

        chosen = menu.exec(self.prices_table_view.viewport().mapToGlobal(pos))
        if chosen == edit_act:
            self._on_edit_price_clicked()
        elif chosen == copy_act:
            eff = row_data.effective_date.strftime("%Y-%m-%d") if row_data.effective_date else "N/A"
            color_part = f" ({row_data.color})" if row_data.color else ""
            summary = (
                f"{row_data.model}{color_part} | "
                f"Base: Rs. {row_data.base_price:,.2f} | "
                f"Sales Tax: Rs. {row_data.tax:,.2f} | "
                f"Further Tax: Rs. {row_data.levy:,.2f} | "
                f"Total: Rs. {row_data.total:,.2f} | "
                f"Effective: {eff}"
            )
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(summary)
            if hasattr(self, "prices_footer_status"):
                self.prices_footer_status.setText(f"Copied price summary for {row_data.model}")
        elif chosen == new_act:
            self._on_add_price_clicked()
        elif chosen == del_act:
            self._on_delete_price_clicked()

    def _reload_prices(self) -> None:
        search = self.prices_search_input.text().strip().lower() if hasattr(self, "prices_search_input") else ""
        selected_color = (
            self.prices_color_filter.currentText().strip().upper()
            if hasattr(self, "prices_color_filter")
            else "ALL COLORS"
        )

        db = SessionLocal()
        all_rows: List[PriceRow] = []
        color_options: set[str] = set()
        try:
            from app.db.models import Price, ProductModel
            rows = (
                db.query(Price)
                .join(ProductModel)
                .filter(Price.expiration_date.is_(None))
                .order_by(ProductModel.model_name, Price.id)
                .all()
            )

            for p in rows:
                color = ""
                parts: List[str] = []
                opt = getattr(p, "optional_features", None)
                if opt and isinstance(opt, dict):
                    raw = opt.get("colors") or opt.get("color") or ""
                    raw_str = str(raw or "")
                    for part in raw_str.split(","):
                        value = re.sub(r"[^A-Za-z]", "", (part or "")).upper()
                        if value and value not in parts:
                            parts.append(value)
                    color = ", ".join(parts) if parts else ""
                    color_options.update(parts)
                all_rows.append(
                    PriceRow(
                        id=p.id,
                        model=p.product_model.model_name,
                        color=color,
                        base_price=p.base_price,
                        tax=p.tax_amount,
                        levy=p.levy_amount,
                        total=p.total_price,
                        effective_date=p.effective_date
                    )
                )
        except Exception as e:
            logger.error(f"Error reloading prices: {e}")
        finally:
            db.close()

        # Refresh color filter choices without losing the user's current pick
        if hasattr(self, "prices_color_filter"):
            current = self.prices_color_filter.currentText()
            items = ["All Colors"] + sorted(color_options)
            existing = [self.prices_color_filter.itemText(i) for i in range(self.prices_color_filter.count())]
            if items != existing:
                self.prices_color_filter.blockSignals(True)
                self.prices_color_filter.clear()
                self.prices_color_filter.addItems(items)
                idx = self.prices_color_filter.findText(current)
                self.prices_color_filter.setCurrentIndex(idx if idx >= 0 else 0)
                self.prices_color_filter.blockSignals(False)
                selected_color = self.prices_color_filter.currentText().strip().upper()

        data: List[PriceRow] = []
        for r in all_rows:
            if search and search not in (r.model or "").lower() and search not in (r.color or "").lower():
                continue
            if selected_color and selected_color != "ALL COLORS":
                row_colors = [c.strip().upper() for c in (r.color or "").split(",") if c.strip()]
                if selected_color not in row_colors:
                    continue
            data.append(r)

        self.prices_table_model.update_rows(data)

        total_all = len(all_rows)
        shown = len(data)
        if hasattr(self, "prices_count_badge"):
            noun = "Model" if total_all == 1 else "Models"
            self.prices_count_badge.setText(f"{total_all} Active {noun}")
        if hasattr(self, "prices_footer_status"):
            if shown == total_all:
                self.prices_footer_status.setText(f"Showing {shown} active {'model' if shown == 1 else 'models'}")
            else:
                self.prices_footer_status.setText(f"Showing {shown} of {total_all} active models")
        if hasattr(self, "prices_footer_range"):
            if data:
                low = min(r.total for r in data)
                high = max(r.total for r in data)
                self.prices_footer_range.setText(f"Total Price Range: Rs. {low:,.0f} – Rs. {high:,.0f}")
            else:
                self.prices_footer_range.setText("")

    def _on_price_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._on_edit_price_clicked()

    def _on_add_price_clicked(self) -> None:
        self._open_price_dialog()

    def _on_edit_price_clicked(self) -> None:
        selection = self.prices_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a price record to edit.")
            return
        
        row_index = selection[0].row()
        row_data = self.prices_table_model._rows[row_index]
        self._open_price_dialog(row_data)

    def _on_delete_price_clicked(self) -> None:
        selection = self.prices_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a record to delete.")
            return
            
        row_index = selection[0].row()
        row_data = self.prices_table_model._rows[row_index]
        
        reply = QMessageBox.question(
            self, 
            "Confirm Delete", 
            f"Are you sure you want to delete the price record for {row_data.model}?\nThis will mark the current price as expired.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                from app.db.models import Price
                price = db.query(Price).filter(Price.id == row_data.id).first()
                if price:
                    # Soft delete by setting expiration date
                    price.expiration_date = dt.datetime.utcnow()
                    db.commit()
                    QMessageBox.information(self, "Deleted", "Price record has been expired.")
                    self._reload_prices()
                else:
                    QMessageBox.warning(self, "Error", "Record not found.")
            except Exception as e:
                db.rollback()
                logger.error(f"Error deleting price: {e}")
                QMessageBox.critical(self, "Error", f"Failed to delete record: {e}")
            finally:
                db.close()

    def _on_export_prices_clicked(self) -> None:
        """Exports whatever is currently shown in the price table (respects
        the active search filter) to an .xlsx file."""
        from PyQt6.QtWidgets import QFileDialog
        from openpyxl import Workbook

        rows = self.prices_table_model._rows
        if not rows:
            QMessageBox.warning(self, "Nothing to Export", "There are no prices to export.")
            return

        file_path, _ = QFileDialog.getSaveFileName(self, "Export Prices", "prices.xlsx", "Excel Files (*.xlsx)")
        if not file_path:
            return

        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Prices"
            ws.append(["Model Name", "Color", "Base Price", "Sales Tax", "Further Tax", "Total Price", "Effective Date"])
            for r in rows:
                ws.append([
                    r.model, r.color, r.base_price, r.tax, r.levy, r.total,
                    r.effective_date.strftime("%Y-%m-%d") if r.effective_date else "",
                ])
            wb.save(file_path)
            self._show_success("Export Complete", f"Exported {len(rows)} price(s) to:\n{file_path}")
        except Exception as e:
            logger.error(f"Failed to export prices: {e}", exc_info=True)
            self._show_error("Export Error", f"Failed to export prices: {e}")

    def _on_import_prices_clicked(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        file_path, _ = QFileDialog.getOpenFileName(self, "Import Prices", "", "Excel Files (*.xlsx *.xls *.xlsm)")
        if not file_path:
            return

        try:
            from app.services.excel_service import parse_recipients
            raw_rows, headers = parse_recipients(file_path)
        except Exception as e:
            logger.error(f"Failed to read Excel file for price import: {e}", exc_info=True)
            self._show_error("Read Error", f"Could not read the Excel file:\n{e}")
            return

        if not raw_rows:
            QMessageBox.warning(self, "Empty File", "No data rows were found in that file.")
            return

        parsed_rows = price_service.parse_import_rows(raw_rows)
        dialog = PriceImportPreviewDialog(parsed_rows, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._reload_prices()

    def _open_price_dialog(self, row_data: PriceRow | None = None) -> None:
        db = SessionLocal()
        try:
            from app.db.models import Price, ProductModel
            
            dialog = QDialog(self)
            dialog.setWindowTitle("Edit Price" if row_data else "Add New Price")
            dialog.setMinimumSize(450, 500)
            dialog.setStyleSheet("""
                QDialog { background-color: #f8f9fa; }
                QLabel { font-weight: bold; color: #2c3e50; }
                QLineEdit, QComboBox { padding: 8px; border: 1px solid #ced4da; border-radius: 4px; }
            """)

            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(30, 30, 30, 30)
            layout.setSpacing(15)

            form_grid = QGridLayout()
            form_grid.setSpacing(12)

            # Model Name
            form_grid.addWidget(QLabel("Model Name:"), 0, 0)
            model_combo = QComboBox()
            models = db.query(ProductModel).order_by(ProductModel.model_name).all()
            for m in models:
                model_combo.addItem(m.model_name, m.id)
            
            if row_data:
                idx = model_combo.findText(row_data.model)
                if idx >= 0:
                    model_combo.setCurrentIndex(idx)
                    model_combo.setEnabled(False) # Don't change model on edit
            form_grid.addWidget(model_combo, 0, 1)

            # Color
            form_grid.addWidget(QLabel("Color:"), 1, 0)
            color_input = QLineEdit(row_data.color if row_data else "")
            form_grid.addWidget(color_input, 1, 1)

            color_error = QLabel("")
            color_error.setStyleSheet("color: #e74c3c; font-weight: normal;")
            form_grid.addWidget(color_error, 2, 1)

            def set_color_error(message: str) -> None:
                color_error.setText(message or "")
                if message:
                    color_input.setStyleSheet("border: 1px solid #e74c3c; border-radius: 4px; padding: 8px;")
                else:
                    color_input.setStyleSheet("")

            def _sanitize_color_text(raw: str) -> tuple[str, bool, bool]:
                raw_str = str(raw or "")
                ends_with_comma = raw_str.rstrip().endswith(",")
                filtered = re.sub(r"[^A-Za-z,\\s]", "", raw_str)
                had_invalid = filtered != raw_str
                uppered = "".join((ch.upper() if ch.isalpha() else ch) for ch in filtered)
                collapsed = re.sub(r"\\s+", "", uppered)
                collapsed = re.sub(r",+", ",", collapsed)
                collapsed = collapsed.lstrip(",")
                if ends_with_comma and collapsed and not collapsed.endswith(","):
                    collapsed = f"{collapsed},"
                is_typing_partial = collapsed.endswith(",")
                return collapsed, had_invalid, is_typing_partial

            def parse_colors(raw: str) -> tuple[List[str], bool]:
                normalized, had_invalid, _ = _sanitize_color_text(raw)
                colors: List[str] = []
                for part in normalized.split(","):
                    value = (part or "").strip()
                    if not value:
                        continue
                    if not re.fullmatch(r"[A-Z]+", value):
                        had_invalid = True
                        continue
                    if value not in colors:
                        colors.append(value)
                return colors, had_invalid

            def normalize_color_entry() -> None:
                raw = color_input.text() or ""
                normalized, had_invalid, is_typing_partial = _sanitize_color_text(raw)
                if normalized != raw:
                    color_input.blockSignals(True)
                    color_input.setText(normalized)
                    color_input.blockSignals(False)
                if had_invalid:
                    set_color_error("Use comma-separated colors with letters A-Z only (e.g., RED,BLACK,BLUE). Invalid characters were removed.")
                else:
                    set_color_error("")

            color_input.textChanged.connect(normalize_color_entry)
            normalize_color_entry()

            # Base Price
            form_grid.addWidget(QLabel("Base Price:"), 3, 0)
            base_input = QLineEdit(str(row_data.base_price) if row_data else "0")
            form_grid.addWidget(base_input, 3, 1)

            # Sales Tax
            form_grid.addWidget(QLabel("Sales Tax:"), 4, 0)
            tax_input = QLineEdit(str(row_data.tax) if row_data else "0")
            form_grid.addWidget(tax_input, 4, 1)

            # Further Tax
            form_grid.addWidget(QLabel("Further Tax/Levy:"), 5, 0)
            levy_input = QLineEdit(str(row_data.levy) if row_data else "0")
            form_grid.addWidget(levy_input, 5, 1)

            # Total Price (Auto calculated)
            form_grid.addWidget(QLabel("Total Price:"), 6, 0)
            total_lbl = QLabel(f"Rs. {row_data.total:,.2f}" if row_data else "Rs. 0.00")
            total_lbl.setStyleSheet("color: #27ae60; font-size: 16px;")
            form_grid.addWidget(total_lbl, 6, 1)

            def update_total():
                try:
                    b = float(base_input.text() or 0)
                    t = float(tax_input.text() or 0)
                    l = float(levy_input.text() or 0)
                    total = b + t + l
                    total_lbl.setText(f"Rs. {total:,.2f}")
                except ValueError:
                    pass

            base_input.textChanged.connect(update_total)
            tax_input.textChanged.connect(update_total)
            levy_input.textChanged.connect(update_total)

            layout.addLayout(form_grid)
            layout.addStretch(1)

            btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            btn_box.accepted.connect(dialog.accept)
            btn_box.rejected.connect(dialog.reject)
            layout.addWidget(btn_box)

            if dialog.exec() == QDialog.DialogCode.Accepted:
                colors, _ = parse_colors(color_input.text() or "")
                if not colors:
                    QMessageBox.warning(dialog, "Validation Error", "Color is required. Enter one or more colors separated by commas (e.g., RED,BLACK,BLUE).")
                    return
                colors_str = ",".join(colors)

                b = float(base_input.text() or 0)
                t = float(tax_input.text() or 0)
                l = float(levy_input.text() or 0)
                model_id = model_combo.currentData()
                
                # If editing, expire old price and create new one (Audit trail)
                now = dt.datetime.utcnow()
                if row_data:
                    old_price = db.query(Price).filter(Price.id == row_data.id).first()
                    if old_price:
                        old_price.expiration_date = now

                active_prices = db.query(Price).filter(
                    Price.product_model_id == model_id,
                    Price.expiration_date.is_(None),
                ).all()
                for ap in active_prices:
                    opt = getattr(ap, "optional_features", None)
                    ap_colors: List[str] = []
                    if opt and isinstance(opt, dict):
                        raw = opt.get("colors") or opt.get("color") or ""
                        raw_str = str(raw or "")
                        for part in raw_str.split(","):
                            value = re.sub(r"[^A-Za-z]", "", (part or "")).upper()
                            if value and value not in ap_colors:
                                ap_colors.append(value)
                    if any(c in colors for c in ap_colors):
                        ap.expiration_date = now
                
                new_price = Price(
                    product_model_id=model_id,
                    base_price=b,
                    tax_amount=t,
                    levy_amount=l,
                    total_price=b + t + l,
                    optional_features={"color": colors_str, "colors": colors_str},
                    effective_date=now,
                )
                db.add(new_price)
                db.commit()
                QMessageBox.information(self, "Success", "Price record updated successfully.")
                self._reload_prices()

        except Exception as e:
            db.rollback()
            logger.error(f"Error saving price: {e}")
            QMessageBox.critical(self, "Error", f"Failed to save price: {e}")
        finally:
            db.close()

    def _load_invoice_models(self) -> None:
        prices = price_service.get_all_active_prices()
        models: List[str] = []
        for p in prices:
            if p.product_model and p.product_model.model_name and p.product_model.model_name not in models:
                models.append(p.product_model.model_name)
        self.invoice_model_combo.clear()
        self.invoice_model_combo.addItem("")
        for name in models:
            self.invoice_model_combo.addItem(name)
        self.invoice_color_combo.clear()

        # Dropdown CONTENTS are unchanged (still priced models only - zero
        # risk to the pricing logic that feeds invoice_amount_spin). This
        # only makes the omission discoverable: _recalculate_invoice_totals
        # already has a working fallback (global tax-rate calculation)
        # when no price is selected, it just wasn't obvious that entering
        # Amount manually for an unlisted model was a supported path.
        try:
            from app.db.models import ProductModel
            db_mc = SessionLocal()
            try:
                all_model_count = db_mc.query(ProductModel).count()
            finally:
                db_mc.close()
            missing_count = max(0, all_model_count - len(models))
            if missing_count:
                self.invoice_model_combo.setToolTip(
                    f"{missing_count} model(s) have no active price and aren't listed here - "
                    "enter Amount manually below if selling one."
                )
            else:
                self.invoice_model_combo.setToolTip("")
        except Exception as e:
            logger.error(f"Error checking for unpriced models: {e}")

    def _generate_invoice_number(self) -> None:
        if not hasattr(self, "invoice_number_input"):
            return
        db = SessionLocal()
        try:
            next_inv_num = invoice_service.generate_next_invoice_number(db)
            if self.invoice_number_input.text() != next_inv_num:
                self.invoice_number_input.setText(next_inv_num)
        except Exception as exc:
            logger.error("Error generating invoice number: %s", exc)
            self.invoice_number_input.setText("ERROR")
        finally:
            db.close()

    def eventFilter(self, obj: QWidget, event) -> bool:
        # Handle Enter key for QComboBox navigation
        if isinstance(obj, QComboBox) and event.type() == event.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.focusNextChild()
                return True

        return super().eventFilter(obj, event)

    def _on_invoice_model_changed(self, model_name: str) -> None:
        if not model_name:
            self.invoice_color_combo.clear()
            self._invoice_current_price = None
            self._update_invoice_stock_hint()
            return
        prices = price_service.get_active_prices_for_model(model_name)
        if not prices:
            self.invoice_color_combo.clear()
            self._invoice_current_price = None
            self._update_invoice_stock_hint()
            return
        colors: List[str] = []
        for price in prices:
            opt = getattr(price, "optional_features", None)
            if opt and isinstance(opt, dict):
                colors_str = opt.get("colors") or ""
                if colors_str:
                    for part in colors_str.split(","):
                        value = part.strip()
                        if value and value not in colors:
                            colors.append(value)
        self.invoice_color_combo.blockSignals(True)
        self.invoice_color_combo.clear()
        if colors:
            for c in colors:
                self.invoice_color_combo.addItem(c)
            self.invoice_color_combo.setCurrentIndex(0)
            self.invoice_color_combo.blockSignals(False)
            self._on_invoice_color_changed(self.invoice_color_combo.currentText())
            if hasattr(self, "_invoice_validation"):
                self._invoice_validation.refresh()      # the list was filled with signals blocked
        else:
            self.invoice_color_combo.blockSignals(False)
            price = prices[0]
            self._invoice_current_price = price
            self.invoice_amount_spin.setValue(float(price.base_price or 0))
            self._recalculate_invoice_totals()
            self._update_invoice_stock_hint()

    def _on_invoice_color_changed(self, color: str) -> None:
        model_name = self.invoice_model_combo.currentText()
        if not model_name or not color:
            self._update_invoice_stock_hint()
            return
        price = price_service.get_price_by_model_and_color(model_name, color)
        self._invoice_current_price = price
        if price:
            self.invoice_amount_spin.blockSignals(True)
            self.invoice_amount_spin.setValue(float(price.base_price or 0))
            self.invoice_amount_spin.blockSignals(False)
            self._recalculate_invoice_totals()
        self._update_invoice_stock_hint()

    def _update_invoice_stock_hint(self) -> None:
        """Live IN_STOCK count for the current Model+Color - purely
        informational, never changes submit eligibility (that's governed
        solely by _check_invoice_form_completeness/_validate_invoice_form,
        unchanged)."""
        model_name = self.invoice_model_combo.currentText().strip()
        color = self.invoice_color_combo.currentText().strip().upper()
        if not model_name or not color:
            self.invoice_stock_hint_label.clear()
            return
        db = SessionLocal()
        try:
            model_obj = db.query(ProductModel).filter(ProductModel.model_name == model_name).first()
            count = 0
            if model_obj:
                count = db.query(Motorcycle).filter(
                    Motorcycle.product_model_id == model_obj.id,
                    Motorcycle.color == color,
                    Motorcycle.status == "IN_STOCK",
                ).count()
        finally:
            db.close()
        if count > 0:
            self.invoice_stock_hint_label.setText(f"✓ {count} in stock")
            self.invoice_stock_hint_label.setStyleSheet("color: #27ae60; font-size: 11px;")
        else:
            self.invoice_stock_hint_label.setText("⚠ Out of stock")
            self.invoice_stock_hint_label.setStyleSheet("color: #e67e22; font-size: 11px;")

    def _refresh_invoice_pct_label(self) -> None:
        """Shows the PCT code this form will send, which comes from FBR settings."""
        if not hasattr(self, "invoice_pct_label"):
            return
        try:
            raw = str(settings_service.get_active_settings().get("pct_code") or "").strip()
        except Exception:
            raw = ""
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) == 8:
            self.invoice_pct_label.setText(f"PCT code sent to FBR: {raw}")
            self.invoice_pct_label.setStyleSheet("color: #5c6b7a; font-size: 12px;")
        else:
            self.invoice_pct_label.setText(
                "PCT code in FBR settings is missing or not 8 digits. Fix it in Settings before submitting."
            )
            self.invoice_pct_label.setStyleSheet("color: #c0392b; font-size: 12px; font-weight: 600;")

    def _invoice_pct_digits(self) -> str:
        try:
            raw = str(settings_service.get_active_settings().get("pct_code") or "")
        except Exception:
            raw = ""
        return "".join(ch for ch in raw if ch.isdigit())

    def _recalculate_invoice_totals(self) -> None:
        try:
            from app.services.money import money
            qty = money(self.invoice_quantity_spin.value())
            amount_excl = money(self.invoice_amount_spin.value())
            focused = self.focusWidget()
            
            tax_charged = 0.0
            total_further_tax = 0.0
            
            # Use current price if available, but respect manual overrides if focused
            if self._invoice_current_price:
                tax_per_unit = money(getattr(self._invoice_current_price, "tax_amount", 0) or 0)
                further_per_unit = money(getattr(self._invoice_current_price, "levy_amount", 0) or 0)
                
                # Fallback: If levy is 0 in DB, calculate 3% further tax
                if further_per_unit == 0 and amount_excl > 0:
                    further_per_unit = money(amount_excl * money("0.03"))
                    logger.debug(f"Applied 3% fallback further tax: {further_per_unit}")

                tax_charged = money(tax_per_unit * qty)
                total_further_tax = money(further_per_unit * qty)
            else:
                settings = settings_service.get_active_settings()
                tax_rate = money(settings.get("tax_rate", 18.0))
                sale_value = money(amount_excl * qty)
                tax_charged = money(sale_value * tax_rate / money(100))
                
                # Default further tax logic for manual entry or missing price records
                # If no price record exists, default to 3% further tax if the field is currently 0.
                # Otherwise, preserve the user's manual entry.
                current_val = money(self.invoice_further_tax_spin.value())
                if current_val == 0 and sale_value > 0:
                    total_further_tax = money(sale_value * money("0.03"))
                else:
                    total_further_tax = current_val

            # Manual override prioritization:
            # If a spin box is focused AND the signal sender is NOT the spin box itself
            # (to avoid overwriting what user is currently typing)
            sender = self.sender()
            
            if focused is self.invoice_tax_spin or sender is self.invoice_tax_spin:
                tax_charged = money(self.invoice_tax_spin.value())
            
            if focused is self.invoice_further_tax_spin or sender is self.invoice_further_tax_spin:
                total_further_tax = money(self.invoice_further_tax_spin.value())

            sale_value_total = money(amount_excl * qty)
            total_amount = money(sale_value_total + tax_charged + total_further_tax)
            tax_charged = float(tax_charged)
            total_further_tax = float(total_further_tax)
            total_amount = float(total_amount)
            
            # Update UI components safely - only update if the value changed and it's not the sender
            if sender is not self.invoice_tax_spin:
                self.invoice_tax_spin.blockSignals(True)
                self.invoice_tax_spin.setValue(tax_charged)
                self.invoice_tax_spin.blockSignals(False)
                
            if sender is not self.invoice_further_tax_spin:
                self.invoice_further_tax_spin.blockSignals(True)
                self.invoice_further_tax_spin.setValue(total_further_tax)
                self.invoice_further_tax_spin.blockSignals(False)
                
            if sender is not self.invoice_total_spin:
                self.invoice_total_spin.blockSignals(True)
                self.invoice_total_spin.setValue(total_amount)
                self.invoice_total_spin.blockSignals(False)
                
        except Exception as e:
            logger.error(f"Error recalculating totals: {e}")
            return

    def _on_invoice_buyer_name_changed(self, text: str) -> None:
        if getattr(self.invoice_buyer_name_input, "is_navigating", False):
            return
            
        # If user manually edits name, reset dealer selection flag
        self._is_dealer_selected = False
        
        raw = text
        cleaned = "".join(c for c in raw if c.isalpha() or c.isspace())
        if cleaned != raw:
            upper = cleaned.upper()
            self.invoice_buyer_name_input.blockSignals(True)
            self.invoice_buyer_name_input.setText(upper)
            self.invoice_buyer_name_input.blockSignals(False)
            name = upper.strip()
        else:
            name = cleaned.strip()
            if name and name != name.upper():
                name_upper = name.upper()
                self.invoice_buyer_name_input.blockSignals(True)
                self.invoice_buyer_name_input.setText(name_upper)
                self.invoice_buyer_name_input.blockSignals(False)
                name = name_upper
        if not name:
            return
        self._dealer_search_query = name
        self._dealer_completer_timer.start()

    def _on_invoice_chassis_changed(self, text: str) -> None:
        if getattr(self.invoice_chassis_input, "is_navigating", False):
            return
        chassis = text.strip().upper()
        if chassis != text:
            self.invoice_chassis_input.blockSignals(True)
            self.invoice_chassis_input.setText(chassis)
            self.invoice_chassis_input.blockSignals(False)
        
        if not chassis:
            self._chassis_completer_model.setStringList([])
            return
            
        self._chassis_search_query = chassis
        self._chassis_completer_timer.start()

    def _perform_chassis_search(self) -> None:
        query_text = getattr(self, "_chassis_search_query", "").strip()
        if not query_text:
            self._chassis_completer_model.setStringList([])
            return
            
        db = SessionLocal()
        try:
            # Correlated EXISTS for already-uploaded motorcycles. Equivalent to the
            # NOT IN (subquery) it replaces (motorcycle_id is never NULL here), but
            # MySQL plans it far better - this runs on every pause while typing.
            already_uploaded = db.query(InvoiceItem.id).join(Invoice).filter(
                Invoice.is_fiscalized == True,
                InvoiceItem.motorcycle_id == Motorcycle.id
            ).exists()

            # Search in Motorcycle Inventory - EXCLUDE already uploaded
            results = db.query(Motorcycle.chassis_number).filter(
                Motorcycle.status == "IN_STOCK",
                Motorcycle.chassis_number.ilike(f"%{query_text}%"),
                ~already_uploaded
            ).limit(10).all()
            
            suggestions = [r[0] for r in results]
            
            # Also search in Captured Data - EXCLUDE already uploaded
            # To exclude from captured data, we need to check if the captured chassis 
            # matches any chassis already in fiscalized invoices
            uploaded_chassis = db.query(Motorcycle.chassis_number).join(InvoiceItem).join(Invoice).filter(
                Invoice.is_fiscalized == True
            ).subquery()

            captured_results = db.query(CapturedData.chassis_number).filter(
                CapturedData.is_deleted == False,
                CapturedData.chassis_number.ilike(f"%{query_text}%"),
                ~CapturedData.chassis_number.in_(uploaded_chassis)
            ).limit(10).all()
            
            logger.info(f"DEBUG [chassis_search] query='{query_text}', inventory_results={len(results)}, captured_results={len(captured_results)}, suggestions={suggestions + [r[0] for r in captured_results]}")
            
            for r in captured_results:
                if r[0] not in suggestions:
                    suggestions.append(r[0])
            
            self._chassis_completer_model.setStringList(suggestions)
            if suggestions:
                popup = self.invoice_chassis_completer.popup()
                if popup is not None:
                    popup.setMinimumWidth(self.invoice_chassis_input.width())
                self.invoice_chassis_completer.complete()
        except Exception as e:
            logger.error(f"Chassis search error: {e}")
        finally:
            db.close()

    def _check_stuck_chassis_recovery(self, chassis_upper: str) -> bool:
        """Detects a motorcycle that's stuck SOLD only because a LOCAL
        invoice for it never actually synced to FBR (create_invoice marks a
        matched motorcycle SOLD before attempting the FBR sync, and that
        commits either way - see invoice_service.py). Without this, the
        chassis search still surfaces it, autofill proceeds as if it were a
        normal in-stock bike, and the user only discovers it's blocked at
        Submit time with a bare "already SOLD" error and no way forward.

        Offers two already-existing, already-correct recovery actions
        instead of writing new ones: retry the same invoice's FBR sync
        (_retry_invoice_upload) or release the chassis by deleting that
        local invoice (_delete_invoice, which itself only ever calls
        invoice_service.delete_invoice - never touches create_invoice's own
        SOLD-marking logic).

        Returns True if a blocking dialog was shown (caller should stop -
        chassis field already cleared below), False if this chassis isn't
        stuck this way (caller proceeds with its own normal/soft handling).
        """
        db = SessionLocal()
        try:
            bike = db.query(Motorcycle).filter(Motorcycle.chassis_number == chassis_upper).first()
            if not bike or (bike.status or "").upper() == "IN_STOCK":
                return False

            blocking_invoice = (
                db.query(Invoice)
                .join(InvoiceItem, InvoiceItem.invoice_id == Invoice.id)
                .filter(InvoiceItem.motorcycle_id == bike.id, Invoice.is_fiscalized == False)
                .order_by(Invoice.id.desc())
                .first()
            )
            if not blocking_invoice:
                return False  # Stuck for some other reason - let the generic soft-note handle it.

            msg = QMessageBox(self)
            msg.setWindowTitle("Chassis Blocked by Unsynced Invoice")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setText(
                f"Chassis {chassis_upper} is marked {bike.status} by invoice "
                f"{blocking_invoice.invoice_number}, which never synced to FBR "
                f"(status: {blocking_invoice.sync_status}).\n\n"
                f"Reason: {blocking_invoice.fbr_response_message or 'Unknown'}\n\n"
                "Retry uploading that invoice, or release this chassis to start fresh."
            )
            retry_btn = msg.addButton("Retry FBR Sync", QMessageBox.ButtonRole.ActionRole)
            release_btn = msg.addButton("Release Chassis && Start Fresh", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            msg.exec()

            clicked = msg.clickedButton()
            if clicked is retry_btn:
                self._retry_invoice_upload(blocking_invoice.id)
                self.invoice_chassis_input.clear()
                self.invoice_engine_input.clear()
                self._check_invoice_form_completeness()
            elif clicked is release_btn:
                if self._delete_invoice(blocking_invoice.id, blocking_invoice.invoice_number, confirm=False):
                    self.invoice_chassis_input.clear()
                    self.invoice_engine_input.clear()
                    self._check_invoice_form_completeness()
            else:
                self.invoice_chassis_input.clear()
            return True
        finally:
            db.close()

    def _on_chassis_selected(self, chassis: str) -> None:
        chassis = chassis.strip().upper()
        if not chassis:
            return
            
        db = SessionLocal()
        try:
            # Backend Check: Is this chassis already uploaded to FBR?
            # We check InvoiceItem joined with Invoice to see if it's fiscalized
            from app.db.models import Invoice, InvoiceItem
            already_uploaded = db.query(InvoiceItem).join(Invoice).filter(
                InvoiceItem.motorcycle_id.in_(
                    db.query(Motorcycle.id).filter(Motorcycle.chassis_number == chassis)
                ),
                Invoice.is_fiscalized == True
            ).first()

            if already_uploaded:
                QMessageBox.critical(self, "Duplicate Upload / ڈپلیکیٹ اپ لوڈ", 
                                   f"This Chassis number {chassis} is already uploaded to FBR.\n"
                                   f"FBR Invoice: {already_uploaded.invoice.fbr_invoice_number}")
                self.invoice_chassis_input.clear()
                return

            # 1. Search in Captured Data (Priority for Buyer Info)
            cap = db.query(CapturedData).filter(CapturedData.chassis_number == chassis, CapturedData.is_deleted == False).first()
            logger.info(f"DEBUG [_on_chassis_selected] chassis={chassis}, cap_found={cap is not None}")
            if cap:
                logger.info(f"DEBUG [cap data] cnic='{cap.cnic}' name='{cap.name}' father='{cap.father}' cell='{cap.cell}' addr='{cap.address}' engine='{cap.engine_number}' model='{cap.model}' color='{cap.color}'")
                # Populate Buyer Details
                if cap.cnic: self.invoice_buyer_cnic_input.setText(cap.cnic)
                if cap.name: self.invoice_buyer_name_input.setText(cap.name.upper())
                if cap.father: self.invoice_buyer_father_input.setText(cap.father.upper())
                if cap.cell: self.invoice_buyer_phone_input.setText(cap.cell)
                if cap.address: self.invoice_buyer_address_input.setText(cap.address.upper())
                
                # Populate Vehicle Details from Capture
                if cap.engine_number: self.invoice_engine_input.setText(cap.engine_number.upper())
                
                if cap.model:
                    model_idx = self.invoice_model_combo.findText(cap.model, Qt.MatchFlag.MatchContains)
                    logger.info(f"DEBUG [cap model] model='{cap.model}', model_idx={model_idx}, combo_values={[self.invoice_model_combo.itemText(i) for i in range(self.invoice_model_combo.count())]}")
                    if model_idx < 0:
                        # The model dropdown only lists models that currently
                        # have a configured price (see _load_invoice_models) -
                        # a model with no price yet still needs to be
                        # reflected/selectable here, not silently skipped.
                        self.invoice_model_combo.addItem(cap.model)
                        model_idx = self.invoice_model_combo.findText(cap.model, Qt.MatchFlag.MatchContains)
                    if model_idx >= 0:
                        self.invoice_model_combo.setCurrentIndex(model_idx)

                if cap.color:
                    color_idx = self.invoice_color_combo.findText(cap.color, Qt.MatchFlag.MatchContains)
                    logger.info(f"DEBUG [cap color] color='{cap.color}', color_idx={color_idx}")
                    if color_idx < 0:
                        self.invoice_color_combo.addItem(cap.color)
                        color_idx = self.invoice_color_combo.findText(cap.color, Qt.MatchFlag.MatchContains)
                    if color_idx >= 0:
                        self.invoice_color_combo.setCurrentIndex(color_idx)

            # 2. Search in Motorcycle Inventory (Priority for Pricing)
            bike = db.query(Motorcycle).filter(Motorcycle.chassis_number == chassis).first()
            logger.info(f"DEBUG [_on_chassis_selected] bike_found={bike is not None}")
            if bike:
                if (bike.status or "").upper() != "IN_STOCK" and self._check_stuck_chassis_recovery(chassis):
                    return
                self.invoice_chassis_input.blockSignals(True)
                self.invoice_chassis_input.setText(bike.chassis_number)
                self.invoice_chassis_input.blockSignals(False)

                if bike.engine_number:
                    self.invoice_engine_input.setText(bike.engine_number)
                
                if bike.product_model:
                    model_name = bike.product_model.model_name
                    model_idx = self.invoice_model_combo.findText(model_name)
                    if model_idx < 0:
                        # Same reasoning as the CapturedData branch above:
                        # the dropdown only lists priced models, but this
                        # specific physical motorcycle's own recorded model
                        # must still be reflected here regardless.
                        self.invoice_model_combo.addItem(model_name)
                        model_idx = self.invoice_model_combo.findText(model_name)
                    if model_idx >= 0:
                        self.invoice_model_combo.setCurrentIndex(model_idx)

                if bike.color:
                    color_idx = self.invoice_color_combo.findText(bike.color)
                    if color_idx < 0:
                        self.invoice_color_combo.addItem(bike.color)
                        color_idx = self.invoice_color_combo.findText(bike.color)
                    if color_idx >= 0:
                        self.invoice_color_combo.setCurrentIndex(color_idx)
                
                # Update current price for tax calculations
                if bike.product_model and bike.color:
                    from app.services.price_service import price_service
                    self._invoice_current_price = price_service.get_price_by_model_and_color(
                        bike.product_model.model_name, bike.color
                    )

                if bike.sale_price:
                    self.invoice_amount_spin.setValue(float(bike.sale_price))
                
                self._recalculate_invoice_totals()
            
            self._check_invoice_form_completeness()
                    
        except Exception as e:
            logger.error(f"Chassis selection error: {e}", exc_info=True)
        finally:
            db.close()

    def _on_invoice_father_name_changed(self, text: str) -> None:
        raw = text
        cleaned = "".join(c for c in raw if c.isalpha() or c.isspace())
        if cleaned != raw or cleaned != cleaned.upper():
            upper = cleaned.upper()
            self.invoice_buyer_father_input.blockSignals(True)
            self.invoice_buyer_father_input.setText(upper)
            self.invoice_buyer_father_input.blockSignals(False)

    def _on_invoice_cell_changed(self, text: str) -> None:
        digits = "".join(c for c in text if c.isdigit())
        if len(digits) > 11:
            digits = digits[:11]
        if digits != text:
            self.invoice_buyer_phone_input.blockSignals(True)
            self.invoice_buyer_phone_input.setText(digits)
            self.invoice_buyer_phone_input.blockSignals(False)

    def _perform_dealer_search(self) -> None:
        name = getattr(self, "_dealer_search_query", "").strip()
        if not name:
            self._dealer_completer_model.setStringList([])
            self._dealer_completer_map.clear()
            return
        dealers = dealer_service.search_dealers_by_business_name(name, limit=10)
        suggestions = []
        mapping: Dict[str, int] = {}
        for d in dealers:
            business = (d.business_name or "").upper()
            contact = (d.name or "").upper()
            if business and contact:
                display = f"{business} — {contact}"
            elif business:
                display = business
            elif contact:
                display = contact
            else:
                continue
            suggestions.append(display)
            mapping[display] = d.id
        self._dealer_completer_map = mapping
        self._dealer_completer_model.setStringList(suggestions)
        if suggestions:
            popup = self.invoice_dealer_completer.popup()
            if popup is not None:
                popup.setMinimumWidth(self.invoice_buyer_name_input.width())
            self.invoice_dealer_completer.complete()

    def _on_dealer_business_selected(self, business_name: str) -> None:
        display = business_name.strip()
        if not display:
            return
        dealer_id = self._dealer_completer_map.get(display)
        dealer = None
        if dealer_id is not None:
            dealer = dealer_service.get_dealer_by_id(dealer_id)
        if dealer is None:
            parts = display.split(" — ", 1)
            key_name = parts[0].strip() if parts else ""
            if key_name:
                dealer = dealer_service.get_dealer_by_business_name(key_name)
        if not dealer:
            return
            
        self._is_dealer_selected = True
        self.invoice_buyer_name_input.blockSignals(True)
        if dealer.name:
            self.invoice_buyer_name_input.setText(dealer.name.upper())
        self.invoice_buyer_name_input.blockSignals(False)
        if dealer.cnic:
            self.invoice_buyer_cnic_input.blockSignals(True)
            self.invoice_buyer_cnic_input.setText(dealer.cnic)
            self.invoice_buyer_cnic_input.blockSignals(False)
        if dealer.father_name:
            self.invoice_buyer_father_input.blockSignals(True)
            self.invoice_buyer_father_input.setText(dealer.father_name.upper())
            self.invoice_buyer_father_input.blockSignals(False)
        if dealer.phone:
            self.invoice_buyer_phone_input.blockSignals(True)
            self.invoice_buyer_phone_input.setText(dealer.phone)
            self.invoice_buyer_phone_input.blockSignals(False)
        if dealer.address:
            self.invoice_buyer_address_input.blockSignals(True)
            self.invoice_buyer_address_input.setText(dealer.address.upper())
            self.invoice_buyer_address_input.blockSignals(False)
        if dealer.ntn:
            self.invoice_buyer_ntn_input.blockSignals(True)
            self.invoice_buyer_ntn_input.setText(dealer.ntn)
            self.invoice_buyer_ntn_input.blockSignals(False)
            
        self._recalculate_invoice_totals()
        self._check_invoice_form_completeness()

    def _open_dealer_search_dialog(self) -> None:
        dialog = DealerSearchDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        dealer = dialog.selected_dealer
        if dealer is None:
            return
            
        self._is_dealer_selected = True
        self.invoice_buyer_name_input.blockSignals(True)
        if dealer.name:
            self.invoice_buyer_name_input.setText(dealer.name.upper())
        self.invoice_buyer_name_input.blockSignals(False)
        if dealer.cnic:
            self.invoice_buyer_cnic_input.blockSignals(True)
            self.invoice_buyer_cnic_input.setText(dealer.cnic)
            self.invoice_buyer_cnic_input.blockSignals(False)
        if dealer.father_name:
            self.invoice_buyer_father_input.blockSignals(True)
            self.invoice_buyer_father_input.setText(dealer.father_name.upper())
            self.invoice_buyer_father_input.blockSignals(False)
        if dealer.phone:
            self.invoice_buyer_phone_input.blockSignals(True)
            self.invoice_buyer_phone_input.setText(dealer.phone)
            self.invoice_buyer_phone_input.blockSignals(False)
        if dealer.address:
            self.invoice_buyer_address_input.blockSignals(True)
            self.invoice_buyer_address_input.setText(dealer.address.upper())
            self.invoice_buyer_address_input.blockSignals(False)
        if dealer.ntn:
            self.invoice_buyer_ntn_input.blockSignals(True)
            self.invoice_buyer_ntn_input.setText(dealer.ntn)
            self.invoice_buyer_ntn_input.blockSignals(False)

        self._recalculate_invoice_totals()
        self._check_invoice_form_completeness()

    def _open_recent_customers_dialog(self) -> None:
        dialog = RecentCustomersDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        customer = dialog.selected_customer
        if customer is None:
            return
        self._fill_buyer_fields_from_customer(customer)

    def _fill_buyer_fields_from_customer(self, customer, *, skip_cnic: bool = False) -> None:
        """Populates the buyer fields from an existing Customer row - used
        by NTN autofill, the duplicate-CNIC toast's "Load Customer"
        action, and the recent-customers picker. Mirrors
        _on_invoice_cnic_changed's existing convention (not the
        dealer-search one): no forced uppercasing, no blanket
        blockSignals around name/father/phone/address, so the live
        per-field format filters already wired on those inputs run the
        same way they would for manually typed text - this introduces no
        new formatting behavior beyond what the most-used existing
        lookup (CNIC) already does.

        self._is_dealer_selected is always computed from the customer's
        actual type, never hardcoded True - unlike the two existing
        dealer-only call sites (_on_dealer_business_selected,
        _open_dealer_search_dialog), which are only safe doing that
        because they're reached exclusively through dealer-filtered
        lookups. This helper has no such guarantee, since NTN/CNIC/
        recent-customer lookups can match an individual OR a dealer.

        skip_cnic=True (used by NTN autofill only) leaves the CNIC field
        untouched, since the user may have typed/matched a different
        CNIC separately - silently overwriting it with whatever CNIC
        this customer happens to have would produce a mismatched buyer
        identity in the actual submitted invoice.
        """
        if customer.name:
            self.invoice_buyer_name_input.setText(customer.name)
        if customer.father_name:
            self.invoice_buyer_father_input.setText(customer.father_name)
        if customer.phone:
            self.invoice_buyer_phone_input.setText(customer.phone)
        if customer.address:
            self.invoice_buyer_address_input.setText(customer.address)
        if not skip_cnic and customer.cnic:
            self.invoice_buyer_cnic_input.blockSignals(True)
            self.invoice_buyer_cnic_input.setText(customer.cnic)
            self.invoice_buyer_cnic_input.blockSignals(False)
        self.invoice_buyer_ntn_input.blockSignals(True)
        self.invoice_buyer_ntn_input.setText(customer.ntn or "")
        self.invoice_buyer_ntn_input.blockSignals(False)

        from app.db.models import CustomerType
        self._is_dealer_selected = (customer.type == CustomerType.DEALER)
        self._recalculate_invoice_totals()
        self._check_invoice_form_completeness()

    def _on_load_customer_toast_clicked(self, triggering_cnic: str) -> None:
        """Handles the duplicate-CNIC toast's "Load Customer" action.
        Re-reads the CNIC field NOW (not the value captured when the
        toast was created) - the user may have kept typing after the
        toast appeared, and loading stale data for a CNIC that no longer
        matches what's in the field would silently produce a mismatched
        buyer identity."""
        current_cnic = self.invoice_buyer_cnic_input.text().strip()
        if current_cnic != triggering_cnic:
            return
        db = SessionLocal()
        try:
            customer = db.query(Customer).filter(Customer.cnic == current_cnic).first()
            if customer:
                self._fill_buyer_fields_from_customer(customer)
        finally:
            db.close()

    def _on_invoice_ntn_changed(self, text: str) -> None:
        # Same fix as _on_invoice_cnic_changed: reset first, so a stale
        # "dealer" flag from a previously-selected dealer can't survive an
        # NTN edit that doesn't resolve to any existing dealer.
        self._is_dealer_selected = False

        ntn = text.strip()
        if not ntn:
            self._last_ntn_lookup = None
            return

        # This ran a query per keystroke. An NTN is 7 digits (optionally +check digit),
        # so anything shorter cannot match, and the same value never needs re-querying.
        if len(ntn) < 7 or ntn == self._last_ntn_lookup:
            return
        self._last_ntn_lookup = ntn

        db = SessionLocal()
        try:
            customer = db.query(Customer).filter(Customer.ntn == ntn).first()
            if customer:
                # skip_cnic=True: an NTN match should not silently overwrite
                # whatever CNIC the user already typed/matched separately -
                # see _fill_buyer_fields_from_customer's docstring.
                self._fill_buyer_fields_from_customer(customer, skip_cnic=True)
        except Exception:
            pass
        finally:
            db.close()

    def _on_invoice_cnic_changed(self, text: str) -> None:
        # If user manually edits CNIC, reset dealer selection flag (mirrors
        # _on_invoice_buyer_name_changed). Without this, a CNIC changed away
        # from a previously-selected dealer to an unrelated/new customer kept
        # the stale "dealer" flag whenever the new CNIC matched no existing
        # customer (the lookup below only sets the flag on a match, so a
        # miss left it at its last value) - causing that non-dealer customer
        # to be saved with type=DEALER and wrongly appear in Dealer Network.
        self._is_dealer_selected = False

        raw = text
        digits = "".join(c for c in raw if c.isdigit())
        formatted = digits
        if len(digits) > 5:
            formatted = digits[:5] + "-" + digits[5:]
        if len(digits) > 12:
            formatted = formatted[:13] + "-" + formatted[13:]
        if len(formatted) > 15:
            formatted = formatted[:15]
        if formatted != raw:
            self.invoice_buyer_cnic_input.blockSignals(True)
            self.invoice_buyer_cnic_input.setText(formatted)
            self.invoice_buyer_cnic_input.blockSignals(False)
        cnic = formatted.strip()
        if not cnic or len(cnic) < 15:
            self._last_cnic_autofill = None
            logger.info(f"DEBUG [_on_invoice_cnic_changed] CNIC too short or empty: '{cnic}' len={len(cnic)} - clearing buyer fields")
            self.invoice_buyer_name_input.clear()
            self.invoice_buyer_father_input.clear()
            self.invoice_buyer_phone_input.clear()
            self.invoice_buyer_address_input.clear()
            self.invoice_buyer_ntn_input.clear()
            return

        # Auto-fill is per distinct CNIC. Without this the lookup, the four setText
        # calls and their signal cascades repeated on every keystroke once complete.
        if cnic == self._last_cnic_autofill:
            return
        self._last_cnic_autofill = cnic

        db = SessionLocal()
        try:
            customer = db.query(Customer).filter(Customer.cnic == cnic).first()
            if not customer:
                logger.info(f"DEBUG [_on_invoice_cnic_changed] No customer found for CNIC: '{cnic}'")
                return
            logger.info(f"DEBUG [_on_invoice_cnic_changed] Customer found: id={customer.id}, name='{customer.name}'")
            if customer.name:
                self.invoice_buyer_name_input.setText(customer.name)
            if customer.father_name:
                self.invoice_buyer_father_input.setText(customer.father_name)
            if customer.phone:
                self.invoice_buyer_phone_input.setText(customer.phone)
            if customer.address:
                self.invoice_buyer_address_input.setText(customer.address)
            self.invoice_buyer_ntn_input.blockSignals(True)
            self.invoice_buyer_ntn_input.setText(customer.ntn or "")
            self.invoice_buyer_ntn_input.blockSignals(False)

            # Update dealer status based on customer type
            from app.db.models import CustomerType
            self._is_dealer_selected = (customer.type == CustomerType.DEALER)
            self._recalculate_invoice_totals()
            self._check_invoice_form_completeness()
        except Exception as e:
            logger.error(f"DEBUG [_on_invoice_cnic_changed] Exception: {e}", exc_info=True)
            return
        finally:
            db.close()

    def _on_invoice_type_changed(self, _text: str = "") -> None:
        """A debit or credit note needs a reference USIN. Open that field and
        re-check the form, because the requirement depends on the type."""
        if form_validation.ref_usin_required(self.invoice_type_combo.currentText()):
            if not self.invoice_ref_usin_input.text().strip():
                self.invoice_fbr_advanced_toggle.setChecked(True)
        if hasattr(self, "_invoice_validation"):
            self._invoice_validation.refresh(force=True)
        self._check_invoice_form_completeness()

    def _invoice_entry_errors(self) -> list:
        """Field problems that block Submit. Each item is (widget, message).
        NTN is not here: a blank or incomplete NTN is omitted, not rejected.
        Database checks (duplicate chassis / engine) are added by the submit path."""
        fv = form_validation
        checks = [
            (self.invoice_buyer_cnic_input, fv.cnic_rule(self.invoice_buyer_cnic_input.text())),
            (self.invoice_buyer_name_input, fv.person_name_rule("Buyer name")(self.invoice_buyer_name_input.text())),
            (self.invoice_buyer_father_input, fv.person_name_rule("Father name")(self.invoice_buyer_father_input.text())),
            (self.invoice_buyer_phone_input, fv.phone_rule(self.invoice_buyer_phone_input.text())),
            (self.invoice_buyer_address_input, fv.address_rule(self.invoice_buyer_address_input.text())),
            (self.invoice_model_combo, fv.required("Model is required.")(self.invoice_model_combo.currentText())),
            (self.invoice_color_combo, fv.required("Color is required.")(self.invoice_color_combo.currentText())),
            (self.invoice_chassis_input, fv.machine_number_rule("Chassis number")(self.invoice_chassis_input.text())),
            (self.invoice_engine_input, fv.machine_number_rule("Engine number")(self.invoice_engine_input.text())),
            (self.invoice_amount_spin, fv.amount_rule(self.invoice_amount_spin.value())),
        ]
        if hasattr(self, "invoice_ref_usin_input"):
            ref_msg = fv.reference_usin_rule(
                self.invoice_type_combo.currentText(), self.invoice_ref_usin_input.text()
            )
            checks.append((self.invoice_ref_usin_input, ref_msg))
        if len(self._invoice_pct_digits()) != 8:
            checks.append((None, "PCT code in FBR settings must be exactly 8 digits (for example 8711.2010)."))
        return [(widget, msg) for widget, msg in checks if msg]

    def _check_invoice_form_completeness(self) -> None:
        """Enables Submit only when the same field rules the submit path uses
        are already satisfied. Duplicate chassis/engine are checked at submit,
        because they need a database read."""
        missing = [msg for _widget, msg in self._invoice_entry_errors()]
        self.invoice_submit_btn.setEnabled(not missing)

        if hasattr(self, "invoice_validation_hint_label"):
            self.invoice_validation_hint_label.setText(
                f"Missing/invalid: {', '.join(missing)}" if missing else ""
            )

        # Fields are often filled with signals blocked (autofill, chassis selection, the
        # colour list...); this check runs right after those, so bring the inline
        # validation up to date immediately instead of waiting for its safety-net poll.
        if hasattr(self, "_invoice_validation"):
            self._invoice_validation.refresh()

    def _validate_invoice_form(self) -> bool:
        """Same checks, same regexes, same pass/fail conditions as
        before - refactored from sequential "stop at the first problem"
        into "collect every problem, show them all in one dialog" (the
        presentation is what changed, not what's validated or what's
        allowed through).

        One deliberate exception to "collect everything, show once": the
        out-of-stock chassis case below can trigger
        _check_stuck_chassis_recovery, an interactive dialog with its own
        recovery actions - that has to show and return on its own, it can't
        be folded into the single collected-errors message."""
        errors: list = []

        inv_num = self.invoice_number_input.text().strip()
        if not inv_num or inv_num == "ERROR":
            errors.append((None, "Invoice number is not valid."))

        errors.extend(self._invoice_entry_errors())

        chassis = self.invoice_chassis_input.text().strip()
        out_of_stock_note = None
        chassis_problem = form_validation.machine_number_rule("Chassis number")(chassis)
        if chassis and chassis_problem is None:
            chassis_upper = chassis.strip().upper()
            db_check = SessionLocal()
            try:
                held = invoice_service.blocking_invoice_for_chassis(db_check, chassis_upper)
                if held is not None:
                    detail = f" (FBR Invoice: {held.fbr_invoice_number})" if held.fbr_invoice_number else ""
                    errors.append((
                        self.invoice_chassis_input,
                        f"Duplicate Chassis: {chassis_upper} is already on invoice "
                        f"{held.invoice_number} ({held.sync_status}).{detail} "
                        "Retry that invoice. Do not create another one.",
                    ))
                else:
                    from app.db.models import Motorcycle
                    bike = db_check.query(Motorcycle).filter(Motorcycle.chassis_number == chassis_upper).first()
                    if not bike or (bike.status or "").upper() != "IN_STOCK":
                        out_of_stock_note = "Out-of-stock chassis detected: will still submit to FBR and auto-create SOLD inventory on success."
            finally:
                db_check.close()

            # Final, guaranteed gate (complements the proactive check already
            # in _on_chassis_selected, which can be bypassed by pasting a
            # chassis and tabbing away without ever triggering its
            # completer-accept/returnPressed signals).
            if out_of_stock_note is not None and self._check_stuck_chassis_recovery(chassis_upper):
                return False

        engine = self.invoice_engine_input.text().strip()
        engine_problem = form_validation.machine_number_rule("Engine number")(engine)
        if engine and engine_problem is None:
            from app.db.models import Motorcycle
            engine_upper = engine.upper()
            # Read fresh rather than reusing `chassis_upper` from the block
            # above - that name only exists inside this function's `else`
            # branch for a non-empty chassis, so reusing it would raise
            # NameError whenever chassis is blank but engine isn't.
            chassis_for_engine_check = self.invoice_chassis_input.text().strip().upper()
            db_check_engine = SessionLocal()
            try:
                # Exclude the motorcycle matching the currently-typed
                # chassis: selecting an existing in-stock bike auto-fills
                # its own engine number (_on_chassis_selected), which would
                # otherwise incorrectly flag as a "duplicate" of itself.
                dup_engine = db_check_engine.query(Motorcycle).filter(
                    Motorcycle.engine_number == engine_upper,
                    Motorcycle.chassis_number != chassis_for_engine_check,
                ).first()
                if dup_engine:
                    errors.append((
                        self.invoice_engine_input,
                        f"Duplicate Engine Number: {engine_upper} is already registered "
                        f"to chassis {dup_engine.chassis_number} (status: {dup_engine.status}).",
                    ))
            finally:
                db_check_engine.close()

        if errors:
            # Field problems are painted on the form. Anything with no field
            # (invoice number, PCT code) still uses the dialog.
            leftover = self._show_inline_validation(errors)
            if leftover:
                self._show_error("Validation Errors", "\n".join(f"• {e}" for e in leftover))
            return False

        # Only reached once every blocking check above has passed - same
        # guarantee the old early-return chain gave this informational
        # (non-blocking) note, so it never shows alongside a validation
        # failure that says required fields are still missing.
        if out_of_stock_note:
            self.invoice_fbr_label.setText(out_of_stock_note)

        return True

    def _show_error(self, title: str, message: str) -> None:
        """Shows an error notice (red header). Blocks until dismissed, as before."""
        notice_dialog.show_notice(self, "error", title, message)

    def _show_success(self, title: str, message: str) -> None:
        """Shows a success notice (green header). Blocks until dismissed, as before."""
        notice_dialog.show_notice(self, "success", title, message)

    def _display_invoice_qr(self, data: str | None) -> None:
        if not data:
            self.invoice_qr_label.clear()
            self.invoice_fbr_label.clear()
            self._invoice_qr_pixmap = None
            return
        try:
            qr = qrcode.QRCode(version=1, box_size=10, border=2)
            qr.add_data(data)
            qr.make(fit=True)
            qr_img_pil = qr.make_image(fill_color="black", back_color="white")
            qr_img_pil = qr_img_pil.resize((100, 100))
            buf = io.BytesIO()
            qr_img_pil.save(buf, format="PNG")
            pixmap = QPixmap()
            if not pixmap.loadFromData(buf.getvalue(), "PNG"):
                self.invoice_qr_label.clear()
                self.invoice_fbr_label.clear()
                self._invoice_qr_pixmap = None
                return
            self._invoice_qr_pixmap = pixmap
            self.invoice_qr_label.setPixmap(pixmap)
            self.invoice_fbr_label.setText(data)
        except Exception:
            self.invoice_qr_label.clear()
            self.invoice_fbr_label.clear()
            self._invoice_qr_pixmap = None

    def _show_submitted_invoices(self, scope: str) -> None:
        """Popup list of the invoices behind a header count card (today / month / all)."""
        try:
            from app.qt_ui import invoice_list_dialog
            invoice_list_dialog.show_invoice_list(self, scope)
        except Exception as e:
            logger.error("Could not show the %s invoice list: %s", scope, e, exc_info=True)
            self._show_error("Could Not Load Invoices", f"The invoice list could not be loaded.\n\n{e}")

    def _update_pending_counter(self) -> None:
        """Update the round Pending ball (same rule as its popup list, see invoice_list_dialog)."""
        if not hasattr(self, "invoice_pending_ball"):
            return
        db = SessionLocal()
        try:
            from app.qt_ui import invoice_list_dialog
            self.invoice_pending_ball.setCount(invoice_list_dialog.count_pending(db))
        except Exception as e:
            logger.error("Error updating pending counter: %s", e)
        finally:
            db.close()

    def _update_fbr_submitted_counter(self) -> None:
        """Update the FBR Submitted counter in the UI."""
        db = SessionLocal()
        try:
            count = db.query(Invoice).filter(Invoice.fbr_invoice_number != None).count()
            if hasattr(self, "invoice_fbr_stat_value"):
                self.invoice_fbr_stat_value.setText(str(count))
        except Exception as e:
            logger.error("Error updating FBR counter: %s", e)
        finally:
            db.close()

    def _update_today_submitted_counter(self) -> None:
        """Update the 'Submitted Today' counter next to the Environment badge."""
        if not hasattr(self, "invoice_today_stat_value"):
            return
        db = SessionLocal()
        try:
            now = dt.datetime.now()
            start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=999999)
            count = db.query(Invoice).filter(
                Invoice.fbr_invoice_number != None,
                Invoice.datetime >= start_of_day,
                Invoice.datetime <= end_of_day,
            ).count()
            self.invoice_today_stat_value.setText(str(count))
        except Exception as e:
            logger.error("Error updating today's submitted counter: %s", e)
        finally:
            db.close()

    def _update_month_submitted_counter(self) -> None:
        """Update the 'Submitted This Month' counter adjacent to the Today counter."""
        if not hasattr(self, "invoice_month_stat_value"):
            return
        db = SessionLocal()
        try:
            now = dt.datetime.now()
            start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=999999)
            count = db.query(Invoice).filter(
                Invoice.fbr_invoice_number != None,
                Invoice.datetime >= start_of_month,
                Invoice.datetime <= end_of_day,
            ).count()
            self.invoice_month_stat_value.setText(str(count))
        except Exception as e:
            logger.error("Error updating month's submitted counter: %s", e)
        finally:
            db.close()
    
    def _update_invoice_upload_status(self) -> None:
        """Update the invoice upload status indicator with pending count."""
        # keeps the round Pending ball current as the background queue uploads invoices
        # Next invoice number follows the shared invoices table so a portal
        # (or other desktop) submit is reflected here without a page refresh.
        if not getattr(self, "_invoice_submit_in_flight", False):
            self._generate_invoice_number()
        self._update_pending_counter()
        try:
            from app.services.sync_service import sync_service
            queue_status = sync_service.get_upload_queue_status()
            
            pending = queue_status.get("pending", 0)
            processing = queue_status.get("processing", 0)
            current = queue_status.get("current")
            failed = queue_status.get("failed", 0)
            synced = queue_status.get("synced", 0)
            # A retried invoice is uploaded by the background queue, not by the
            # form's submit handler, so the header cards have to follow this poll.
            snapshot = (pending, processing, failed, synced)
            if snapshot != self._upload_queue_snapshot:
                self._upload_queue_snapshot = snapshot
                self._update_fbr_submitted_counter()
                self._update_today_submitted_counter()
                self._update_month_submitted_counter()

            if processing > 0 and current:
                status_text = f"⏳ Uploading: {current['invoice_number']}"
                style = """
                    QLabel {
                        font-size: 11px; 
                        color: #0d6efd;
                        padding: 4px 8px;
                        border-radius: 4px;
                        background-color: #e7f1ff;
                        border: 1px solid #b6d4fe;
                        min-width: 120px;
                    }
                """
            elif pending > 0:
                status_text = f"📋 Pending: {pending}"
                style = """
                    QLabel {
                        font-size: 11px;
                        color: #6c757d;
                        padding: 4px 8px;
                        border-radius: 4px;
                        background-color: #f8f9fa;
                        border: 1px solid #e9ecef;
                        min-width: 120px;
                    }
                """
            elif failed > 0:
                status_text = f"⚠️ Failed: {failed}"
                style = """
                    QLabel {
                        font-size: 11px;
                        color: #dc3545;
                        padding: 4px 8px;
                        border-radius: 4px;
                        background-color: #f8d7da;
                        border: 1px solid #f5c2c7;
                        min-width: 120px;
                    }
                """
            else:
                status_text = "✅ All synced"
                style = """
                    QLabel {
                        font-size: 11px; 
                        color: #198754;
                        padding: 4px 8px;
                        border-radius: 4px;
                        background-color: #d1e7dd;
                        border: 1px solid #badbcc;
                        min-width: 120px;
                    }
                """
                
            self.invoice_upload_status_label.setText(status_text)
            self._apply_upload_status_style(style)

        except Exception as e:
            logger.error("Error updating invoice upload status: %s", e)
            self.invoice_upload_status_label.setText("⚠️ Error loading status")
            self._apply_upload_status_style("""
                QLabel {
                    font-size: 11px; 
                    color: #dc3545;
                    padding: 4px 8px;
                    border-radius: 4px;
                    background-color: #f8d7da;
                    border: 1px solid #f5c2c7;
                    min-width: 120px;
                }
            """)

    def _apply_upload_status_style(self, style: str) -> None:
        """setStyleSheet re-polishes the widget every call, and this runs on a 5s
        timer whose value rarely changes, so only apply it when it actually differs."""
        if style == self._upload_status_style:
            return
        self._upload_status_style = style
        self.invoice_upload_status_label.setStyleSheet(style)

    def _submit_invoice(self) -> None:
        if getattr(self, "_invoice_submit_in_flight", False) or not self.invoice_submit_btn.isEnabled():
            logger.warning("Duplicate _submit_invoice call prevented (button already disabled).")
            return
        self._invoice_submit_in_flight = True
        self._generate_invoice_number()

        if not self._validate_invoice_form():
            self._invoice_submit_in_flight = False
            return

        # Final human checkpoint before an invoice goes to FBR - a
        # consequential, hard-to-undo action. Read-only preview built from
        # the same .text()/.currentText() calls the payload-assembly code
        # below reads again a few lines later; nothing is mutated between
        # the two reads, so this is just the same source of truth read
        # twice, not a risk of drifting from what actually gets sent.
        from app.qt_ui.confirm_submission_dialog import ConfirmSubmissionDialog
        review_rows = [
            ("Buyer Name", self.invoice_buyer_name_input.text().strip()),
            ("CNIC", self.invoice_buyer_cnic_input.text().strip()),
            ("NTN", form_validation.ntn_review_text(self.invoice_buyer_ntn_input.text())),
            ("Model", self.invoice_model_combo.currentText().strip()),
            ("Color", self.invoice_color_combo.currentText().strip()),
            ("Chassis", self.invoice_chassis_input.text().strip().upper()),
            ("Invoice Type", self.invoice_type_combo.currentText().strip()),
            ("Amount (excl. tax)", f"Rs. {self.invoice_amount_spin.value():,.2f}"),
            ("Sales tax", f"Rs. {self.invoice_tax_spin.value():,.2f}"),
            ("Further tax (not sent to FBR)", f"Rs. {self.invoice_further_tax_spin.value():,.2f}"),
            ("PCT code", (settings_service.get_active_settings().get("pct_code") or "").strip() or "—"),
        ]
        review_dialog = ConfirmSubmissionDialog(
            review_rows,
            f"Rs. {self.invoice_total_spin.value():,.2f}",
            self,
        )
        if review_dialog.exec() != QDialog.DialogCode.Accepted:
            self._invoice_submit_in_flight = False
            return

        # Disable button during submission to prevent double-clicks
        self.invoice_submit_btn.setEnabled(False)
        self.invoice_submit_btn.setText("⏳ Submitting...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        
        # Show uploading status immediately
        self.invoice_upload_status_label.setText("⏳ Processing...")
        self.invoice_upload_status_label.setStyleSheet("""
            QLabel {
                font-size: 11px; 
                color: #0d6efd;
                padding: 4px 8px;
                border-radius: 4px;
                background-color: #e7f1ff;
                border: 1px solid #b6d4fe;
                min-width: 120px;
            }
        """)
        
        QApplication.processEvents() # Ensure UI updates

        inv_num = self.invoice_number_input.text().strip()
        buyer_cnic = self.invoice_buyer_cnic_input.text().strip()
        buyer_name = self.invoice_buyer_name_input.text().strip()
        buyer_father = self.invoice_buyer_father_input.text().strip()
        buyer_cell = self.invoice_buyer_phone_input.text().strip()
        buyer_address = self.invoice_buyer_address_input.text().strip()
        # Optional. Only a complete, real NTN is sent. Blank or incomplete is omitted.
        buyer_ntn = form_validation.ntn_for_fbr(self.invoice_buyer_ntn_input.text())
        payment_mode = self.invoice_payment_mode_combo.currentText().strip() or "Cash"
        
        # --- New FBR fields ---
        # Parse invoice type label from combo: "1 - New (Standard)" -> "New"
        invoice_type_full_label = self.invoice_type_combo.currentText().strip()
        invoice_type_label = invoice_type_full_label
        if " - " in invoice_type_full_label:
            invoice_type_label = invoice_type_full_label.split(" - ", 1)[1]
        # Map variants to match invoice_type_map in fbr_client.py
        if "New" in invoice_type_label and "3rd" not in invoice_type_label:
            invoice_type_label = "Standard"  # -> 1
        elif invoice_type_label == "Debit Note":
            invoice_type_label = "Debit Note"  # -> 2
        elif invoice_type_label == "Credit Note":
            invoice_type_label = "Credit Note" # -> 3
        elif "3rd Schedule New" in invoice_type_label:
            invoice_type_label = "3rd Schedule New"  # -> 11
        elif "3rd Schedule Credit" in invoice_type_label:
            invoice_type_label = "3rd Schedule Credit" # -> 12

        ref_usin = self.invoice_ref_usin_input.text().strip() or None
        # ----------------------
        
        qty = float(self.invoice_quantity_spin.value())
        amount_excl = float(self.invoice_amount_spin.value())
        tax = float(self.invoice_tax_spin.value())
        further_tax = float(self.invoice_further_tax_spin.value())
        chassis = self.invoice_chassis_input.text().strip().upper()
        engine = self.invoice_engine_input.text().strip().upper()
        model_name = self.invoice_model_combo.currentText().strip()
        color = self.invoice_color_combo.currentText().strip()
        
        settings = settings_service.get_active_settings()
        sales_tax_rate = float(settings.get("tax_rate", 18.0))
        fbr_item_name_base = settings.get("item_name", "Motorcycle") or "Motorcycle"
        fbr_item_code_base = settings.get("item_code", "MOTO") or "MOTO"
        fbr_pct_code = settings.get("pct_code", "8711.2010") or "8711.2010"
        
        final_item_name = f"{fbr_item_name_base} {model_name} {color}"
        final_item_code = f"{fbr_item_code_base}-{model_name}-{color}"
        
        item = InvoiceItemCreate(
            item_code=final_item_code,
            item_name=final_item_name,
            quantity=qty,
            tax_rate=sales_tax_rate,
            sale_value=amount_excl,
            tax_charged=tax,
            further_tax=further_tax,
            pct_code=fbr_pct_code,
            chassis_number=chassis,
            engine_number=engine,
            model_name=model_name,
            color=color,
            invoice_type=invoice_type_label,
            ref_usin=ref_usin,
        )
        
        inv_data = InvoiceCreate(
            invoice_number=inv_num,
            buyer_cnic=buyer_cnic,
            buyer_name=buyer_name,
            buyer_father_name=buyer_father,
            buyer_phone=buyer_cell,
            buyer_address=buyer_address,
            buyer_ntn=buyer_ntn,
            buyer_type=CustomerType.DEALER if self._is_dealer_selected else CustomerType.INDIVIDUAL,
            payment_mode=payment_mode,
            ref_usin=ref_usin,
            items=[item],
        )

        # Start background worker
        self._submission_worker = InvoiceSubmissionWorker(inv_data)
        self._submission_worker.finished.connect(self._handle_submission_success)
        self._submission_worker.error.connect(self._handle_submission_error)
        self._submission_worker.start()

    def _handle_submission_success(self, invoice_id: int) -> None:
        """Called when background invoice submission succeeds."""
        self._invoice_submit_in_flight = False
        QApplication.restoreOverrideCursor()
        self.invoice_submit_btn.setEnabled(True)
        self.invoice_submit_btn.setText("Submit to FBR")
        
        # Fetch the invoice in the main thread's session to avoid threading issues
        db = SessionLocal()
        try:
            # We eager load customer and items to avoid lazy load issues during UI/Print
            created = db.query(Invoice).options(
                joinedload(Invoice.customer),
                joinedload(Invoice.items).joinedload(InvoiceItem.motorcycle)
            ).filter(Invoice.id == invoice_id).first()
            
            if not created:
                self._show_error("System Error", "Invoice was created but could not be retrieved from database.")
                return

            inv_num = created.invoice_number
            fbr_id = created.fbr_invoice_number
            
            # Green "uploaded" dialog, or amber "saved locally" with FBR's reason + retry hint.
            if created.sync_status == "FAILED":
                stock_note = (
                    "FBR rejected this invoice. The frame stays reserved on this invoice "
                    "until you delete it."
                )
            elif created.sync_status == "UNKNOWN":
                stock_note = (
                    "FBR did not confirm the result. The frame stays reserved. "
                    "Check the FBR portal and reconcile this same invoice before sending it again."
                )
            elif created.sync_status == "PENDING":
                stock_note = (
                    "The frame stays reserved on this invoice. "
                    "Do not create another invoice for the same frame."
                )
            else:
                stock_note = None
            notice_dialog.show_invoice_result(self, inv_num, fbr_id, created.fbr_response_message, stock_note=stock_note)
            
            self._clear_invoice_form_after_submission()
            self._update_fbr_submitted_counter()
            self._update_today_submitted_counter()
            self._update_month_submitted_counter()
            self._update_pending_counter()
            self._update_invoice_upload_status()
            
            # Queue SMS if enabled
            try:
                from app.services.sms_service import sms_service
                sms_service.queue_invoice_sms(db, created)
                db.commit()
                threading.Thread(target=sms_service.process_queue, daemon=True).start()
            except Exception as e:
                logger.error(f"Error queuing SMS: {e}")

            if created.fbr_invoice_number:
                self.invoice_fbr_number_display.setText(f"FBR INV: {created.fbr_invoice_number}")
                self._display_invoice_qr(created.fbr_invoice_number)
            else:
                self.invoice_fbr_number_display.setText("FBR SYNC PENDING")
        except Exception as e:
            logger.error(f"Error in _handle_submission_success: {e}", exc_info=True)
            self._show_error("UI Error", f"Error updating UI after submission: {e}")
        finally:
            db.close()
            self._check_invoice_form_completeness()

    def _handle_submission_error(self, error_msg: str) -> None:
        """Called when background invoice submission fails."""
        self._invoice_submit_in_flight = False
        QApplication.restoreOverrideCursor()
        self.invoice_submit_btn.setEnabled(True)
        self.invoice_submit_btn.setText("Submit to FBR")
        
        logger.error(f"FBR submission error caught in UI: {error_msg}")
        
        lowered = (error_msg or "").lower()
        if "connectionerror" in lowered or "timeout" in lowered or "did not confirm" in lowered:
            msg = "FBR did not confirm this invoice. The frame stays reserved. Check the portal before sending it again."
        elif "integrityerror" in lowered or "sqlalchemy" in lowered or "duplicate" in lowered:
            msg = "This frame is already on an invoice. Open that invoice instead of creating a new one."
        else:
            msg = error_msg if error_msg and len(error_msg) < 300 else "The invoice could not be submitted."
            
        self._show_error("Submission Error", msg)
        self._check_invoice_form_completeness()

    def _reset_invoice_form(self) -> None:
        validation = getattr(self, "_invoice_validation", None)
        if validation is not None:
            validation.suspend_feedback()
        try:
            self._reset_invoice_form_fields()
        finally:
            if validation is not None:
                validation.reset()
                validation.resume_feedback()

    def _reset_invoice_form_fields(self) -> None:
        self._is_dealer_selected = False
        self._invoice_current_price = None
        if hasattr(self, "invoice_preserve_info_checkbox"):
            self.invoice_preserve_info_checkbox.setChecked(False)
        self.invoice_buyer_cnic_input.clear()
        self.invoice_buyer_ntn_input.clear()
        self.invoice_buyer_name_input.clear()
        self.invoice_buyer_father_input.clear()
        self.invoice_buyer_phone_input.clear()
        self.invoice_buyer_address_input.clear()
        self.invoice_model_combo.setCurrentIndex(0)
        self.invoice_color_combo.clear()
        self.invoice_payment_mode_combo.setCurrentIndex(0)
        # Reset Advanced FBR Fields
        if hasattr(self, "invoice_type_combo"):
            self.invoice_type_combo.setCurrentIndex(3)  # Default to "11 - 3rd Schedule New"
        if hasattr(self, "invoice_ref_usin_input"):
            self.invoice_ref_usin_input.clear()
        self.invoice_chassis_input.clear()
        self.invoice_engine_input.clear()
        self.invoice_quantity_spin.setValue(1)
        self.invoice_amount_spin.setValue(0.0)
        self.invoice_tax_spin.setValue(0.0)
        self.invoice_further_tax_spin.setValue(0.0)
        self.invoice_total_spin.setValue(0.0)
        self.invoice_fbr_number_display.setText("")
        self._display_invoice_qr(None)
        self._check_invoice_form_completeness()

    def _clear_invoice_form_after_submission(self) -> None:
        validation = getattr(self, "_invoice_validation", None)
        if validation is not None:
            validation.suspend_feedback()
        try:
            preserve = False
            if hasattr(self, "invoice_preserve_info_checkbox"):
                preserve = self.invoice_preserve_info_checkbox.isChecked()
            if not preserve:
                self._reset_invoice_form()
                self._generate_invoice_number()
                self.invoice_buyer_cnic_input.setFocus()
                return

            self._invoice_current_price = None
            self.invoice_model_combo.setCurrentIndex(0)
            self.invoice_color_combo.clear()
            self.invoice_payment_mode_combo.setCurrentIndex(0)
            # Reset Advanced FBR Fields
            if hasattr(self, "invoice_type_combo"):
                self.invoice_type_combo.setCurrentIndex(3)  # Default to "11 - 3rd Schedule New"
            if hasattr(self, "invoice_ref_usin_input"):
                self.invoice_ref_usin_input.clear()
            self.invoice_chassis_input.clear()
            self.invoice_engine_input.clear()
            self.invoice_quantity_spin.setValue(1)
            self.invoice_amount_spin.setValue(0.0)
            self.invoice_tax_spin.setValue(0.0)
            self.invoice_further_tax_spin.setValue(0.0)
            self.invoice_total_spin.setValue(0.0)
            self.invoice_fbr_number_display.setText("")
            self._display_invoice_qr(None)
            self._generate_invoice_number()
            self._check_invoice_form_completeness()
            if validation is not None:
                validation.reset()
            self.invoice_buyer_cnic_input.setFocus()
        finally:
            if validation is not None:
                validation.resume_feedback()

    def _on_invoice_reset_clicked(self) -> None:
        has_data = any([
            self.invoice_buyer_cnic_input.text().strip(),
            self.invoice_buyer_name_input.text().strip(),
            self.invoice_chassis_input.text().strip(),
            self.invoice_engine_input.text().strip(),
            self.invoice_amount_spin.value() > 0,
        ])
        if has_data:
            reply = QMessageBox.question(
                self,
                "Confirm Reset",
                "This will clear all entered invoice data. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self._reset_invoice_form()
        self._generate_invoice_number()

    def _handle_post_submission_print(self, invoice: Invoice) -> None:
        """Independent print handler that offers printing options without blocking UI."""
        msg = QMessageBox(self)
        msg.setWindowTitle("Print Options")
        msg.setText("Invoice created successfully! Would you like to print now?")
        msg.setIcon(QMessageBox.Icon.Question)
        
        print_invoice_btn = msg.addButton("Print Invoice", QMessageBox.ButtonRole.ActionRole)
        print_letter_btn = msg.addButton("Print Authority Letter", QMessageBox.ButtonRole.ActionRole)
        cancel_btn = msg.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        
        msg.exec()
        
        clicked = msg.clickedButton()
        if clicked == print_invoice_btn:
            self._print_invoice_standalone(invoice)
        elif clicked == print_letter_btn:
            self._print_authority_letter_standalone(invoice)

    def _print_invoice_standalone(self, invoice: Invoice, overrides: Dict[str, str] | None = None) -> None:
        """Populates and displays the standalone invoice print template."""
        try:
            o = overrides or {}
            items = []
            total = 0.0
            model_override = o.get("model", "").strip()
            color_override = o.get("color", "").strip()
            for idx, item in enumerate(invoice.items):
                bike = item.motorcycle
                sale_value = float(getattr(item, "sale_value", 0.0) or 0.0)
                sales_tax = float(getattr(item, "tax_charged", 0.0) or 0.0)
                levy = float(getattr(item, "further_tax", 0.0) or 0.0)
                line_total = sale_value + sales_tax + levy
                model_value = bike.model if bike else item.item_name
                year_value = str(bike.year) if bike and bike.year else ""
                color_value = bike.color if bike else "-"
                if idx == 0 and model_override:
                    year_value = model_override
                if idx == 0 and color_override:
                    color_value = color_override
                items.append({
                    "description": item.item_name,
                    "model": model_value,
                    "manufacture_year": year_value,
                    "color": color_value,
                    "chassis": bike.chassis_number if bike else "-",
                    "engine": bike.engine_number if bike else "-",
                    "sale_value": f"{sale_value:,.0f}",
                    "sales_tax": f"{sales_tax:,.0f}",
                    "levy": f"{levy:,.0f}",
                    "total_line": f"{line_total:,.0f}",
                    "price": f"{line_total:,.0f}",
                })
                total += line_total

            # Generate QR Base64
            qr_base64 = (o.get("qr_code_base64") or "").strip()
            fbr_invoice_number = (o.get("fbr_invoice_number") or invoice.fbr_invoice_number or "PENDING").strip()
            if not qr_base64 and fbr_invoice_number and fbr_invoice_number != "PENDING":
                qr = qrcode.QRCode(version=1, box_size=10, border=2)
                qr.add_data(fbr_invoice_number)
                qr.make(fit=True)
                img = qr.make_image(fill_color="black", back_color="white")
                buffered = io.BytesIO()
                img.save(buffered, format="PNG")
                qr_base64 = base64.b64encode(buffered.getvalue()).decode()

            cust = invoice.customer
            date_value: object = invoice.datetime
            if (o.get("date") or "").strip():
                date_value = o["date"].strip()
            data = {
                "invoice_number": (o.get("invoice_number") or invoice.invoice_number or "").strip(),
                "date": date_value,
                "customer_name": (o.get("customer_name") or (cust.name if cust else "-") or "-").strip(),
                "father_name": (o.get("father_name") or (cust.father_name if cust else "-") or "-").strip(),
                "relation_prefix": (o.get("relation_prefix") or "S/O").strip(),
                "customer_cnic": (o.get("customer_cnic") or (cust.cnic if cust else "-") or "-").strip(),
                "customer_phone": (cust.phone if cust else "-") or "-",
                "customer_address": (o.get("customer_address") or (cust.address if cust else "-") or "-").strip(),
                "customer_ntn": (cust.ntn if cust else "-") or "-",
                "items": items,
                "total_amount": f"{total:,.0f}",
                "registration_letter_no": str(invoice.id or ""),
                "fbr_invoice_number": fbr_invoice_number,
                "qr_code_base64": qr_base64,
            }
            
            html = print_service_v2.render_invoice(data)
            print_service_v2.print_html(html, f"Invoice {invoice.invoice_number}")
        except Exception as e:
            logger.error(f"Standalone print failed: {e}", exc_info=True)
            self._show_error("Print Error", f"Failed to generate print: {e}")

    def _print_authority_letter_standalone(self, invoice: Invoice, overrides: Dict[str, str] | None = None) -> None:
        """Populates and displays the standalone authority letter template."""
        try:
            o = overrides or {}
            # Take the first item for the letter (standard for vehicle registration)
            item = invoice.items[0] if invoice.items else None
            if not item: return

            bike = item.motorcycle
            cust = invoice.customer
            date_value: object = invoice.datetime
            if (o.get("date") or "").strip():
                date_value = o["date"].strip()
            data = {
                "serial_number": invoice.id,
                "date": date_value,
                "customer_name": (o.get("customer_name") or (cust.name if cust else "-") or "-").strip(),
                "father_name": (o.get("father_name") or (cust.father_name if cust else "-") or "-").strip(),
                "relation_prefix": (o.get("relation_prefix") or "S/O").strip(),
                "customer_cnic": (o.get("customer_cnic") or (cust.cnic if cust else "-") or "-").strip(),
                "customer_address": (o.get("customer_address") or (cust.address if cust else "-") or "-").strip(),
                "product_model": (o.get("model") or (str(bike.year) if bike and bike.year else item.item_name) or "-").strip(),
                "product_color": (o.get("color") or (bike.color if bike else "-") or "-").strip(),
                "chassis_number": bike.chassis_number if bike else "-",
                "engine_number": bike.engine_number if bike else "-",
                "invoice_number": (o.get("invoice_number") or invoice.invoice_number or "").strip(),
                "manufacturing_year": getattr(bike, "year", None) if bike else None,
            }
            
            html = print_service_v2.render_authority_letter(data)
            print_service_v2.print_html(html, f"Authority Letter - {cust.name if cust else 'Unknown'}")
        except Exception as e:
            logger.error(f"Authority letter print failed: {e}", exc_info=True)
            self._show_error("Print Error", f"Failed to generate authority letter: {e}")

    def _directory_page_stylesheet(self, page_id: str, table_id: str) -> str:
        """Shared navy/brass look for Customer Directory and Dealer Network."""
        return f"""
            QWidget#{page_id} {{ background-color: #f3f5f8; }}
            QLabel#pageHeader {{ font-size: 24px; font-weight: 700; color: #122033; background: transparent; }}
            QLabel#pageSubtitle {{ font-size: 13px; color: #5c6b7a; background: transparent; }}
            QLabel#directoryCountBadge {{
                background-color: #122033;
                color: #f6f1e7;
                border: 1px solid #c4a36a;
                border-radius: 14px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QFrame#filterCard {{
                background-color: #ffffff;
                border: 1px solid #e4e0d6;
                border-radius: 12px;
            }}
            QLabel.filterLabel {{
                color: #5c6b7a;
                font-weight: 700;
                font-size: 11px;
                text-transform: uppercase;
                letter-spacing: 0.8px;
                background: transparent;
            }}
            QFrame#filterCard QLineEdit, QFrame#filterCard QComboBox {{
                padding: 8px 12px;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                background-color: #ffffff;
                color: #122033;
                font-size: 13px;
                min-height: 20px;
            }}
            QFrame#filterCard QLineEdit:focus, QFrame#filterCard QComboBox:focus {{
                border: 1px solid #122033;
            }}
            QFrame#directoryTableCard {{
                background-color: #ffffff;
                border: 1px solid #dfe4ea;
                border-radius: 12px;
            }}
            QTableView#{table_id} {{
                background-color: #ffffff;
                border: none;
                border-top-left-radius: 11px;
                border-top-right-radius: 11px;
                alternate-background-color: #f9fafc;
                selection-background-color: #e6eef8;
                selection-color: #122033;
                font-size: 13px;
                outline: none;
            }}
            QTableView#{table_id}::item {{
                padding: 0px 14px;
                border: none;
                border-bottom: 1px solid #eef1f5;
            }}
            QTableView#{table_id}::item:hover {{
                background-color: #f7f3ea;
            }}
            QTableView#{table_id}::item:selected {{
                background-color: #e6eef8;
                color: #122033;
            }}
            QTableView#{table_id} QHeaderView::section {{
                background-color: #122033;
                color: #f6f1e7;
                padding: 12px 14px;
                font-weight: 700;
                text-transform: uppercase;
                font-size: 11px;
                letter-spacing: 0.7px;
                border: none;
                border-right: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: 2px solid #c4a36a;
            }}
            QTableView#{table_id} QHeaderView::section:hover {{
                background-color: #1b2f49;
            }}
            QFrame#directoryTableFooter {{
                background-color: #f8fafc;
                border: none;
                border-top: 1px solid #e6eaf0;
                border-bottom-left-radius: 11px;
                border-bottom-right-radius: 11px;
            }}
            QPushButton.directorySecondaryBtn {{
                background-color: #ffffff;
                color: #122033;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 16px;
            }}
            QPushButton.directorySecondaryBtn:hover {{
                background-color: #f6f3ec;
                border-color: #c4a36a;
            }}
            QPushButton#directoryAddBtn {{
                background-color: #1e7e4c;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }}
            QPushButton#directoryAddBtn:hover {{ background-color: #17663d; }}
            QPushButton#directoryEditBtn {{
                background-color: #1f4068;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }}
            QPushButton#directoryEditBtn:hover {{ background-color: #163050; }}
            QPushButton#directoryConvertBtn {{
                background-color: #5b3d8c;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }}
            QPushButton#directoryConvertBtn:hover {{ background-color: #4a3173; }}
            QPushButton#directoryConvertBtn:disabled {{
                background-color: #9a8bb5;
                color: #f4f0fa;
            }}
            QPushButton#directoryDeleteBtn {{
                background-color: #c0392b;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
                padding: 9px 18px;
            }}
            QPushButton#directoryDeleteBtn:hover {{ background-color: #a93226; }}
        """

    def _directory_menu_stylesheet(self) -> str:
        return """
            QMenu {
                background-color: #ffffff;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                padding: 4px;
                color: #122033;
                font-size: 13px;
            }
            QMenu::item {
                padding: 7px 20px 7px 14px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background-color: #f3ead6;
                color: #122033;
            }
            QMenu::separator {
                height: 1px;
                background: #e6eaf0;
                margin: 4px 8px;
            }
        """

    def _create_customers_page(self) -> QWidget:
        from app.qt_ui.icons import icon as load_icon

        page = QWidget(self)
        page.setObjectName("customersPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)
        page.setStyleSheet(self._directory_page_stylesheet("customersPage", "customersTableView"))

        header_widget = QWidget()
        header_widget.setObjectName("customersHeader")
        header_widget.setStyleSheet("QWidget#customersHeader { background: transparent; }")
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header_v_box = QVBoxLayout()
        header_v_box.setSpacing(4)
        header = QLabel("Customer Directory")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)
        header_subtitle = QLabel("Manage your customer information and sale history records.")
        header_subtitle.setObjectName("pageSubtitle")
        header_v_box.addWidget(header_subtitle)
        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)

        self.customers_count_badge = QLabel("0 Customers")
        self.customers_count_badge.setObjectName("directoryCountBadge")
        header_layout.addWidget(self.customers_count_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_widget)

        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(20, 16, 20, 16)
        filter_layout.setSpacing(16)

        search_box = QVBoxLayout()
        search_box.setSpacing(6)
        search_lbl = QLabel("Search Customers")
        search_lbl.setProperty("class", "filterLabel")
        search_box.addWidget(search_lbl)
        self.customers_search_input = QLineEdit()
        self.customers_search_input.setPlaceholderText("Name, father, CNIC, phone, address or NTN")
        self.customers_search_input.setClearButtonEnabled(True)
        self.customers_search_input.setMinimumWidth(320)
        self.customers_search_input.textChanged.connect(self._reload_customers)
        search_box.addWidget(self.customers_search_input)
        filter_layout.addLayout(search_box, 2)

        type_box = QVBoxLayout()
        type_box.setSpacing(6)
        type_lbl = QLabel("Party Type")
        type_lbl.setProperty("class", "filterLabel")
        type_box.addWidget(type_lbl)
        self.customers_type_filter = QComboBox()
        self.customers_type_filter.addItems(["All Types", "Customer", "Dealer", "Customer (converted)"])
        self.customers_type_filter.setMinimumWidth(180)
        self.customers_type_filter.currentTextChanged.connect(self._reload_customers)
        type_box.addWidget(self.customers_type_filter)
        filter_layout.addLayout(type_box)

        filter_layout.addStretch(1)

        clear_btn = QPushButton("Clear Filters")
        clear_btn.setProperty("class", "directorySecondaryBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_customer_filters)
        filter_layout.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignBottom)

        refresh_btn = QPushButton(" Reload")
        refresh_btn.setIcon(load_icon("fa5s.sync-alt", "#122033"))
        refresh_btn.setIconSize(QSize(13, 13))
        refresh_btn.setProperty("class", "directorySecondaryBtn")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_customers)
        filter_layout.addWidget(refresh_btn, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(filter_card)

        table_container = QFrame()
        table_container.setObjectName("directoryTableCard")
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        self.customers_table_model = CustomersTableModel()
        self.customers_table_view = QTableView()
        self.customers_table_view.setObjectName("customersTableView")
        self.customers_table_view.setModel(self.customers_table_model)
        self.customers_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.customers_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.customers_table_view.setAlternatingRowColors(True)
        self.customers_table_view.setShowGrid(False)
        self.customers_table_view.setWordWrap(False)
        self.customers_table_view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.customers_table_view.setSortingEnabled(True)
        self.customers_table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customers_table_view.customContextMenuRequested.connect(self._show_customer_context_menu)
        self.customers_table_view.doubleClicked.connect(self._on_customer_row_double_clicked)
        self.customers_table_auto_scroll = AutoScrollManager(self)
        self.customers_table_auto_scroll.install_on_widget(self.customers_table_view)

        h_header = self.customers_table_view.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setHighlightSections(False)
        h_header.setSortIndicatorShown(True)
        h_header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h_header.setMinimumSectionSize(90)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for col_idx, col_width in ((2, 150), (3, 120), (5, 110), (6, 150)):
            h_header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Interactive)
            self.customers_table_view.setColumnWidth(col_idx, col_width)

        v_header = self.customers_table_view.verticalHeader()
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(44)
        v_header.setMinimumSectionSize(40)
        table_layout.addWidget(self.customers_table_view, 1)

        footer = QFrame()
        footer.setObjectName("directoryTableFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 9, 16, 9)
        footer_layout.setSpacing(20)
        self.customers_footer_status = QLabel("Showing 0 customers")
        self.customers_footer_status.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600; background: transparent;")
        footer_layout.addWidget(self.customers_footer_status)
        footer_layout.addStretch(1)
        hint_lbl = QLabel("Click headers to sort  |  Double-click to edit  |  Right-click for actions")
        hint_lbl.setStyleSheet("color: #7b8794; font-size: 11px; background: transparent;")
        footer_layout.addWidget(hint_lbl)
        table_layout.addWidget(footer)
        layout.addWidget(table_container, 1)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(12)

        add_btn = QPushButton(" Add Customer")
        add_btn.setObjectName("directoryAddBtn")
        add_btn.setIcon(load_icon("fa5s.plus", "#ffffff"))
        add_btn.setIconSize(QSize(12, 12))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_customer_clicked)

        edit_btn = QPushButton(" Edit Customer")
        edit_btn.setObjectName("directoryEditBtn")
        edit_btn.setIcon(load_icon("fa5s.pen", "#ffffff"))
        edit_btn.setIconSize(QSize(12, 12))
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(self._on_edit_customer_clicked)

        self.customers_convert_btn = QPushButton(" Convert to Dealer")
        self.customers_convert_btn.setObjectName("directoryConvertBtn")
        self.customers_convert_btn.setIcon(load_icon("fa5s.exchange-alt", "#ffffff"))
        self.customers_convert_btn.setIconSize(QSize(12, 12))
        self.customers_convert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.customers_convert_btn.clicked.connect(self._on_convert_customer_clicked)

        delete_btn = QPushButton(" Delete Record")
        delete_btn.setObjectName("directoryDeleteBtn")
        delete_btn.setIcon(load_icon("fa5s.trash-alt", "#ffffff"))
        delete_btn.setIconSize(QSize(12, 12))
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.clicked.connect(self._on_delete_customer_clicked)

        action_bar.addStretch(1)
        action_bar.addWidget(add_btn)
        action_bar.addWidget(edit_btn)
        action_bar.addWidget(self.customers_convert_btn)
        action_bar.addWidget(delete_btn)
        layout.addLayout(action_bar)

        self._reload_customers()
        return page

    def _create_dealers_page(self) -> QWidget:
        from app.qt_ui.icons import icon as load_icon

        page = QWidget(self)
        page.setObjectName("dealersPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)
        page.setStyleSheet(self._directory_page_stylesheet("dealersPage", "dealersTableView"))

        header_widget = QWidget()
        header_widget.setObjectName("dealersHeader")
        header_widget.setStyleSheet("QWidget#dealersHeader { background: transparent; }")
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header_v_box = QVBoxLayout()
        header_v_box.setSpacing(4)
        header = QLabel("Dealer Network")
        header.setObjectName("pageHeader")
        header_v_box.addWidget(header)
        header_subtitle = QLabel("Manage your authorized dealer partnerships and contact information.")
        header_subtitle.setObjectName("pageSubtitle")
        header_v_box.addWidget(header_subtitle)
        header_layout.addLayout(header_v_box)
        header_layout.addStretch(1)

        self.dealers_count_badge = QLabel("0 Dealers")
        self.dealers_count_badge.setObjectName("directoryCountBadge")
        header_layout.addWidget(self.dealers_count_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_widget)

        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(20, 16, 20, 16)
        filter_layout.setSpacing(16)

        search_box = QVBoxLayout()
        search_box.setSpacing(6)
        search_lbl = QLabel("Search Dealers")
        search_lbl.setProperty("class", "filterLabel")
        search_box.addWidget(search_lbl)
        self.dealers_search_input = QLineEdit()
        self.dealers_search_input.setPlaceholderText("Business, contact, CNIC, phone, address or NTN")
        self.dealers_search_input.setClearButtonEnabled(True)
        self.dealers_search_input.setMinimumWidth(320)
        self.dealers_search_input.textChanged.connect(self._reload_dealers)
        search_box.addWidget(self.dealers_search_input)
        filter_layout.addLayout(search_box, 2)

        filter_layout.addStretch(1)

        clear_btn = QPushButton("Clear Search")
        clear_btn.setProperty("class", "directorySecondaryBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_dealer_filters)
        filter_layout.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignBottom)

        refresh_btn = QPushButton(" Reload")
        refresh_btn.setIcon(load_icon("fa5s.sync-alt", "#122033"))
        refresh_btn.setIconSize(QSize(13, 13))
        refresh_btn.setProperty("class", "directorySecondaryBtn")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_dealers)
        filter_layout.addWidget(refresh_btn, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(filter_card)

        table_container = QFrame()
        table_container.setObjectName("directoryTableCard")
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        self.dealers_table_model = DealersTableModel()
        self.dealers_table_view = QTableView()
        self.dealers_table_view.setObjectName("dealersTableView")
        self.dealers_table_view.setModel(self.dealers_table_model)
        self.dealers_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.dealers_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.dealers_table_view.setAlternatingRowColors(True)
        self.dealers_table_view.setShowGrid(False)
        self.dealers_table_view.setWordWrap(False)
        self.dealers_table_view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.dealers_table_view.setSortingEnabled(True)
        self.dealers_table_view.doubleClicked.connect(self._on_dealer_row_double_clicked)
        self.dealers_table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.dealers_table_view.customContextMenuRequested.connect(self._on_dealer_context_menu)
        self.dealers_table_auto_scroll = AutoScrollManager(self)
        self.dealers_table_auto_scroll.install_on_widget(self.dealers_table_view)

        h_header = self.dealers_table_view.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setHighlightSections(False)
        h_header.setSortIndicatorShown(True)
        h_header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h_header.setMinimumSectionSize(90)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for col_idx, col_width in ((2, 150), (3, 120), (5, 110)):
            h_header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Interactive)
            self.dealers_table_view.setColumnWidth(col_idx, col_width)

        v_header = self.dealers_table_view.verticalHeader()
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(44)
        v_header.setMinimumSectionSize(40)
        table_layout.addWidget(self.dealers_table_view, 1)

        footer = QFrame()
        footer.setObjectName("directoryTableFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 9, 16, 9)
        footer_layout.setSpacing(20)
        self.dealers_footer_status = QLabel("Showing 0 dealers")
        self.dealers_footer_status.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600; background: transparent;")
        footer_layout.addWidget(self.dealers_footer_status)
        footer_layout.addStretch(1)
        hint_lbl = QLabel("Click headers to sort  |  Double-click to edit  |  Right-click for actions")
        hint_lbl.setStyleSheet("color: #7b8794; font-size: 11px; background: transparent;")
        footer_layout.addWidget(hint_lbl)
        table_layout.addWidget(footer)
        layout.addWidget(table_container, 1)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(12)

        add_btn = QPushButton(" Add Dealer")
        add_btn.setObjectName("directoryAddBtn")
        add_btn.setIcon(load_icon("fa5s.plus", "#ffffff"))
        add_btn.setIconSize(QSize(12, 12))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_dealer_clicked)

        edit_btn = QPushButton(" Edit Dealer")
        edit_btn.setObjectName("directoryEditBtn")
        edit_btn.setIcon(load_icon("fa5s.pen", "#ffffff"))
        edit_btn.setIconSize(QSize(12, 12))
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(self._on_edit_dealer_clicked)

        self.dealers_convert_btn = QPushButton(" Convert to Customer")
        self.dealers_convert_btn.setObjectName("directoryConvertBtn")
        self.dealers_convert_btn.setIcon(load_icon("fa5s.exchange-alt", "#ffffff"))
        self.dealers_convert_btn.setIconSize(QSize(12, 12))
        self.dealers_convert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dealers_convert_btn.clicked.connect(self._on_convert_dealer_clicked)

        delete_btn = QPushButton(" Delete Dealer")
        delete_btn.setObjectName("directoryDeleteBtn")
        delete_btn.setIcon(load_icon("fa5s.trash-alt", "#ffffff"))
        delete_btn.setIconSize(QSize(12, 12))
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.clicked.connect(self._on_delete_dealer_clicked)

        action_bar.addStretch(1)
        action_bar.addWidget(add_btn)
        action_bar.addWidget(edit_btn)
        action_bar.addWidget(self.dealers_convert_btn)
        action_bar.addWidget(delete_btn)
        layout.addLayout(action_bar)

        self._reload_dealers()
        return page

    def _clear_customer_filters(self) -> None:
        if hasattr(self, "customers_search_input"):
            self.customers_search_input.blockSignals(True)
            self.customers_search_input.clear()
            self.customers_search_input.blockSignals(False)
        if hasattr(self, "customers_type_filter"):
            self.customers_type_filter.blockSignals(True)
            self.customers_type_filter.setCurrentIndex(0)
            self.customers_type_filter.blockSignals(False)
        self._reload_customers()

    def _clear_dealer_filters(self) -> None:
        if hasattr(self, "dealers_search_input"):
            self.dealers_search_input.blockSignals(True)
            self.dealers_search_input.clear()
            self.dealers_search_input.blockSignals(False)
        self._reload_dealers()

    def _show_customer_context_menu(self, pos: QPoint) -> None:
        index = self.customers_table_view.indexAt(pos)
        if not index.isValid():
            return
        self.customers_table_view.selectRow(index.row())
        row_data = self.customers_table_model._rows[index.row()]

        menu = QMenu(self)
        menu.setStyleSheet(self._directory_menu_stylesheet())
        edit_act = menu.addAction("Edit Customer")
        copy_act = menu.addAction("Copy Contact Summary")
        menu.addSeparator()
        convert_act = menu.addAction("Convert to Dealer")
        if row_data.party_type == "Dealer":
            convert_act.setEnabled(False)
        menu.addSeparator()
        delete_act = menu.addAction("Delete Record")

        chosen = menu.exec(self.customers_table_view.viewport().mapToGlobal(pos))
        if chosen == edit_act:
            self._on_edit_customer_clicked()
        elif chosen == copy_act:
            summary = (
                f"{row_data.name}"
                f"{(' s/o ' + row_data.father_name) if row_data.father_name else ''} | "
                f"CNIC: {row_data.cnic or '—'} | "
                f"Phone: {row_data.phone or '—'} | "
                f"NTN: {row_data.ntn or '—'} | "
                f"Type: {row_data.party_type or 'Customer'} | "
                f"Address: {row_data.address or '—'}"
            )
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(summary)
            if hasattr(self, "customers_footer_status"):
                self.customers_footer_status.setText(f"Copied contact summary for {row_data.name}")
        elif chosen == convert_act:
            self._on_convert_customer_clicked()
        elif chosen == delete_act:
            self._on_delete_customer_clicked()

    def _create_advance_booking_page(self) -> QWidget:
        page = PanScrollArea(self)
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        host = QWidget()
        host.setStyleSheet("""
            QWidget { background-color: #f8f9fa; }
            QLabel#pageHeader { font-size: 26px; font-weight: bold; color: #2c3e50; }
            QFrame#card { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }
            QLabel.fieldLabel { color: #7f8c8d; font-weight: bold; font-size: 11px; text-transform: uppercase; letter-spacing: 1px; }
            QLineEdit, QComboBox, QDoubleSpinBox { padding: 10px 15px; border: 1px solid #dee2e6; border-radius: 8px; background-color: #ffffff; font-size: 13px; }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border: 2px solid #3498db; background-color: #f7fbfe; }
            QPushButton#primaryButton { background-color: #3498db; color: white; border: none; border-radius: 8px; font-weight: bold; padding: 10px 20px; }
            QPushButton#primaryButton:hover { background-color: #2980b9; }
            QPushButton#resetButton { background-color: #f8f9fa; color: #2c3e50; border: 1px solid #dee2e6; border-radius: 8px; font-weight: bold; padding: 10px 20px; }
            QPushButton#resetButton:hover { background-color: #e9ecef; }
            QTableView {
                background-color: white;
                border: 1px solid #e0e0e0;
                border-radius: 12px;
                gridline-color: #f1f1f1;
                alternate-background-color: #fafafa;
                selection-background-color: #e3f2fd;
                selection-color: #1976d2;
                outline: none;
            }
            QHeaderView::section {
                background-color: #f8f9fa;
                color: #5a6268;
                padding: 15px;
                font-weight: bold;
                text-transform: uppercase;
                font-size: 11px;
                border: none;
                border-bottom: 2px solid #e9ecef;
            }
        """)
        page.setWidget(host)

        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)

        container = QWidget()
        container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(24, 24, 24, 24)
        container_layout.setSpacing(18)
        host_layout.addWidget(container, 0, Qt.AlignmentFlag.AlignTop)

        header_widget = QWidget()
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)

        header_v = QVBoxLayout()
        header = QLabel("Motorcycle Advance Booking")
        header.setObjectName("pageHeader")
        header_v.addWidget(header)

        subtitle = QLabel("Create advance bookings and print duplicate receipts (Customer + Showroom copies).")
        subtitle.setStyleSheet("color: #7f8c8d; font-size: 13px;")
        header_v.addWidget(subtitle)

        header_layout.addLayout(header_v)
        header_layout.addStretch(1)
        container_layout.addWidget(header_widget)

        self.ab_stats_layout = QGridLayout()
        self.ab_stats_layout.setSpacing(15)
        
        # Active Stats
        self.ab_active_count_card = self._create_stat_card("ACTIVE BOOKINGS", "0", "#e67e22")
        self.ab_net_advance_card = self._create_stat_card("NET ADVANCE HELD", "Rs. 0", "#2ecc71")
        self.ab_outstanding_balance_card = self._create_stat_card("PENDING BALANCE", "Rs. 0", "#e74c3c")
        
        # Delivered Stats
        self.ab_delivered_count_card = self._create_stat_card("BIKES DELIVERED", "0", "#3498db")
        self.ab_delivered_value_card = self._create_stat_card("TOTAL DELIVERED VALUE", "Rs. 0", "#2c3e50")
        self.ab_realized_advance_card = self._create_stat_card("REALIZED (ADV+BAL)", "Rs. 0", "#27ae60")
        
        self.ab_stats_cards = [
            self.ab_active_count_card,
            self.ab_net_advance_card,
            self.ab_outstanding_balance_card,
            self.ab_delivered_count_card,
            self.ab_delivered_value_card,
            self.ab_realized_advance_card
        ]
        self._update_stats_layout()
        stats_widget = QWidget()
        stats_widget.setLayout(self.ab_stats_layout)
        container_layout.addWidget(stats_widget)

        model_cards_frame = QFrame()
        model_cards_frame.setObjectName("card")
        model_cards_frame.setMinimumHeight(160)
        model_cards_layout = QVBoxLayout(model_cards_frame)
        model_cards_layout.setContentsMargins(15, 12, 15, 12)
        model_cards_layout.setSpacing(10)
        model_title = QLabel("Bookings Counter by Model")
        model_title.setStyleSheet("font-weight: bold; color: #2c3e50;")
        model_cards_layout.addWidget(model_title)

        self.ab_model_cards_host = QWidget()
        self.ab_model_cards_grid = QGridLayout(self.ab_model_cards_host)
        self.ab_model_cards_grid.setContentsMargins(0, 0, 0, 0)
        self.ab_model_cards_grid.setHorizontalSpacing(12)
        self.ab_model_cards_grid.setVerticalSpacing(12)
        self._ab_model_card_widgets: Dict[str, BookingCard] = {} # Store cards by model name
        model_cards_layout.addWidget(self.ab_model_cards_host)
        container_layout.addWidget(model_cards_frame)

        form_card = QFrame()
        form_card.setObjectName("card")
        self.ab_form_layout = QGridLayout(form_card)
        self.ab_form_layout.setContentsMargins(25, 20, 25, 20)
        self.ab_form_layout.setHorizontalSpacing(20)
        self.ab_form_layout.setVerticalSpacing(14)

        def make_label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setProperty("class", "fieldLabel")
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return lbl

        self.ab_form_layout.setColumnStretch(0, 0)
        self.ab_form_layout.setColumnStretch(1, 1)
        self.ab_form_layout.setColumnStretch(2, 0)
        self.ab_form_layout.setColumnStretch(3, 1)

        self.ab_customer_name = QLineEdit()
        self.ab_customer_name.setPlaceholderText("Customer Name")
        self.ab_customer_name_label = make_label("Customer Name")
        self.ab_model_combo = QComboBox()
        self.ab_model_combo.setEditable(False)
        self.ab_model_combo.setPlaceholderText("Select model")
        combo_style.style_combo(self.ab_model_combo, "fa5s.motorcycle", "Select model")
        self.ab_model_label = make_label("Motorcycle Model")
        self.ab_color_combo = QComboBox()
        self.ab_color_combo.setEditable(False)
        self.ab_color_combo.setPlaceholderText("Select color")
        combo_style.style_combo(self.ab_color_combo, "fa5s.palette", "Select color")
        self.ab_color_label = make_label("Color")

        def force_upper(le: QLineEdit) -> None:
            t = le.text()
            up = to_uppercase_preserving(t)
            if up != t:
                pos = le.cursorPosition()
                le.blockSignals(True)
                le.setText(up)
                le.setCursorPosition(pos)
                le.blockSignals(False)

        self.ab_customer_name.textChanged.connect(lambda: force_upper(self.ab_customer_name))
        self.ab_model_combo.currentTextChanged.connect(self._on_ab_model_changed)  # type: ignore[arg-type]
        self.ab_color_combo.currentTextChanged.connect(self._on_ab_color_changed)  # type: ignore[arg-type]

        self.ab_total_price = QDoubleSpinBox()
        self.ab_total_price.setMaximum(1000000000)
        self.ab_total_price.setDecimals(0)
        self.ab_total_price.setPrefix("Rs. ")
        self.ab_total_price.setValue(0)
        self.ab_total_price.setEnabled(False)
        self.ab_total_price_label = make_label("Total Price")

        self.ab_advance_paid = QDoubleSpinBox()
        self.ab_advance_paid.setMaximum(1000000000)
        self.ab_advance_paid.setDecimals(0)
        self.ab_advance_paid.setPrefix("Rs. ")
        self.ab_advance_paid.setValue(0)
        self.ab_advance_paid_label = make_label("Advance Paid")

        self.ab_balance = QLineEdit()
        self.ab_balance.setReadOnly(True)
        self.ab_balance.setPlaceholderText("Balance Amount")
        self.ab_balance_label = make_label("Balance")

        def update_balance() -> None:
            total = float(self.ab_total_price.value())
            adv = float(self.ab_advance_paid.value())
            bal = total - adv
            self.ab_balance.setText(f"Rs. {bal:,.0f}")

        self.ab_total_price.valueChanged.connect(update_balance)
        self.ab_advance_paid.valueChanged.connect(update_balance)
        update_balance()

        self.ab_form_layout.addWidget(self.ab_customer_name_label, 0, 0)
        self.ab_form_layout.addWidget(self.ab_customer_name, 0, 1)
        self.ab_customer_phone = QLineEdit()
        self.ab_customer_phone.setPlaceholderText("03xxxxxxxxx")
        
        # Auto-format Phone Number as user types (only digits, max 11)
        def format_ab_phone_input():
            text = self.ab_customer_phone.text()
            digits = "".join(c for c in text if c.isdigit())
            if len(digits) > 11:
                digits = digits[:11]
            if digits != text:
                pos = self.ab_customer_phone.cursorPosition()
                self.ab_customer_phone.setText(digits)
                # Adjust cursor position
                self.ab_customer_phone.setCursorPosition(min(pos, len(digits)))
        
        self.ab_customer_phone.textChanged.connect(format_ab_phone_input)
        
        self.ab_customer_phone_label = make_label("Customer Phone")
        self.ab_form_layout.addWidget(self.ab_customer_phone_label, 0, 2)
        self.ab_form_layout.addWidget(self.ab_customer_phone, 0, 3)

        self.ab_form_layout.addWidget(self.ab_model_label, 1, 0)
        self.ab_form_layout.addWidget(self.ab_model_combo, 1, 1)
        self.ab_form_layout.addWidget(self.ab_color_label, 1, 2)
        self.ab_form_layout.addWidget(self.ab_color_combo, 1, 3)

        self.ab_form_layout.addWidget(self.ab_total_price_label, 2, 0)
        self.ab_form_layout.addWidget(self.ab_total_price, 2, 1)
        self.ab_form_layout.addWidget(self.ab_advance_paid_label, 2, 2)
        self.ab_form_layout.addWidget(self.ab_advance_paid, 2, 3)

        self.ab_form_layout.addWidget(self.ab_balance_label, 3, 0)
        self.ab_form_layout.addWidget(self.ab_balance, 3, 1)

        self.ab_btn_bar = QHBoxLayout()
        self.ab_btn_bar.addStretch(1)

        save_btn = QPushButton("💾 Save Booking & Print")
        save_btn.setObjectName("primaryButton")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_advance_booking)

        delivered_btn = QPushButton("✅ Mark Delivered")
        delivered_btn.setObjectName("resetButton")
        delivered_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delivered_btn.clicked.connect(self._mark_selected_booking_delivered)

        active_btn = QPushButton("↩ Mark Active")
        active_btn.setObjectName("resetButton")
        active_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        active_btn.clicked.connect(self._mark_selected_booking_active)

        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.setObjectName("resetButton")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._refresh_advance_booking_page)

        cancel_btn = QPushButton("❌ Cancel Booking")
        cancel_btn.setObjectName("resetButton")
        cancel_btn.setStyleSheet("""QPushButton#resetButton { background-color: #e74c3c; color: white; } 
                                   QPushButton#resetButton:hover { background-color: #c0392b; }""")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self._cancel_selected_booking)

        print_btn = QPushButton("🖨️ Print Selected")
        print_btn.setObjectName("resetButton")
        print_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        print_btn.clicked.connect(self._print_selected_advance_booking)

        self.ab_btn_bar.addWidget(print_btn)
        self.ab_btn_bar.addWidget(delivered_btn)
        self.ab_btn_bar.addWidget(active_btn)
        self.ab_btn_bar.addWidget(cancel_btn)
        self.ab_btn_bar.addWidget(refresh_btn)
        self.ab_btn_bar.addWidget(save_btn)
        container_layout.addWidget(form_card)
        
        # Call to set initial layout
        self._update_form_layout()

        filter_card = QFrame()
        filter_card.setObjectName("card")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(15, 12, 15, 12)
        filter_layout.setSpacing(12)

        self.ab_search_input = QLineEdit()
        self.ab_search_input.setPlaceholderText("Search booking # / customer / model / color")
        self.ab_search_input.textChanged.connect(self._reload_advance_bookings)

        self.ab_status_filter = QComboBox()
        self.ab_status_filter.addItems(["ALL", "ACTIVE", "DELIVERED", "CANCELLED"])
        self.ab_status_filter.currentTextChanged.connect(self._reload_advance_bookings)  # type: ignore[arg-type]

        filter_layout.addWidget(QLabel("Filter:"))
        filter_layout.addWidget(self.ab_search_input, 1)
        filter_layout.addWidget(QLabel("Status:"))
        filter_layout.addWidget(self.ab_status_filter)
        container_layout.addWidget(filter_card)

        class EnterToNextFilter(QObject):
            def __init__(self, next_widget, on_last, parent_widget):
                super().__init__(parent_widget)
                self.next_widget = next_widget
                self.on_last = on_last
                self.parent_widget = parent_widget

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if self.next_widget:
                        self.next_widget.setFocus()
                    else:
                        self.on_last()
                    return True
                return super().eventFilter(obj, event)

        self.ab_customer_name.installEventFilter(EnterToNextFilter(self.ab_customer_phone, self._save_advance_booking, page))
        self.ab_customer_phone.installEventFilter(EnterToNextFilter(self.ab_model_combo, self._save_advance_booking, page))
        self.ab_model_combo.installEventFilter(EnterToNextFilter(self.ab_color_combo, self._save_advance_booking, page))
        self.ab_color_combo.installEventFilter(EnterToNextFilter(self.ab_advance_paid, self._save_advance_booking, page))
        self.ab_advance_paid.installEventFilter(EnterToNextFilter(None, self._save_advance_booking, page))

        QWidget.setTabOrder(self.ab_customer_name, self.ab_customer_phone)
        QWidget.setTabOrder(self.ab_customer_phone, self.ab_model_combo)
        QWidget.setTabOrder(self.ab_model_combo, self.ab_color_combo)
        QWidget.setTabOrder(self.ab_color_combo, self.ab_advance_paid)

        table_container = QFrame()
        table_container.setObjectName("card")
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(1, 1, 1, 1)

        self.ab_table_model = AdvanceBookingsTableModel()
        self.ab_table_view = QTableView()
        self.ab_table_view.setModel(self.ab_table_model)
        self.ab_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.ab_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.ab_table_view.setAlternatingRowColors(True)
        self.ab_table_view.setShowGrid(False)
        self.ab_table_view.doubleClicked.connect(self._on_advance_booking_double_clicked)
        # Install Auto Scroll Manager
        self.ab_table_auto_scroll = AutoScrollManager(self)
        self.ab_table_auto_scroll.install_on_widget(self.ab_table_view)
        self.ab_table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.ab_table_view.horizontalHeader().setStretchLastSection(True)
        self.ab_table_view.verticalHeader().setVisible(False)
        self.ab_table_view.setMinimumHeight(320)

        table_layout.addWidget(self.ab_table_view)
        container_layout.addWidget(table_container)

        self._load_ab_models()
        self._reload_advance_bookings()
        self.ab_customer_name.setFocus()

        return page

    def _reload_advance_bookings(self) -> None:
        if not hasattr(self, "ab_table_model"):
            return
        db = SessionLocal()
        try:
            status = None
            if hasattr(self, "ab_status_filter"):
                selected = (self.ab_status_filter.currentText() or "").strip().upper()
                if selected and selected != "ALL":
                    status = selected
            search = (self.ab_search_input.text() or "").strip() if hasattr(self, "ab_search_input") else ""

            bookings = advance_booking_service.list_bookings(db, limit=300, status=status, search=search)
            rows: List[AdvanceBookingRow] = []
            for b in bookings:
                rows.append(
                    AdvanceBookingRow(
                        booking_number=b.booking_number,
                        created_at=b.created_at,
                        delivered_at=b.delivered_at,
                        customer_name=b.customer_name,
                        motorcycle_model=b.motorcycle_model,
                        color=b.color,
                        total_price=float(b.total_price or 0.0),
                        advance_paid=float(b.advance_paid or 0.0),
                        balance_amount=float(b.balance_amount or 0.0),
                        delivery_paid=float(b.delivery_paid or 0.0),
                        status=b.status or "",
                    )
                )
            self.ab_table_model.update_rows(rows)
            self._update_advance_booking_stats(db)
        except Exception as e:
            logger.error(f"Advance booking reload failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to load bookings: {e}")
        finally:
            db.close()

    def _update_advance_booking_stats(self, db: Session) -> None:
        try:
            summary = advance_booking_service.get_summary(db)
            # Active
            if hasattr(self, "ab_active_count_card"):
                self.ab_active_count_card.value_label.setText(str(summary["active_count"]))
            if hasattr(self, "ab_net_advance_card"):
                self.ab_net_advance_card.value_label.setText(f"Rs. {summary['outstanding_advance']:,.0f}")
            if hasattr(self, "ab_outstanding_balance_card"):
                self.ab_outstanding_balance_card.value_label.setText(f"Rs. {summary['outstanding_balance']:,.0f}")
            
            # Delivered
            if hasattr(self, "ab_delivered_count_card"):
                self.ab_delivered_count_card.value_label.setText(str(summary["delivered_count"]))
            if hasattr(self, "ab_delivered_value_card"):
                self.ab_delivered_value_card.value_label.setText(f"Rs. {summary['delivered_total_value']:,.0f}")
            if hasattr(self, "ab_realized_advance_card"):
                # Sum of advance + balance collected for delivered bikes
                total_realized = summary["delivered_advance"] + summary["delivered_balance"]
                self.ab_realized_advance_card.value_label.setText(f"Rs. {total_realized:,.0f}")

            if hasattr(self, "ab_model_cards_grid"):
                counts = advance_booking_service.get_active_counts_by_model(db, limit=12)
                
                # Check if we need to completely rebuild or just update
                current_models = set(self._ab_model_card_widgets.keys())
                new_models = set(m for m, c in counts)
                
                if current_models != new_models:
                    # Clear and rebuild if models changed
                    while self.ab_model_cards_grid.count():
                        item = self.ab_model_cards_grid.takeAt(0)
                        w = item.widget()
                        if w:
                            w.setParent(None)
                    self._ab_model_card_widgets.clear()
                    
                    cols = self._get_ab_dynamic_cols(self.width())
                    for i, (model_name, count) in enumerate(counts):
                        card = BookingCard(model_name or "-", count, "#3498db")
                        self.ab_model_cards_grid.addWidget(card, i // cols, i % cols)
                        self._ab_model_card_widgets[model_name] = card
                else:
                    # Just update existing cards
                    for model_name, count in counts:
                        if model_name in self._ab_model_card_widgets:
                            self._ab_model_card_widgets[model_name].update_quantity(count)
                    self._update_model_cards_layout()
        except Exception as e:
            logger.error(f"Advance booking stats update failed: {e}", exc_info=True)

    def _get_ab_dynamic_cols(self, width: int) -> int:
        """Get number of columns based on available width for advance booking page."""
        if width < 800:
            return 2
        elif width < 1200:
            return 3
        else:
            return 4

    def _update_stats_layout(self) -> None:
        """Update stats cards grid layout based on current width."""
        if not hasattr(self, "ab_stats_layout") or not hasattr(self, "ab_stats_cards"):
            return
        
        # Clear existing layout
        while self.ab_stats_layout.count():
            item = self.ab_stats_layout.takeAt(0)
        
        # Calculate columns
        width = self.width()
        cols = 3 if width < 1200 else 6
        
        # Re-add cards
        for i, card in enumerate(self.ab_stats_cards):
            self.ab_stats_layout.addWidget(card, i // cols, i % cols, 1, 1)
            self.ab_stats_layout.setColumnStretch(i % cols, 1)

    def _update_model_cards_layout(self) -> None:
        """Update model cards grid layout based on current width."""
        if not hasattr(self, "ab_model_cards_grid") or not hasattr(self, "_ab_model_card_widgets"):
            return
        
        # Calculate columns
        width = self.width()
        cols = self._get_ab_dynamic_cols(width)
        
        # Get current widgets in order
        card_list = list(self._ab_model_card_widgets.values())
        
        # Clear and re-add with new columns
        while self.ab_model_cards_grid.count():
            self.ab_model_cards_grid.takeAt(0)
        
        # Re-add widgets
        for i, card in enumerate(card_list):
            self.ab_model_cards_grid.addWidget(card, i // cols, i % cols, 1, 1)

    def _update_form_layout(self) -> None:
        """Update form layout based on current width."""
        if not hasattr(self, "ab_form_layout") or not hasattr(self, "ab_btn_bar"):
            return
        
        # Clear existing form layout
        while self.ab_form_layout.count():
            item = self.ab_form_layout.takeAt(0)
        
        width = self.width()
        
        # Calculate number of columns (2 for small screens, 4 for large)
        cols = 2 if width < 900 else 4
        
        # Reset column stretches
        self.ab_form_layout.setColumnStretch(0, 0)
        self.ab_form_layout.setColumnStretch(1, 1)
        if cols == 4:
            self.ab_form_layout.setColumnStretch(2, 0)
            self.ab_form_layout.setColumnStretch(3, 1)
        
        # Arrange widgets based on columns
        btn_row = 0
        if cols == 4:
            # 2 columns of fields (4 columns total: label, field, label, field)
            self.ab_form_layout.addWidget(self.ab_customer_name_label, 0, 0)
            self.ab_form_layout.addWidget(self.ab_customer_name, 0, 1)
            self.ab_form_layout.addWidget(self.ab_customer_phone_label, 0, 2)
            self.ab_form_layout.addWidget(self.ab_customer_phone, 0, 3)
            
            self.ab_form_layout.addWidget(self.ab_model_label, 1, 0)
            self.ab_form_layout.addWidget(self.ab_model_combo, 1, 1)
            self.ab_form_layout.addWidget(self.ab_color_label, 1, 2)
            self.ab_form_layout.addWidget(self.ab_color_combo, 1, 3)
            
            self.ab_form_layout.addWidget(self.ab_total_price_label, 2, 0)
            self.ab_form_layout.addWidget(self.ab_total_price, 2, 1)
            self.ab_form_layout.addWidget(self.ab_advance_paid_label, 2, 2)
            self.ab_form_layout.addWidget(self.ab_advance_paid, 2, 3)
            
            self.ab_form_layout.addWidget(self.ab_balance_label, 3, 0)
            self.ab_form_layout.addWidget(self.ab_balance, 3, 1)
            btn_row = 4
        else:
            # 1 column of fields (2 columns total: label, field)
            self.ab_form_layout.addWidget(self.ab_customer_name_label, 0, 0)
            self.ab_form_layout.addWidget(self.ab_customer_name, 0, 1)
            
            self.ab_form_layout.addWidget(self.ab_customer_phone_label, 1, 0)
            self.ab_form_layout.addWidget(self.ab_customer_phone, 1, 1)
            
            self.ab_form_layout.addWidget(self.ab_model_label, 2, 0)
            self.ab_form_layout.addWidget(self.ab_model_combo, 2, 1)
            
            self.ab_form_layout.addWidget(self.ab_color_label, 3, 0)
            self.ab_form_layout.addWidget(self.ab_color_combo, 3, 1)
            
            self.ab_form_layout.addWidget(self.ab_total_price_label, 4, 0)
            self.ab_form_layout.addWidget(self.ab_total_price, 4, 1)
            
            self.ab_form_layout.addWidget(self.ab_advance_paid_label, 5, 0)
            self.ab_form_layout.addWidget(self.ab_advance_paid, 5, 1)
            
            self.ab_form_layout.addWidget(self.ab_balance_label, 6, 0)
            self.ab_form_layout.addWidget(self.ab_balance, 6, 1)
            btn_row = 7
        
        # Add the button bar
        self.ab_form_layout.addLayout(self.ab_btn_bar, btn_row, 0, 1, cols)

    def _refresh_advance_booking_page(self) -> None:
        self._load_ab_models()
        self._reload_advance_bookings()

    def _load_ab_models(self) -> None:
        if not hasattr(self, "ab_model_combo"):
            return

        prices = price_service.get_all_active_prices()
        models: List[str] = []
        for p in prices:
            if p.product_model and p.product_model.model_name and p.product_model.model_name not in models:
                models.append(p.product_model.model_name)

        self.ab_model_combo.blockSignals(True)
        self.ab_model_combo.clear()
        self.ab_model_combo.addItem("")
        for m in models:
            self.ab_model_combo.addItem(m)
        self.ab_model_combo.blockSignals(False)

        self.ab_color_combo.blockSignals(True)
        self.ab_color_combo.clear()
        self.ab_color_combo.addItem("")
        self.ab_color_combo.blockSignals(False)
        self._load_ab_colors_for_model("")

        self._ab_current_price = None
        self.ab_total_price.blockSignals(True)
        self.ab_total_price.setValue(0)
        self.ab_total_price.blockSignals(False)

    def _on_ab_model_changed(self, model_name: str) -> None:
        if not hasattr(self, "ab_color_combo"):
            return
        self._load_ab_colors_for_model(model_name)
        self._update_ab_price()

    def _on_ab_color_changed(self, color: str) -> None:
        self._update_ab_price()

    def _load_ab_colors_for_model(self, model_name: str) -> None:
        if not hasattr(self, "ab_color_combo"):
            return

        self.ab_color_combo.blockSignals(True)
        self.ab_color_combo.clear()
        self.ab_color_combo.addItem("")

        if model_name:
            prices = price_service.get_active_prices_for_model(model_name)
            colors: List[str] = []
            for price in prices:
                opt = getattr(price, "optional_features", None)
                if opt and isinstance(opt, dict):
                    colors_str = opt.get("colors") or opt.get("color") or ""
                    if colors_str:
                        for part in str(colors_str).split(","):
                            value = part.strip()
                            if value and value not in colors:
                                colors.append(value)
            for c in colors:
                self.ab_color_combo.addItem(c)

        self.ab_color_combo.blockSignals(False)

    def _update_ab_price(self) -> None:
        model_name = self.ab_model_combo.currentText() if hasattr(self, "ab_model_combo") else ""
        color = self.ab_color_combo.currentText() if hasattr(self, "ab_color_combo") else ""

        if not model_name or not color:
            self._ab_current_price = None
            self.ab_total_price.blockSignals(True)
            self.ab_total_price.setValue(0)
            self.ab_total_price.blockSignals(False)
            return

        price = price_service.get_price_by_model_and_color(model_name, color)
        self._ab_current_price = price
        self.ab_total_price.blockSignals(True)
        self.ab_total_price.setValue(float(getattr(price, "total_price", 0) or 0) if price else 0)
        self.ab_total_price.blockSignals(False)

    def _save_advance_booking(self) -> None:
        name = (self.ab_customer_name.text() or "").strip()
        phone = (self.ab_customer_phone.text() or "").strip()
        model = (self.ab_model_combo.currentText() or "").strip()
        color = (self.ab_color_combo.currentText() or "").strip()
        total = float(self.ab_total_price.value())
        advance = float(self.ab_advance_paid.value())

        if not name:
            self._show_error("Validation Error", "Customer Name is required.")
            self.ab_customer_name.setFocus()
            return
        
        # Phone validation (optional but recommended for SMS)
        import re
        if phone and not re.match(r"^03\d{9}$", phone):
            self._show_error("Validation Error", "Please enter a valid phone number (e.g., 03001234567).")
            self.ab_customer_phone.setFocus()
            return

        if not model:
            self._show_error("Validation Error", "Motorcycle Model is required.")
            self.ab_model_combo.setFocus()
            return
        if not color:
            self._show_error("Validation Error", "Color is required.")
            self.ab_color_combo.setFocus()
            return
        if total <= 0:
            self._show_error("Validation Error", "Price is not available for the selected Model/Color. Please update Price List first.")
            self.ab_color_combo.setFocus()
            return
        if advance < 0 or advance > total:
            self._show_error("Validation Error", "Advance Paid must be between 0 and Total Price.")
            self.ab_advance_paid.setFocus()
            return

        db = SessionLocal()
        try:
            booking = advance_booking_service.create_booking(
                db=db,
                customer_name=name,
                customer_phone=phone,
                motorcycle_model=model,
                color=color,
                total_price=total,
                advance_paid=advance,
            )
            html = print_service_v2.render_advance_booking_receipt(
                {
                    "booking_number": booking.booking_number,
                    "created_at": booking.created_at,
                    "customer_name": booking.customer_name,
                    "customer_phone": getattr(booking, "customer_phone", "") or "",
                    "motorcycle_model": booking.motorcycle_model,
                    "color": booking.color,
                    "total_price": booking.total_price,
                    "advance_paid": booking.advance_paid,
                    "balance_amount": booking.balance_amount,
                }
            )
            print_service_v2.print_html_direct(html)
            
            # Real-time state management: Notify all listeners about the booking update
            # We fetch the new active count for this specific model to ensure accuracy
            active_count = db.query(AdvanceBooking).filter(
                AdvanceBooking.motorcycle_model == model,
                AdvanceBooking.status == "ACTIVE"
            ).count()
            booking_signals.booking_updated.emit(model, active_count)
            
            self._reload_advance_bookings()
            self.ab_customer_name.clear()
            self.ab_customer_phone.clear()
            self.ab_model_combo.setCurrentIndex(0)
            self.ab_color_combo.setCurrentIndex(0)
            self.ab_total_price.blockSignals(True)
            self.ab_total_price.setValue(0)
            self.ab_total_price.blockSignals(False)
            self.ab_advance_paid.setValue(0)
            self.ab_customer_name.setFocus()
        except Exception as e:
            logger.error(f"Advance booking save failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to save booking: {e}")
        finally:
            db.close()

    def _print_selected_advance_booking(self) -> None:
        if not hasattr(self, "ab_table_view"):
            return
        selection_model = self.ab_table_view.selectionModel()
        selection = selection_model.selectedRows()
        if selection:
            row = selection[0].row()
        else:
            current = self.ab_table_view.currentIndex()
            if not current.isValid():
                self._show_error("Selection Required", "Please select a booking to print.")
                return
            row = current.row()
        row_data = self.ab_table_model._rows[row]

        db = SessionLocal()
        try:
            booking = advance_booking_service.get_by_booking_number(db, row_data.booking_number)
            if not booking:
                self._show_error("Error", "Booking not found.")
                return
            html = print_service_v2.render_advance_booking_receipt(
                {
                    "booking_number": booking.booking_number,
                    "created_at": booking.created_at,
                    "customer_name": booking.customer_name,
                    "customer_phone": getattr(booking, "customer_phone", "") or "",
                    "motorcycle_model": booking.motorcycle_model,
                    "color": booking.color,
                    "total_price": booking.total_price,
                    "advance_paid": booking.advance_paid,
                    "balance_amount": booking.balance_amount,
                }
            )
            print_service_v2.print_html(html, title="Advance Booking Receipt")
            self.statusBar().showMessage("Receipt preview opened.", 4000)
        except Exception as e:
            logger.error(f"Advance booking print failed: {e}", exc_info=True)
            self._show_error("Print Error", f"Failed to print receipt: {e}")
        finally:
            db.close()

    def _get_selected_advance_booking_number(self) -> str | None:
        if not hasattr(self, "ab_table_view"):
            return None
        selection_model = self.ab_table_view.selectionModel()
        selection = selection_model.selectedRows()
        if selection:
            row = selection[0].row()
        else:
            current = self.ab_table_view.currentIndex()
            if not current.isValid():
                return None
            row = current.row()
        row_data = self.ab_table_model._rows[row]
        return row_data.booking_number

    def _on_advance_booking_double_clicked(self, index: QModelIndex) -> None:
        """Opens a modal dialog to modify or reprint the selected booking."""
        if not index.isValid():
            return
            
        row_data = self.ab_table_model._rows[index.row()]
        db = SessionLocal()
        try:
            booking = advance_booking_service.get_by_booking_number(db, row_data.booking_number)
            if not booking:
                self._show_error("Error", "Booking not found in database.")
                return

            # Check if current user is showroom staff (for simplicity, we allow modification if status is ACTIVE)
            # You can add more strict role checks here if needed.
            
            dialog = QDialog(self)
            dialog.setWindowTitle(f"Modify Booking - {booking.booking_number}")
            dialog.setFixedWidth(500)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(25, 25, 25, 25)
            layout.setSpacing(15)

            # Header
            header = QLabel(f"Modify Booking: {booking.booking_number}")
            header.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
            layout.addWidget(header)

            form_grid = QGridLayout()
            form_grid.setSpacing(10)

            def add_field(row, label_text, widget):
                lbl = QLabel(label_text)
                lbl.setStyleSheet("font-weight: bold; color: #7f8c8d; font-size: 11px;")
                form_grid.addWidget(lbl, row, 0)
                form_grid.addWidget(widget, row, 1)
                return widget

            edit_name = QLineEdit(booking.customer_name)
            edit_phone = QLineEdit(booking.customer_phone or "")
            edit_phone.setPlaceholderText("03xxxxxxxxx")
            
            # Use current models from the system
            edit_model = QComboBox()
            prices = price_service.get_all_active_prices()
            models = sorted(list(set(p.product_model.model_name for p in prices if p.product_model)))
            edit_model.addItems(models)
            edit_model.setCurrentText(booking.motorcycle_model)

            edit_color = QComboBox()
            # Initial colors for selected model
            current_prices = price_service.get_active_prices_for_model(booking.motorcycle_model)
            colors = []
            for p in current_prices:
                opt = p.optional_features or {}
                c_str = opt.get("colors") or opt.get("color") or ""
                for c in str(c_str).split(","):
                    val = c.strip()
                    if val and val not in colors: colors.append(val)
            edit_color.addItems(colors)
            edit_color.setCurrentText(booking.color)

            edit_total = QDoubleSpinBox()
            edit_total.setRange(0, 10000000)
            edit_total.setValue(booking.total_price)
            edit_total.setPrefix("Rs. ")
            edit_total.setDecimals(0)
            edit_total.setEnabled(False) # Price linked to model/color

            edit_advance = QDoubleSpinBox()
            edit_advance.setRange(0, 10000000)
            edit_advance.setValue(booking.advance_paid)
            edit_advance.setPrefix("Rs. ")
            edit_advance.setDecimals(0)

            add_field(0, "Customer Name:", edit_name)
            add_field(1, "Phone Number:", edit_phone)
            add_field(2, "Motorcycle Model:", edit_model)
            add_field(3, "Color:", edit_color)
            add_field(4, "Total Price:", edit_total)
            add_field(5, "Advance Paid:", edit_advance)

            layout.addLayout(form_grid)

            # Logic for updating price when model/color changes
            def update_price():
                p = price_service.get_price_by_model_and_color(edit_model.currentText(), edit_color.currentText())
                if p:
                    edit_total.setValue(float(p.total_price or 0))
                else:
                    edit_total.setValue(0)

            def update_colors(model_name):
                edit_color.blockSignals(True)
                edit_color.clear()
                prices = price_service.get_active_prices_for_model(model_name)
                colors = []
                for p in prices:
                    opt = p.optional_features or {}
                    c_str = opt.get("colors") or opt.get("color") or ""
                    for c in str(c_str).split(","):
                        val = c.strip()
                        if val and val not in colors: colors.append(val)
                edit_color.addItems(colors)
                edit_color.blockSignals(False)
                update_price()

            edit_model.currentTextChanged.connect(update_colors)
            edit_color.currentTextChanged.connect(update_price)

            # Footer buttons
            btn_layout = QHBoxLayout()
            
            reprint_btn = QPushButton("🖨️ Reprint Receipt")
            reprint_btn.setStyleSheet("background-color: #95a5a6; color: white; padding: 10px; border-radius: 5px;")
            
            save_btn = QPushButton("💾 Save Changes")
            save_btn.setStyleSheet("background-color: #3498db; color: white; padding: 10px; border-radius: 5px;")
            
            cancel_btn = QPushButton("Cancel")
            cancel_btn.setStyleSheet("background-color: #e74c3c; color: white; padding: 10px; border-radius: 5px;")
            
            btn_layout.addWidget(reprint_btn)
            btn_layout.addStretch(1)
            btn_layout.addWidget(cancel_btn)
            btn_layout.addWidget(save_btn)
            layout.addLayout(btn_layout)

            # Disable modification if not ACTIVE
            is_active = (booking.status == "ACTIVE")
            if not is_active:
                edit_name.setEnabled(False)
                edit_phone.setEnabled(False)
                edit_model.setEnabled(False)
                edit_color.setEnabled(False)
                edit_advance.setEnabled(False)
                save_btn.setEnabled(False)
                save_btn.setText("Locked (Delivered)")
                save_btn.setStyleSheet("background-color: #bdc3c7; color: white; padding: 10px; border-radius: 5px;")

            def on_reprint():
                html = print_service_v2.render_advance_booking_receipt({
                    "booking_number": booking.booking_number,
                    "created_at": booking.created_at,
                    "customer_name": booking.customer_name,
                    "customer_phone": getattr(booking, "customer_phone", "") or "",
                    "motorcycle_model": booking.motorcycle_model,
                    "color": booking.color,
                    "total_price": booking.total_price,
                    "advance_paid": booking.advance_paid,
                    "balance_amount": booking.balance_amount,
                })
                print_service_v2.print_html_direct(html)
                dialog.accept()

            def on_save():
                try:
                    advance_booking_service.update_booking(
                        db=db,
                        booking_number=booking.booking_number,
                        customer_name=edit_name.text(),
                        customer_phone=edit_phone.text(),
                        motorcycle_model=edit_model.currentText(),
                        color=edit_color.currentText(),
                        total_price=edit_total.value(),
                        advance_paid=edit_advance.value(),
                    )
                    self._reload_advance_bookings()
                    QMessageBox.information(self, "Success", "Booking updated successfully.")
                    dialog.accept()
                except Exception as e:
                    self._show_error("Update Failed", str(e))

            reprint_btn.clicked.connect(on_reprint)
            save_btn.clicked.connect(on_save)
            cancel_btn.clicked.connect(dialog.reject)

            dialog.exec()

        except Exception as e:
            logger.error(f"Error opening booking edit dialog: {e}", exc_info=True)
            self._show_error("Error", f"Could not load booking details: {e}")
        finally:
            db.close()

    # ---------------------------------------------------------------
    # Quotation Module — completely independent of Invoice/Advance
    # Booking. Reads live model/color/price data from price_service
    # (the existing Price Table) but snapshots the chosen price onto
    # its own QuotationItem rows via quotation_service, exactly like
    # AdvanceBooking does, so a later Price Table change never rewrites
    # a historical quotation.
    # ---------------------------------------------------------------

    def _create_quotation_page(self) -> QWidget:
        page = PanScrollArea(self)
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        host = QWidget()
        host.setStyleSheet("""
            QWidget { background-color: #f8f9fa; }
            QLabel#pageHeader { font-size: 26px; font-weight: bold; color: #2c3e50; }
            QFrame#card { background-color: white; border: 1px solid #e0e0e0; border-radius: 12px; }
            QLabel.fieldLabel { color: #7f8c8d; font-weight: bold; font-size: 11px; text-transform: uppercase; letter-spacing: 1px; }
            QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit { padding: 8px 12px; border: 1px solid #dee2e6; border-radius: 8px; background-color: #ffffff; font-size: 13px; }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QDateEdit:focus { border: 2px solid #3498db; background-color: #f7fbfe; }
            QPushButton#primaryButton { background-color: #3498db; color: white; border: none; border-radius: 8px; font-weight: bold; padding: 10px 20px; }
            QPushButton#primaryButton:hover { background-color: #2980b9; }
            QPushButton#resetButton { background-color: #f8f9fa; color: #2c3e50; border: 1px solid #dee2e6; border-radius: 8px; font-weight: bold; padding: 10px 20px; }
            QPushButton#resetButton:hover { background-color: #e9ecef; }
            QTableView, QTableWidget {
                background-color: white;
                border: 1px solid #e0e0e0;
                border-radius: 12px;
                gridline-color: #f1f1f1;
                alternate-background-color: #fafafa;
                selection-background-color: #e3f2fd;
                selection-color: #1976d2;
                outline: none;
            }
            QHeaderView::section {
                background-color: #f8f9fa;
                color: #5a6268;
                padding: 12px;
                font-weight: bold;
                text-transform: uppercase;
                font-size: 11px;
                border: none;
                border-bottom: 2px solid #e9ecef;
            }
        """)
        page.setWidget(host)

        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)

        container = QWidget()
        container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(24, 24, 24, 24)
        container_layout.setSpacing(18)
        host_layout.addWidget(container, 0, Qt.AlignmentFlag.AlignTop)

        header_widget = QWidget()
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_v = QVBoxLayout()
        header = QLabel("Quotation")
        header.setObjectName("pageHeader")
        header_v.addWidget(header)
        subtitle = QLabel("Create price quotations from the live Price Table and print/share with customers.")
        subtitle.setStyleSheet("color: #7f8c8d; font-size: 13px;")
        header_v.addWidget(subtitle)
        header_layout.addLayout(header_v)
        header_layout.addStretch(1)
        container_layout.addWidget(header_widget)

        def make_label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setProperty("class", "fieldLabel")
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return lbl

        # --- Customer details card ---
        customer_card = QFrame()
        customer_card.setObjectName("card")
        customer_grid = QGridLayout(customer_card)
        customer_grid.setContentsMargins(25, 20, 25, 20)
        customer_grid.setHorizontalSpacing(20)
        customer_grid.setVerticalSpacing(14)
        customer_grid.setColumnStretch(1, 1)
        customer_grid.setColumnStretch(3, 1)

        self.quo_customer_name = QLineEdit()
        self.quo_customer_name.setPlaceholderText("Customer Name")

        def force_upper(le: QLineEdit) -> None:
            t = le.text()
            up = to_uppercase_preserving(t)
            if up != t:
                pos = le.cursorPosition()
                le.blockSignals(True)
                le.setText(up)
                le.setCursorPosition(pos)
                le.blockSignals(False)

        self.quo_customer_name.textChanged.connect(lambda: force_upper(self.quo_customer_name))

        self.quo_customer_phone = QLineEdit()
        self.quo_customer_phone.setPlaceholderText("03xxxxxxxxx")

        def format_quo_phone_input() -> None:
            text = self.quo_customer_phone.text()
            digits = "".join(c for c in text if c.isdigit())
            if len(digits) > 11:
                digits = digits[:11]
            if digits != text:
                pos = self.quo_customer_phone.cursorPosition()
                self.quo_customer_phone.setText(digits)
                self.quo_customer_phone.setCursorPosition(min(pos, len(digits)))

        self.quo_customer_phone.textChanged.connect(format_quo_phone_input)

        self.quo_customer_address = QLineEdit()
        self.quo_customer_address.setPlaceholderText("Customer Address")

        self.quo_valid_until = QDateEdit()
        self.quo_valid_until.setCalendarPopup(True)
        self.quo_valid_until.setDate(QDate.currentDate().addDays(15))

        self.quo_notes = QLineEdit()
        self.quo_notes.setPlaceholderText("Optional notes shown on the printed quotation")

        customer_grid.addWidget(make_label("Customer Name"), 0, 0)
        customer_grid.addWidget(self.quo_customer_name, 0, 1)
        customer_grid.addWidget(make_label("Customer Phone"), 0, 2)
        customer_grid.addWidget(self.quo_customer_phone, 0, 3)
        customer_grid.addWidget(make_label("Address"), 1, 0)
        customer_grid.addWidget(self.quo_customer_address, 1, 1)
        customer_grid.addWidget(make_label("Valid Until"), 1, 2)
        customer_grid.addWidget(self.quo_valid_until, 1, 3)
        customer_grid.addWidget(make_label("Notes"), 2, 0)
        customer_grid.addWidget(self.quo_notes, 2, 1, 1, 3)
        container_layout.addWidget(customer_card)

        # --- Line items card ---
        items_card = QFrame()
        items_card.setObjectName("card")
        items_card_layout = QVBoxLayout(items_card)
        items_card_layout.setContentsMargins(25, 20, 25, 20)
        items_card_layout.setSpacing(10)

        items_header_row = QHBoxLayout()
        items_title = QLabel("Line Items")
        items_title.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
        items_header_row.addWidget(items_title)
        items_header_row.addStretch(1)
        add_line_btn = QPushButton("➕ Add Line")
        add_line_btn.setObjectName("resetButton")
        add_line_btn.clicked.connect(self._add_quotation_line_row)
        items_header_row.addWidget(add_line_btn)
        items_card_layout.addLayout(items_header_row)

        self.quo_items_table = QTableWidget(0, 7)
        self.quo_items_table.setHorizontalHeaderLabels(
            ["#", "Model", "Available Colors", "Qty", "Unit Price (Rs.)", "Line Total (Rs.)", ""]
        )
        self.quo_items_table.verticalHeader().setVisible(False)
        self.quo_items_table.horizontalHeader().setStretchLastSection(False)
        self.quo_items_table.setColumnWidth(0, 30)
        self.quo_items_table.setColumnWidth(3, 70)
        self.quo_items_table.setColumnWidth(4, 130)
        self.quo_items_table.setColumnWidth(5, 130)
        self.quo_items_table.setColumnWidth(6, 46)
        self.quo_items_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.quo_items_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.quo_items_table.setMinimumHeight(160)
        items_card_layout.addWidget(self.quo_items_table)

        # --- Totals row ---
        totals_row = QHBoxLayout()
        totals_row.addStretch(1)
        totals_row.addWidget(make_label("Subtotal"))
        self.quo_subtotal_display = QLineEdit("Rs. 0")
        self.quo_subtotal_display.setReadOnly(True)
        self.quo_subtotal_display.setFixedWidth(140)
        totals_row.addWidget(self.quo_subtotal_display)

        totals_row.addWidget(make_label("Discount"))
        self.quo_discount_spin = QDoubleSpinBox()
        self.quo_discount_spin.setMaximum(100000000)
        self.quo_discount_spin.setDecimals(0)
        self.quo_discount_spin.setPrefix("Rs. ")
        self.quo_discount_spin.setFixedWidth(140)
        self.quo_discount_spin.valueChanged.connect(self._recalc_quotation_totals)
        totals_row.addWidget(self.quo_discount_spin)

        totals_row.addWidget(make_label("Total"))
        self.quo_total_display = QLineEdit("Rs. 0")
        self.quo_total_display.setReadOnly(True)
        self.quo_total_display.setFixedWidth(160)
        self.quo_total_display.setStyleSheet("font-weight: bold; font-size: 15px; color: #2c3e50;")
        totals_row.addWidget(self.quo_total_display)
        items_card_layout.addLayout(totals_row)

        container_layout.addWidget(items_card)

        # --- Accessories card (optional, manually priced - no catalog) ---
        accessories_card = QFrame()
        accessories_card.setObjectName("card")
        accessories_card_layout = QVBoxLayout(accessories_card)
        accessories_card_layout.setContentsMargins(25, 20, 25, 20)
        accessories_card_layout.setSpacing(10)

        accessories_header_row = QHBoxLayout()
        accessories_title = QLabel("Accessories / Add-ons (Optional)")
        accessories_title.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
        accessories_header_row.addWidget(accessories_title)
        accessories_header_row.addStretch(1)
        add_accessory_btn = QPushButton("➕ Add Accessory")
        add_accessory_btn.setObjectName("resetButton")
        add_accessory_btn.clicked.connect(self._add_quotation_accessory_row)
        accessories_header_row.addWidget(add_accessory_btn)
        accessories_card_layout.addLayout(accessories_header_row)

        self.quo_accessories_table = QTableWidget(0, 6)
        self.quo_accessories_table.setHorizontalHeaderLabels(
            ["#", "Item (e.g. Helmet, Safeguard)", "Qty", "Unit Price (Rs.)", "Line Total (Rs.)", ""]
        )
        self.quo_accessories_table.verticalHeader().setVisible(False)
        self.quo_accessories_table.horizontalHeader().setStretchLastSection(False)
        self.quo_accessories_table.setColumnWidth(0, 30)
        self.quo_accessories_table.setColumnWidth(2, 70)
        self.quo_accessories_table.setColumnWidth(3, 130)
        self.quo_accessories_table.setColumnWidth(4, 130)
        self.quo_accessories_table.setColumnWidth(5, 46)
        self.quo_accessories_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.quo_accessories_table.setMinimumHeight(100)
        accessories_card_layout.addWidget(self.quo_accessories_table)

        accessories_totals_row = QHBoxLayout()
        accessories_totals_row.addStretch(1)
        accessories_totals_row.addWidget(make_label("Accessories Subtotal"))
        self.quo_accessories_subtotal_display = QLineEdit("Rs. 0")
        self.quo_accessories_subtotal_display.setReadOnly(True)
        self.quo_accessories_subtotal_display.setFixedWidth(140)
        accessories_totals_row.addWidget(self.quo_accessories_subtotal_display)
        accessories_card_layout.addLayout(accessories_totals_row)

        container_layout.addWidget(accessories_card)

        # --- Action buttons ---
        btn_bar = QHBoxLayout()
        btn_bar.addStretch(1)
        reset_btn = QPushButton("↺ Reset Form")
        reset_btn.setObjectName("resetButton")
        reset_btn.clicked.connect(self._reset_quotation_form)
        save_btn = QPushButton("💾 Save Quotation")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self._save_quotation)
        btn_bar.addWidget(reset_btn)
        btn_bar.addWidget(save_btn)
        container_layout.addLayout(btn_bar)

        # --- Saved quotations list ---
        list_card = QFrame()
        list_card.setObjectName("card")
        list_card_layout = QVBoxLayout(list_card)
        list_card_layout.setContentsMargins(25, 20, 25, 20)
        list_card_layout.setSpacing(10)

        list_header_row = QHBoxLayout()
        list_title = QLabel("Saved Quotations")
        list_title.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
        list_header_row.addWidget(list_title)
        list_header_row.addStretch(1)

        self.quo_search_input = QLineEdit()
        self.quo_search_input.setPlaceholderText("Search by customer, phone, or quotation #")
        self.quo_search_input.setFixedWidth(260)
        self.quo_search_input.textChanged.connect(self._reload_quotations)
        list_header_row.addWidget(self.quo_search_input)

        self.quo_status_filter = QComboBox()
        self.quo_status_filter.addItems(["ALL", "PENDING", "CANCELLED"])
        self.quo_status_filter.currentTextChanged.connect(self._reload_quotations)
        list_header_row.addWidget(self.quo_status_filter)

        print_btn = QPushButton("🖨️ Print Selected")
        print_btn.setObjectName("resetButton")
        print_btn.setToolTip("Prints immediately on A4 to the default printer - no preview dialog.")
        print_btn.clicked.connect(self._print_selected_quotation)
        list_header_row.addWidget(print_btn)

        cancel_btn = QPushButton("❌ Cancel Selected")
        cancel_btn.setObjectName("resetButton")
        cancel_btn.clicked.connect(self._cancel_selected_quotation)
        list_header_row.addWidget(cancel_btn)

        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.setObjectName("resetButton")
        refresh_btn.clicked.connect(self._reload_quotations)
        list_header_row.addWidget(refresh_btn)

        list_card_layout.addLayout(list_header_row)

        self.quo_table_model = QuotationsTableModel()
        self.quo_table_view = QTableView()
        self.quo_table_view.setModel(self.quo_table_model)
        self.quo_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.quo_table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.quo_table_view.setAlternatingRowColors(True)
        self.quo_table_view.setMinimumHeight(260)
        self.quo_table_view.horizontalHeader().setStretchLastSection(True)
        self.quo_table_view.doubleClicked.connect(self._on_quotation_double_clicked)
        list_card_layout.addWidget(self.quo_table_view)

        container_layout.addWidget(list_card)

        self._add_quotation_line_row()
        self._reload_quotations()

        return page

    def _build_quotation_line_row(self, table: QTableWidget, on_change) -> dict:
        """Appends one model/color/qty/price row to `table` (used for both
        the main form's grid and the edit dialog's own grid). `on_change`
        is called whenever this row's price/qty changes, so the caller
        controls which totals widgets get recalculated."""
        row = table.rowCount()
        table.insertRow(row)
        # The host stylesheet pads QLineEdit/QComboBox/QDoubleSpinBox by 8px
        # top+bottom; a table's default row height doesn't account for that
        # padding on embedded cell widgets, which clips the top of capital
        # letters in the Available Colors field (digits/combo text happen
        # to still look fine, masking it there) unless the row is made
        # tall enough up front.
        table.setRowHeight(row, 42)
        table.setItem(row, 0, QTableWidgetItem(str(row + 1)))

        model_combo = QComboBox()
        model_combo.setEditable(False)
        combo_style.style_combo(model_combo, "fa5s.motorcycle", "Select model")
        model_combo.addItem("")
        prices = price_service.get_all_active_prices()
        models: List[str] = []
        for p in prices:
            if p.product_model and p.product_model.model_name and p.product_model.model_name not in models:
                models.append(p.product_model.model_name)
        for m in models:
            model_combo.addItem(m)

        # Read-only display of every color linked to the selected model in
        # the Price Table, comma-separated - not a single-choice picker.
        # A quotation shows the customer every color the model comes in,
        # rather than forcing staff to commit to one before the sale.
        color_display = QLineEdit("")
        color_display.setReadOnly(True)
        color_display.setPlaceholderText("Select a model to see its available colors")

        qty_spin = QDoubleSpinBox()
        qty_spin.setDecimals(0)
        qty_spin.setMinimum(1)
        qty_spin.setMaximum(1000)
        qty_spin.setValue(1)

        unit_price_display = QLineEdit("0")
        unit_price_display.setReadOnly(True)
        unit_price_display.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        line_total_display = QLineEdit("0")
        line_total_display.setReadOnly(True)
        line_total_display.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        remove_btn = QPushButton("✕")
        remove_btn.setFixedSize(26, 26)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip("Remove this line")
        remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #fdecea;
                color: #c0392b;
                border: 1px solid #f1b0b7;
                border-radius: 13px;
                font-weight: bold;
                font-size: 12px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #e74c3c;
                color: white;
                border: 1px solid #e74c3c;
            }
            QPushButton:pressed {
                background-color: #c0392b;
            }
        """)
        remove_cell = QWidget()
        remove_cell_layout = QHBoxLayout(remove_cell)
        remove_cell_layout.setContentsMargins(0, 0, 0, 0)
        remove_cell_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        remove_cell_layout.addWidget(remove_btn)

        def load_colors_for_model(model_name: str) -> None:
            colors: List[str] = []
            if model_name:
                active_prices = price_service.get_active_prices_for_model(model_name)
                for p in active_prices:
                    opt = getattr(p, "optional_features", None)
                    if opt and isinstance(opt, dict):
                        colors_str = opt.get("colors") or opt.get("color") or ""
                        if colors_str:
                            for part in str(colors_str).split(","):
                                value = part.strip()
                                if value and value not in colors:
                                    colors.append(value)
            color_display.setText(", ".join(colors))

        def update_price_and_total() -> None:
            model_name = model_combo.currentText()
            # No specific color is chosen (the field just lists every color
            # the model comes in) - resolve the model's price directly;
            # get_price_by_model_and_color() already falls back to the
            # model's first active price when color is blank.
            price = price_service.get_price_by_model_and_color(model_name, "") if model_name else None
            unit_price = float(getattr(price, "total_price", 0) or 0) if price else 0.0
            unit_price_display.setText(f"{unit_price:,.0f}")
            line_total = unit_price * float(qty_spin.value())
            line_total_display.setText(f"{line_total:,.0f}")
            on_change()

        def on_model_changed(model_name: str) -> None:
            load_colors_for_model(model_name)
            update_price_and_total()

        model_combo.currentTextChanged.connect(on_model_changed)
        qty_spin.valueChanged.connect(lambda _val=None: update_price_and_total())

        def on_remove() -> None:
            for r in range(table.rowCount()):
                if table.cellWidget(r, 6) is remove_cell:
                    table.removeRow(r)
                    break
            on_change()

        remove_btn.clicked.connect(on_remove)

        table.setCellWidget(row, 1, model_combo)
        table.setCellWidget(row, 2, color_display)
        table.setCellWidget(row, 3, qty_spin)
        table.setCellWidget(row, 4, unit_price_display)
        table.setCellWidget(row, 5, line_total_display)
        table.setCellWidget(row, 6, remove_cell)

        return {
            "model_combo": model_combo,
            "color_display": color_display,
            "qty_spin": qty_spin,
            "unit_price_display": unit_price_display,
            "line_total_display": line_total_display,
        }

    def _add_quotation_line_row(self) -> None:
        self._build_quotation_line_row(self.quo_items_table, self._recalc_quotation_totals)
        self._recalc_quotation_totals()

    def _recalc_quotation_line_totals_for_table(
        self, table: QTableWidget, discount_spin: QDoubleSpinBox,
        subtotal_display: QLineEdit, total_display: QLineEdit,
        extra_subtotal: float = 0.0,
    ) -> None:
        subtotal = 0.0
        for row in range(table.rowCount()):
            table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            unit_price_display = table.cellWidget(row, 4)
            line_total_display = table.cellWidget(row, 5)
            if not isinstance(unit_price_display, QLineEdit) or not isinstance(line_total_display, QLineEdit):
                continue
            try:
                line_total = float((line_total_display.text() or "0").replace(",", ""))
            except ValueError:
                line_total = 0.0
            subtotal += line_total

        subtotal += float(extra_subtotal or 0.0)

        discount = float(discount_spin.value())
        if discount > subtotal:
            discount = subtotal
            discount_spin.blockSignals(True)
            discount_spin.setValue(discount)
            discount_spin.blockSignals(False)
        total = subtotal - discount
        subtotal_display.setText(f"Rs. {subtotal:,.0f}")
        total_display.setText(f"Rs. {total:,.0f}")

    def _recalc_accessory_subtotal_for_table(self, table: QTableWidget, subtotal_display: QLineEdit) -> float:
        subtotal = 0.0
        for row in range(table.rowCount()):
            table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            qty_spin = table.cellWidget(row, 2)
            unit_price_spin = table.cellWidget(row, 3)
            line_total_display = table.cellWidget(row, 4)
            if not isinstance(qty_spin, QDoubleSpinBox) or not isinstance(unit_price_spin, QDoubleSpinBox) or not isinstance(line_total_display, QLineEdit):
                continue
            line_total = float(qty_spin.value()) * float(unit_price_spin.value())
            line_total_display.setText(f"{line_total:,.0f}")
            subtotal += line_total
        subtotal_display.setText(f"Rs. {subtotal:,.0f}")
        return subtotal

    def _recalc_quotation_totals(self) -> None:
        if not hasattr(self, "quo_items_table"):
            return
        accessories_subtotal = 0.0
        if hasattr(self, "quo_accessories_table"):
            accessories_subtotal = self._recalc_accessory_subtotal_for_table(
                self.quo_accessories_table, self.quo_accessories_subtotal_display
            )
        self._recalc_quotation_line_totals_for_table(
            self.quo_items_table, self.quo_discount_spin, self.quo_subtotal_display, self.quo_total_display,
            extra_subtotal=accessories_subtotal,
        )

    def _build_quotation_accessory_row(self, table: QTableWidget, on_change) -> dict:
        """Appends one manually-priced accessory row (helmet, safeguard,
        etc.) to `table`. Deliberately no catalog/price lookup - staff type
        the item name and price by hand, per explicit instruction."""
        row = table.rowCount()
        table.insertRow(row)
        table.setRowHeight(row, 42)
        table.setItem(row, 0, QTableWidgetItem(str(row + 1)))

        item_name_input = QLineEdit()
        item_name_input.setPlaceholderText("e.g. Helmet")

        qty_spin = QDoubleSpinBox()
        qty_spin.setDecimals(0)
        qty_spin.setMinimum(1)
        qty_spin.setMaximum(1000)
        qty_spin.setValue(1)

        unit_price_spin = QDoubleSpinBox()
        unit_price_spin.setDecimals(0)
        unit_price_spin.setMinimum(0)
        unit_price_spin.setMaximum(10000000)
        unit_price_spin.setPrefix("Rs. ")

        line_total_display = QLineEdit("0")
        line_total_display.setReadOnly(True)
        line_total_display.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        remove_btn = QPushButton("✕")
        remove_btn.setFixedSize(26, 26)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip("Remove this accessory")
        remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #fdecea;
                color: #c0392b;
                border: 1px solid #f1b0b7;
                border-radius: 13px;
                font-weight: bold;
                font-size: 12px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #e74c3c;
                color: white;
                border: 1px solid #e74c3c;
            }
            QPushButton:pressed {
                background-color: #c0392b;
            }
        """)
        remove_cell = QWidget()
        remove_cell_layout = QHBoxLayout(remove_cell)
        remove_cell_layout.setContentsMargins(0, 0, 0, 0)
        remove_cell_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        remove_cell_layout.addWidget(remove_btn)

        def update_line_total() -> None:
            line_total = float(qty_spin.value()) * float(unit_price_spin.value())
            line_total_display.setText(f"{line_total:,.0f}")
            on_change()

        qty_spin.valueChanged.connect(lambda _val=None: update_line_total())
        unit_price_spin.valueChanged.connect(lambda _val=None: update_line_total())

        def on_remove() -> None:
            for r in range(table.rowCount()):
                if table.cellWidget(r, 5) is remove_cell:
                    table.removeRow(r)
                    break
            on_change()

        remove_btn.clicked.connect(on_remove)

        table.setCellWidget(row, 1, item_name_input)
        table.setCellWidget(row, 2, qty_spin)
        table.setCellWidget(row, 3, unit_price_spin)
        table.setCellWidget(row, 4, line_total_display)
        table.setCellWidget(row, 5, remove_cell)

        return {
            "item_name_input": item_name_input,
            "qty_spin": qty_spin,
            "unit_price_spin": unit_price_spin,
            "line_total_display": line_total_display,
        }

    def _add_quotation_accessory_row(self) -> None:
        self._build_quotation_accessory_row(self.quo_accessories_table, self._recalc_quotation_totals)
        self._recalc_quotation_totals()

    def _collect_quotation_accessory_items(self, table: QTableWidget) -> List[Dict]:
        items: List[Dict] = []
        for row in range(table.rowCount()):
            name_input = table.cellWidget(row, 1)
            qty_spin = table.cellWidget(row, 2)
            unit_price_spin = table.cellWidget(row, 3)
            if not isinstance(name_input, QLineEdit):
                continue
            name = (name_input.text() or "").strip()
            if not name:
                continue
            qty = float(qty_spin.value()) if isinstance(qty_spin, QDoubleSpinBox) else 0.0
            unit_price = float(unit_price_spin.value()) if isinstance(unit_price_spin, QDoubleSpinBox) else 0.0
            items.append({
                "item_name": name,
                "quantity": qty,
                "unit_price": unit_price,
            })
        return items

    def _collect_quotation_line_items(self, table: QTableWidget) -> List[Dict]:
        items: List[Dict] = []
        for row in range(table.rowCount()):
            model_combo = table.cellWidget(row, 1)
            color_display = table.cellWidget(row, 2)
            qty_spin = table.cellWidget(row, 3)
            if not isinstance(model_combo, QComboBox):
                continue
            model_name = (model_combo.currentText() or "").strip()
            if not model_name:
                continue
            # color_display lists every color the model comes in
            # (comma-separated, read-only) - not a single selection.
            colors = (color_display.text() or "").strip() if isinstance(color_display, QLineEdit) else ""
            qty = float(qty_spin.value()) if isinstance(qty_spin, QDoubleSpinBox) else 0.0
            price = price_service.get_price_by_model_and_color(model_name, "")
            unit_price = float(getattr(price, "total_price", 0) or 0) if price else 0.0
            items.append({
                "motorcycle_model": model_name,
                "color": colors,
                "quantity": qty,
                "unit_price": unit_price,
            })
        return items

    def _reset_quotation_form(self) -> None:
        self.quo_customer_name.clear()
        self.quo_customer_phone.clear()
        self.quo_customer_address.clear()
        self.quo_notes.clear()
        self.quo_valid_until.setDate(QDate.currentDate().addDays(15))
        self.quo_discount_spin.setValue(0)
        self.quo_items_table.setRowCount(0)
        self._add_quotation_line_row()
        self.quo_accessories_table.setRowCount(0)
        self._recalc_quotation_totals()

    def _save_quotation(self) -> None:
        name = (self.quo_customer_name.text() or "").strip()
        phone = (self.quo_customer_phone.text() or "").strip()

        if not name:
            self._show_error("Validation Error", "Customer Name is required.")
            self.quo_customer_name.setFocus()
            return
        if phone and not re.match(r"^03\d{9}$", phone):
            self._show_error("Validation Error", "Please enter a valid phone number (e.g., 03001234567).")
            self.quo_customer_phone.setFocus()
            return

        items = self._collect_quotation_line_items(self.quo_items_table)
        if not items:
            self._show_error("Validation Error", "Add at least one line item with a Model/Color selected.")
            return

        valid_until_qdate = self.quo_valid_until.date()
        valid_until = dt.datetime(valid_until_qdate.year(), valid_until_qdate.month(), valid_until_qdate.day())

        db = SessionLocal()
        try:
            created_by = None
            if auth_session.is_logged_in():
                created_by = auth_session.current_full_name()
            quotation = quotation_service.create_quotation(
                db=db,
                customer_name=name,
                items=items,
                accessory_items=self._collect_quotation_accessory_items(self.quo_accessories_table),
                customer_phone=phone,
                customer_address=(self.quo_customer_address.text() or "").strip(),
                discount_amount=float(self.quo_discount_spin.value()),
                valid_until=valid_until,
                notes=(self.quo_notes.text() or "").strip(),
                created_by=created_by,
            )
            self._show_success("Saved", f"Quotation {quotation.quotation_number} saved successfully.")
            self._reset_quotation_form()
            self._reload_quotations()
        except ValueError as e:
            self._show_error("Validation Error", str(e))
        except Exception as e:
            logger.error(f"Quotation save failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to save quotation: {e}")
        finally:
            db.close()

    def _reload_quotations(self) -> None:
        if not hasattr(self, "quo_table_model"):
            return
        status = self.quo_status_filter.currentText() if hasattr(self, "quo_status_filter") else "ALL"
        search = self.quo_search_input.text() if hasattr(self, "quo_search_input") else ""

        db = SessionLocal()
        try:
            quotations = quotation_service.list_quotations(db, limit=300, status=status, search=search)
            rows = [
                QuotationRow(
                    quotation_number=q.quotation_number,
                    created_at=q.created_at,
                    customer_name=q.customer_name,
                    customer_phone=q.customer_phone or "",
                    item_count=len(q.items),
                    subtotal=q.subtotal,
                    discount_amount=q.discount_amount,
                    total_amount=q.total_amount,
                    status=q.status,
                )
                for q in quotations
            ]
            self.quo_table_model.update_rows(rows)
        finally:
            db.close()

    def _get_selected_quotation_number(self) -> str | None:
        if not hasattr(self, "quo_table_view"):
            return None
        selection_model = self.quo_table_view.selectionModel()
        selection = selection_model.selectedRows()
        if selection:
            row = selection[0].row()
        else:
            current = self.quo_table_view.currentIndex()
            if not current.isValid():
                return None
            row = current.row()
        return self.quo_table_model._rows[row].quotation_number

    def _print_selected_quotation(self) -> None:
        quotation_number = self._get_selected_quotation_number()
        if not quotation_number:
            self._show_error("Selection Required", "Please select a quotation to print.")
            return

        db = SessionLocal()
        try:
            quotation = quotation_service.get_by_number(db, quotation_number)
            if not quotation:
                self._show_error("Error", "Quotation not found.")
                return
            html = print_service_v2.render_quotation({
                "quotation_number": quotation.quotation_number,
                "created_at": quotation.created_at,
                "valid_until": quotation.valid_until,
                "customer_name": quotation.customer_name,
                "customer_phone": quotation.customer_phone or "",
                "customer_address": quotation.customer_address or "",
                "subtotal": quotation.subtotal,
                "accessories_subtotal": quotation.accessories_subtotal,
                "discount_amount": quotation.discount_amount,
                "total_amount": quotation.total_amount,
                "notes": quotation.notes or "",
                "items": [
                    {
                        "motorcycle_model": item.motorcycle_model,
                        "color": item.color or "",
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "line_total": item.line_total,
                    }
                    for item in quotation.items
                ],
                "accessory_items": [
                    {
                        "item_name": accessory.item_name,
                        "quantity": accessory.quantity,
                        "unit_price": accessory.unit_price,
                        "line_total": accessory.line_total,
                    }
                    for accessory in quotation.accessory_items
                ],
            })
            print_service_v2.print_html_direct(html)
        except Exception as e:
            logger.error(f"Quotation print failed: {e}", exc_info=True)
            self._show_error("Print Error", f"Failed to print quotation: {e}")
        finally:
            db.close()

    def _cancel_selected_quotation(self) -> None:
        quotation_number = self._get_selected_quotation_number()
        if not quotation_number:
            self._show_error("Selection Required", "Please select a quotation to cancel.")
            return

        confirm = QMessageBox.question(
            self, "Confirm Cancellation",
            f"Cancel quotation {quotation_number}? It will remain visible but marked CANCELLED.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()
        try:
            quotation_service.cancel_quotation(db, quotation_number)
            self._reload_quotations()
        except Exception as e:
            self._show_error("Error", f"Failed to cancel quotation: {e}")
        finally:
            db.close()

    def _on_quotation_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        row_data = self.quo_table_model._rows[index.row()]

        db = SessionLocal()
        try:
            quotation = quotation_service.get_by_number(db, row_data.quotation_number)
            if not quotation:
                self._show_error("Error", "Quotation not found.")
                return

            if quotation.status != "PENDING":
                QMessageBox.information(
                    self, "Read Only",
                    f"Only PENDING quotations can be edited; this one is {quotation.status}.",
                )
                return

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Edit Quotation - {quotation.quotation_number}")
            dialog.setMinimumWidth(640)

            # The Line Items + Accessories tables can grow tall enough
            # (several rows in each) to exceed the available screen height,
            # which pushed Save/Cancel off-screen and left the dialog
            # effectively stuck - unreachable but still application-modal,
            # freezing the rest of the app. Scrollable body + a pinned
            # footer + a hard max-size clamp keeps the whole dialog, and
            # its buttons, always reachable regardless of content size.
            outer_layout = QVBoxLayout(dialog)
            outer_layout.setContentsMargins(0, 0, 0, 0)
            outer_layout.setSpacing(0)

            scroll_area = QScrollArea(dialog)
            scroll_area.setWidgetResizable(True)
            scroll_area.setFrameShape(QFrame.Shape.NoFrame)
            scroll_content = QWidget()
            layout = QVBoxLayout(scroll_content)
            layout.setContentsMargins(25, 25, 25, 15)
            layout.setSpacing(12)
            scroll_area.setWidget(scroll_content)
            outer_layout.addWidget(scroll_area, 1)

            screen = self.screen() if self.screen() else QApplication.primaryScreen()
            avail = screen.availableGeometry()
            max_h = max(400, int(avail.height() * 0.85))
            max_w = max(500, int(avail.width() * 0.9))
            dialog.setMaximumHeight(max_h)
            dialog.setMaximumWidth(max_w)
            dialog.resize(min(700, max_w), min(760, max_h))

            header = QLabel(f"Edit Quotation: {quotation.quotation_number}")
            header.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
            layout.addWidget(header)

            form_grid = QGridLayout()
            form_grid.setSpacing(10)

            def add_field(row, label_text, widget):
                lbl = QLabel(label_text)
                lbl.setStyleSheet("font-weight: bold; color: #7f8c8d; font-size: 11px;")
                form_grid.addWidget(lbl, row, 0)
                form_grid.addWidget(widget, row, 1)
                return widget

            edit_name = QLineEdit(quotation.customer_name)
            edit_phone = QLineEdit(quotation.customer_phone or "")
            edit_phone.setPlaceholderText("03xxxxxxxxx")
            edit_address = QLineEdit(quotation.customer_address or "")
            edit_notes = QLineEdit(quotation.notes or "")

            add_field(0, "Customer Name:", edit_name)
            add_field(1, "Phone:", edit_phone)
            add_field(2, "Address:", edit_address)
            add_field(3, "Notes:", edit_notes)
            layout.addLayout(form_grid)

            items_label = QLabel("Line Items")
            items_label.setStyleSheet("font-weight: bold; color: #2c3e50; margin-top: 8px;")
            layout.addWidget(items_label)

            dialog_table = QTableWidget(0, 7)
            dialog_table.setHorizontalHeaderLabels(
                ["#", "Model", "Available Colors", "Qty", "Unit Price (Rs.)", "Line Total (Rs.)", ""]
            )
            dialog_table.verticalHeader().setVisible(False)
            dialog_table.setColumnWidth(0, 30)
            dialog_table.setColumnWidth(3, 70)
            dialog_table.setColumnWidth(4, 130)
            dialog_table.setColumnWidth(5, 130)
            dialog_table.setColumnWidth(6, 46)
            dialog_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            dialog_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            dialog_table.setMinimumHeight(160)
            layout.addWidget(dialog_table)

            def recalc_dialog_totals() -> None:
                accessories_subtotal = self._recalc_accessory_subtotal_for_table(
                    dialog_accessories_table, dialog_accessories_subtotal
                )
                self._recalc_quotation_line_totals_for_table(
                    dialog_table, dialog_discount, dialog_subtotal, dialog_total,
                    extra_subtotal=accessories_subtotal,
                )

            def add_dialog_line(prefill: Optional[Dict] = None) -> None:
                widgets = self._build_quotation_line_row(dialog_table, recalc_dialog_totals)
                if prefill:
                    # Setting the model re-triggers load_colors_for_model(),
                    # which repopulates color_display on its own.
                    widgets["model_combo"].setCurrentText(prefill.get("motorcycle_model", ""))
                    widgets["qty_spin"].setValue(float(prefill.get("quantity", 1) or 1))

            add_line_btn = QPushButton("➕ Add Line")
            layout.addWidget(add_line_btn)
            add_line_btn.clicked.connect(lambda: add_dialog_line())

            accessories_label = QLabel("Accessories / Add-ons (Optional)")
            accessories_label.setStyleSheet("font-weight: bold; color: #2c3e50; margin-top: 8px;")
            layout.addWidget(accessories_label)

            dialog_accessories_table = QTableWidget(0, 6)
            dialog_accessories_table.setHorizontalHeaderLabels(
                ["#", "Item (e.g. Helmet, Safeguard)", "Qty", "Unit Price (Rs.)", "Line Total (Rs.)", ""]
            )
            dialog_accessories_table.verticalHeader().setVisible(False)
            dialog_accessories_table.setColumnWidth(0, 30)
            dialog_accessories_table.setColumnWidth(2, 70)
            dialog_accessories_table.setColumnWidth(3, 130)
            dialog_accessories_table.setColumnWidth(4, 130)
            dialog_accessories_table.setColumnWidth(5, 46)
            dialog_accessories_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            dialog_accessories_table.setMinimumHeight(100)
            layout.addWidget(dialog_accessories_table)

            dialog_accessories_subtotal_row = QHBoxLayout()
            dialog_accessories_subtotal_row.addStretch(1)
            dialog_accessories_subtotal_row.addWidget(QLabel("Accessories Subtotal:"))
            dialog_accessories_subtotal = QLineEdit("Rs. 0")
            dialog_accessories_subtotal.setReadOnly(True)
            dialog_accessories_subtotal.setFixedWidth(130)
            dialog_accessories_subtotal_row.addWidget(dialog_accessories_subtotal)
            layout.addLayout(dialog_accessories_subtotal_row)

            def add_dialog_accessory(prefill: Optional[Dict] = None) -> None:
                widgets = self._build_quotation_accessory_row(dialog_accessories_table, recalc_dialog_totals)
                if prefill:
                    widgets["item_name_input"].setText(prefill.get("item_name", ""))
                    widgets["qty_spin"].setValue(float(prefill.get("quantity", 1) or 1))
                    widgets["unit_price_spin"].setValue(float(prefill.get("unit_price", 0) or 0))

            add_accessory_btn = QPushButton("➕ Add Accessory")
            layout.addWidget(add_accessory_btn)
            add_accessory_btn.clicked.connect(lambda: add_dialog_accessory())

            totals_row = QHBoxLayout()
            totals_row.addStretch(1)
            totals_row.addWidget(QLabel("Subtotal:"))
            dialog_subtotal = QLineEdit("Rs. 0")
            dialog_subtotal.setReadOnly(True)
            dialog_subtotal.setFixedWidth(130)
            totals_row.addWidget(dialog_subtotal)
            totals_row.addWidget(QLabel("Discount:"))
            dialog_discount = QDoubleSpinBox()
            dialog_discount.setMaximum(100000000)
            dialog_discount.setDecimals(0)
            dialog_discount.setPrefix("Rs. ")
            dialog_discount.setFixedWidth(130)
            dialog_discount.setValue(float(quotation.discount_amount or 0))
            totals_row.addWidget(dialog_discount)
            totals_row.addWidget(QLabel("Total:"))
            dialog_total = QLineEdit("Rs. 0")
            dialog_total.setReadOnly(True)
            dialog_total.setFixedWidth(150)
            dialog_total.setStyleSheet("font-weight: bold;")
            totals_row.addWidget(dialog_total)
            layout.addLayout(totals_row)

            dialog_discount.valueChanged.connect(recalc_dialog_totals)

            for item in quotation.items:
                add_dialog_line({
                    "motorcycle_model": item.motorcycle_model,
                    "color": item.color,
                    "quantity": item.quantity,
                })
            for accessory in quotation.accessory_items:
                add_dialog_accessory({
                    "item_name": accessory.item_name,
                    "quantity": accessory.quantity,
                    "unit_price": accessory.unit_price,
                })
            recalc_dialog_totals()

            footer_widget = QWidget()
            footer_widget.setStyleSheet("background-color: #f8f9fa; border-top: 1px solid #e0e0e0;")
            btn_layout = QHBoxLayout(footer_widget)
            btn_layout.setContentsMargins(25, 12, 25, 12)
            save_btn = QPushButton("💾 Save Changes")
            save_btn.setStyleSheet("background-color: #3498db; color: white; padding: 10px; border-radius: 5px;")
            cancel_btn = QPushButton("Cancel")
            cancel_btn.setStyleSheet("background-color: #e74c3c; color: white; padding: 10px; border-radius: 5px;")
            btn_layout.addStretch(1)
            btn_layout.addWidget(cancel_btn)
            btn_layout.addWidget(save_btn)
            outer_layout.addWidget(footer_widget, 0)

            def on_save() -> None:
                items = self._collect_quotation_line_items(dialog_table)
                if not items:
                    self._show_error("Validation Error", "Add at least one line item with a Model/Color selected.")
                    return
                accessory_items = self._collect_quotation_accessory_items(dialog_accessories_table)
                try:
                    quotation_service.update_quotation(
                        db=db,
                        quotation_number=quotation.quotation_number,
                        customer_name=edit_name.text(),
                        customer_phone=edit_phone.text(),
                        customer_address=edit_address.text(),
                        items=items,
                        accessory_items=accessory_items,
                        discount_amount=float(dialog_discount.value()),
                        notes=edit_notes.text(),
                    )
                    self._reload_quotations()
                    QMessageBox.information(self, "Success", "Quotation updated successfully.")
                    dialog.accept()
                except Exception as e:
                    self._show_error("Update Failed", str(e))

            save_btn.clicked.connect(on_save)
            cancel_btn.clicked.connect(dialog.reject)

            # Explicitly center on the available screen (not just the
            # parent window) so the dialog can never open partially
            # off-screen even if the main window itself is positioned
            # near a screen edge.
            frame_geo = dialog.frameGeometry()
            frame_geo.moveCenter(avail.center())
            dialog.move(frame_geo.topLeft())

            dialog.exec()
        except Exception as e:
            logger.error(f"Error opening quotation edit dialog: {e}", exc_info=True)
            self._show_error("Error", f"Could not load quotation details: {e}")
        finally:
            db.close()

    def _mark_selected_booking_delivered(self) -> None:
        booking_number = self._get_selected_advance_booking_number()
        if not booking_number:
            self._show_error("Selection Required", "Please select a booking to mark as delivered.")
            return

        db = SessionLocal()
        try:
            booking = advance_booking_service.get_by_booking_number(db, booking_number)
            if not booking:
                self._show_error("Error", "Booking not found.")
                return
            required = float(getattr(booking, "balance_amount", 0.0) or 0.0)

            dialog = QDialog(self)
            dialog.setWindowTitle("Confirm Delivery Payment")
            dialog.setFixedWidth(420)
            dlg_layout = QVBoxLayout(dialog)
            dlg_layout.setContentsMargins(20, 20, 20, 20)
            dlg_layout.setSpacing(12)

            info = QLabel(
                f"<b>Booking:</b> {booking_number}<br/>"
                f"<b>Customer:</b> {booking.customer_name}<br/>"
                f"<b>Model:</b> {booking.motorcycle_model} ({booking.color})<br/>"
                f"<b>Remaining Balance:</b> Rs. {required:,.0f}"
            )
            info.setStyleSheet("color:#2c3e50;")
            dlg_layout.addWidget(info)

            pay_spin = QDoubleSpinBox()
            pay_spin.setDecimals(0)
            pay_spin.setMaximum(1000000000)
            pay_spin.setPrefix("Rs. ")
            pay_spin.setValue(required)
            dlg_layout.addWidget(pay_spin)

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            dlg_layout.addWidget(btns)
            btns.accepted.connect(dialog.accept)
            btns.rejected.connect(dialog.reject)

            if dialog.exec() != QDialog.DialogCode.Accepted:
                return

            paid = float(pay_spin.value())
            reply = QMessageBox.question(
                self,
                "Confirm",
                f"Confirm delivery for {booking_number} and record payment Rs. {paid:,.0f}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

            advance_booking_service.mark_delivered(db, booking_number, delivery_paid=paid)
            
            # Real-time state management: Notify all listeners about the delivery update
            # We decrement the count for this specific model
            model = booking.motorcycle_model
            active_count = db.query(AdvanceBooking).filter(
                AdvanceBooking.motorcycle_model == model,
                AdvanceBooking.status == "ACTIVE"
            ).count()
            booking_signals.booking_updated.emit(model, active_count)
            
            self._reload_advance_bookings()
        except Exception as e:
            logger.error(f"Advance booking mark delivered failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to mark delivered: {e}")
        finally:
            db.close()

    def _mark_selected_booking_active(self) -> None:
        booking_number = self._get_selected_advance_booking_number()
        if not booking_number:
            self._show_error("Selection Required", "Please select a booking to mark as active.")
            return
        db = SessionLocal()
        try:
            booking = advance_booking_service.get_by_booking_number(db, booking_number)
            if not booking:
                self._show_error("Error", "Booking not found.")
                return
            
            if booking.status.upper() == "DELIVERED":
                # If it was DELIVERED, use mark_active to reverse delivery
                reply = QMessageBox.question(
                    self,
                    "Confirm",
                    f"Reverse delivery of booking {booking_number} and mark as ACTIVE?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
                advance_booking_service.mark_active(db, booking_number)
            elif booking.status.upper() == "CANCELLED":
                # If it was CANCELLED, reactivate it
                reply = QMessageBox.question(
                    self,
                    "Confirm",
                    f"Reactivate cancelled booking {booking_number} and restore all advance/balance?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
                advance_booking_service.reactivate_booking(db, booking_number)
            else:
                self._show_error("Error", "Only DELIVERED or CANCELLED bookings can be made ACTIVE.")
                return
            
            model = booking.motorcycle_model
            # Update real-time model count
            active_count = db.query(AdvanceBooking).filter(
                AdvanceBooking.motorcycle_model == model,
                AdvanceBooking.status == "ACTIVE"
            ).count()
            booking_signals.booking_updated.emit(model, active_count)
            
            self._reload_advance_bookings()
        except Exception as e:
            logger.error(f"Advance booking mark active failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to mark active: {e}")
        finally:
            db.close()

    def _cancel_selected_booking(self) -> None:
        booking_number = self._get_selected_advance_booking_number()
        if not booking_number:
            self._show_error("Selection Required", "Please select a booking to cancel.")
            return
        
        db = SessionLocal()
        try:
            booking = advance_booking_service.get_by_booking_number(db, booking_number)
            if not booking:
                self._show_error("Error", "Booking not found.")
                return
            
            # Create a dialog to get refund amount and note
            dialog = QDialog(self)
            dialog.setWindowTitle("Cancel Booking")
            dialog.setMinimumWidth(400)
            layout = QVBoxLayout(dialog)
            
            # Info label
            info_label = QLabel(f"Customer: {booking.customer_name}\n"
                               f"Total Price: Rs. {booking.total_price:,.0f}\n"
                               f"Advance Remaining: Rs. {booking.advance_remaining:,.0f}")
            info_label.setStyleSheet("padding: 10px; background-color: #f8f9fa; border-radius: 8px;")
            layout.addWidget(info_label)
            
            # Refund amount input
            refund_layout = QHBoxLayout()
            refund_layout.addWidget(QLabel("Refund Amount:"))
            refund_spin = QDoubleSpinBox()
            refund_spin.setMaximum(1000000000)
            refund_spin.setDecimals(0)
            refund_spin.setPrefix("Rs. ")
            refund_spin.setValue(booking.advance_remaining)
            refund_layout.addWidget(refund_spin)
            layout.addLayout(refund_layout)
            
            # Note input
            note_layout = QHBoxLayout()
            note_layout.addWidget(QLabel("Note (optional):"))
            note_input = QLineEdit()
            note_layout.addWidget(note_input)
            layout.addLayout(note_layout)
            
            # Buttons
            btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            btn_box.accepted.connect(dialog.accept)
            btn_box.rejected.connect(dialog.reject)
            layout.addWidget(btn_box)
            
            if dialog.exec() == QDialog.DialogCode.Accepted:
                model = booking.motorcycle_model
                advance_booking_service.cancel_booking(
                    db, 
                    booking_number, 
                    refund_amount=refund_spin.value(), 
                    note=note_input.text()
                )
                
                # Update real-time model count
                active_count = db.query(AdvanceBooking).filter(
                    AdvanceBooking.motorcycle_model == model,
                    AdvanceBooking.status == "ACTIVE"
                ).count()
                booking_signals.booking_updated.emit(model, active_count)
                
                self._reload_advance_bookings()
                
        except Exception as e:
            logger.error(f"Advance booking cancel failed: {e}", exc_info=True)
            self._show_error("Error", f"Failed to cancel booking: {e}")
        finally:
            db.close()

    def _create_credit_ledger_page(self) -> QWidget:
        from app.qt_ui.credit_ledger_system_page import CreditLedgerSystemPage

        page = CreditLedgerSystemPage(self)
        self.credit_ledger_page = page
        return page

    def _create_spare_ledger_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        # Header Section
        header_layout = QHBoxLayout()
        header = QLabel("Spare Parts Ledger")
        header.setObjectName("pageHeader")
        header_layout.addWidget(header)
        header_layout.addStretch(1)

        new_txn_btn = QPushButton("+ New Transaction")
        new_txn_btn.setObjectName("primaryButton")
        new_txn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_txn_btn.clicked.connect(self._open_new_ledger_transaction_dialog)
        
        report_btn = QPushButton("Monthly Report")
        report_btn.setObjectName("resetButton")
        report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        report_btn.clicked.connect(self._open_spare_ledger_report_dialog)
        
        header_layout.addWidget(report_btn)
        header_layout.addWidget(new_txn_btn)
        layout.addLayout(header_layout)

        # Summary Stats Row
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(15)

        self.ledger_total_credit_card = self._create_stat_card("TOTAL CREDITS (IN)", "0.00", "#2ecc71")
        self.ledger_total_credit_card.setCursor(Qt.CursorShape.PointingHandCursor)
        # Make the card clickable using event filter
        class CreditCardClickFilter(QObject):
            def __init__(self, callback):
                super().__init__()
                self.callback = callback
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                    self.callback()
                    return True
                return super().eventFilter(obj, event)
        self._credit_card_click_filter = CreditCardClickFilter(self._open_credit_summary_dialog)
        self.ledger_total_credit_card.installEventFilter(self._credit_card_click_filter)
        
        self.ledger_total_debit_card = self._create_stat_card("SPARE PART ORDER", "0.00", "#e74c3c")
        self.ledger_balance_card = self._create_stat_card("CURRENT BALANCE", "0.00", "#3498db")

        stats_layout.addWidget(self.ledger_total_credit_card)
        stats_layout.addWidget(self.ledger_total_debit_card)
        stats_layout.addWidget(self.ledger_balance_card)
        layout.addLayout(stats_layout)

        # Controls Section
        controls_group = QFrame()
        controls_group.setObjectName("formGroup")
        controls_group.setStyleSheet("QFrame#formGroup { background-color: #fdfdfd; }")
        controls_layout = QHBoxLayout(controls_group)
        controls_layout.setContentsMargins(15, 10, 15, 10)
        controls_layout.setSpacing(15)

        search_label = QLabel("Search:")
        self.ledger_search_input = QLineEdit()
        self.ledger_search_input.setPlaceholderText("Ref # or description...")
        self.ledger_search_input.textChanged.connect(self._reload_spare_ledger)

        type_label = QLabel("Type:")
        self.ledger_type_combo = QComboBox()
        self.ledger_type_combo.addItems(["All", "CREDIT", "DEBIT"])
        self.ledger_type_combo.currentTextChanged.connect(self._reload_spare_ledger)

        month_label = QLabel("Month:")
        self.ledger_month_combo = QComboBox()
        self.ledger_month_combo.addItem("All Months")
        self.ledger_month_combo.currentTextChanged.connect(self._reload_spare_ledger)

        filter_button = QPushButton("↻ Refresh")
        filter_button.setObjectName("resetButton")
        filter_button.clicked.connect(self._reload_spare_ledger)

        controls_layout.addWidget(search_label)
        controls_layout.addWidget(self.ledger_search_input, 1)
        controls_layout.addWidget(type_label)
        controls_layout.addWidget(self.ledger_type_combo)
        controls_layout.addWidget(month_label)
        controls_layout.addWidget(self.ledger_month_combo)
        controls_layout.addWidget(filter_button)
        layout.addWidget(controls_group)

        # Table Section
        self.ledger_table_model = SpareLedgerTableModel()
        self.ledger_table_view = QTableView(page)
        self.ledger_table_view.setModel(self.ledger_table_model)
        self.ledger_table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.ledger_table_view.setAlternatingRowColors(True)
        self.ledger_table_view.horizontalHeader().setStretchLastSection(True)
        self.ledger_table_view.verticalHeader().setVisible(False)
        self.ledger_table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ledger_table_view.customContextMenuRequested.connect(self._show_ledger_context_menu)
        # Install Auto Scroll Manager
        self.ledger_table_auto_scroll = AutoScrollManager(self)
        self.ledger_table_auto_scroll.install_on_widget(self.ledger_table_view)
        
        layout.addWidget(self.ledger_table_view, 1)

        self._reload_spare_ledger()

        return page

    def _show_ledger_context_menu(self, pos) -> None:
        index = self.ledger_table_view.indexAt(pos)
        if not index.isValid():
            return

        row_data = self.ledger_table_model._rows[index.row()]
        if row_data.id == -1: # Don't allow editing virtual B/F row
            return

        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        edit_action = menu.addAction("Modify Transaction")
        delete_action = menu.addAction("Delete Transaction")
        
        action = menu.exec(self.ledger_table_view.viewport().mapToGlobal(pos))
        
        if action == edit_action:
            self._open_edit_ledger_transaction_dialog(row_data)
        elif action == delete_action:
            self._delete_ledger_transaction(row_data)

    def _delete_ledger_transaction(self, row_data: SpareLedgerRow) -> None:
        reply = QMessageBox.question(
            self, "Confirm Delete",
            f"Are you sure you want to delete this transaction?\n\n"
            f"Date: {row_data.timestamp.strftime('%Y-%m-%d %H:%M')}\n"
            f"Ref: {row_data.reference}\n"
            f"Amount: Rs. {max(row_data.credit, row_data.debit):,.2f}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                txn = db.query(SpareLedgerTransaction).filter(SpareLedgerTransaction.id == row_data.id).first()
                if txn:
                    db.delete(txn)
                    db.commit()
                    self._show_success("Deleted", "Transaction has been deleted successfully.")
                    self._reload_spare_ledger()
                else:
                    self._show_error("Error", "Could not find the transaction in database.")
            except Exception as e:
                db.rollback()
                self._show_error("Error", f"Failed to delete: {str(e)}")
            finally:
                db.close()

    def _open_edit_ledger_transaction_dialog(self, row_data: SpareLedgerRow) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Modify Ledger Transaction")
        dialog.setFixedWidth(450)
        
        # Use same styling as New Transaction
        dialog.setStyleSheet(self.invoice_submit_btn.window().styleSheet() + """
            QDialog { background-color: white; }
            QLabel { font-size: 13px; color: #2c3e50; font-weight: 500; }
            QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit {
                padding: 10px; border: 1px solid #dee2e6; border-radius: 6px;
                background-color: #f8f9fa; font-size: 13px; min-height: 20px;
            }
            QPushButton { padding: 10px 25px; border-radius: 6px; font-weight: bold; font-size: 13px; }
        """)

        layout = QVBoxLayout(dialog)
        layout.setSpacing(20)
        layout.setContentsMargins(30, 30, 30, 30)

        form = QGridLayout()
        form.setSpacing(15)

        type_combo = QComboBox()
        type_combo.addItems(["CREDIT (Deposit/In)", "DEBIT (Order/Out)"])
        type_combo.setCurrentIndex(0 if row_data.credit > 0 else 1)
        form.addWidget(QLabel("Transaction Type"), 0, 0)
        form.addWidget(type_combo, 0, 1)

        cash_type_combo = QComboBox()
        cash_type_combo.addItems(["Hard Cash (Daily Ledger)", "Bank Deposited"])
        form.addWidget(QLabel("Cash Source"), 1, 0)
        form.addWidget(cash_type_combo, 1, 1)
        
        def update_cash_source_options(index):
            cash_type_combo.clear()
            if index == 0:  # CREDIT
                cash_type_combo.addItems(["Hard Cash (Daily Ledger)", "Bank Deposited"])
                # Set index based on original row_data
                cash_type_combo.setCurrentIndex(0 if row_data.cash_type == "HARD_CASH" else 1)
            else:  # DEBIT
                cash_type_combo.addItem("Spare Part Order")
        
        # Connect type_combo change to update cash_type_combo
        type_combo.currentIndexChanged.connect(update_cash_source_options)
        # Initial update
        update_cash_source_options(type_combo.currentIndex())

        date_edit = ClearableDateEdit()
        if row_data.timestamp:
            date_edit.setDate(QDate(row_data.timestamp.year, row_data.timestamp.month, row_data.timestamp.day))
        form.addWidget(QLabel("Transaction Date"), 2, 0)
        form.addWidget(date_edit, 2, 1)

        amount_spin = QDoubleSpinBox()
        amount_spin.setRange(0, 99999999)
        amount_spin.setDecimals(2)
        amount_spin.setPrefix("Rs. ")
        amount_spin.setValue(max(row_data.credit, row_data.debit))
        form.addWidget(QLabel("Amount"), 3, 0)
        form.addWidget(amount_spin, 3, 1)

        ref_input = QLineEdit()
        ref_input.setText(row_data.reference)
        form.addWidget(QLabel("Reference"), 4, 0)
        form.addWidget(ref_input, 4, 1)

        desc_input = QLineEdit()
        desc_input.setText(row_data.description)
        form.addWidget(QLabel("Description"), 5, 0)
        form.addWidget(desc_input, 5, 1)

        layout.addLayout(form)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setText("Update Transaction")
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet("background-color: #3498db; color: white; border: none;")
        
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            db = SessionLocal()
            try:
                txn = db.query(SpareLedgerTransaction).filter(SpareLedgerTransaction.id == row_data.id).first()
                if txn:
                    txn.trans_type = "CREDIT" if type_combo.currentIndex() == 0 else "DEBIT"
                    if txn.trans_type == "CREDIT":
                        txn.cash_type = "HARD_CASH" if cash_type_combo.currentIndex() == 0 else "BANK"
                    else:  # DEBIT
                        txn.cash_type = "HARD_CASH"  # Doesn't matter for DEBIT
                    txn.amount = float(amount_spin.value())
                    txn.reference_number = ref_input.text().strip()
                    txn.description = desc_input.text().strip()
                    
                    if isinstance(date_edit, ClearableDateEdit) and date_edit.is_empty():
                        raise ValueError("Transaction Date is required.")

                    qdate = date_edit.date()
                    selected_dt = dt.datetime(qdate.year(), qdate.month(), qdate.day())
                    txn.timestamp = selected_dt
                    
                    # Update month key
                    if selected_dt.day >= 6:
                        cycle_date = selected_dt + dt.timedelta(days=30)
                        txn.month_key = cycle_date.strftime("%Y-%m")
                    else:
                        txn.month_key = selected_dt.strftime("%Y-%m")
                    
                    from app.services.sms_service import sms_service
                    sms_service.queue_spare_ledger_sms(db, txn)
                    threading.Thread(target=sms_service.process_queue, daemon=True).start()
                    
                    db.commit()
                    self._show_success("Updated", "Transaction updated successfully.")
                    self._reload_spare_ledger()
            except Exception as e:
                db.rollback()
                self._show_error("Update Error", str(e))
            finally:
                db.close()

    def _open_new_ledger_transaction_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("New Ledger Transaction")
        dialog.setFixedWidth(450)
        
        # Professional Styling for the Dialog and Calendar
        dialog.setStyleSheet("""
            QDialog {
                background-color: white;
            }
            QLabel {
                font-size: 13px;
                color: #2c3e50;
                font-weight: 500;
            }
            QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit {
                padding: 10px;
                border: 1px solid #dee2e6;
                border-radius: 6px;
                background-color: #f8f9fa;
                font-size: 13px;
                min-height: 20px;
            }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
                border: 2px solid #3498db;
                background-color: white;
            }
            QDateEdit::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 30px;
                border-left: 1px solid #dee2e6;
            }
            QCalendarWidget QWidget {
                background-color: white;
            }
            QCalendarWidget QToolButton {
                color: #2c3e50;
                font-weight: bold;
                background-color: white;
                border: none;
                margin: 5px;
            }
            QCalendarWidget QMenu {
                background-color: white;
            }
            QCalendarWidget QSpinBox {
                width: 50px;
                font-size: 14px;
                background-color: white;
                selection-background-color: #3498db;
            }
            QCalendarWidget QAbstractItemView:enabled {
                color: #2c3e50;
                selection-background-color: #3498db;
                selection-color: white;
            }
            QPushButton {
                padding: 10px 25px;
                border-radius: 6px;
                font-weight: bold;
                font-size: 13px;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setSpacing(20)
        layout.setContentsMargins(30, 30, 30, 30)

        form = QGridLayout()
        form.setSpacing(15)

        # Event filter to handle Enter key navigation and prevent dialog submission
        class EnterKeyFilter(QObject):
            def __init__(self, next_field, parent_dialog):
                super().__init__(parent_dialog)
                self.next_field = next_field
                self.parent_dialog = parent_dialog

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.KeyPress:
                    if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                        if self.next_field:
                            self.next_field.setFocus()
                        else:
                            self.parent_dialog.accept()
                        return True
                return super().eventFilter(obj, event)

        type_combo = QComboBox()
        type_combo.addItems(["CREDIT (Deposit/In)", "DEBIT (Order/Out)"])
        form.addWidget(QLabel("Transaction Type"), 0, 0)
        form.addWidget(type_combo, 0, 1)

        cash_type_combo = QComboBox()
        cash_type_combo.addItems(["Hard Cash (Daily Ledger)", "Bank Deposited"])
        form.addWidget(QLabel("Cash Source"), 1, 0)
        form.addWidget(cash_type_combo, 1, 1)
        
        def update_cash_source_options(index):
            cash_type_combo.clear()
            if index == 0:  # CREDIT
                cash_type_combo.addItems(["Hard Cash (Daily Ledger)", "Bank Deposited"])
            else:  # DEBIT
                cash_type_combo.addItem("Spare Part Order")
        
        # Connect type_combo change to update cash_type_combo
        type_combo.currentIndexChanged.connect(update_cash_source_options)
        # Initial update
        update_cash_source_options(type_combo.currentIndex())

        date_edit = ClearableDateEdit()
        date_edit.setDate(QDate.currentDate())
        form.addWidget(QLabel("Transaction Date"), 2, 0)
        form.addWidget(date_edit, 2, 1)

        amount_spin = BlankZeroDoubleSpinBox()      # reads just "Rs. " until a number is typed
        amount_spin.setRange(0, 99999999)
        amount_spin.setDecimals(2)
        amount_spin.setPrefix("Rs. ")
        form.addWidget(QLabel("Amount"), 3, 0)
        form.addWidget(amount_spin, 3, 1)

        ref_input = QLineEdit()
        ref_input.setPlaceholderText("Enter reference number...")
        form.addWidget(QLabel("Reference"), 4, 0)
        form.addWidget(ref_input, 4, 1)

        desc_input = QLineEdit()
        desc_input.setPlaceholderText("Enter transaction description...")
        form.addWidget(QLabel("Description"), 5, 0)
        form.addWidget(desc_input, 5, 1)

        # Install event filters for sequential navigation
        type_combo.installEventFilter(EnterKeyFilter(cash_type_combo, dialog))
        cash_type_combo.installEventFilter(EnterKeyFilter(date_edit, dialog))
        date_edit.installEventFilter(EnterKeyFilter(amount_spin, dialog))
        amount_spin.installEventFilter(EnterKeyFilter(ref_input, dialog))
        ref_input.installEventFilter(EnterKeyFilter(desc_input, dialog))
        desc_input.installEventFilter(EnterKeyFilter(None, dialog))

        layout.addLayout(form)

        # Custom Button Box Styling
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        # Disable auto-default to prevent Enter key from triggering Save prematurely
        ok_btn = btn_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn:
            ok_btn.setText("Save Transaction")
            ok_btn.setAutoDefault(False)
            ok_btn.setDefault(False)
            ok_btn.setStyleSheet("""
                QPushButton { background-color: #3498db; color: white; border: none; }
                QPushButton:hover { background-color: #2980b9; }
            """)
        
        cancel_btn = btn_box.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn:
            cancel_btn.setAutoDefault(False)
            cancel_btn.setStyleSheet("""
                QPushButton { background-color: #f8f9fa; color: #6c757d; border: 1px solid #dee2e6; }
                QPushButton:hover { background-color: #e2e6ea; }
            """)
        
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        # Initial Focus
        type_combo.setFocus()

        if dialog.exec() == QDialog.DialogCode.Accepted:
            db = SessionLocal()
            try:
                txn_type = "CREDIT" if type_combo.currentIndex() == 0 else "DEBIT"
                if txn_type == "CREDIT":
                    cash_type = "HARD_CASH" if cash_type_combo.currentIndex() == 0 else "BANK"
                else:  # DEBIT
                    cash_type = "HARD_CASH"  # Doesn't matter for DEBIT
                amount = float(amount_spin.value())
                if amount <= 0:
                    raise ValueError("Amount must be greater than zero.")
                
                # Get selected date
                if isinstance(date_edit, ClearableDateEdit) and date_edit.is_empty():
                    raise ValueError("Transaction Date is required.")

                qdate = date_edit.date()
                selected_dt = dt.datetime(qdate.year(), qdate.month(), qdate.day())
                
                # Simple logic for month key (cycle 6th to 5th)
                if selected_dt.day >= 6:
                    # Current cycle belongs to next month's closing
                    cycle_date = selected_dt + dt.timedelta(days=30)
                    month_key = cycle_date.strftime("%Y-%m")
                else:
                    month_key = selected_dt.strftime("%Y-%m")

                new_txn = SpareLedgerTransaction(
                    trans_type=txn_type,
                    amount=amount,
                    cash_type=cash_type,
                    reference_number=ref_input.text().strip(),
                    description=desc_input.text().strip(),
                    month_key=month_key,
                    timestamp=selected_dt,
                )
                db.add(new_txn)
                db.flush()  # Flush to get the ID
                
                from app.services.sms_service import sms_service
                sms_service.queue_spare_ledger_sms(db, new_txn)
                threading.Thread(target=sms_service.process_queue, daemon=True).start()
                
                db.commit()
                self._show_success("Transaction Added", f"Successfully recorded {txn_type} of {amount:,.2f}")
                self._reload_spare_ledger()
            except Exception as e:
                db.rollback()
                self._show_error("Transaction Error", str(e))
            finally:
                db.close()

    def _open_spare_ledger_report_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Spare Ledger Monthly Report")
        dialog.setMinimumSize(900, 600)
        
        # Professional Styling for the Report Dialog
        dialog.setStyleSheet("""
            QDialog {
                background-color: #f8f9fa;
            }
            QLabel#reportTitle {
                font-size: 22px;
                font-weight: bold;
                color: #2c3e50;
                padding: 10px 0px;
            }
            QTableView {
                background-color: white;
                border: 1px solid #dee2e6;
                border-radius: 8px;
                gridline-color: #f1f1f1;
                font-size: 13px;
                outline: 0;
            }
            QHeaderView::section {
                background-color: #34495e;
                color: white;
                padding: 12px;
                font-weight: bold;
                border: none;
                border-right: 1px solid #2c3e50;
            }
            QTableView::item {
                padding: 10px;
                border-bottom: 1px solid #f1f1f1;
            }
            QTableView::item:selected {
                background-color: #e3f2fd;
                color: #2c3e50;
            }
            QPushButton {
                padding: 10px 25px;
                border-radius: 6px;
                font-weight: bold;
                font-size: 13px;
                background-color: #f8f9fa;
                color: #6c757d;
                border: 1px solid #dee2e6;
            }
            QPushButton:hover {
                background-color: #e2e6ea;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        title = QLabel("Monthly Summary Report")
        title.setObjectName("reportTitle")
        layout.addWidget(title)

        subtitle = QLabel("Double-click any row to view complete transaction details for that month.")
        subtitle.setStyleSheet("color: #7f8c8d; font-size: 12px; margin-top: -15px; margin-bottom: 10px;")
        layout.addWidget(subtitle)

        table_view = QTableView()
        model = SpareLedgerReportTableModel()
        table_view.setModel(model)
        table_view.setAlternatingRowColors(True)
        table_view.horizontalHeader().setStretchLastSection(True)
        table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table_view.verticalHeader().setVisible(False)
        table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        table_view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        table_view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table_view.setShowGrid(False)
        table_view.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(table_view)

        def on_row_double_clicked(index: QModelIndex):
            if not index.isValid():
                return
            row_data = model._rows[index.row()]
            month_key = row_data.month_key
            
            dialog.accept() # Close dialog
            
            # Switch to Spare Ledger page
            self._select_page("spare_ledger")
            
            # Set the month filter
            if hasattr(self, "ledger_month_combo"):
                idx = self.ledger_month_combo.findText(month_key)
                if idx >= 0:
                    self.ledger_month_combo.setCurrentIndex(idx)
                else:
                    # If month not in list (shouldn't happen), reload anyway
                    self._reload_spare_ledger()

        table_view.doubleClicked.connect(on_row_double_clicked)

        # Generate Report Data
        db = SessionLocal()
        try:
            # Get all transactions chronologically
            txns = (
                db.query(SpareLedgerTransaction)
                .filter(
                    (SpareLedgerTransaction.description.is_(None))
                    | (~SpareLedgerTransaction.description.like("Advance Booking -%"))
                )
                .order_by(SpareLedgerTransaction.timestamp.asc())
                .all()
            )
            
            # Group by month_key
            month_stats: Dict[str, Dict[str, float]] = {}
            for tx in txns:
                mk = tx.month_key or "N/A"
                if mk not in month_stats:
                    month_stats[mk] = {
                        "bank_credit": 0.0, 
                        "hard_cash_credit": 0.0,
                        "bank_debit": 0.0,
                        "hard_cash_debit": 0.0
                    }
                
                amt = float(tx.amount or 0)
                is_bank = (tx.cash_type == "BANK")
                
                if tx.trans_type == "CREDIT":
                    if is_bank:
                        month_stats[mk]["bank_credit"] += amt
                    else:
                        month_stats[mk]["hard_cash_credit"] += amt
                else:
                    if is_bank:
                        month_stats[mk]["bank_debit"] += amt
                    else:
                        month_stats[mk]["hard_cash_debit"] += amt
            
            # Calculate BF and Balances
            report_data: List[SpareLedgerReportRow] = []
            running_bf = 0.0
            
            # Sort months chronologically
            sorted_months = sorted(month_stats.keys())
            
            for mk in sorted_months:
                stats = month_stats[mk]
                
                m_bank_c = stats["bank_credit"]
                m_hard_c = stats["hard_cash_credit"]
                m_bank_d = stats["bank_debit"]
                m_hard_d = stats["hard_cash_debit"]
                
                total_in = m_bank_c + m_hard_c
                total_out = m_bank_d + m_hard_d
                
                month_balance = running_bf + (total_in - total_out)
                
                report_data.append(
                    SpareLedgerReportRow(
                        month_key=mk,
                        bf=running_bf,
                        bank_credit=m_bank_c,
                        hard_cash_credit=m_hard_c,
                        bank_debit=m_bank_d,
                        hard_cash_debit=m_hard_d,
                        balance=month_balance
                    )
                )
                # Next month's BF is this month's closing balance
                running_bf = month_balance
            
            # Display months in ascending order (oldest first)
            model.update_rows(report_data)

        except Exception as e:
            self._show_error("Report Error", str(e))
        finally:
            db.close()

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        dialog.exec()

    def _on_nav_clicked(self, checked: bool) -> None:
        button = self.sender()
        if not isinstance(button, NavigationButton):
            return
        self._select_page(button.page_key)

    def _on_group_header_clicked(self, checked: bool = False) -> None:
        """Handles group header clicks to implement accordion behavior."""
        header = self.sender()
        
        # If called manually (not via signal), header might be None or incorrect
        if not isinstance(header, GroupHeaderButton):
            # Check if we can find which header should be active from the current state
            # but usually manual calls pass the header or we can find it.
            # Let's adjust the logic to be more flexible.
            return
        
        self._expand_group(header)

    def _expand_group(self, clicked_header: GroupHeaderButton) -> None:
        """Expands a group and collapses others (Accordion logic)."""
        is_expanding = clicked_header.isChecked()
        target_group = clicked_header.group_name

        # Handle the clicked group
        clicked_header.setText(f"{'▼' if is_expanding else '▶'} {target_group}")
        for btn in self._group_buttons.get(target_group, []):
            btn.setVisible(is_expanding)

        # Collapse other groups if this one is expanding
        if is_expanding:
            for group_name, header in self._group_headers.items():
                if group_name != target_group and header.isChecked():
                    header.setChecked(False)
                    header.setText(f"▶ {group_name}")
                    for btn in self._group_buttons.get(group_name, []):
                        btn.setVisible(False)

    def _select_page(self, key: str) -> None:
        # Defense in depth: this is the single choke point every page switch
        # goes through (nav clicks and any other internal call), so a Staff
        # account without a module's permission can't reach it even if
        # something other than its (already-hidden) nav button tried to
        # select it.
        if auth_session.is_logged_in() and key in STAFF_MODULE_CODES and not auth_session.has_permission(key):
            return
        widget = self._pages.get(key)
        if widget is None:
            return
        index = self.stack.indexOf(widget)
        if index != -1:
            self.stack.setCurrentIndex(index)
            # _CurrentPageStackedWidget's sizeHint/minimumSizeHint now
            # depend on whichever page is current - tell Qt's layout
            # system to re-query them immediately so switching to a page
            # with a taller minimum (re-)enforces that floor right away,
            # instead of only taking effect on some later, unrelated
            # relayout.
            self.stack.updateGeometry()
        for page_key, btn in self._nav_buttons.items():
            btn.setChecked(page_key == key)

        # Top ribbon only: keep a persistent underline beneath whichever
        # top-level menu contains the page that's actually showing. The
        # menu bar's own :selected/:hover QSS state is purely mouse-
        # position-driven and clears the instant the cursor moves on, so
        # it can't double as a "this is where you are" indicator -
        # _update_ribbon_active_indicator fixes that independently of it.
        if hasattr(self, "ribbon_active_label"):
            self._update_ribbon_active_indicator(key)

        # Trigger refresh if page has a refresh method
        if key == "dashboard":
            self._refresh_dashboard()
        elif key == "reports":
            if hasattr(self, "sales_table_model"):
                self._reload_sales()
        elif key == "inventory":
            self._reload_inventory()
        elif key == "customers":
            self._reload_customers()
        elif key == "dealers":
            self._reload_dealers()
        elif key == "advance_booking":
            self._load_ab_models()
            self._reload_advance_bookings()
        elif key == "quotation":
            self._reload_quotations()
        elif key == "credit_ledger":
            if hasattr(self, "credit_ledger_page") and self.credit_ledger_page:
                try:
                    self.credit_ledger_page.refresh()
                except Exception:
                    pass
        elif key == "prices":
            self._reload_prices()
        elif key == "spare_ledger":
            self._reload_spare_ledger()
        elif key == "invoice":
            self._update_fbr_submitted_counter()
            self._update_today_submitted_counter()
            self._update_month_submitted_counter()
            self._update_pending_counter()
            self._generate_invoice_number()

    def _sales_date_range(self):
        """(start_dt, end_dt) for the current Time Period selection."""
        period = self.sales_period_combo.currentText() if hasattr(self, "sales_period_combo") else "All Time"
        now = dt.datetime.now()
        if period == "Today":
            start_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        elif period == "This Week":
            start_dt = (now - dt.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif period in ("This Month", "Current Month"):
            start_dt = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif period == "This Year":
            start_dt = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif period == "Custom Range" and hasattr(self, "sales_from_date"):
            from_q = self.sales_from_date.date()
            to_q = self.sales_to_date.date()
            start_dt = dt.datetime(from_q.year(), from_q.month(), from_q.day())
            end_dt = dt.datetime(to_q.year(), to_q.month(), to_q.day(), 23, 59, 59)
        else:
            start_dt = None
            end_dt = None
        return start_dt, end_dt

    def _sales_filtered_query(self, db: Session):
        """Builds the Invoice query for the Sales & FBR Report page's
        current filter selections - shared by the on-screen listing, the
        summary-card aggregates, and every export/print path, so they can
        never disagree with each other."""
        search = self.sales_search_input.text().strip() if hasattr(self, "sales_search_input") else ""
        status = self.sales_status_combo.currentText() if hasattr(self, "sales_status_combo") else "All Statuses"
        start_dt, end_dt = self._sales_date_range()

        from sqlalchemy import and_, exists, or_

        query = db.query(Invoice).join(Customer, isouter=True)
        if search:
            value = f"%{search}%"
            compact = f"%{''.join(search.split())}%"
            bike_match = exists().where(
                and_(
                    InvoiceItem.invoice_id == Invoice.id,
                    Motorcycle.id == InvoiceItem.motorcycle_id,
                    or_(
                        Motorcycle.chassis_number.ilike(value),
                        Motorcycle.engine_number.ilike(value),
                        Motorcycle.chassis_number.ilike(compact),
                        Motorcycle.engine_number.ilike(compact),
                    ),
                )
            )
            query = query.filter(
                or_(
                    Invoice.invoice_number.ilike(value),
                    Invoice.fbr_invoice_number.ilike(value),
                    Customer.name.ilike(value),
                    Customer.cnic.ilike(value),
                    bike_match,
                )
            )
        if status == "Synced":
            query = query.filter(Invoice.is_fiscalized.is_(True))
        elif status == "Pending":
            query = query.filter(Invoice.is_fiscalized.is_(False), Invoice.sync_status != "FAILED")
        elif status == "Failed":
            query = query.filter(Invoice.sync_status == "FAILED")
        if start_dt:
            query = query.filter(Invoice.datetime >= start_dt)
        if end_dt:
            query = query.filter(Invoice.datetime <= end_dt)
        return query

    def _sales_rows_from_invoices(self, invoices) -> List[SalesRow]:
        data: List[SalesRow] = []
        for inv in invoices:
            if inv.is_fiscalized:
                row_status = "Synced"
            elif inv.sync_status == "FAILED":
                row_status = "Failed"
            else:
                row_status = "Pending"
            buyer = inv.customer.name if getattr(inv, "customer", None) else "N/A"
            chassis_list: List[str] = []
            engine_list: List[str] = []
            for item in getattr(inv, "items", []) or []:
                mc = getattr(item, "motorcycle", None)
                if mc:
                    if mc.chassis_number:
                        chassis_list.append(mc.chassis_number)
                    if mc.engine_number:
                        engine_list.append(mc.engine_number)
            data.append(
                SalesRow(
                    date_value=inv.datetime,
                    invoice_number=inv.invoice_number or "",
                    fbr_invoice_number=inv.fbr_invoice_number or "",
                    buyer=buyer,
                    chassis=", ".join(chassis_list),
                    engine=", ".join(engine_list),
                    total=float(inv.total_amount or 0),
                    status=row_status,
                )
            )
        return data

    def _reload_sales(self) -> None:
        """Handles reloading for the Sales & FBR Submission Report page."""
        if hasattr(self, "report_page"):
            self.report_page.refresh_data()
            return
        if not hasattr(self, "sales_table_model"):
            return

        from sqlalchemy import func

        page_size = int(self.sales_page_size_combo.currentText()) if hasattr(self, "sales_page_size_combo") else 500
        page = getattr(self, "_sales_current_page", 0)

        db = SessionLocal()
        try:
            base_query = self._sales_filtered_query(db)
            total_count = base_query.count()
            amount_sum = base_query.with_entities(func.coalesce(func.sum(Invoice.total_amount), 0.0)).scalar() or 0.0
            synced_count = base_query.filter(Invoice.is_fiscalized.is_(True)).count()
            failed_count = base_query.filter(Invoice.sync_status == "FAILED").count()
            pending_count = max(0, total_count - synced_count - failed_count)

            page_query = (
                base_query.options(
                    joinedload(Invoice.customer),
                    joinedload(Invoice.items).joinedload(InvoiceItem.motorcycle),
                )
                .order_by(Invoice.datetime.desc())
                .offset(page * page_size)
                .limit(page_size)
            )
            data = self._sales_rows_from_invoices(page_query.all())
        finally:
            db.close()

        self._sales_total_records = total_count
        self.sales_table_model.update_rows(data)

        if hasattr(self, "report_total_count_label"):
            self.report_total_count_label.setText(f"Total Records: {total_count}")

        if hasattr(self, "report_company_label"):
            company = settings_service.get_company() or {}
            company_name = company.get("name") or ""
            self.report_company_label.setText(f"Company: {company_name}" if company_name else "")

        if hasattr(self, "sales_page_label"):
            max_page = max(0, (total_count - 1) // page_size) if total_count else 0
            page = min(page, max_page)
            self._sales_current_page = page
            self.sales_page_label.setText(f"Page {page + 1} of {max_page + 1}")
            self.sales_prev_btn.setEnabled(page > 0)
            self.sales_next_btn.setEnabled(page < max_page)

        if hasattr(self, "_report_stat_cards"):
            avg_amount = (amount_sum / total_count) if total_count else 0.0
            self._report_stat_cards["total_invoices"].setText(f"{total_count:,}")
            self._report_stat_cards["total_amount"].setText(f"{amount_sum:,.0f}")
            self._report_stat_cards["avg_amount"].setText(f"{avg_amount:,.0f}")
            self._report_stat_cards["synced"].setText(f"{synced_count:,}")
            self._report_stat_cards["pending"].setText(f"{pending_count:,}")
            self._report_stat_cards["failed"].setText(f"{failed_count:,}")

    def _on_sales_filters_changed(self) -> None:
        self._sales_current_page = 0
        self._reload_sales()

    def _on_sales_period_changed(self) -> None:
        is_custom = self.sales_period_combo.currentText() == "Custom Range"
        if hasattr(self, "sales_custom_range_widget"):
            self.sales_custom_range_widget.setVisible(is_custom)
        self._on_sales_filters_changed()

    def _on_sales_clear_filters(self) -> None:
        if hasattr(self, "_sales_search_timer"):
            self._sales_search_timer.stop()
        if hasattr(self, "sales_search_input"):
            self.sales_search_input.blockSignals(True)
            self.sales_search_input.clear()
            self.sales_search_input.blockSignals(False)
        if hasattr(self, "sales_status_combo"):
            self.sales_status_combo.blockSignals(True)
            self.sales_status_combo.setCurrentIndex(0)
            self.sales_status_combo.blockSignals(False)
        if hasattr(self, "sales_period_combo"):
            self.sales_period_combo.blockSignals(True)
            self.sales_period_combo.setCurrentIndex(0)
            self.sales_period_combo.blockSignals(False)
        if hasattr(self, "sales_custom_range_widget"):
            self.sales_custom_range_widget.setVisible(False)
        self._sales_current_page = 0
        self._reload_sales()

    def _on_sales_page_size_changed(self) -> None:
        self._sales_current_page = 0
        self._reload_sales()

    def _on_sales_page_prev(self) -> None:
        if getattr(self, "_sales_current_page", 0) > 0:
            self._sales_current_page -= 1
            self._reload_sales()

    def _on_sales_page_next(self) -> None:
        page_size = int(self.sales_page_size_combo.currentText())
        total = getattr(self, "_sales_total_records", 0)
        max_page = max(0, (total - 1) // page_size) if total else 0
        if getattr(self, "_sales_current_page", 0) < max_page:
            self._sales_current_page += 1
            self._reload_sales()

    def _on_sales_columns_menu(self) -> None:
        from PyQt6.QtWidgets import QMenu
        from PyQt6.QtGui import QCursor
        menu = QMenu(self)
        for col, title in enumerate(self.sales_table_model.headers):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(not self.sales_table_view.isColumnHidden(col))
            action.toggled.connect(lambda checked, c=col: self.sales_table_view.setColumnHidden(c, not checked))
        menu.exec(QCursor.pos())

    def _sales_export_rows(self) -> List[SalesRow]:
        """The FULL filtered result set (no pagination) - used by export
        and print, which must cover everything matching the current
        filters, not just the page currently on screen."""
        db = SessionLocal()
        try:
            query = (
                self._sales_filtered_query(db)
                .options(
                    joinedload(Invoice.customer),
                    joinedload(Invoice.items).joinedload(InvoiceItem.motorcycle),
                )
                .order_by(Invoice.datetime.desc())
            )
            return self._sales_rows_from_invoices(query.all())
        finally:
            db.close()

    def _on_sales_export(self, fmt: str) -> None:
        rows = self._sales_export_rows()
        if not rows:
            self._show_error("Export", "No records match the current filters.")
            return

        from PyQt6.QtWidgets import QFileDialog
        filter_map = {"csv": "CSV Files (*.csv)", "xlsx": "Excel Files (*.xlsx)", "pdf": "PDF Files (*.pdf)"}
        path, _ = QFileDialog.getSaveFileName(self, "Export Report", f"sales_report.{fmt}", filter_map.get(fmt, "All Files (*)"))
        if not path:
            return

        try:
            if fmt == "csv":
                self._export_sales_csv(rows, path)
            elif fmt == "xlsx":
                self._export_sales_xlsx(rows, path)
            else:
                self._export_sales_pdf(rows, path)
            self._show_success("Export Complete", f"Report exported to:\n{path}")
        except Exception as e:
            self._show_error("Export Failed", str(e))

    def _export_sales_csv(self, rows: List[SalesRow], path: str) -> None:
        import csv
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Invoice #", "FBR Invoice #", "Buyer", "Chassis", "Engine", "Total", "FBR Status"])
            for r in rows:
                writer.writerow([
                    r.date_value.strftime("%Y-%m-%d %H:%M") if r.date_value else "",
                    r.invoice_number, r.fbr_invoice_number, r.buyer, r.chassis, r.engine, f"{r.total:.2f}", r.status,
                ])

    def _export_sales_xlsx(self, rows: List[SalesRow], path: str) -> None:
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Sales Report"
        ws.append(["Date", "Invoice #", "FBR Invoice #", "Buyer", "Chassis", "Engine", "Total", "FBR Status"])
        for r in rows:
            ws.append([
                r.date_value.strftime("%Y-%m-%d %H:%M") if r.date_value else "",
                r.invoice_number, r.fbr_invoice_number, r.buyer, r.chassis, r.engine, r.total, r.status,
            ])
        wb.save(path)

    def _export_sales_pdf(self, rows: List[SalesRow], path: str) -> None:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet

        doc = SimpleDocTemplate(path, pagesize=landscape(A4))
        styles = getSampleStyleSheet()
        company_name = (settings_service.get_company() or {}).get("name") or ""
        elements = [
            Paragraph(f"Sales &amp; FBR Submission Report", styles["Title"]),
            Paragraph(f"Company: {company_name}", styles["Normal"]),
            Spacer(1, 12),
        ]

        data = [["Date", "Invoice #", "FBR Invoice #", "Buyer", "Chassis", "Engine", "Total", "FBR Status"]]
        for r in rows:
            data.append([
                r.date_value.strftime("%Y-%m-%d %H:%M") if r.date_value else "",
                r.invoice_number, r.fbr_invoice_number, r.buyer, r.chassis, r.engine, f"{r.total:,.2f}", r.status,
            ])
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3498db")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
        ]))
        elements.append(table)
        doc.build(elements)

    def _on_sales_print(self) -> None:
        rows = self._sales_export_rows()
        if not rows:
            self._show_error("Print", "No records match the current filters.")
            return

        company_name = (settings_service.get_company() or {}).get("name") or ""
        rows_html = "".join(
            f"<tr><td>{r.date_value.strftime('%Y-%m-%d %H:%M') if r.date_value else ''}</td>"
            f"<td>{r.invoice_number}</td><td>{r.fbr_invoice_number}</td><td>{r.buyer}</td><td>{r.chassis}</td>"
            f"<td>{r.engine}</td><td style='text-align:right;'>{r.total:,.2f}</td><td>{r.status}</td></tr>"
            for r in rows
        )
        html = (
            "<html><head><style>"
            "body { font-family: Arial, sans-serif; font-size: 11px; }"
            "h2 { margin-bottom: 2px; }"
            "table { width: 100%; border-collapse: collapse; margin-top: 10px; }"
            "th, td { border: 1px solid #ccc; padding: 5px 8px; text-align: left; }"
            "th { background: #3498db; color: white; }"
            "</style></head><body>"
            "<h2>Sales &amp; FBR Submission Report</h2>"
            f"<div>Company: {company_name}</div>"
            "<table><thead><tr><th>Date</th><th>Invoice #</th><th>FBR Invoice #</th><th>Buyer</th><th>Chassis</th>"
            "<th>Engine</th><th>Total</th><th>FBR Status</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></body></html>"
        )

        from PyQt6.QtGui import QTextDocument
        from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
        document = QTextDocument()
        document.setHtml(html)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog = QPrintDialog(printer, self)
        if dialog.exec() == QPrintDialog.DialogCode.Accepted:
            document.print(printer)


    def _reload_invoice_list(self) -> None:
        search = self.invoice_search_input.text().strip() if hasattr(self, "invoice_search_input") else ""

        db = SessionLocal()
        data: List[InvoiceRow] = []
        try:
            query = db.query(Invoice).join(Customer, isouter=True).order_by(Invoice.datetime.desc())
            if search:
                value = f"%{search}%"
                query = query.filter(
                    Invoice.invoice_number.ilike(value)
                    | Customer.name.ilike(value)
                    | Customer.cnic.ilike(value)
                )

            rows = query.limit(500).all()

            for inv in rows:
                if inv.is_fiscalized:
                    status_text = "Synced"
                elif inv.sync_status == "FAILED":
                    status_text = "Failed"
                else:
                    status_text = "Pending"

                buyer = inv.customer.name if getattr(inv, "customer", None) else "N/A"

                data.append(
                    InvoiceRow(
                        date_value=inv.datetime,
                        invoice_number=inv.invoice_number or "",
                        buyer=buyer,
                        total=float(inv.total_amount or 0),
                        payment_mode=inv.payment_mode or "",
                        status=status_text,
                    )
                )
        finally:
            db.close()

        self.invoice_table_model.update_rows(data)

    def _inventory_status_code(self) -> str:
        """Maps the friendly status filter to the DB value."""
        label = self.inventory_status_combo.currentText() if hasattr(self, "inventory_status_combo") else "All Statuses"
        if label == "In Stock":
            return "IN_STOCK"
        if label == "Sold":
            return "SOLD"
        return "All"

    def _clear_inventory_filters(self) -> None:
        for attr, reset in (
            ("inventory_search_input", lambda w: w.clear()),
            ("inventory_status_combo", lambda w: w.setCurrentIndex(0)),
            ("inventory_model_filter", lambda w: w.setCurrentIndex(0)),
            ("inventory_color_filter", lambda w: w.setCurrentIndex(0)),
        ):
            if hasattr(self, attr):
                widget = getattr(self, attr)
                widget.blockSignals(True)
                reset(widget)
                widget.blockSignals(False)
        self._reload_inventory()

    def _apply_inventory_chip_filter(self, kind: str, value: str) -> None:
        """Summary chips drive the same filters as the dropdowns."""
        if kind == "status" and hasattr(self, "inventory_status_combo"):
            target = "In Stock" if value == "IN_STOCK" else ("Sold" if value == "SOLD" else "All Statuses")
            self.inventory_status_combo.blockSignals(True)
            self.inventory_status_combo.setCurrentText(target)
            self.inventory_status_combo.blockSignals(False)
        elif kind == "model" and hasattr(self, "inventory_model_filter"):
            self.inventory_model_filter.blockSignals(True)
            idx = self.inventory_model_filter.findText(value)
            if idx < 0:
                self.inventory_model_filter.addItem(value)
                idx = self.inventory_model_filter.findText(value)
            self.inventory_model_filter.setCurrentIndex(max(0, idx))
            self.inventory_model_filter.blockSignals(False)
        elif kind == "clear_status" and hasattr(self, "inventory_status_combo"):
            self.inventory_status_combo.blockSignals(True)
            self.inventory_status_combo.setCurrentIndex(0)
            self.inventory_status_combo.blockSignals(False)
        self._reload_inventory()

    def _show_inventory_context_menu(self, pos: QPoint) -> None:
        index = self.inventory_table_view.indexAt(pos)
        if not index.isValid():
            return
        self.inventory_table_view.selectRow(index.row())
        row_data = self.inventory_table_model._rows[index.row()]

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                padding: 4px;
                color: #122033;
                font-size: 13px;
            }
            QMenu::item { padding: 7px 20px 7px 14px; border-radius: 5px; }
            QMenu::item:selected { background-color: #f3ead6; color: #122033; }
            QMenu::separator { height: 1px; background: #e6eaf0; margin: 4px 8px; }
        """)
        edit_act = menu.addAction("Edit Record")
        copy_chassis = menu.addAction("Copy Chassis")
        copy_engine = menu.addAction("Copy Engine")
        copy_summary = menu.addAction("Copy Frame Summary")
        menu.addSeparator()
        delete_act = menu.addAction("Delete Record")

        chosen = menu.exec(self.inventory_table_view.viewport().mapToGlobal(pos))
        clipboard = QApplication.clipboard()
        if chosen == edit_act:
            self._on_edit_inventory_clicked()
        elif chosen == copy_chassis and clipboard is not None:
            clipboard.setText(row_data.chassis)
            if hasattr(self, "inventory_footer_status"):
                self.inventory_footer_status.setText(f"Copied chassis {row_data.chassis}")
        elif chosen == copy_engine and clipboard is not None:
            clipboard.setText(row_data.engine)
            if hasattr(self, "inventory_footer_status"):
                self.inventory_footer_status.setText(f"Copied engine {row_data.engine}")
        elif chosen == copy_summary and clipboard is not None:
            status_label = "In Stock" if row_data.status == "IN_STOCK" else (
                "Sold" if row_data.status == "SOLD" else (row_data.status or "—")
            )
            summary = (
                f"Chassis: {row_data.chassis} | Engine: {row_data.engine} | "
                f"Model: {row_data.model or '—'} | Color: {row_data.color or '—'} | "
                f"Status: {status_label}"
            )
            clipboard.setText(summary)
            if hasattr(self, "inventory_footer_status"):
                self.inventory_footer_status.setText(f"Copied frame summary for {row_data.chassis}")
        elif chosen == delete_act:
            self._on_delete_inventory_clicked()

    def _on_export_inventory_clicked(self) -> None:
        """Exports the rows currently shown in the inventory table."""
        from openpyxl import Workbook

        rows = self.inventory_table_model._rows
        if not rows:
            QMessageBox.warning(self, "Nothing to Export", "There are no inventory rows to export.")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Inventory", "inventory.xlsx", "Excel Files (*.xlsx)"
        )
        if not file_path:
            return
        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Inventory"
            ws.append(["Chassis", "Engine", "Model", "Color", "Status"])
            for row in rows:
                status_label = "In Stock" if row.status == "IN_STOCK" else (
                    "Sold" if row.status == "SOLD" else (row.status or "")
                )
                ws.append([row.chassis, row.engine, row.model, row.color, status_label])
            wb.save(file_path)
            QMessageBox.information(self, "Exported", f"Exported {len(rows)} frame(s) to:\n{file_path}")
        except Exception as e:
            logger.error(f"Inventory export failed: {e}", exc_info=True)
            QMessageBox.critical(self, "Export Failed", f"Could not export inventory:\n{e}")

    def _reload_inventory(self) -> None:
        search = self.inventory_search_input.text().strip() if hasattr(self, "inventory_search_input") else ""
        status = self._inventory_status_code()
        model_filter = (
            self.inventory_model_filter.currentText().strip()
            if hasattr(self, "inventory_model_filter")
            else "All Models"
        )
        color_filter = (
            self.inventory_color_filter.currentText().strip().upper()
            if hasattr(self, "inventory_color_filter")
            else "ALL COLORS"
        )

        def _apply_search(query):
            if search:
                value = f"%{search}%"
                query = query.filter(
                    Motorcycle.chassis_number.ilike(value)
                    | Motorcycle.engine_number.ilike(value)
                    | Motorcycle.color.ilike(value)
                    | ProductModel.model_name.ilike(value)
                )
            return query

        def _apply_status(query):
            if status != "All":
                query = query.filter(Motorcycle.status == status)
            return query

        def _apply_model(query):
            if model_filter and model_filter != "All Models":
                query = query.filter(ProductModel.model_name == model_filter)
            return query

        def _apply_color(query):
            if color_filter and color_filter != "ALL COLORS":
                query = query.filter(Motorcycle.color.ilike(color_filter))
            return query

        def _apply_all(query):
            return _apply_color(_apply_model(_apply_status(_apply_search(query))))

        db = SessionLocal()
        data: List[InventoryRow] = []
        summary_counts: List[tuple] = []
        status_counts: dict = {}
        model_options: List[str] = []
        color_options: set[str] = set()
        filtered_total = 0
        try:
            from sqlalchemy import func

            base = db.query(Motorcycle).outerjoin(ProductModel)
            filtered_total = _apply_all(base).count()
            rows = _apply_all(base).order_by(
                ProductModel.model_name, Motorcycle.chassis_number
            ).limit(500).all()

            for bike in rows:
                model_name = bike.product_model.model_name if getattr(bike, "product_model", None) else ""
                color = (bike.color or "").strip().upper()
                if color:
                    color_options.add(color)
                data.append(
                    InventoryRow(
                        chassis=bike.chassis_number or "",
                        engine=bike.engine_number or "",
                        model=model_name,
                        color=bike.color or "",
                        status=bike.status or "",
                    )
                )

            summary_query = _apply_all(
                db.query(ProductModel.model_name, func.count(Motorcycle.id))
                .join(Motorcycle, Motorcycle.product_model_id == ProductModel.id)
            ).group_by(ProductModel.model_name).order_by(func.count(Motorcycle.id).desc())
            summary_counts = summary_query.all()

            # Status headline chips stay search/model/color scoped, not status-scoped
            status_query = _apply_color(_apply_model(_apply_search(
                db.query(Motorcycle.status, func.count(Motorcycle.id)).outerjoin(ProductModel)
            ))).group_by(Motorcycle.status)
            status_counts = dict(status_query.all())

            model_options = [
                name for (name,) in db.query(ProductModel.model_name).order_by(ProductModel.model_name).all()
                if name
            ]
            for (color,) in db.query(Motorcycle.color).distinct().all():
                value = re.sub(r"\s+", " ", str(color or "")).strip().upper()
                if value:
                    color_options.add(value)
        except Exception as e:
            logger.error(f"Error reloading inventory: {e}")
        finally:
            db.close()

        if hasattr(self, "inventory_model_filter"):
            current = self.inventory_model_filter.currentText()
            items = ["All Models"] + model_options
            existing = [self.inventory_model_filter.itemText(i) for i in range(self.inventory_model_filter.count())]
            if items != existing:
                self.inventory_model_filter.blockSignals(True)
                self.inventory_model_filter.clear()
                self.inventory_model_filter.addItems(items)
                idx = self.inventory_model_filter.findText(current)
                self.inventory_model_filter.setCurrentIndex(idx if idx >= 0 else 0)
                self.inventory_model_filter.blockSignals(False)

        if hasattr(self, "inventory_color_filter"):
            current = self.inventory_color_filter.currentText()
            items = ["All Colors"] + sorted(color_options)
            existing = [self.inventory_color_filter.itemText(i) for i in range(self.inventory_color_filter.count())]
            if items != existing:
                self.inventory_color_filter.blockSignals(True)
                self.inventory_color_filter.clear()
                self.inventory_color_filter.addItems(items)
                idx = self.inventory_color_filter.findText(current)
                self.inventory_color_filter.setCurrentIndex(idx if idx >= 0 else 0)
                self.inventory_color_filter.blockSignals(False)

        self.inventory_table_model.update_rows(data)
        in_stock = status_counts.get("IN_STOCK", 0)
        sold = status_counts.get("SOLD", 0)
        total = in_stock + sold
        if hasattr(self, "inventory_count_badge"):
            self.inventory_count_badge.setText(f"{total:,} Frame{'s' if total != 1 else ''}")
        if hasattr(self, "inventory_footer_status"):
            shown = len(data)
            if shown < filtered_total:
                self.inventory_footer_status.setText(
                    f"Showing {shown:,} of {filtered_total:,} matching frames"
                )
            else:
                self.inventory_footer_status.setText(
                    f"Showing {shown:,} matching frame{'s' if shown != 1 else ''}"
                )
        self._update_inventory_summary(summary_counts, in_stock=in_stock, sold=sold)

    def _update_inventory_summary(self, summary_counts: List[tuple], in_stock: int = 0, sold: int = 0) -> None:
        """Rebuilds the Stock Summary chip strip. Headline chips and model
        chips are clickable and drive the status / model filters."""
        if not hasattr(self, "inventory_summary_layout"):
            return

        while self.inventory_summary_layout.count():
            item = self.inventory_summary_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        def _make_chip(
            label: str,
            count: int,
            *,
            bg: str = "#eef3f8",
            fg: str = "#122033",
            on_click: Callable | None = None,
        ) -> QFrame:
            chip = QFrame()
            chip.setCursor(Qt.CursorShape.PointingHandCursor if on_click else Qt.CursorShape.ArrowCursor)
            chip.setStyleSheet(f"""
                QFrame {{
                    background-color: {bg};
                    border: 1px solid rgba(0, 0, 0, 0.04);
                    border-radius: 14px;
                }}
                QFrame:hover {{
                    border: 1px solid #c4a36a;
                }}
            """)
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(14, 6, 14, 6)
            chip_layout.setSpacing(6)
            name_lbl = QLabel(label)
            name_lbl.setStyleSheet(f"color: {fg}; font-weight: 600; font-size: 12px; background: transparent; border: none;")
            name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            count_lbl = QLabel(f"{count:,}")
            count_lbl.setStyleSheet(f"color: {fg}; font-weight: 700; font-size: 13px; background: transparent; border: none;")
            count_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            chip_layout.addWidget(name_lbl)
            chip_layout.addWidget(count_lbl)
            if on_click is not None:
                chip.installEventFilter(_ClickableFilter(chip, on_click, None))
            return chip

        total = in_stock + sold
        self.inventory_summary_layout.addWidget(
            _make_chip(
                "TOTAL", total, bg="#122033", fg="#f6f1e7",
                on_click=lambda _=None: self._apply_inventory_chip_filter("clear_status", ""),
            )
        )
        self.inventory_summary_layout.addWidget(
            _make_chip(
                "IN STOCK", in_stock, bg="#1e7e4c", fg="#ffffff",
                on_click=lambda _=None: self._apply_inventory_chip_filter("status", "IN_STOCK"),
            )
        )
        self.inventory_summary_layout.addWidget(
            _make_chip(
                "SOLD", sold, bg="#b45309", fg="#ffffff",
                on_click=lambda _=None: self._apply_inventory_chip_filter("status", "SOLD"),
            )
        )

        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background-color: #d9d0bf; border: none;")
        self.inventory_summary_layout.addWidget(divider)

        if not summary_counts:
            empty_lbl = QLabel("No stock matches the current filters.")
            empty_lbl.setStyleSheet("color: #8d97a3; font-size: 12px; font-style: italic; background: transparent;")
            self.inventory_summary_layout.addWidget(empty_lbl)
        else:
            for model_name, count in summary_counts:
                label = model_name or "(No Model)"
                self.inventory_summary_layout.addWidget(
                    _make_chip(
                        label, count, bg="#fbf8f2", fg="#122033",
                        on_click=lambda _=None, m=label: self._apply_inventory_chip_filter("model", m),
                    )
                )

        self.inventory_summary_layout.addStretch(1)

    def _on_inventory_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._on_edit_inventory_clicked()

    def _check_motorcycle_fbr_status(self, chassis_number: str) -> bool:
        """Returns True if the motorcycle has been uploaded to FBR."""
        db = SessionLocal()
        try:
            from app.db.models import InvoiceItem, Invoice
            # A motorcycle is considered "uploaded" if it's linked to an invoice that has an FBR Invoice Number
            uploaded = db.query(Invoice).join(InvoiceItem).join(Motorcycle).filter(
                Motorcycle.chassis_number == chassis_number,
                Invoice.fbr_invoice_number != None
            ).first()
            return uploaded is not None
        except Exception as e:
            logger.error(f"Error checking FBR status for chassis {chassis_number}: {e}")
            return False
        finally:
            db.close()

    def _on_add_inventory_clicked(self) -> None:
        self._open_add_inventory_dialog()

    def _open_add_inventory_dialog(self) -> None:
        db = SessionLocal()
        try:
            model_names = [m.model_name for m in db.query(ProductModel).order_by(ProductModel.model_name).all()]
        finally:
            db.close()

        dialog = QDialog(self)
        dialog.setWindowTitle("Add Motorcycle")
        dialog.setMinimumSize(480, 600)
        dialog.setStyleSheet("""
            QDialog { background-color: #f3f5f8; }
            QLabel { font-weight: 600; color: #122033; font-size: 13px; }
            QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QDateEdit {
                padding: 9px 12px;
                border: 1px solid #d5dce4;
                border-radius: 8px;
                background-color: #ffffff;
                color: #122033;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QDateEdit:focus {
                border: 1px solid #122033;
            }
            QPushButton {
                padding: 9px 18px;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        add_title = QLabel("Add Motorcycle to Stock")
        add_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #122033;")
        layout.addWidget(add_title)
        add_subtitle = QLabel("Enter frame details. Chassis and engine are stored in uppercase.")
        add_subtitle.setStyleSheet("font-size: 12px; color: #5c6b7a; font-weight: 400;")
        layout.addWidget(add_subtitle)

        form_grid = QGridLayout()
        form_grid.setSpacing(12)
        form_grid.setColumnStretch(1, 1)

        def force_upper(le: QLineEdit) -> None:
            t = le.text()
            up = to_uppercase_preserving(t)
            if up != t:
                pos = le.cursorPosition()
                le.blockSignals(True)
                le.setText(up)
                le.setCursorPosition(pos)
                le.blockSignals(False)

        row = 0
        form_grid.addWidget(QLabel("Model: *"), row, 0)
        model_combo = QComboBox()
        model_combo.setEditable(True)
        model_combo.addItems(model_names)
        model_combo.setCurrentText("")
        model_combo.setPlaceholderText("Select or type a new model")
        form_grid.addWidget(model_combo, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Chassis Number: *"), row, 0)
        chassis_input = QLineEdit()
        chassis_input.textChanged.connect(lambda: force_upper(chassis_input))
        form_grid.addWidget(chassis_input, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Engine Number: *"), row, 0)
        engine_input = QLineEdit()
        engine_input.textChanged.connect(lambda: force_upper(engine_input))
        form_grid.addWidget(engine_input, row, 1)
        row += 1

        form_grid.addWidget(QLabel("VIN (Optional):"), row, 0)
        vin_input = QLineEdit()
        vin_input.textChanged.connect(lambda: force_upper(vin_input))
        form_grid.addWidget(vin_input, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Color:"), row, 0)
        color_input = QLineEdit()
        color_input.textChanged.connect(lambda: force_upper(color_input))
        form_grid.addWidget(color_input, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Year: *"), row, 0)
        year_spin = QSpinBox()
        year_spin.setRange(1990, 2100)
        year_spin.setValue(QDate.currentDate().year())
        form_grid.addWidget(year_spin, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Cost Price: *"), row, 0)
        cost_spin = QDoubleSpinBox()
        cost_spin.setMaximum(100000000)
        cost_spin.setDecimals(0)
        cost_spin.setPrefix("Rs. ")
        form_grid.addWidget(cost_spin, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Sale Price: *"), row, 0)
        sale_spin = QDoubleSpinBox()
        sale_spin.setMaximum(100000000)
        sale_spin.setDecimals(0)
        sale_spin.setPrefix("Rs. ")
        form_grid.addWidget(sale_spin, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Status:"), row, 0)
        status_combo = QComboBox()
        status_combo.addItems(["IN_STOCK", "SOLD"])
        form_grid.addWidget(status_combo, row, 1)
        row += 1

        form_grid.addWidget(QLabel("Purchase Date:"), row, 0)
        purchase_date_edit = QDateEdit()
        purchase_date_edit.setCalendarPopup(True)
        purchase_date_edit.setDate(QDate.currentDate())
        form_grid.addWidget(purchase_date_edit, row, 1)
        row += 1

        layout.addLayout(form_grid)

        error_label = QLabel("")
        error_label.setStyleSheet("color: #e74c3c; font-weight: normal;")
        error_label.setWordWrap(True)
        layout.addWidget(error_label)
        layout.addStretch(1)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Save).setText("Add to Inventory")
        layout.addWidget(btn_box)

        def on_save() -> None:
            error_label.setText("")
            model_name = (model_combo.currentText() or "").strip().upper()
            chassis = (chassis_input.text() or "").strip().upper()
            engine = (engine_input.text() or "").strip().upper()
            vin = (vin_input.text() or "").strip().upper()
            color = (color_input.text() or "").strip().upper()
            year = year_spin.value()
            cost_price = float(cost_spin.value())
            sale_price = float(sale_spin.value())
            status = status_combo.currentText()
            purchase_qdate = purchase_date_edit.date()
            purchase_date = dt.datetime(purchase_qdate.year(), purchase_qdate.month(), purchase_qdate.day())

            if not model_name:
                error_label.setText("Model is required.")
                return
            if not chassis:
                error_label.setText("Chassis Number is required.")
                return
            if not engine:
                error_label.setText("Engine Number is required.")
                return
            if cost_price <= 0:
                error_label.setText("Cost Price must be greater than zero.")
                return
            if sale_price <= 0:
                error_label.setText("Sale Price must be greater than zero.")
                return

            db2 = SessionLocal()
            try:
                dup_filters = [Motorcycle.chassis_number == chassis, Motorcycle.engine_number == engine]
                if vin:
                    dup_filters.append(Motorcycle.vin == vin)
                existing = db2.query(Motorcycle).filter(or_(*dup_filters)).first()
                if existing:
                    if existing.chassis_number == chassis:
                        error_label.setText(f"Chassis {chassis} already exists in inventory.")
                    elif existing.engine_number == engine:
                        error_label.setText(f"Engine {engine} already exists in inventory.")
                    else:
                        error_label.setText(f"VIN {vin} already exists in inventory.")
                    return

                product_model = db2.query(ProductModel).filter(ProductModel.model_name == model_name).first()
                if not product_model:
                    product_model = ProductModel(model_name=model_name, make="Honda")
                    db2.add(product_model)
                    db2.flush()

                bike = Motorcycle(
                    product_model_id=product_model.id,
                    vin=vin or None,
                    chassis_number=chassis,
                    engine_number=engine,
                    year=year,
                    color=color or None,
                    cost_price=cost_price,
                    sale_price=sale_price,
                    status=status,
                    purchase_date=purchase_date,
                )
                db2.add(bike)
                db2.commit()
                dialog.accept()
                self._reload_inventory()
                QMessageBox.information(self, "Added", f"Motorcycle {chassis} added to inventory successfully.")
            except Exception as e:
                db2.rollback()
                logger.error(f"Error adding motorcycle: {e}", exc_info=True)
                error_label.setText(f"Failed to add motorcycle: {e}")
            finally:
                db2.close()

        btn_box.accepted.connect(on_save)
        btn_box.rejected.connect(dialog.reject)

        dialog.exec()

    def _on_edit_inventory_clicked(self) -> None:
        selection = self.inventory_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a record to edit.")
            return
        
        row_index = selection[0].row()
        row_data = self.inventory_table_model._rows[row_index]

        # FBR Upload Check
        if self._check_motorcycle_fbr_status(row_data.chassis):
            QMessageBox.critical(
                self, 
                "Modification Prohibited", 
                f"Motorcycle with chassis {row_data.chassis} has already been uploaded to FBR.\n"
                "Records synced with FBR cannot be modified or updated for compliance reasons."
            )
            return

        self._open_edit_inventory_dialog(row_data)

    def _on_delete_inventory_clicked(self) -> None:
        selection = self.inventory_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a record to delete.")
            return
            
        row_index = selection[0].row()
        row_data = self.inventory_table_model._rows[row_index]

        # FBR Upload Check
        if self._check_motorcycle_fbr_status(row_data.chassis):
            QMessageBox.critical(
                self, 
                "Deletion Prohibited", 
                f"Motorcycle with chassis {row_data.chassis} has already been uploaded to FBR.\n"
                "Records synced with FBR cannot be deleted for compliance and audit trail reasons."
            )
            return
        
        reply = QMessageBox.question(
            self, 
            "Confirm Delete", 
            f"Are you sure you want to delete motorcycle with chassis: {row_data.chassis}?\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                bike = db.query(Motorcycle).filter(Motorcycle.chassis_number == row_data.chassis).first()
                if bike:
                    db.delete(bike)
                    db.commit()
                    QMessageBox.information(self, "Deleted", "Record has been deleted successfully.")
                    self._reload_inventory()
                else:
                    QMessageBox.warning(self, "Error", "Record not found in database.")
            except Exception as e:
                db.rollback()
                logger.error(f"Error deleting inventory: {e}")
                QMessageBox.critical(self, "System Error", f"Failed to delete record: {e}")
            finally:
                db.close()

    def _open_edit_inventory_dialog(self, row_data: InventoryRow) -> None:
        db = SessionLocal()
        try:
            bike = db.query(Motorcycle).filter(Motorcycle.chassis_number == row_data.chassis).first()
            if not bike:
                QMessageBox.warning(self, "Error", "Could not find record in database.")
                return

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Edit Frame — {bike.chassis_number}")
            dialog.setMinimumSize(460, 420)
            dialog.setStyleSheet("""
                QDialog { background-color: #f3f5f8; }
                QLabel { font-weight: 600; color: #122033; font-size: 13px; }
                QLineEdit, QComboBox {
                    padding: 9px 12px;
                    border: 1px solid #d5dce4;
                    border-radius: 8px;
                    background-color: #ffffff;
                    color: #122033;
                    font-size: 13px;
                }
                QLineEdit:focus, QComboBox:focus { border: 1px solid #122033; }
                QLineEdit[readOnly="true"] { background-color: #eef1f5; color: #5c6b7a; }
                QPushButton {
                    padding: 9px 18px;
                    border-radius: 8px;
                    font-weight: 600;
                    font-size: 13px;
                }
            """)

            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(28, 24, 28, 24)
            layout.setSpacing(16)

            title = QLabel("Edit Motorcycle Record")
            title.setStyleSheet("font-size: 18px; font-weight: 700; color: #122033;")
            layout.addWidget(title)
            subtitle = QLabel("Update engine, color, or stock status. Chassis stays locked.")
            subtitle.setStyleSheet("font-size: 12px; color: #5c6b7a; font-weight: 400;")
            layout.addWidget(subtitle)

            form_grid = QGridLayout()
            form_grid.setSpacing(12)
            form_grid.setColumnStretch(1, 1)

            form_grid.addWidget(QLabel("Chassis Number"), 0, 0)
            chassis_input = QLineEdit(bike.chassis_number)
            chassis_input.setReadOnly(True)
            form_grid.addWidget(chassis_input, 0, 1)

            form_grid.addWidget(QLabel("Engine Number"), 1, 0)
            engine_input = QLineEdit(bike.engine_number or "")
            form_grid.addWidget(engine_input, 1, 1)

            form_grid.addWidget(QLabel("Color"), 2, 0)
            color_input = QLineEdit(bike.color or "")
            form_grid.addWidget(color_input, 2, 1)

            form_grid.addWidget(QLabel("Stock Status"), 3, 0)
            status_combo = QComboBox()
            status_combo.addItems(["In Stock", "Sold"])
            status_combo.setCurrentText(
                "In Stock" if bike.status == "IN_STOCK" else (
                    "Sold" if bike.status == "SOLD" else "In Stock"
                )
            )
            form_grid.addWidget(status_combo, 3, 1)

            layout.addLayout(form_grid)
            layout.addStretch(1)

            btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            btn_box.accepted.connect(dialog.accept)
            btn_box.rejected.connect(dialog.reject)
            layout.addWidget(btn_box)

            if dialog.exec() == QDialog.DialogCode.Accepted:
                bike.engine_number = engine_input.text().strip().upper()
                bike.color = color_input.text().strip().upper()
                bike.status = "IN_STOCK" if status_combo.currentText() == "In Stock" else "SOLD"

                db.commit()
                QMessageBox.information(self, "Updated", "Record has been updated successfully.")
                self._reload_inventory()
                
        except Exception as e:
            db.rollback()
            logger.error(f"Error updating inventory: {e}")
            QMessageBox.critical(self, "Error", f"Failed to update record: {e}")
        finally:
            db.close()

    def _check_customer_fbr_status(self, cnic: str) -> bool:
        """Returns True if the customer has an invoice synced with FBR."""
        if not cnic:
            return False
        db = SessionLocal()
        try:
            # Check if customer has any invoice with an FBR Invoice Number
            uploaded = db.query(Invoice).join(Customer).filter(
                Customer.cnic == cnic,
                Invoice.fbr_invoice_number != None
            ).first()
            return uploaded is not None
        except Exception as e:
            logger.error(f"Error checking customer FBR status for CNIC {cnic}: {e}")
            return False
        finally:
            db.close()

    def _on_customer_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._on_edit_customer_clicked()

    def _on_add_customer_clicked(self) -> None:
        self._open_add_customer_dialog()
        self._reload_customers()

    def _open_add_customer_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add New Customer")
        dialog.setMinimumSize(520, 560)
        dialog.setStyleSheet("""
            QDialog { background-color: #f8f9fa; }
            QLabel { font-weight: bold; color: #2c3e50; }
            QLineEdit {
                padding: 8px;
                border: 1px solid #ced4da;
                border-radius: 4px;
                background-color: white;
            }
            QLineEdit:focus {
                border: 2px solid #2ecc71;
                background-color: #f7fbfe;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(15)

        form_grid = QGridLayout()
        form_grid.setSpacing(12)

        name_input = QLineEdit()
        father_input = QLineEdit()
        cnic_input = QLineEdit()
        phone_input = QLineEdit()
        address_input = AddressShortcodeLineEdit()
        ntn_input = QLineEdit()

        form_grid.addWidget(QLabel("Full Name:"), 0, 0)
        name_input.setPlaceholderText("Customer full name")
        form_grid.addWidget(name_input, 0, 1)

        form_grid.addWidget(QLabel("Father Name:"), 1, 0)
        father_input.setPlaceholderText("Father's name")
        form_grid.addWidget(father_input, 1, 1)

        form_grid.addWidget(QLabel("CNIC / ID Card:"), 2, 0)
        cnic_input.setPlaceholderText("XXXXX-XXXXXXX-X")
        form_grid.addWidget(cnic_input, 2, 1)

        form_grid.addWidget(QLabel("Phone:"), 3, 0)
        phone_input.setPlaceholderText("03XXXXXXXXX")
        form_grid.addWidget(phone_input, 3, 1)

        form_grid.addWidget(QLabel("Address:"), 4, 0)
        address_input.setPlaceholderText("Customer address")
        form_grid.addWidget(address_input, 4, 1)

        form_grid.addWidget(QLabel("NTN (Optional):"), 5, 0)
        ntn_input.setPlaceholderText("1234567-8")
        form_grid.addWidget(ntn_input, 5, 1)

        def apply_uppercase_lineedit(le: QLineEdit) -> None:
            text = le.text()
            upper = to_uppercase_preserving(text)
            if upper != text:
                pos = le.cursorPosition()
                le.blockSignals(True)
                le.setText(upper)
                le.setCursorPosition(pos)
                le.blockSignals(False)

        def filter_alpha_and_uppercase(le: QLineEdit) -> None:
            text = le.text()
            filtered = "".join(c for c in text if c.isalpha() or c.isspace())
            upper = to_uppercase_preserving(filtered)
            if upper != text:
                pos = le.cursorPosition()
                le.blockSignals(True)
                le.setText(upper)
                le.setCursorPosition(min(pos, len(upper)))
                le.blockSignals(False)

        def format_cnic_input() -> None:
            text = cnic_input.text()
            pos = cnic_input.cursorPosition()
            digits_before = len([c for c in text[:pos] if c.isdigit()])
            digits = "".join(c for c in text if c.isdigit())[:13]

            if len(digits) <= 5:
                formatted = digits
            elif len(digits) <= 12:
                formatted = f"{digits[:5]}-{digits[5:]}"
            else:
                formatted = f"{digits[:5]}-{digits[5:12]}-{digits[12:]}"

            def cursor_from_digits_count(value: str, count: int) -> int:
                seen = 0
                for i, ch in enumerate(value):
                    if ch.isdigit():
                        seen += 1
                        if seen >= count:
                            return i + 1
                return len(value)

            if formatted != text:
                cnic_input.blockSignals(True)
                cnic_input.setText(formatted)
                cnic_input.setCursorPosition(cursor_from_digits_count(formatted, digits_before))
                cnic_input.blockSignals(False)

            if len(formatted) == 15:
                check_cnic_exists(formatted)

        def check_cnic_exists(cnic: str) -> None:
            if not cnic or len(cnic) != 15:
                return
            db = SessionLocal()
            try:
                existing = db.query(Customer).filter(Customer.cnic == cnic).first()
                if existing:
                    from app.updater.toast_notification import ToastNotification

                    kind = existing.type.lower() if hasattr(existing.type, "lower") else str(existing.type).lower()
                    msg = f"A {kind} named '{existing.name}' with this CNIC already exists."
                    toast = ToastNotification(
                        title="CNIC Already Exists",
                        message=msg,
                        parent=self,
                        duration_ms=5000,
                        show_action=False,
                        bg_color="#e67e22",
                        position="top-right",
                    )
                    toast.show_notification()
            finally:
                db.close()

        def format_phone_input() -> None:
            text = phone_input.text()
            pos = phone_input.cursorPosition()
            digits_before = len([c for c in text[:pos] if c.isdigit()])
            digits = "".join(c for c in text if c.isdigit())[:11]

            def cursor_from_digits_count(value: str, count: int) -> int:
                seen = 0
                for i, ch in enumerate(value):
                    if ch.isdigit():
                        seen += 1
                        if seen >= count:
                            return i + 1
                return len(value)

            if digits != text:
                phone_input.blockSignals(True)
                phone_input.setText(digits)
                phone_input.setCursorPosition(cursor_from_digits_count(digits, digits_before))
                phone_input.blockSignals(False)

        name_input.textChanged.connect(lambda: filter_alpha_and_uppercase(name_input))
        father_input.textChanged.connect(lambda: filter_alpha_and_uppercase(father_input))
        address_input.textChanged.connect(lambda: apply_uppercase_lineedit(address_input))
        cnic_input.textChanged.connect(format_cnic_input)
        phone_input.textChanged.connect(format_phone_input)
        ntn_input.textChanged.connect(lambda: None)

        layout.addLayout(form_grid)
        layout.addStretch(1)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save_btn = btn_box.button(QDialogButtonBox.StandardButton.Save)
        if save_btn:
            save_btn.setAutoDefault(False)
            save_btn.setDefault(False)
        cancel_btn = btn_box.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn:
            cancel_btn.setAutoDefault(False)

        class EnterKeyFilter(QObject):
            def __init__(self, next_field, on_last, parent_dialog):
                super().__init__(parent_dialog)
                self.next_field = next_field
                self.on_last = on_last
                self.parent_dialog = parent_dialog

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if self.next_field:
                        self.next_field.setFocus()
                    else:
                        self.on_last()
                    return True
                return super().eventFilter(obj, event)

        def validate_inputs() -> tuple[bool, str, QLineEdit | None]:
            name = name_input.text().strip()
            father = father_input.text().strip()
            cnic_raw = cnic_input.text().strip()
            phone_raw = phone_input.text().strip()
            address = address_input.text().strip()
            ntn = ntn_input.text().strip()

            if not name:
                return False, "Full Name is required.", name_input
            if not father:
                return False, "Father Name is required.", father_input
            if not cnic_raw:
                return False, "CNIC is required.", cnic_input
            cnic_digits = "".join(c for c in cnic_raw if c.isdigit())
            if len(cnic_digits) != 13:
                return False, "Invalid CNIC format (33302-1234567-1).", cnic_input
            cnic = f"{cnic_digits[:5]}-{cnic_digits[5:12]}-{cnic_digits[12]}"
            if cnic != cnic_raw:
                cnic_input.blockSignals(True)
                cnic_input.setText(cnic)
                cnic_input.setCursorPosition(len(cnic))
                cnic_input.blockSignals(False)
            if not phone_raw:
                return False, "Phone is required.", phone_input
            phone_digits = "".join(c for c in phone_raw if c.isdigit())
            if phone_digits != phone_raw:
                phone_input.blockSignals(True)
                phone_input.setText(phone_digits)
                phone_input.setCursorPosition(len(phone_digits))
                phone_input.blockSignals(False)
            if not re.match(r"^03\d{9}$", phone_digits):
                return False, "Invalid phone format (03XXXXXXXXX).", phone_input
            if not address:
                return False, "Address is required.", address_input
            if ntn and not re.match(r"^\d{7}(-\d)?$", ntn):
                return False, "Invalid NTN format (1234567-8).", ntn_input
            if customer_service.get_customer_by_cnic(cnic):
                return False, "Customer with this CNIC already exists.", cnic_input
            return True, "", None

        def on_save() -> None:
            ok, msg, focus = validate_inputs()
            if not ok:
                QMessageBox.warning(self, "Validation Error", msg)
                if focus:
                    focus.setFocus()
                return

            try:
                customer_service.create_customer(
                    cnic=cnic_input.text().strip(),
                    name=name_input.text().strip(),
                    father_name=father_input.text().strip(),
                    phone=phone_input.text().strip(),
                    address=address_input.text().strip(),
                    ntn=ntn_input.text().strip(),
                    customer_type=CustomerType.INDIVIDUAL,
                )
                QMessageBox.information(self, "Success", "Customer created successfully.")
                dialog.accept()
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to create customer: {e}")

        btn_box.accepted.connect(on_save)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        name_input.installEventFilter(EnterKeyFilter(father_input, on_save, dialog))
        father_input.installEventFilter(EnterKeyFilter(cnic_input, on_save, dialog))
        cnic_input.installEventFilter(EnterKeyFilter(phone_input, on_save, dialog))
        phone_input.installEventFilter(EnterKeyFilter(address_input, on_save, dialog))
        address_input.installEventFilter(EnterKeyFilter(ntn_input, on_save, dialog))
        ntn_input.installEventFilter(EnterKeyFilter(None, on_save, dialog))

        QWidget.setTabOrder(name_input, father_input)
        QWidget.setTabOrder(father_input, cnic_input)
        QWidget.setTabOrder(cnic_input, phone_input)
        QWidget.setTabOrder(phone_input, address_input)
        QWidget.setTabOrder(address_input, ntn_input)

        name_input.setFocus()
        dialog.exec()

    def _on_edit_customer_clicked(self) -> None:
        selection = self.customers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a customer to edit.")
            return
            
        row_index = selection[0].row()
        row_data = self.customers_table_model._rows[row_index]
        self._open_edit_customer_dialog(row_data)

    def _on_delete_customer_clicked(self) -> None:
        selection = self.customers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a customer to delete.")
            return
            
        row_index = selection[0].row()
        row_data = self.customers_table_model._rows[row_index]
        
        # Check FBR Status for Deletion
        if self._check_customer_fbr_status(row_data.cnic):
            QMessageBox.critical(
                self, 
                "Deletion Prohibited", 
                f"Customer {row_data.name} (CNIC: {row_data.cnic}) has records already uploaded to FBR.\n"
                "This record cannot be deleted for compliance reasons."
            )
            return
            
        reply = QMessageBox.question(
            self, 
            "Confirm Delete", 
            f"Are you sure you want to delete customer: {row_data.name}?\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                cust = db.query(Customer).filter(Customer.cnic == row_data.cnic).first()
                if cust:
                    db.delete(cust)
                    db.commit()
                    QMessageBox.information(self, "Deleted", "Customer record has been deleted.")
                    self._reload_customers()
                else:
                    QMessageBox.warning(self, "Error", "Customer record not found.")
            except Exception as e:
                db.rollback()
                logger.error(f"Error deleting customer: {e}")
                QMessageBox.critical(self, "Error", f"Failed to delete customer: {e}")
            finally:
                db.close()

    def _open_edit_customer_dialog(self, row_data: CustomerRow) -> None:
        db = SessionLocal()
        try:
            cust = db.query(Customer).filter(Customer.cnic == row_data.cnic).first()
            if not cust:
                QMessageBox.warning(self, "Error", "Could not find customer in database.")
                return

            is_synced = self._check_customer_fbr_status(row_data.cnic)

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Edit Customer - {cust.name}")
            dialog.setMinimumSize(500, 600)
            dialog.setStyleSheet("""
                QDialog { background-color: #f8f9fa; }
                QLabel { font-weight: bold; color: #2c3e50; }
                QLineEdit { padding: 8px; border: 1px solid #ced4da; border-radius: 4px; }
            """)

            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(30, 30, 30, 30)
            layout.setSpacing(15)

            if is_synced:
                banner = QLabel("⚠️ This customer is linked to FBR-synced invoices.\nKey identity fields (Name, Father Name, CNIC) are locked.")
                banner.setStyleSheet("background-color: #fff3cd; color: #856404; padding: 10px; border-radius: 4px; border: 1px solid #ffeeba;")
                banner.setWordWrap(True)
                layout.addWidget(banner)

            form_grid = QGridLayout()
            form_grid.setSpacing(12)

            # Event filter to handle Enter key navigation and prevent dialog submission
            class EnterKeyFilter(QObject):
                def __init__(self, next_field, parent_dialog):
                    super().__init__(parent_dialog)
                    self.next_field = next_field
                    self.parent_dialog = parent_dialog

                def eventFilter(self, obj, event):
                    if event.type() == QEvent.Type.KeyPress:
                        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                            if self.next_field:
                                self.next_field.setFocus()
                            else:
                                self.parent_dialog.accept()
                            return True
                    return super().eventFilter(obj, event)

            # Name
            form_grid.addWidget(QLabel("Full Name:"), 0, 0)
            name_input = QLineEdit(cust.name)
            if is_synced:
                name_input.setReadOnly(True)
                name_input.setStyleSheet("background-color: #e9ecef; color: #6c757d;")
            form_grid.addWidget(name_input, 0, 1)

            # Allow only alphabetics and spaces for name
            def format_name_input_edit():
                text = name_input.text()
                filtered = "".join(c for c in text if c.isalpha() or c.isspace())
                if filtered != text:
                    name_input.setText(filtered)
            name_input.textChanged.connect(format_name_input_edit)

            # Father Name
            form_grid.addWidget(QLabel("Father Name:"), 1, 0)
            father_input = QLineEdit(cust.father_name or "")
            if is_synced:
                father_input.setReadOnly(True)
                father_input.setStyleSheet("background-color: #e9ecef; color: #6c757d;")
            form_grid.addWidget(father_input, 1, 1)

            # Allow only alphabetics and spaces for father name
            def format_father_input_edit():
                text = father_input.text()
                filtered = "".join(c for c in text if c.isalpha() or c.isspace())
                if filtered != text:
                    father_input.setText(filtered)
            father_input.textChanged.connect(format_father_input_edit)

            # CNIC
            form_grid.addWidget(QLabel("CNIC / ID Card:"), 2, 0)
            cnic_input = QLineEdit(cust.cnic)
            if is_synced:
                cnic_input.setReadOnly(True)
                cnic_input.setStyleSheet("background-color: #e9ecef; color: #6c757d;")
            form_grid.addWidget(cnic_input, 2, 1)

            # Auto-format and check existence
            def format_cnic_edit():
                text = cnic_input.text()
                digits = "".join(c for c in text if c.isdigit())
                formatted = digits
                if len(digits) > 5:
                    formatted = digits[:5] + "-" + digits[5:]
                if len(digits) > 12:
                    formatted = formatted[:13] + "-" + formatted[13:]
                if len(formatted) > 15:
                    formatted = formatted[:15]
                if formatted != text:
                    cnic_input.setText(formatted)
                
                # Check for other customers with the same CNIC
                if len(formatted) == 15 and formatted != cust.cnic:
                    db_check = SessionLocal()
                    try:
                        existing = db_check.query(Customer).filter(Customer.cnic == formatted).first()
                        if existing:
                            from app.updater.toast_notification import ToastNotification
                            msg = f"Another {existing.type.lower()} named '{existing.name}' with this CNIC already exists."
                            toast = ToastNotification(
                                title="CNIC Conflict",
                                message=msg,
                                parent=self,
                                duration_ms=5000,
                                show_action=False,
                                bg_color="#e67e22",
                                position="top-right"
                            )
                            toast.show_notification()
                    finally:
                        db_check.close()
            
            cnic_input.textChanged.connect(format_cnic_edit)

            # Phone
            form_grid.addWidget(QLabel("Phone Number:"), 3, 0)
            phone_input = QLineEdit(cust.phone or "")
            phone_input.setPlaceholderText("03021234567")
            form_grid.addWidget(phone_input, 3, 1)

            # Auto-format Phone Number as user types
            def format_phone_input_edit():
                text = phone_input.text()
                # Allow only digits and limit to 11
                digits = "".join(c for c in text if c.isdigit())
                if len(digits) > 11:
                    digits = digits[:11]
                if digits != text:
                    phone_input.setText(digits)

            phone_input.textChanged.connect(format_phone_input_edit)

            # Address
            form_grid.addWidget(QLabel("Address:"), 4, 0)
            address_input = AddressShortcodeLineEdit()
            address_input.setText(cust.address or "")
            form_grid.addWidget(address_input, 4, 1)

            # NTN
            form_grid.addWidget(QLabel("NTN:"), 5, 0)
            ntn_input = QLineEdit(cust.ntn or "")
            form_grid.addWidget(ntn_input, 5, 1)

            # Install event filters for sequential navigation
            name_input.installEventFilter(EnterKeyFilter(father_input, dialog))
            father_input.installEventFilter(EnterKeyFilter(cnic_input, dialog))
            cnic_input.installEventFilter(EnterKeyFilter(phone_input, dialog))
            phone_input.installEventFilter(EnterKeyFilter(address_input, dialog))
            address_input.installEventFilter(EnterKeyFilter(ntn_input, dialog))
            ntn_input.installEventFilter(EnterKeyFilter(None, dialog))

            layout.addLayout(form_grid)
            layout.addStretch(1)

            btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            # Disable auto-default to prevent Enter key from triggering Save prematurely
            save_btn = btn_box.button(QDialogButtonBox.StandardButton.Save)
            if save_btn:
                save_btn.setAutoDefault(False)
                save_btn.setDefault(False)
            
            cancel_btn = btn_box.button(QDialogButtonBox.StandardButton.Cancel)
            if cancel_btn:
                cancel_btn.setAutoDefault(False)

            btn_box.accepted.connect(dialog.accept)
            btn_box.rejected.connect(dialog.reject)
            layout.addWidget(btn_box)

            if dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    cnic_value = cnic_input.text().strip()
                    name_value = name_input.text().strip()
                    father_value = father_input.text().strip()
                    phone_value = phone_input.text().strip()
                    address_value = address_input.text().strip()
                    ntn_value = ntn_input.text().strip()

                    # Use the service layer which enforces CNIC uniqueness
                    from app.services.customer_service import customer_service
                    updated = customer_service.update_customer(
                        customer_id=cust.id,
                        cnic=cnic_value if not is_synced else cust.cnic,
                        name=name_value if not is_synced else cust.name,
                        father_name=father_value if not is_synced else cust.father_name,
                        phone=phone_value,
                        address=address_value,
                        ntn=ntn_value,
                        business_name=cust.business_name,
                        customer_type=cust.type
                    )
                    if updated:
                        QMessageBox.information(self, "Updated", "Customer record has been updated.")
                    else:
                        QMessageBox.warning(self, "Not Found", "Customer record could not be found.")
                except ValueError as ve:
                    QMessageBox.warning(self, "Validation Error", str(ve))
                    return
                self._reload_customers()

        except Exception as e:
            db.rollback()
            logger.error(f"Error updating customer: {e}")
            QMessageBox.critical(self, "Error", f"Failed to update customer: {e}")
        finally:
            db.close()

    def _reload_customers(self) -> None:
        search = self.customers_search_input.text().strip() if hasattr(self, "customers_search_input") else ""
        type_filter = (
            self.customers_type_filter.currentText().strip()
            if hasattr(self, "customers_type_filter")
            else "All Types"
        )

        db = SessionLocal()
        all_rows: List[CustomerRow] = []
        try:
            query = db.query(Customer)
            if search:
                value = f"%{search}%"
                query = query.filter(
                    Customer.name.ilike(value)
                    | Customer.father_name.ilike(value)
                    | Customer.cnic.ilike(value)
                    | Customer.phone.ilike(value)
                    | Customer.address.ilike(value)
                    | Customer.ntn.ilike(value)
                )

            rows = query.order_by(Customer.name).limit(500).all()

            for c in rows:
                party_type = (
                    "Dealer" if str(c.type or "").upper() == "DEALER"
                    else ("Customer (converted)" if c.converted_to_customer_at else "Customer")
                )
                all_rows.append(
                    CustomerRow(
                        name=c.name or "",
                        father_name=c.father_name or "",
                        cnic=c.cnic or "",
                        phone=c.phone or "",
                        address=c.address or "",
                        ntn=c.ntn or "",
                        party_type=party_type,
                    )
                )
        finally:
            db.close()

        data = [
            row for row in all_rows
            if type_filter == "All Types" or row.party_type == type_filter
        ]
        self.customers_table_model.update_rows(data)

        total = len(all_rows)
        shown = len(data)
        if hasattr(self, "customers_count_badge"):
            self.customers_count_badge.setText(f"{total} Customer{'s' if total != 1 else ''}")
        if hasattr(self, "customers_footer_status"):
            if shown == total:
                self.customers_footer_status.setText(
                    f"Showing {shown} customer{'s' if shown != 1 else ''}"
                )
            else:
                self.customers_footer_status.setText(f"Showing {shown} of {total} customers")

    def _reload_dealers(self) -> None:
        search = self.dealers_search_input.text().strip() if hasattr(self, "dealers_search_input") else ""

        db = SessionLocal()
        data: List[DealerRow] = []
        try:
            query = db.query(Customer).filter(Customer.type == CustomerType.DEALER.value)
            if search:
                value = f"%{search}%"
                query = query.filter(
                    Customer.business_name.ilike(value)
                    | Customer.name.ilike(value)
                    | Customer.cnic.ilike(value)
                    | Customer.phone.ilike(value)
                    | Customer.address.ilike(value)
                    | Customer.ntn.ilike(value)
                )

            rows = query.order_by(Customer.business_name, Customer.name).limit(500).all()

            for c in rows:
                data.append(
                    DealerRow(
                        business_name=c.business_name or "",
                        contact_name=c.name or "",
                        cnic=c.cnic or "",
                        phone=c.phone or "",
                        address=c.address or "",
                        ntn=c.ntn or "",
                    )
                )
        finally:
            db.close()

        self.dealers_table_model.update_rows(data)
        count = len(data)
        if hasattr(self, "dealers_count_badge"):
            self.dealers_count_badge.setText(f"{count} Dealer{'s' if count != 1 else ''}")
        if hasattr(self, "dealers_footer_status"):
            self.dealers_footer_status.setText(
                f"Showing {count} dealer{'s' if count != 1 else ''}"
            )

    def _on_dealer_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._on_edit_dealer_clicked()

    def _on_add_dealer_clicked(self) -> None:
        self._open_add_dealer_dialog()
        self._reload_dealers()

    def _open_add_dealer_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add New Dealer")
        dialog.setMinimumSize(500, 600)
        dialog.setStyleSheet("""
            QDialog { background-color: #f8f9fa; }
            QLabel { font-weight: bold; color: #2c3e50; }
            QLineEdit { 
                padding: 8px; 
                border: 1px solid #ced4da; 
                border-radius: 4px; 
                background-color: white;
            }
            QLineEdit:focus {
                border: 2px solid #3498db;
                background-color: #f7fbfe;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(15)

        form_grid = QGridLayout()
        form_grid.setSpacing(12)

        # Event filter to handle Enter key navigation and prevent dialog submission
        class EnterKeyFilter(QObject):
            def __init__(self, current, next_field, parent_dialog):
                super().__init__(parent_dialog)
                self.current = current
                self.next_field = next_field
                self.parent_dialog = parent_dialog

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.KeyPress:
                    if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                        if self.next_field:
                            self.next_field.setFocus()
                        else:
                            self.parent_dialog.accept()
                        return True
                return super().eventFilter(obj, event)

        # Business Name
        form_grid.addWidget(QLabel("Business Name:"), 0, 0)
        business_input = QLineEdit()
        business_input.setPlaceholderText("Enter registered business name")
        form_grid.addWidget(business_input, 0, 1)

        # Contact Name
        form_grid.addWidget(QLabel("Contact Name:"), 1, 0)
        name_input = QLineEdit()
        name_input.setPlaceholderText("Enter person's full name")
        form_grid.addWidget(name_input, 1, 1)

        # Allow only alphabetics and spaces for name
        def format_name_input():
            text = name_input.text()
            filtered = "".join(c for c in text if c.isalpha() or c.isspace())
            if filtered != text:
                name_input.setText(filtered)
        name_input.textChanged.connect(format_name_input)

        # Father Name
        form_grid.addWidget(QLabel("Father Name:"), 2, 0)
        father_input = QLineEdit()
        father_input.setPlaceholderText("Enter father's name")
        form_grid.addWidget(father_input, 2, 1)

        # Allow only alphabetics and spaces for father name
        def format_father_input():
            text = father_input.text()
            filtered = "".join(c for c in text if c.isalpha() or c.isspace())
            if filtered != text:
                father_input.setText(filtered)
        father_input.textChanged.connect(format_father_input)

        # CNIC
        form_grid.addWidget(QLabel("CNIC / ID Card:"), 3, 0)
        cnic_input = QLineEdit()
        cnic_input.setPlaceholderText("XXXXX-XXXXXXX-X")
        form_grid.addWidget(cnic_input, 3, 1)
        
        # Auto-format CNIC as user types
        def format_cnic_input():
            text = cnic_input.text()
            pos = cnic_input.cursorPosition()
            digits_before = len([c for c in text[:pos] if c.isdigit()])
            digits = "".join(c for c in text if c.isdigit())[:13]

            if len(digits) <= 5:
                formatted = digits
            elif len(digits) <= 12:
                formatted = f"{digits[:5]}-{digits[5:]}"
            else:
                formatted = f"{digits[:5]}-{digits[5:12]}-{digits[12:]}"

            def cursor_from_digits_count(value: str, count: int) -> int:
                seen = 0
                for i, ch in enumerate(value):
                    if ch.isdigit():
                        seen += 1
                        if seen >= count:
                            return i + 1
                return len(value)

            if formatted != text:
                cnic_input.blockSignals(True)
                cnic_input.setText(formatted)
                cnic_input.setCursorPosition(cursor_from_digits_count(formatted, digits_before))
                cnic_input.blockSignals(False)
            
            # Real-time CNIC validation
            if len(formatted) == 15:
                check_cnic_exists(formatted)

        def check_cnic_exists(cnic: str):
            db = SessionLocal()
            try:
                existing = db.query(Customer).filter(Customer.cnic == cnic).first()
                if existing:
                    from app.updater.toast_notification import ToastNotification
                    msg = f"A {existing.type.lower()} named '{existing.name}' with this CNIC already exists."
                    toast = ToastNotification(
                        title="CNIC Already Exists",
                        message=msg,
                        parent=self,
                        duration_ms=5000,
                        show_action=False,
                        bg_color="#e67e22", # Warning Orange
                        position="top-right"
                    )
                    toast.show_notification()
            finally:
                db.close()

        cnic_input.textChanged.connect(format_cnic_input)

        # Phone
        form_grid.addWidget(QLabel("Phone Number:"), 4, 0)
        phone_input = QLineEdit()
        phone_input.setPlaceholderText("03021234567")
        form_grid.addWidget(phone_input, 4, 1)

        # Auto-format Phone Number as user types
        def format_phone_input():
            text = phone_input.text()
            # Allow only digits and limit to 11
            digits = "".join(c for c in text if c.isdigit())
            if len(digits) > 11:
                digits = digits[:11]
            if digits != text:
                phone_input.setText(digits)

        phone_input.textChanged.connect(format_phone_input)

        # Address
        form_grid.addWidget(QLabel("Address:"), 5, 0)
        address_input = AddressShortcodeLineEdit()
        address_input.setPlaceholderText("Enter full business address")
        form_grid.addWidget(address_input, 5, 1)

        # NTN
        form_grid.addWidget(QLabel("NTN:"), 6, 0)
        ntn_input = QLineEdit()
        ntn_input.setPlaceholderText("Enter 7-digit NTN (e.g. 1234567-8)")
        form_grid.addWidget(ntn_input, 6, 1)

        # Install event filters for sequential navigation
        business_input.installEventFilter(EnterKeyFilter(business_input, name_input, dialog))
        name_input.installEventFilter(EnterKeyFilter(name_input, father_input, dialog))
        father_input.installEventFilter(EnterKeyFilter(father_input, cnic_input, dialog))
        cnic_input.installEventFilter(EnterKeyFilter(cnic_input, phone_input, dialog))
        phone_input.installEventFilter(EnterKeyFilter(phone_input, address_input, dialog))
        address_input.installEventFilter(EnterKeyFilter(address_input, ntn_input, dialog))
        ntn_input.installEventFilter(EnterKeyFilter(ntn_input, None, dialog))

        layout.addLayout(form_grid)
        layout.addStretch(1)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        # Disable auto-default to prevent Enter key from triggering Save prematurely
        save_btn = btn_box.button(QDialogButtonBox.StandardButton.Save)
        if save_btn:
            save_btn.setAutoDefault(False)
            save_btn.setDefault(False)
        
        cancel_btn = btn_box.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn:
            cancel_btn.setAutoDefault(False)
            
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)
        
        # Initial Focus
        business_input.setFocus()

        if dialog.exec() == QDialog.DialogCode.Accepted:
            biz_name = business_input.text().strip()
            name = name_input.text().strip()
            father = father_input.text().strip()
            cnic = cnic_input.text().strip()
            phone = phone_input.text().strip()
            address = address_input.text().strip()
            ntn = ntn_input.text().strip()

            if not biz_name or not name or not cnic:
                QMessageBox.warning(self, "Validation Error", "Business Name, Contact Name, and CNIC are required.")
                return

            db = SessionLocal()
            try:
                from app.services.dealer_service import dealer_service

                new_dealer = dealer_service.create_dealer(
                    cnic=cnic,
                    name=name,
                    father_name=father,
                    business_name=biz_name,
                    phone=phone,
                    address=address,
                    ntn=ntn
                )
                QMessageBox.information(self, "Success", "New dealer has been added successfully.")
            except ValueError as ve:
                QMessageBox.critical(self, "Duplicate Error", str(ve))
                return
            except Exception as e:
                logger.error(f"Error adding dealer: {e}")
                QMessageBox.critical(self, "Error", f"Failed to add dealer: {e}")
            finally:
                db.close()

    def _on_edit_dealer_clicked(self) -> None:
        selection = self.dealers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a dealer to edit.")
            return
            
        row_index = selection[0].row()
        row_data = self.dealers_table_model._rows[row_index]
        
        # We reuse the customer edit dialog since dealers are customers
        # but we need to pass a CustomerRow compatible object
        temp_row = CustomerRow(
            name=row_data.contact_name,
            father_name="", # We don't have it in DealerRow but dialog will fetch from DB
            cnic=row_data.cnic,
            phone=row_data.phone,
            address=row_data.address,
            ntn=row_data.ntn
        )
        self._open_edit_customer_dialog(temp_row)
        self._reload_dealers() # Refresh after edit

    def _on_dealer_context_menu(self, pos: QPoint) -> None:
        index = self.dealers_table_view.indexAt(pos)
        if not index.isValid():
            return
        self.dealers_table_view.selectRow(index.row())
        row_data = self.dealers_table_model._rows[index.row()]

        menu = QMenu(self)
        menu.setStyleSheet(self._directory_menu_stylesheet())
        edit_act = menu.addAction("Edit Dealer")
        copy_act = menu.addAction("Copy Contact Summary")
        menu.addSeparator()
        convert_act = menu.addAction("Convert to Customer")
        menu.addSeparator()
        delete_act = menu.addAction("Delete Dealer")

        chosen = menu.exec(self.dealers_table_view.viewport().mapToGlobal(pos))
        if chosen == edit_act:
            self._on_edit_dealer_clicked()
        elif chosen == copy_act:
            name = row_data.business_name or row_data.contact_name
            summary = (
                f"{row_data.business_name or '—'}"
                f"{(' · ' + row_data.contact_name) if row_data.contact_name else ''} | "
                f"CNIC: {row_data.cnic or '—'} | "
                f"Phone: {row_data.phone or '—'} | "
                f"NTN: {row_data.ntn or '—'} | "
                f"Address: {row_data.address or '—'}"
            )
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(summary)
            if hasattr(self, "dealers_footer_status"):
                self.dealers_footer_status.setText(f"Copied contact summary for {name}")
        elif chosen == convert_act:
            self._on_convert_dealer_clicked()
        elif chosen == delete_act:
            self._on_delete_dealer_clicked()

    def _on_convert_dealer_clicked(self) -> None:
        if getattr(self, "_party_conversion_worker", None) is not None and self._party_conversion_worker.isRunning():
            return
        selection = self.dealers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a dealer to convert.")
            return

        row_data = self.dealers_table_model._rows[selection[0].row()]
        display_name = row_data.business_name or row_data.contact_name

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Convert to Customer")
        box.setText(f"Convert dealer \"{display_name}\" to a customer?")
        box.setInformativeText(
            "• All invoices uploaded before now stay unchanged and remain dealer invoices.\n"
            "• Only invoices uploaded from now on will be treated as customer invoices.\n"
            "• The record keeps the same name, CNIC/NTN and contact details, and moves "
            "from the Dealers list to the Customers list.\n\n"
            "This is recorded in the conversion history."
        )
        convert_btn = box.addButton("Convert to Customer", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is not convert_btn:
            return

        changed_by = (
            auth_session.current_full_name()
            or auth_session.current_mobile_number()
            or "unknown"
        )
        self.dealers_convert_btn.setEnabled(False)
        self.dealers_convert_btn.setText("⏳ Converting...")
        self._party_conversion_worker = PartyConversionWorker(row_data.cnic, changed_by)
        self._party_conversion_worker.finished.connect(self._on_party_conversion_done)
        self._party_conversion_worker.error.connect(self._on_party_conversion_failed)
        self._party_conversion_worker.start()

    def _on_convert_customer_clicked(self) -> None:
        if getattr(self, "_party_conversion_worker", None) is not None and self._party_conversion_worker.isRunning():
            return
        selection = self.customers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a customer to convert.")
            return

        row_data = self.customers_table_model._rows[selection[0].row()]
        if row_data.party_type == "Dealer":
            QMessageBox.information(self, "Already a Dealer", f"{row_data.name} is already a dealer.")
            return

        # A dealer needs a business name; reuse the stored one if there is one.
        db = SessionLocal()
        try:
            existing = db.query(Customer.business_name).filter(Customer.cnic == row_data.cnic).first()
            business_name = (existing[0] if existing else "") or ""
        finally:
            db.close()

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Convert to Dealer")
        box.setText(f"Convert customer \"{row_data.name}\" to a dealer?")
        box.setInformativeText(
            "• All invoices uploaded before now stay unchanged and remain customer invoices.\n"
            "• Only invoices uploaded from now on will be treated as dealer invoices.\n"
            "• The record keeps the same name, CNIC/NTN and contact details, and moves "
            "to the Dealers list.\n\n"
            "This is recorded in the conversion history."
        )
        go_btn = box.addButton("Convert to Dealer", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is not go_btn:
            return

        if not business_name.strip():
            text, ok = QInputDialog.getText(
                self, "Business Name", "Enter the dealer's business name (required):"
            )
            business_name = (text or "").strip()
            if not ok or not business_name:
                return

        changed_by = (
            auth_session.current_full_name()
            or auth_session.current_mobile_number()
            or "unknown"
        )
        self.customers_convert_btn.setEnabled(False)
        self.customers_convert_btn.setText("⏳ Converting...")
        self._party_conversion_worker = PartyConversionWorker(
            row_data.cnic, changed_by, to_dealer=True, business_name=business_name
        )
        self._party_conversion_worker.finished.connect(self._on_party_conversion_done)
        self._party_conversion_worker.error.connect(self._on_party_conversion_failed)
        self._party_conversion_worker.start()

    def _reset_convert_button(self) -> None:
        self.dealers_convert_btn.setEnabled(True)
        self.dealers_convert_btn.setText(" Convert to Customer")
        if hasattr(self, "customers_convert_btn"):
            self.customers_convert_btn.setEnabled(True)
            self.customers_convert_btn.setText(" Convert to Dealer")

    def _on_party_conversion_done(self, result: dict) -> None:
        self._reset_convert_button()
        self._reload_dealers()
        self._reload_customers()
        if result.get("new_type") == "DEALER":
            QMessageBox.information(
                self,
                "Converted",
                f"{result.get('name', 'The customer')} is now a dealer.\n\n"
                "Earlier invoices remain customer invoices; new invoices will be dealer invoices.",
            )
        else:
            QMessageBox.information(
                self,
                "Converted",
                f"{result.get('name', 'The dealer')} is now a customer.\n\n"
                "Earlier invoices remain dealer invoices; new invoices will be customer invoices.",
            )

    def _on_party_conversion_failed(self, message: str) -> None:
        self._reset_convert_button()
        self._reload_dealers()
        QMessageBox.critical(self, "Conversion Failed", message)

    def _on_delete_dealer_clicked(self) -> None:
        selection = self.dealers_table_view.selectionModel().selectedRows()
        if not selection:
            QMessageBox.warning(self, "Selection Required", "Please select a dealer to delete.")
            return
            
        row_index = selection[0].row()
        row_data = self.dealers_table_model._rows[row_index]
        
        # Use same logic as customer deletion
        if self._check_customer_fbr_status(row_data.cnic):
            QMessageBox.critical(
                self, 
                "Deletion Prohibited", 
                f"Dealer {row_data.business_name} has records already uploaded to FBR.\n"
                "This record cannot be deleted for compliance reasons."
            )
            return
            
        reply = QMessageBox.question(
            self, 
            "Confirm Delete", 
            f"Are you sure you want to delete dealer: {row_data.business_name}?\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                cust = db.query(Customer).filter(Customer.cnic == row_data.cnic).first()
                if cust:
                    db.delete(cust)
                    db.commit()
                    QMessageBox.information(self, "Deleted", "Dealer record has been deleted.")
                    self._reload_dealers()
                else:
                    QMessageBox.warning(self, "Error", "Dealer record not found.")
            except Exception as e:
                db.rollback()
                logger.error(f"Error deleting dealer: {e}")
                QMessageBox.critical(self, "Error", f"Failed to delete dealer: {e}")
            finally:
                db.close()

    def _reload_spare_ledger(self) -> None:
        search = self.ledger_search_input.text().strip() if hasattr(self, "ledger_search_input") else ""
        txn_type_filter = self.ledger_type_combo.currentText() if hasattr(self, "ledger_type_combo") else "All"
        month_filter = self.ledger_month_combo.currentText() if hasattr(self, "ledger_month_combo") else "All Months"

        db = SessionLocal()
        data: List[SpareLedgerRow] = []
        try:
            # We fetch all rows chronologically to maintain correct running balance
            query = (
                db.query(SpareLedgerTransaction)
                .filter(
                    (SpareLedgerTransaction.description.is_(None))
                    | (~SpareLedgerTransaction.description.like("Advance Booking -%"))
                )
                .order_by(SpareLedgerTransaction.timestamp.asc())
            )
            all_rows = query.all()
            
            # Extract unique month keys for the dropdown (sorted descending)
            months = sorted(list(set(tx.month_key for tx in all_rows if tx.month_key)), reverse=True)
            if hasattr(self, "ledger_month_combo"):
                current_month = self.ledger_month_combo.currentText()
                # Block signals while updating items to avoid recursive reloads
                self.ledger_month_combo.blockSignals(True)
                # Only repopulate if the month list has changed (excluding "All Months")
                existing_months = [self.ledger_month_combo.itemText(i) for i in range(1, self.ledger_month_combo.count())]
                if months != existing_months:
                    self.ledger_month_combo.clear()
                    self.ledger_month_combo.addItem("All Months")
                    self.ledger_month_combo.addItems(months)
                    # Try to restore the previously selected month
                    idx = self.ledger_month_combo.findText(current_month)
                    if idx >= 0:
                        self.ledger_month_combo.setCurrentIndex(idx)
                    else:
                        self.ledger_month_combo.setCurrentIndex(0)
                self.ledger_month_combo.blockSignals(False)

            running_balance = 0.0
            total_credit = 0.0
            total_debit = 0.0
            
            # Brought Forward (B/F) tracking
            bf_balance = 0.0
            
            # First collect all transactions that match the filters (to calculate correct running balance)
            filtered_txns = []
            for tx in all_rows:
                amt = float(tx.amount or 0)
                credit = amt if tx.trans_type == "CREDIT" else 0.0
                debit = amt if tx.trans_type == "DEBIT" else 0.0
                
                # If we are filtering by month, anything BEFORE that month contributes to B/F
                if month_filter != "All Months" and tx.month_key < month_filter:
                    bf_balance += (credit - debit)
                
                total_credit += credit
                total_debit += debit
                running_balance += (credit - debit)
                
                # Check if this row matches all filters
                matches_search = not search or (
                    (tx.reference_number and search.lower() in tx.reference_number.lower()) or
                    (tx.description and search.lower() in tx.description.lower())
                )
                matches_type = txn_type_filter == "All" or tx.trans_type == txn_type_filter
                matches_month = month_filter == "All Months" or tx.month_key == month_filter
                
                if matches_search and matches_type and matches_month:
                    filtered_txns.append((tx, credit, debit))
            
            # Now build the temp_data with recalculated running balance for filtered transactions
            temp_data: List[SpareLedgerRow] = []
            filtered_running_balance = 0.0
            
            # Add a "Brought Forward" row if a month is selected
            if month_filter != "All Months" and not search and txn_type_filter == "All":
                # Create a virtual row for B/F
                bf_row = SpareLedgerRow(
                    id=-1, # Virtual ID
                    timestamp=None, # Will show as OPENING
                    credit=bf_balance if bf_balance > 0 else 0.0,
                    debit=abs(bf_balance) if bf_balance < 0 else 0.0,
                    balance=bf_balance,
                    reference="B/F",
                    description=f"Balance Brought Forward from previous months",
                    month_key=month_filter
                )
                # For Ascending order (oldest first), B/F must be the first row (index 0)
                temp_data.append(bf_row)
                filtered_running_balance = bf_balance
            
            for tx, credit, debit in filtered_txns:
                filtered_running_balance += (credit - debit)
                temp_data.append(
                    SpareLedgerRow(
                        id=tx.id,
                        timestamp=tx.timestamp,
                        credit=credit,
                        debit=debit,
                        balance=filtered_running_balance,
                        reference=tx.reference_number or "",
                        description=tx.description or "",
                        month_key=tx.month_key or "",
                        cash_type=tx.cash_type or "HARD_CASH",
                    )
                )

            # Use Ascending order (oldest first) as requested
            data = temp_data
            
            # Update Stat Cards based on ALL data or just the filtered view?
            if month_filter != "All Months":
                filtered_credit = sum(row.credit for row in data if row.reference != "B/F")
                filtered_debit = sum(row.debit for row in data if row.reference != "B/F")
                if hasattr(self, "ledger_total_credit_card"):
                    # We can show B/F in the credit/debit or just focus on current month's activity
                    self.ledger_total_credit_card.value_label.setText(f"{filtered_credit:,.2f}")
                    self.ledger_total_debit_card.value_label.setText(f"{filtered_debit:,.2f}")
                # Use filtered values for balance subtitle
                credit_to_check = filtered_credit
                debit_to_check = filtered_debit
            else:
                if hasattr(self, "ledger_total_credit_card"):
                    self.ledger_total_credit_card.value_label.setText(f"{total_credit:,.2f}")
                    self.ledger_total_debit_card.value_label.setText(f"{total_debit:,.2f}")
                credit_to_check = total_credit
                debit_to_check = total_debit
            
            if hasattr(self, "ledger_balance_card"):
                self.ledger_balance_card.value_label.setText(f"{running_balance:,.2f}")
                # Set the subtitle based on which is greater
                if credit_to_check > debit_to_check:
                    self.ledger_balance_card.subtitle_label.setText("Take from Ehsan Traders")
                elif debit_to_check > credit_to_check:
                    self.ledger_balance_card.subtitle_label.setText("Take from Danish Autos")
                else:
                    self.ledger_balance_card.subtitle_label.setText("")

        finally:
            db.close()

        self.ledger_table_model.update_rows(data)

    def _open_credit_summary_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Credit Summary - Spare Parts Ledger")
        dialog.setFixedWidth(450)
        
        dialog.setStyleSheet(self.invoice_submit_btn.window().styleSheet() + """
            QDialog { background-color: white; }
            QLabel { font-size: 13px; color: #2c3e50; font-weight: 500; }
        """)

        layout = QVBoxLayout(dialog)
        layout.setSpacing(20)
        layout.setContentsMargins(30, 30, 30, 30)

        # Calculate totals
        db = SessionLocal()
        total_bank = 0.0
        total_hard_cash = 0.0
        try:
            query = (
                db.query(SpareLedgerTransaction)
                .filter(
                    SpareLedgerTransaction.trans_type == "CREDIT",
                    (SpareLedgerTransaction.description.is_(None))
                    | (~SpareLedgerTransaction.description.like("Advance Booking -%"))
                )
            )
            for tx in query.all():
                amt = float(tx.amount or 0)
                if tx.cash_type == "BANK":
                    total_bank += amt
                else:
                    total_hard_cash += amt
        finally:
            db.close()

        # Create summary cards
        def create_summary_card(title: str, value: float, color: str) -> QFrame:
            card = QFrame()
            card.setObjectName("formGroup")
            card.setMinimumHeight(100)
            card.setStyleSheet(f"""
                QFrame#formGroup {{
                    border-top: 4px solid {color};
                    background-color: white;
                    border: 1px solid #dee2e6;
                    border-radius: 8px;
                }}
            """)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(20, 15, 20, 15)
            card_layout.setSpacing(5)
            title_lbl = QLabel(title)
            title_lbl.setStyleSheet("color: #7f8c8d; font-size: 12px; font-weight: bold;")
            val_lbl = QLabel(f"Rs. {value:,.2f}")
            val_lbl.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: bold;")
            card_layout.addWidget(title_lbl)
            card_layout.addWidget(val_lbl)
            card_layout.addStretch(1)
            return card

        # Add cards to layout
        layout.addWidget(create_summary_card("Total Cash Received through Bank", total_bank, "#2ecc71"))
        layout.addWidget(create_summary_card("Total Cash Received through Hard Cash", total_hard_cash, "#3498db"))

        # Add close button
        close_btn = QPushButton("Close")
        close_btn.setObjectName("primaryButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)

        dialog.exec()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        from app.qt_ui.brand_mark import push_taskbar_icon
        push_taskbar_icon(self)

    def closeEvent(self, event) -> None:
        """Confirm, then stop background services."""
        if not getattr(self, "_exit_confirmed", False):
            answer = QMessageBox.question(
                self,
                "Exit",
                "Are you sure you want to exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._exit_confirmed = True
        try:
            logger.info("Application shutting down. Stopping background services...")
            try:
                if getattr(self, "_settings_subscription_token", None):
                    settings_service.unsubscribe(self._settings_subscription_token)
            except Exception:
                pass
            form_capture_service.stop_capture_session()
            
            # Cleanup DB connections
            close_all_db_connections()
            
            # Stop SMS scheduler
            from app.services.sms_service import sms_service
            sms_service.stop_scheduler()
            try:
                if getattr(self, "_sync_service", None):
                    self._sync_service.stop()
            except Exception as e:
                logger.error(f"Failed to stop background sync service: {e}", exc_info=True)
                
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")
        event.accept()


class SalesRow:
    def __init__(
        self,
        date_value,
        invoice_number: str,
        fbr_invoice_number: str,
        buyer: str,
        chassis: str,
        engine: str,
        total: float,
        status: str,
    ) -> None:
        self.date_value = date_value
        self.invoice_number = invoice_number
        self.fbr_invoice_number = fbr_invoice_number
        self.buyer = buyer
        self.chassis = chassis
        self.engine = engine
        self.total = total
        self.status = status


class InventoryRow:
    def __init__(
        self,
        chassis: str,
        engine: str,
        model: str,
        color: str,
        status: str,
    ) -> None:
        self.chassis = chassis
        self.engine = engine
        self.model = model
        self.color = color
        self.status = status


class CustomerRow:
    def __init__(
        self,
        name: str,
        father_name: str,
        cnic: str,
        phone: str,
        address: str,
        ntn: str,
        party_type: str = "",
    ) -> None:
        self.name = name
        self.father_name = father_name
        self.cnic = cnic
        self.phone = phone
        self.address = address
        self.ntn = ntn
        self.party_type = party_type


class DealerRow:
    def __init__(
        self,
        business_name: str,
        contact_name: str,
        cnic: str,
        phone: str,
        address: str,
        ntn: str,
    ) -> None:
        self.business_name = business_name
        self.contact_name = contact_name
        self.cnic = cnic
        self.phone = phone
        self.address = address
        self.ntn = ntn


class AdvanceBookingRow:
    def __init__(
        self,
        booking_number: str,
        created_at: dt.datetime | None,
        customer_name: str,
        motorcycle_model: str,
        color: str,
        total_price: float,
        advance_paid: float,
        balance_amount: float,
        delivery_paid: float,
        status: str,
        delivered_at: dt.datetime | None = None,
    ) -> None:
        self.booking_number = booking_number
        self.created_at = created_at
        self.delivered_at = delivered_at
        self.customer_name = customer_name
        self.motorcycle_model = motorcycle_model
        self.color = color
        self.total_price = total_price
        self.advance_paid = advance_paid
        self.balance_amount = balance_amount
        self.delivery_paid = delivery_paid
        self.status = status


class SpareLedgerRow:
    def __init__(
        self,
        id: int,
        timestamp,
        credit: float,
        debit: float,
        balance: float,
        reference: str,
        description: str,
        month_key: str,
        cash_type: str = "HARD_CASH",
    ) -> None:
        self.id = id
        self.timestamp = timestamp
        self.credit = credit
        self.debit = debit
        self.balance = balance
        self.reference = reference
        self.description = description
        self.month_key = month_key
        self.cash_type = cash_type


class SpareLedgerReportRow:
    def __init__(
        self,
        month_key: str,
        bf: float,
        bank_credit: float,
        hard_cash_credit: float,
        bank_debit: float,
        hard_cash_debit: float,
        balance: float,
    ) -> None:
        self.month_key = month_key
        self.bf = bf
        self.bank_credit = bank_credit
        self.hard_cash_credit = hard_cash_credit
        self.bank_debit = bank_debit
        self.hard_cash_debit = hard_cash_debit
        self.balance = balance


class InvoiceRow:
    def __init__(
        self,
        date_value,
        invoice_number: str,
        buyer: str,
        total: float,
        payment_mode: str,
        status: str,
    ) -> None:
        self.date_value = date_value
        self.invoice_number = invoice_number
        self.buyer = buyer
        self.total = total
        self.payment_mode = payment_mode
        self.status = status


class SalesTableModel(QAbstractTableModel):
    headers = ["Date", "Invoice #", "FBR Invoice #", "Buyer", "Chassis", "Engine", "Total", "FBR Status"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[SalesRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.date_value.strftime("%Y-%m-%d %H:%M") if row.date_value else ""
            if col == 1:
                return row.invoice_number
            if col == 2:
                return row.fbr_invoice_number or "Not Synced"
            if col == 3:
                return row.buyer
            if col == 4:
                return row.chassis
            if col == 5:
                return row.engine
            if col == 6:
                return f"{row.total:,.2f}"
            if col == 7:
                return row.status

        # EditRole carries the raw, unformatted value for columns whose
        # display text wouldn't sort correctly as text (e.g. "9.00" vs
        # "10.00" lexicographically) - the proxy model is configured
        # (setSortRole) to sort by this instead of the formatted string.
        # Falls through to the same value as DisplayRole for every other
        # column, so plain text columns still sort correctly too.
        if role == Qt.ItemDataRole.EditRole:
            if col == 0:
                return row.date_value
            if col == 6:
                return row.total
            return self.data(index, Qt.ItemDataRole.DisplayRole)

        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 7:
                if row.status == "Synced":
                    return Qt.GlobalColor.darkGreen
                if row.status == "Failed":
                    return Qt.GlobalColor.red
                if row.status == "Pending":
                    return Qt.GlobalColor.darkYellow

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 6: # Total column
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            if col in (0, 1, 2, 7): # Center alignment for some columns
                return Qt.AlignmentFlag.AlignCenter

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[SalesRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class InventoryTableModel(QAbstractTableModel):
    headers = ["Chassis", "Engine", "Model", "Color", "Status"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[InventoryRow] = []
        self._sort_col: int | None = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    @staticmethod
    def _status_label(status: str) -> str:
        if status == "IN_STOCK":
            return "In Stock"
        if status == "SOLD":
            return "Sold"
        return status or "—"

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.chassis
            if col == 1:
                return row.engine
            if col == 2:
                return row.model or "—"
            if col == 3:
                return (row.color or "—").upper() if row.color else "—"
            if col == 4:
                return self._status_label(row.status)

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 4:
                return f"Stock status: {self._status_label(row.status)}"
            return self.data(index, Qt.ItemDataRole.DisplayRole)

        if role == Qt.ItemDataRole.FontRole:
            from PyQt6.QtGui import QFont
            if col in (0, 4):
                f = QFont()
                f.setWeight(QFont.Weight.DemiBold)
                return f

        if role == Qt.ItemDataRole.ForegroundRole:
            from PyQt6.QtGui import QColor
            if col == 0:
                return QColor("#122033")
            if col == 4:
                if row.status == "IN_STOCK":
                    return QColor("#1e7e4c")
                if row.status == "SOLD":
                    return QColor("#b45309")
                return QColor("#64748b")
            return QColor("#334155")

        if role == Qt.ItemDataRole.BackgroundRole:
            from PyQt6.QtGui import QColor
            if col == 4:
                if row.status == "IN_STOCK":
                    return QColor("#eef8f2")
                if row.status == "SOLD":
                    return QColor("#fbf6ea")

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 4:
                return Qt.AlignmentFlag.AlignCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.headers):
            if role == Qt.ItemDataRole.DisplayRole:
                return self.headers[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                if section == 4:
                    return Qt.AlignmentFlag.AlignCenter
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return super().headerData(section, orientation, role)

    def _sort_key(self, row: InventoryRow, col: int):
        if col == 4:
            return self._status_label(row.status).lower()
        values = [
            row.chassis or "",
            row.engine or "",
            row.model or "",
            row.color or "",
            row.status or "",
        ]
        return values[col].lower() if 0 <= col < len(values) else ""

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        self._rows.sort(
            key=lambda r: self._sort_key(r, column),
            reverse=(order == Qt.SortOrder.DescendingOrder),
        )
        self.layoutChanged.emit()

    def update_rows(self, rows: List[InventoryRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        if self._sort_col is not None:
            self._rows.sort(
                key=lambda r: self._sort_key(r, self._sort_col),
                reverse=(self._sort_order == Qt.SortOrder.DescendingOrder),
            )
        self.endResetModel()


class CustomersTableModel(QAbstractTableModel):
    headers = ["Name", "Father Name", "CNIC", "Phone", "Address", "NTN", "Type"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[CustomerRow] = []
        self._sort_col: int | None = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.name
            if col == 1:
                return row.father_name or "—"
            if col == 2:
                return row.cnic or "—"
            if col == 3:
                return row.phone or "—"
            if col == 4:
                return row.address or "—"
            if col == 5:
                return row.ntn or "—"
            if col == 6:
                return row.party_type or "Customer"

        if role == Qt.ItemDataRole.ToolTipRole:
            return self.data(index, Qt.ItemDataRole.DisplayRole)

        if role == Qt.ItemDataRole.FontRole:
            from PyQt6.QtGui import QFont
            if col in (0, 6):
                f = QFont()
                f.setWeight(QFont.Weight.DemiBold)
                return f

        if role == Qt.ItemDataRole.ForegroundRole:
            from PyQt6.QtGui import QColor
            if col == 0:
                return QColor("#122033")
            if col == 6:
                party = (row.party_type or "").lower()
                if "dealer" in party:
                    return QColor("#5b3d8c")
                if "converted" in party:
                    return QColor("#8a6d3b")
                return QColor("#1e7e4c")
            return QColor("#334155")

        if role == Qt.ItemDataRole.BackgroundRole:
            from PyQt6.QtGui import QColor
            if col == 6:
                party = (row.party_type or "").lower()
                if "dealer" in party:
                    return QColor("#f3eef9")
                if "converted" in party:
                    return QColor("#fbf6ea")
                return QColor("#eef8f2")

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 6:
                return Qt.AlignmentFlag.AlignCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.headers):
            if role == Qt.ItemDataRole.DisplayRole:
                return self.headers[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                if section == 6:
                    return Qt.AlignmentFlag.AlignCenter
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return super().headerData(section, orientation, role)

    def _sort_key(self, row: CustomerRow, col: int):
        values = [
            row.name or "",
            row.father_name or "",
            row.cnic or "",
            row.phone or "",
            row.address or "",
            row.ntn or "",
            row.party_type or "",
        ]
        return values[col].lower() if 0 <= col < len(values) else ""

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        self._rows.sort(
            key=lambda r: self._sort_key(r, column),
            reverse=(order == Qt.SortOrder.DescendingOrder),
        )
        self.layoutChanged.emit()

    def update_rows(self, rows: List[CustomerRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        if self._sort_col is not None:
            self._rows.sort(
                key=lambda r: self._sort_key(r, self._sort_col),
                reverse=(self._sort_order == Qt.SortOrder.DescendingOrder),
            )
        self.endResetModel()


class DealersTableModel(QAbstractTableModel):
    headers = ["Business", "Contact", "CNIC", "Phone", "Address", "NTN"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[DealerRow] = []
        self._sort_col: int | None = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.business_name or "—"
            if col == 1:
                return row.contact_name or "—"
            if col == 2:
                return row.cnic or "—"
            if col == 3:
                return row.phone or "—"
            if col == 4:
                return row.address or "—"
            if col == 5:
                return row.ntn or "—"

        if role == Qt.ItemDataRole.ToolTipRole:
            return self.data(index, Qt.ItemDataRole.DisplayRole)

        if role == Qt.ItemDataRole.FontRole:
            from PyQt6.QtGui import QFont
            if col == 0:
                f = QFont()
                f.setWeight(QFont.Weight.DemiBold)
                return f

        if role == Qt.ItemDataRole.ForegroundRole:
            from PyQt6.QtGui import QColor
            if col == 0:
                return QColor("#122033")
            return QColor("#334155")

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.headers):
            if role == Qt.ItemDataRole.DisplayRole:
                return self.headers[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return super().headerData(section, orientation, role)

    def _sort_key(self, row: DealerRow, col: int):
        values = [
            row.business_name or "",
            row.contact_name or "",
            row.cnic or "",
            row.phone or "",
            row.address or "",
            row.ntn or "",
        ]
        return values[col].lower() if 0 <= col < len(values) else ""

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        self._rows.sort(
            key=lambda r: self._sort_key(r, column),
            reverse=(order == Qt.SortOrder.DescendingOrder),
        )
        self.layoutChanged.emit()

    def update_rows(self, rows: List[DealerRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        if self._sort_col is not None:
            self._rows.sort(
                key=lambda r: self._sort_key(r, self._sort_col),
                reverse=(self._sort_order == Qt.SortOrder.DescendingOrder),
            )
        self.endResetModel()


class AdvanceBookingsTableModel(QAbstractTableModel):
    headers = ["Booking #", "Booked At", "Delivered At", "Customer", "Model", "Color", "Total", "Advance", "Delivery Paid", "Balance", "Status"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[AdvanceBookingRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.booking_number
            if col == 1:
                return row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else ""
            if col == 2:
                return row.delivered_at.strftime("%Y-%m-%d %H:%M") if row.delivered_at else ""
            if col == 3:
                return row.customer_name
            if col == 4:
                return row.motorcycle_model
            if col == 5:
                return row.color
            if col == 6:
                return f"{row.total_price:,.0f}"
            if col == 7:
                return f"{row.advance_paid:,.0f}"
            if col == 8:
                return f"{row.delivery_paid:,.0f}"
            if col == 9:
                return f"{row.balance_amount:,.0f}"
            if col == 10:
                return row.status

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (6, 7, 8, 9):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignCenter

        if role == Qt.ItemDataRole.ForegroundRole and col == 10:
            if (row.status or "").upper() == "ACTIVE":
                return Qt.GlobalColor.darkGreen
            return Qt.GlobalColor.darkYellow

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[AdvanceBookingRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class QuotationRow:
    def __init__(
        self,
        quotation_number: str,
        created_at: dt.datetime,
        customer_name: str,
        customer_phone: str,
        item_count: int,
        subtotal: float,
        discount_amount: float,
        total_amount: float,
        status: str,
    ) -> None:
        self.quotation_number = quotation_number
        self.created_at = created_at
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        self.item_count = item_count
        self.subtotal = subtotal
        self.discount_amount = discount_amount
        self.total_amount = total_amount
        self.status = status


class QuotationsTableModel(QAbstractTableModel):
    headers = ["Quotation #", "Date", "Customer", "Phone", "Items", "Subtotal", "Discount", "Total", "Status"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[QuotationRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.quotation_number
            if col == 1:
                return row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else ""
            if col == 2:
                return row.customer_name
            if col == 3:
                return row.customer_phone
            if col == 4:
                return str(row.item_count)
            if col == 5:
                return f"{row.subtotal:,.0f}"
            if col == 6:
                return f"{row.discount_amount:,.0f}"
            if col == 7:
                return f"{row.total_amount:,.0f}"
            if col == 8:
                return row.status

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (4, 5, 6, 7):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignCenter

        if role == Qt.ItemDataRole.ForegroundRole and col == 8:
            if (row.status or "").upper() == "PENDING":
                return Qt.GlobalColor.darkGreen
            return Qt.GlobalColor.darkYellow

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[QuotationRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class PriceRow:
    def __init__(
        self,
        id: int,
        model: str,
        color: str,
        base_price: float,
        tax: float,
        levy: float,
        total: float,
        effective_date: dt.datetime,
    ) -> None:
        self.id = id
        self.model = model
        self.color = color
        self.base_price = base_price
        self.tax = tax
        self.levy = levy
        self.total = total
        self.effective_date = effective_date


class PricesTableModel(QAbstractTableModel):
    headers = ["Model Name", "Color", "Base Price", "Sales Tax", "Further Tax", "Total Price", "Effective Date"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[PriceRow] = []
        self._sort_col: int | None = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.model
            if col == 1:
                return row.color or "—"
            if col == 2:
                return f"{row.base_price:,.2f}"
            if col == 3:
                return f"{row.tax:,.2f}"
            if col == 4:
                return f"{row.levy:,.2f}"
            if col == 5:
                return f"{row.total:,.2f}"
            if col == 6:
                return row.effective_date.strftime("%Y-%m-%d") if row.effective_date else "N/A"

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 5:
                return (
                    f"{row.model}\n"
                    f"Base Price: Rs. {row.base_price:,.2f}\n"
                    f"Sales Tax: Rs. {row.tax:,.2f}\n"
                    f"Further Tax: Rs. {row.levy:,.2f}\n"
                    f"Total Price: Rs. {row.total:,.2f}"
                )
            return self.data(index, Qt.ItemDataRole.DisplayRole)

        if role == Qt.ItemDataRole.FontRole:
            from PyQt6.QtGui import QFont
            if col == 0:
                f = QFont()
                f.setWeight(QFont.Weight.DemiBold)
                return f
            if col == 5:
                f = QFont()
                f.setBold(True)
                return f

        if role == Qt.ItemDataRole.ForegroundRole:
            from PyQt6.QtGui import QColor
            if col in (0, 5):
                return QColor("#122033")
            if col == 1:
                return QColor("#475569")
            if col in (2, 3, 4):
                return QColor("#334155")
            if col == 6:
                return QColor("#64748b")

        if role == Qt.ItemDataRole.BackgroundRole:
            from PyQt6.QtGui import QColor
            if col == 5:
                return QColor("#fbf8f2")

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (2, 3, 4, 5):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            if col == 6:
                return Qt.AlignmentFlag.AlignCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.headers):
            if role == Qt.ItemDataRole.DisplayRole:
                return self.headers[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                if section in (2, 3, 4, 5):
                    return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                if section == 6:
                    return Qt.AlignmentFlag.AlignCenter
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return super().headerData(section, orientation, role)

    def _sort_key(self, row: PriceRow, col: int):
        if col == 0:
            return (row.model or "").lower()
        if col == 1:
            return (row.color or "").lower()
        if col == 2:
            return float(row.base_price or 0.0)
        if col == 3:
            return float(row.tax or 0.0)
        if col == 4:
            return float(row.levy or 0.0)
        if col == 5:
            return float(row.total or 0.0)
        if col == 6:
            return row.effective_date or dt.datetime.min
        return row.id

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        self._rows.sort(
            key=lambda r: self._sort_key(r, column),
            reverse=(order == Qt.SortOrder.DescendingOrder),
        )
        self.layoutChanged.emit()

    def update_rows(self, rows: List[PriceRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        if self._sort_col is not None:
            self._rows.sort(
                key=lambda r: self._sort_key(r, self._sort_col),
                reverse=(self._sort_order == Qt.SortOrder.DescendingOrder),
            )
        self.endResetModel()


class PriceImportPreviewDialog(QDialog):
    """Shows every row parsed from the chosen Excel file before anything is
    written to the database - rows that fail validation (missing model,
    non-numeric/negative price, etc.) are shown greyed out with the reason,
    and excluded from the count of what will actually be imported. Only the
    rows that pass are committed via price_service.import_prices, which
    reuses the exact same add_price() path (and active-company stamping)
    as manually entering a price."""
    def __init__(self, parsed_rows: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Prices - Preview")
        self.setMinimumSize(700, 500)
        self._parsed_rows = parsed_rows
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        valid_count = sum(1 for r in self._parsed_rows if not r["error"])
        invalid_count = len(self._parsed_rows) - valid_count
        summary = QLabel(
            f"{len(self._parsed_rows)} row(s) found in file - "
            f"{valid_count} ready to import, {invalid_count} will be skipped (see reasons below)."
        )
        summary.setWordWrap(True)
        summary.setStyleSheet("font-weight: bold; padding: 8px;")
        layout.addWidget(summary)

        table = QTableWidget()
        headers = ["Model", "Color", "Base Price", "Tax", "Levy", "Total", "Status"]
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setRowCount(len(self._parsed_rows))
        for row, rec in enumerate(self._parsed_rows):
            values = [
                rec["model"] or "", rec["color"] or "",
                "" if rec["base_price"] is None else rec["base_price"],
                "" if rec["tax"] is None else rec["tax"],
                "" if rec["levy"] is None else rec["levy"],
                "" if rec["total"] is None else rec["total"],
                rec["error"] or "OK",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if rec["error"]:
                    item.setForeground(Qt.GlobalColor.gray)
                table.setItem(row, col, item)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)

        self.import_btn = QPushButton(f"Import {valid_count} Valid Row(s)")
        self.import_btn.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 8px 20px; border-radius: 4px;")
        self.import_btn.setEnabled(valid_count > 0)
        self.import_btn.clicked.connect(self._on_import)
        button_row.addWidget(self.import_btn)
        layout.addLayout(button_row)

    def _on_import(self):
        result = price_service.import_prices(self._parsed_rows)
        message = f"Imported {result['imported']} price(s)."
        if result["failed"]:
            message += f"\n\n{len(result['failed'])} failed during import:\n" + "\n".join(result["failed"][:20])
        QMessageBox.information(self, "Import Complete", message)
        self.accept()


class SpareLedgerTableModel(QAbstractTableModel):
    headers = ["Date/Time", "Source", "Reference", "Description", "Credit (In)", "SP Order", "Balance", "Month"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[SpareLedgerRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.timestamp.strftime("%Y-%m-%d %H:%M") if row.timestamp else "OPENING"
            if col == 1:
                if row.debit > 0:
                    return "SP Order"
                return "Hard Cash" if row.cash_type == "HARD_CASH" else "Bank"
            if col == 2:
                return row.reference
            if col == 3:
                return row.description
            if col == 4:
                return f"{row.credit:,.2f}" if row.credit > 0 else ""
            if col == 5:
                return f"{row.debit:,.2f}" if row.debit > 0 else ""
            if col == 6:
                return f"{row.balance:,.2f}"
            if col == 7:
                return row.month_key
        
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 4 and row.credit > 0:
                return Qt.GlobalColor.darkGreen
            if col == 5 and row.debit > 0:
                return Qt.GlobalColor.red
                
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[SpareLedgerRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class SpareLedgerReportTableModel(QAbstractTableModel):
    headers = [
        "Date", "Previous Month Balance", 
        "Bank Credit", "Cash Credit", 
        "SP Order", 
        "Monthly Balance"
    ]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[SpareLedgerReportRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                # Format month_key (YYYY-MM) to Date (05-MM-YY)
                try:
                    year, month = row.month_key.split("-")
                    return f"05-{month}-{year[2:]}"
                except:
                    return row.month_key
            if col == 1:
                return f"{row.bf:,.2f}"
            if col == 2:
                return f"{row.bank_credit:,.2f}"
            if col == 3:
                return f"{row.hard_cash_credit:,.2f}"
            if col == 4:
                return f"{row.bank_debit + row.hard_cash_debit:,.2f}"
            if col == 5:
                return f"{row.balance:,.2f}"
        
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col > 0:
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 6: # Monthly Balance
                if row.balance < 0:
                    return Qt.GlobalColor.red
                elif row.balance > 0:
                    return Qt.GlobalColor.darkGreen
                
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[SpareLedgerReportRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class InvoiceTableModel(QAbstractTableModel):
    headers = ["Date", "Invoice #", "Buyer", "Total", "Payment", "Status"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[InvoiceRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0 and row.date_value is not None:
                return row.date_value.strftime("%Y-%m-%d %H:%M")
            if col == 1:
                return row.invoice_number
            if col == 2:
                return row.buyer
            if col == 3:
                return f"{row.total:,.2f}"
            if col == 4:
                return row.payment_mode
            if col == 5:
                return row.status
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[InvoiceRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class CampaignsTableModel(QAbstractTableModel):
    headers = ["Date", "Campaign Name", "Channel", "Status", "Sent", "Failed", "Total", "Error Message"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[CampaignRow] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return len(self.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else ""
            if col == 1:
                return row.name
            if col == 2:
                return getattr(row, 'channel', 'SMS')
            if col == 3:
                return row.status
            if col == 4:
                return str(row.sent)
            if col == 5:
                return str(row.failed)
            if col == 6:
                return str(row.total)
            if col == 7:
                return row.error_message or ""
        
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 7:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignCenter
            
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 3: # Status column
                if row.status == "COMPLETED":
                    return Qt.GlobalColor.darkGreen
                if row.status == "RUNNING":
                    return Qt.GlobalColor.blue
                if row.status == "FAILED":
                    return Qt.GlobalColor.red
            if col == 7: # Error Message column
                return Qt.GlobalColor.red
                    
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def update_rows(self, rows: List[CampaignRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
