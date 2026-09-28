# ruff: noqa: E501  (SVG markup lines)
"""Generate pipeline_overview(.svg,_dark.svg) and architecture_packages(.svg,_dark.svg).

Transparent background; colours follow natcat.plotting.style.THEMES (light / dark).

Both diagrams are drawn on an 880-unit-wide viewBox with body text of 13.5
units and box titles of 15 units, so that at the width the README and the docs
show them (about 680-900 px) the text is close to its nominal size: about
14/12 px for titles/body at 900 px. Every label is measured with the bundled
Inter font (and a monospace font for package names) before it is written, and
the script stops if a label would overflow its box.

Usage: ``python scripts/make_diagrams.py [OUT_DIR]`` (default ``docs/assets/figures``).
"""

import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/assets/figures"

SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'SF Mono', SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

#: Canvas width of both diagrams (SVG user units, ~px at 1:1).
W = 880
#: Type sizes (SVG units): header title, subtitle, box title, box body, section
#: label, legend.
SIZE = {"head": 19.0, "sub": 13.5, "title": 15.0, "body": 13.5, "label": 12.0, "legend": 13.0}
#: Inner horizontal padding of a box: chip (12 + 3) plus gap, and a right margin.
TEXT_LEFT, TEXT_RIGHT = 27, 10

THEME = {
    "light": {
        "ink": "#1F2328",
        "muted": "#59636E",
        "box": "#F6F8FA",
        "box_op": "1",
        "border": "#D0D7DE",
        "group": "#AFB8C1",
        "neutral": "#6E7781",
        "blue": "#0072B2",
        "orange": "#B86E00",
        "purple": "#A8467F",
    },
    "dark": {
        "ink": "#E6EDF3",
        "muted": "#9EA7B3",
        "box": "#FFFFFF",
        "box_op": "0.035",
        "border": "#3D444D",
        "group": "#4A525C",
        "neutral": "#8B949E",
        "blue": "#56B4E9",
        "orange": "#E8A93A",
        "purple": "#DA8FBE",
    },
}


@cache
def _font(kind: str, size: float):
    from PIL import ImageFont

    if kind == "mono":
        import matplotlib

        path = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSansMono.ttf"
    else:
        name = {"regular": "Inter-Regular.ttf", "semibold": "Inter-SemiBold.ttf"}[kind]
        path = ROOT / "natcat/plotting/fonts" / name
    # Measured at 10x and scaled back, so fractional sizes are exact.
    return ImageFont.truetype(str(path), round(size * 10))


def text_width(text: str, size: float, kind: str = "regular", spacing: float = 0.0) -> float:
    """Advance width of ``text`` in SVG units (entities decoded)."""
    plain = text.replace("&#8211;", "–").replace("&amp;", "&")
    return _font(kind, size).getlength(plain) / 10.0 + spacing * len(plain)


def fits(text: str, size: float, width: float, kind: str = "regular", spacing: float = 0.0) -> str:
    """Return ``text``, or stop the script if it is wider than ``width``."""
    measured = text_width(text, size, kind, spacing)
    if measured > width:
        raise SystemExit(f"label {text!r} is {measured:.0f} units wide, room for {width:.0f}")
    return text


def markers(t, prefix):
    out = []
    for name in ("blue", "neutral", "purple", "orange"):
        out.append(
            f'<marker id="{prefix}-{name}" viewBox="0 0 10 10" refX="8.5" refY="5" '
            f'markerWidth="6" markerHeight="6" orient="auto">'
            f'<path d="M0,1 L9,5 L0,9 z" fill="{t[name]}"/></marker>'
        )
    return "\n    ".join(out)


