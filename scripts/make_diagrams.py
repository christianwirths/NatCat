# ruff: noqa: E501  (SVG markup lines)
"""Generate pipeline_overview(.svg,_dark.svg) and architecture_packages(.svg,_dark.svg).

Transparent background; colours follow natcat.plotting.style.THEMES (light / dark).

Usage: ``python scripts/make_diagrams.py [OUT_DIR]`` (default ``docs/assets/figures``).
"""

import sys
from pathlib import Path

OUT = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else Path(__file__).resolve().parents[1] / "docs/assets/figures"
)

SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'SF Mono', SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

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


def markers(t, prefix):
    out = []
    for name in ("blue", "neutral", "purple", "orange"):
        out.append(
            f'<marker id="{prefix}-{name}" viewBox="0 0 10 10" refX="8.5" refY="5" '
            f'markerWidth="6" markerHeight="6" orient="auto">'
            f'<path d="M0,1 L9,5 L0,9 z" fill="{t[name]}"/></marker>'
        )
    return "\n    ".join(out)


def box(
    t,
    x,
    y,
    w,
    h,
    chip,
    title,
    lines,
    *,
    mono=False,
    emph=None,
    title_size=13.5,
    body_size=11.5,
    pad=16,
    chip_h=None,
    line_gap=16,
):
    stroke = t[emph] if emph else t["border"]
    sw = "1.2" if emph else "1"
    fam = f' font-family="{MONO}"' if mono else ""
    ch = chip_h or (h - 32)
    cy = y + (h - ch) / 2
    s = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{t["box"]}" '
        f'fill-opacity="{t["box_op"]}" stroke="{stroke}" stroke-width="{sw}"/>',
        f'<rect x="{x + 12}" y="{cy}" width="3" height="{ch}" rx="1.5" fill="{t[chip]}"/>',
    ]
    tx = x + 12 + 3 + pad - 4
    n = len(lines)
    block = title_size + n * line_gap
    ty = y + (h - block) / 2 + title_size - 1.5
    s.append(
        f'<text x="{tx}" y="{ty:.1f}"{fam} font-size="{title_size}" font-weight="600" '
        f'fill="{t["ink"]}">{title}</text>'
    )
    for i, ln in enumerate(lines):
        s.append(
            f'<text x="{tx}" y="{ty + (i + 1) * line_gap + 1:.1f}" font-size="{body_size}" '
            f'fill="{t["muted"]}">{ln}</text>'
        )
    return "\n    ".join(s)


def label(t, x, y, text):
    return (
        f'<text x="{x}" y="{y}" font-size="10" font-weight="600" fill="{t["muted"]}" '
        f'letter-spacing="1">{text}</text>'
    )


