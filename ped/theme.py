"""Desktop palette and typography."""
from PySide6.QtGui import QFont, QFontDatabase


def font():
    available = set(QFontDatabase.families())
    family = next((name for name in ("Roboto", "Segoe UI", "Arial", "DejaVu Sans")
                   if name in available), "Sans Serif")
    return QFont(family, 10)


def stylesheet(dark):
    screen, surface, border, text, muted, pale, accent, hover = (
        ("#13161d", "#1e222c", "#3b4352", "#f0f3fb", "#b3bfd1", "#253856", "#a8c7fa", "#354b6e")
        if dark else
        ("#f4f7fc", "#ffffff", "#dce4f0", "#172339", "#4c5e77", "#e8f0fe", "#1558bd", "#d7e5ff")
    )
    return f"""
    QWidget {{ color: {text}; }}
    QMainWindow, QWidget#shell, QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget {{
        background-color: {screen};
    }}
    QFrame#sidebar, QFrame#card, QFrame#topBar, QStatusBar {{
        background-color: {surface}; border: 1px solid {border};
    }}
    QFrame#card {{ border-radius: 14px; }}
    QLabel#product {{ font-size: 22px; font-weight: 700; color: {accent}; }}
    QLabel#department, QLabel#muted {{ color: {muted}; }}
    QLabel#section {{ font-size: 16px; font-weight: 700; }}
    QLabel#pageTitle {{ font-size: 31px; font-weight: 700; }}
    QLabel#metric {{ font-size: 29px; font-weight: 700; }}
    QLabel#onlineStatus {{ color: {accent}; background: {pale}; border-radius: 10px; padding: 7px 12px; }}
    QFrame#hero {{ border-radius: 16px; background: {pale}; }}
    QFrame#hero QLabel#section {{ color: {accent}; font-size: 18px; }}
    QPushButton {{
        border-radius: 8px; padding: 8px 13px; min-height: 18px;
        border: 1px solid {border}; background: {surface};
    }}
    QPushButton:hover {{ background: {pale}; border-color: {accent}; }}
    QPushButton:focus {{ border-color: {accent}; }}
    QPushButton:disabled {{ color: {muted}; background: {screen}; }}
    QPushButton#primary {{ background: #1558bd; color: #ffffff; border: 1px solid #1558bd; font-weight: 700; }}
    QPushButton#primary:hover {{ background: #174b9e; }}
    QPushButton#primary:disabled {{ background: {screen}; color: {muted}; border-color: {border}; }}
    QListWidget#nav {{ background: {surface}; outline: 0; border: 0; }}
    QListWidget#nav::item {{ min-height: 38px; padding-left: 12px; border-radius: 8px; margin: 2px 0; }}
    QListWidget#nav::item:hover {{ background: {pale}; }}
    QListWidget#nav::item:selected {{ background: {pale}; color: {accent}; font-weight: 700; }}
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QTableWidget {{
        color: {text}; background: {surface}; border: 1px solid {border}; border-radius: 8px;
        selection-background-color: {hover}; selection-color: {text};
    }}
    QComboBox, QLineEdit, QSpinBox {{ min-height: 28px; padding: 3px 8px; }}
    QComboBox QAbstractItemView {{ color: {text}; background: {surface}; }}
    QPlainTextEdit {{ padding: 5px; }}
    QTableWidget::item {{ padding-left: 5px; }}
    QHeaderView::section {{ background: {pale}; color: {text}; padding: 8px; border: 0; }}
    QTableCornerButton::section {{ background: {pale}; border: 0; }}
    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{ width: 12px; background: {screen}; margin: 0; }}
    QScrollBar:horizontal {{ height: 12px; background: {screen}; margin: 0; }}
    QScrollBar::handle {{ background: {border}; border: 2px solid {screen}; border-radius: 6px; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:hover {{ background: {muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QProgressBar {{ border: 0; background: {pale}; min-height: 6px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {accent}; }}
    QMessageBox, QDialog {{ background: {surface}; }}
    """
