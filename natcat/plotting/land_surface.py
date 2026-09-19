"""Figures for the land-surface wind model: footprints, station validation, coefficient maps.

The validation figure puts the marine wind field and the land-surface wind
field side by side against the same station observations, because a land model
is only worth its complexity if it moves the comparison in the right direction.
:func:`plot_wind_field_panels` does the same for a footprint, where the point is
the spatial pattern rather than a statistic.

The three map figures follow the house map style (dark ground by default, a
coastline over the field, slim colour bars with the label above); the station
validation follows the chart style. Every colour is read from
:data:`~natcat.plotting.style.PALETTE` at draw time, so each function renders
correctly in both themes.

Data shown in these figures comes from the Iowa Environmental Mesonet ASOS/AWOS
archive and from ESA WorldCover; both must be credited in the figure's source
note (:func:`natcat.plotting.add_source_note`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, ListedColormap
from matplotlib.lines import Line2D

from natcat.plotting.calibration import _panel_title
from natcat.plotting.style import (
    PALETTE,
    active_theme,
    add_header,
    default_theme,
    figure_theme,
    style_context,
    wind_colormap,
)

if TYPE_CHECKING:
    import pandas as pd
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

__all__ = [
    "plot_damage_comparison",
    "plot_site_coefficient_map",
    "plot_station_validation",
    "plot_wind_field_panels",
]

_KT_TO_MS: float = 0.514444
#: Reask Metryc's published US validation of peak 3-second gusts against
#: station observations (Mani, B., et al. 2026, "Reask Metryc: A Probabilistic
#: Wind Gust Model for Tropical Cyclone Event Response with Global Coverage",
#: J. Catastrophe Risk and Resilience 4:05): RMSE 6.66 m/s, MAE 5.01 m/s, 89 %
#: within +/- 10 m/s, over *all* the stations of its ten US case studies, not
#: over a strong-wind subset. Different storms, years and screening, so it is
#: an order of magnitude, not a like-for-like comparison.
REASK_US: dict[str, float] = {"rmse_ms": 6.66, "mae_ms": 5.01, "within_10ms": 0.89}


def _ratio_colormap(theme: str | None = None) -> LinearSegmentedColormap:
    """Diverging colormap for a ratio, with a midpoint that matches the ground.

    Cool below one, warm above one, and at one the colour of the base map, so
    "no change" recedes into the map instead of glowing as a white band. Blue
    against amber rather than red against green, so it survives colour-blind
    vision.
    """
    if (theme or active_theme()) == "dark":
        colors = ["#8BE4F3", "#35B6D8", "#1D5068", "#18233A", "#7A4A16", "#D98324", "#FBBF24"]
    else:
        colors = ["#1D4ED8", "#60A5FA", "#C7DDF7", "#F4F6FA", "#FCD9A4", "#F59E0B", "#B45309"]
    return LinearSegmentedColormap.from_list("natcat_ratio", colors)


def _reduction_colormap(theme: str | None = None) -> ListedColormap:
    """Sequential ramp for a site coefficient: bright where the wind is slowed most.

    The quantity runs from strong shelter (low coefficient) to open water (1.0).
    Reversing the house wind ramp puts the ink where the terrain does something
    and lets the unmodified over-water value fade into the ground.
    """
    ramp = wind_colormap(256, theme)
    # The ends of the ramp are trimmed: a coefficient field is noisy at tile
    # scale, and the full lightness range turns that noise into glare.
    return ListedColormap(ramp(np.linspace(0.82, 0.04, 256)), name="natcat_reduction")


def _wind_ramp(theme: str | None = None) -> ListedColormap:
    """The house wind ramp, made transparent at the weak end.

    A peak-wind field covers the whole grid, most of it far from the core. Left
    opaque, that ambient 30-50 kt fills the frame with one mid tone and the
    storm has no shape. Fading it into the base map keeps the coastline and the
    land visible underneath and leaves the ink where the wind is.
    """
    ramp = wind_colormap(256, theme)
    colors = ramp(np.linspace(0.0, 1.0, 256))
    colors[:, 3] = np.clip((np.linspace(0.0, 1.0, 256) / 0.55) ** 1.3, 0.0, 1.0)
    return ListedColormap(colors, name="natcat_wind_field")


def _slim_colorbar(
    fig: Figure,
    ax: Axes,
    mappable,
    label: str,
    *,
    rect: Sequence[float] = (0.0, -0.115, 0.55, 0.020),
    extend: str = "neither",
    **kwargs,
):
    """A thin, outline-free colour bar under an axes, with its label set above it."""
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


def _map_panel(
    ax: Axes,
    extent: Sequence[float],
    *,
    base: bool = True,
    left_labels: bool = True,
    gridlines: bool = True,
):
    """Decorate a cartopy axes as a house base map, or fall back to a plain axes.

    Returns the ``cartopy.crs`` module when the axes is a ``GeoAxes``, else
    ``None``, so the caller knows whether to pass ``transform=`` to its
    artists. The coastline and the state borders are drawn *above* the data
    (``zorder`` 5): these figures paint a continuous field over land and sea,
    and without a coastline on top there is no way to see where the land is.
    """
    lon_min, lon_max, lat_min, lat_max = extent
    if not hasattr(ax, "add_feature"):  # plain matplotlib axes
        ax.set_xlim(lon_min, lon_max)
        ax.set_ylim(lat_min, lat_max)
        ax.set_aspect(1.0 / np.cos(np.radians(0.5 * (lat_min + lat_max))), adjustable="box")
        ax.grid(False)
        return None

    import cartopy.crs as ccrs
    import cartopy.feature as cfeature

    ax.set_extent([lon_min, lon_max, lat_min, lat_max], crs=ccrs.PlateCarree())
    if base:
        ax.add_feature(cfeature.OCEAN.with_scale("50m"), facecolor=PALETTE["ocean"], zorder=0)
        ax.add_feature(cfeature.LAND.with_scale("50m"), facecolor=PALETTE["land"], zorder=0)
    ax.set_facecolor(PALETTE["ocean"])
    ax.add_feature(
        cfeature.STATES.with_scale("50m"),
        edgecolor=PALETTE["coast"],
        linewidth=0.35,
        alpha=0.65,
        zorder=5,
    )
    ax.add_feature(
        cfeature.COASTLINE.with_scale("50m"),
        edgecolor=PALETTE["coast"],
        linewidth=0.7,
        zorder=5,
    )
    if gridlines:
        gl = ax.gridlines(
            draw_labels=True, linewidth=0.5, color=PALETTE["faint"], alpha=0.20, linestyle="-"
        )
        gl.top_labels = False
        gl.right_labels = False
        gl.left_labels = left_labels
        gl.xlabel_style = {"size": 7.5, "color": PALETTE["faint"]}
        gl.ylabel_style = {"size": 7.5, "color": PALETTE["faint"]}
    for spine in ax.spines.values():
        spine.set_edgecolor(PALETTE["grid"])
        spine.set_linewidth(1.0)
    return ccrs


def _draw_track_line(ax: Axes, track, ccrs, *, zorder: float = 6) -> None:
    """The storm track as a haloed hairline, legible over any field colour."""
    kwargs = {"transform": ccrs.PlateCarree()} if ccrs is not None else {}
    ax.plot(
        track["longitude"], track["latitude"], color=PALETTE["surface"], linewidth=3.4,
        alpha=0.45, solid_capstyle="round", zorder=zorder - 0.1, **kwargs,
    )  # fmt: skip
    ax.plot(
        track["longitude"], track["latitude"], color=PALETTE["track"], linewidth=1.3,
        solid_capstyle="round", zorder=zorder, **kwargs,
    )  # fmt: skip


def _error_metrics(modelled_kt: np.ndarray, observed_kt: np.ndarray) -> dict[str, float]:
    """Bias, MAE and RMSE in m/s of a modelled-versus-observed pair in knots."""
    valid = np.isfinite(modelled_kt) & np.isfinite(observed_kt)
    error = (modelled_kt[valid] - observed_kt[valid]) * _KT_TO_MS
    if error.size == 0:
        return {"bias": np.nan, "mae": np.nan, "rmse": np.nan, "n": 0}
    return {
        "bias": float(error.mean()),
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt((error**2).mean())),
        "n": int(error.size),
    }


def _direction_error(modelled_deg, observed_deg) -> np.ndarray:
    """Signed difference of two compass directions, in ``(-180, 180]`` degrees."""
    return (np.asarray(modelled_deg, dtype=np.float64) - observed_deg + 180.0) % 360.0 - 180.0


def _scatter_panel(
    ax: Axes,
    observed_kt: np.ndarray,
    marine_kt: np.ndarray,
    land_kt: np.ndarray,
    *,
    title: str,
    band_ms: float = 10.0,
    key: bool = False,
) -> None:
    """One modelled-versus-observed scatter with the marine baseline behind it."""
    finite = np.isfinite(observed_kt)
    top = float(np.nanmax([observed_kt[finite].max(initial=0.0), np.nanmax(land_kt)])) * 1.08
    top = max(top, 40.0)
    line = np.array([0.0, top])
    band = band_ms / _KT_TO_MS
    ax.fill_between(line, line - band, line + band, color=PALETTE["accent"], alpha=0.08, lw=0)
    ax.plot(line, line, color=PALETTE["faint"], lw=1.0, zorder=3)
    ax.scatter(
        observed_kt, marine_kt, s=13, facecolor="none", edgecolor=PALETTE["muted"], lw=0.6,
        alpha=0.75, label="Marine wind field", zorder=4, rasterized=True,
    )  # fmt: skip
    ax.scatter(
        observed_kt, land_kt, s=14, color=PALETTE["accent"], alpha=0.65, lw=0,
        label="Land surface", zorder=5, rasterized=True,
    )  # fmt: skip
    ax.set_xlim(0.0, top)
    ax.set_ylim(0.0, top)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Observed (kt)")
    ax.set_ylabel("Modelled (kt)")
    ax.grid(axis="both", color=PALETTE["grid"], linewidth=0.7)
    ax.annotate(
        f"within $\\pm${band_ms:.0f} m/s of\nthe observation", (0.62 * top, 0.62 * top - band),
        xytext=(4, -4), textcoords="offset points", rotation=45, rotation_mode="anchor",
        transform_rotates_text=True, ha="left", va="top", fontsize=7.5, color=PALETTE["faint"],
        linespacing=1.4,
    )  # fmt: skip
    if key:
        legend = ax.legend(
            loc="upper left", fontsize=8.5, frameon=False, scatterpoints=1, handletextpad=0.5,
            labelspacing=0.55, borderpad=0.0,
        )  # fmt: skip
        for handle in legend.legend_handles:
            handle.set_sizes([34])
            handle.set_alpha(1.0)
        for text in legend.get_texts():
            text.set_color(PALETTE["ink"])
    _panel_title(ax, title)


def plot_station_validation(
    frame: pd.DataFrame,
    *,
    title: str | None = None,
    subtitle: str | None = None,
    marine_key: str = "marine",
    land_key: str = "land",
    flat_factor: float = 0.70,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Four-panel validation of the over-land wind field against station winds.

    Top row: modelled versus observed peak 1-minute sustained wind and peak
    3-second gust, with the marine wind field drawn behind the land-surface
    result so the two can be read against the same observations. Bottom left:
    bias, mean absolute error and root-mean-square error in m/s for both, with
    the published Reask Metryc US value marked, and with a flat-factor control
    beside them -- the marine wind times one round number -- because that, not
    the unreduced marine wind, is the bar a land-surface model has to clear.
    Bottom right: the distribution
    of the error in the modelled wind *direction* at the time of the observed
    peak, with and without the inflow angle -- the independent check on the
    inflow-angle and sector convention, which no wind-speed statistic makes.

    Parameters
    ----------
    frame : pandas.DataFrame
        One row per station-storm, with ``observed_sustained_kt``,
        ``observed_gust_kt``, ``observed_gust_direction_deg``,
        ``model_direction_deg`` and the modelled columns
        ``model_<key>__sustained`` / ``model_<key>__gust`` for both keys below.
    title : str, optional
        Headline of the figure header.
    subtitle : str, optional
        Second header line.
    marine_key, land_key : str
        Which modelled columns to draw as the baseline and as the land-surface
        result.
    flat_factor : float, default 0.70
        The round, unfitted flat multiplier on the marine wind drawn in the
        error panel as a *control*. It is there because the land surface has to
        beat more than the unreduced marine wind to earn its complexity: a
        single number times the marine wind already removes most of the bias,
        and the pattern is what is left over.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its 2x2 array of axes.
    """
    observed_sustained = frame["observed_sustained_kt"].to_numpy(dtype=np.float64)
    observed_gust = frame["observed_gust_kt"].to_numpy(dtype=np.float64)
    series = {
        (model, measure): frame[f"model_{model}__{measure}"].to_numpy(dtype=np.float64)
        for model in (marine_key, land_key)
        for measure in ("sustained", "gust")
    }

    with style_context(theme):
        import matplotlib.pyplot as plt

        # The two scatter panels are square (equal aspect), so the top row is
        # given extra height and the figure kept narrow: otherwise each square
        # sits in a wide cell with a broad empty margin either side of it. No
        # layout engine runs, because the header and the panel titles overhang
        # their axes and would be paid for out of the panels' own width.
        fig, axes = plt.subplots(
            2, 2, figsize=(10.4, 10.6), gridspec_kw={"height_ratios": (1.32, 1.0)}
        )
        fig.subplots_adjust(
            left=0.072, right=0.985, top=0.895, bottom=0.055, wspace=0.16, hspace=0.30
        )
        _scatter_panel(
            axes[0, 0],
            observed_sustained,
            series[(marine_key, "sustained")],
            series[(land_key, "sustained")],
            title="Peak 1-minute sustained wind\n(observed: peak 2-minute mean)",
            key=True,
        )
        _scatter_panel(
            axes[0, 1],
            observed_gust,
            series[(marine_key, "gust")],
            series[(land_key, "gust")],
            title="Peak 3-second gust\n(observed: 5-second gust $\\times$ 1.048)",
        )

        ax = axes[1, 0]
        entries = [
            (
                "Marine, sustained",
                _error_metrics(series[(marine_key, "sustained")], observed_sustained),
                PALETTE["muted"],
                "//",
            ),  # fmt: skip
            (
                f"Control: marine $\\times$ {flat_factor:.2f}, sustained",
                _error_metrics(series[(marine_key, "sustained")] * flat_factor, observed_sustained),
                PALETTE["purple"],
                "",
            ),  # fmt: skip
            (
                "Land, sustained",
                _error_metrics(series[(land_key, "sustained")], observed_sustained),
                PALETTE["accent"],
                "",
            ),  # fmt: skip
            (
                "Marine, gust",
                _error_metrics(series[(marine_key, "gust")], observed_gust),
                PALETTE["muted"],
                "\\\\",
            ),  # fmt: skip
            (
                "Land, gust",
                _error_metrics(series[(land_key, "gust")], observed_gust),
                PALETTE["accent_orange"],
                "",
            ),  # fmt: skip
        ]
        names = ("bias", "mae", "rmse")
        x = np.arange(len(names))
        width = 0.17
        handles = []
        for offset, (label, values, color, hatch) in enumerate(entries):
            heights = [values[name] for name in names]
            bars = ax.bar(
                x + (offset - 2.0) * width, heights, width * 0.9, label=label,
                color=color, hatch=hatch, edgecolor=PALETTE["surface"], lw=0.6, zorder=3,
            )  # fmt: skip
            handles.append(bars)
            for bar, height in zip(bars, heights, strict=True):
                ax.annotate(
                    f"{height:.1f}",
                    (bar.get_x() + bar.get_width() / 2, height),
                    xytext=(0, 3 if height >= 0 else -11),
                    textcoords="offset points", ha="center", fontsize=7,
                    color=PALETTE["ink"],
                )  # fmt: skip
        ax.axhline(0.0, color=PALETTE["faint"], lw=0.9, zorder=4)
        ax.axhline(REASK_US["rmse_ms"], color=PALETTE["red"], lw=1.0, ls=":", zorder=4)
        handles.append(
            Line2D(
                [0],
                [0],
                color=PALETTE["red"],
                lw=1.0,
                ls=":",
                label=f"Reask Metryc US gust RMSE {REASK_US['rmse_ms']:.2f} m/s",
            )  # fmt: skip
        )
        ax.set_xticks(x, ("Bias", "Mean absolute\nerror", "Root-mean-square\nerror"))
        ax.set_ylabel("Error against station winds (m/s)")
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        ax.tick_params(axis="x", length=0)
        ax.margins(y=0.34)
        legend = ax.legend(
            handles=handles,
            fontsize=8, frameon=False, ncols=2, loc="upper left", handlelength=1.4,
            handletextpad=0.5, labelspacing=0.5, columnspacing=1.4, borderpad=0.0,
        )  # fmt: skip
        for text in legend.get_texts():
            text.set_color(PALETTE["ink"])
        _panel_title(ax, f"Error summary, {len(frame):,} station-storm pairs")

        ax = axes[1, 1]
        observed_direction = frame["observed_gust_direction_deg"].to_numpy(dtype=np.float64)
        errors = {
            "With inflow angle 22.6 deg": (
                _direction_error(frame["model_direction_deg"], observed_direction),
                PALETTE["accent"],
            ),
            "No inflow angle (0 deg)": (
                _direction_error(frame["model_direction_no_inflow_deg"], observed_direction),
                PALETTE["muted"],
            ),
        }
        bins = np.arange(-180.0, 181.0, 10.0)
        for label, (error, color) in errors.items():
            finite = error[np.isfinite(error)]
            if finite.size == 0:
                continue
            median = float(np.median(finite))
            ax.hist(
                finite, bins=bins, histtype="step", lw=1.8, color=color,
                label=f"{label}: median {median:+.0f} deg", zorder=4,
            )  # fmt: skip
            ax.axvline(median, color=color, lw=1.0, ls="--", zorder=3)
        ax.axvline(0.0, color=PALETTE["faint"], lw=1.0, zorder=3)
        ax.set_xlim(-180, 180)
        ax.set_xticks(np.arange(-180, 181, 90))
        ax.set_xlabel("Modelled minus observed wind direction at the peak (deg)")
        ax.set_ylabel("Stations")
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        ax.margins(y=0.26)
        legend = ax.legend(
            fontsize=8.5, frameon=False, loc="upper left", handlelength=1.4, labelspacing=0.55,
            borderpad=0.0,
        )  # fmt: skip
        for text in legend.get_texts():
            text.set_color(PALETTE["ink"])
        _panel_title(ax, "Wind direction: the inflow angle turns the\nmodelled wind the right way")

        if title:
            add_header(
                axes[0, 0],
                title,
                subtitle or "Modelled at the station, against the observed peak of the same storm",
                pad=38.0,
            )
    return fig, axes


