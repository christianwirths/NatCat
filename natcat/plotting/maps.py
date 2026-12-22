"""Map-based figures: base maps, tracks, footprints, genesis points, catalogs.

Cartopy is a heavy optional dependency, so it is imported lazily inside each
function body (via ``_require_cartopy``) rather than at module import time.
This keeps ``import natcat`` and ``import natcat.plotting`` working even when
cartopy is not installed; only calling one of these functions requires it.

Notes
-----
All functions accept an existing ``ax`` (a cartopy ``GeoAxes``) and always
return ``(fig, ax)`` (or ``(fig, (ax1, ax2))`` for the two-panel comparison),
never call ``plt.show()``, and never save a figure unless the caller does so
explicitly (see ``natcat.plotting.style.save``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from matplotlib.colors import LogNorm, Normalize
from matplotlib.lines import Line2D

from natcat.plotting.style import (
    PALETTE,
    SAFFIR_SIMPSON,
    SAFFIR_SIMPSON_COLORS,
    SAFFIR_SIMPSON_ORDER,
    add_header,
    add_panel_label,
    category_colormap,
    damage_colormap,
    default_theme,
    figure_theme,
    style_context,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

__all__ = [
    "map_figsize",
    "base_map",
    "damage_ratio_ceiling",
    "plot_catalog",
    "plot_catalog_comparison",
    "plot_footprint",
    "plot_genesis",
    "plot_track",
    "tiling_marker_size",
]

_CARTOPY_HINT = (
    "cartopy is required for natcat.plotting.maps. Install it with "
    "`conda install -c conda-forge cartopy` (recommended) or `pip install cartopy`."
)


#: Damage ratios at or below this are not drawn on footprint maps (0.1 %).
DAMAGE_RATIO_FLOOR: float = 1e-3


def tiling_marker_size(
    ax: Axes,
    lon: Sequence[float],
    lat: Sequence[float],
    *,
    scale: float = 1.15,
    bounds: tuple[float, float] = (3.0, 80.0),
) -> float:
    """Scatter marker area (points²) at which the given points tile the map.

    Exposure data usually sit on a regular grid (LitPop: 150 arc-seconds). A
    marker whose diameter matches the grid spacing turns the point cloud into
    a continuous, raster-like field instead of a set of overlapping discs, and
    the size adapts automatically to the map extent and figure size.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Cartopy ``GeoAxes`` the points will be drawn on, with its extent set.
    lon, lat : sequence of float
        Point coordinates in degrees.
    scale : float, default 1.15
        Marker diameter as a multiple of the median nearest-neighbour spacing;
        slightly above one closes hairline gaps between neighbours.
    bounds : tuple of float, default (3.0, 80.0)
        Clip range for the returned area, so sparse random portfolios still
        get visible markers and coarse grids do not become blobs.

    Returns
    -------
    float
        Value to pass as ``s`` to :meth:`matplotlib.axes.Axes.scatter`.
    """
    from scipy.spatial import cKDTree

    points = np.c_[np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)]
    if len(points) < 2:
        return float(bounds[0])
    distances, _ = cKDTree(points).query(points, k=2)
    spacing = float(np.median(distances[:, 1]))
    if not np.isfinite(spacing) or spacing <= 0.0:
        return float(bounds[0])

    ax.apply_aspect()
    bbox = ax.get_window_extent()
    lon_min, lon_max, lat_min, lat_max = ax.get_extent()
    dots_per_point = ax.figure.dpi / 72.0
    points_per_degree = (
        min(bbox.width / max(lon_max - lon_min, 1e-9), bbox.height / max(lat_max - lat_min, 1e-9))
        / dots_per_point
    )
    diameter = spacing * points_per_degree * scale
    return float(np.clip(diameter**2, *bounds))


def _require_cartopy():
    """Import cartopy lazily, raising a clear error if it is unavailable."""
    try:
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature
    except ImportError as exc:  # pragma: no cover - exercised only without cartopy
        raise ImportError(_CARTOPY_HINT) from exc
    return ccrs, cfeature


def _category_from_kt(wind_kt: Sequence[float] | np.ndarray) -> np.ndarray:
    """Map wind speeds (kt) to Saffir-Simpson category labels, vectorised."""
    wind = np.asarray(wind_kt, dtype=float)
    labels = np.full(wind.shape, SAFFIR_SIMPSON_ORDER[-1], dtype=object)
    for category in SAFFIR_SIMPSON_ORDER:
        lo, hi = SAFFIR_SIMPSON[category]
        labels[(wind >= lo) & (wind < hi)] = category
    return labels


def _category_legend_handles(linewidth: float = 3.0) -> list[Line2D]:
    return [
        Line2D([0], [0], color=SAFFIR_SIMPSON_COLORS[c], lw=linewidth, label=c)
        for c in SAFFIR_SIMPSON_ORDER
    ]


def map_figsize(
    extent: Sequence[float],
    *,
    max_width: float = 9.0,
    max_height: float = 7.0,
    n_panels: int = 1,
) -> tuple[float, float]:
    """Figure size (inches) matching the aspect ratio of a PlateCarree extent.

    Parameters
    ----------
    extent : sequence of float
        ``(lon_min, lon_max, lat_min, lat_max)``.
    max_width : float, default 9.0
        Upper bound on the total figure width.
    max_height : float, default 7.0
        Upper bound on the figure height.
    n_panels : int, default 1
        Number of side-by-side map panels sharing the extent.

    Returns
    -------
    tuple[float, float]
        ``(width, height)`` in inches, including a margin for labels.
    """
    lon_span = abs(float(extent[1]) - float(extent[0]))
    lat_span = abs(float(extent[3]) - float(extent[2]))
    aspect = lat_span / max(lon_span, 1e-6)
    panel_width = max_width / n_panels
    height = panel_width * aspect
    if height > max_height:
        height = max_height
        panel_width = height / aspect
    return (panel_width * n_panels + 0.6, height + 0.9)


def _slim_colorbar(
    fig: Figure,
    ax: Axes,
    mappable,
    label: str,
    *,
    rect: Sequence[float] = (0.0, -0.125, 0.46, 0.018),
    extend: str = "neither",
    **kwargs,
):
    """A thin, outline-free colour bar under the map, with its label set above it."""
    cax = ax.inset_axes(list(rect))
    cbar = fig.colorbar(
        mappable, cax=cax, orientation="horizontal", extend=extend, extendfrac=0.04, **kwargs
    )
    cbar.outline.set_visible(False)
    cbar.ax.tick_params(labelsize=7.5, length=0, pad=3, colors=PALETTE["muted"])
    cbar.ax.set_title(
        label, loc="left", fontsize=8, fontweight="medium", color=PALETTE["ink"], pad=4
    )
    return cbar


def _horizontal_colorbar(fig: Figure, ax: Axes, mappable, label: str, extend: str = "neither"):
    """Colour bar spanning the left part of the map width, placed below the axes."""
    return _slim_colorbar(fig, ax, mappable, label, rect=(0.0, -0.125, 0.5, 0.018), extend=extend)


def _draw_exposure(ax: Axes, portfolio: pd.DataFrame, ccrs, *, min_tiv: float = 0.0, zorder=2):
    """Exposure as faint dots, larger and more opaque where the value is: city lights.

    It is the value at risk, so it sits under every other layer and must never
    compete with the hazard or damage colours drawn on top of it.
    """
    from matplotlib.colors import to_rgba

    exposure = portfolio[portfolio["tiv"] > min_tiv] if min_tiv else portfolio
    if not len(exposure):
        return None
    log_tiv = np.log10(exposure["tiv"].clip(lower=1.0)).to_numpy()
    lo, hi = np.percentile(log_tiv, [5.0, 99.5])
    dense = len(exposure) > 20_000
    size_range = (0.35, 4.0) if dense else (1.2, 12.0)
    dark = figure_theme(ax.figure) == "dark"
    alpha_range = (0.07, 0.80) if dark else (0.06, 0.42)
    if hi <= lo:
        sizes = np.full(len(exposure), np.mean(size_range))
        alphas = np.full(len(exposure), np.mean(alpha_range))
    else:
        rank = np.clip((log_tiv - lo) / (hi - lo), 0.0, 1.0)
        sizes = size_range[0] + rank**3 * (size_range[1] - size_range[0])
        alphas = alpha_range[0] + rank**3 * (alpha_range[1] - alpha_range[0])
    colors = np.tile(to_rgba(PALETTE["exposure"]), (len(exposure), 1))
    colors[:, 3] = alphas
    return ax.scatter(
        exposure["longitude"],
        exposure["latitude"],
        s=sizes,
        c=colors,
        linewidth=0,
        transform=ccrs.PlateCarree(),
        zorder=zorder,
        rasterized=True,
    )


def _category_segments(track: pd.DataFrame):
    """Track as line segments with one Saffir-Simpson colour per segment."""
    lon = track["longitude"].to_numpy(dtype=float)
    lat = track["latitude"].to_numpy(dtype=float)
    points = np.column_stack([lon, lat])
    segments = np.stack([points[:-1], points[1:]], axis=1)
    categories = _category_from_kt(track["max_wind_speed_kt"].to_numpy(dtype=float)[1:])
    colors = [SAFFIR_SIMPSON_COLORS[c] for c in categories]
    return segments, colors


def _draw_track(ax: Axes, track: pd.DataFrame, ccrs, *, by_category: bool = True, zorder=6):
    """Storm track with a soft halo, coloured by Saffir-Simpson category along its length.

    Returns ``(halo_line, track_artist)``; the second is a ``LineCollection`` when
    ``by_category`` and the track carries ``max_wind_speed_kt``, else a ``Line2D``.
    """
    from matplotlib.collections import LineCollection

    dark = figure_theme(ax.figure) == "dark"
    # A thin dark casing on both grounds: it keeps the pale Saffir-Simpson colours
    # (C1-C3) visible on light land and separates the track from a warm damage or
    # wind layer underneath it, where the two would otherwise share hues.
    (halo,) = ax.plot(
        track["longitude"],
        track["latitude"],
        color=PALETTE["surface"] if dark else PALETTE["ink"],
        linewidth=3.8 if dark else 3.5,
        alpha=0.85 if dark else 0.55,
        solid_capstyle="round",
        transform=ccrs.PlateCarree(),
        zorder=zorder - 0.1,
    )
    if by_category and "max_wind_speed_kt" in track.columns and len(track) > 1:
        segments, colors = _category_segments(track)
        artist = LineCollection(
            segments,
            colors=colors,
            linewidths=2.0,
            capstyle="round",
            transform=ccrs.PlateCarree(),
            zorder=zorder,
        )
        ax.add_collection(artist)
    else:
        (artist,) = ax.plot(
            track["longitude"],
            track["latitude"],
            color=PALETTE["track"],
            linewidth=1.5,
            transform=ccrs.PlateCarree(),
            zorder=zorder,
        )
    return halo, artist


def _category_key(ax: Axes, *, anchor: tuple[float, float] = (1.0, -0.125)) -> None:
    """A one-line Saffir-Simpson key (seven colour chips) right-aligned under the map."""
    chip, gap = 0.030, 0.052
    x0 = anchor[0] - gap * (len(SAFFIR_SIMPSON_ORDER) - 1) - chip
    ax.text(
        x0,
        anchor[1] + 0.030,
        "Storm intensity (Saffir–Simpson)",
        transform=ax.transAxes,
        fontsize=8,
        fontweight="medium",
        color=PALETTE["ink"],
        ha="left",
        va="bottom",
        clip_on=False,
    )
    from matplotlib.patches import Rectangle

    for i, category in enumerate(SAFFIR_SIMPSON_ORDER):
        x = x0 + i * gap
        ax.add_patch(
            Rectangle(
                (x, anchor[1]),
                chip,
                0.018,
                transform=ax.transAxes,
                facecolor=SAFFIR_SIMPSON_COLORS[category],
                # The pale chips get a hairline on the light ground, as the pale
                # track runs get a casing.
                edgecolor=(
                    PALETTE["spine"]
                    if figure_theme(ax.figure) != "dark" and category in _PALE_ON_LIGHT
                    else "none"
                ),
                linewidth=0.6,
                clip_on=False,
                zorder=10,
            )
        )
        ax.text(
            x + chip / 2,
            anchor[1] - 0.012,
            category.replace("C", ""),
            transform=ax.transAxes,
            fontsize=7.5,
            color=PALETTE["muted"],
            ha="center",
            va="top",
            clip_on=False,
        )


def _format_usd(value: float) -> str:
    """Compact dollar amount to three significant figures: 5.31e9 -> '$5.31B', 2.5e8 -> '$250M'."""
    for scale, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= scale:
            scaled = value / scale
            digits = 2 if abs(scaled) < 10 else 1 if abs(scaled) < 100 else 0
            return f"${scaled:.{digits}f}{suffix}"
    return f"${value:,.0f}"


def _inset_table(
    ax: Axes,
    rows: Sequence[tuple[str, str]],
    *,
    loc: str = "lower left",
    avoid: np.ndarray | None = None,
    fontsize: float = 7.5,
    title: str | None = None,
    widest: Sequence[str] | None = None,
    artists: list | None = None,
    bottom_margin: float = 8.0,
) -> str:
    """A compact two-column table of ``(label, value)`` rows in a corner of the map.

    Small type on a translucent panel with a hairline border: the numbers are
    data to be read, not a headline. ``loc`` names the corner, or ``"best"``
    picks the corner that covers the fewest of the ``avoid`` points (an
    ``(N, 2)`` array of ``[lon, lat]``). Returns the corner used.

    For a table whose values change (an animation), ``widest`` gives the
    longest value each row will hold, so the panel is sized once, and the value
    ``Text`` artists are appended to ``artists`` in row order.
    ``bottom_margin`` (points) lifts a table in a lower corner, e.g. clear of
    a timeline drawn along the bottom edge.
    """
    from matplotlib.patches import FancyBboxPatch

    ax.figure.canvas.draw()
    bbox = ax.get_window_extent()
    scale = 72.0 / ax.figure.dpi
    w_pts, h_pts = bbox.width * scale, bbox.height * scale
    line = fontsize * 1.6
    n_lines = len(rows) + (1 if title else 0)
    pad = 6.0
    label_w = max(len(label) for label, _ in rows) * fontsize * 0.52
    values_for_width = list(widest) if widest is not None else [value for _, value in rows]
    value_w = max(len(value) for value in values_for_width) * fontsize * 0.58
    width = (label_w + value_w + 3 * pad + 8.0) / w_pts
    height = (n_lines * line + 1.4 * pad) / h_pts
    margin_x, margin_y = 8.0 / w_pts, 8.0 / h_pts
    lift = bottom_margin / h_pts
    # Ties go to the first corner listed: the bottom of a map is usually open sea.
    corners = {
        "lower left": (margin_x, lift),
        "lower right": (1.0 - margin_x - width, lift),
        "upper left": (margin_x, 1.0 - margin_y - height),
        "upper right": (1.0 - margin_x - width, 1.0 - margin_y - height),
    }
    if loc == "best":
        loc = "lower left"
        if avoid is not None and len(avoid):
            lon_min, lon_max, lat_min, lat_max = ax.get_extent()
            u = (avoid[:, 0] - lon_min) / max(lon_max - lon_min, 1e-9)
            v = (avoid[:, 1] - lat_min) / max(lat_max - lat_min, 1e-9)
            covered = {
                name: int(np.sum((u >= x0) & (u <= x0 + width) & (v >= y0) & (v <= y0 + height)))
                for name, (x0, y0) in corners.items()
            }
            loc = min(covered, key=covered.get)
    if loc not in corners:
        raise ValueError(f"loc must be 'best' or one of {sorted(corners)}, got {loc!r}")
    x0, y0 = corners[loc]
    ax.add_patch(
        FancyBboxPatch(
            (x0, y0), width, height, boxstyle="round,pad=0,rounding_size=0.006",
            transform=ax.transAxes, facecolor=PALETTE["surface"], edgecolor=PALETTE["spine"],
            linewidth=0.5, alpha=0.88, zorder=20,
        )
    )  # fmt: skip
    y = y0 + height - (0.7 * pad + 0.5 * line) / h_pts
    left = x0 + pad / w_pts
    right = x0 + width - pad / w_pts
    if title:
        ax.text(left, y, title, transform=ax.transAxes, fontsize=fontsize, fontweight="semibold",
                color=PALETTE["ink"], ha="left", va="center", zorder=21)  # fmt: skip
        y -= line / h_pts
    for label, value in rows:
        ax.text(left, y, label, transform=ax.transAxes, fontsize=fontsize,
                color=PALETTE["muted"], ha="left", va="center", zorder=21)  # fmt: skip
        text = ax.text(right, y, value, transform=ax.transAxes, fontsize=fontsize,
                       color=PALETTE["ink"], ha="right", va="center", zorder=21)  # fmt: skip
        if artists is not None:
            artists.append(text)
        y -= line / h_pts
    return loc


def _nice_length(km: float) -> float:
    """Round a length down to 1, 2 or 5 times a power of ten."""
    exponent = np.floor(np.log10(km))
    for step in (5.0, 2.0, 1.0):
        if step * 10**exponent <= km:
            return float(step * 10**exponent)
    return float(10**exponent)


def _scale_bar(
    ax: Axes,
    *,
    loc: tuple[float, float] = (0.955, 0.035),
    fraction: float = 0.2,
    ha: str = "right",
) -> float:
    """A two-segment kilometre scale bar on a PlateCarree map, at ``loc`` (axes fraction).

    The length is about ``fraction`` of the map width at the bar's latitude,
    rounded to 1, 2 or 5 times a power of ten. Returns the length in km.
    """
    import cartopy.crs as ccrs

    lon_min, lon_max, lat_min, lat_max = ax.get_extent(crs=ccrs.PlateCarree())
    lat = lat_min + loc[1] * (lat_max - lat_min)
    km_per_deg = 111.32 * np.cos(np.radians(lat))
    length_km = _nice_length(fraction * (lon_max - lon_min) * km_per_deg)
    span = length_km / km_per_deg / (lon_max - lon_min)  # axes fraction
    x1 = loc[0] if ha == "right" else loc[0] + span
    x0 = x1 - span
    y = loc[1]
    thick = 3.2
    for i, colour in enumerate((PALETTE["ink"], PALETTE["surface"])):
        ax.plot([x0 + i * span / 2, x0 + (i + 1) * span / 2], [y, y], transform=ax.transAxes,
                color=colour, linewidth=thick, solid_capstyle="butt", zorder=22)  # fmt: skip
    ax.plot([x0, x1, x1, x0, x0], [y - 0.0035, y - 0.0035, y + 0.0035, y + 0.0035, y - 0.0035],
            transform=ax.transAxes, color=PALETTE["ink"], linewidth=0.5, zorder=23)  # fmt: skip
    halo = _text_halo(width=2.4, alpha=0.9)
    for x, text in ((x0, "0"), (x0 + span / 2, f"{length_km / 2:g}"), (x1, f"{length_km:g}")):
        ax.annotate(text, (x, y), xycoords="axes fraction", xytext=(0, 4.5),
                    textcoords="offset points", ha="center", va="bottom", fontsize=7.0,
                    color=PALETTE["ink"], zorder=23, path_effects=halo)  # fmt: skip
    ax.annotate("km", (x1, y), xycoords="axes fraction", xytext=(4, 0), textcoords="offset points",
                ha="left", va="center", fontsize=7.0, color=PALETTE["ink"], zorder=23,
                path_effects=halo)  # fmt: skip
    return length_km


def _free_corner_scale_bar(
    ax: Axes, table_corner: str | None, *, fraction: float = 0.2, y: float = 0.035
) -> float:
    """Scale bar in the lower right, or the lower left when an inset table sits there."""
    if table_corner == "lower right":
        return _scale_bar(ax, loc=(0.035, y), ha="left", fraction=fraction)
    return _scale_bar(ax, loc=(0.955, y), fraction=fraction)


def base_map(
    extent: Sequence[float],
    *,
    ax: Axes | None = None,
    figsize: tuple[float, float] | None = None,
    states: bool = True,
    gridlines: bool = True,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Create (or decorate) a PlateCarree map with house-style land/ocean/coast.

    Parameters
    ----------
    extent : sequence of float
        ``(lon_min, lon_max, lat_min, lat_max)``.
    ax : matplotlib.axes.Axes, optional
        Existing cartopy ``GeoAxes`` to draw on. A new figure/axes is created
        when omitted.
    figsize : tuple[float, float], optional
        Figure size when ``ax`` is not given. Derived from the extent's aspect
        ratio (see ``map_figsize``) when omitted.
    states : bool, default True
        Whether to draw US state borders.
    gridlines : bool, default True
        Whether to draw faint gridlines with labels on the left/bottom only.
    theme : {"dark", "light"}, optional
        Map theme. Defaults to the theme of the figure ``ax`` belongs to, or to
        :data:`~natcat.plotting.style.MAP_THEME` (dark) for a new figure.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
        The figure and the (possibly newly created) map axes. No title is set.

    Examples
    --------
    >>> fig, ax = base_map((-90, -70, 15, 35))  # doctest: +SKIP
    """
    ccrs, cfeature = _require_cartopy()
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    with style_context(theme):
        if ax is None:
            import matplotlib.pyplot as plt

            fig = plt.figure(figsize=figsize or map_figsize(extent))
            ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
        else:
            fig = ax.figure

        ax.set_extent(extent, crs=ccrs.PlateCarree())
        ax.add_feature(cfeature.OCEAN.with_scale("50m"), facecolor=PALETTE["ocean"], zorder=0)
        ax.add_feature(cfeature.LAND.with_scale("50m"), facecolor=PALETTE["land"], zorder=0)
        ax.set_facecolor(PALETTE["ocean"])
        if states:
            ax.add_feature(
                cfeature.STATES.with_scale("50m"),
                edgecolor=PALETTE["coast"],
                linewidth=0.35,
                alpha=0.7,
                zorder=1,
            )
        ax.add_feature(
            cfeature.BORDERS.with_scale("50m"),
            edgecolor=PALETTE["coast"],
            linewidth=0.5,
            zorder=1,
        )
        ax.add_feature(
            cfeature.COASTLINE.with_scale("50m"),
            edgecolor=PALETTE["coast"],
            linewidth=0.7,
            zorder=1,
        )
        if gridlines:
            gl = ax.gridlines(
                draw_labels=True,
                linewidth=0.45,
                color=PALETTE["faint"],
                alpha=0.35,
                linestyle="-",
            )
            gl.top_labels = False
            gl.right_labels = False
            gl.xlabel_style = {"size": 7.5, "color": PALETTE["muted"]}
            gl.ylabel_style = {"size": 7.5, "color": PALETTE["muted"]}
            gl.xpadding = 4
            gl.ypadding = 4
        for spine in ax.spines.values():
            spine.set_edgecolor(PALETTE["spine"])
            spine.set_linewidth(0.7)
    return fig, ax


