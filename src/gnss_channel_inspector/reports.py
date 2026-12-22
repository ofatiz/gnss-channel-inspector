"""Input-file detection and report export (text files and PDF), without GUI."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from gnss_channel_inspector.android_raw import is_android_raw_log
from gnss_channel_inspector.observations import detect_format, rinex_version  # noqa: F401
from gnss_channel_inspector.signals import (
    TrackedSignalsResult,
    format_per_frequency_lines,
    format_per_rf_band_lines,
    format_per_signal_lines,
    format_tracked_signals_lines,
)

# Uncompressed RINEX 3/4 observation files (long names *.rnx, short names
# *.yyO) and Android GnssLogger raw logs (*.txt).
OBSERVATION_FILE_FILTER = (
    "GNSS observation files (*.rnx *.RNX *.??o *.??O *.txt *.TXT);;"
    "RINEX observation files (*.rnx *.RNX *.??o *.??O);;"
    "Android GnssLogger logs (*.txt *.TXT *.csv *.log);;"
    "All files (*)"
)

# key -> (file suffix, file title, formatter). "total" is written to the
# chosen name itself, the others next to it with their suffix.
REPORTS = {
    "total": ("", "Tracked Signals per Epoch File", format_tracked_signals_lines),
    "signal": (
        "_PerSignal.txt",
        "Satellites per Signal per Epoch File",
        format_per_signal_lines,
    ),
    "frequency": (
        "_PerFrequency.txt",
        "Signals per Center Frequency per Epoch File",
        format_per_frequency_lines,
    ),
    "band": (
        "_PerRFBand.txt",
        "Signals per RF Band per Epoch File",
        format_per_rf_band_lines,
    ),
}
PDF_SUFFIX = "_Plots.pdf"


def is_supported_observation_file(filePath: str | os.PathLike[str]) -> bool:
    """Uncompressed RINEX 3/4 observation file or Android GnssLogger raw log."""
    return detect_format(filePath) is not None


def _looks_like_observation_name(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix == ".rnx" or (len(suffix) == 4 and suffix[1:3].isdigit() and suffix[3] == "o"):
        return True
    # Text files are only taken if they really are GnssLogger raw logs, so
    # reports and notes in the folder aren't listed as skipped.
    return suffix in (".txt", ".csv", ".log") and is_android_raw_log(path)


def expand_input_paths(paths: Iterable[str | os.PathLike[str]]) -> list[str]:
    """Files are kept as given; folders are searched (recursively) for RINEX
    observation files (``*.rnx``, ``*.yyO``) and GnssLogger raw logs
    (``*.txt``, ``*.csv``, ``*.log`` with ``Raw`` records)."""
    expanded: list[str] = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            expanded.extend(
                str(candidate)
                for candidate in sorted(path.rglob("*"))
                if candidate.is_file() and _looks_like_observation_name(candidate)
            )
        else:
            expanded.append(str(path))
    return expanded


def build_report_lines(
    results: list[tuple[str, TrackedSignalsResult]],
    version: str,
) -> dict[str, list[str]]:
    """All four text reports, one block per processed file."""
    reports: dict[str, list[str]] = {}
    for key, (_, title, formatter) in REPORTS.items():
        lines = [
            "GNSS Channel Inspector v" + version + " " + title,
            "### Reserved ###",
            "### Reserved ###",
        ]
        for fileName, result in results:
            lines.extend(formatter(fileName, result))
        reports[key] = lines
    return reports


def report_paths(fileName: str) -> dict[str, str]:
    """Output paths for a chosen ``<name>.txt`` (keys of REPORTS + "pdf")."""
    if Path(fileName).suffix == "":
        fileName += ".txt"
    base = str(Path(fileName).with_suffix(""))
    paths = {key: (fileName if key == "total" else base + suffix)
             for key, (suffix, _, _) in REPORTS.items()}
    paths["pdf"] = base + PDF_SUFFIX
    return paths


def write_text_reports(
    fileName: str,
    results: list[tuple[str, TrackedSignalsResult]],
    version: str,
) -> list[str]:
    """Write the four text reports. Returns the written paths."""
    paths = report_paths(fileName)
    written: list[str] = []
    for key, lines in build_report_lines(results, version).items():
        with open(paths[key], "w", encoding="utf-8", newline="\n") as file:
            for line in lines:
                file.write(line + "\n")
        written.append(paths[key])
    return written


def write_pdf_report(
    fileName: str,
    results: list[tuple[str, TrackedSignalsResult]],
) -> str:
    """Write the PDF with one figure page per processed file."""
    from gnss_channel_inspector.plots import write_tracked_signals_pdf

    path = report_paths(fileName)["pdf"]
    write_tracked_signals_pdf(path, results)
    return path
