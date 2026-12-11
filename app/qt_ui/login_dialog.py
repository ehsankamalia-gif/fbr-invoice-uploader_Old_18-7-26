"""Desktop login gate, shown once at startup (app/qt_main.py) before
MainWindow is ever constructed. Entirely desktop-owned: no Django imports,
no shared code with the customer portal's authentication."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, QRect
from PyQt6.QtGui import QAction, QColor, QFont, QPainter
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QWidget, QSizePolicy,
)

from app.services import staff_account_service
from app.services.auth_session import auth_session
from app.services.settings_service import settings_service


_DIALOG_STYLE = """
    QDialog { background-color: #f4f7fb; }
    QWidget#loginBody { background-color: #f4f7fb; }
    QLabel { color: #1c2b3a; background: transparent; }
    QLabel#fieldLabel { color: #5c6b7a; font-size: 13px; font-weight: 600; }
    QLabel#formTitle { font-size: 26px; font-weight: 700; color: #122033; }
    QLabel#formLead { color: #5c6b7a; font-size: 13px; }
    QLineEdit {
        padding: 12px 14px;
        border: 1px solid #d5deea;
        border-radius: 10px;
        background-color: #ffffff;
        color: #122033;
        font-size: 15px;
        min-height: 22px;
        selection-background-color: #1f4068;
        selection-color: #ffffff;
    }
    QLineEdit:focus { border: 1px solid #1f4068; background-color: #ffffff; }
    QPushButton#primary {
        background-color: #1f4068;
        color: #ffffff;
        border: none;
        border-radius: 10px;
        padding: 12px 18px;
        font-size: 15px;
        font-weight: 600;
        min-height: 22px;
    }
    QPushButton#primary:hover { background-color: #17324f; }
    QPushButton#primary:pressed { background-color: #12263c; }
    QPushButton#primary:disabled { background-color: #9aabbd; color: #f4f7fb; }
    QPushButton#link {
        background-color: transparent;
        color: #1f4068;
        border: none;
        padding: 4px 2px;
        font-size: 13px;
        font-weight: 600;
    }
    QPushButton#link:hover { color: #17324f; }
"""


class _Nameplate(QWidget):
    """The one strong part of the login window: the shop name on a dark panel."""

    def __init__(self, headline: str, detail: str, parent=None):
        super().__init__(parent)
        self._headline = headline
        self._detail = detail
        self.setMinimumWidth(248)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(268, 460)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#122033"))
        painter.fillRect(0, 0, 5, self.height(), QColor("#c4a36a"))

        painter.setPen(QColor("#f6f1e7"))
        title = QFont("Georgia", 26)
        title.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title)
        painter.drawText(QRect(28, 56, self.width() - 44, 90), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self._headline)

        painter.setPen(QColor("#c5d0dc"))
        body = QFont("Segoe UI", 11)
        painter.setFont(body)
        painter.drawText(QRect(28, 168, self.width() - 48, 120), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self._detail)

        painter.setPen(QColor("#8ea0b5"))
        foot = QFont("Segoe UI", 9)
        painter.setFont(foot)
        painter.drawText(QRect(28, self.height() - 48, self.width() - 48, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "FBR invoice desk")
        painter.end()


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("fieldLabel")
    return label


def _mount_shell(dialog: QDialog, headline: str, detail: str) -> QVBoxLayout:
    dialog.setStyleSheet(_DIALOG_STYLE)
    root = QHBoxLayout(dialog)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)
    root.addWidget(_Nameplate(headline, detail))
    body = QWidget()
    body.setObjectName("loginBody")
    form = QVBoxLayout(body)
    form.setContentsMargins(40, 40, 40, 32)
    form.setSpacing(10)
    root.addWidget(body, 1)
    return form


class LoginDialog(QDialog):
    """Mobile-number + password login for a desktop Staff/Admin account.
    On success, populates auth_session and accept()s; the caller
    (app/qt_main.py) proceeds to build MainWindow only after accept()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ehsan Trader FBR System - Login")
        from app.qt_ui.brand_mark import application_icon
        self.setWindowIcon(application_icon())
        self.setMinimumSize(720, 460)
        self.resize(760, 500)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._init_ui()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from app.qt_ui.brand_mark import push_taskbar_icon
        push_taskbar_icon(self)

    def _init_ui(self):
        layout = _mount_shell(
            self,
            "Ehsan Trader",
            "Sign in with the mobile number registered for this shop.",
        )

        title = QLabel("Sign in")
        title.setObjectName("formTitle")
        layout.addWidget(title)

        subtitle = QLabel("Use your company mobile number and password.")
        subtitle.setObjectName("formLead")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addSpacing(8)

        layout.addWidget(_field_label("Mobile number"))
        self.mobile_input = QLineEdit()
        self.mobile_input.setPlaceholderText("03021234567")
        self.mobile_input.setMaxLength(11)
        self.mobile_input.textChanged.connect(self._format_mobile_input)
        layout.addWidget(self.mobile_input)

        layout.addWidget(_field_label("Password"))
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText("Enter your password")
        self.password_input.returnPressed.connect(self._on_login)
        self._password_visible = False
        reveal = QAction("Show", self.password_input)
        reveal.triggered.connect(self._toggle_password)
        self.password_input.addAction(reveal, QLineEdit.ActionPosition.TrailingPosition)
        layout.addWidget(self.password_input)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #b42318; font-size: 13px; background: transparent;")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        self.login_btn = QPushButton("Sign in")
        self.login_btn.setObjectName("primary")
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_btn.clicked.connect(self._on_login)
        layout.addWidget(self.login_btn)

        links = QHBoxLayout()
        forgot_btn = QPushButton("Forgot password")
        forgot_btn.setObjectName("link")
        forgot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        forgot_btn.clicked.connect(self._on_forgot_password)
        links.addWidget(forgot_btn)
        links.addStretch(1)
        exit_btn = QPushButton("Exit")
        exit_btn.setObjectName("link")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        links.addWidget(exit_btn)
        layout.addLayout(links)
        layout.addStretch(1)
        self.mobile_input.setFocus()

    def _toggle_password(self) -> None:
        self._password_visible = not self._password_visible
        self.password_input.setEchoMode(
            QLineEdit.EchoMode.Normal if self._password_visible else QLineEdit.EchoMode.Password
        )
        action = self.password_input.actions()[-1]
        action.setText("Hide" if self._password_visible else "Show")

    def _format_mobile_input(self, text: str) -> None:
        digits = "".join(c for c in text if c.isdigit())[:11]
        if digits != text:
            self.mobile_input.blockSignals(True)
            self.mobile_input.setText(digits)
            self.mobile_input.blockSignals(False)
        if len(digits) == 11:
            self.password_input.setFocus()

    def _on_login(self):
        mobile = self.mobile_input.text().strip()
        password = self.password_input.text()
        self.error_label.setText("")

        if not mobile or not password:
            self.error_label.setText("Enter both mobile number and password.")
            return

        try:
            result = staff_account_service.authenticate(mobile, password)
        except Exception as e:
            self.error_label.setText(f"Login failed: {e}")
            return

        if not result:
            self.error_label.setText("Invalid mobile number or password, or the account is inactive.")
            return

        auth_session.login(
            staff_id=result["staff_id"],
            role=result["role"],
            full_name=result["full_name"],
            mobile_number=result["mobile_number"],
            permissions=result["permissions"],
        )
        self.accept()

    def _on_forgot_password(self):
        dialog = ForgotPasswordDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.reset_mobile_number:
            self.mobile_input.setText(dialog.reset_mobile_number)
            self.password_input.clear()
            self.password_input.setFocus()
            self.error_label.setStyleSheet("color: #0f6b45; font-size: 13px; background: transparent;")
            self.error_label.setText("Password reset. Sign in with your new password.")


class ForgotPasswordDialog(QDialog):
    """Recovery for someone who cannot log in because they forgot their
    password: mobile number -> OTP sent and verified -> set a new password.

    A thin UI shell around app/services/staff_account_service.py's
    request_password_reset_otp / verify_password_reset_otp /
    reset_password_with_verified_otp - the actual security logic (expiry,
    attempt limits) lives there, not here, so it holds even if this dialog
    is bypassed.

    On success, self.reset_mobile_number is set so LoginDialog can prefill
    the mobile field - mirrors FirstRunWizard's created_account convenience."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Forgot Password")
        self.setMinimumSize(720, 480)
        self.resize(760, 520)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.reset_mobile_number: str | None = None
        self._mobile = ""
        self._selected_account: dict | None = None
        self._otp_seconds_remaining = 0
        self._otp_countdown_timer = QTimer(self)
        self._otp_countdown_timer.setInterval(1000)
        self._otp_countdown_timer.timeout.connect(self._tick_otp_countdown)
        self._init_ui()

    def _init_ui(self):
        layout = _mount_shell(
            self,
            "Reset access",
            "We will text a code to the mobile number on the account.",
        )

        title = QLabel("Reset your password")
        title.setObjectName("formTitle")
        layout.addWidget(title)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        self.stack.addWidget(self._build_mobile_page())
        self.stack.addWidget(self._build_otp_page())
        self.stack.addWidget(self._build_new_password_page())

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #b42318; font-size: 13px; background: transparent;")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("link")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        layout.addWidget(cancel_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)

    def reject(self):
        self._stop_otp_countdown()
        super().reject()

    # --- Step 1: mobile number -> find matching company accounts --------
    def _build_mobile_page(self) -> QWidget:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(10)

        lead = QLabel("Enter your registered mobile number. We'll text you a verification code.")
        lead.setObjectName("formLead")
        lead.setWordWrap(True)
        pl.addWidget(lead)
        self.fp_mobile_input = QLineEdit()
        self.fp_mobile_input.setPlaceholderText("03021234567")
        self.fp_mobile_input.setMaxLength(11)
        self.fp_mobile_input.textChanged.connect(self._format_fp_mobile_input)
        pl.addWidget(self.fp_mobile_input)

        self.fp_continue_btn = QPushButton("Continue")
        self.fp_continue_btn.setObjectName("primary")
        self.fp_continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fp_continue_btn.clicked.connect(self._on_mobile_continue)
        pl.addWidget(self.fp_continue_btn)
        pl.addStretch(1)
        return page

    def _format_fp_mobile_input(self, text: str) -> None:
        digits = "".join(c for c in text if c.isdigit())[:11]
        if digits != text:
            self.fp_mobile_input.blockSignals(True)
            self.fp_mobile_input.setText(digits)
            self.fp_mobile_input.blockSignals(False)

    def _on_mobile_continue(self):
        self.error_label.setText("")
        mobile = self.fp_mobile_input.text().strip()
        if len(mobile) != 11:
            self.error_label.setText("Enter a valid 11-digit mobile number.")
            return
        self._mobile = mobile
        self._send_otp()

    # --- Send the OTP ------------------------------------------------------
    def _send_otp(self) -> None:
        self.error_label.setText("")
        self.fp_continue_btn.setEnabled(False)
        try:
            from PyQt6.QtWidgets import QApplication
            QApplication.processEvents()
            staff_account_service.request_password_reset_otp(self._mobile)
            self.fp_sent_to_label.setText(f"A verification code was sent to {self._mobile}.")
            self.fp_otp_input.clear()
            self.fp_verify_btn.setEnabled(True)
            self._start_otp_countdown()
            self.fp_otp_input.setFocus()
            self.stack.setCurrentIndex(1)
        except ValueError as ve:
            self.error_label.setText(str(ve))
        except Exception as e:
            self.error_label.setText(f"Could not send code: {e}")
        finally:
            self.fp_continue_btn.setEnabled(True)

    # --- OTP expiry countdown ---------------------------------------------
    def _start_otp_countdown(self) -> None:
        self._otp_seconds_remaining = staff_account_service.OTP_EXPIRY_MINUTES * 60
        self._update_otp_countdown_label()
        self._otp_countdown_timer.start()

    def _stop_otp_countdown(self) -> None:
        self._otp_countdown_timer.stop()

    def _tick_otp_countdown(self) -> None:
        self._otp_seconds_remaining -= 1
        self._update_otp_countdown_label()
        if self._otp_seconds_remaining <= 0:
            self._stop_otp_countdown()
            self.fp_verify_btn.setEnabled(False)

    def _update_otp_countdown_label(self) -> None:
        remaining = max(0, self._otp_seconds_remaining)
        minutes, seconds = divmod(remaining, 60)
        if remaining <= 0:
            self.fp_countdown_label.setText("⏱ Code expired — request a new one")
            self.fp_countdown_label.setStyleSheet(
                "background-color: #fdecea; color: #c0392b; font-weight: 600; font-size: 12px;"
                " padding: 5px 14px; border-radius: 12px; border: 1px solid #f3c6c1;"
            )
        elif remaining <= 60:
            self.fp_countdown_label.setText(f"⏱ Code expires in {minutes:01d}:{seconds:02d}")
            self.fp_countdown_label.setStyleSheet(
                "background-color: #fff6e5; color: #92610a; font-weight: 600; font-size: 12px;"
                " font-family: Consolas, monospace; padding: 5px 14px; border-radius: 12px; border: 1px solid #f1dfb3;"
            )
        else:
            self.fp_countdown_label.setText(f"⏱ Code expires in {minutes:01d}:{seconds:02d}")
            self.fp_countdown_label.setStyleSheet(
                "background-color: #eef2f7; color: #475569; font-weight: 600; font-size: 12px;"
                " font-family: Consolas, monospace; padding: 5px 14px; border-radius: 12px; border: 1px solid #dde4ec;"
            )

    # --- Step 3: verify OTP ------------------------------------------------
    def _build_otp_page(self) -> QWidget:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(10)

        self.fp_sent_to_label = QLabel("")
        self.fp_sent_to_label.setWordWrap(True)
        self.fp_sent_to_label.setObjectName("formLead")
        pl.addWidget(self.fp_sent_to_label)

        countdown_row = QHBoxLayout()
        countdown_row.addStretch(1)
        self.fp_countdown_label = QLabel("")
        self.fp_countdown_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        countdown_row.addWidget(self.fp_countdown_label)
        countdown_row.addStretch(1)
        pl.addLayout(countdown_row)

        pl.addWidget(_field_label("Verification code"))
        self.fp_otp_input = QLineEdit()
        self.fp_otp_input.setPlaceholderText("6-digit code")
        self.fp_otp_input.setMaxLength(6)
        self.fp_otp_input.returnPressed.connect(self._on_verify_otp)
        pl.addWidget(self.fp_otp_input)

        self.fp_verify_btn = QPushButton("Verify code")
        self.fp_verify_btn.setObjectName("primary")
        self.fp_verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fp_verify_btn.clicked.connect(self._on_verify_otp)
        pl.addWidget(self.fp_verify_btn)

        resend_row = QHBoxLayout()
        back_btn = QPushButton("Back")
        back_btn.setObjectName("link")
        back_btn.clicked.connect(lambda: (self._stop_otp_countdown(), self.error_label.setText(""), self.stack.setCurrentIndex(0)))
        resend_row.addWidget(back_btn)
        resend_row.addStretch(1)
        resend_btn = QPushButton("Resend Code")
        resend_btn.setObjectName("link")
        resend_btn.clicked.connect(lambda: self._send_otp())
        resend_row.addWidget(resend_btn)
        pl.addLayout(resend_row)
        pl.addStretch(1)
        return page

    def _on_verify_otp(self):
        self.error_label.setText("")
        code = self.fp_otp_input.text().strip()
        if len(code) != 6:
            self.error_label.setText("Enter the 6-digit code.")
            return
        try:
            self._selected_account = staff_account_service.verify_password_reset_otp(self._mobile, code)
            self._stop_otp_countdown()
            self._enter_new_password_step()
            self.stack.setCurrentIndex(2)
        except ValueError as ve:
            self.error_label.setText(str(ve))
        except Exception as e:
            self.error_label.setText(f"Verification failed: {e}")

    # --- Step 4: set new password -----------------------------------------
    def _build_new_password_page(self) -> QWidget:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(10)

        self.fp_account_label = QLabel("")
        self.fp_account_label.setWordWrap(True)
        self.fp_account_label.setStyleSheet("color: #122033; font-weight: 600; font-size: 14px; background: transparent;")
        pl.addWidget(self.fp_account_label)

        pl.addWidget(_field_label("New password"))
        self.fp_new_password_input = QLineEdit()
        self.fp_new_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.fp_new_password_input.setPlaceholderText("At least 6 characters")
        pl.addWidget(self.fp_new_password_input)

        pl.addWidget(_field_label("Confirm new password"))
        self.fp_confirm_password_input = QLineEdit()
        self.fp_confirm_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.fp_confirm_password_input.returnPressed.connect(self._on_reset_password)
        pl.addWidget(self.fp_confirm_password_input)

        self.fp_reset_btn = QPushButton("Reset password")
        self.fp_reset_btn.setObjectName("primary")
        self.fp_reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fp_reset_btn.clicked.connect(self._on_reset_password)
        pl.addWidget(self.fp_reset_btn)
        pl.addStretch(1)
        return page

    def _enter_new_password_step(self):
        acc = self._selected_account or {}
        self.fp_account_label.setText(
            f"Resetting password for:\n{acc.get('full_name', '')} ({acc.get('role', '').capitalize()})"
        )
        self.fp_new_password_input.clear()
        self.fp_confirm_password_input.clear()
        self.fp_new_password_input.setFocus()

    def _on_reset_password(self):
        self.error_label.setText("")
        new_pw = self.fp_new_password_input.text()
        confirm_pw = self.fp_confirm_password_input.text()
        if not new_pw or not confirm_pw:
            self.error_label.setText("Enter and confirm your new password.")
            return
        if new_pw != confirm_pw:
            self.error_label.setText("Passwords do not match.")
            return

        try:
            staff_account_service.reset_password_with_verified_otp(self._mobile, new_pw)
            self.reset_mobile_number = self._mobile
            self.accept()
        except ValueError as ve:
            self.error_label.setText(str(ve))
        except Exception as e:
            self.error_label.setText(f"Could not reset password: {e}")

