"""Publication-quality time-series figures of tracked signals.

Each processed RINEX file gets one figure, with the total number of tracked
signals and the number per RF band in the same axes. Figures are written as
vector pages, one per file, in a single PDF. Fonts are embedded as TrueType
(Type 42), as most journals require.
"""

from __future__ import annotations

from datetime import datetime

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.transforms as mtransforms  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from gnss_channel_inspector.signals import (  # noqa: E402
    TrackedSignalsResult,
    column_statistics,
    frequency_groups,
    rf_band_groups,
)

# Okabe-Ito colour-blind-safe palette, fixed per band so figures compare.
_BAND_STYLES: dict[str, tuple[str, str]] = {
    # band: (legend label, colour)
    "L1-band": ("L1 band", "#0072B2"),
    "L2-band": ("L2 band", "#E69F00"),
    "L5-band": ("L5 band", "#009E73"),
    "L6-band": ("L6 band", "#CC79A7"),
    "S-band": ("S band", "#D55E00"),
    "Other": ("Other", "#999999"),
}
_BAND_ORDER = ("L1-band", "L2-band", "L5-band", "L6-band", "S-band", "Other")
_TOTAL_COLOR = "#000000"

_SYSTEM_STYLES: dict[str, tuple[str, str]] = {
    # system: (name, colour)
    "G": ("GPS", "#0072B2"),
    "R": ("GLONASS", "#D55E00"),
    "E": ("Galileo", "#009E73"),
    "C": ("BeiDou", "#CC79A7"),
    "J": ("QZSS", "#E69F00"),
    "I": ("NavIC", "#56B4E9"),
    "S": ("SBAS", "#999999"),
}
# Paul Tol "muted" + "bright" qualitative colours, for views with many lines.
_GENERIC_COLORS = (
    "#332288", "#88CCEE", "#44AA99", "#117733", "#999933", "#DDCC77",
    "#CC6677", "#882255", "#AA4499", "#4477AA", "#EE6677", "#228833",
    "#CCBB44", "#66CCEE", "#AA3377", "#BBBBBB",
)

# Views of one result: key -> name shown in the GUI.
VIEWS: dict[str, str] = {
    "band": "RF band",
    "frequency": "Center frequency",
    "signal": "Signal",
    "constellation": "Constellation",
}

# (label, colour, line width, value per epoch)
Series = tuple[str, str, float, list[int]]

# Page layout in cm. Double-column journal width (17.4 cm): the plot block
# (title, legend, axes, time axis) is 7.5 cm high and the statistics table
# below it adds _TABLE_ROW_CM per row. Fixed margins keep every page alike.
_CM = 1 / 2.54
_FIGURE_WIDTH_CM = 17.4
_PLOT_BLOCK_CM = 7.5
_MARGIN_LEFT_CM = 1.35
_MARGIN_RIGHT_CM = 1.45  # min / max labels of the Total line
_ABOVE_AXES_CM = 1.0  # identification line + legend
_BELOW_AXES_CM = 1.05  # tick labels + time-axis label
_TABLE_GAP_CM = 0.25
_TABLE_ROW_CM = 0.42

_TIME_SYSTEM_LABELS = {
    "GPS": "GPST",
    "GAL": "GST",
    "BDT": "BDT",
    "GLO": "GLONASST",
    "QZS": "QZSST",
    "IRN": "IRNWT",
    "UTC": "UTC",
}

_PUBLICATION_RC = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
    "font.size": 9,
    "axes.labelsize": 9,
    "axes.titlesize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.minor.width": 0.4,
    "ytick.minor.width": 0.4,
    "xtick.major.size": 3.5,
    "ytick.major.size": 3.5,
    "xtick.minor.size": 2.0,
    "ytick.minor.size": 2.0,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.top": True,
    "ytick.right": True,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "savefig.dpi": 600,
}


def _with_gaps(
    times: list[datetime],
    values: list[float],
) -> tuple[np.ndarray, np.ndarray]:
    """Insert NaN where epochs are missing so lines break across data gaps."""
    t = np.array(times, dtype="datetime64[ms]")
    v = np.asarray(values, dtype=float)
    if len(t) < 3:
        return t, v
    steps = np.diff(t).astype("timedelta64[ms]").astype(float)
    positive = steps[steps > 0]
    if positive.size == 0:
        return t, v
    gapIndex = np.nonzero(steps > 1.5 * np.median(positive))[0]
    if gapIndex.size == 0:
        return t, v
    t = np.insert(t, gapIndex + 1, t[gapIndex] + np.timedelta64(1, "ms"))
    v = np.insert(v, gapIndex + 1, np.nan)
    return t, v