def plot_site_coefficient_map(
    coefficients,
    *,
    sector: int | None = None,
    measure: str = "sustained_1min",
    ax: Axes | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Map one sector of a :class:`~natcat.hazards.land_surface.SiteCoefficients` grid.

    The colour ramp runs the other way round from the numbers: the brightest
    colour is the *lowest* coefficient, where the terrain slows the wind most,
    and open water (1.00, the wind unchanged) sinks into the ground colour.

    Parameters
    ----------
    coefficients : natcat.hazards.land_surface.SiteCoefficients
        Grid to draw.
    sector : int, optional
        Wind-direction sector; the mean over sectors when omitted.
    measure : {"sustained_1min", "gust_3s"}, default "sustained_1min"
        Which table to draw.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on; a new figure is created when omitted.
    title : str, optional
        Headline of the two-level header.
    subtitle : str, optional
        Second header line.
    theme : {"dark", "light"}, optional
        Map theme. Defaults to the theme of ``ax``'s figure, or to the package
        map theme for a new figure.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    table = coefficients.sustained if measure == "sustained_1min" else coefficients.gust
    field = table.mean(axis=0) if sector is None else table[int(sector)]
    if theme is None:
        theme = figure_theme(ax.figure) if ax is not None else default_theme("map")
    extent = (
        float(coefficients.lon[0]),
        float(coefficients.lon[-1]),
        float(coefficients.lat[0]),
        float(coefficients.lat[-1]),
    )
    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig = plt.figure(figsize=(8.2, 6.4))
            try:
                import cartopy.crs as ccrs

                ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
            except ImportError:  # pragma: no cover - exercised only without cartopy
                ax = fig.add_subplot(1, 1, 1)
        else:
            fig = ax.figure
        fig.subplots_adjust(left=0.06, right=0.99, top=0.88, bottom=0.14)
        crs = _map_panel(ax, extent, base=False)
        kwargs = {"transform": crs.PlateCarree()} if crs is not None else {}
        # Stretch the scale over the land, where the quantity varies: open water
        # sits at exactly 1.00 and covers a third of this map, and a scale that
        # reaches it spends most of its range on a single value.
        finite = field[np.isfinite(field)]
        over_land = finite[finite < 0.98]
        sample = over_land if over_land.size > 100 else finite
        vmin = float(np.percentile(sample, 2.0))
        vmax = float(min(1.0, np.percentile(sample, 98.0)))
        mesh = ax.pcolormesh(
            coefficients.lon, coefficients.lat, field, cmap=_reduction_colormap(theme),
            shading="nearest", vmin=vmin, vmax=vmax, rasterized=True, zorder=2, **kwargs,
        )  # fmt: skip
        bar = _slim_colorbar(
            fig,
            ax,
            mesh,
            "Sustained coefficient" if measure == "sustained_1min" else "Gust coefficient",
            rect=(0.0, -0.105, 0.52, 0.020),
            extend="max" if vmax < 1.0 else "neither",
        )
        bar.ax.annotate(
            "1.00 = open water, the wind unchanged",
            xy=(1.0, 0.5), xycoords="axes fraction", xytext=(8, 0),
            textcoords="offset points", ha="left", va="center", fontsize=7.5,
            color=PALETTE["muted"],
        )  # fmt: skip
        label = "mean over sectors" if sector is None else f"sector {sector}"
        if title or subtitle:
            add_header(
                ax,
                title or f"Site coefficients, {label}",
                subtitle
                or "Over-water 1-minute sustained wind to over-land, 8 sectors, 3 km fetch",
            )
    return fig, ax


def plot_wind_field_panels(
    fields: Mapping[str, np.ndarray],
    *,
    lat: np.ndarray,
    lon: np.ndarray,
    track: pd.DataFrame | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    label: str = "Peak wind (kt)",
    cmap: str | None = None,
    vmax: float | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Draw several wind fields on one grid, side by side on a shared colour scale.

    Used for the marine / over-land sustained / over-land gust comparison of a
    single storm, where the interesting part is the spatial pattern the land
    surface adds: the same footprint with a coastline, a city and a forest in
    it, instead of a smooth vortex. The coastline is drawn over the field,
    because the whole point of the comparison is where the land is.

    Parameters
    ----------
    fields : mapping of str to numpy.ndarray
        Panel title to field, each of shape ``(lat.size, lon.size)``, in the
        unit named by ``label``. Panels are drawn in insertion order.
    lat, lon : numpy.ndarray
        Ascending grid axes in degrees.
    track : pandas.DataFrame, optional
        Storm track, drawn as a line on every panel.
    title : str, optional
        Headline of the figure header.
    subtitle : str, optional
        Second header line.
    label : str, default "Peak wind (kt)"
        Colour-bar label.
    cmap : str, optional
        Matplotlib colormap name; the house wind ramp of the active theme when
        omitted.
    vmax : float, optional
        Top of the shared colour scale; the maximum over all fields when
        omitted.
    theme : {"dark", "light"}, optional
        Map theme; defaults to the package map theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its array of axes.

    Raises
    ------
    ValueError
        If ``fields`` is empty or a field does not match the grid.
    """
    if not fields:
        raise ValueError("fields must hold at least one field")
    lat = np.asarray(lat, dtype=np.float64)
    lon = np.asarray(lon, dtype=np.float64)
    shape = (lat.size, lon.size)
    values = {}
    for name, field in fields.items():
        array = np.asarray(field, dtype=np.float64)
        if array.shape != shape:
            raise ValueError(f"field {name!r} has shape {array.shape}, expected {shape}")
        values[name] = array
    top = float(max(array.max() for array in values.values())) if vmax is None else float(vmax)
    theme = theme or default_theme("map")
    extent = (float(lon[0]), float(lon[-1]), float(lat[0]), float(lat[-1]))

    with style_context(theme):
        import matplotlib.pyplot as plt

        n = len(values)
        fig = plt.figure(figsize=(0.4 + 4.0 * n, 5.6))
        try:
            import cartopy.crs as ccrs

            projection = {"projection": ccrs.PlateCarree()}
        except ImportError:  # pragma: no cover - exercised only without cartopy
            projection = {}
        axes = np.array([fig.add_subplot(1, n, i + 1, **projection) for i in range(n)])
        fig.subplots_adjust(left=0.045, right=0.995, top=0.855, bottom=0.145, wspace=0.06)
        ramp = cmap if cmap is not None else _wind_ramp(theme)
        for i, (ax, (name, array)) in enumerate(zip(axes, values.items(), strict=True)):
            crs = _map_panel(ax, extent, left_labels=i == 0)
            kwargs = {"transform": crs.PlateCarree()} if crs is not None else {}
            mesh = ax.pcolormesh(
                lon, lat, array, cmap=ramp, vmin=0.0, vmax=top, shading="nearest",
                rasterized=True, zorder=2, **kwargs,
            )  # fmt: skip
            if track is not None:
                _draw_track_line(ax, track, crs)
            _panel_title(ax, name)
        _slim_colorbar(fig, axes[0], mesh, label, rect=(0.0, -0.155, 0.62, 0.022))
        if title:
            add_header(
                axes[0],
                title,
                subtitle or "Peak wind over the whole storm, one shared colour scale",
                pad=30.0,
            )
    return fig, axes


def plot_damage_comparison(
    reference: pd.DataFrame,
    land: pd.DataFrame,
    *,
    extent: tuple[float, float, float, float],
    track: pd.DataFrame | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    reference_label: str = "Over-water wind (package default)",
    land_label: str = "Over-land sustained wind",
    min_damage_ratio: float = 5e-3,
    max_fold: float = 4.0,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Damage ratio of one storm on two wind bases, and the ratio between them.

    The two damage maps share one colour scale fitted to the data. They look
    alike, because each basis has its own calibrated curve and the refit absorbs
    the overall level of the land reduction. The third panel shows what is left:
    the land damage ratio divided by the reference one, tile by tile, on a
    diverging logarithmic scale whose midpoint is the colour of the base map,
    so the tiles the land surface does not move disappear into it. That is the
    pattern the land surface adds.

    Parameters
    ----------
    reference, land : pandas.DataFrame
        Loss results for the same portfolio (``LossCalculator.compute``), rows in
        the same order, with ``latitude``, ``longitude`` and ``damage_ratio``.
    extent : tuple of float
        ``(lon_min, lon_max, lat_min, lat_max)`` of the panels.
    track : pandas.DataFrame, optional
        Storm track, drawn as a line on every panel.
    title : str, optional
        Headline of the figure header.
    subtitle : str, optional
        Second header line.
    reference_label, land_label : str
        Panel titles of the two damage maps.
    min_damage_ratio : float, default 5e-3
        The ratio panel shows tiles where either damage ratio reaches this value;
        below it the quotient of two near-zero numbers is noise. It is also added
        to numerator and denominator so a tile that is damaged on one basis only
        gets a large but finite ratio.
    max_fold : float, default 4.0
        The ratio scale runs from ``1/max_fold`` to ``max_fold``.
    theme : {"dark", "light"}, optional
        Map theme; defaults to the package map theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its three axes.

    Raises
    ------
    ValueError
        If the two result frames do not describe the same locations.
    """
    from natcat.plotting.maps import damage_ratio_ceiling
    from natcat.plotting.style import damage_colormap

    if len(reference) != len(land) or not (
        np.allclose(reference["latitude"], land["latitude"])
        and np.allclose(reference["longitude"], land["longitude"])
    ):
        raise ValueError("reference and land results must cover the same locations in order")

    lon_min, lon_max, lat_min, lat_max = extent
    lon = reference["longitude"].to_numpy(dtype=np.float64)
    lat = reference["latitude"].to_numpy(dtype=np.float64)
    inside = (lon >= lon_min) & (lon <= lon_max) & (lat >= lat_min) & (lat <= lat_max)
    lon, lat = lon[inside], lat[inside]
    ratios = {
        reference_label: reference["damage_ratio"].to_numpy(dtype=np.float64)[inside],
        land_label: land["damage_ratio"].to_numpy(dtype=np.float64)[inside],
    }
    top = damage_ratio_ceiling(np.concatenate(list(ratios.values())))
    theme = theme or default_theme("map")

    with style_context(theme):
        import matplotlib.pyplot as plt
        from matplotlib.colors import LogNorm

        fig = plt.figure(figsize=(14.4, 5.4))
        try:
            import cartopy.crs as ccrs

            projection = {"projection": ccrs.PlateCarree()}
        except ImportError:  # pragma: no cover - exercised only without cartopy
            projection = {}
        axes = np.array([fig.add_subplot(1, 3, i + 1, **projection) for i in range(3)])
        fig.subplots_adjust(left=0.035, right=0.995, top=0.845, bottom=0.155, wspace=0.05)
        for i, ax in enumerate(axes):
            _map_panel(ax, extent, left_labels=i == 0)
        crs = ccrs if projection else None

        # Undamaged exposure tiles: an opaque tint of the land colour. Translucent markers
        # overlap at their edges and draw a mesh over the map.
        from matplotlib.colors import to_rgb

        tile_ground = tuple(
            0.78 * land_c + 0.22 * tile_c
            for land_c, tile_c in zip(
                to_rgb(PALETTE["land"]), to_rgb(PALETTE["exposure"]), strict=True
            )
        )
        # Square markers sized to tile the exposure grid at this figure size. A degree of
        # latitude is drawn taller than a degree of longitude, so size them on latitude.
        aspect = 1.0 / np.cos(np.radians(0.5 * (lat_min + lat_max)))
        spacing = np.median(np.diff(np.unique(np.round(lon, 6)))) if lon.size > 1 else 0.05
        points_per_degree = 72.0 * 4.3 / (lon_max - lon_min)
        size = (1.12 * spacing * points_per_degree * aspect) ** 2
        marker = {"s": size, "marker": "s", "linewidths": 0.0, "rasterized": True, "zorder": 3}
        if crs is not None:
            marker["transform"] = crs.PlateCarree()

        for ax, (name, values) in zip(axes[:2], ratios.items(), strict=True):
            shown = values > 1e-3
            ax.scatter(lon, lat, color=tile_ground, **marker)
            damage = ax.scatter(
                lon[shown], lat[shown], c=values[shown], cmap=damage_colormap(theme),
                vmin=0.0, vmax=top, **marker,
            )  # fmt: skip
            _panel_title(ax, name)
        _slim_colorbar(
            fig, axes[0], damage, "Damage ratio (share of value lost)",
            rect=(0.0, -0.115, 1.35, 0.022), extend="max",
        )  # fmt: skip

        first, second = ratios.values()
        relevant = (first >= min_damage_ratio) | (second >= min_damage_ratio)
        fold = (second[relevant] + min_damage_ratio) / (first[relevant] + min_damage_ratio)
        axes[2].scatter(lon, lat, color=tile_ground, **marker)
        change = axes[2].scatter(
            lon[relevant], lat[relevant], c=np.clip(fold, 1.0 / max_fold, max_fold),
            cmap=_ratio_colormap(theme), norm=LogNorm(vmin=1.0 / max_fold, vmax=max_fold),
            **marker,
        )  # fmt: skip
        _panel_title(axes[2], "Land damage relative to the default")
        ticks = [1.0 / max_fold, 0.5, 1.0, 2.0, max_fold]
        ratio_bar = _slim_colorbar(
            fig, axes[2], change, "Damage ratio, land / default",
            rect=(0.0, -0.115, 0.62, 0.022), extend="both", ticks=ticks,
        )  # fmt: skip
        ratio_bar.ax.set_xticklabels([f"{tick:g}×" for tick in ticks])
        ratio_bar.ax.minorticks_off()

        if track is not None:
            for ax in axes:
                _draw_track_line(ax, track, crs)
        if title:
            add_header(
                axes[0],
                title,
                subtitle
                or "Modelled damage ratio per exposure tile, each basis on its own "
                "calibrated curve",
                pad=26.0,
            )
    return fig, axes