def box(t, x, y, w, h, chip, title, lines, *, mono=False, emph=None, line_gap=18.0):
    """A rounded box with a colour chip, a title and muted body lines, centred vertically.

    A monospace title (a package name) is set at 14 units with a little less
    padding, so the longest name, ``natcat.vulnerability``, fits a quarter-width box.
    """
    stroke = t[emph] if emph else t["border"]
    sw = "1.3" if emph else "1"
    fam = f' font-family="{MONO}"' if mono else ""
    left, right = (24, 6) if mono else (TEXT_LEFT, TEXT_RIGHT)
    title_size = 14.0 if mono else SIZE["title"]
    room = w - left - right
    fits(title, title_size, room, "mono" if mono else "semibold")
    for line in lines:
        fits(line, SIZE["body"], room)
    ch = h - 28
    s = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{t["box"]}" '
        f'fill-opacity="{t["box_op"]}" stroke="{stroke}" stroke-width="{sw}"/>',
        f'<rect x="{x + 12}" y="{y + 14}" width="3" height="{ch}" rx="1.5" fill="{t[chip]}"/>',
    ]
    tx = x + left
    block = title_size + len(lines) * line_gap
    ty = y + (h - block) / 2 + title_size - 1.5
    s.append(
        f'<text x="{tx}" y="{ty:.1f}"{fam} font-size="{title_size:g}" font-weight="600" '
        f'fill="{t["ink"]}">{title}</text>'
    )
    for i, ln in enumerate(lines):
        s.append(
            f'<text x="{tx}" y="{ty + (i + 1) * line_gap + 1:.1f}" font-size="{SIZE["body"]:g}" '
            f'fill="{t["muted"]}">{ln}</text>'
        )
    return "\n    ".join(s)


def label(t, x, y, text, room=None):
    """An upper-case section label; ``room`` is the width it must stay within."""
    if room is not None:
        fits(text, SIZE["label"], room, "semibold", spacing=1.0)
    return (
        f'<text x="{x}" y="{y}" font-size="{SIZE["label"]:g}" font-weight="600" '
        f'fill="{t["muted"]}" letter-spacing="1">{text}</text>'
    )


def header(t, title, subtitle):
    fits(title, SIZE["head"], W - 30, "semibold")
    fits(subtitle, SIZE["sub"], W - 30)
    return [
        f'  <text x="15" y="28" font-size="{SIZE["head"]:g}" font-weight="600" fill="{t["ink"]}">'
        f"{title}</text>",
        f'  <text x="15" y="52" font-size="{SIZE["sub"]:g}" fill="{t["muted"]}">{subtitle}</text>',
    ]


