"""Workspace: file panel on the left (file buttons above the list, Process /
Stop / Export below it), preview of the selected file on the right (plot
views and Min / Max / Mean table), status bar at the bottom."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import matplotlib.transforms as mtransforms
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gnss_channel_inspector import plots
from gnss_channel_inspector.observations import ANDROID, detect_format
from gnss_channel_inspector.reports import (
    OBSERVATION_FILE_FILTER,
    expand_input_paths,
    report_paths,
    write_pdf_report,
    write_text_reports,
)
from gnss_channel_inspector.signals import TrackedSignalsResult
from gnss_channel_inspector.worker import ProcessRunner

# File list columns
COL_FILE, COL_FORMAT, COL_EPOCHS, COL_MEAN, COL_STATUS = range(5)

QUEUED, PROCESSING, DONE, FAILED, CANCELED = (
    "Queued", "Processing", "Done", "Error", "Canceled",
)
_STATUS_COLORS = {
    # status: (background, text)
    QUEUED: ("#F1EFE8", "#5F5E5A"),
    PROCESSING: ("#FAEEDA", "#854F0B"),
    DONE: ("#EAF3DE", "#27500A"),
    FAILED: ("#FCEBEB", "#A32D2D"),
    CANCELED: ("#F1EFE8", "#5F5E5A"),
}

_PREVIEW_RC = {
    **plots._PUBLICATION_RC,
    "font.size": 9,
    "axes.labelsize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
}


@dataclass
class FileEntry:
    path: str
    format_label: str  # "RINEX 3.05" or "Android raw"
    kind: str = "rinex"
    status: str = QUEUED
    progress: int = 0
    result: TrackedSignalsResult | None = None
    error: str = ""

    @property
    def name(self) -> str:
        return Path(self.path).name


def _swatch(color: str, width: int = 18, height: int = 4) -> QIcon:
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor(color))
    return QIcon(pixmap)


class TrackedSignalsWorkspace(QWidget):
    # Creates the runner that processes files outside the GUI process;
    # replaceable for tests.
    runner_factory = ProcessRunner

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

        self.files: list[FileEntry] = []
        self.current_view = "band"

        self._runner = None
        self._processing = False
        self._warnings: list[str] = []

        self._build_ui()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._poll_runner)
        self._update_actions()
        self._show_selected()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Actions carry the shortcuts and enabled state; the buttons in the
        # file panel show them.
        style = self.style()
        icon = style.standardIcon

        def action(text: str, pixmap, slot, tip: str, shortcut=None) -> QAction:
            act = QAction(icon(pixmap), text, self)
            act.setToolTip(tip + (f" ({QKeySequence(shortcut).toString()})" if shortcut else ""))
            act.triggered.connect(slot)
            if shortcut is not None:
                act.setShortcut(shortcut)
            self.addAction(act)
            return act

        sp = style.StandardPixmap
        self.add_files_action = action(
            "Add files", sp.SP_FileIcon, self.add_files_clicked,
            "Add RINEX 3/4 observation files or Android GnssLogger logs",
            QKeySequence.StandardKey.Open)
        self.add_folder_action = action(
            "Add folder", sp.SP_DirIcon, self.add_folder_clicked,
            "Add every RINEX observation file and GnssLogger log in a folder")
        self.remove_action = action(
            "Remove", sp.SP_TrashIcon, self.remove_selected,
            "Remove the selected files from the list", QKeySequence.StandardKey.Delete)
        self.clear_action = action(
            "Clear", sp.SP_DialogResetButton, self.clear_files, "Remove all files")
        self.process_action = action(
            "Process", sp.SP_MediaPlay, self.start_processing,
            "Count tracked signals in every file that isn't done yet", "F5")
        self.stop_action = action(
            "Stop", sp.SP_MediaStop, self.stop_processing, "Stop processing")
        self.export_action = action(
            "Export", sp.SP_DialogSaveButton, self.export_clicked,
            "Save the text reports and the PDF for all processed files",
            QKeySequence.StandardKey.Save)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        # Left: drop hint or file list
        self.file_stack = QStackedWidget()
        self.drop_hint = QLabel(
            "Drop RINEX 3/4 observation files,\nAndroid GnssLogger logs\nor folders here\n\n"
            "or use Add files / Add folder"
        )
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint.setObjectName("dropHint")
        self.file_table = QTableWidget(0, 5)
        self.file_table.setHorizontalHeaderLabels(["File", "Format", "Epochs", "Mean", "Status"])
        self.file_table.verticalHeader().setVisible(False)
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.file_table.setShowGrid(False)
        self.file_table.setAlternatingRowColors(True)
        self.file_table.setWordWrap(False)
        header = self.file_table.horizontalHeader()
        header.setSectionResizeMode(COL_FILE, QHeaderView.ResizeMode.Stretch)
        for column in (COL_FORMAT, COL_EPOCHS, COL_MEAN, COL_STATUS):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.file_table.itemSelectionChanged.connect(self._show_selected)
        self.file_stack.addWidget(self.drop_hint)
        self.file_stack.addWidget(self.file_table)

        def button(act: QAction, name: str = "panelButton") -> QToolButton:
            widget = QToolButton()
            widget.setDefaultAction(act)
            widget.setObjectName(name)
            widget.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            widget.setIconSize(QSize(16, 16))
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            return widget

        filePanel = QWidget()
        filePanel.setObjectName("filePanel")
        filePanel.setMinimumWidth(370)
        panelLayout = QVBoxLayout(filePanel)
        panelLayout.setContentsMargins(8, 8, 8, 8)
        panelLayout.setSpacing(6)
        fileButtons = QHBoxLayout()
        fileButtons.setSpacing(4)
        for act in (self.add_files_action, self.add_folder_action,
                    self.remove_action, self.clear_action):
            fileButtons.addWidget(button(act))
        panelLayout.addLayout(fileButtons)
        panelLayout.addWidget(self.file_stack, 1)
        runButtons = QHBoxLayout()
        runButtons.setSpacing(4)
        self.process_button = button(self.process_action, "primaryButton")
        runButtons.addWidget(self.process_button, 2)
        runButtons.addWidget(button(self.stop_action), 1)
        runButtons.addWidget(button(self.export_action), 1)
        panelLayout.addLayout(runButtons)
        splitter.addWidget(filePanel)

        # Right: preview
        preview = QWidget()
        previewLayout = QVBoxLayout(preview)
        previewLayout.setContentsMargins(12, 10, 12, 8)
        previewLayout.setSpacing(6)

        self.preview_title = QLabel()
        self.preview_title.setObjectName("previewTitle")
        self.preview_subtitle = QLabel()
        self.preview_subtitle.setObjectName("previewSubtitle")
        previewLayout.addWidget(self.preview_title)
        previewLayout.addWidget(self.preview_subtitle)

        self.view_tabs = QTabBar()
        self.view_tabs.setExpanding(False)
        self.view_tabs.setDrawBase(True)
        for key, name in plots.VIEWS.items():
            index = self.view_tabs.addTab(name)
            self.view_tabs.setTabData(index, key)
        self.view_tabs.currentChanged.connect(self._view_changed)
        previewLayout.addWidget(self.view_tabs)

        self.figure = Figure(figsize=(8, 4), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumHeight(220)
        self.plot_toolbar = NavigationToolbar2QT(self.canvas, self)
        self.plot_toolbar.setIconSize(QSize(16, 16))
        plotBox = QWidget()
        plotLayout = QVBoxLayout(plotBox)
        plotLayout.setContentsMargins(0, 0, 0, 0)
        plotLayout.setSpacing(0)
        plotLayout.addWidget(self.canvas, 1)
        plotLayout.addWidget(self.plot_toolbar)

        self.stats_table = QTableWidget(0, 4)
        self.stats_table.setHorizontalHeaderLabels(["Series", "Min", "Max", "Mean"])
        self.stats_table.verticalHeader().setVisible(False)
        self.stats_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.stats_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.stats_table.setShowGrid(False)
        self.stats_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stats_table.verticalHeader().setDefaultSectionSize(24)
        statsHeader = self.stats_table.horizontalHeader()
        statsHeader.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        statsHeader.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            statsHeader.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.stats_table.setColumnWidth(column, 80)
        self.stats_caption = QLabel()
        self.stats_caption.setObjectName("statsCaption")
        statsBox = QWidget()
        statsLayout = QVBoxLayout(statsBox)
        statsLayout.setContentsMargins(0, 6, 0, 0)
        statsLayout.setSpacing(4)
        statsLayout.addWidget(self.stats_caption)
        statsLayout.addWidget(self.stats_table, 1)

        previewSplitter = QSplitter(Qt.Orientation.Vertical)
        previewSplitter.setChildrenCollapsible(False)
        previewSplitter.addWidget(plotBox)
        previewSplitter.addWidget(statsBox)
        previewSplitter.setStretchFactor(0, 3)
        previewSplitter.setStretchFactor(1, 1)
        previewSplitter.setSizes([440, 190])
        previewLayout.addWidget(previewSplitter, 1)
        splitter.addWidget(preview)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 820])

        # Bottom: status
        statusBar = QWidget()
        statusBar.setObjectName("statusBar")
        statusLayout = QHBoxLayout(statusBar)
        statusLayout.setContentsMargins(10, 4, 10, 4)
        self.status_label = QLabel()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setTextVisible(True)
        statusLayout.addWidget(self.status_label, 1)
        statusLayout.addWidget(self.progress_bar)
        root.addWidget(statusBar)

    # ------------------------------------------------------------- files
    def add_paths(self, paths) -> list[str]:
        """Add files and folders (searched recursively). Returns the names of
        files skipped because they aren't uncompressed RINEX 3/4 observation
        files or Android raw logs. Files already in the list are ignored."""
        if self._processing:
            return []
        known = {Path(entry.path).resolve() for entry in self.files}
        skipped: list[str] = []
        firstNew = len(self.files)
        for path in expand_input_paths(paths):
            resolved = Path(path).resolve()
            if resolved in known:
                continue
            detected = detect_format(path)
            if detected is None:
                skipped.append(Path(path).name)
                continue
            known.add(resolved)
            self.files.append(
                FileEntry(path=str(path), format_label=detected.label, kind=detected.kind)
            )
            self._append_row(self.files[-1])
        self.file_stack.setCurrentIndex(1 if self.files else 0)
        if len(self.files) > firstNew and not self.file_table.selectedItems():
            self.file_table.selectRow(firstNew)
        self._update_actions()
        return skipped

    def _report_skipped(self, skipped: list[str]) -> None:
        if not skipped:
            return
        shown = "\n".join(skipped[:20]) + ("\n…" if len(skipped) > 20 else "")
        QMessageBox.warning(
            self,
            "Files skipped",
            f"{len(skipped)} file(s) aren't uncompressed RINEX 3/4 observation "
            f"files and were skipped:\n\n{shown}",
        )

    def add_files_clicked(self) -> None:
        fileNames, _ = QFileDialog.getOpenFileNames(
            self, "Add RINEX observation files", "", OBSERVATION_FILE_FILTER
        )
        if fileNames:
            self._report_skipped(self.add_paths(fileNames))

    def add_folder_clicked(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add folder")
        if folder:
            self._report_skipped(self.add_paths([folder]))

    def remove_selected(self) -> None:
        if self._processing:
            return
        rows = sorted({index.row() for index in self.file_table.selectedIndexes()},
                      reverse=True)
        for row in rows:
            del self.files[row]
            self.file_table.removeRow(row)
        self.file_stack.setCurrentIndex(1 if self.files else 0)
        self._update_actions()
        self._show_selected()

    def clear_files(self) -> None:
        if self._processing:
            return
        self.files.clear()
        self.file_table.setRowCount(0)
        self.file_stack.setCurrentIndex(0)
        self._update_actions()
        self._show_selected()

    # ---------------------------------------------------- drag and drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and not self._processing:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        self._report_skipped(self.add_paths(paths))

    # ------------------------------------------------------------ table
    def _append_row(self, entry: FileEntry) -> None:
        row = self.file_table.rowCount()
        self.file_table.insertRow(row)
        nameItem = QTableWidgetItem(entry.name)
        nameItem.setToolTip(entry.path)
        self.file_table.setItem(row, COL_FILE, nameItem)
        self.file_table.setItem(row, COL_FORMAT, QTableWidgetItem(entry.format_label))
        for column in (COL_EPOCHS, COL_MEAN, COL_STATUS):
            self.file_table.setItem(row, column, QTableWidgetItem(""))
        self._refresh_row(row)

    def _refresh_row(self, row: int) -> None:
        entry = self.files[row]
        result = entry.result
        self.file_table.item(row, COL_EPOCHS).setText(
            str(result.EpochCount) if result else ""
        )
        self.file_table.item(row, COL_MEAN).setText(
            f"{result.MeanSignals:.1f}" if result else ""
        )
        text = entry.status
        if entry.status == PROCESSING:
            text = f"{entry.progress}%"
        statusItem = self.file_table.item(row, COL_STATUS)
        statusItem.setText(text)
        background, foreground = _STATUS_COLORS[entry.status]
        statusItem.setBackground(QColor(background))
        statusItem.setForeground(QColor(foreground))
        statusItem.setToolTip(entry.error)
        for column in (COL_EPOCHS, COL_MEAN):
            self.file_table.item(row, column).setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )

    def selected_row(self) -> int | None:
        rows = sorted({index.row() for index in self.file_table.selectedIndexes()})
        return rows[0] if rows else None

    # ------------------------------------------------------- processing
    def _update_actions(self) -> None:
        busy = self._processing
        pending = any(entry.status != DONE for entry in self.files)
        done = any(entry.result is not None for entry in self.files)
        for act in (self.add_files_action, self.add_folder_action,
                    self.remove_action, self.clear_action):
            act.setEnabled(not busy)
        self.process_action.setEnabled(not busy and pending)
        self.stop_action.setEnabled(busy)
        self.export_action.setEnabled(not busy and done)
        self._update_status()

    def _update_status(self) -> None:
        total = len(self.files)
        done = sum(entry.status == DONE for entry in self.files)
        failed = sum(entry.status == FAILED for entry in self.files)
        if total == 0:
            self.status_label.setText(
                "Add RINEX 3/4 observation files or Android raw logs to begin."
            )
            self.progress_bar.setValue(0)
            return
        running = [e for e in self.files if e.status == PROCESSING]
        text = f"{total} file(s) · {done} done"
        if failed:
            text += f" · {failed} with errors"
        if len(running) == 1:
            text = f"Processing {running[0].name} · " + text
        elif running:
            text = f"Processing {len(running)} files in parallel · " + text
        self.status_label.setText(text)
        jobs = getattr(self, "_job_count", 0)
        if self._processing and jobs:
            finished = getattr(self, "_jobs_finished", 0)
            partial = sum(e.progress for e in running) / 100
            self.progress_bar.setValue(int(100 * (finished + partial) / jobs))
        else:
            self.progress_bar.setValue(int(100 * done / total))

    def start_processing(self) -> None:
        """Process every file that isn't done yet, in worker processes.

        The window only collects progress and results; plots are drawn after
        the run has finished (or when you click a finished file)."""
        if self._processing:
            return
        jobs = [(row, entry.path) for row, entry in enumerate(self.files)
                if entry.status != DONE]
        if not jobs:
            return
        for row, _ in jobs:
            entry = self.files[row]
            entry.status, entry.progress, entry.error, entry.result = QUEUED, 0, "", None
            self._refresh_row(row)
        self._processing = True
        self._warnings = []
        self._job_count = len(jobs)
        self._jobs_finished = 0
        self._update_actions()
        self._show_selected()
        self._runner = self.runner_factory(jobs)
        self._poll_timer.start()

    def stop_processing(self) -> None:
        if self._processing and self._runner is not None:
            self._runner.cancel()
            self.stop_action.setEnabled(False)
            self.status_label.setText("Stopping…")

    def _poll_runner(self) -> None:
        runner = self._runner
        if runner is None:
            return
        for kind, row, value in runner.messages():
            if row >= len(self.files) or self.files[row].status not in (QUEUED, PROCESSING):
                continue
            self.files[row].status = PROCESSING
            self.files[row].progress = value if kind == "progress" else 0
            self._refresh_row(row)
        for row, status, payload in runner.finished():
            self._finish_file(row, status, payload)
        self._update_status()
        if not runner.running:
            self._finish_run()

    def _finish_file(self, row: int, status: str, payload) -> None:
        if row >= len(self.files):
            return
        entry = self.files[row]
        entry.status = status
        entry.progress = 100 if status == DONE else 0
        entry.result = payload if status == DONE else None
        entry.error = payload if status == FAILED else ""
        if status == FAILED:
            self._warnings.append(f"{entry.name}: {payload}")
        self._jobs_finished = getattr(self, "_jobs_finished", 0) + 1
        self._refresh_row(row)

    def _finish_run(self) -> None:
        self._poll_timer.stop()
        if self._runner is not None:
            self._runner.shutdown()
            self._runner = None
        self._processing = False
        self._update_actions()
        self._show_selected()  # plots are drawn once processing has finished
        if self._warnings:
            QMessageBox.warning(
                self,
                "Processing",
                "Some files couldn't be processed:\n\n" + "\n".join(self._warnings[:10]),
            )

    def wait_for_processing(self, timeout: float = 600.0) -> None:
        """Block until a run started with start_processing() has finished
        (for scripts and tests)."""
        deadline = time.monotonic() + timeout
        while self._processing and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)

    # ---------------------------------------------------------- preview
    def _view_changed(self, index: int) -> None:
        self.current_view = self.view_tabs.tabData(index) or "band"
        self._show_selected()

    def set_view(self, view: str) -> None:
        for index in range(self.view_tabs.count()):
            if self.view_tabs.tabData(index) == view:
                self.view_tabs.setCurrentIndex(index)
                return
        raise ValueError(f"Unknown view: {view}")

    def _show_selected(self) -> None:
        row = self.selected_row()
        entry = self.files[row] if row is not None and row < len(self.files) else None
        self.figure.clear()
        self.stats_table.setRowCount(0)
        self.stats_caption.setText("")

        if entry is None:
            self.preview_title.setText("No file selected")
            self.preview_subtitle.setText(
                "Select a file to see its tracked signals and statistics."
            )
            self.canvas.draw_idle()
            return

        self.preview_title.setText(entry.name)
        result = entry.result
        if result is None:
            message = {
                QUEUED: ("Waiting to be processed." if self._processing
                         else "Not processed yet. Click Process."),
                PROCESSING: "Processing… The plot appears when processing finishes.",
                FAILED: f"This file couldn't be processed: {entry.error}",
                CANCELED: "Processing was stopped before this file finished.",
            }.get(entry.status, "")
            self.preview_subtitle.setText(message)
            self.canvas.draw_idle()
            return

        if entry.kind == ANDROID:
            source = f"Device {' '.join(result.Receiver.split()) or 'unknown'}"
        else:
            receiver = " ".join(result.Receiver[:20].split()) or "unknown"
            antenna = " ".join(result.Antenna[:20].split()) or "unknown"
            source = f"Receiver {receiver}   ·   Antenna {antenna}"
        self.preview_subtitle.setText(
            f"{source}   ·   {result.EpochCount} epochs   ·   {entry.format_label}"
        )

        series = plots.series_for_view(result, self.current_view)
        with matplotlib.rc_context(_PREVIEW_RC):
            ax = self.figure.add_subplot()
            plots.draw_time_series(
                ax,
                result,
                series,
                "Satellites" if self.current_view == "signal" else "Tracked signals",
            )
            many = len(series) > 7
            # Leave room for the Total line's min / max labels next to the axes.
            labelRoom = 0.62 if any(label == "Total" for label, *_ in series) else 0.05
            ax.legend(
                loc="upper left",
                bbox_to_anchor=(1.0, 1.0),
                bbox_transform=ax.transAxes + mtransforms.ScaledTranslation(
                    labelRoom, 0, self.figure.dpi_scale_trans
                ),
                frameon=False,
                ncol=2 if len(series) > 16 else 1,
                fontsize=7 if many else 8,
                handlelength=1.4,
            )
        self.canvas.draw_idle()

        what = ("satellites tracking each signal" if self.current_view == "signal"
                else "tracked signals")
        self.stats_caption.setText(
            f"Number of {what} per epoch, over {result.EpochCount} epochs"
        )
        stats = plots.series_statistics(series)
        self.stats_table.setRowCount(len(stats))
        for row, (label, color, values) in enumerate(stats):
            labelItem = QTableWidgetItem(_swatch(color), label)
            self.stats_table.setItem(row, 0, labelItem)
            cells = ("-", "-", "-") if values is None else (
                str(values[0]), str(values[1]), f"{values[2]:.2f}"
            )
            for column, text in enumerate(cells, start=1):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.stats_table.setItem(row, column, item)

    # ----------------------------------------------------------- export
    def processed_results(self) -> list[tuple[str, TrackedSignalsResult]]:
        return [(entry.name, entry.result) for entry in self.files if entry.result is not None]

    def _version(self) -> str:
        window = self.window()
        if hasattr(window, "AppVersionInfo"):
            return window.AppVersionInfo()
        from gnss_channel_inspector import __version__

        return __version__

    def export_to(self, fileName: str) -> list[str]:
        """Write the four text reports and the PDF for every processed file."""
        results = self.processed_results()
        written = write_text_reports(fileName, results, self._version())
        written.append(write_pdf_report(fileName, results))
        return written

    def export_clicked(self) -> None:
        if not self.processed_results():
            return
        fileName, _ = QFileDialog.getSaveFileName(
            self, "Export reports", "tracked_signals.txt", "Text files (*.txt)"
        )
        if not fileName:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            written = self.export_to(fileName)
        except Exception as ex:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Export", f"Couldn't export the reports.\n\n{ex}")
            return
        QApplication.restoreOverrideCursor()
        folder = str(Path(report_paths(fileName)["total"]).parent)
        QMessageBox.information(
            self,
            "Export",
            f"Saved {len(written)} files to {folder}:\n\n"
            + "\n".join(Path(path).name for path in written),
        )
