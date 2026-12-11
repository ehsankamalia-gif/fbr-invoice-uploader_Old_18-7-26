"""One frame, one invoice. A lost FBR response does not free the frame or start a second sale."""
from datetime import datetime
from unittest.mock import patch

import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.api.fbr_client import FBRRejectedError, FBRTransportError
from app.api.schemas import InvoiceCreate, InvoiceItemCreate
from app.db.models import Base, Invoice, InvoiceItem, Motorcycle, ProductModel
from app.services.invoice_service import InvoiceService
from app.services.sequential_upload_service import SequentialUploadService


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def _bike(db, chassis="HB473270", status="IN_STOCK"):
    model = ProductModel(model_name="CD70", make="Honda")
    db.add(model)
    db.flush()
    bike = Motorcycle(
        product_model_id=model.id, chassis_number=chassis, engine_number=f"EN-{chassis}",
        year=2026, color="RED", cost_price=1, sale_price=2, status=status,
    )
    db.add(bike)
    db.commit()
    return bike


def _invoice(chassis="HB473270", number="INV-1"):
    return InvoiceCreate(
        invoice_number=number,
        buyer_cnic="3330312345671",
        buyer_name="BUYER",
        datetime=datetime.now(),
        items=[InvoiceItemCreate(
            item_code="CD70", item_name="CD 70", quantity=1, tax_rate=18, sale_value=100,
            tax_charged=18, total_amount=118, pct_code="87112010",
            chassis_number=chassis, engine_number=f"EN-{chassis}", model_name="CD70", color="RED",
        )],
    )


def _accepted():
    return {"Code": "100", "InvoiceNumber": "966416FKNU37578229", "Response": "Success"}


def test_fbr_acceptance_keeps_the_frame_sold_on_that_invoice():
    db, engine = _db()
    try:
        bike = _bike(db)
        service = InvoiceService()
        with patch("app.services.invoice_service.fbr_client.post_invoice", return_value=_accepted()):
            invoice = service.create_invoice(db, _invoice())
        assert invoice.sync_status == "SYNCED"
        assert invoice.fbr_invoice_number == "966416FKNU37578229"
        db.refresh(bike)
        assert bike.status == "SOLD"
        assert invoice.submission_log[-1]["status"] == "SYNCED"
    finally:
        db.close()
        engine.dispose()


def test_an_explicit_fbr_rejection_keeps_the_frame_until_the_invoice_is_deleted():
    db, engine = _db()
    try:
        bike = _bike(db)
        service = InvoiceService()
        with patch("app.services.invoice_service.fbr_client.post_invoice", side_effect=FBRRejectedError("Invalid")):
            invoice = service.create_invoice(db, _invoice())
        assert invoice.sync_status == "FAILED"
        db.refresh(bike)
        assert bike.status == "SOLD"
        with pytest.raises(ValueError, match="already on invoice"):
            service.create_invoice(db, _invoice(number="INV-2"))
        assert service.delete_invoice(db, invoice.id) is True
        db.refresh(bike)
        assert bike.status == "IN_STOCK"
    finally:
        db.close()
        engine.dispose()


def test_a_dropped_connection_is_unknown_and_does_not_free_the_frame():
    db, engine = _db()
    try:
        bike = _bike(db)
        service = InvoiceService()
        with patch(
            "app.services.invoice_service.fbr_client.post_invoice",
            side_effect=requests.ConnectionError("connection reset"),
        ):
            invoice = service.create_invoice(db, _invoice())
        assert invoice.sync_status == "UNKNOWN"
        db.refresh(bike)
        assert bike.status == "SOLD"
        with pytest.raises(ValueError, match="timeout is not a rejection"):
            service.delete_invoice(db, invoice.id)
        db.refresh(bike)
        assert bike.status == "SOLD"
    finally:
        db.close()
        engine.dispose()