def _time_axis_label(result: TrackedSignalsResult) -> str:
    system = _TIME_SYSTEM_LABELS.get(result.TimeSystem.upper(), result.TimeSystem)
    first = result.Epochs[0].Epoch
    last = result.Epochs[-1].Epoch
    if first.date() == last.date():
        return f"Time ({system}), {first.day} {first:%b %Y}"
    return f"Time ({system})"


def _figure_title(fileName: str, result: TrackedSignalsResult) -> str:
    title = fileName
    # "REC # / TYPE / VERS" value: receiver type in its first 20 characters.
    receiverType = result.Receiver[:20].strip()
    if receiverType and receiverType != "N/A":
        title += f" \N{EN DASH} {receiverType}"
    return title


def _format_time_axis(ax, times: list[datetime]) -> None:
    span = (times[-1] - times[0]).total_seconds()
    if span > 2 * 86400:
        locator = mdates.AutoDateLocator()
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
        return
    if span > 12 * 3600:
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=3))
        ax.xaxis.set_minor_locator(mdates.HourLocator())
    elif span > 3 * 3600:
        ax.xaxis.set_major_locator(mdates.HourLocator())
        ax.xaxis.set_minor_locator(mdates.MinuteLocator(byminute=range(0, 60, 15)))
    else:
        ax.xaxis.set_major_locator(mdates.MinuteLocator(byminute=range(0, 60, 15)))
        ax.xaxis.set_minor_locator(mdates.MinuteLocator(byminute=range(0, 60, 5)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))


def _total_series(result: TrackedSignalsResult) -> Series:
    return ("Total", _TOTAL_COLOR, 1.0, [row.Signals for row in result.Epochs])


def _group_values(result: TrackedSignalsResult, columns: list[str]) -> list[int]:
    return [
        sum(row.SatellitesBySignal.get(c, 0) for c in columns) for row in result.Epochs
    ]


def _frequency_label(label: str) -> str:
    if label == "Other":
        return label
    if label.endswith("FDMA"):
        return label.removesuffix("FDMA") + " MHz (FDMA)"
    return label + " MHz"


def _signal_label(column: str) -> str:
    system, _, signal = column.rpartition("_")
    return f"{_SYSTEM_STYLES.get(system, (system, ''))[0]} {signal}"


def series_for_view(result: TrackedSignalsResult, view: str = "band") -> list[Series]:
    """Lines of one view: Total first, then one line per group.

    Views: ``band`` (RF band), ``frequency`` (carrier center frequency),
    ``signal`` (satellites tracking each signal) and ``constellation``.
    The ``signal`` view counts satellites, not signals, so it has no Total.
    """
    series: list[Series] = [] if view == "signal" else [_total_series(result)]
    if view == "band":
        groups = rf_band_groups(result)
        for band in _BAND_ORDER:
            if band in groups:
                label, color = _BAND_STYLES[band]
                series.append((label, color, 0.8, _group_values(result, groups[band])))
    elif view == "frequency":
        for index, (label, columns) in enumerate(frequency_groups(result).items()):
            color = _GENERIC_COLORS[index % len(_GENERIC_COLORS)]
            series.append(
                (_frequency_label(label), color, 0.8, _group_values(result, columns))
            )
    elif view == "signal":
        for index, column in enumerate(result.SignalColumns):
            color = _GENERIC_COLORS[index % len(_GENERIC_COLORS)]
            values = [row.SatellitesBySignal.get(column, 0) for row in result.Epochs]
            series.append((_signal_label(column), color, 0.8, values))
    elif view == "constellation":
        for system in result.Systems:
            name, color = _SYSTEM_STYLES.get(system, (system, "#999999"))
            values = [row.SignalsBySystem.get(system, 0) for row in result.Epochs]
            series.append((name, color, 0.8, values))
    else:
        raise ValueError(f"Unknown view: {view}")
    return series


def _series(result: TrackedSignalsResult) -> list[Series]:
    """The PDF figure's lines: Total, then RF bands."""
    return series_for_view(result, "band")