#: Opacity of a track segment by Saffir-Simpson category when many tracks are drawn
#: together: weak segments settle into a haze, the intense ones carry the structure.
_CATEGORY_TRACK_ALPHA: dict[str, float] = {
    "TD": 0.26,
    "TS": 0.32,
    "C1": 0.44,
    "C2": 0.54,
    "C3": 0.68,
    "C4": 0.80,
    "C5": 0.92,
}

#: Categories whose colour is too pale to read on the light basemap without a casing.
_PALE_ON_LIGHT: frozenset[str] = frozenset({"C1", "C2"})

#: Rank of each category, weakest first; used to draw intense segments last.
_CATEGORY_RANK: dict[str, int] = {c: i for i, c in enumerate(SAFFIR_SIMPSON_ORDER)}

#: Spoken name of each category, for cards and labels.
_CATEGORY_LONG_NAMES: dict[str, str] = {
    "TD": "Tropical depression",
    "TS": "Tropical storm",
    "C1": "Category 1",
    "C2": "Category 2",
    "C3": "Category 3",
    "C4": "Category 4",
    "C5": "Category 5",
}


def _short_date(stamp, *, year: bool = False) -> str:
    """Format a timestamp as '9 Oct' (or '9 Oct 2018'), without a leading zero."""
    text = f"{stamp.day} {stamp:%b}"
    return f"{text} {stamp:%Y}" if year else text


