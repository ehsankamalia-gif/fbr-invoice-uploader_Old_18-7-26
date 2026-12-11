"""Edit a failed invoice, then save it or save it and queue the same upload again."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.qt_ui import form_validation
from app.services.invoice_service import _format_cnic
from app.services.money import money

_INVOICE_TYPES = [
    "1 - New (Standard)",
    "2 - Debit Note",
    "3 - Credit Note",
    "11 - 3rd Schedule New",
    "12 - 3rd Schedule Credit",
]
_TYPE_TO_LABEL = {
    "Standard": "1 - New (Standard)",
    "Debit Note": "2 - Debit Note",
    "Credit Note": "3 - Credit Note",
    "3rd Schedule New": "11 - 3rd Schedule New",
    "3rd Schedule Credit": "12 - 3rd Schedule Credit",
}
_PAYMENT_MODES = ["Cash", "Card", "Gift Voucher", "Loyalty Card", "Mixed", "Cheque"]


class FailedInvoiceEditDialog(QDialog):
    """Corrections are written back onto the failed invoice. Nothing new is created."""

    def __init__(self, details: dict, parent=None):
        super().__init__(parent)
        self._details = details
        self.retry_after_save = False
        number = details.get("invoice_number") or ""
        self.setWindowTitle(f"Edit Failed Invoice {number}")
        self.setMinimumSize(560, 480)
        self.resize(640, 680)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        title = QLabel(f"Edit invoice {number}")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50;")
        root.addWidget(title)

        note = QLabel(
            "Saving keeps this same invoice and its frame. "
            "Save and Retry uploads this invoice again. It does not create another one."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #34495e;")
        root.addWidget(note)

        error = (details.get("error") or "").strip()
        if error:
            reason = QLabel(error)
            reason.setWordWrap(True)
            reason.setStyleSheet(
                "color: #922b21; background: #fdecea; border: 1px solid #f5c6cb; "
                "border-radius: 6px; padding: 8px;"
            )
            root.addWidget(reason)

        self.form_error = QLabel("")
        self.form_error.setWordWrap(True)
        self.form_error.setStyleSheet("color: #c0392b; font-weight: bold;")
        root.addWidget(self.form_error)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        host = QWidget()
        form = QFormLayout(host)
        form.setSpacing(8)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        self.name = QLineEdit(details.get("buyer_name") or "")
        self.father = QLineEdit(details.get("buyer_father_name") or "")
        self.cnic = QLineEdit(_format_cnic(details.get("buyer_cnic") or ""))
        self.cnic.setPlaceholderText("12345-1234567-1")
        self.phone = QLineEdit(details.get("buyer_phone") or "")
        self.phone.setPlaceholderText("03XXXXXXXXX")
        self.address = QLineEdit(details.get("buyer_address") or "")
        self.ntn = QLineEdit(details.get("buyer_ntn") or "")
        self.ntn.setPlaceholderText("Optional. Blank or - is allowed.")
        self.model = QLineEdit(details.get("model_name") or "")
        self.color = QLineEdit(details.get("color") or "")
        self.chassis = QLineEdit(details.get("chassis_number") or "")
        self.engine = QLineEdit(details.get("engine_number") or "")
        self.payment = QComboBox()
        self.payment.addItems(_PAYMENT_MODES)
        current_payment = details.get("payment_mode") or "Cash"
        if current_payment in _PAYMENT_MODES:
            self.payment.setCurrentText(current_payment)
        self.invoice_type = QComboBox()
        self.invoice_type.addItems(_INVOICE_TYPES)
        stored_type = _TYPE_TO_LABEL.get(details.get("invoice_type") or "", "11 - 3rd Schedule New")
        self.invoice_type.setCurrentText(stored_type)

        self.sale = self._money_spin(details.get("sale_value"))
        self.tax = self._money_spin(details.get("tax_charged"))
        self.further = self._money_spin(details.get("further_tax"))
        self.discount = money(details.get("discount"))
        self.total = QLabel("")
        self.total.setStyleSheet("font-weight: bold; color: #2c3e50;")
        for spin in (self.sale, self.tax, self.further):
            spin.valueChanged.connect(self._refresh_total)
        self._refresh_total()

        form.addRow("Buyer name", self.name)
        form.addRow("Father name", self.father)
        form.addRow("CNIC", self.cnic)
        form.addRow("Phone", self.phone)
        form.addRow("Address", self.address)
        form.addRow("NTN", self.ntn)
        form.addRow("Model", self.model)
        form.addRow("Color", self.color)
        form.addRow("Chassis", self.chassis)
        form.addRow("Engine", self.engine)
        form.addRow("Payment", self.payment)
        form.addRow("Invoice type", self.invoice_type)
        form.addRow("Sale value", self.sale)
        form.addRow("Sales tax", self.tax)
        form.addRow("Further tax", self.further)
        form.addRow("Total", self.total)

        if not details.get("has_motorcycle"):
            for widget in (self.model, self.color, self.chassis, self.engine):
                widget.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(lambda: self._save(False))
        self.retry_btn = QPushButton("Save and Retry")
        self.retry_btn.setDefault(True)
        self.retry_btn.clicked.connect(lambda: self._save(True))
        for button, color in (
            (cancel, "#7f8c8d"),
            (self.save_btn, "#3498db"),
            (self.retry_btn, "#17934d"),
        ):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background: {color}; color: white; border: none; "
                "border-radius: 6px; font-weight: bold; padding: 8px 16px; }}"
            )
            buttons.addWidget(button)
        root.addLayout(buttons)

    @staticmethod
    def _money_spin(value) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0, 99999999)
        spin.setDecimals(2)
        spin.setValue(float(money(value)))
        return spin

    def _refresh_total(self) -> None:
        total = money(self.sale.value()) + money(self.tax.value()) + money(self.further.value()) - self.discount
        self.total.setText(f"Rs. {total:,.2f}")

    def _problems(self) -> list[str]:
        checks = [
            form_validation.person_name_rule("Buyer name")(self.name.text()),
            form_validation.person_name_rule("Father name")(self.father.text()),
            form_validation.cnic_rule(self.cnic.text()),
            form_validation.phone_rule(self.phone.text()),
            form_validation.address_rule(self.address.text()),
            form_validation.amount_rule(self.sale.value()),
        ]
        if self._details.get("has_motorcycle", True):
            checks.extend([
                form_validation.machine_number_rule("Chassis number")(self.chassis.text()),
                form_validation.machine_number_rule("Engine number")(self.engine.text()),
                form_validation.required("Model is required.")(self.model.text()),
                form_validation.required("Color is required.")(self.color.text()),
            ])
        return [message for message in checks if message]

    def _save(self, retry: bool) -> None:
        problems = self._problems()
        if problems:
            self.form_error.setText(" ".join(problems))
            return
        self.form_error.setText("")
        self.retry_after_save = retry
        self.accept()

    def changes(self) -> dict:
        return {
            "buyer_name": self.name.text().strip(),
            "buyer_father_name": self.father.text().strip(),
            "buyer_cnic": self.cnic.text().strip(),
            "buyer_phone": self.phone.text().strip(),
            "buyer_address": self.address.text().strip(),
            "buyer_ntn": self.ntn.text().strip(),
            "model_name": self.model.text().strip(),
            "color": self.color.text().strip(),
            "chassis_number": self.chassis.text().strip(),
            "engine_number": self.engine.text().strip(),
            "payment_mode": self.payment.currentText(),
            "invoice_type": self.invoice_type.currentText(),
            "sale_value": self.sale.value(),
            "tax_charged": self.tax.value(),
            "further_tax": self.further.value(),
        }
