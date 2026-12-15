"""Inventory Management page styling, filters, and table model."""
from unittest.mock import patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMainWindow
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Motorcycle, ProductModel
from app.qt_ui.main_window import InventoryRow, InventoryTableModel, MainWindow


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
        cd70 = ProductModel(model_name="CD70", make="Honda")
        cg125 = ProductModel(model_name="CG125", make="Honda")
        db.add_all([cd70, cg125])
        db.flush()
        db.add_all([
            Motorcycle(
                product_model_id=cd70.id, chassis_number="HB100001",
                engine_number="V700001", year=2025, color="RED",
                cost_price=100000, sale_price=150000, status="IN_STOCK",
            ),
            Motorcycle(
                product_model_id=cd70.id, chassis_number="HB100002",
                engine_number="V700002", year=2025, color="BLACK",
                cost_price=100000, sale_price=150000, status="SOLD",
            ),
            Motorcycle(
                product_model_id=cg125.id, chassis_number="HB200001",
                engine_number="V800001", year=2025, color="RED",
                cost_price=120000, sale_price=180000, status="IN_STOCK",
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


def test_inventory_table_model_sorts_and_styles_status(qapp):
    model = InventoryTableModel()
    model.update_rows([
        InventoryRow("HB3", "E3", "CG125", "RED", "SOLD"),
        InventoryRow("HB1", "E1", "CD70", "BLACK", "IN_STOCK"),
        InventoryRow("HB2", "E2", "CD70", "RED", "IN_STOCK"),
    ])
    model.sort(0, Qt.SortOrder.AscendingOrder)
    assert [r.chassis for r in model._rows] == ["HB1", "HB2", "HB3"]

    sold_idx = next(i for i, r in enumerate(model._rows) if r.status == "SOLD")
    assert model.data(model.index(sold_idx, 4), Qt.ItemDataRole.DisplayRole) == "Sold"
    stock_idx = next(i for i, r in enumerate(model._rows) if r.status == "IN_STOCK")
    assert model.data(model.index(stock_idx, 4), Qt.ItemDataRole.DisplayRole) == "In Stock"
    assert model.data(model.index(stock_idx, 4), Qt.ItemDataRole.ForegroundRole) is not None


def test_inventory_page_filters_chips_and_clear(qapp):
    Session = _db()
    _seed(Session)
    with patch("app.qt_ui.main_window.SessionLocal", Session):
        host = _Host()
        page = host._create_inventory_page()
        assert page is not None
        assert host.inventory_table_model.rowCount() == 3
        assert "3 Frames" in host.inventory_count_badge.text()
        assert host.inventory_table_view.isSortingEnabled()

        host.inventory_search_input.setText("cg125")
        assert [r.chassis for r in host.inventory_table_model._rows] == ["HB200001"]

        host._clear_inventory_filters()
        assert host.inventory_table_model.rowCount() == 3

        host.inventory_status_combo.setCurrentText("Sold")
        assert [r.chassis for r in host.inventory_table_model._rows] == ["HB100002"]
        assert all(r.status == "SOLD" for r in host.inventory_table_model._rows)

        host._clear_inventory_filters()
        host.inventory_model_filter.setCurrentText("CD70")
        assert sorted(r.chassis for r in host.inventory_table_model._rows) == ["HB100001", "HB100002"]

        host._clear_inventory_filters()
        host.inventory_color_filter.setCurrentText("RED")
        assert sorted(r.chassis for r in host.inventory_table_model._rows) == ["HB100001", "HB200001"]

        host._apply_inventory_chip_filter("status", "IN_STOCK")
        assert host.inventory_status_combo.currentText() == "In Stock"
        assert all(r.status == "IN_STOCK" for r in host.inventory_table_model._rows)

        host._apply_inventory_chip_filter("model", "CG125")
        assert host.inventory_model_filter.currentText() == "CG125"
        assert [r.chassis for r in host.inventory_table_model._rows] == ["HB200001"]
