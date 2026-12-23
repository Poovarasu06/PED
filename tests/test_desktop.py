import os
from pathlib import Path
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from examples.generate import create
from ped.store import Workspace
from ped.ui import BillingWindow

SCHEMA = Path(__file__).resolve().parents[1] / "examples" / "SmartMeterReadings.xsd"


def click(window, text):
    widget = next(w for w in window.findChildren(QPushButton) if w.text() == text and w.isVisible())
    widget.click()


def wait_job(window):
    until = time.monotonic() + 10
    while window.task is not None and time.monotonic() < until:
        QTest.qWait(20)
    assert window.task is None


@pytest.fixture
def desktop(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = BillingWindow(Workspace(tmp_path / "state"),
                           QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    window.fail = pytest.fail
    window.show()
    app.processEvents()
    yield window
    window.close()
    app.processEvents()


def test_desktop_excel_generation_review_and_history(tmp_path, desktop):
    create(tmp_path)
    desktop.nav.setCurrentRow(1)
    desktop.excel.set_path(tmp_path / "synthetic-billing.xlsx")
    desktop.month.setValue(11)
    desktop.year.setValue(2030)
    click(desktop, "Process workbook")
    wait_job(desktop)
    assert desktop.nav.currentRow() == 2
    desktop.generate_schema.set_path(SCHEMA)
    desktop.count.setChecked(True)
    click(desktop, "Generate and validate XML")
    wait_job(desktop)
    assert desktop.metric_values["validated"].text() == "Valid"

    desktop.nav.setCurrentRow(3)
    desktop.paste.setPlainText("00001, 00001 00004\t00090")
    click(desktop, "Review matches")
    wait_job(desktop)
    assert "2 matched" in desktop.review_stats.text()
    assert "Unmatched\n00090" in desktop.review_text.toPlainText()
    assert not desktop.apply_button.isEnabled()
    desktop.confirm.setChecked(True)
    assert not desktop.apply_button.isEnabled()
    desktop.recount.setChecked(True)
    assert desktop.apply_button.isEnabled()
    desktop.paste.appendPlainText(" ")
    assert not desktop.apply_button.isEnabled()
    click(desktop, "Review matches")
    wait_job(desktop)
    desktop.confirm.setChecked(True)
    desktop.recount.setChecked(True)
    desktop.apply_button.click()
    wait_job(desktop)
    assert desktop.metric_values["remaining"].text() == "3"
    assert desktop.artifact_table.rowCount() == 5
    assert desktop.removed_table.rowCount() == 2
    assert desktop.history_table.rowCount() == 3
    desktop.theme.setCurrentText("Dark")
    assert desktop.settings.value("theme") == "Dark"


def test_one_step_excel_to_xml(tmp_path, desktop):
    create(tmp_path)
    desktop.nav.setCurrentRow(1)
    desktop.excel.set_path(tmp_path / "synthetic-billing.xlsx")
    desktop.quick_schema.set_path(SCHEMA)
    desktop.month.setValue(11)
    desktop.year.setValue(2030)
    click(desktop, "Convert Excel to XML")
    wait_job(desktop)
    assert desktop.nav.currentRow() == 5
    assert desktop.metric_values["validated"].text() == "Valid"
    assert {row["kind"] for row in desktop.artifacts} == {
        "Original Excel", "Processed Excel", "Original XML", "XSD",
    }