def _map_note(ax: Axes, text: str, *, anchor: tuple[float, float] = (0.0, -0.125)) -> None:
    """A small muted reading note under the map, left-aligned with it."""
    ax.text(
        anchor[0],
        anchor[1] + 0.030,
        text,
        transform=ax.transAxes,
        fontsize=8,
        color=PALETTE["muted"],
        ha="left",
        va="bottom",
        clip_on=False,
    )


def _hide_gridline_labels(ax: Axes, *, left: bool = False, bottom: bool = False) -> None:
    """Drop the left and/or bottom gridline labels of a panel that shares them."""
    from cartopy.mpl.gridliner import Gridliner

    for gridliner in (a for a in ax.artists if isinstance(a, Gridliner)):
        if left:
            gridliner.left_labels = False
        if bottom:
            gridliner.bottom_labels = False


def _text_halo(width: float = 2.6, alpha: float = 0.75) -> list:
    """Path effect that sets small text off the base map without drawing a box."""
    from matplotlib import patheffects

    return [patheffects.withStroke(linewidth=width, foreground=PALETTE["surface"], alpha=alpha)]


def _category_runs(track: pd.DataFrame):
    """Split a track into maximal runs of one Saffir-Simpson category.

    Yields ``(category, polyline)`` with ``polyline`` an ``(n, 2)`` array of
    ``[lon, lat]``. Runs rather than one segment per fix pair: a translucent
    line drawn as many short segments beads at every joint where the round caps
    overlap, which is exactly where a dense catalog plot falls apart.
    """
    points = np.column_stack(
        [
            np.asarray(track["longitude"], dtype=float),
            np.asarray(track["latitude"], dtype=float),
        ]
    )
    categories = _category_from_kt(np.asarray(track["max_wind_speed_kt"], dtype=float)[1:])
    starts = np.flatnonzero(np.r_[True, categories[1:] != categories[:-1]])
    stops = np.r_[starts[1:], len(categories)]
    for start, stop in zip(starts, stops, strict=True):
        yield categories[start], points[start : stop + 1]


