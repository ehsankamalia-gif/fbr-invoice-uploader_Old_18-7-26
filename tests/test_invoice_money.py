"""Invoice money is rounded half-up to the paisa, and bad amounts are refused."""
from decimal import Decimal

import pytest

from app.services.money import money


def test_money_rounds_half_up_to_two_decimals():
    assert money("100.005") == Decimal("100.01")
    assert money("100.004") == Decimal("100.00")
    assert money(None) == Decimal("0.00")
    assert money(Decimal("1.10")) + money(Decimal("2.20")) == Decimal("3.30")


def test_a_negative_price_is_refused_before_an_invoice_is_saved():
    from datetime import datetime
    from unittest.mock import patch

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.api.schemas import InvoiceCreate, InvoiceItemCreate
    from app.db.models import Base
    from app.services.invoice_service import InvoiceService

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    try:
        invoice = InvoiceCreate(
            invoice_number="INV-NEG",
            buyer_cnic="3330312345671",
            buyer_name="BUYER",
            datetime=datetime.now(),
            items=[InvoiceItemCreate(
                item_code="CD70", item_name="CD 70", quantity=1, tax_rate=18,
                sale_value=-100, tax_charged=18, total_amount=-82, pct_code="87112010",
            )],
        )
        with patch("app.services.invoice_service.fbr_client.post_invoice") as post:
            with pytest.raises(ValueError, match="cannot be negative"):
                InvoiceService().create_invoice(db, invoice)
        post.assert_not_called()
    finally:
        db.close()
        engine.dispose()


def test_a_discount_larger_than_the_line_is_refused():
    from datetime import datetime
    from unittest.mock import patch

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.api.schemas import InvoiceCreate, InvoiceItemCreate
    from app.db.models import Base
    from app.services.invoice_service import InvoiceService

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    try:
        invoice = InvoiceCreate(
            invoice_number="INV-DISC",
            buyer_cnic="3330312345671",
            buyer_name="BUYER",
            datetime=datetime.now(),
            items=[InvoiceItemCreate(
                item_code="CD70", item_name="CD 70", quantity=1, tax_rate=18,
                sale_value=100, tax_charged=18, further_tax=0, discount=500,
                total_amount=118, pct_code="87112010",
            )],
        )
        with patch("app.services.invoice_service.fbr_client.post_invoice") as post:
            with pytest.raises(ValueError, match="Discount cannot be greater"):
                InvoiceService().create_invoice(db, invoice)
        post.assert_not_called()
    finally:
        db.close()
        engine.dispose()