def draw_time_series(
    ax,
    result: TrackedSignalsResult,
    series: list[Series],
    ylabel: str = "Number of tracked signals",
    bounds: bool = True,
    bounds_fontsize: float = 7.0,
) -> None:
    """Draw the lines of ``series`` against the epochs of ``result`` and
    format both axes. Lines break across data gaps. With ``bounds``, the
    Total line gets labelled minimum and maximum lines (see
    ``draw_min_max_bounds``)."""
    times = [row.Epoch for row in result.Epochs]
    if not times:
        ax.text(0.5, 0.5, "No epochs", ha="center", va="center", transform=ax.transAxes)
        return
    for label, color, width, values in series:
        t, v = _with_gaps(times, values)
        ax.plot(t, v, color=color, linewidth=width, drawstyle="steps-post",
                label=label, zorder=3 if label == "Total" else 2)

    top = max((max(values) for *_, values in series if values), default=0)
    ax.set_ylabel(ylabel)
    ax.set_xlabel(_time_axis_label(result))
    ax.set_ylim(0, top * 1.08 if top > 0 else 1)
    ax.set_xlim(np.datetime64(times[0], "ms"), np.datetime64(times[-1], "ms"))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
    ax.yaxis.set_minor_locator(MaxNLocator(nbins=24, integer=True))
    _format_time_axis(ax, times)
    if bounds:
        draw_min_max_bounds(ax, [s for s in series if s[0] == "Total"], bounds_fontsize)


def _spread_labels(positions: list[float], gap: float, low: float, high: float) -> list[float]:
    """Move sorted label positions apart by at least ``gap``, keeping them
    inside [low, high] where possible (pushes up, then back down)."""
    placed = list(positions)
    for i in range(1, len(placed)):
        placed[i] = max(placed[i], placed[i - 1] + gap)
    if placed and placed[-1] > high:
        placed[-1] = high
        for i in range(len(placed) - 2, -1, -1):
            placed[i] = min(placed[i], placed[i + 1] - gap)
    if placed and placed[0] < low:
        placed[0] = low
        for i in range(1, len(placed)):
            placed[i] = max(placed[i], placed[i - 1] + gap)
    return placed


def draw_min_max_bounds(ax, series: list[Series], fontsize: float = 7.0) -> list:
    """Dashed lines at the minimum and maximum of every series, in the
    series' colour, labelled "max N" / "min N" just right of the axes.

    Labels that would overlap are spread apart; a short leader line then
    points to the true level. Returns the label annotations.
    """
    entries: list[tuple[float, str, str]] = []
    for _, color, _, values in series:
        if not values:
            continue
        low, high = min(values), max(values)
        for level in sorted({low, high}):
            ax.axhline(level, color=color, linewidth=0.5, linestyle=(0, (3, 3)),
                       alpha=0.7, zorder=1)
        if low == high:
            entries.append((high, f"min = max {high}", color))
        else:
            entries.append((high, f"max {high}", color))
            entries.append((low, f"min {low}", color))
    if not entries:
        return []

    entries.sort(key=lambda entry: entry[0])
    yLow, yHigh = ax.get_ylim()
    figure = ax.get_figure()
    axesHeightPt = ax.get_position().height * figure.get_figheight() * 72
    gap = (yHigh - yLow) * (fontsize * 1.4) / max(axesHeightPt, 1.0)
    placed = _spread_labels([y for y, _, _ in entries], gap, yLow + gap / 2, yHigh - gap / 2)

    blend = mtransforms.blended_transform_factory(ax.transAxes, ax.transData)
    labels = []
    for (level, text, color), y in zip(entries, placed):
        labels.append(ax.annotate(
            text,
            xy=(1.0, level),
            xycoords=blend,
            xytext=(1.02, y),
            textcoords=blend,
            fontsize=fontsize,
            color=color,
            va="center",
            ha="left",
            annotation_clip=False,
            arrowprops={"arrowstyle": "-", "color": color, "linewidth": 0.5,
                        "shrinkA": 1, "shrinkB": 0,
                        "connectionstyle": "arc,angleA=180,armA=2,angleB=0,armB=5,rad=0"},
        ))
    return labels


def series_statistics(series: list[Series]) -> list[tuple[str, str, tuple | None]]:
    """(label, colour, (min, max, mean) or None) for every line."""
    return [(label, color, column_statistics(values)) for label, color, _, values in series]