def _track_bundle(
    ax: Axes,
    tracks,
    ccrs,
    *,
    by_category: bool = True,
    color: str | None = None,
    linewidth: float = 0.75,
    alpha: float | None = None,
    zorder: float = 3,
):
    """Draw many storm tracks as one translucent ``LineCollection``.

    Every line has the same weight, so density reads as density rather than as
    a mix of weights; colour and opacity follow the Saffir-Simpson category
    along each path, and the intense runs are drawn last so they sit on top of
    the weak haze instead of under it.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Cartopy ``GeoAxes`` to draw on.
    tracks : iterable of pandas.DataFrame
        Tracks with ``longitude``/``latitude`` (and ``max_wind_speed_kt`` when
        ``by_category``).
    ccrs : module
        ``cartopy.crs``.
    by_category : bool, default True
        Colour each run by its category; otherwise use one ``color``.
    color : str, optional
        Single colour when ``by_category`` is False; defaults to the accent.
    linewidth : float, default 0.75
        Line weight, the same for every track.
    alpha : float, optional
        Fixed opacity. By default the per-category opacity above (lifted a
        little on the light theme, where the pale category colours need it).
    zorder : float, default 3
        Draw order.

    Returns
    -------
    matplotlib.collections.LineCollection or None
        ``None`` when no track had at least two fixes.
    """
    from matplotlib.collections import LineCollection
    from matplotlib.colors import to_rgba

    # The pale category colours (C1-C3) need more opacity on a light ground.
    lift = 1.0 if figure_theme(ax.figure) == "dark" else 1.6
    polylines: list[np.ndarray] = []
    colors: list[tuple[float, float, float, float]] = []
    ranks: list[int] = []
    for track in tracks:
        if len(track) < 2:
            continue
        if by_category and "max_wind_speed_kt" in track:
            for category, polyline in _category_runs(track):
                opacity = alpha if alpha is not None else _CATEGORY_TRACK_ALPHA[category]
                if alpha is None and lift > 1.0 and category in _PALE_ON_LIGHT:
                    opacity = 1.0  # opaque inside its casing, so it reads as yellow
                polylines.append(polyline)
                colors.append(to_rgba(SAFFIR_SIMPSON_COLORS[category], min(1.0, opacity * lift)))
                ranks.append(_CATEGORY_RANK[category])
        else:
            polylines.append(
                np.column_stack(
                    [
                        np.asarray(track["longitude"], dtype=float),
                        np.asarray(track["latitude"], dtype=float),
                    ]
                )
            )
            opacity = alpha if alpha is not None else 0.45
            colors.append(to_rgba(color or PALETTE["accent"], min(1.0, opacity * lift)))
            ranks.append(0)
    if not polylines:
        return None
    order = np.argsort(np.asarray(ranks), kind="stable")
    if lift > 1.0 and by_category:
        # On the light ground the pale categories (C1, C2: light yellows) get the
        # thin dark casing single tracks have, so they read against light land
        # and ocean; the stronger hues need none.
        pale = [
            i for i in order if SAFFIR_SIMPSON_ORDER[ranks[i]] in _PALE_ON_LIGHT and alpha is None
        ]
        if pale:
            ax.add_collection(
                LineCollection(
                    [polylines[i] for i in pale],
                    colors=[to_rgba(PALETTE["ink"], 0.22)] * len(pale),
                    linewidths=linewidth + 0.8,
                    capstyle="round",
                    joinstyle="round",
                    transform=ccrs.PlateCarree(),
                    zorder=zorder - 0.05,
                    rasterized=True,
                )
            )
    collection = LineCollection(
        [polylines[i] for i in order],
        colors=[colors[i] for i in order],
        linewidths=linewidth,
        capstyle="round",
        joinstyle="round",
        transform=ccrs.PlateCarree(),
        zorder=zorder,
        rasterized=True,
    )
    ax.add_collection(collection)
    return collection


def _synoptic_fixes(time: pd.Series, hours: int = 6) -> np.ndarray:
    """Mask of the fixes falling exactly on an ``hours``-hourly synoptic time.

    Processed tracks are interpolated to a fine time step, so a test on the
    hour alone would select every interpolated point inside the synoptic hour
    and turn the fix markers into beads.
    """
    return ((time.dt.hour % hours == 0) & (time.dt.minute == 0) & (time.dt.second == 0)).to_numpy()


def _landfall_fix(track: pd.DataFrame) -> int | None:
    """Positional index of the first over-water to over-land crossing of the centre."""
    try:
        from natcat.stochastic.genesis import is_land

        land = is_land(
            np.asarray(track["latitude"], dtype=float),
            np.asarray(track["longitude"], dtype=float),
        )
    except Exception:  # noqa: BLE001 - the land mask is an optional nicety
        return None
    crossing = np.flatnonzero(land[1:] & ~land[:-1])
    return int(crossing[0] + 1) if crossing.size else None


