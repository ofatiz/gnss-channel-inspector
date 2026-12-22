import multiprocessing
import sys

from PySide6.QtWidgets import QApplication

from gnss_channel_inspector.gui.main_window import MainWindow, app_icon
from gnss_channel_inspector.gui.theme import apply_light_theme


def _set_windows_app_id() -> None:
    """Give the program its own taskbar identity on Windows, so the taskbar
    shows its icon instead of Python's."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "GNSSChannelInspector.App"
        )
    except (AttributeError, OSError):
        pass


def main() -> int:
    multiprocessing.freeze_support()
    _set_windows_app_id()

    app = QApplication(sys.argv)
    app.setApplicationName("GNSS Channel Inspector")
    app.setWindowIcon(app_icon())
    apply_light_theme(app)

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
