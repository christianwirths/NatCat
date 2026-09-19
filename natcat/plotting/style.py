"""House visual style for natcat figures.

Provides a colour-blind-safe, brand-neutral palette in two themes, Saffir-Simpson
category colours, matplotlib rcParams management (``apply_style`` /
``style_context``), and small helpers used across ``natcat.plotting`` (figure
headers, currency-formatted axes, source-note captions, figure saving).

Two themes share one typographic system (the bundled Inter typeface, SIL Open
Font License): ``"light"`` for charts, and ``"dark"`` for maps and animations,
where hazard and damage colours read as light on a deep navy base map.
:data:`PALETTE` always holds the colours of the *active* theme;
``style_context(theme=...)`` swaps it for the duration of the block.

All other ``natcat.plotting`` modules apply this style internally via
``style_context()`` so callers never need to invoke it themselves, but it is
also exposed for use in ad-hoc matplotlib code.

Examples
--------
>>> from natcat.plotting.style import style_context
>>> import matplotlib.pyplot as plt
>>> with style_context():
...     fig, ax = plt.subplots()
...     _ = ax.plot([0, 1], [0, 1])
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.colors import BoundaryNorm, LinearSegmentedColormap, ListedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

__all__ = [
    "DEFAULT_THEME",
    "FIGSIZE_MAP",
    "FIGSIZE_SINGLE",
    "MAP_THEME",
    "PALETTE",
    "THEMES",
    "SAFFIR_SIMPSON",
    "SAFFIR_SIMPSON_COLORS",
    "SAFFIR_SIMPSON_ORDER",
    "active_theme",
    "add_header",
    "add_source_note",
    "apply_style",
    "category_colormap",
    "damage_colormap",
    "default_theme",
    "figure_theme",
    "set_theme",
    "wind_colormap",
    "format_currency_axis",
    "save",
    "style_context",
]

#: Colour roles of each theme. ``surface`` is the figure ground, ``panel`` an inset
#: card, ``ink``/``muted``/``faint`` three text weights, ``grid`` the rule colour,
#: ``land``/``ocean``/``coast`` the base map, ``exposure`` the exposure dots,
#: ``track`` a storm track drawn in a single colour; the rest are series colours.
THEMES: Final[dict[str, dict[str, str]]] = {
    "light": {
        "surface": "#FFFFFF",
        "panel": "#F8FAFC",
        "ink": "#0F172A",
        "muted": "#64748B",
        "faint": "#94A3B8",
        "grid": "#E2E8F0",
        "accent": "#2563EB",
        "accent_orange": "#F59E0B",
        "red": "#DC2626",
        "green": "#059669",
        "purple": "#7C3AED",
        "land": "#F1F4F8",
        "ocean": "#E3ECF5",
        "coast": "#9AA8BC",
        "exposure": "#94A3B8",
        "track": "#0F172A",
    },
    "dark": {
        "surface": "#0A101C",
        "panel": "#111B2E",
        "ink": "#E8EEF8",
        "muted": "#93A3BC",
        "faint": "#5F6F8A",
        "grid": "#1D293F",
        "accent": "#38BDF8",
        "accent_orange": "#FBBF24",
        "red": "#F87171",
        "green": "#34D399",
        "purple": "#A78BFA",
        "land": "#18233A",
        "ocean": "#0C1424",
        "coast": "#3C4E6E",
        "exposure": "#5B6F93",
        "track": "#F8FAFC",
    },
}

#: Theme of charts, and of any figure drawn outside a themed context.
DEFAULT_THEME: Final[str] = "light"
#: Theme the map and animation functions use unless told otherwise.
MAP_THEME: Final[str] = "dark"

#: Current default theme per kind of figure; changed by :func:`set_theme`.
_DEFAULT_THEMES: dict[str, str] = {"chart": DEFAULT_THEME, "map": MAP_THEME}

#: Colours of the **active** theme (see :data:`THEMES`). Colour-blind-safe and
#: brand-neutral; mutated in place by :func:`style_context`, so read it at draw time.
PALETTE: Final[dict[str, str]] = dict(THEMES[DEFAULT_THEME])

_THEME_STACK: list[str] = [DEFAULT_THEME]

#: Category label order, weakest to strongest.
SAFFIR_SIMPSON_ORDER: Final[tuple[str, ...]] = ("TD", "TS", "C1", "C2", "C3", "C4", "C5")

#: Saffir-Simpson category -> (lower bound, upper bound) in knots, lower inclusive.
SAFFIR_SIMPSON: Final[dict[str, tuple[float, float]]] = {
    "TD": (0.0, 34.0),
    "TS": (34.0, 64.0),
    "C1": (64.0, 83.0),
    "C2": (83.0, 96.0),
    "C3": (96.0, 113.0),
    "C4": (113.0, 137.0),
    "C5": (137.0, float("inf")),
}

#: Category -> colour (NHC-like), used to colour track segments and footprints by intensity.
SAFFIR_SIMPSON_COLORS: Final[dict[str, str]] = {
    "TD": "#5EBAFF",
    "TS": "#00FAF4",
    "C1": "#FFF3A0",
    "C2": "#FFE775",
    "C3": "#FFC140",
    "C4": "#FF8F20",
    "C5": "#FF6060",
}

#: Default figure size for single-axes figures (curves, histograms, EP curves).
FIGSIZE_SINGLE: Final[tuple[float, float]] = (7.5, 4.5)
#: Default figure size for map figures.
FIGSIZE_MAP: Final[tuple[float, float]] = (11.0, 6.0)

_FONT_STACK: Final[list[str]] = ["Inter", "Helvetica Neue", "Arial", "DejaVu Sans"]


def _register_fonts() -> None:
    """Register the bundled Inter typeface so figures look the same on every machine."""
    for font in sorted((Path(__file__).parent / "fonts").glob("*.ttf")):
        try:
            font_manager.fontManager.addfont(str(font))
        except (OSError, RuntimeError):  # pragma: no cover - a damaged install only
            continue


_register_fonts()


def active_theme() -> str:
    """Name of the theme :data:`PALETTE` currently holds."""
    return _THEME_STACK[-1]


def default_theme(kind: str = "chart") -> str:
    """Theme a figure of the given kind (``"chart"`` or ``"map"``) is drawn in by default."""
    return _DEFAULT_THEMES[kind]


def set_theme(theme: str | None) -> None:
    """Draw every natcat figure in one theme, or restore the defaults with ``None``.

    By default charts are light and maps dark. ``set_theme("dark")`` gives a set of
    figures one look, which is how the published documentation figures are made;
    ``set_theme("light")`` suits print. An explicit ``theme=`` argument on a
    plotting function still wins.

    Examples
    --------
    >>> set_theme("dark")
    >>> default_theme("chart")
    'dark'
    >>> set_theme(None)
    >>> default_theme("chart"), default_theme("map")
    ('light', 'dark')
    """
    if theme is not None and theme not in THEMES:
        raise ValueError(f"theme must be None or one of {sorted(THEMES)}, got {theme!r}")
    _DEFAULT_THEMES["chart"] = theme or DEFAULT_THEME
    _DEFAULT_THEMES["map"] = theme or MAP_THEME
    if len(_THEME_STACK) == 1:
        _THEME_STACK[0] = _DEFAULT_THEMES["chart"]
        PALETTE.clear()
        PALETTE.update(THEMES[_THEME_STACK[0]])


def figure_theme(fig: Figure) -> str:
    """Theme a figure was drawn in, read off the luminance of its background."""
    red, green, blue, _ = fig.get_facecolor()
    return "dark" if 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.5 else "light"


_C5_PLOT_CEILING: Final[float] = 200.0


def category_colormap() -> tuple[ListedColormap, BoundaryNorm]:
    """Build a discrete colormap and norm for the Saffir-Simpson scale.

    Returns
    -------
    tuple[matplotlib.colors.ListedColormap, matplotlib.colors.BoundaryNorm]
        A colormap with one colour per category (TD..C5) and a norm whose
        boundaries are the category wind-speed thresholds in knots (the
        open-ended C5 bin is capped at 200 kt for normalisation purposes).

    Examples
    --------
    >>> cmap, norm = category_colormap()
    >>> cmap.N
    7
    """
    colors = [SAFFIR_SIMPSON_COLORS[label] for label in SAFFIR_SIMPSON_ORDER]
    boundaries = [SAFFIR_SIMPSON[label][0] for label in SAFFIR_SIMPSON_ORDER] + [_C5_PLOT_CEILING]
    cmap = ListedColormap(colors, name="saffir_simpson")
    norm = BoundaryNorm(boundaries, cmap.N)
    return cmap, norm


def damage_colormap(theme: str | None = None) -> ListedColormap:
    """Sequential colormap for damage ratios, light on dark or dark on light.

    On the light theme it is matplotlib's ``Reds`` with the near-white start
    trimmed off: pale rose at zero, deep red at the top, so a small but non-zero
    damage ratio is still visible against the grey exposure layer. On the dark
    theme the order of lightness flips, as it must on a dark ground: a dim
    ember red at zero rising through orange to a pale yellow at the top, so the
    damage core glows. Both are single ramps of monotone lightness.

    Parameters
    ----------
    theme : {"light", "dark"}, optional
        Defaults to the active theme.

    Returns
    -------
    matplotlib.colors.ListedColormap

    Examples
    --------
    >>> damage_colormap().N
    256
    """
    if (theme or active_theme()) == "dark":
        ramp = LinearSegmentedColormap.from_list(
            "natcat_damage_dark_ramp",
            ["#5A1A1E", "#8F2222", "#CC3A22", "#F0722B", "#FBB040", "#FFF0B5"],
        )
        colors = ramp(np.linspace(0.0, 1.0, 256))
        # The faint fringe of a footprint fades into the base map instead of ending in an edge.
        colors[:, 3] = np.clip(0.45 + 0.55 * np.linspace(0.0, 1.0, 256) / 0.3, 0.0, 1.0)
        return ListedColormap(colors, name="natcat_damage_dark")
    base = mpl.colormaps["Reds"]
    return ListedColormap(base(np.linspace(0.12, 1.0, 256)), name="natcat_damage")


def wind_colormap(n_bands: int, theme: str | None = None) -> ListedColormap:
    """One cool hue in ``n_bands`` steps for wind-speed bands drawn over a damage layer.

    Cool against the warm damage ramp, so the two layers never read as one.
    Blue-violet deepening with wind on the light theme; teal brightening to a
    pale cyan on the dark theme.

    Examples
    --------
    >>> wind_colormap(7).N
    7
    """
    if (theme or active_theme()) == "dark":
        ramp = LinearSegmentedColormap.from_list(
            "natcat_wind_dark_ramp", ["#1D5068", "#2383A3", "#35B6D8", "#8BE4F3", "#E2FBFF"]
        )
        return ListedColormap(ramp(np.linspace(0.0, 1.0, n_bands)), name="natcat_wind_dark")
    base = mpl.colormaps["BuPu"]
    return ListedColormap(base(np.linspace(0.30, 1.0, n_bands)), name="natcat_wind")


def _build_rc() -> dict[str, object]:
    """Return the rcParams dict defining the house style."""
    return {
        "font.family": "sans-serif",
        "font.sans-serif": list(_FONT_STACK),
        "font.size": 10,
        "axes.titlesize": 12.5,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.labelsize": 9.5,
        "axes.labelcolor": PALETTE["muted"],
        "axes.labelpad": 6.0,
        "axes.titlecolor": PALETTE["ink"],
        "axes.titlepad": 10.0,
        "axes.edgecolor": PALETTE["faint"],
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.facecolor": PALETTE["surface"],
        "axes.axisbelow": True,
        "grid.alpha": 1.0,
        "grid.linewidth": 0.7,
        "grid.color": PALETTE["grid"],
        "xtick.color": PALETTE["faint"],
        "ytick.color": PALETTE["faint"],
        "xtick.labelcolor": PALETTE["muted"],
        "ytick.labelcolor": PALETTE["muted"],
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "xtick.major.size": 3.0,
        "ytick.major.size": 0.0,
        "xtick.minor.size": 1.8,
        "ytick.minor.size": 0.0,
        "xtick.major.pad": 5.0,
        "ytick.major.pad": 5.0,
        "text.color": PALETTE["ink"],
        "legend.frameon": False,
        "legend.fontsize": 9,
        "legend.labelcolor": PALETTE["ink"],
        "figure.figsize": FIGSIZE_SINGLE,
        "figure.facecolor": PALETTE["surface"],
        "figure.titlesize": 13,
        "figure.titleweight": "bold",
        "lines.linewidth": 1.8,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "patch.linewidth": 0.0,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
        "savefig.facecolor": "auto",
        "savefig.edgecolor": "auto",
        "savefig.pad_inches": 0.22,
    }


def apply_style() -> None:
    """Apply the natcat house style to the global matplotlib rcParams.

    This mutates ``matplotlib.rcParams`` for the remainder of the process
    (or until reset). Prefer ``style_context()`` inside library code so the
    change does not leak into unrelated plots.

    Examples
    --------
    >>> apply_style()
    """
    mpl.rcParams.update(_build_rc())


@contextmanager
def style_context(theme: str | None = None) -> Iterator[None]:
    """Context manager applying the house style only for its duration.

    Parameters
    ----------
    theme : {"light", "dark"}, optional
        Theme to draw in. ``None`` keeps the theme of the enclosing
        ``style_context`` (:data:`DEFAULT_THEME` at the top level), so library
        helpers called inside a themed block inherit it. :data:`PALETTE` holds
        the theme's colours inside the block and is restored afterwards.

    Yields
    ------
    None

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> with style_context():
    ...     fig, ax = plt.subplots()
    >>> with style_context("dark"):
    ...     PALETTE["surface"]
    '#0A101C'
    """
    name = theme or active_theme()
    if name not in THEMES:
        raise ValueError(f"theme must be one of {sorted(THEMES)}, got {name!r}")
    previous = dict(PALETTE)
    _THEME_STACK.append(name)
    PALETTE.clear()
    PALETTE.update(THEMES[name])
    try:
        with mpl.rc_context(rc=_build_rc()):
            yield
    finally:
        _THEME_STACK.pop()
        PALETTE.clear()
        PALETTE.update(previous)


def _format_currency(value: float, _pos: int | None = None) -> str:
    """Format a raw dollar amount as a compact tick label, e.g. 1e9 -> '$1B'."""
    sign = "-" if value < 0 else ""
    magnitude = abs(value)
    if magnitude >= 1e12:
        text = f"{magnitude / 1e12:g}T"
    elif magnitude >= 1e9:
        text = f"{magnitude / 1e9:g}B"
    elif magnitude >= 1e6:
        text = f"{magnitude / 1e6:g}M"
    elif magnitude >= 1e3:
        text = f"{magnitude / 1e3:g}K"
    else:
        text = f"{magnitude:g}"
    return f"{sign}${text}"


def format_currency_axis(ax: mpl.axes.Axes, axis: str = "x") -> None:
    """Format an axis's tick labels as compact currency (e.g. $1B, $100M).

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Axes whose ticks should be reformatted.
    axis : str, default "x"
        Which axis to format, ``"x"`` or ``"y"``.

    Raises
    ------
    ValueError
        If ``axis`` is not ``"x"`` or ``"y"``.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> _ = ax.plot([1e8, 1e9, 1e10], [0, 1, 2])
    >>> format_currency_axis(ax, axis="x")
    """
    formatter = FuncFormatter(_format_currency)
    if axis == "x":
        ax.xaxis.set_major_formatter(formatter)
    elif axis == "y":
        ax.yaxis.set_major_formatter(formatter)
    else:
        raise ValueError(f"axis must be 'x' or 'y', got {axis!r}")


def add_header(
    ax: mpl.axes.Axes,
    title: str,
    subtitle: str | None = None,
    *,
    title_size: float = 13.5,
    subtitle_size: float = 9.5,
    pad: float = 8.0,
) -> None:
    """Set a two-level header above an axes: a semibold title and a muted subtitle.

    The title says what the figure shows; the subtitle carries the reading aid
    (the quantity, its unit, the data behind it). Both are left-aligned with the
    axes. Any title set with ``ax.set_title`` is cleared.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Axes to head. For a multi-panel figure pass the top-left axes.
    title : str
        Headline.
    subtitle : str, optional
        Second line, in the muted text colour.
    title_size, subtitle_size : float
        Font sizes in points.
    pad : float, default 8.0
        Gap between the axes and the lowest header line, in points.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> add_header(ax, "Exceedance probability", "Annual, USD, 1,000 simulated years")
    """
    theme = THEMES[figure_theme(ax.figure)]
    ax.set_title("")
    offset = pad
    if subtitle:
        ax.annotate(
            subtitle,
            xy=(0.0, 1.0),
            xycoords="axes fraction",
            xytext=(0.0, offset),
            textcoords="offset points",
            fontsize=subtitle_size,
            color=theme["muted"],
            ha="left",
            va="bottom",
            annotation_clip=False,
        )
        offset += (subtitle.count(chr(10)) + 1) * subtitle_size * 1.25 + 4.0
    ax.annotate(
        title,
        xy=(0.0, 1.0),
        xycoords="axes fraction",
        xytext=(0.0, offset),
        textcoords="offset points",
        fontsize=title_size,
        fontweight="semibold",
        color=theme["ink"],
        ha="left",
        va="bottom",
        annotation_clip=False,
    )


def add_source_note(fig: Figure, text: str, *, gap_in: float = 0.14, wordmark: bool = True) -> None:
    """Add a small grey source-attribution note directly below the figure content.

    The note is placed just under the lowest drawn artist (axes, colorbar or
    legend), so it stays attached to the figure regardless of the map aspect
    ratio and of ``bbox_inches="tight"`` cropping.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        Figure to annotate.
    text : str
        Note text, e.g. ``"Source: NHC ATCF best track; LitPop exposure"``.
    gap_in : float, default 0.14
        Vertical gap between the content and the note, in inches.
    wordmark : bool, default True
        Also set a small ``natcat`` wordmark at the right end of the same line.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> add_source_note(fig, "Source: NHC ATCF best track")
    """
    with style_context():
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        bbox = fig.get_tightbbox(renderer)
        width_in, height_in = fig.get_size_inches()
        theme = THEMES[figure_theme(fig)]
        x = max(bbox.x0 / width_in, 0.0)
        y = bbox.y0 / height_in - gap_in / height_in
        fig.text(x, y, text, fontsize=7.5, color=theme["faint"], ha="left", va="top")
        if wordmark:
            fig.text(
                min(bbox.x1 / width_in, 1.0),
                y,
                "natcat",
                fontsize=8.0,
                fontweight="semibold",
                color=theme["faint"],
                ha="right",
                va="top",
            )


def save(fig: Figure, path: str | Path, formats: tuple[str, ...] = ("png",)) -> Path | list[Path]:
    """Save a figure to one or more formats, creating parent directories.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        Figure to save.
    path : str or pathlib.Path
        Destination path. Its suffix is replaced by each entry in ``formats``.
    formats : tuple[str, ...], default ("png",)
        File extensions (without a leading dot) to save.

    Returns
    -------
    pathlib.Path or list[pathlib.Path]
        The saved path if a single format was requested, otherwise the list
        of saved paths.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> out = save(fig, "/tmp/example.png")  # doctest: +SKIP
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    with style_context():
        for fmt in formats:
            out_path = destination.with_suffix(f".{fmt.lstrip('.')}")
            fig.savefig(out_path)
            saved.append(out_path)
    return saved[0] if len(saved) == 1 else saved
