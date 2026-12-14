"""Tests for the Motorcycle Price List table styling and interactive features."""
import datetime as dt
from unittest.mock import patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMainWindow
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Price, ProductModel
from app.qt_ui.main_window import MainWindow, PriceRow, PricesTableModel


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return Session


def _seed(Session):
    db = Session()
    try:
        m1 = ProductModel(model_name="CB 150F", make="Honda")
        m2 = ProductModel(model_name="CD70", make="Honda")
        m3 = ProductModel(model_name="CG125", make="Honda")
        db.add_all([m1, m2, m3])
        db.flush()
        db.add_all([
            Price(
                product_model_id=m1.id, base_price=423033.0, tax_amount=76147.0,
                levy_amount=4720.0, total_price=503900.0,
                effective_date=dt.datetime(2026, 2, 28),
                optional_features={"colors": "SILVER, BLUE"},
            ),
            Price(
                product_model_id=m2.id, base_price=5.0, tax_amount=1.0,
                levy_amount=1.0, total_price=7.0,
                effective_date=dt.datetime(2026, 9, 23),
                optional_features={"colors": "RED, BLACK"},
            ),
            Price(
                product_model_id=m3.id, base_price=200216.0, tax_amount=36040.0,
                levy_amount=2244.0, total_price=238500.0,
                effective_date=dt.datetime(2026, 1, 13),
                optional_features={"colors": "RED, BLACK"},
            ),
        ])
        db.commit()
    finally:
        db.close()


class _Host(MainWindow):
    def __init__(self):
        QMainWindow.__init__(self)

    def resizeEvent(self, event):
        QMainWindow.resizeEvent(self, event)

    def showEvent(self, event):
        QMainWindow.showEvent(self, event)


def test_prices_table_model_sorts_numerically_and_by_date(qapp):
    model = PricesTableModel()
    rows = [
        PriceRow(1, "CB 150F", "SILVER, BLUE", 423033.0, 76147.0, 4720.0, 503900.0, dt.datetime(2026, 2, 28)),
        PriceRow(2, "CD70", "RED, BLACK", 5.0, 1.0, 1.0, 7.0, dt.datetime(2026, 9, 23)),
        PriceRow(3, "CG125", "RED, BLACK", 200216.0, 36040.0, 2244.0, 238500.0, dt.datetime(2026, 1, 13)),
    ]
    model.update_rows(rows)

    # Total Price ascending: 7.0 < 238500.0 < 503900.0 (not lexicographical)
    model.sort(5, Qt.SortOrder.AscendingOrder)
    assert [r.model for r in model._rows] == ["CD70", "CG125", "CB 150F"]

    # Total Price descending
    model.sort(5, Qt.SortOrder.DescendingOrder)
    assert [r.model for r in model._rows] == ["CB 150F", "CG125", "CD70"]

    # Effective Date ascending
    model.sort(6, Qt.SortOrder.AscendingOrder)
    assert [r.model for r in model._rows] == ["CG125", "CB 150F", "CD70"]

    # Tooltip on Total Price includes full breakdown
    tooltip = model.data(model.index(0, 5), Qt.ItemDataRole.ToolTipRole)
    assert "Base Price:" in tooltip and "Sales Tax:" in tooltip and "Total Price:" in tooltip


def test_prices_page_filters_by_model_and_color_and_clears(qapp):
    Session = _db()
    _seed(Session)
    with patch("app.qt_ui.main_window.SessionLocal", Session):
        host = _Host()
        page = host._create_prices_page()
        assert page is not None
        assert host.prices_table_model.rowCount() == 3
        assert host.prices_count_badge.text() == "3 Active Models"

        # Search by color text
        host.prices_search_input.setText("blue")
        assert [r.model for r in host.prices_table_model._rows] == ["CB 150F"]
        assert "Showing 1 of 3" in host.prices_footer_status.text()

        # Clear filters restores all 3 rows
        host._clear_price_filters()
        assert host.prices_table_model.rowCount() == 3

        # Filter by color dropdown
        host.prices_color_filter.setCurrentText("RED")
        assert sorted(r.model for r in host.prices_table_model._rows) == ["CD70", "CG125"]

        # Effective Date column stays compact (not stretched to dominate the table)
        assert not host.prices_table_view.horizontalHeader().stretchLastSection()
        assert host.prices_table_view.isSortingEnabled()
