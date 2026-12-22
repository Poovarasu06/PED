"""Launch the PED desktop workspace."""
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QSettings, QStandardPaths, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from .store import Workspace
from .ui import BillingWindow


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("Puducherry Electricity Department")
    app.setApplicationName("PED Bill Cycle")
    if "--smoke-test" in sys.argv:
        with TemporaryDirectory(prefix="ped-smoke-") as directory:
            root = Path(directory)
            settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
            window = BillingWindow(Workspace(root / "data"), settings)
            window.show()
            QTimer.singleShot(250, app.quit)
            return app.exec()
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    try:
        window = BillingWindow(Workspace(Path(location)))
    except (OSError, sqlite3.Error):
        QMessageBox.critical(None, "PED Bill Cycle", "The local workspace could not be opened.")
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
