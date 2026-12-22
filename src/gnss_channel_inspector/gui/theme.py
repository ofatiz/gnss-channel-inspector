"""Light application theme (Qt Fusion style with a light palette)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory

_STYLE_SHEET = """
QWidget#appHeader { background: #ffffff; border-bottom: 1px solid #e3e3e0; }
QLabel#appTitle { font-size: 15pt; font-weight: 600; color: #1f1f1e; }
QLabel#appSubtitle { color: #6b6b68; }
QFrame#headerDivider { color: #e3e3e0; }
QWidget#filePanel { background: #fafaf8; }
QToolButton#panelButton, QToolButton#primaryButton {
    padding: 5px 6px; border-radius: 6px; border: 1px solid #d6d6d2;
    background: #ffffff; color: #1f1f1e; }
QToolButton#panelButton:hover { background: #ececea; }
QToolButton#panelButton:disabled { color: #a9a9a6; background: #f6f6f4; }
QToolButton#primaryButton { background: #185FA5; border-color: #185FA5; color: #ffffff;
                            font-weight: 600; }
QToolButton#primaryButton:hover { background: #0C447C; border-color: #0C447C; }
QToolButton#primaryButton:disabled { background: #b5c9de; border-color: #b5c9de;
                                     color: #ffffff; }
QLabel#dropHint { color: #6b6b68; border: 1.5px dashed #c8c8c4; border-radius: 10px;
                  margin: 14px; font-size: 11pt; background: #fcfcfb; }
QLabel#previewTitle { font-size: 12pt; font-weight: 600; color: #1f1f1e; }
QLabel#previewSubtitle, QLabel#statsCaption { color: #6b6b68; }
QWidget#statusBar { background: #fafaf8; border-top: 1px solid #e3e3e0; }
QTableWidget { border: 1px solid #e3e3e0; border-radius: 6px; gridline-color: #eeeeec;
               selection-background-color: #dbe8f7; selection-color: #1f1f1e; }
QHeaderView::section { background: #fafaf8; border: none;
                       border-bottom: 1px solid #e3e3e0; padding: 4px 6px; color: #4a4a47; }
QTabBar::tab { padding: 5px 12px; border: none; color: #6b6b68; }
QTabBar::tab:selected { color: #1f1f1e; border-bottom: 2px solid #185FA5; }
QTabBar::tab:hover { color: #1f1f1e; }
QProgressBar { border: 1px solid #d6d6d2; border-radius: 4px; background: #ffffff;
               height: 14px; text-align: center; }
QProgressBar::chunk { background: #378ADD; border-radius: 3px; }
QSplitter::handle { background: #e3e3e0; width: 1px; }
"""


def apply_light_theme(app: QApplication) -> None:
    """Fusion style with a fixed light palette, whatever the OS theme."""
    app.setStyle(QStyleFactory.create("Fusion"))
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#f4f4f2",
        QPalette.ColorRole.WindowText: "#1f1f1e",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f8f8f6",
        QPalette.ColorRole.Text: "#1f1f1e",
        QPalette.ColorRole.Button: "#fafaf8",
        QPalette.ColorRole.ButtonText: "#1f1f1e",
        QPalette.ColorRole.Highlight: "#185FA5",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#1f1f1e",
        QPalette.ColorRole.PlaceholderText: "#8a8a86",
    }
    for role, value in colors.items():
        palette.setColor(role, QColor(value))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#a9a9a6"))
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#a9a9a6")
    )
    app.setPalette(palette)
    app.setStyleSheet(_STYLE_SHEET)