def _add_rmw_circles(
    ax: Axes,
    track: pd.DataFrame,
    ccrs,
    every: int = 4,
    *,
    every_hours: float = 6.0,
    by_category: bool = True,
) -> None:
    """Rings of the radius of maximum wind at regular times along the track.

    One ring every ``every_hours`` hours, in the category colour of the fix, so
    the eye reads the size of the eyewall and the intensity at once. Tracks
    without a ``time`` column fall back to every ``every``-th row.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Cartopy ``GeoAxes`` to draw on.
    track : pandas.DataFrame
        Track with ``longitude``, ``latitude`` and ``radius_max_wind_nm``.
    ccrs : module
        ``cartopy.crs``.
    every : int, default 4
        Row stride used only when the track has no ``time`` column.
    every_hours : float, default 6.0
        Minimum spacing between rings, in hours.
    by_category : bool, default True
        Colour each ring by the Saffir-Simpson category at that fix.
    """
    from cartopy import geodesic

    if "time" in track.columns:
        times = pd.to_datetime(track["time"])
        step = pd.Timedelta(hours=float(every_hours))
        keep: list[int] = []
        next_time = times.iloc[0]
        for position, stamp in enumerate(times):
            if stamp >= next_time:
                keep.append(position)
                next_time = stamp + step
        rows = track.iloc[keep]
    else:
        rows = track.iloc[::every]

    geod = geodesic.Geodesic()
    for _, row in rows.iterrows():
        rmw_nm = row.get("radius_max_wind_nm", np.nan)
        if pd.isna(rmw_nm) or rmw_nm <= 0:
            continue
        color = PALETTE["muted"]
        if by_category and not pd.isna(row.get("max_wind_speed_kt", np.nan)):
            color = SAFFIR_SIMPSON_COLORS[_category_from_kt([row["max_wind_speed_kt"]])[0]]
        circle = geod.circle(
            lon=row["longitude"],
            lat=row["latitude"],
            radius=float(rmw_nm) * 1852.0,
            n_samples=90,
        )
        ax.plot(
            circle[:, 0],
            circle[:, 1],
            color=color,
            linewidth=0.7,
            alpha=0.45,
            transform=ccrs.PlateCarree(),
            zorder=4.5,
        )


