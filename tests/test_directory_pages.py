"""Customer Directory and Dealer Network page styling and filters."""
from unittest.mock import patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMainWindow
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Customer, CustomerType
from app.qt_ui.main_window import (
    CustomerRow,
    CustomersTableModel,
    DealerRow,
    DealersTableModel,
    MainWindow,
)


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def _seed(Session):
    db = Session()
    try:
        db.add_all([
            Customer(
                cnic="3330311111111", name="ZAHID", father_name="PMM",
                phone="03001234567", address="KAMALIA", ntn="-",
                type=CustomerType.INDIVIDUAL.value,
            ),
            Customer(
                cnic="3330322222222", name="SHAHID", father_name="RAFIQUE",
                phone="03007654321", address="TOBA", ntn="",
                type=CustomerType.INDIVIDUAL.value,
            ),
            Customer(
                cnic="3330333333333", name="TAHIR", father_name="",
                business_name="FIRST DATE", phone="03001112233",
                address="LAHORE", ntn="1234567",
                type=CustomerType.DEALER.value,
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


def test_customer_and_dealer_models_sort_and_style_type(qapp):
    customers = CustomersTableModel()
    customers.update_rows([
        CustomerRow("ZAHID", "PMM", "1", "0300", "A", "-", "Customer"),
        CustomerRow("ALI", "B", "2", "0301", "C", "", "Dealer"),
        CustomerRow("BILAL", "D", "3", "0302", "E", "", "Customer (converted)"),
    ])
    customers.sort(0, Qt.SortOrder.AscendingOrder)
    assert [r.name for r in customers._rows] == ["ALI", "BILAL", "ZAHID"]

    dealer_idx = next(i for i, r in enumerate(customers._rows) if r.party_type == "Dealer")
    color = customers.data(customers.index(dealer_idx, 6), Qt.ItemDataRole.ForegroundRole)
    assert color is not None

    dealers = DealersTableModel()
    dealers.update_rows([
        DealerRow("HABIB", "MUHAMMAD", "1", "0300", "A", "-"),
        DealerRow("FIRST DATE", "TAHIR", "2", "0301", "B", ""),
    ])
    dealers.sort(0, Qt.SortOrder.AscendingOrder)
    assert [r.business_name for r in dealers._rows] == ["FIRST DATE", "HABIB"]


def test_customer_and_dealer_pages_filter_and_counts(qapp):
    Session = _db()
    _seed(Session)
    with patch("app.qt_ui.main_window.SessionLocal", Session):
        host = _Host()
        customers_page = host._create_customers_page()
        dealers_page = host._create_dealers_page()
        assert customers_page is not None and dealers_page is not None

        assert host.customers_table_model.rowCount() == 3
        assert "3 Customers" in host.customers_count_badge.text()
        assert host.dealers_table_model.rowCount() == 1
        assert "1 Dealer" in host.dealers_count_badge.text()

        host.customers_search_input.setText("toba")
        assert [r.name for r in host.customers_table_model._rows] == ["SHAHID"]

        host._clear_customer_filters()
        host.customers_type_filter.setCurrentText("Dealer")
        assert [r.name for r in host.customers_table_model._rows] == ["TAHIR"]

        host.dealers_search_input.setText("lahore")
        assert [r.business_name for r in host.dealers_table_model._rows] == ["FIRST DATE"]
        assert host.customers_table_view.isSortingEnabled()
        assert host.dealers_table_view.isSortingEnabled()