def pipeline(theme):
    t = THEME[theme]
    p = "p" + theme[0]
    W, H = 1160, 362
    o = []
    o.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'font-family="{SANS}" role="img" aria-label="NatCat modelling chain">'
    )
    o.append("  <title>NatCat modelling chain</title>")
    o.append(f"  <defs>\n    {markers(t, p)}\n  </defs>")
    o.append(
        f'  <text x="20" y="30" font-size="18" font-weight="600" fill="{t["ink"]}">'
        f"NatCat modelling chain for tropical-cyclone loss</text>"
    )
    o.append(
        f'  <text x="20" y="52" font-size="12" fill="{t["muted"]}">Modules and data flow: '
        f"event generation, hazard, vulnerability and exposure to event loss and annual "
        f"risk metrics</text>"
    )
    # Row 1
    o.append("  " + label(t, 20, 88, "SINGLE-EVENT PIPELINE"))
    y1, h = 100, 74
    row1 = [
        (20, 180, "Storm track", ["NHC ATCF best track", "or forecast"], None),
        (230, 190, "Track processing", ["interpolation, radius of", "maximum wind, motion"], None),
        (450, 200, "Wind hazard", ["parametric wind field fitted", "to observed wind radii"], None),
        (680, 190, "Vulnerability", ["damage ratio as a", "function of wind speed"], None),
        (
            900,
            240,
            "Event loss",
            ["per location and portfolio,", "ground-up and net of terms"],
            "blue",
        ),
    ]
    for x, w, ti, ls, emph in row1:
        o.append("  " + box(t, x, y1, w, h, "blue", ti, ls, emph=emph))
    o.append(
        f'  <g stroke="{t["blue"]}" stroke-width="1.4" fill="none" marker-end="url(#{p}-blue)">'
    )
    for x, w, *_ in row1[:-1]:
        o.append(
            f'    <line x1="{x + w + 2}" y1="{y1 + h / 2}" x2="{x + w + 27}" y2="{y1 + h / 2}"/>'
        )
    o.append("  </g>")
    # Row 2
    y2 = 250
    o.append("  " + label(t, 20, y2 - 12, "EVENT GENERATION"))
    o.append("  " + label(t, 450, y2 - 12, "OPT-IN MODIFIER"))
    o.append("  " + label(t, 680, y2 - 12, "EXPOSURE"))
    o.append("  " + label(t, 900, y2 - 12, "RISK METRICS"))
    row2 = [
        (
            20,
            180,
            "Historical tracks",
            ["Atlantic best tracks,", "1900&#8211;2020"],
            "neutral",
            None,
        ),
        (
            230,
            190,
            "Stochastic event set",
            ["KDE genesis, Markov walk,", "fitted inland decay"],
            "neutral",
            None,
        ),
        (
            450,
            200,
            "Land surface",
            ["land-cover roughness, eight", "wind sectors, gust factors"],
            "purple",
            None,
        ),
        (
            680,
            190,
            "Exposure",
            ["LitPop, OED portfolios,", "data centres, synthetic"],
            "neutral",
            None,
        ),
        (
            900,
            240,
            "Financial output",
            ["AEP and OEP curves, return", "periods, average annual loss"],
            "orange",
            "orange",
        ),
    ]
    for x, w, ti, ls, chip, emph in row2:
        o.append("  " + box(t, x, y2, w, h, chip, ti, ls, emph=emph))
    ytop = y1 + h + 3
    o.append(
        f'  <g stroke="{t["neutral"]}" stroke-width="1.2" fill="none" marker-end="url(#{p}-neutral)">'
    )
    o.append(f'    <line x1="202" y1="{y2 + h / 2}" x2="227" y2="{y2 + h / 2}"/>')
    ym = 212
    o.append(
        f'    <path d="M325,{y2} V{ym + 6} Q325,{ym} 331,{ym} H504 Q510,{ym} 510,{ym - 6} V{ytop}"/>'
    )
    o.append(
        f'    <path d="M775,{y2} V{ym + 6} Q775,{ym} 781,{ym} H954 Q960,{ym} 960,{ym - 6} V{ytop}"/>'
    )
    o.append("  </g>")
    o.append(
        f'  <line x1="590" y1="{y2}" x2="590" y2="{ytop}" stroke="{t["purple"]}" stroke-width="1.2" '
        f'stroke-dasharray="4 3" fill="none" marker-end="url(#{p}-purple)"/>'
    )
    o.append(
        f'  <line x1="1060" y1="{y1 + h + 1}" x2="1060" y2="{y2 - 3}" stroke="{t["orange"]}" '
        f'stroke-width="1.4" fill="none" marker-end="url(#{p}-orange)"/>'
    )
    # Legend
    ly = 352
    o.append(
        f'  <line x1="20" y1="{ly - 4}" x2="46" y2="{ly - 4}" stroke="{t["neutral"]}" stroke-width="1.4" '
        f'marker-end="url(#{p}-neutral)"/>'
    )
    o.append(f'  <text x="54" y="{ly}" font-size="11" fill="{t["muted"]}">Data flow</text>')
    o.append(
        f'  <line x1="136" y1="{ly - 4}" x2="162" y2="{ly - 4}" stroke="{t["neutral"]}" stroke-width="1.4" '
        f'stroke-dasharray="4 3" marker-end="url(#{p}-neutral)"/>'
    )
    o.append(
        f'  <text x="170" y="{ly}" font-size="11" fill="{t["muted"]}">Optional land-surface wind '
        f"reduction, applied inside the wind hazard</text>"
    )
    o.append("</svg>\n")
    return "\n".join(o)


