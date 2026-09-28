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
    add_panel_label,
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
    "plot_site_wind_reduction",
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
    cbar.ax.tick_params(
        labelsize=7.5, length=2.5, width=0.5, direction="out", pad=2.5, colors=PALETTE["spine"],
        labelcolor=PALETTE["muted"],
    )  # fmt: skip
    cbar.ax.set_title(
        label, loc="left", fontsize=8, fontweight="normal", color=PALETTE["ink"], pad=4
    )
    return cbar


def _map_scale_bar(ax: Axes, **kwargs) -> None:
    """A kilometre scale bar (see :func:`natcat.plotting.maps._scale_bar`) on a GeoAxes."""
    if hasattr(ax, "add_feature"):
        from natcat.plotting.maps import _scale_bar

        _scale_bar(ax, **kwargs)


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
        gl.xlabel_style = {"size": 7.5, "color": PALETTE["muted"]}
        gl.ylabel_style = {"size": 7.5, "color": PALETTE["muted"]}
        gl.xpadding = 4
        gl.ypadding = 4
    for spine in ax.spines.values():
        spine.set_edgecolor(PALETTE["spine"])
        spine.set_linewidth(0.7)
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
    letter: str | None = None,
) -> None:
    """One modelled-versus-observed scatter with the marine baseline behind it.

    Inputs are in knots; the panel is drawn in m/s, the unit of every error
    statistic, of the band and of the published reference it is read against.
    The bias and RMSE of both wind fields against the same observations sit
    in a small table in the empty lower-right corner (under the 1:1 band). The
    key (``key=True``) is set in one row above the panel, clear of the data.
    """
    import matplotlib.patheffects as path_effects
    from matplotlib.ticker import MultipleLocator
    from matplotlib.transforms import ScaledTranslation

    from natcat.plotting.calibration import _journal_axes, _stat_table
    from natcat.plotting.style import add_panel_label

    _journal_axes(ax)
    observed_ms, marine_ms, land_ms = (
        np.asarray(v, dtype=np.float64) * _KT_TO_MS for v in (observed_kt, marine_kt, land_kt)
    )
    finite = np.isfinite(observed_ms)
    top = float(np.nanmax([observed_ms[finite].max(initial=0.0), np.nanmax(land_ms)])) * 1.08
    top = max(top, 20.0)
    line = np.array([0.0, top])
    band = band_ms
    ax.fill_between(line, line - band, line + band, color=PALETTE["accent"], alpha=0.08, lw=0)
    ax.plot(line, line, color=PALETTE["muted"], lw=0.9, zorder=6)
    ax.scatter(
        observed_ms, marine_ms, s=11, facecolor="none", edgecolor=PALETTE["muted"], lw=0.55,
        alpha=0.7, label="Marine wind field (no land surface)", zorder=4, rasterized=True,
    )  # fmt: skip
    ax.scatter(
        observed_ms, land_ms, s=12, color=PALETTE["accent"], alpha=0.6, lw=0,
        label="Land-surface wind field", zorder=5, rasterized=True,
    )  # fmt: skip
    ax.set_xlim(0.0, top)
    ax.set_ylim(0.0, top)
    ax.set_aspect("equal", adjustable="box")
    step = 10.0 if top <= 55 else 20.0
    ax.xaxis.set_major_locator(MultipleLocator(step))
    ax.yaxis.set_major_locator(MultipleLocator(step))
    ax.xaxis.set_minor_locator(MultipleLocator(step / 4))
    ax.yaxis.set_minor_locator(MultipleLocator(step / 4))
    ax.set_xlabel("Observed (m/s)")
    ax.set_ylabel("Modelled (m/s)")
    halo = [path_effects.withStroke(linewidth=2.6, foreground=PALETTE["surface"])]
    # A horizontal label at the upper end of the 1:1 line, and the band in the
    # key, rather than text rotated along the diagonal.
    ax.annotate(
        "1:1", (0.96 * top, 0.96 * top), xytext=(-5, 0), textcoords="offset points",
        ha="right", va="center", fontsize=7.5, color=PALETTE["muted"], zorder=7,
    )  # fmt: skip
    marine, land = _error_metrics(marine_kt, observed_kt), _error_metrics(land_kt, observed_kt)
    _stat_table(
        ax,
        [
            ("m/s, n = " + f"{land['n']:,}", "bias \u00b7 RMSE"),
            ("Marine", f"{marine['bias']:+.1f} \u00b7 {marine['rmse']:.1f}"),
            ("Land surface", f"{land['bias']:+.1f} \u00b7 {land['rmse']:.1f}"),
        ],
        x=0.52,
        y=0.20,
        fontsize=7.2,
    )
    if key:
        from matplotlib.patches import Patch

        handles, _ = ax.get_legend_handles_labels()
        handles.append(
            Patch(facecolor=PALETTE["accent"], alpha=0.16, edgecolor="none",
                  label=f"Shaded: within \u00b1{band_ms:.0f} m/s of 1:1")
        )  # fmt: skip
        # Above the panel, between the header and the panel title: in the plot
        # area every corner holds data (over-predictions fill the upper left).
        shift = ScaledTranslation(-34.0 / 72.0, 24.0 / 72.0, ax.figure.dpi_scale_trans)
        above = ax.transAxes + shift
        legend = ax.legend(
            handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.0), bbox_transform=above,
            fontsize=7.5, scatterpoints=1, ncols=3, handletextpad=0.4, columnspacing=1.6,
            borderaxespad=0.0, borderpad=0.0, labelcolor=PALETTE["ink"],
        )  # fmt: skip
        for handle in legend.legend_handles:
            if hasattr(handle, "set_sizes"):
                handle.set_sizes([26])
                handle.set_alpha(1.0)
        for text in legend.get_texts():
            text.set_path_effects(halo)
    if letter:
        add_panel_label(ax, letter, title, x_offset=-34.0)
    else:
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

    Panels **a**, **b**: modelled versus observed peak 1-minute sustained
    wind and peak 3-second gust, with the marine wind field drawn behind the
    land-surface result so the two can be read against the same observations,
    and the bias and RMSE of both in a small table. Panel **c**: bias, mean
    absolute error and root-mean-square error in m/s for both, with the
    published Reask Metryc US value marked, and with a flat-factor control
    beside them -- the marine wind times one round number -- because that, not
    the unreduced marine wind, is the bar a land-surface model has to clear.
    Panel **d**: the distribution of the error in the modelled wind
    *direction* at the time of the observed peak, with and without the inflow
    angle -- the independent check on the inflow-angle and sector
    convention, which no wind-speed statistic makes.

    Parameters
    ----------
    frame : pandas.DataFrame
        One row per station-storm, with ``observed_sustained_kt``,
        ``observed_gust_kt``, ``observed_gust_direction_deg``,
        ``model_direction_deg`` and the modelled columns
        ``model_<key>__sustained`` / ``model_<key>__gust`` for both keys below.
    title : str, optional
        Title of the figure header.
    subtitle : str, optional
        Second header line (data basis).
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
    from matplotlib.ticker import MultipleLocator

    from natcat.plotting.calibration import _halo, _journal_axes
    from natcat.plotting.style import add_panel_label

    observed_sustained = frame["observed_sustained_kt"].to_numpy(dtype=np.float64)
    observed_gust = frame["observed_gust_kt"].to_numpy(dtype=np.float64)
    series = {
        (model, measure): frame[f"model_{model}__{measure}"].to_numpy(dtype=np.float64)
        for model in (marine_key, land_key)
        for measure in ("sustained", "gust")
    }

    with style_context(theme):
        import matplotlib.pyplot as plt

        ink, muted = PALETTE["ink"], PALETTE["muted"]
        # The two scatter panels are square (equal aspect), so the top row is
        # given extra height and the figure kept narrow: otherwise each square
        # sits in a wide cell with a broad empty margin either side of it. No
        # layout engine runs, because the header and the panel labels overhang
        # their axes and would be paid for out of the panels' own width.
        fig, axes = plt.subplots(
            2, 2, figsize=(10.2, 10.2), gridspec_kw={"height_ratios": (1.25, 1.0)}
        )
        fig.subplots_adjust(
            left=0.075, right=0.985, top=0.895, bottom=0.075, wspace=0.20, hspace=0.30
        )
        _scatter_panel(
            axes[0, 0],
            observed_sustained,
            series[(marine_key, "sustained")],
            series[(land_key, "sustained")],
            title="Peak 1-min sustained wind (observed: peak 2-min mean)",
            key=True,
            letter="a",
        )
        _scatter_panel(
            axes[0, 1],
            observed_gust,
            series[(marine_key, "gust")],
            series[(land_key, "gust")],
            title="Peak 3-s gust (observed: 5-s gust \u00d7 1.048)",
            letter="b",
        )

        ax = axes[1, 0]
        _journal_axes(ax)
        entries = [
            (
                "Marine, sustained",
                _error_metrics(series[(marine_key, "sustained")], observed_sustained),
                muted,
                "//////",
            ),  # fmt: skip
            (
                f"Control: marine \u00d7 {flat_factor:.2f}, sustained",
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
                muted,
                "\\\\\\\\\\\\",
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
        width = 0.16
        handles = []
        for offset, (label, values, color, hatch) in enumerate(entries):
            heights = [values[name] for name in names]
            # Hatched bars are outlined, so the hatch reads on either ground.
            bars = ax.bar(
                x + (offset - 2.0) * width, heights, width * 0.88, label=label,
                facecolor="none" if hatch else color, hatch=hatch, edgecolor=color,
                lw=0.8, zorder=3,
            )  # fmt: skip
            handles.append(bars)
            for name, bar, height in zip(names, bars, heights, strict=True):
                # A value label that would sit on the published-RMSE rule (drawn
                # over the gust RMSE bars) goes just above the rule instead.
                anchor = height
                if name == "rmse" and "gust" in label and 0 <= REASK_US["rmse_ms"] - height < 0.9:
                    anchor = REASK_US["rmse_ms"]
                ax.annotate(
                    f"{height:.1f}",
                    (bar.get_x() + bar.get_width() / 2, anchor),
                    xytext=(0, 2.5 if height >= 0 else -2.5),
                    textcoords="offset points", ha="center",
                    va="bottom" if height >= 0 else "top", fontsize=6.8, color=ink,
                    path_effects=_halo(), zorder=6,
                )  # fmt: skip
        ax.axhline(0.0, color=PALETTE["spine"], lw=0.8, zorder=4)
        # The published value is a gust RMSE: the rule spans only the two gust
        # bars of the RMSE group, the only bars it can be compared with.
        rmse_group = names.index("rmse")
        gust_offsets = [i for i, entry in enumerate(entries) if "gust" in entry[0]]
        ax.hlines(
            REASK_US["rmse_ms"],
            rmse_group + (min(gust_offsets) - 2.0) * width - 0.5 * width,
            rmse_group + (max(gust_offsets) - 2.0) * width + 0.5 * width,
            color=PALETTE["red"], lw=1.2, ls=(0, (1.5, 1.5)), zorder=5,
        )  # fmt: skip
        handles.append(
            Line2D([], [], color=PALETTE["red"], lw=1.0, ls=(0, (1.5, 1.5)),
                   label=f"Reask Metryc US gust RMSE, {REASK_US['rmse_ms']:.2f} m/s")
        )  # fmt: skip
        ax.set_xticks(x, ("Bias", "Mean absolute error", "Root-mean-square error"))
        ax.tick_params(axis="x", length=0)
        ax.set_ylabel("Error against station winds (m/s)")
        ax.yaxis.set_minor_locator(MultipleLocator(1))
        low = min(min(v[1][n] for n in names) for v in entries)
        high = max(max(v[1][n] for n in names) for v in entries)
        ax.set_ylim(min(-2.0, low - 1.0), high * 1.55)
        ax.legend(
            handles=handles, fontsize=7.2, ncols=2, loc="upper left", handlelength=1.5,
            handletextpad=0.5, labelspacing=0.45, columnspacing=1.2, borderaxespad=0.2,
            labelcolor=ink,
        )  # fmt: skip
        n_sustained = _error_metrics(series[(land_key, "sustained")], observed_sustained)["n"]
        n_gust = _error_metrics(series[(land_key, "gust")], observed_gust)["n"]
        add_panel_label(
            ax, "c", f"Error statistics (n = {n_sustained:,} sustained, {n_gust:,} gust)",
            x_offset=-34.0,
        )  # fmt: skip

        ax = axes[1, 1]
        _journal_axes(ax)
        observed_direction = frame["observed_gust_direction_deg"].to_numpy(dtype=np.float64)
        errors = {
            "With inflow angle 22.6\u00b0": (
                _direction_error(frame["model_direction_deg"], observed_direction),
                PALETTE["accent"],
            ),
            "No inflow angle": (
                _direction_error(frame["model_direction_no_inflow_deg"], observed_direction),
                muted,
            ),
        }
        bins = np.arange(-180.0, 181.0, 10.0)
        peak = 0
        medians: list[tuple[float, str]] = []
        for label, (error, color) in errors.items():
            finite = error[np.isfinite(error)]
            if finite.size == 0:
                continue
            median = float(np.median(finite))
            counts, _, _ = ax.hist(
                finite, bins=bins, histtype="step", lw=1.5, color=color,
                label=f"{label}: median {median:+.0f}\u00b0 (n = {finite.size:,})", zorder=4,
            )  # fmt: skip
            peak = max(peak, int(counts.max()))
            medians.append((median, color))
        top = peak * 1.32 if peak else 1.0
        # The reference rules stop just above the histogram, below the key.
        for median, color in medians:
            ax.axvline(median, ymax=1.04 * peak / top, color=color, lw=0.9, ls=(0, (3, 2)),
                       zorder=3)  # fmt: skip
        ax.axvline(0.0, ymax=1.04 * peak / top if peak else 1.0, color=PALETTE["spine"],
                   lw=0.8, zorder=3)  # fmt: skip
        ax.set_xlim(-180, 180)
        ax.set_xticks(np.arange(-180, 181, 90))
        ax.xaxis.set_minor_locator(MultipleLocator(30))
        ax.set_xlabel("Modelled minus observed direction at the peak (\u00b0)")
        ax.set_ylabel("Station-storm pairs per 10\u00b0")
        ax.set_ylim(0, top)
        ax.legend(
            fontsize=7.2, loc="upper left", handlelength=1.5, labelspacing=0.45,
            borderaxespad=0.2, labelcolor=ink,
        )  # fmt: skip
        add_panel_label(ax, "d", "Wind-direction error at the observed gust peak",
                        x_offset=-34.0)  # fmt: skip

        if title:
            add_header(
                axes[0, 0],
                title,
                subtitle or "Modelled at the station, against the observed peak of the same storm",
                pad=44.0,
                x_offset=-34.0,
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
            fig.subplots_adjust(left=0.07, right=0.98, top=0.88, bottom=0.14)
        else:
            fig = ax.figure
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
        wind = "1-min sustained wind" if measure == "sustained_1min" else "3-s gust"
        bar = _slim_colorbar(
            fig,
            ax,
            mesh,
            f"Site coefficient, over-land / over-water {wind} (dimensionless)",
            rect=(0.0, -0.105, 0.52, 0.020),
            extend="max" if vmax < 1.0 else "neither",
        )
        bar.ax.annotate(
            "1.00 = open water, wind unchanged",
            xy=(1.0, 0.5), xycoords="axes fraction", xytext=(16, 0),
            textcoords="offset points", ha="left", va="center", fontsize=7.5,
            color=PALETTE["muted"],
        )  # fmt: skip
        # Bottom left: open water, where the field is uniform.
        _map_scale_bar(ax, loc=(0.04, 0.04), ha="left", fraction=0.2)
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
        # Narrow panels: the type is set in points, so at the width a README or a
        # docs column shows the figure (~900 px) small panels keep it legible.
        fig = plt.figure(figsize=(0.35 + 3.0 * n, 4.55))
        try:
            import cartopy.crs as ccrs

            projection = {"projection": ccrs.PlateCarree()}
        except ImportError:  # pragma: no cover - exercised only without cartopy
            projection = {}
        axes = np.array([fig.add_subplot(1, n, i + 1, **projection) for i in range(n)])
        fig.subplots_adjust(left=0.06, right=0.995, top=0.835, bottom=0.17, wspace=0.07)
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
            add_panel_label(ax, "abcdefghijklmnopqrstuvwxyz"[i % 26], name)
        _map_scale_bar(axes[0], loc=(0.95, 0.05), fraction=0.3)
        # The shared scale spans the first two panels, under the longitude labels,
        # at a fixed place rather than floating under one panel.
        fig.canvas.draw()
        first, second = axes[0].get_position(), axes[min(1, n - 1)].get_position()
        width = (second.x1 - first.x0) / first.width if n > 1 else 0.9
        bar = _slim_colorbar(fig, axes[0], mesh, label, rect=(0.0, -0.20, width, 0.03))
        bar.ax.tick_params(labelsize=8.5)
        bar.ax.title.set_fontsize(9.0)
        if title:
            add_header(
                axes[0],
                title,
                subtitle or "Peak wind over the whole storm, one shared colour scale",
                pad=26.0,
                subtitle_size=9.0,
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

        # Narrow panels, as in plot_wind_field_panels: the type is set in points,
        # so at the ~900 px a README or docs column gives the figure it stays legible.
        fig = plt.figure(figsize=(9.4, 4.3))
        try:
            import cartopy.crs as ccrs

            projection = {"projection": ccrs.PlateCarree()}
        except ImportError:  # pragma: no cover - exercised only without cartopy
            projection = {}
        axes = np.array([fig.add_subplot(1, 3, i + 1, **projection) for i in range(3)])
        fig.subplots_adjust(left=0.06, right=0.995, top=0.80, bottom=0.2, wspace=0.07)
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
        fig.canvas.draw()  # the map panels take their final (equal-aspect) size here
        panel_in = axes[0].get_window_extent().width / fig.dpi
        points_per_degree = 72.0 * panel_in / (lon_max - lon_min)
        size = (1.12 * spacing * points_per_degree * aspect) ** 2
        marker = {"s": size, "marker": "s", "linewidths": 0.0, "rasterized": True, "zorder": 3}
        if crs is not None:
            marker["transform"] = crs.PlateCarree()

        for letter, ax, (name, values) in zip("ab", axes[:2], ratios.items(), strict=True):
            shown = values > 1e-3
            ax.scatter(lon, lat, color=tile_ground, **marker)
            damage = ax.scatter(
                lon[shown], lat[shown], c=values[shown], cmap=damage_colormap(theme),
                vmin=0.0, vmax=top, **marker,
            )  # fmt: skip
            add_panel_label(ax, letter, name)
        _slim_colorbar(
            fig, axes[0], damage, "Damage ratio (loss / total insured value)",
            rect=(0.0, -0.21, 1.6, 0.03), extend="max",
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
        add_panel_label(axes[2], "c", "Ratio of the two damage ratios, b / a")
        ticks = [1.0 / max_fold, 0.5, 1.0, 2.0, max_fold]
        ratio_bar = _slim_colorbar(
            fig, axes[2], change, "Damage ratio over land / damage ratio over water",
            rect=(0.0, -0.21, 0.9, 0.03), extend="both", ticks=ticks,
        )  # fmt: skip
        ratio_bar.ax.set_xticklabels([f"{tick:g}×" for tick in ticks])
        ratio_bar.ax.minorticks_off()

        if track is not None:
            for ax in axes:
                _draw_track_line(ax, track, crs)
        _map_scale_bar(axes[0], loc=(0.05, 0.05), ha="left", fraction=0.3)
        if title:
            add_header(
                axes[0],
                title,
                subtitle
                or "Modelled damage ratio per exposure tile, each basis on its own "
                "calibrated curve",
                pad=26.0,
                subtitle_size=9.0,
            )
    return fig, axes


def plot_site_wind_reduction(
    marine: Sequence[float],
    sustained: Sequence[float],
    gust: Sequence[float] | None = None,
    *,
    wind_range: tuple[float, float] = (20.0, 145.0),
    ratio_range: tuple[float, float] = (0.5, 1.0),
    title: str | None = "Land surface at the sites",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Over-land against marine peak wind at a set of sites, and their ratio.

    Panel **a**: peak over-land 1-minute sustained wind (and 3-second gust, if
    given) against the peak marine 1-minute sustained wind at each site, with
    the 1:1 line. Panel **b**: histogram of the over-land / marine sustained
    ratio across the sites, with its median marked.

    Parameters
    ----------
    marine, sustained : array_like
        ``(N,)`` peak marine and over-land 1-minute sustained wind per site, in
        knots, e.g. from :meth:`TropicalCycloneHazard.compute_intensity
        <natcat.hazards.TropicalCycloneHazard.compute_intensity>` without and
        with ``land_surface=``.
    gust : array_like, optional
        ``(N,)`` peak over-land 3-second gust per site, in knots.
    wind_range : tuple of float, default (20, 145)
        Range of both wind axes of panel **a**, in knots.
    ratio_range : tuple of float, default (0.5, 1.0)
        Range of the ratio axis of panel **b**, split into 20 bins.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line; defaults to the number of sites.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.

    Examples
    --------
    >>> import numpy as np
    >>> fig, axes = plot_site_wind_reduction(np.array([80.0, 100.0]), np.array([50.0, 70.0]))
    >>> axes.shape
    (2,)
    """
    from natcat.plotting.style import journal_axes

    marine = np.asarray(marine, dtype=np.float64)
    sustained = np.asarray(sustained, dtype=np.float64)
    ratio = sustained / marine
    median = float(np.median(ratio))

    with style_context(theme):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.3),
                                 gridspec_kw={"wspace": 0.3, "width_ratios": [1.2, 1]})  # fmt: skip
        a, b = axes
        a.plot(wind_range, wind_range, color=PALETTE["grid"], lw=1, zorder=0)
        a.text(wind_range[1] - 2.0, wind_range[1] - 2.0, "1:1", color=PALETTE["muted"],
               fontsize=7.5, ha="right", va="top")  # fmt: skip
        if gust is not None:
            a.scatter(marine, np.asarray(gust, dtype=np.float64), s=30,
                      color=PALETTE["accent_orange"], edgecolor=PALETTE["surface"], lw=0.6,
                      label="Over-land 3-s gust", zorder=3)  # fmt: skip
        a.scatter(marine, sustained, s=30, color=PALETTE["accent"], edgecolor=PALETTE["surface"],
                  lw=0.6, label="Over-land 1-min sustained", zorder=3)  # fmt: skip
        journal_axes(a, grid="y")
        a.set_xlim(*wind_range)
        a.set_ylim(*wind_range)
        a.set_xlabel("Peak marine 1-min sustained wind at the site (kt)")
        a.set_ylabel("Peak over-land wind at the site (kt)")
        a.legend(loc="upper left", frameon=False, fontsize=8)
        add_panel_label(a, "a", "Wind at each site")

        b.hist(ratio, bins=np.linspace(ratio_range[0], ratio_range[1], 21),
               color=PALETTE["accent"], edgecolor=PALETTE["surface"], lw=0.6)  # fmt: skip
        b.axvline(median, color=PALETTE["ink"], lw=1.2, ls="--")
        b.text(median + 0.024 * (ratio_range[1] - ratio_range[0]), b.get_ylim()[1] * 0.78,
               f"median {median:.2f}", fontsize=8, color=PALETTE["ink"])  # fmt: skip
        journal_axes(b, grid="y")
        b.set_xlim(*ratio_range)
        b.set_xlabel("Over-land / marine sustained wind (–)")
        b.set_ylabel("Number of sites")
        add_panel_label(b, "b", "Reduction factor across sites")

        if title:
            add_header(a, title, subtitle or f"{marine.size} sites", pad=26.0)
    return fig, axes
