"""A failed invoice can be corrected and then retried as the same invoice."""
from datetime import datetime
from unittest.mock import patch

import pytest
from PyQt6.QtWidgets import QDialog
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.fbr_client import FBRRejectedError
from app.api.schemas import InvoiceCreate, InvoiceItemCreate
from app.db.models import Base, Invoice, Motorcycle, ProductModel
from app.qt_ui.failed_invoice_edit_dialog import FailedInvoiceEditDialog
from app.services.invoice_service import InvoiceService


@pytest.fixture()
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def _bike(db, chassis="HB473270", engine=None):
    model = db.query(ProductModel).filter_by(model_name="CD70").first()
    if model is None:
        model = ProductModel(model_name="CD70", make="Honda")
        db.add(model)
        db.flush()
    bike = Motorcycle(
        product_model_id=model.id, chassis_number=chassis, engine_number=engine or f"EN-{chassis}",
        year=2026, color="RED", cost_price=1, sale_price=2, status="IN_STOCK",
    )
    db.add(bike)
    db.commit()
    return bike


def _invoice(number="INV-1"):
    return InvoiceCreate(
        invoice_number=number,
        buyer_cnic="3330312345671",
        buyer_name="BUYER",
        buyer_father_name="FATHER",
        buyer_phone="03001234567",
        buyer_address="HOUSE 12",
        datetime=datetime.now(),
        items=[InvoiceItemCreate(
            item_code="CD70", item_name="Motorcycle CD70 RED", quantity=1, tax_rate=18,
            sale_value=100, tax_charged=18, total_amount=118, pct_code="87112010",
            chassis_number="HB473270", engine_number="EN-HB473270", model_name="CD70", color="RED",
        )],
    )


def _changes(**overrides):
    values = {
        "buyer_name": "ALI KHAN",
        "buyer_father_name": "AHMED KHAN",
        "buyer_cnic": "33303-1234567-1",
        "buyer_phone": "03001234567",
        "buyer_address": "HOUSE 12 LAHORE",
        "buyer_ntn": "-",
        "model_name": "CD70",
        "color": "RED",
        "chassis_number": "HB473270",
        "engine_number": "EN-HB473270",
        "payment_mode": "Cash",
        "invoice_type": "11 - 3rd Schedule New",
        "sale_value": 200,
        "tax_charged": 36,
        "further_tax": 6,
    }
    values.update(overrides)
    return values


def _failed(db):
    _bike(db)
    service = InvoiceService()
    with patch("app.services.invoice_service.fbr_client.post_invoice", side_effect=FBRRejectedError("Invalid buyer")):
        invoice = service.create_invoice(db, _invoice())
    return service, invoice


def test_editing_a_failed_invoice_keeps_the_same_record_and_the_frame():
    db, engine = _db()
    try:
        service, invoice = _failed(db)
        invoice_id = invoice.id
        updated = service.update_failed_invoice(db, invoice_id, _changes())
        assert updated.id == invoice_id
        assert updated.invoice_number == "INV-1"
        assert updated.sync_status == "FAILED"
        assert db.query(Invoice).count() == 1
        assert updated.customer.name == "ALI KHAN"
        assert updated.customer.ntn in ("", None)
        assert updated.total_amount == 242
        assert updated.items[0].total_amount == 242
        bike = db.query(Motorcycle).filter_by(chassis_number="HB473270").one()
        assert bike.status == "SOLD"
        assert updated.submission_log[-1]["message"].startswith("Invoice details were corrected")
    finally:
        db.close()
        engine.dispose()


def test_a_negative_amount_is_refused_and_does_not_change_the_buyer():
    db, engine = _db()
    try:
        service, invoice = _failed(db)
        with pytest.raises(ValueError, match="cannot be negative"):
            service.update_failed_invoice(db, invoice.id, _changes(sale_value=-1))
        db.refresh(invoice.customer)
        assert invoice.customer.name == "BUYER"
    finally:
        db.close()
        engine.dispose()


def test_a_synced_invoice_cannot_be_edited():
    db, engine = _db()
    try:
        _bike(db)
        service = InvoiceService()
        with patch(
            "app.services.invoice_service.fbr_client.post_invoice",
            return_value={"Code": "100", "InvoiceNumber": "966416FKNU37578229", "Response": "Success"},
        ):
            invoice = service.create_invoice(db, _invoice())
        with pytest.raises(ValueError, match="Only a failed invoice"):
            service.update_failed_invoice(db, invoice.id, _changes())
    finally:
        db.close()
        engine.dispose()


def test_the_frame_cannot_be_changed_to_one_already_on_another_invoice():
    db, engine = _db()
    try:
        service, invoice = _failed(db)
        _bike(db, chassis="OTHERFRAME", engine="EN-OTHER")
        with pytest.raises(ValueError, match="already exists in inventory"):
            service.update_failed_invoice(db, invoice.id, _changes(chassis_number="OTHERFRAME"))
        bike = db.query(Motorcycle).filter_by(chassis_number="HB473270").one()
        assert bike.status == "SOLD"
    finally:
        db.close()
        engine.dispose()


def _dialog_details():
    return {
        "invoice_number": "INV-1",
        "error": "Invalid buyer",
        "buyer_name": "ALI KHAN",
        "buyer_father_name": "AHMED KHAN",
        "buyer_cnic": "3330312345671",
        "buyer_phone": "03001234567",
        "buyer_address": "HOUSE 12",
        "buyer_ntn": "",
        "has_motorcycle": True,
        "chassis_number": "HB473270",
        "engine_number": "EN-HB473270",
        "model_name": "CD70",
        "color": "RED",
        "sale_value": 100,
        "tax_charged": 18,
        "further_tax": 0,
        "discount": 0,
        "payment_mode": "Cash",
        "invoice_type": "3rd Schedule New",
    }


def test_the_edit_dialog_blocks_a_short_name_and_accepts_a_correction(qapp):
    dialog = FailedInvoiceEditDialog(_dialog_details())
    dialog.show()
    dialog.name.setText("AL")
    dialog.save_btn.click()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert "at least 3 letters" in dialog.form_error.text()
    dialog.name.setText("ALI KHAN")
    dialog.retry_btn.click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.retry_after_save is True
    assert dialog.changes()["buyer_name"] == "ALI KHAN"
    assert dialog.changes()["buyer_cnic"] == "33303-1234567-1"
    dialog.deleteLater()
