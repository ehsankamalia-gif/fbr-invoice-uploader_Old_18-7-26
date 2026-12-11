"""A failed or unconfirmed FBR upload keeps the motorcycle reserved."""
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Customer, Invoice, InvoiceItem, Motorcycle, ProductModel
from app.services.invoice_service import InvoiceService


def test_failed_sync_returns_motorcycle_to_stock():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    try:
        model = ProductModel(model_name="CD 70", make="Honda")
        db.add(model)
        db.flush()
        bike = Motorcycle(
            product_model_id=model.id,
            chassis_number="CH-1",
            engine_number="EN-1",
            year=2026,
            color="RED",
            cost_price=1,
            sale_price=2,
            status="SOLD",
        )
        customer = Customer(cnic="3330312345671", name="BUYER")
        db.add_all([bike, customer])
        db.flush()
        invoice = Invoice(
            invoice_number="INV-STOCK-1",
            pos_id="1",
            usin="INV-STOCK-1",
            datetime=datetime.now(),
            customer_id=customer.id,
            total_sale_value=100,
            total_tax_charged=18,
            total_quantity=1,
            total_amount=118,
            sync_status="FAILED",
            items=[
                InvoiceItem(
                    motorcycle_id=bike.id,
                    item_code="CD70",
                    item_name="CD 70",
                    quantity=1,
                    tax_rate=18,
                    sale_value=100,
                    tax_charged=18,
                    total_amount=118,
                )
            ],
        )
        db.add(invoice)
        db.flush()

        InvoiceService()._align_stock_with_sync_status(db, invoice)
        db.flush()
        db.refresh(bike)
        assert bike.status == "SOLD"

        invoice.sync_status = "SYNCED"
        InvoiceService()._align_stock_with_sync_status(db, invoice)
        db.flush()
        db.refresh(bike)
        assert bike.status == "SOLD"

        invoice.sync_status = "PENDING"
        bike.status = "SOLD"
        db.flush()
        InvoiceService()._align_stock_with_sync_status(db, invoice)
        db.flush()
        db.refresh(bike)
        assert bike.status == "SOLD"
    finally:
        db.close()
        engine.dispose()
