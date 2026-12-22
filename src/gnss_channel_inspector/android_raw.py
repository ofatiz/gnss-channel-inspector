"""Android raw GNSS measurement logs (GnssLogger ``Raw`` records).

A GnssLogger log is a text file with comment lines (``#``) and records of
several types. Each ``Raw`` record is one GNSS measurement: one signal of one
satellite in one epoch. Its columns are named in the ``# Raw,...`` header
line, which is used to read them, so logs from different app versions work.

Every reported ``Raw`` record counts as a tracked signal, consistent with the
RINEX rule (a signal is tracked when any of its C/L/D/S observations exists;
Android reports C/N0 for every measurement).

The signal of a record is built from ``ConstellationType`` (system),
``CarrierFrequencyHz`` (band) and ``CodeType`` (RINEX attribute letter), e.g.
GPS + 1176.45 MHz + Q -> ``G_5Q``. The result is the same
``TrackedSignalsResult`` as for RINEX files, so reports and plots are shared.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime, timedelta

from gnss_channel_inspector.signals import (
    TrackedSignalsCancelled,
    TrackedSignalsEpoch,
    TrackedSignalsResult,
    order_systems,
)

HEADER_SCAN_LINES = 100
_GPS_EPOCH = datetime(1980, 1, 6)
_DEFAULT_LEAP_SECONDS = 18  # GPST - UTC since 2017

# android.location.GnssStatus constellation types -> RINEX system letters
_SYSTEMS = {"1": "G", "2": "S", "3": "R", "4": "J", "5": "C", "6": "E", "7": "I"}

# (center frequency MHz, RINEX band digit) per system. GLONASS FDMA bands are
# handled by range in _band_digit.
_BANDS: dict[str, tuple[tuple[float, str], ...]] = {
    "G": ((1575.42, "1"), (1227.60, "2"), (1176.45, "5")),
    "J": ((1575.42, "1"), (1227.60, "2"), (1176.45, "5"), (1278.75, "6")),
    "E": ((1575.42, "1"), (1176.45, "5"), (1207.14, "7"), (1191.795, "8"), (1278.75, "6")),
    "C": ((1561.098, "2"), (1575.42, "1"), (1176.45, "5"), (1207.14, "7"),
          (1268.52, "6"), (1191.795, "8")),
    "I": ((1176.45, "5"), (2492.028, "9"), (1575.42, "1")),
    "S": ((1575.42, "1"), (1176.45, "5")),
    "R": ((1202.025, "3"),),
}
_FREQUENCY_TOLERANCE_MHZ = 1.0
_GLONASS_G1_RANGE = (1592.0, 1610.0)
_GLONASS_G2_RANGE = (1237.0, 1254.0)

# Band assumed when CarrierFrequencyHz is missing (older Android versions):
# the L1-band signal every phone tracks.
_DEFAULT_BAND = {"G": "1", "J": "1", "E": "1", "S": "1", "I": "5", "R": "1", "C": "2"}

# Attribute assumed when CodeType is missing (Android < 10).
_DEFAULT_CODE = {
    ("G", "1"): "C", ("G", "2"): "L", ("G", "5"): "Q",
    ("J", "1"): "C", ("J", "2"): "L", ("J", "5"): "Q", ("J", "6"): "L",
    ("E", "1"): "C", ("E", "5"): "Q", ("E", "7"): "Q", ("E", "8"): "Q", ("E", "6"): "C",
    ("C", "2"): "I", ("C", "1"): "P", ("C", "5"): "P", ("C", "7"): "I", ("C", "6"): "I",
    ("C", "8"): "P",
    ("R", "1"): "C", ("R", "2"): "C", ("R", "3"): "Q",
    ("I", "5"): "A", ("I", "9"): "A", ("I", "1"): "D",
    ("S", "1"): "C", ("S", "5"): "I",
}
_BAND_ORDER = "1256789"


def read_header(path: str | os.PathLike[str]) -> dict[str, str] | None:
    """If ``path`` is a GnssLogger log with Raw records, return its header
    information (``Manufacturer``, ``Model``, ``Version``, ...); else None."""
    info: dict[str, str] = {}
    found = False
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            for _, line in zip(range(HEADER_SCAN_LINES), file):
                if line.startswith(("# Raw,", "Raw,")):
                    found = True
                if line.startswith("# Version:"):
                    info.update(_parse_version_line(line))
    except OSError:
        return None
    return info if found else None


def is_android_raw_log(path: str | os.PathLike[str]) -> bool:
    return read_header(path) is not None


def _parse_version_line(line: str) -> dict[str, str]:
    """``# Version: v3.1 Platform: 16 Manufacturer: samsung Model: SM-S921B
    GNSS Hardware Model Name: ...`` -> {"Version": "v3.1", ...}."""
    keys = ("Version", "Platform", "Manufacturer", "Model", "GNSS Hardware Model Name")
    text = line.lstrip("#").strip()
    positions = sorted(
        (text.find(key + ":"), key) for key in keys if text.find(key + ":") >= 0
    )
    info: dict[str, str] = {}
    for index, (start, key) in enumerate(positions):
        end = positions[index + 1][0] if index + 1 < len(positions) else len(text)
        info[key] = text[start + len(key) + 1:end].strip()
    return info


def device_name(header: dict[str, str]) -> str:
    name = " ".join(part for part in (header.get("Manufacturer"), header.get("Model")) if part)
    return name or "Android device"


def _band_digit(system: str, frequencyMHz: float | None) -> str:
    if frequencyMHz is None:
        return _DEFAULT_BAND.get(system, "1")
    if system == "R":
        if _GLONASS_G1_RANGE[0] <= frequencyMHz <= _GLONASS_G1_RANGE[1]:
            return "1"
        if _GLONASS_G2_RANGE[0] <= frequencyMHz <= _GLONASS_G2_RANGE[1]:
            return "2"
    best = None
    for center, digit in _BANDS.get(system, ()):
        distance = abs(frequencyMHz - center)
        if distance <= _FREQUENCY_TOLERANCE_MHZ and (best is None or distance < best[0]):
            best = (distance, digit)
    return best[1] if best else "0"  # "0": unknown band, grouped as "Other"


def signal_id(constellationType: str, frequencyHz: str, codeType: str) -> tuple[str, str] | None:
    """(system letter, signal) of a Raw record, e.g. ("G", "5Q"); None for an
    unknown constellation."""
    system = _SYSTEMS.get(constellationType.strip())
    if system is None:
        return None
    try:
        frequencyMHz = float(frequencyHz) / 1e6 if frequencyHz.strip() else None
    except ValueError:
        frequencyMHz = None
    band = _band_digit(system, frequencyMHz)
    code = codeType.strip()[:1].upper() if codeType.strip() else ""
    if not code:
        code = _DEFAULT_CODE.get((system, band), "X")
    return system, band + code


def _epoch_time(fields: dict[str, str]) -> datetime | None:
    """GPS time of a Raw record: TimeNanos - (FullBiasNanos + BiasNanos);
    falls back to utcTimeMillis + leap seconds when the bias is unknown."""
    try:
        timeNanos = int(fields["TimeNanos"])
        fullBias = fields.get("FullBiasNanos", "").strip()
        if fullBias:
            bias = float(fields.get("BiasNanos") or 0.0)
            gpsNanos = timeNanos - int(fullBias) - bias
            return _GPS_EPOCH + timedelta(milliseconds=round(gpsNanos / 1e6))
        utcMillis = int(fields["utcTimeMillis"])
        leap = int(fields.get("LeapSecond") or _DEFAULT_LEAP_SECONDS)
        utc = datetime(1970, 1, 1) + timedelta(milliseconds=utcMillis)
        return utc + timedelta(seconds=leap)
    except (KeyError, ValueError, TypeError):
        return None


def _signal_sort_key(column: str) -> tuple:
    system, _, signal = column.rpartition("_")
    band = signal[:1]
    return (_BAND_ORDER.find(band) if band in _BAND_ORDER else 99, signal)


def process_android_raw_file(
    path: str,
    progress_cb: Callable[[int], None] | None = None,
    cancel_event=None,
) -> TrackedSignalsResult:
    """Count tracked signals per epoch in a GnssLogger log (every Raw record
    is one tracked signal of one satellite)."""
    header = read_header(path) or {}
    result = TrackedSignalsResult(
        Receiver=device_name(header),
        Antenna="internal",
        TimeSystem="GPS",
    )
    totalBytes = max(os.path.getsize(path), 1)
    bytesRead = 0
    lastProgress = -1

    columns: list[str] | None = None
    epochs: dict[int, tuple[datetime, dict[tuple[str, str], set[str]]]] = {}
    systemsSeen: set[str] = set()
    signalsSeen: set[str] = set()

    with open(path, encoding="utf-8", errors="replace") as file:
        for lineNumber, line in enumerate(file):
            bytesRead += len(line)
            if (lineNumber & 0x3FF) == 0:
                if cancel_event is not None and cancel_event.is_set():
                    raise TrackedSignalsCancelled()
                if progress_cb is not None:
                    progress = min(int(bytesRead * 100 / totalBytes), 99)
                    if progress != lastProgress:
                        lastProgress = progress
                        progress_cb(progress)

            if line.startswith("# Raw,"):
                columns = [name.strip() for name in line[2:].rstrip("\r\n").split(",")]
                continue
            if not line.startswith("Raw,") or columns is None:
                continue

            fields = dict(zip(columns, line.rstrip("\r\n").split(",")))
            identified = signal_id(
                fields.get("ConstellationType", ""),
                fields.get("CarrierFrequencyHz", ""),
                fields.get("CodeType", ""),
            )
            if identified is None:
                continue
            try:
                key = int(fields["TimeNanos"])
            except (KeyError, ValueError):
                continue
            if key not in epochs:
                epochTime = _epoch_time(fields)
                if epochTime is None:
                    continue
                epochs[key] = (epochTime, {})
            system, signal = identified
            satellite = (system, fields.get("Svid", "").strip())
            epochs[key][1].setdefault(satellite, set()).add(signal)

    for _, (epochTime, satellites) in sorted(epochs.items(), key=lambda item: item[1][0]):
        row = TrackedSignalsEpoch(Epoch=epochTime, Satellites=len(satellites))
        for (system, _), signals in satellites.items():
            row.SignalsBySystem[system] = row.SignalsBySystem.get(system, 0) + len(signals)
            systemsSeen.add(system)
            for signal in signals:
                column = system + "_" + signal
                row.SatellitesBySignal[column] = row.SatellitesBySignal.get(column, 0) + 1
                signalsSeen.add(column)
        result.Epochs.append(row)

    result.Systems = order_systems(systemsSeen)
    result.SignalColumns = [
        column
        for system in result.Systems
        for column in sorted(
            (c for c in signalsSeen if c.rpartition("_")[0] == system), key=_signal_sort_key
        )
    ]
    return result
