"""The sales report search matches the columns the table shows."""
from datetime import datetime

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Customer, Invoice, InvoiceItem, Motorcycle, ProductModel
from app.qt_ui.main_window import MainWindow


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


class _Field:
    def __init__(self, value):
        self._value = value

    def text(self):
        return self._value

    def currentText(self):
        return self._value


def _host(search):
    host = MainWindow.__new__(MainWindow)
    host.sales_search_input = _Field(search)
    host.sales_status_combo = _Field("All Statuses")
    host.sales_period_combo = _Field("All Time")
    return host


def _seed(db):
    model = ProductModel(model_name="CD70", make="Honda")
    db.add(model)
    db.flush()
    dealer = Customer(cnic="3330312345671", name="DEALER")
    tahir = Customer(cnic="3330312345672", name="TAHIR")
    db.add_all([dealer, tahir])
    db.flush()
    failed = Motorcycle(
        product_model_id=model.id, chassis_number="HB465367", engine_number="V693127",
        year=2026, color="RED", cost_price=1, sale_price=7, status="SOLD",
    )
    synced = Motorcycle(
        product_model_id=model.id, chassis_number="HC081951", engine_number="Q489042",
        year=2026, color="RED", cost_price=1, sale_price=7, status="SOLD",
    )
    db.add_all([failed, synced])
    db.flush()
    failed_invoice = Invoice(
        invoice_number="RE-0063", pos_id="1", usin="RE-0063", datetime=datetime(2026, 12, 11, 21, 48),
        customer_id=dealer.id, total_sale_value=7, total_tax_charged=0, total_quantity=1,
        total_amount=7, sync_status="FAILED",
    )
    synced_invoice = Invoice(
        invoice_number="RE-0064", pos_id="1", usin="RE-0064", datetime=datetime(2026, 12, 11, 21, 49),
        customer_id=dealer.id, total_sale_value=7, total_tax_charged=0, total_quantity=1,
        total_amount=7, sync_status="SYNCED", fbr_invoice_number="966416FLEU4922870",
    )
    db.add_all([failed_invoice, synced_invoice])
    db.flush()
    db.add_all([
        InvoiceItem(
            invoice_id=failed_invoice.id, motorcycle_id=failed.id, item_code="CD70",
            item_name="Motorcycle", quantity=1, tax_rate=18, sale_value=7, tax_charged=0, total_amount=7,
        ),
        InvoiceItem(
            invoice_id=synced_invoice.id, motorcycle_id=synced.id, item_code="CD70",
            item_name="Motorcycle", quantity=1, tax_rate=18, sale_value=7, tax_charged=0, total_amount=7,
        ),
    ])
    db.commit()


def _numbers(db, search):
    rows = MainWindow._sales_filtered_query(_host(search), db).all()
    return sorted(row.invoice_number for row in rows)


def test_chassis_search_returns_one_invoice_and_does_not_inflate_the_count():
    db = _db()
    _seed(db)
    query = MainWindow._sales_filtered_query(_host("HB465367"), db)
    assert query.count() == 1
    assert query.with_entities(func.sum(Invoice.total_amount)).scalar() == 7
    assert _numbers(db, "hb465") == ["RE-0063"]
    assert _numbers(db, "HB 465 367") == ["RE-0063"]


def test_engine_fbr_number_and_buyer_still_match():
    db = _db()
    _seed(db)
    assert _numbers(db, "V693127") == ["RE-0063"]
    assert _numbers(db, "966416FLEU") == ["RE-0064"]
    assert _numbers(db, "TAHIR") == []
    assert _numbers(db, "DEALER") == ["RE-0063", "RE-0064"]
