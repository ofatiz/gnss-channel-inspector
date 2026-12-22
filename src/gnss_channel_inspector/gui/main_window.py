"""Main window of GNSS Channel Inspector: a slim header above the workspace."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from gnss_channel_inspector import __version__
from gnss_channel_inspector.gui.workspace import TrackedSignalsWorkspace

DATA = Path(__file__).resolve().parents[1] / "data"
WORDMARK = DATA / "wordmark.svg"
APP_ICON = DATA / "app.ico"
WORDMARK_HEIGHT = 48  # logical pixels in the header


def app_icon() -> QIcon:
    """The round program icon, with the small sizes drawn separately."""
    icon = QIcon()
    for name in ("icon_16.png", "icon_32.png", "icon_256.png"):
        path = DATA / name
        if path.is_file():
            icon.addFile(str(path))
    if icon.isNull() and APP_ICON.is_file():
        icon = QIcon(str(APP_ICON))
    return icon


def render_svg(path: Path, height: int, devicePixelRatio: float = 1.0) -> QPixmap:
    """Render an SVG file to a crisp pixmap of the given logical height."""
    renderer = QSvgRenderer(QByteArray(path.read_bytes()))
    box = renderer.viewBoxF()
    width = round(height * box.width() / box.height())
    pixmap = QPixmap(QSize(round(width * devicePixelRatio), round(height * devicePixelRatio)))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    painter.end()
    pixmap.setDevicePixelRatio(devicePixelRatio)
    return pixmap


class MainWindow(QMainWindow):
    WINDOW_TITLE = "GNSS Channel Inspector"

    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle(f"{self.WINDOW_TITLE} {self.AppVersionInfo()}")
        self.setWindowIcon(app_icon())
        self.resize(1200, 780)
        self.setMinimumSize(900, 600)

        self.workspace = TrackedSignalsWorkspace()

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("appHeader")
        headerLayout = QHBoxLayout(header)
        headerLayout.setContentsMargins(14, 8, 14, 8)
        headerLayout.setSpacing(14)

        self.title_label = QLabel()
        self.title_label.setObjectName("appWordmark")
        self.title_label.setAccessibleName(self.WINDOW_TITLE)
        self.title_label.setToolTip(self.WINDOW_TITLE)
        if WORDMARK.is_file():
            self.title_label.setPixmap(
                render_svg(WORDMARK, WORDMARK_HEIGHT, self.devicePixelRatioF())
            )
        else:  # the image is missing: fall back to plain text
            self.title_label.setText(self.WINDOW_TITLE)
            self.title_label.setObjectName("appTitle")
        headerLayout.addWidget(self.title_label)

        divider = QFrame()
        divider.setObjectName("headerDivider")
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFixedHeight(30)
        headerLayout.addWidget(divider)

        subtitle = QLabel(
            "Epoch-wise count of tracked GNSS signals\nin RINEX 3/4 files and Android raw logs"
        )
        subtitle.setObjectName("appSubtitle")
        headerLayout.addWidget(subtitle)
        headerLayout.addStretch()

        layout.addWidget(header)
        layout.addWidget(self.workspace, 1)
        self.setCentralWidget(central)

    @staticmethod
    def AppVersionInfo() -> str:
        return __version__