def pipeline(theme):
    """Four stages of the single-event chain, each fed by one input below it."""
    t = THEME[theme]
    p = "p" + theme[0]
    H = 452
    bw, gap, bh = 190, 30, 100
    xs = [15 + i * (bw + gap) for i in range(4)]
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'font-family="{SANS}" role="img" aria-label="NatCat modelling chain">',
        "  <title>NatCat modelling chain</title>",
        f"  <defs>\n    {markers(t, p)}\n  </defs>",
        *header(
            t,
            "NatCat modelling chain for tropical-cyclone loss",
            "Modules and data flow, from storm track and event set to event loss and risk metrics",
        ),
    ]
    # Row 1: the single-event pipeline.
    y1 = 116
    o.append("  " + label(t, 15, y1 - 12, "SINGLE-EVENT PIPELINE", room=W))
    row1 = [
        ("Storm track", ["NHC ATCF best track", "or forecast, with RMW", "and storm motion"], None),
        ("Wind hazard", ["parametric wind field", "fitted to observed", "NHC wind radii"], None),
        ("Vulnerability", ["damage ratio as a", "function of wind speed,", "curve library"], None),
        ("Event loss", ["per location and", "portfolio, ground-up", "and net of terms"], "blue"),
    ]
    for x, (ti, ls, emph) in zip(xs, row1, strict=True):
        o.append("  " + box(t, x, y1, bw, bh, "blue", ti, ls, emph=emph))
    o.append(
        f'  <g stroke="{t["blue"]}" stroke-width="1.5" fill="none" marker-end="url(#{p}-blue)">'
    )
    for x in xs[:-1]:
        o.append(
            f'    <line x1="{x + bw + 2}" y1="{y1 + bh / 2}" x2="{x + bw + gap - 3}" y2="{y1 + bh / 2}"/>'
        )
    o.append("  </g>")
    # Row 2: what feeds each stage.
    y2 = 300
    feed_x = [x + 150 for x in xs]  # where a feed leaves its box, right of the label
    names = ("EVENT GENERATION", "OPT-IN MODIFIER", "EXPOSURE", "RISK METRICS")
    for x, fx, name in zip(xs, feed_x, names, strict=True):
        o.append("  " + label(t, x, y2 - 12, name, room=fx - x - 8))
    row2 = [
        (
            "Stochastic event set",
            ["fitted to 1900&#8211;2020", "best tracks: genesis,", "Markov walk, decay"],
            "neutral",
            None,
        ),
        (
            "Land surface",
            ["land-cover roughness,", "eight wind sectors,", "gust factors"],
            "purple",
            None,
        ),
        (
            "Exposure",
            ["LitPop, OED portfolios,", "data centres,", "synthetic portfolios"],
            "neutral",
            None,
        ),
        (
            "Financial output",
            ["AEP and OEP curves,", "return periods,", "average annual loss"],
            "orange",
            "orange",
        ),
    ]
    for x, (ti, ls, chip, emph) in zip(xs, row2, strict=True):
        o.append("  " + box(t, x, y2, bw, bh, chip, ti, ls, emph=emph))
    ytop, ym = y1 + bh + 3, (y1 + bh + y2 - 24) / 2
    o.append(
        f'  <g stroke="{t["neutral"]}" stroke-width="1.3" fill="none" marker-end="url(#{p}-neutral)">'
    )
    # Event set -> wind hazard, and exposure -> event loss: up, across, up.
    for src, dst in ((0, 1), (2, 3)):
        a, b = feed_x[src], xs[dst] + 50
        o.append(
            f'    <path d="M{a},{y2} V{ym + 6} Q{a},{ym} {a + 6},{ym} H{b - 6} '
            f'Q{b},{ym} {b},{ym - 6} V{ytop}"/>'
        )
    o.append("  </g>")
    o.append(
        f'  <line x1="{feed_x[1]}" y1="{y2}" x2="{feed_x[1]}" y2="{ytop}" stroke="{t["purple"]}" '
        f'stroke-width="1.3" stroke-dasharray="4 3" fill="none" marker-end="url(#{p}-purple)"/>'
    )
    o.append(
        f'  <line x1="{feed_x[3]}" y1="{y1 + bh + 1}" x2="{feed_x[3]}" y2="{y2 - 3}" '
        f'stroke="{t["orange"]}" stroke-width="1.5" fill="none" marker-end="url(#{p}-orange)"/>'
    )
    # Legend.
    ly = y2 + bh + 38
    note = "Optional land-surface wind reduction, applied inside the wind hazard"
    fits(note, SIZE["legend"], W - 190)
    o += [
        f'  <line x1="15" y1="{ly - 4}" x2="43" y2="{ly - 4}" stroke="{t["neutral"]}" stroke-width="1.4" '
        f'marker-end="url(#{p}-neutral)"/>',
        f'  <text x="52" y="{ly}" font-size="{SIZE["legend"]:g}" fill="{t["muted"]}">Data flow</text>',
        f'  <line x1="140" y1="{ly - 4}" x2="168" y2="{ly - 4}" stroke="{t["neutral"]}" stroke-width="1.4" '
        f'stroke-dasharray="4 3" marker-end="url(#{p}-neutral)"/>',
        f'  <text x="177" y="{ly}" font-size="{SIZE["legend"]:g}" fill="{t["muted"]}">{note}</text>',
        "</svg>\n",
    ]
    return "\n".join(o)