def architecture(theme):
    t = THEME[theme]
    p = "a" + theme[0]
    W, H = 1160, 446
    o = []
    o.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'font-family="{SANS}" role="img" aria-label="natcat package layout by architectural layer">'
    )
    o.append("  <title>natcat package layout by architectural layer</title>")
    o.append(f"  <defs>\n    {markers(t, p)}\n  </defs>")
    o.append(
        f'  <text x="20" y="30" font-size="18" font-weight="600" fill="{t["ink"]}">'
        f"Package layout of natcat by architectural layer</text>"
    )
    o.append(
        f'  <text x="20" y="52" font-size="12" fill="{t["muted"]}">Sub-packages grouped by layer; '
        f"arrows give the dependency direction; every layer uses natcat.utils</text>"
    )
    cols = [
        (20, "INPUT"),
        (310, "MODEL COMPONENTS"),
        (600, "ENGINE AND FITTING"),
        (890, "ANALYTICS AND OUTPUT"),
    ]
    gy, gh, gw = 76, 300 - 4, 250
    for x, name in cols:
        o.append(
            f'  <rect x="{x}" y="{gy}" width="{gw}" height="{gh}" rx="8" fill="none" '
            f'stroke="{t["group"]}" stroke-width="1" stroke-dasharray="3 3"/>'
        )
        o.append("  " + label(t, x + 16, gy + 24, name))
    bw, bh = 218, 52
    rows = {0: 112, 1: 174, 2: 236, 3: 298}
    pk = [
        (0, 1, "natcat.data", "ATCF and NHC readers, quality", "neutral"),
        (0, 2, "natcat.tracks", "processing, forecast, pipeline", "neutral"),
        (1, 0, "natcat.hazards", "wind field, land surface", "blue"),
        (1, 1, "natcat.vulnerability", "Emanuel curve, curve library", "blue"),
        (1, 2, "natcat.exposure", "OED portfolios, LitPop, OSM", "blue"),
        (1, 3, "natcat.stochastic", "genesis, transitions, decay", "blue"),
        (2, 1, "natcat.loss", "calculator, engine, simulation", "blue"),
        (2, 2, "natcat.calibration", "wind radii, storm losses, stations", "blue"),
        (3, 1, "natcat.financial", "EP curves, terms, results", "orange"),
        (3, 2, "natcat.plotting", "maps, curves, animation, style", "orange"),
    ]
    for c, r, name, desc, chip in pk:
        x = cols[c][0] + 16
        o.append(
            "  "
            + box(
                t,
                x,
                rows[r],
                bw,
                bh,
                chip,
                name,
                [desc],
                mono=True,
                title_size=12.5,
                body_size=11,
                chip_h=26,
                line_gap=17,
            )
        )
    ya = (rows[1] + rows[2] + bh) / 2
    o.append(
        f'  <g stroke="{t["blue"]}" stroke-width="1.4" fill="none" marker-end="url(#{p}-blue)">'
    )
    for x, _ in cols[:-1]:
        o.append(f'    <line x1="{x + gw + 6}" y1="{ya}" x2="{x + gw + 34}" y2="{ya}"/>')
    o.append("  </g>")
    uy = gy + gh + 24
    o.append(
        f'  <g stroke="{t["group"]}" stroke-width="1" stroke-dasharray="3 3">'
        + "".join(
            f'<line x1="{x + gw / 2}" y1="{gy + gh}" x2="{x + gw / 2}" y2="{uy}"/>' for x, _ in cols
        )
        + "</g>"
    )
    o.append(
        f'  <rect x="20" y="{uy}" width="1120" height="44" rx="6" fill="{t["box"]}" '
        f'fill-opacity="{t["box_op"]}" stroke="{t["border"]}"/>'
    )
    o.append(f'  <rect x="32" y="{uy + 12}" width="3" height="20" rx="1.5" fill="{t["purple"]}"/>')
    o.append(
        f'  <text x="47" y="{uy + 27}" font-family="{MONO}" font-size="12.5" font-weight="600" '
        f'fill="{t["ink"]}">natcat.utils</text>'
    )
    o.append(
        f'  <text x="152" y="{uy + 27}" font-size="11.5" fill="{t["muted"]}">geo (great-circle '
        f"distance, bearing) and units (kt, nm, km/h conversions, Saffir-Simpson scale)</text>"
    )
    o.append("</svg>\n")
    return "\n".join(o)


for theme, suf in (("light", ""), ("dark", "_dark")):
    (OUT / f"pipeline_overview{suf}.svg").write_text(pipeline(theme))
    (OUT / f"architecture_packages{suf}.svg").write_text(architecture(theme))
print("ok")
