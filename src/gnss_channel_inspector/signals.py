"""Epoch-wise tracked-signal counting for RINEX 3/4 observation files.

A *signal* is a band + tracking attribute pair taken from the RINEX 3
observation code (``C1C`` -> ``1C``, ``L5Q`` -> ``5Q``). For a satellite in
an epoch the signal is tracked when at least one of its pseudorange (C),
carrier phase (L), Doppler (D) or signal strength (S) fields is present,
i.e. not blank and not zero.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

_OBS_SLOT_LENGTH = 16
_OBS_VALUE_LENGTH = 14
_SYSTEM_ORDER = ("G", "R", "E", "C", "J", "I", "S")


class TrackedSignalsCancelled(Exception):
    pass


@dataclass
class TrackedSignalsEpoch:
    Epoch: datetime
    Satellites: int
    SignalsBySystem: dict[str, int] = field(default_factory=dict)
    # Satellites tracking each signal, keyed "<system>_<signal>" (e.g. G_1C).
    SatellitesBySignal: dict[str, int] = field(default_factory=dict)

    @property
    def Signals(self) -> int:
        return sum(self.SignalsBySystem.values())


@dataclass
class TrackedSignalsResult:
    Epochs: list[TrackedSignalsEpoch] = field(default_factory=list)
    Systems: list[str] = field(default_factory=list)
    SignalColumns: list[str] = field(default_factory=list)
    Receiver: str = "N/A"
    Antenna: str = "N/A"
    # Time system of the epochs, from "TIME OF FIRST OBS" (GPS, GAL, BDT, ...).
    TimeSystem: str = "GPS"

    @property
    def EpochCount(self) -> int:
        return len(self.Epochs)

    @property
    def MeanSignals(self) -> float:
        if not self.Epochs:
            return 0.0
        return sum(e.Signals for e in self.Epochs) / len(self.Epochs)

    @property
    def MinSignals(self) -> int:
        return min((e.Signals for e in self.Epochs), default=0)

    @property
    def MaxSignals(self) -> int:
        return max((e.Signals for e in self.Epochs), default=0)


def observation_values(satelliteDataLine: str, count: int) -> list[float | None]:
    """The ``count`` observation values of a RINEX 3/4 satellite line
    (``None`` for a blank or unreadable field).

    A field is F14.3 (value) followed by the LLI and SSI flags, 16 characters
    in all. Some converters (e.g. GnssLogger) write values that don't fit in
    14 characters, such as a carrier phase of ``-4297678484.397``, which
    shifts every later field on the line. Each value is therefore located by
    its decimal point (F14.3 always has three decimals), and the next field is
    taken to start after that value's LLI and SSI flags. Well-formed lines are
    read exactly as with fixed columns.
    """
    values: list[float | None] = []
    cursor = 3
    lineLength = len(satelliteDataLine)
    for _ in range(count):
        if cursor >= lineLength:
            values.append(None)
            continue
        field = satelliteDataLine[cursor:cursor + _OBS_VALUE_LENGTH]
        if not field.strip():
            values.append(None)
            cursor += _OBS_SLOT_LENGTH
            continue
        # Normally the point is at cursor + 10; allow a few overflowing digits.
        dot = satelliteDataLine.find(".", cursor, cursor + _OBS_VALUE_LENGTH + 3)
        if dot < 0:
            values.append(None)
            cursor += _OBS_SLOT_LENGTH
            continue
        end = min(dot + 4, lineLength)
        try:
            values.append(float(satelliteDataLine[cursor:end]))
        except ValueError:
            values.append(None)
        cursor = max(end + 2, cursor + _OBS_SLOT_LENGTH)
    return values


def count_tracked_signals(
    satelliteDataLine: str,
    obsCodes: list[str],
) -> set[str]:
    """Return the tracked signal ids (e.g. ``{"1C", "5Q"}``) in one line.

    ``obsCodes`` are the header observation codes of the satellite's system,
    either bare (``C1C``) or prefixed (``G_C1C``). A signal is tracked when
    any of its observations is present (not blank and not zero).
    """
    tracked: set[str] = set()
    for code, value in zip(obsCodes, observation_values(satelliteDataLine, len(obsCodes))):
        obsCode = code.rsplit("_", 1)[-1]
        if len(obsCode) < 3 or value is None:
            continue
        if value != 0 and not math.isnan(value):
            tracked.add(obsCode[1:3])
    return tracked


def parse_obs_types(headerLines: list[str]) -> dict[str, list[str]]:
    """Observation codes per system from "SYS / # / OBS TYPES" header lines.

    A system with more than 13 codes continues on lines whose first column is
    blank.
    """
    obsTypes: dict[str, list[str]] = {}
    system = ""
    for line in headerLines:
        if line[0:1].strip():
            system = line[0:1]
            obsTypes[system] = []
        if not system:
            continue
        obsTypes[system].extend(line[7:58].split())
    return obsTypes


def parse_epoch_line(line: str) -> tuple[datetime, int, int] | None:
    """Parse a RINEX 3/4 epoch record: ``(epoch, flag, satellite count)``."""
    try:
        year = int(line[1:6])
        month = int(line[6:9])
        day = int(line[9:12])
        hour = int(line[12:15])
        minute = int(line[15:18])
        second = float(line[18:29])
        flag = int(line[29:32])
        satelliteCount = int(line[32:35])
        whole = math.floor(second)
        epoch = datetime(year, month, day, hour, minute, whole) + timedelta(
            microseconds=round((second - whole) * 1_000_000)
        )
    except ValueError:
        return None
    return epoch, flag, satelliteCount


def order_systems(systems) -> list[str]:
    present = set(systems)
    ordered = [system for system in _SYSTEM_ORDER if system in present]
    ordered.extend(sorted(present.difference(_SYSTEM_ORDER)))
    return ordered


def process_tracked_signals_file(
    file: str,
    progress_cb: Callable[[int], None] | None = None,
    cancel_event=None,
) -> TrackedSignalsResult:
    """Count tracked signals per epoch for every satellite in ``file``.

    ``file`` is an uncompressed RINEX 3/4 observation file. Systems are the
    RINEX system letters (G, R, E, C, J, I, S); BeiDou is one system.
    """

    def throw_if_canceled() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise TrackedSignalsCancelled()

    throw_if_canceled()
    return _process_rinex(file, progress_cb, throw_if_canceled)


def _process_rinex(
    rinexFile: str,
    progress_cb,
    throw_if_canceled,
) -> TrackedSignalsResult:
    result = TrackedSignalsResult()

    totalBytes = max(os.path.getsize(rinexFile), 1)
    bytesRead = 0
    lastProgress = -1

    systemsSeen: set[str] = set()
    signalsSeen: set[str] = set()

    def report(progressBytes: int) -> None:
        nonlocal lastProgress
        if progress_cb is None:
            return
        progress = min(int(progressBytes * 100 / totalBytes), 99)
        if progress != lastProgress:
            lastProgress = progress
            progress_cb(progress)

    with open(rinexFile, "r", encoding="utf-8-sig", newline=None) as reader:
        obsTypesHeaderLines: list[str] = []

        for rawLine in reader:
            throw_if_canceled()
            currentLine = rawLine.rstrip("\r\n")
            bytesRead += len(currentLine) + 1
            label = currentLine[60:]

            if "END OF HEADER" in label:
                break
            if "SYS / # / OBS TYPES" in label:
                obsTypesHeaderLines.append(currentLine)
            elif "REC # / TYPE / VERS" in label:
                if currentLine[20:60].strip():
                    result.Receiver = currentLine[20:60]
            elif "ANT # / TYPE" in label:
                if currentLine[20:60].strip():
                    result.Antenna = currentLine[20:60]
            elif "TIME OF FIRST OBS" in label:
                if currentLine[48:51].strip():
                    result.TimeSystem = currentLine[48:51].strip()

        obsTypes = parse_obs_types(obsTypesHeaderLines)

        for rawLine in reader:
            throw_if_canceled()
            bytesRead += len(rawLine)

            if not rawLine.startswith(">"):
                continue

            parsed = parse_epoch_line(rawLine.rstrip("\r\n"))
            if parsed is None:
                continue
            epochDate, epochFlag, satelliteCount = parsed

            # Flags other than 0 (power failure, event records, ...) are not
            # observation epochs. Their following lines do not start with
            # ">" and are skipped by this loop.
            if epochFlag != 0:
                continue

            epochRow = TrackedSignalsEpoch(Epoch=epochDate, Satellites=0)

            for satelliteIndex in range(satelliteCount):
                if (satelliteIndex & 0x0F) == 0:
                    throw_if_canceled()

                satelliteDataLine = reader.readline()
                if not satelliteDataLine:
                    break
                bytesRead += len(satelliteDataLine)
                satelliteDataLine = satelliteDataLine.rstrip("\r\n")

                if len(satelliteDataLine) < 3 or not satelliteDataLine.strip():
                    continue

                # Letters in the data part mean a corrupt record.
                if any(ch.isalpha() for ch in satelliteDataLine[3:]):
                    continue

                obsCodes = obsTypes.get(satelliteDataLine[0:1])
                if not obsCodes:
                    continue

                tracked = count_tracked_signals(satelliteDataLine, obsCodes)
                if not tracked:
                    continue

                constellationID = satelliteDataLine[0:1]

                epochRow.Satellites += 1
                epochRow.SignalsBySystem[constellationID] = (
                    epochRow.SignalsBySystem.get(constellationID, 0)
                    + len(tracked)
                )
                systemsSeen.add(constellationID)

                for signal in tracked:
                    key = constellationID + "_" + signal
                    epochRow.SatellitesBySignal[key] = (
                        epochRow.SatellitesBySignal.get(key, 0) + 1
                    )
                    signalsSeen.add(key)

            result.Epochs.append(epochRow)
            report(bytesRead)

    result.Systems = order_systems(systemsSeen)
    result.SignalColumns = order_signal_columns(
        result.Systems, signalsSeen, obsTypes
    )
    return result


def order_signal_columns(
    systems: list[str],
    signalsSeen: set[str],
    obsTypes: dict[str, list[str]],
) -> list[str]:
    """Order "<system>_<signal>" columns by system, then RINEX header order."""
    columns: list[str] = []
    for system in systems:
        headerCodes = obsTypes.get(system) or obsTypes.get(system[0:1], [])
        bySystem: list[str] = []
        for code in headerCodes:
            obsCode = code.rsplit("_", 1)[-1]
            key = system + "_" + obsCode[1:3]
            if key in signalsSeen and key not in bySystem:
                bySystem.append(key)
        bySystem.extend(
            sorted(
                key
                for key in signalsSeen
                if key.rsplit("_", 1)[0] == system and key not in bySystem
            )
        )
        columns.extend(bySystem)
    return columns


# A report column: (header, width, one value per epoch).
_Column = tuple[str, int, list[int]]


def _epoch_text(epoch: datetime) -> str:
    return epoch.strftime("%Y-%m-%d %H:%M:%S") + f".{epoch.microsecond // 1000:03d}"


def column_statistics(values: list[int]) -> tuple[int, int, float] | None:
    """(min, max, mean) over all epochs, or ``None`` without epochs."""
    if not values:
        return None
    return min(values), max(values), sum(values) / len(values)


def _table_lines(result: TrackedSignalsResult, columns: list[_Column]) -> list[str]:
    """Statistics block (Min / Max / Mean of every column over all epochs)
    followed by the epoch-by-epoch table, both with the same column layout."""
    header = f"{'Epoch':<23}" + "".join(f"{name:>{width}}" for name, width, _ in columns)
    stats = [column_statistics(values) for _, _, values in columns]

    lines = [f"Statistics over {result.EpochCount} epochs:"]
    lines.append(f"{'':<23}" + "".join(f"{name:>{width}}" for name, width, _ in columns))
    for label, index, fmt in (("Min", 0, "d"), ("Max", 1, "d"), ("Mean", 2, ".2f")):
        lines.append(
            f"{label:<23}"
            + "".join(
                f"{('-' if stat is None else format(stat[index], fmt)):>{width}}"
                for stat, (_, width, _) in zip(stats, columns)
            )
        )
    lines.append("")
    lines.append(header)

    for index, row in enumerate(result.Epochs):
        lines.append(
            f"{_epoch_text(row.Epoch):<23}"
            + "".join(f"{values[index]:>{width}}" for _, width, values in columns)
        )
    return lines


def _header_lines(fileName: str, result: TrackedSignalsResult) -> list[str]:
    return [
        "",
        "File Name: " + fileName + f"   Epochs: {result.EpochCount}",
        "REC: " + result.Receiver.rstrip() + "   ANT: " + result.Antenna.rstrip(),
    ]


def format_tracked_signals_lines(
    fileName: str,
    result: TrackedSignalsResult,
) -> list[str]:
    """Per-epoch number of satellites, total tracked signals and tracked
    signals per constellation."""
    columns: list[_Column] = [
        ("#Sats", 8, [row.Satellites for row in result.Epochs]),
        ("#Signals", 10, [row.Signals for row in result.Epochs]),
    ] + [
        (system, 7, [row.SignalsBySystem.get(system, 0) for row in result.Epochs])
        for system in result.Systems
    ]
    return _header_lines(fileName, result) + _table_lines(result, columns)


def format_per_signal_lines(
    fileName: str,
    result: TrackedSignalsResult,
) -> list[str]:
    """Per-epoch number of satellites tracking each signal (G_1C, G_5Q, ...)."""
    width = max([7] + [len(column) + 2 for column in result.SignalColumns])
    columns: list[_Column] = [("#Signals", 10, [row.Signals for row in result.Epochs])] + [
        (column, width, [row.SatellitesBySignal.get(column, 0) for row in result.Epochs])
        for column in result.SignalColumns
    ]
    return _header_lines(fileName, result) + _table_lines(result, columns)


# Carrier center frequency (MHz) of each RINEX 3/4 band digit, per system.
# GLONASS G1/G2 are FDMA: every satellite has its own frequency, so they
# are kept as their own groups (nominal centers 1602 / 1246 MHz).
_BAND_FREQUENCIES_MHZ: dict[str, dict[str, float]] = {
    "G": {"1": 1575.42, "2": 1227.60, "5": 1176.45},
    "R": {"1": 1602.0, "2": 1246.0, "3": 1202.025, "4": 1600.995, "6": 1248.06},
    "E": {"1": 1575.42, "5": 1176.45, "6": 1278.75, "7": 1207.14, "8": 1191.795},
    "C": {
        "1": 1575.42, "2": 1561.098, "5": 1176.45,
        "6": 1268.52, "7": 1207.14, "8": 1191.795,
    },
    "J": {"1": 1575.42, "2": 1227.60, "5": 1176.45, "6": 1278.75},
    "I": {"1": 1575.42, "5": 1176.45, "9": 2492.028},
    "S": {"1": 1575.42, "5": 1176.45},
}
_FDMA_BANDS = {("R", "1"), ("R", "2")}


def signal_frequency_group(signalColumn: str) -> str:
    """Map a ``<system>_<signal>`` column (e.g. ``C_5P``) to its center-frequency
    group label (e.g. ``1176.45``). Unknown bands map to ``Other``."""
    system, _, signal = signalColumn.rpartition("_")
    systemLetter = system[0:1]
    band = signal[0:1]
    frequency = _BAND_FREQUENCIES_MHZ.get(systemLetter, {}).get(band)
    if frequency is None:
        return "Other"
    label = f"{frequency:.3f}".rstrip("0").rstrip(".")
    if (systemLetter, band) in _FDMA_BANDS:
        label += "FDMA"
    return label


def _frequency_sort_key(label: str) -> tuple[int, float]:
    if label == "Other":
        return (1, 0.0)
    return (0, -float(label.removesuffix("FDMA")))


def frequency_groups(result: TrackedSignalsResult) -> dict[str, list[str]]:
    """Frequency group label -> signal columns in it, highest frequency first."""
    groups: dict[str, list[str]] = {}
    for column in result.SignalColumns:
        groups.setdefault(signal_frequency_group(column), []).append(column)
    return {
        label: groups[label]
        for label in sorted(groups, key=_frequency_sort_key)
    }


def format_per_frequency_lines(
    fileName: str,
    result: TrackedSignalsResult,
) -> list[str]:
    """Per-epoch number of tracked signals at each carrier center frequency.

    Signals of all constellations sharing a center frequency are added up
    (e.g. GPS L5 + Galileo E5a + BDS B2a + QZSS L5 at 1176.45 MHz). A satellite
    tracking two signals on one frequency (e.g. GPS 1C and 1L) counts twice.
    """
    groups = frequency_groups(result)
    lines = _header_lines(fileName, result)

    for label, columns in groups.items():
        if label == "Other":
            title = label
        elif label.endswith("FDMA"):
            title = label.removesuffix("FDMA") + " MHz (FDMA)"
        else:
            title = label + " MHz"
        lines.append(f"  {title:<17}: " + ", ".join(columns))

    width = max([9] + [len(label) + 2 for label in groups])
    columns: list[_Column] = [("#Signals", 10, [row.Signals for row in result.Epochs])] + [
        (
            label,
            width,
            [sum(row.SatellitesBySignal.get(c, 0) for c in members) for row in result.Epochs],
        )
        for label, members in groups.items()
    ]
    return lines + _table_lines(result, columns)


# Front-end RF bands: (label, low MHz, high MHz, description). A receiver
# usually has one RF chain / LNA filter per band, shared by every signal whose
# center frequency falls inside it.
_RF_BANDS: tuple[tuple[str, float, float, str], ...] = (
    ("S-band", 2483.5, 2500.0, "NavIC S"),
    ("L1-band", 1559.0, 1610.0, "GPS L1, Galileo E1, BDS B1I/B1C, GLONASS G1/G1a, QZSS L1"),
    ("L6-band", 1260.0, 1300.0, "Galileo E6, BDS B3, QZSS L6"),
    ("L2-band", 1215.0, 1260.0, "GPS L2, GLONASS G2/G2a, QZSS L2"),
    ("L5-band", 1164.0, 1215.0, "GPS L5, Galileo E5a/E5b, BDS B2a/B2b, GLONASS G3, QZSS L5"),
)


def rf_band_for_frequency_group(frequencyLabel: str) -> str:
    """Map a center-frequency group label (e.g. ``1207.14``) to its RF band."""
    if frequencyLabel == "Other":
        return "Other"
    frequency = float(frequencyLabel.removesuffix("FDMA"))
    for label, low, high, _ in _RF_BANDS:
        if low <= frequency <= high:
            return label
    return "Other"


def rf_band_groups(result: TrackedSignalsResult) -> dict[str, list[str]]:
    """RF band label -> signal columns in it, in ``_RF_BANDS`` order."""
    groups: dict[str, list[str]] = {}
    for frequencyLabel, columns in frequency_groups(result).items():
        band = rf_band_for_frequency_group(frequencyLabel)
        groups.setdefault(band, []).extend(columns)
    order = [label for label, *_ in _RF_BANDS] + ["Other"]
    return {label: groups[label] for label in order if label in groups}


def format_per_rf_band_lines(
    fileName: str,
    result: TrackedSignalsResult,
) -> list[str]:
    """Per-epoch number of tracked signals in each front-end RF band.

    Bands: L1 (1559-1610 MHz), L2 (1215-1260), L5 (1164-1215),
    L6 (1260-1300) and S (2483.5-2500).
    """
    groups = rf_band_groups(result)
    frequencyByColumn = {
        column: label
        for label, columns in frequency_groups(result).items()
        for column in columns
    }
    ranges = {label: (low, high) for label, low, high, _ in _RF_BANDS}
    lines = _header_lines(fileName, result)

    for label, columns in groups.items():
        title = label
        if label in ranges:
            low, high = ranges[label]
            title += f" ({low:g}-{high:g} MHz)"
        frequencies: list[str] = []
        for column in columns:
            frequency = frequencyByColumn[column]
            if frequency not in frequencies:
                frequencies.append(frequency)
        detail = "; ".join(
            frequency.replace("FDMA", " FDMA")
            + ": "
            + ", ".join(c for c in columns if frequencyByColumn[c] == frequency)
            for frequency in frequencies
        )
        lines.append(f"  {title:<28}: {detail}")

    width = max([10] + [len(label) + 2 for label in groups])
    columns: list[_Column] = [("#Signals", 10, [row.Signals for row in result.Epochs])] + [
        (
            label,
            width,
            [sum(row.SatellitesBySignal.get(c, 0) for c in members) for row in result.Epochs],
        )
        for label, members in groups.items()
    ]
    return lines + _table_lines(result, columns)