def test_a_lost_success_response_is_not_retried_until_the_portal_is_checked():
    db, engine = _db()
    try:
        _bike(db)
        service = InvoiceService()
        with patch(
            "app.services.invoice_service.fbr_client.post_invoice",
            side_effect=FBRTransportError("response lost"),
        ) as post:
            invoice = service.create_invoice(db, _invoice())
            service.sync_invoice(db, invoice)
        assert post.call_count == 1
        assert invoice.sync_status == "UNKNOWN"

        class _Session:
            def query(self, *args, **kwargs):
                return db.query(*args, **kwargs)
            def commit(self):
                db.commit()
            def rollback(self):
                db.rollback()
            def close(self):
                pass

        with patch("app.services.sequential_upload_service.SessionLocal", lambda: _Session()):
            with pytest.raises(ValueError, match="not confirmed"):
                SequentialUploadService().queue_invoice_for_upload(invoice.id)
        reconciled = service.reconcile_unknown_submission(db, invoice.id, fbr_accepted=True, fbr_invoice_number="966416FKNU37578229")
        assert reconciled.sync_status == "SYNCED"
        assert reconciled.invoice_number == "INV-1"
    finally:
        db.close()
        engine.dispose()


def test_retry_after_a_timeout_sends_the_same_invoice_only_after_reconciliation():
    db, engine = _db()
    try:
        _bike(db)
        service = InvoiceService()
        with patch(
            "app.services.invoice_service.fbr_client.post_invoice",
            side_effect=FBRTransportError("timed out"),
        ):
            invoice = service.create_invoice(db, _invoice())
        released = service.reconcile_unknown_submission(db, invoice.id, fbr_accepted=False)
        assert released.sync_status == "PENDING"
        assert released.invoice_number == "INV-1"
        with patch("app.services.invoice_service.fbr_client.post_invoice", return_value=_accepted()) as post:
            service.sync_invoice(db, released)
        assert post.call_count == 1
        sent_invoice = post.call_args.args[0]["invoice_number"]
        assert sent_invoice == "INV-1"
        db.refresh(released)
        assert released.sync_status == "SYNCED"
        assert db.query(Invoice).count() == 1
    finally:
        db.close()
        engine.dispose()


def test_a_second_invoice_cannot_use_a_reserved_frame():
    db, engine = _db()
    try:
        _bike(db)
        service = InvoiceService()
        with patch("app.services.invoice_service.fbr_client.post_invoice", side_effect=FBRTransportError("timed out")):
            service.create_invoice(db, _invoice())
        with pytest.raises(ValueError, match="already on invoice INV-1"):
            service.create_invoice(db, _invoice(number="INV-2"))
        assert db.query(Invoice).count() == 1
    finally:
        db.close()
        engine.dispose()


def test_the_database_rejects_a_second_line_for_the_same_motorcycle():
    db, engine = _db()
    try:
        bike = _bike(db)
        first = Invoice(
            invoice_number="INV-A", pos_id="1", usin="INV-A", datetime=datetime.now(),
            total_sale_value=1, total_tax_charged=0, total_quantity=1, total_amount=1,
            items=[InvoiceItem(
                motorcycle_id=bike.id, item_code="CD70", item_name="CD 70", quantity=1,
                tax_rate=18, sale_value=1, tax_charged=0, total_amount=1,
            )],
        )
        db.add(first)
        db.commit()
        second = InvoiceItem(
            invoice_id=first.id, motorcycle_id=bike.id, item_code="CD70", item_name="CD 70",
            quantity=1, tax_rate=18, sale_value=1, tax_charged=0, total_amount=1,
        )
        db.add(second)
        with pytest.raises(IntegrityError):
            db.commit()
    finally:
        db.close()
        engine.dispose()


def test_a_crash_during_submission_leaves_the_frame_reserved_and_unknown():
    db, engine = _db()
    try:
        bike = _bike(db, status="SOLD")
        invoice = Invoice(
            invoice_number="INV-CRASH", pos_id="1", usin="INV-CRASH", datetime=datetime.now(),
            total_sale_value=1, total_tax_charged=0, total_quantity=1, total_amount=1,
            sync_status="PROCESSING", is_processing=True, upload_attempts=1,
            items=[InvoiceItem(
                motorcycle_id=bike.id, item_code="CD70", item_name="CD 70", quantity=1,
                tax_rate=18, sale_value=1, tax_charged=0, total_amount=1,
            )],
        )
        db.add(invoice)
        db.commit()
        assert InvoiceService().quarantine_interrupted_submissions(db) == 1
        db.refresh(invoice)
        db.refresh(bike)
        assert invoice.sync_status == "UNKNOWN"
        assert invoice.is_processing is False
        assert bike.status == "SOLD"
        with patch("app.services.invoice_service.fbr_client.post_invoice") as post:
            InvoiceService().sync_invoice(db, invoice)
        post.assert_not_called()
    finally:
        db.close()
        engine.dispose()
