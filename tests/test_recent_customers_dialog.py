"""Clicking a recent-customer row selects it. The row stays on screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app.qt_ui.recent_customers_dialog import RecentCustomerRow, RecentCustomersDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_clicking_a_row_keeps_it_visible(qapp, monkeypatch):
    monkeypatch.setattr(RecentCustomersDialog, "_run_search", lambda self: None)
    dialog = RecentCustomersDialog()
    dialog.table_model.update_rows([
        RecentCustomerRow(1, "MUHAMMAD ALI", "33302-0085847-5", "03021425133", "LAHORE", "", "Individual", "2026-12-01"),
        RecentCustomerRow(2, "AHMED KHAN", "33302-1111111-1", "03001112222", "KAMALIA", "", "Individual", "2026-11-01"),
    ])
    dialog.resize(1000, 700)
    dialog.show()
    qapp.processEvents()

    index = dialog.table.model().index(0, 0)
    rect = dialog.table.visualRect(index)
    assert rect.height() > 20
    QTest.mouseClick(dialog.table.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
    qapp.processEvents()

    assert dialog.table_model.rowCount() == 2
    assert dialog.table.currentIndex().row() == 0
    selected = dialog.table.visualRect(dialog.table.model().index(0, 0))
    assert selected.height() > 20
    image = dialog.table.viewport().grab().toImage()
    dark = 0
    for x in range(selected.left() + 8, min(selected.right(), selected.left() + 180), 2):
        for y in range(selected.top() + 4, selected.bottom() - 4, 2):
            color = image.pixelColor(x, y)
            if color.red() < 80 and color.green() < 100 and color.blue() < 140:
                dark += 1
    assert dark > 8
    dialog.close()
