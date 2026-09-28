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

from collections.abc import Callable, Iterator, Sequence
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
    "add_panel_label",
    "add_source_note",
    "apply_style",
    "journal_axes",
    "mark_saffir_simpson",
    "category_colormap",
    "damage_colormap",
    "default_theme",
    "figure_theme",
    "set_theme",
    "wind_colormap",
    "format_currency_axis",
    "log_ticks",
    "save",
    "save_themes",
    "themed_path",
    "style_context",
]

#: Colour roles of each theme. ``surface`` is the ground the figure is drawn on (a
#: saved PNG is transparent, see :func:`save`, so it is the host page's colour:
#: GitHub light ``#FFFFFF`` or GitHub dark ``#0D1117``), ``panel`` an inset,
#: ``ink``/``muted``/``faint`` three text weights, ``spine`` the axis lines and
#: ticks, ``grid`` the rule colour, ``land``/``ocean``/``coast`` the base map,
#: ``exposure`` the exposure dots, ``track`` a storm track drawn in a single
#: colour; the rest are series colours (Okabe-Ito hues tuned per ground:
#: blue, orange, vermillion, bluish green, reddish purple). The dark greys read
#: on GitHub dark (#0D1117) and on MkDocs Material slate (#1E2129) alike. The
#: three text weights ``ink``, ``muted`` and ``faint`` all reach a WCAG contrast
#: of at least 4.5:1 on their theme's ``surface`` and ``panel`` (and, dark, on
#: #1E2129), so any of them may set text; series colours are for marks only.
THEMES: Final[dict[str, dict[str, str]]] = {
    "light": {
        "surface": "#FFFFFF",
        "panel": "#F6F8FA",
        "ink": "#1F2328",
        "muted": "#59636E",
        "faint": "#6A737D",
        "spine": "#8C959F",
        "grid": "#E4E8EC",
        "accent": "#0072B2",
        "accent_orange": "#C77C00",
        "red": "#C95418",
        "green": "#008A68",
        "purple": "#B4508A",
        "land": "#EEF1F4",
        "ocean": "#DCE7F1",
        "coast": "#8E9AAB",
        "exposure": "#7D8898",
        "track": "#1F2328",
    },
    "dark": {
        "surface": "#0D1117",
        "panel": "#161B22",
        "ink": "#E6EDF3",
        "muted": "#9EA7B3",
        "faint": "#868F9A",
        "spine": "#6E7781",
        "grid": "#2A313C",
        "accent": "#56B4E9",
        "accent_orange": "#E8A93A",
        "red": "#F0845A",
        "green": "#3CC29A",
        "purple": "#DA8FBE",
        "land": "#1D2530",
        "ocean": "#111822",
        "coast": "#4A5668",
        "exposure": "#71809A",
        "track": "#F0F6FC",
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
    # C2-C5 are spaced so that neighbouring categories differ by at least 20
    # CIELAB units (C1-C2 about 30); the NHC-like sequence is kept.
    "C2": "#FFD84D",
    "C3": "#FFB03A",
    "C4": "#FF8420",
    "C5": "#FF5A5A",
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
    """Sequential colormap for damage ratios: one violet hue, in both themes.

    Damage is violet, wind is teal (:func:`wind_colormap`) and storm tracks
    carry the warm Saffir-Simpson colours, so the three layers never share a
    hue when they are drawn together. Lightness changes monotonically, so
    equal steps in damage ratio read as equal steps in colour and the scale
    survives grey-scale printing and colour-vision deficiency. The direction
    follows the ground: on the light theme low damage is a pale lavender and
    high damage a deep violet; on the dark theme low damage is a dim violet and
    high damage a pale lilac, so the damage core is always the element with
    the most contrast. On the dark theme the lowest tenth also fades in
    opacity, so the faint fringe of a footprint merges into the base map
    instead of ending in an edge.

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
            ["#3A2263", "#5B3794", "#8459C0", "#AE86DF", "#D6BDF3", "#F4EBFF"],
        )
        colors = ramp(np.linspace(0.0, 1.0, 256))
        colors[:, 3] = np.clip(0.55 + 0.45 * np.linspace(0.0, 1.0, 256) / 0.12, 0.0, 1.0)
        return ListedColormap(colors, name="natcat_damage_dark")
    ramp = LinearSegmentedColormap.from_list(
        "natcat_damage_ramp", ["#EDE3F6", "#CBB2E4", "#A283CD", "#7A52B3", "#532A92", "#2F0F63"]
    )
    return ListedColormap(ramp(np.linspace(0.0, 1.0, 256)), name="natcat_damage")


def wind_colormap(n_bands: int, theme: str | None = None) -> ListedColormap:
    """One teal hue in ``n_bands`` steps for wind speed, in both themes.

    Teal against the violet damage ramp and the warm track colours, so wind,
    damage and track never read as one layer. On the light theme the teal
    deepens with wind; on the dark theme it brightens to a pale cyan.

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
    ramp = LinearSegmentedColormap.from_list(
        "natcat_wind_ramp", ["#BFE6EC", "#7CC7D6", "#3A9FBA", "#1A7596", "#0D4A6B"]
    )
    return ListedColormap(ramp(np.linspace(0.0, 1.0, n_bands)), name="natcat_wind")


def _build_rc() -> dict[str, object]:
    """Return the rcParams dict defining the house style.

    Journal-style axes: thin left and bottom spines, short outward ticks on
    both axes (minor ticks where an axis is logarithmic), a light horizontal
    grid only, and a frameless legend.
    """
    return {
        "font.family": "sans-serif",
        "font.sans-serif": list(_FONT_STACK),
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.labelsize": 9,
        "axes.labelcolor": PALETTE["ink"],
        "axes.labelpad": 5.0,
        "axes.titlecolor": PALETTE["ink"],
        "axes.titlepad": 8.0,
        "axes.edgecolor": PALETTE["spine"],
        "axes.linewidth": 0.7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "axes.facecolor": PALETTE["surface"],
        "axes.axisbelow": True,
        "grid.alpha": 1.0,
        "grid.linewidth": 0.6,
        "grid.color": PALETTE["grid"],
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.color": PALETTE["spine"],
        "ytick.color": PALETTE["spine"],
        "xtick.labelcolor": PALETTE["muted"],
        "ytick.labelcolor": PALETTE["muted"],
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "xtick.minor.size": 2.0,
        "ytick.minor.size": 2.0,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "xtick.minor.width": 0.5,
        "ytick.minor.width": 0.5,
        "xtick.major.pad": 3.5,
        "ytick.major.pad": 3.5,
        "text.color": PALETTE["ink"],
        # Math text (``$v_{\mathrm{thresh}}$``) in the body typeface, upright, so
        # symbols with subscripts sit in the same type as the words around them.
        "mathtext.default": "regular",
        "legend.frameon": False,
        "legend.fontsize": 8,
        "legend.labelcolor": PALETTE["ink"],
        "legend.handlelength": 1.8,
        "legend.borderaxespad": 0.4,
        "figure.figsize": FIGSIZE_SINGLE,
        "figure.facecolor": PALETTE["surface"],
        "figure.titlesize": 12,
        "figure.titleweight": "semibold",
        "lines.linewidth": 1.6,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "patch.linewidth": 0.0,
        "errorbar.capsize": 0.0,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
        "savefig.facecolor": "auto",
        "savefig.edgecolor": "auto",
        "savefig.pad_inches": 0.12,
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
    '#0D1117'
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
    title_size: float = 12.0,
    subtitle_size: float = 8.5,
    pad: float = 8.0,
    x_offset: float = 0.0,
) -> None:
    """Set a two-level header above an axes: a semibold title and a muted subtitle.

    The title describes what is plotted (not what it proves); the subtitle
    carries the data basis: source, sample size, period and units. Both are left-aligned with the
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
    x_offset : float, default 0.0
        Horizontal shift of the header in points, e.g. negative to align it
        with panel letters set left of the axes.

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
            xytext=(x_offset, offset),
            textcoords="offset points",
            fontsize=subtitle_size,
            color=theme["muted"],
            ha="left",
            va="bottom",
            annotation_clip=False,
        )
        offset += (subtitle.count(chr(10)) + 1) * subtitle_size * 1.3 + 3.0
    ax.annotate(
        title,
        xy=(0.0, 1.0),
        xycoords="axes fraction",
        xytext=(x_offset, offset),
        textcoords="offset points",
        fontsize=title_size,
        fontweight="semibold",
        color=theme["ink"],
        ha="left",
        va="bottom",
        annotation_clip=False,
    )


def add_source_note(
    fig: Figure, text: str, *, gap_in: float = 0.12, wordmark: bool = False
) -> None:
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
    gap_in : float, default 0.12
        Vertical gap between the content and the note, in inches.
    wordmark : bool, default False
        Also set a small ``natcat`` wordmark at the right end of the same line.
        Off by default: documentation figures carry the attribution only.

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
        fig.text(x, y, text, fontsize=7.0, color=theme["faint"], ha="left", va="top")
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


def themed_path(path: str | Path, theme: str | None = None) -> Path:
    """File name of a figure in a theme: ``name.png`` light, ``name_dark.png`` dark.

    Examples
    --------
    >>> themed_path("figs/ep_curves.png", "dark").name
    'ep_curves_dark.png'
    >>> themed_path("figs/ep_curves.png", "light").name
    'ep_curves.png'
    """
    destination = Path(path)
    if (theme or active_theme()) == "dark" and not destination.stem.endswith("_dark"):
        return destination.with_name(f"{destination.stem}_dark{destination.suffix}")
    return destination


def save(
    fig: Figure,
    path: str | Path,
    formats: tuple[str, ...] = ("png",),
    *,
    transparent: bool = True,
) -> Path | list[Path]:
    """Save a figure to one or more formats, creating parent directories.

    With ``transparent`` (the default) the figure ground and every axes whose
    fill is the figure ground are left transparent, so the image sits on the
    host page (GitHub light or dark, MkDocs Material default or slate) without
    a visible box. Axes with a fill of their own, such as a map's ocean, keep
    it. The figure itself is not changed.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        Figure to save.
    path : str or pathlib.Path
        Destination path. Its suffix is replaced by each entry in ``formats``.
        The name is used as given; see :func:`themed_path` and
        :func:`save_themes` for the ``name_dark.png`` convention.
    formats : tuple[str, ...], default ("png",)
        File extensions (without a leading dot) to save.
    transparent : bool, default True
        Leave the figure ground transparent.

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
    from matplotlib.colors import same_color

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ground = fig.get_facecolor()
    cleared = []
    if transparent:
        for ax in fig.get_axes():
            face = ax.get_facecolor()
            if face[3] > 0 and same_color(face[:3], ground[:3]):
                cleared.append((ax, face))
                ax.set_facecolor("none")
    saved: list[Path] = []
    try:
        with style_context():
            for fmt in formats:
                out_path = destination.with_suffix(f".{fmt.lstrip('.')}")
                if transparent:
                    fig.savefig(out_path, facecolor="none", edgecolor="none")
                else:
                    fig.savefig(out_path)
                saved.append(out_path)
    finally:
        for ax, face in cleared:
            ax.set_facecolor(face)
    return saved[0] if len(saved) == 1 else saved


def save_themes(
    draw: Callable[[], Figure | tuple],
    path: str | Path,
    themes: Sequence[str] = ("light", "dark"),
    **kwargs,
) -> list[Path]:
    """Draw a figure once per theme and save each as ``name.png`` / ``name_dark.png``.

    ``draw`` is called with no arguments inside :func:`set_theme` for each
    theme in turn and returns the figure (or a ``(fig, ax)`` tuple); the
    figure is saved with :func:`save` under :func:`themed_path` and closed.
    The default themes are restored afterwards.

    Parameters
    ----------
    draw : callable
        Builds the figure in the active theme.
    path : str or pathlib.Path
        Light-theme destination; the dark variant gets a ``_dark`` suffix.
    themes : sequence of {"light", "dark"}, default ("light", "dark")
        Themes to render.
    **kwargs
        Forwarded to :func:`save`.

    Returns
    -------
    list[pathlib.Path]
        The saved files, in theme order.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> def draw():
    ...     fig, ax = plt.subplots()
    ...     return fig
    >>> save_themes(draw, "/tmp/example.png")  # doctest: +SKIP
    """
    import matplotlib.pyplot as plt

    previous = dict(_DEFAULT_THEMES)
    written: list[Path] = []
    try:
        for theme in themes:
            set_theme(theme)
            with style_context(theme):
                result = draw()
                fig = result[0] if isinstance(result, tuple) else result
                out = save(fig, themed_path(path, theme), **kwargs)
            plt.close(fig)
            written.extend(out if isinstance(out, list) else [out])
    finally:
        set_theme(None)
        _DEFAULT_THEMES.update(previous)
        if len(_THEME_STACK) == 1:
            _THEME_STACK[0] = _DEFAULT_THEMES["chart"]
            PALETTE.clear()
            PALETTE.update(THEMES[_THEME_STACK[0]])
    return written


def add_panel_label(
    ax: mpl.axes.Axes,
    letter: str,
    title: str | None = None,
    *,
    pad: float = 6.0,
    x_offset: float = 0.0,
) -> None:
    """Journal-style panel label: a bold letter top-left outside the axes, then a short title.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Panel to label.
    letter : str
        Panel letter, e.g. ``"a"``.
    title : str, optional
        Short panel title set after the letter.
    pad : float, default 6.0
        Gap between the axes top and the label baseline, in points.
    x_offset : float, default 0.0
        Horizontal shift of the letter in points (negative moves it left, e.g.
        to align it with the y tick labels).

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> add_panel_label(ax, "a", "Decay exponent")
    """
    theme = THEMES[figure_theme(ax.figure)]
    ax.set_title("")
    ax.annotate(
        letter,
        xy=(0.0, 1.0),
        xycoords="axes fraction",
        xytext=(x_offset, pad),
        textcoords="offset points",
        fontsize=11.0,
        fontweight="bold",
        color=theme["ink"],
        ha="left",
        va="bottom",
        annotation_clip=False,
    )
    if title:
        ax.annotate(
            title,
            xy=(0.0, 1.0),
            xycoords="axes fraction",
            xytext=(x_offset + 13.0, pad + 0.6),
            textcoords="offset points",
            fontsize=9.5,
            fontweight="medium",
            color=theme["ink"],
            ha="left",
            va="bottom",
            annotation_clip=False,
        )


def log_ticks(ax: mpl.axes.Axes, axis: str = "both") -> None:
    """Decade major ticks and 2-9 minor ticks on logarithmic axes.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> ax.set_xscale("log")
    >>> log_ticks(ax, "x")
    """
    from matplotlib.ticker import LogLocator, NullFormatter

    targets = {"x": [ax.xaxis], "y": [ax.yaxis], "both": [ax.xaxis, ax.yaxis]}[axis]
    for target in targets:
        target.set_major_locator(LogLocator(base=10.0, numticks=16))
        target.set_minor_locator(LogLocator(base=10.0, subs=np.arange(2, 10), numticks=16))
        target.set_minor_formatter(NullFormatter())


def journal_axes(ax: mpl.axes.Axes, *, grid: str = "y") -> None:
    """Journal-style axes in the active theme.

    Thin ``spine``-coloured left and bottom spines, short outward ticks on both
    axes (minor ticks shorter), tick labels in ``muted``, axis labels in ``ink``,
    and light rules: ``grid="y"`` horizontal rules (the default), ``"both"``
    horizontal and vertical, ``"none"`` no rules.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> journal_axes(ax, grid="both")
    """
    if grid not in ("y", "both", "none"):
        raise ValueError(f"grid must be 'y', 'both' or 'none', got {grid!r}")
    ax.set_axisbelow(True)
    ax.grid(False)
    if grid in ("y", "both"):
        ax.grid(True, axis="y", which="major", color=PALETTE["grid"], linewidth=0.6)
    if grid == "both":
        ax.grid(True, axis="x", which="major", color=PALETTE["grid"], linewidth=0.6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_visible(True)
        ax.spines[side].set_color(PALETTE["spine"])
        ax.spines[side].set_linewidth(0.7)
    ax.tick_params(axis="both", which="both", direction="out", colors=PALETTE["spine"],
                   labelcolor=PALETTE["muted"], labelsize=8)  # fmt: skip
    ax.tick_params(axis="both", which="major", length=3.5, width=0.7)
    ax.tick_params(axis="both", which="minor", length=2.0, width=0.5)
    ax.xaxis.label.set_color(PALETTE["ink"])
    ax.yaxis.label.set_color(PALETTE["ink"])


#: Hurricane categories marked on wind axes by :func:`mark_saffir_simpson`.
HURRICANE_CATEGORIES: Final[tuple[str, ...]] = ("C1", "C2", "C3", "C4", "C5")


def mark_saffir_simpson(
    ax: mpl.axes.Axes,
    *,
    categories: Sequence[str] = HURRICANE_CATEGORIES,
    label_y: float = 0.985,
    ymax: float = 1.0,
    fontsize: float = 7.5,
    axis: str = "x",
) -> None:
    """Mark the Saffir-Simpson thresholds on a wind axis, the one house convention.

    A thin rule in the ``grid`` colour at the lower bound of each category
    (1-min sustained wind, kt) and the category name in ``muted``: on an x wind
    axis just right of the rule at the top of the plot area, on a y wind axis
    (``axis="y"``) outside the plot area at the right end of the rule. Every
    figure with a wind axis marks the categories this way; call it after the
    axis limits are set.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Axes whose x axis is 1-min sustained wind in knots.
    categories : sequence of str, default ("C1", ..., "C5")
        Keys of :data:`SAFFIR_SIMPSON` to mark, e.g. add ``"TS"`` for 34 kt.
    label_y : float, default 0.985
        Height of the labels' top edge, in axes fraction.
    ymax : float, default 1.0
        Top of the rules, in axes fraction (stop them below a key); x axis only.
    fontsize : float, default 7.5
    axis : {"x", "y"}, default "x"
        Which axis carries the wind.

    Examples
    --------
    >>> import matplotlib.pyplot as plt
    >>> fig, ax = plt.subplots()
    >>> ax.set_xlim(40, 170)
    (40.0, 170.0)
    >>> mark_saffir_simpson(ax)
    >>> len(ax.lines)
    5
    """
    if axis not in ("x", "y"):
        raise ValueError(f"axis must be 'x' or 'y', got {axis!r}")
    if axis == "y":
        low, high = sorted(ax.get_ylim())
        for category in categories:
            kt = SAFFIR_SIMPSON[category][0]
            if not low < kt < high:
                continue
            ax.axhline(kt, color=PALETTE["grid"], lw=0.8, zorder=0)
            ax.annotate(
                category, (1.0, kt), xycoords=ax.get_yaxis_transform(), xytext=(4, 0),
                textcoords="offset points", ha="left", va="center", fontsize=fontsize,
                color=PALETTE["muted"], annotation_clip=False,
            )  # fmt: skip
        return
    low, high = sorted(ax.get_xlim())
    transform = ax.get_xaxis_transform()
    for category in categories:
        kt = SAFFIR_SIMPSON[category][0]
        if not low < kt < high:
            continue
        ax.axvline(kt, ymax=ymax, color=PALETTE["grid"], lw=0.8, zorder=0)
        ax.annotate(
            category,
            (kt, label_y),
            xycoords=transform,
            xytext=(2.5, 0),
            textcoords="offset points",
            ha="left",
            va="top",
            fontsize=fontsize,
            color=PALETTE["muted"],
            annotation_clip=False,
        )
