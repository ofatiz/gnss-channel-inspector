"""Generate the GNSS Channel Inspector logo files.

Wordmark: "GNSS" / teal slash / "Channel" over "Inspector", with channel
ticks under the right-hand block. Icon: a white disc with a navy ring, the
teal slash and channel ticks (simplified drawings at 16 and 32 px).

Lettering is converted to vector outlines (DejaVu Sans, shipped with
matplotlib, free licence), so the SVG files need no fonts.

Run from the project root:  python docs/logo/make_logo.py
Writes docs/logo/* and the copies the program uses in
src/gnss_channel_inspector/data/.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Before numpy loads: Intel MKL's default threading layer crashes on some
# Windows machines (see README, Notes).
os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

from matplotlib import font_manager  # noqa: E402
from matplotlib.path import Path as MplPath  # noqa: E402
from matplotlib.textpath import TextPath  # noqa: E402

NAVY = "#16324F"
TEAL = "#1D9E75"
PALE = "#C9D6E3"
LIGHT_TEXT = "#E8EEF5"  # wordmark on dark backgrounds
DARK_PALE = "#3E5C7A"

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "logo"
DATA = ROOT / "src" / "gnss_channel_inspector" / "data"

BOLD = font_manager.FontProperties(
    fname=font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans", weight="bold"))
)
REGULAR = font_manager.FontProperties(
    fname=font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans"))
)


# ----------------------------------------------------------------- helpers
def text_path_d(text: str, size: float, prop, x: float, baseline: float) -> tuple[str, float]:
    """SVG path data for ``text`` with its baseline at (x, baseline) and the
    advance width of the text."""
    path = TextPath((0, 0), text, size=size, prop=prop)
    parts: list[str] = []
    for vertices, code in path.iter_segments(curves=True, simplify=False):
        pts = [(x + vertices[i], baseline - vertices[i + 1]) for i in range(0, len(vertices), 2)]
        if code == MplPath.MOVETO:
            parts.append("M%.2f %.2f" % pts[0])
        elif code == MplPath.LINETO:
            parts.append("L%.2f %.2f" % pts[0])
        elif code == MplPath.CURVE3:
            parts.append("Q%.2f %.2f %.2f %.2f" % (*pts[0], *pts[1]))
        elif code == MplPath.CURVE4:
            parts.append("C%.2f %.2f %.2f %.2f %.2f %.2f" % (*pts[0], *pts[1], *pts[2]))
        elif code == MplPath.CLOSEPOLY:
            parts.append("Z")
    extents = path.get_extents()
    return " ".join(parts), extents.x1


def svg(width: float, height: float, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.1f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" aria-label="{title}">\n'
        f"<title>{title}</title>\n{body}\n</svg>\n"
    )


# ---------------------------------------------------------------- wordmark
def wordmark(text_color: str, pale: str) -> str:
    pad = 8.0
    big = 72.0
    small = 31.0
    cap_big = big * 0.729  # DejaVu Sans cap height
    cap_small = small * 0.729
    top = pad + 12
    baseline = top + cap_big

    gnss_d, gnss_w = text_path_d("GNSS", big, BOLD, pad, baseline)
    slash_x0 = pad + gnss_w + 16
    slash = (slash_x0, baseline + 10, slash_x0 + 22, top - 10)
    right_x = slash[2] + 16
    chan_d, chan_w = text_path_d("Channel", small, REGULAR, right_x, top + cap_small)
    insp_d, insp_w = text_path_d("Inspector", small, REGULAR, right_x + 0.5, baseline)

    tick_y0, tick_y1 = baseline + 15, baseline + 24
    ticks = []
    for i in range(9):
        x = right_x + 3 + i * 11
        color = TEAL if i < 6 else pale
        ticks.append(
            f'<line x1="{x:.1f}" y1="{tick_y0:.1f}" x2="{x:.1f}" y2="{tick_y1:.1f}" '
            f'stroke="{color}" stroke-width="4.5" stroke-linecap="round"/>'
        )

    width = right_x + max(chan_w, insp_w) + pad
    height = tick_y1 + pad
    body = "\n".join([
        f'<path d="{gnss_d}" fill="{text_color}"/>',
        f'<line x1="{slash[0]:.1f}" y1="{slash[1]:.1f}" x2="{slash[2]:.1f}" y2="{slash[3]:.1f}" '
        f'stroke="{TEAL}" stroke-width="8" stroke-linecap="round"/>',
        f'<path d="{chan_d}" fill="{text_color}"/>',
        f'<path d="{insp_d}" fill="{text_color}"/>',
        *ticks,
    ])
    return svg(width, height, body, "GNSS Channel Inspector")


# -------------------------------------------------------------------- icon
def icon(size_class: str) -> str:
    """Round icon. ``size_class``: "full" (48 px and up), "32" or "16"."""
    if size_class == "16":
        body = (
            f'<circle cx="50" cy="50" r="42" fill="#ffffff" stroke="{NAVY}" stroke-width="14"/>'
            f'<line x1="36" y1="72" x2="56" y2="26" stroke="{TEAL}" stroke-width="16" '
            f'stroke-linecap="round"/>'
        )
    elif size_class == "32":
        body = (
            f'<circle cx="50" cy="50" r="44" fill="#ffffff" stroke="{NAVY}" stroke-width="9"/>'
            f'<line x1="32" y1="74" x2="50" y2="22" stroke="{TEAL}" stroke-width="12" '
            f'stroke-linecap="round"/>'
            f'<line x1="66" y1="58" x2="66" y2="74" stroke="{TEAL}" stroke-width="9" '
            f'stroke-linecap="round"/>'
        )
    else:
        body = (
            f'<circle cx="50" cy="50" r="45" fill="#ffffff" stroke="{NAVY}" stroke-width="6"/>'
            f'<line x1="34" y1="72" x2="50" y2="24" stroke="{TEAL}" stroke-width="9" '
            f'stroke-linecap="round"/>'
            f'<line x1="60" y1="58" x2="60" y2="72" stroke="{TEAL}" stroke-width="6" '
            f'stroke-linecap="round"/>'
            f'<line x1="71" y1="58" x2="71" y2="72" stroke="{TEAL}" stroke-width="6" '
            f'stroke-linecap="round"/>'
            f'<line x1="82" y1="58" x2="82" y2="72" stroke="{PALE}" stroke-width="6" '
            f'stroke-linecap="round"/>'
        )
    return svg(100, 100, body, "GNSS Channel Inspector icon")


# ---------------------------------------------------------------- rendering
def render_png(svg_text: str, path: Path, width: int, height: int | None = None) -> None:
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    QGuiApplication.instance() or QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    box = renderer.viewBoxF()
    if height is None:
        height = round(width * box.height() / box.width())
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    image.save(str(path))


def main() -> None:
    from PIL import Image

    OUT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)

    light = wordmark(NAVY, PALE)
    dark = wordmark(LIGHT_TEXT, DARK_PALE)
    files = {
        OUT / "gnss_channel_inspector_wordmark.svg": light,
        OUT / "gnss_channel_inspector_wordmark_dark.svg": dark,
        OUT / "gnss_channel_inspector_icon.svg": icon("full"),
        DATA / "wordmark.svg": light,
        DATA / "icon.svg": icon("full"),
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")

    render_png(light, OUT / "gnss_channel_inspector_wordmark.png", 1600)
    render_png(dark, OUT / "gnss_channel_inspector_wordmark_dark.png", 1600)

    sizes = [16, 24, 32, 48, 64, 128, 256, 512]
    icon_pngs = {}
    for size in sizes:
        variant = "16" if size <= 16 else "32" if size <= 32 else "full"
        path = OUT / f"icon_{size}.png"
        render_png(icon(variant), path, size, size)
        icon_pngs[size] = path
    for size in (16, 32, 256):
        (DATA / f"icon_{size}.png").write_bytes(icon_pngs[size].read_bytes())

    images = [Image.open(icon_pngs[s]).convert("RGBA") for s in (256, 128, 64, 48, 32, 24, 16)]
    for target in (OUT / "gnss_channel_inspector.ico", DATA / "app.ico"):
        images[0].save(target, format="ICO", sizes=[(s, s) for s in (256, 128, 64, 48, 32, 24, 16)],
                       append_images=images[1:])
    print("written:", *sorted(p.name for p in OUT.iterdir() if p.is_file()), sep="\n  ")


if __name__ == "__main__":
    main()