def _draw_statistics_table(ax, result: TrackedSignalsResult, series) -> None:
    """Booktabs-style table: one row per plotted series, Min / Max / Mean of
    the number of tracked signals per epoch."""
    ax.set_axis_off()
    ax.set_xlim(0, 1)
    rows = len(series) + 1  # + header
    ax.set_ylim(rows + 0.6, -0.9)  # row i is drawn at y = i; top caption above

    nameX, keyX0, keyX1 = 0.045, 0.0, 0.032
    valueX = {"Min": 0.36, "Max": 0.46, "Mean": 0.58}
    rule = {"color": "black", "linewidth": 0.6, "solid_capstyle": "butt"}
    right = valueX["Mean"] + 0.005

    ax.text(0.0, -0.55, f"Tracked signals per epoch, statistics over "
            f"{result.EpochCount} epochs", fontsize=8, va="center", ha="left")
    ax.plot([0, right], [-0.15, -0.15], **rule)
    ax.text(nameX, 0.3, "Series", fontsize=8, va="center", ha="left")
    for name, x in valueX.items():
        ax.text(x, 0.3, name, fontsize=8, va="center", ha="right")
    ax.plot([0, right], [0.75, 0.75], **{**rule, "linewidth": 0.4})

    for index, (label, color, width, values) in enumerate(series, start=1):
        y = index + 0.2
        ax.plot([keyX0, keyX1], [y, y], color=color, linewidth=width * 1.4,
                solid_capstyle="butt")
        ax.text(nameX, y, label, fontsize=8, va="center", ha="left")
        stats = column_statistics(values)
        cells = ("-", "-", "-") if stats is None else (
            f"{stats[0]:d}", f"{stats[1]:d}", f"{stats[2]:.1f}"
        )
        for (name, x), text in zip(valueX.items(), cells):
            ax.text(x, y, text, fontsize=8, va="center", ha="right")
    ax.plot([0, right], [rows - 0.35, rows - 0.35], **rule)


def plot_tracked_signals_figure(
    fileName: str,
    result: TrackedSignalsResult,
) -> plt.Figure:
    """Total and per-RF-band tracked signals of one file in one axes, with a
    Min / Max / Mean statistics table below."""
    series = _series(result)
    tableHeightCm = (len(series) + 2.6) * _TABLE_ROW_CM
    heightCm = _PLOT_BLOCK_CM + _TABLE_GAP_CM + tableHeightCm
    widthCm = _FIGURE_WIDTH_CM

    def box(leftCm: float, bottomCm: float, wCm: float, hCm: float) -> list[float]:
        return [leftCm / widthCm, bottomCm / heightCm, wCm / widthCm, hCm / heightCm]

    axesWidthCm = widthCm - _MARGIN_LEFT_CM - _MARGIN_RIGHT_CM
    axesHeightCm = _PLOT_BLOCK_CM - _ABOVE_AXES_CM - _BELOW_AXES_CM
    axesBottomCm = tableHeightCm + _TABLE_GAP_CM + _BELOW_AXES_CM

    with plt.rc_context(_PUBLICATION_RC):
        fig = plt.figure(figsize=(widthCm * _CM, heightCm * _CM))
        ax = fig.add_axes(box(_MARGIN_LEFT_CM, axesBottomCm, axesWidthCm, axesHeightCm))
        tableAx = fig.add_axes(box(_MARGIN_LEFT_CM, 0.1, axesWidthCm, tableHeightCm - 0.1))

        if not result.Epochs:
            ax.text(0.5, 0.5, "No epochs", ha="center", va="center",
                    transform=ax.transAxes)
            tableAx.set_axis_off()
            return fig

        draw_time_series(ax, result, series)

        # Legend in one row directly above the axes (covers no data), and a
        # small identification line above it. Neither can overlap the other.
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0.0, 1.0),
            ncol=len(series),
            frameon=False,
            handlelength=1.6,
            columnspacing=1.2,
            borderaxespad=0.15,
            borderpad=0.0,
        )
        ax.set_title(
            _figure_title(fileName, result),
            loc="left",
            pad=20,
            fontsize=8,
            color="#444444",
        )

        _draw_statistics_table(tableAx, result, series)
    return fig


def write_tracked_signals_pdf(
    pdfPath: str,
    items: list[tuple[str, TrackedSignalsResult]],
) -> int:
    """Write one vector page per processed file. Returns the number of pages."""
    pages = 0
    with plt.rc_context(_PUBLICATION_RC), PdfPages(pdfPath) as pdf:
        for fileName, result in items:
            fig = plot_tracked_signals_figure(fileName, result)
            pdf.savefig(fig)
            plt.close(fig)
            pages += 1
        info = pdf.infodict()
        info["Title"] = "Tracked signals per epoch"
        info["Creator"] = "GNSS Channel Inspector"
    return pages
