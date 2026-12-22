"""Supported input formats and the single entry point that processes any of
them: RINEX 3/4 observation files and Android GnssLogger raw logs."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gnss_channel_inspector.android_raw import is_android_raw_log, process_android_raw_file
from gnss_channel_inspector.signals import TrackedSignalsResult, process_tracked_signals_file

RINEX, ANDROID = "rinex", "android"


@dataclass(frozen=True)
class ObservationFormat:
    kind: str  # RINEX or ANDROID
    label: str  # shown in the file list, e.g. "RINEX 3.05" or "Android raw"


def rinex_version(filePath: str | os.PathLike[str]) -> float:
    """RINEX version of an observation file, or 0.0 if it isn't one.

    Only uncompressed observation files are recognised; Hatanaka, gzip and
    navigation files return 0.0.
    """
    try:
        with open(filePath, "r", encoding="utf-8-sig", errors="strict") as file:
            firstLine = file.readline(200)
    except (OSError, UnicodeDecodeError):
        return 0.0
    if "RINEX VERSION / TYPE" not in firstLine:
        return 0.0
    if firstLine[20:21].upper() != "O":
        return 0.0
    try:
        return float(firstLine[:9])
    except ValueError:
        return 0.0


def detect_format(filePath: str | os.PathLike[str]) -> ObservationFormat | None:
    """Format of a supported input file, or None (empty, compressed, RINEX 2,
    navigation, or any other file)."""
    try:
        if Path(filePath).stat().st_size <= 0:
            return None
    except OSError:
        return None
    version = rinex_version(filePath)
    if 3.0 <= version < 5.0:
        return ObservationFormat(RINEX, f"RINEX {version:.2f}")
    if version == 0.0 and is_android_raw_log(filePath):
        return ObservationFormat(ANDROID, "Android raw")
    return None


def process_observation_file(
    path: str,
    progress_cb: Callable[[int], None] | None = None,
    cancel_event=None,
) -> TrackedSignalsResult:
    """Count tracked signals per epoch in a RINEX 3/4 file or a GnssLogger log."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"File not found: {path}")
    detected = detect_format(path)
    if detected is None:
        raise ValueError(
            f"{Path(path).name} isn't an uncompressed RINEX 3/4 observation file "
            "or an Android raw log."
        )
    if detected.kind == ANDROID:
        return process_android_raw_file(path, progress_cb, cancel_event)
    return process_tracked_signals_file(path, progress_cb, cancel_event)