def plot_track(
    track: pd.DataFrame,
    *,
    ax: Axes | None = None,
    extent: Sequence[float] | None = None,
    color_by: Literal["category", "none"] = "category",
    annotate_every: Literal["24h"] | None = "24h",
    show_rmw: bool = False,
    title: str | None = None,
    subtitle: str | None = None,
    summary: bool = True,
    theme: str | None = None,
    note: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot a single storm track: intensity along the path, key fixes, summary numbers.

    The path is drawn with a thin casing and coloured by Saffir-Simpson category
    along its length, the synoptic (6-hourly) fixes are marked, 00 UTC fixes are
    dated, and the peak-intensity and landfall fixes are ringed and named. The
    summary numbers sit in a small inset table rather than in a legend.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track with ``time``, ``latitude``, ``longitude`` and
        ``max_wind_speed_kt`` columns (see the natcat track data model).
    ax : matplotlib.axes.Axes, optional
        Existing cartopy ``GeoAxes``. A new base map is created when omitted.
    extent : sequence of float, optional
        Map extent; defaults to the track bounding box padded by 3 degrees.
    color_by : {"category", "none"}, default "category"
        Colour track segments by Saffir-Simpson category (with a colour key
        under the map) or draw a single ink-coloured line.
    annotate_every : {"24h"} or None, default "24h"
        Label 00 UTC fixes with their date, or disable with None.
    show_rmw : bool, default False
        Overlay geodesic radius-of-maximum-wind rings every six hours.
    title, subtitle : str, optional
        Header above the map (see :func:`~natcat.plotting.style.add_header`).
    summary : bool, default True
        Draw a small inset table with the storm's peak intensity, peak category
        and landfall (or its track window when it never made landfall), in the
        map corner that covers the least of the track. A kilometre scale bar is
        always drawn.
    theme : {"dark", "light"}, optional
        Map theme; dark by default for a new figure.
    note : str, optional
        Reading aid set under the map. ``None`` writes the default note about
        the fix markers and date labels; pass ``""`` for no note, for example
        when the caller adds its own markers to the map.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Raises
    ------
    ValueError
        If ``color_by`` or ``annotate_every`` is not one of the supported options.

    Examples
    --------
    >>> fig, ax = plot_track(michael_track)  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    if color_by not in ("category", "none"):
        raise ValueError(f"color_by must be 'category' or 'none', got {color_by!r}")
    if annotate_every not in ("24h", None):
        raise ValueError(f"annotate_every must be '24h' or None, got {annotate_every!r}")
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    with style_context(theme):
        if extent is None:
            pad = 3.0
            extent = (
                track["longitude"].min() - pad,
                track["longitude"].max() + pad,
                track["latitude"].min() - pad,
                track["latitude"].max() + pad,
            )
        if ax is None:
            fig, ax = base_map(
                extent,
                states=True,
                theme=theme,
                figsize=map_figsize(extent, max_width=7.8, max_height=7.2),
            )
            fig.subplots_adjust(left=0.07, right=0.97, top=0.88, bottom=0.14)
        else:
            fig = ax.figure
            ax.set_extent(extent, crs=ccrs.PlateCarree())

        lon = track["longitude"].to_numpy(dtype=float)
        lat = track["latitude"].to_numpy(dtype=float)
        time = pd.to_datetime(track["time"])
        has_wind = "max_wind_speed_kt" in track.columns
        by_category = color_by == "category" and has_wind
        lon_min, lon_max, lat_min, lat_max = extent
        # Keep the two kinds of label on opposite flanks of the path: dates on the
        # side the storm is not heading for, the named fixes on the other one.
        date_side = -1.0 if lon[-1] >= lon[0] else 1.0

        _draw_track(ax, track, ccrs, by_category=by_category, zorder=6)

        if show_rmw:
            _add_rmw_circles(ax, track, ccrs, by_category=by_category)

        synoptic = _synoptic_fixes(time)
        if by_category:
            categories = _category_from_kt(track["max_wind_speed_kt"].to_numpy(dtype=float))
            fix_colors = [SAFFIR_SIMPSON_COLORS[c] for c in categories[synoptic]]
        else:
            fix_colors = PALETTE["track"]
        ax.scatter(
            lon[synoptic],
            lat[synoptic],
            s=15,
            c=fix_colors,
            edgecolor=PALETTE["surface"],
            linewidth=0.7,
            zorder=6.5,
            transform=ccrs.PlateCarree(),
        )

        if annotate_every == "24h":
            midnight = _synoptic_fixes(time, hours=24)
            for lo_, la_, stamp in zip(lon[midnight], lat[midnight], time[midnight], strict=True):
                # Skip (rather than merely clip) fixes outside the visible extent: an
                # unclipped Text artist far outside the axes would otherwise force
                # savefig(bbox_inches="tight") to balloon the canvas out to include it.
                if not (lon_min <= lo_ <= lon_max and lat_min <= la_ <= lat_max):
                    continue
                ax.annotate(
                    _short_date(stamp),
                    xy=(lo_, la_),
                    xytext=(10.0 * date_side, 0.0),
                    textcoords="offset points",
                    fontsize=7.5,
                    color=PALETTE["muted"],
                    ha="right" if date_side < 0 else "left",
                    va="center",
                    transform=ccrs.PlateCarree(),
                    clip_on=True,
                    annotation_clip=True,
                    zorder=7,
                    path_effects=_text_halo(),
                )

        landfall = _landfall_fix(track) if has_wind else None
        corner = None
        if has_wind and len(track):
            wind = track["max_wind_speed_kt"].to_numpy(dtype=float)
            peak = int(np.argmax(wind))
            marks: list[tuple[int, str]] = []
            if landfall is not None and np.isclose(wind[landfall], wind[peak]):
                marks.append((landfall, f"Landfall at peak · {wind[peak]:.0f} kt"))
            else:
                marks.append((peak, f"Peak · {wind[peak]:.0f} kt"))
                if landfall is not None:
                    marks.append((landfall, f"Landfall · {wind[landfall]:.0f} kt"))
            for index, label in marks:
                if not (lon_min <= lon[index] <= lon_max and lat_min <= lat[index] <= lat_max):
                    continue
                ax.scatter(
                    lon[index],
                    lat[index],
                    s=110,
                    facecolor="none",
                    edgecolor=PALETTE["ink"],
                    linewidth=1.1,
                    alpha=0.85,
                    zorder=7,
                    transform=ccrs.PlateCarree(),
                )
                ax.annotate(
                    label,
                    xy=(lon[index], lat[index]),
                    xytext=(-11.0 * date_side, 0.0),
                    textcoords="offset points",
                    fontsize=8,
                    fontweight="medium",
                    color=PALETTE["ink"],
                    ha="left" if date_side < 0 else "right",
                    va="center",
                    transform=ccrs.PlateCarree(),
                    clip_on=True,
                    annotation_clip=True,
                    zorder=7.5,
                    path_effects=_text_halo(width=3.0, alpha=0.85),
                )

        if summary and has_wind and len(track):
            wind = track["max_wind_speed_kt"].to_numpy(dtype=float)
            peak = int(np.argmax(wind))
            peak_category = _category_from_kt([wind[peak]])[0]
            rows = [
                ("Peak 1-min sustained wind", f"{wind[peak]:.0f} kt"),
                ("Peak category", _CATEGORY_LONG_NAMES[peak_category]),
            ]
            if landfall is not None:
                rows.append(
                    (
                        "Landfall",
                        f"{_short_date(time.iloc[landfall], year=True)} · {wind[landfall]:.0f} kt",
                    )
                )
            else:
                rows.append(
                    (
                        "Best track",
                        f"{_short_date(time.iloc[0])} – {_short_date(time.iloc[-1], year=True)}",
                    )
                )
            corner = _inset_table(ax, rows, loc="best", avoid=np.column_stack([lon, lat]))
        # The scale bar takes a bottom corner the table and the path leave free.
        _free_corner_scale_bar(ax, corner, fraction=0.28)

        # The legend band sits just clear of the longitude labels.
        band = -0.10
        if by_category:
            _category_key(ax, anchor=(1.0, band))
        if note is None:
            note = "Dots mark 6-hourly fixes"
            if annotate_every == "24h":
                note += " · dates are 00 UTC"
        if note:
            _map_note(ax, note, anchor=(0.0, band))

        if title:
            add_header(ax, title, subtitle)
    return fig, ax


def damage_ratio_ceiling(values) -> float:
    """Upper end of a damage-ratio colour scale that fits the data.

    The 99th percentile of the damaged locations (damage ratio above
    :data:`DAMAGE_RATIO_FLOOR`) rounded up to the next 0.1, at least 0.1 and at
    most 1.0. A fixed 0-1 scale leaves a storm whose damage ratios mostly stay
    below 0.3 in the palest third of the palette and hides its spatial pattern;
    the percentile keeps a handful of extreme tiles from doing the same. Values
    above the ceiling saturate, so draw the colour bar with ``extend="max"``.

    Examples
    --------
    >>> damage_ratio_ceiling([0.02, 0.31])
    0.4
    >>> damage_ratio_ceiling([])
    1.0
    """
    array = np.asarray(values, dtype=np.float64)
    array = array[np.isfinite(array) & (array > DAMAGE_RATIO_FLOOR)]
    if array.size == 0:
        return 1.0
    top = float(np.percentile(array, 99.0))
    return float(min(1.0, max(0.1, np.ceil(top * 10.0 - 1e-9) / 10.0)))


def plot_footprint(
    results: pd.DataFrame,
    *,
    ax: Axes | None = None,
    extent: Sequence[float],
    value: Literal["damage_ratio", "loss", "intensity"] = "damage_ratio",
    portfolio: pd.DataFrame | None = None,
    track: pd.DataFrame | None = None,
    min_tiv: float = 0.0,
    min_value: float | None = None,
    max_value: float | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    cbar_label: str | None = None,
    summary: bool = True,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot a spatial hazard/loss footprint over exposure.

    Damaged locations are drawn as markers sized to the exposure grid (see
    :func:`tiling_marker_size`), weakest first, on a colour scale that starts
    pale so that trace damage in the tropical-storm-force fringe reads as
    faint rather than as a solid field.

    Parameters
    ----------
    results : pandas.DataFrame
        Loss-result DataFrame (portfolio columns plus ``intensity``,
        ``damage_ratio``, ``loss``; see the natcat data model).
    ax : matplotlib.axes.Axes, optional
        Existing cartopy ``GeoAxes``. A new base map is created when omitted.
    extent : sequence of float
        Map extent ``(lon_min, lon_max, lat_min, lat_max)``.
    value : {"damage_ratio", "loss", "intensity"}, default "damage_ratio"
        Which column to colour damaged locations by.
    portfolio : pandas.DataFrame, optional
        Full exposure to draw as a light grey background layer, sized and
        given alpha by log(TIV).
    track : pandas.DataFrame, optional
        Storm track to overlay thin and dark.
    min_tiv : float, default 0.0
        Drop portfolio locations at or below this TIV before plotting.
    min_value : float, optional
        Locations whose ``value`` is at or below this are not drawn. Defaults
        to :data:`DAMAGE_RATIO_FLOOR` (0.1 %) for ``"damage_ratio"`` and to
        zero otherwise.
    max_value : float, optional
        Upper end of the ``"damage_ratio"`` colour scale. By default the scale
        ends at the largest damage ratio present, rounded up to the next 0.1
        (see :func:`damage_ratio_ceiling`), so the spatial pattern uses the
        whole colour range; pass ``1.0`` for a scale that is comparable across
        storms. Ignored for the other values.
    title, subtitle : str, optional
        Header above the map (see :func:`~natcat.plotting.style.add_header`).
    cbar_label : str, optional
        Colorbar label; defaults to a sensible label for ``value``.
    summary : bool, default True
        Draw a small inset table with the summary numbers of ``results``:
        total modelled loss, locations damaged, and the peak wind at any
        location (each only when its column is present), in the map corner
        that covers the least data. A kilometre scale bar is always drawn.
    theme : {"dark", "light"}, optional
        Map theme; dark by default for a new figure.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Raises
    ------
    ValueError
        If ``value`` is not one of the supported options.

    Examples
    --------
    >>> fig, ax = plot_footprint(results, extent=(-90, -78, 24, 34))  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    with style_context(theme):
        if ax is None:
            fig, ax = base_map(extent, states=True, theme=theme, figsize=(7.6, 7.4))
            fig.subplots_adjust(left=0.08, right=0.97, top=0.89, bottom=0.12)
        else:
            fig = ax.figure
            ax.set_extent(extent, crs=ccrs.PlateCarree())

        if portfolio is not None:
            _draw_exposure(ax, portfolio, ccrs, min_tiv=min_tiv, zorder=3)

        if value == "damage_ratio":
            floor = DAMAGE_RATIO_FLOOR if min_value is None else min_value
            ceiling = (
                damage_ratio_ceiling(results["damage_ratio"]) if max_value is None else max_value
            )
            cmap, norm = damage_colormap(), Normalize(vmin=0.0, vmax=float(ceiling))
            default_label = (
                f"Damage ratio (loss / total insured value), tiles \u2264 {floor:g} not drawn"
            )
        elif value == "loss":
            floor = 0.0 if min_value is None else min_value
            positive = results.loc[results["loss"] > max(floor, 0.0), "loss"]
            cmap = "magma" if theme == "dark" else "magma_r"
            norm = LogNorm(vmin=positive.min(), vmax=positive.max()) if len(positive) else None
            default_label = "Loss (USD)"
        elif value == "intensity":
            floor = 0.0 if min_value is None else min_value
            cmap, norm = category_colormap()
            default_label = "Peak 1-min sustained wind (kt)"
        else:
            raise ValueError(f"value must be 'damage_ratio', 'loss' or 'intensity', got {value!r}")

        # Draw weak locations first so the damage core is never hidden under
        # its own fringe, and size markers so gridded exposure tiles the map.
        damaged = results[results[value] > floor].sort_values(value, kind="stable")
        marker_size = tiling_marker_size(ax, damaged["longitude"], damaged["latitude"])
        mappable = ax.scatter(
            damaged["longitude"],
            damaged["latitude"],
            c=damaged[value],
            cmap=cmap,
            norm=norm,
            s=marker_size,
            marker="s",
            alpha=0.95,
            linewidth=0,
            transform=ccrs.PlateCarree(),
            zorder=5,
            rasterized=True,
        )
        # The coastline again, over the tiles: the exposure grid (LitPop, 2.5')
        # and the 50 m coastline do not coincide, so without it the coast edge of
        # the footprint reads as stray tiles in the sea and gaps (cells with no
        # exposure tile) on land.
        import cartopy.feature as cfeature

        ax.add_feature(
            cfeature.COASTLINE.with_scale("50m"), edgecolor=PALETTE["coast"], linewidth=0.7,
            zorder=5.5,
        )  # fmt: skip

        by_category = track is not None and "max_wind_speed_kt" in track.columns
        if track is not None:
            _draw_track(ax, track, ccrs, by_category=by_category, zorder=6)

        saturates = value == "damage_ratio" and norm is not None and norm.vmax < 1.0
        cbar = _slim_colorbar(
            fig, ax, mappable, cbar_label or default_label, rect=(0.0, -0.105, 0.46, 0.016),
            extend="max" if saturates else "neither",
        )  # fmt: skip
        cbar.ax.tick_params(length=2.5, width=0.5, direction="out", colors=PALETTE["spine"],
                            labelcolor=PALETTE["muted"], labelsize=7.5)  # fmt: skip
        cbar.ax.set_title(cbar.ax.get_title(loc="left"), loc="left", fontsize=8,
                          fontweight="normal", color=PALETTE["ink"], pad=4)  # fmt: skip
        if by_category:
            _category_key(ax, anchor=(1.0, -0.105))

        corner = None
        if summary:
            rows: list[tuple[str, str]] = []
            if "loss" in results.columns:
                rows.append(("Modelled loss", _format_usd(float(results["loss"].sum()))))
            if value in results.columns:
                rows.append(("Locations damaged", f"{len(damaged):,} of {len(results):,}"))
            if "intensity" in results.columns and len(results):
                rows.append(("Peak wind over exposure", f"{results['intensity'].max():.0f} kt"))
            if rows:
                avoid = [damaged[["longitude", "latitude"]].to_numpy(dtype=float)]
                if track is not None:
                    avoid.append(track[["longitude", "latitude"]].to_numpy(dtype=float))
                corner = _inset_table(ax, rows, loc="best", avoid=np.vstack(avoid))
        # The scale bar takes the bottom corner the table left free.
        if corner == "lower right":
            _scale_bar(ax, loc=(0.035, 0.035), ha="left")
        else:
            _scale_bar(ax)

        if title:
            add_header(ax, title, subtitle)
    return fig, ax


def _under_map_legend(ax: Axes, handles: Sequence, *, anchor: tuple[float, float] = (0.0, -0.06)):
    """A frameless one-line key under the map, left-aligned with it."""
    legend = ax.legend(
        handles=list(handles),
        loc="upper left",
        bbox_to_anchor=anchor,
        ncol=len(handles),
        frameon=False,
        fontsize=8,
        handletextpad=0.6,
        columnspacing=1.8,
        borderpad=0.0,
        borderaxespad=0.0,
    )
    for text in legend.get_texts():
        text.set_color(PALETTE["ink"])
    return legend


def plot_genesis(
    historical: pd.DataFrame,
    synthetic: pd.DataFrame,
    *,
    ax: Axes | None = None,
    extent: Sequence[float] = (-100, -10, 0, 50),
    kde=None,
    title: str | None = None,
    subtitle: str | None = None,
    summary: bool = True,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Compare historical vs. synthetic storm genesis locations.

    The observed record is drawn in the ink colour, the fitted model in the
    accent colour: its density as a soft filled field and the points sampled
    from it on top, so the reader sees at once where the model puts storms that
    the record does not.

    Parameters
    ----------
    historical : pandas.DataFrame
        Historical genesis points with ``latitude``/``longitude`` columns.
    synthetic : pandas.DataFrame
        Sampled synthetic genesis points, same columns.
    ax : matplotlib.axes.Axes, optional
        Existing cartopy ``GeoAxes``. A new base map is created when omitted.
    extent : sequence of float, default (-100, -10, 0, 50)
        Map extent.
    kde : callable, optional
        Fitted density (e.g. ``scipy.stats.gaussian_kde``) evaluated on a
        ``(2, N)`` array of stacked ``[latitude, longitude]`` grid points, to
        draw as a filled density overlay. Omitted when None.
    title, subtitle : str, optional
        Header above the map (see :func:`~natcat.plotting.style.add_header`).
    summary : bool, default True
        Draw a small inset table with the number of observed and sampled
        genesis points, in the map corner that covers the fewest of them. A
        kilometre scale bar is always drawn.
    theme : {"dark", "light"}, optional
        Map theme; dark by default for a new figure.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_genesis(historical, synthetic)  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    with style_context(theme):
        from matplotlib.colors import LinearSegmentedColormap, to_rgb

        if ax is None:
            fig, ax = base_map(
                extent,
                states=False,
                theme=theme,
                figsize=map_figsize(extent, max_width=9.6, max_height=6.4),
            )
            fig.subplots_adjust(left=0.06, right=0.97, top=0.86, bottom=0.16)
        else:
            fig = ax.figure
            ax.set_extent(extent, crs=ccrs.PlateCarree())

        accent = to_rgb(PALETTE["accent"])
        if kde is not None:
            lon_grid = np.linspace(extent[0], extent[1], 200)
            lat_grid = np.linspace(extent[2], extent[3], 200)
            lon_mesh, lat_mesh = np.meshgrid(lon_grid, lat_grid)
            positions = np.vstack([lat_mesh.ravel(), lon_mesh.ravel()])
            density = np.reshape(kde(positions), lon_mesh.shape)
            density_cmap = LinearSegmentedColormap.from_list(
                "natcat_genesis_density", [(*accent, 0.0), (*accent, 0.45)]
            )
            # A continuous field rather than filled contours: a translucent overlay
            # made of stacked contour bands shows its steps as banding.
            half_lon = 0.5 * (lon_grid[1] - lon_grid[0])
            half_lat = 0.5 * (lat_grid[1] - lat_grid[0])
            ax.imshow(
                density,
                extent=(
                    lon_grid[0] - half_lon,
                    lon_grid[-1] + half_lon,
                    lat_grid[0] - half_lat,
                    lat_grid[-1] + half_lat,
                ),
                origin="lower",
                interpolation="bilinear",
                cmap=density_cmap,
                vmin=0.0,
                vmax=float(density.max()),
                transform=ccrs.PlateCarree(),
                zorder=2,
            )
            ax.set_extent(extent, crs=ccrs.PlateCarree())

        ax.scatter(
            historical["longitude"],
            historical["latitude"],
            s=5,
            color=PALETTE["ink"],
            alpha=0.55,
            linewidth=0,
            transform=ccrs.PlateCarree(),
            zorder=4,
        )
        ax.scatter(
            synthetic["longitude"],
            synthetic["latitude"],
            s=17,
            color=PALETTE["accent"],
            alpha=0.95,
            edgecolor=PALETTE["surface"],
            linewidth=0.5,
            transform=ccrs.PlateCarree(),
            zorder=5,
        )

        handles = [
            Line2D(
                [0],
                [0],
                marker="o",
                linestyle="none",
                markersize=4.0,
                markerfacecolor=PALETTE["ink"],
                markeredgecolor="none",
                alpha=0.7,
                label="Observed genesis, first best-track fix"
                + ("" if summary else f" (n = {len(historical):,})"),
            ),
            Line2D(
                [0],
                [0],
                marker="o",
                linestyle="none",
                markersize=5.5,
                markerfacecolor=PALETTE["accent"],
                markeredgecolor=PALETTE["surface"],
                markeredgewidth=0.5,
                linewidth=0,
                label="Sampled from the fitted KDE"
                + ("" if summary else f" (n = {len(synthetic):,})"),
            ),
        ]
        if kde is not None:
            from matplotlib.patches import Patch

            handles.append(
                Patch(facecolor=(*accent, 0.45), edgecolor="none", label="Fitted genesis density")
            )
        _under_map_legend(ax, handles, anchor=(0.0, -0.075))

        corner = None
        if summary:
            points = np.vstack(
                [
                    historical[["longitude", "latitude"]].to_numpy(dtype=float),
                    synthetic[["longitude", "latitude"]].to_numpy(dtype=float),
                ]
            )
            corner = _inset_table(
                ax,
                [
                    ("Observed genesis points", f"{len(historical):,}"),
                    ("Sampled from the fitted KDE", f"{len(synthetic):,}"),
                ],
                loc="best",
                avoid=points,
            )
        _free_corner_scale_bar(ax, corner)

        if title:
            add_header(ax, title, subtitle)
    return fig, ax


def _catalog_tracks(catalog: pd.DataFrame, storm_ids) -> list[pd.DataFrame]:
    """Split a long-format catalog into one DataFrame per storm, in catalog order."""
    keep = catalog[catalog["storm_id"].isin(set(storm_ids))]
    return [group for _, group in keep.groupby("storm_id", sort=False)]


def plot_catalog(
    catalog: pd.DataFrame,
    *,
    ax: Axes | None = None,
    extent: Sequence[float],
    max_storms: int | None = None,
    color_by: Literal["category", "none"] = "category",
    historical: list[pd.DataFrame] | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    seed: int | None = 0,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot many synthetic storm tracks, thin and translucent.

    Every track is drawn at the same weight so the picture reads as density;
    colour and opacity follow the Saffir-Simpson category along each path, and
    the intense stretches are drawn last so they read through the weak haze.

    Parameters
    ----------
    catalog : pandas.DataFrame
        Synthetic catalog in long format with ``storm_id``, ``latitude``,
        ``longitude`` and ``max_wind_speed_kt`` columns.
    ax : matplotlib.axes.Axes, optional
        Existing cartopy ``GeoAxes``. A new base map is created when omitted.
    extent : sequence of float
        Map extent.
    max_storms : int, optional
        Randomly subsample to this many storms for readability/speed.
    color_by : {"category", "none"}, default "category"
        Colour the tracks by Saffir-Simpson category (with a colour key under
        the map), or draw all of them in a single accent colour.
    historical : list[pandas.DataFrame], optional
        Optional historical tracks to overlay in ink for context.
    title, subtitle : str, optional
        Header above the map (see :func:`~natcat.plotting.style.add_header`).
    seed : int, optional
        Seed of the ``max_storms`` subsample.
    theme : {"dark", "light"}, optional
        Map theme; dark by default for a new figure.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Raises
    ------
    ValueError
        If ``color_by`` is not one of the supported options.

    Examples
    --------
    >>> fig, ax = plot_catalog(catalog, extent=(-100, -10, 0, 50))  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    if color_by not in ("category", "none"):
        raise ValueError(f"color_by must be 'category' or 'none', got {color_by!r}")
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    with style_context(theme):
        if ax is None:
            fig, ax = base_map(
                extent,
                states=True,
                theme=theme,
                figsize=map_figsize(extent, max_width=9.6, max_height=6.4),
            )
            fig.subplots_adjust(left=0.06, right=0.97, top=0.86, bottom=0.16)
        else:
            fig = ax.figure
            ax.set_extent(extent, crs=ccrs.PlateCarree())

        storm_ids = catalog["storm_id"].unique()
        if max_storms is not None and len(storm_ids) > max_storms:
            rng = np.random.default_rng(seed)
            storm_ids = rng.choice(storm_ids, size=max_storms, replace=False)

        _track_bundle(
            ax,
            _catalog_tracks(catalog, storm_ids),
            ccrs,
            by_category=color_by == "category",
            zorder=3,
        )

        if historical is not None:
            _track_bundle(
                ax,
                historical,
                ccrs,
                by_category=False,
                color=PALETTE["ink"],
                alpha=0.5,
                zorder=4,
            )

        if color_by == "category":
            _category_key(ax)
        if title:
            add_header(ax, title, subtitle)
    return fig, ax


def plot_catalog_comparison(
    historical_tracks: list[pd.DataFrame],
    catalog: pd.DataFrame,
    extent: Sequence[float],
    *,
    max_storms: int | None = None,
    figsize: tuple[float, float] | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    seed: int | None = 0,
    theme: str | None = None,
) -> tuple[Figure, tuple[Axes, Axes]]:
    """Side-by-side historical vs. synthetic catalog comparison.

    This is the figure to use in documentation: two panels with identical map
    styling, line weight and colour scale — historical tracks on the left,
    synthetic tracks on the right — so genesis regions, track curvature and
    where storms reach major-hurricane strength can be compared directly.

    Parameters
    ----------
    historical_tracks : list[pandas.DataFrame]
        Historical tracks, each with ``latitude``/``longitude`` columns (and
        ``max_wind_speed_kt`` to be coloured by category).
    catalog : pandas.DataFrame
        Synthetic catalog in long format (see ``plot_catalog``).
    extent : sequence of float
        Shared map extent for both panels.
    max_storms : int, optional
        Randomly subsample the synthetic catalog to this many storms.
    figsize : tuple[float, float], optional
        Overall figure size; derived from the extent when omitted.
    title, subtitle : str, optional
        Header above the left panel, shared by both
        (see :func:`~natcat.plotting.style.add_header`).
    seed : int, optional
        Seed for the synthetic subsample when ``max_storms`` is set.
    theme : {"dark", "light"}, optional
        Map theme; dark by default.

    Returns
    -------
    tuple[matplotlib.figure.Figure, tuple[matplotlib.axes.Axes, matplotlib.axes.Axes]]

    Examples
    --------
    >>> fig, (ax1, ax2) = plot_catalog_comparison(
    ...     historical_tracks, catalog, extent=(-100, -10, 0, 50)
    ... )  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    theme = theme or default_theme("map")
    with style_context(theme):
        import matplotlib.pyplot as plt

        margins = {"left": 0.05, "right": 0.975, "top": 0.80, "bottom": 0.17, "wspace": 0.08}
        if figsize is None:
            # Size the canvas so the two aspect-locked maps exactly fill the space
            # the margins leave them: no letterboxing, no gap between the panels.
            width = 9.6
            panel = width * (margins["right"] - margins["left"]) / (2.0 + margins["wspace"])
            aspect = abs(extent[3] - extent[2]) / max(abs(extent[1] - extent[0]), 1e-6)
            figsize = (width, panel * aspect / (margins["top"] - margins["bottom"]))
        fig = plt.figure(figsize=figsize)
        ax1 = fig.add_subplot(1, 2, 1, projection=ccrs.PlateCarree())
        ax2 = fig.add_subplot(1, 2, 2, projection=ccrs.PlateCarree())
        base_map(extent, ax=ax1, states=True, theme=theme)
        base_map(extent, ax=ax2, states=True, theme=theme)
        fig.subplots_adjust(**margins)
        # The panels share one latitude scale; label it once, on the left.
        _hide_gridline_labels(ax2, left=True)

        _track_bundle(ax1, historical_tracks, ccrs, zorder=3)
        add_panel_label(ax1, "a", f"Historical best tracks · {len(historical_tracks):,} storms")

        total = int(catalog["storm_id"].nunique())
        storm_ids = catalog["storm_id"].unique()
        if max_storms is not None and total > max_storms:
            rng = np.random.default_rng(seed)
            storm_ids = rng.choice(storm_ids, size=max_storms, replace=False)
        tracks = _catalog_tracks(catalog, storm_ids)
        _track_bundle(ax2, tracks, ccrs, zorder=3)
        add_panel_label(ax2, "b", f"Synthetic event set · {len(tracks):,} of {total:,} storms")

        # The panels are wide and short, so the band under them has to clear the
        # longitude labels by more than it does on a square map.
        band = (0.0, -0.19)
        _map_note(ax1, "One line per storm, coloured by its category along the path", anchor=band)
        # Bottom left: land and the eastern Pacific, where the fewest tracks run.
        _scale_bar(ax1, loc=(0.035, 0.045), ha="left", fraction=0.25)
        _scale_bar(ax2, loc=(0.035, 0.045), ha="left", fraction=0.25)
        _category_key(ax2, anchor=(1.0, band[1]))
        if title:
            add_header(ax1, title, subtitle, pad=24.0)
    return fig, (ax1, ax2)