def architecture(theme):
    """Sub-packages in one band per architectural layer, dependencies pointing down."""
    t = THEME[theme]
    p = "a" + theme[0]
    layers = [
        (
            "INPUT",
            [
                ("natcat.data", ["ATCF and NHC readers,", "quality checks"], "neutral"),
                ("natcat.tracks", ["processing, forecast,", "pipeline"], "neutral"),
            ],
        ),
        (
            "MODEL COMPONENTS",
            [
                ("natcat.hazards", ["wind field,", "land surface"], "blue"),
                ("natcat.vulnerability", ["Emanuel curve,", "curve library"], "blue"),
                ("natcat.exposure", ["OED portfolios,", "LitPop, OSM"], "blue"),
                ("natcat.stochastic", ["genesis, transitions,", "inland decay"], "blue"),
            ],
        ),
        (
            "ENGINE AND FITTING",
            [
                ("natcat.loss", ["calculator, engine,", "simulation"], "blue"),
                ("natcat.calibration", ["wind radii, storm", "losses, stations"], "blue"),
            ],
        ),
        (
            "ANALYTICS AND OUTPUT",
            [
                ("natcat.financial", ["EP curves, policy", "terms, results"], "orange"),
                ("natcat.plotting", ["maps, curves,", "animation, style"], "orange"),
            ],
        ),
    ]
    bw, gap, bh, band_gap, top = 199, 10, 80, 34, 78
    band_h = bh + 44
    H = top + len(layers) * band_h + (len(layers) - 1) * band_gap + 96
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'font-family="{SANS}" role="img" aria-label="natcat package layout by architectural layer">',
        "  <title>natcat package layout by architectural layer</title>",
        f"  <defs>\n    {markers(t, p)}\n  </defs>",
        *header(
            t,
            "Package layout of natcat by architectural layer",
            "Sub-packages by layer; arrows give the dependency direction; every layer uses natcat.utils",
        ),
    ]
    band_x, band_w = 15, W - 30
    for i, (name, packages) in enumerate(layers):
        gy = top + i * (band_h + band_gap)
        o.append(
            f'  <rect x="{band_x}" y="{gy}" width="{band_w}" height="{band_h}" rx="8" fill="none" '
            f'stroke="{t["group"]}" stroke-width="1" stroke-dasharray="3 3"/>'
        )
        o.append("  " + label(t, band_x + 14, gy + 24, name, room=band_w - 28))
        for j, (pkg, desc, chip) in enumerate(packages):
            x = band_x + 12 + j * (bw + gap)
            o.append("  " + box(t, x, gy + 34, bw, bh, chip, pkg, desc, mono=True))
        if i < len(layers) - 1:
            ax = W / 2
            o.append(
                f'  <line x1="{ax}" y1="{gy + band_h + 3}" x2="{ax}" y2="{gy + band_h + band_gap - 4}" '
                f'stroke="{t["blue"]}" stroke-width="1.5" marker-end="url(#{p}-blue)"/>'
            )
    uy = top + len(layers) * band_h + (len(layers) - 1) * band_gap + 24
    utils = [
        "geo: great-circle distance, bearing",
        "units: kt, nm, km/h, Saffir&#8211;Simpson scale",
    ]
    for line in utils:
        fits(line, SIZE["body"], band_w - 190)
    o += [
        f'  <rect x="{band_x}" y="{uy}" width="{band_w}" height="60" rx="6" fill="{t["box"]}" '
        f'fill-opacity="{t["box_op"]}" stroke="{t["border"]}"/>',
        f'  <rect x="{band_x + 12}" y="{uy + 14}" width="3" height="32" rx="1.5" fill="{t["purple"]}"/>',
        f'  <text x="{band_x + TEXT_LEFT}" y="{uy + 36}" font-family="{MONO}" '
        f'font-size="{SIZE["title"]:g}" font-weight="600" fill="{t["ink"]}">natcat.utils</text>',
        f'  <text x="{band_x + 180}" y="{uy + 26}" font-size="{SIZE["body"]:g}" fill="{t["muted"]}">{utils[0]}</text>',
        f'  <text x="{band_x + 180}" y="{uy + 45}" font-size="{SIZE["body"]:g}" fill="{t["muted"]}">{utils[1]}</text>',
        "</svg>\n",
    ]
    return "\n".join(o)


for theme, suf in (("light", ""), ("dark", "_dark")):
    (OUT / f"pipeline_overview{suf}.svg").write_text(pipeline(theme))
    (OUT / f"architecture_packages{suf}.svg").write_text(architecture(theme))
print("ok")
