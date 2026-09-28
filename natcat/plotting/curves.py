"""Non-map figures: wind profiles, vulnerability, RMW heuristic, loss curves.

These functions only depend on numpy/pandas/matplotlib/scipy (no cartopy),
so they are safe to import and call eagerly.

Every function here draws in the natcat journal chart style (see
:mod:`natcat.plotting.style`): a descriptive two-level header (what is plotted;
data basis, sample size and units), journal axes with outward ticks and light
horizontal rules, panel letters on multi-panel figures, an unboxed key with
text in the ink colours, and uncertainty drawn where the data carries it. Each
takes ``theme=`` (``None`` uses :func:`~natcat.plotting.style.default_theme`)
and reads its colours from the active :data:`~natcat.plotting.style.PALETTE`,
so the same call renders correctly on a light or a dark ground.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from natcat.plotting.style import (
    PALETTE,
    SAFFIR_SIMPSON,
    SAFFIR_SIMPSON_COLORS,
    SAFFIR_SIMPSON_ORDER,
    add_header,
    add_panel_label,
    default_theme,
    figure_theme,
    format_currency_axis,
    journal_axes,
    log_ticks,
    style_context,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

__all__ = [
    "plot_annual_loss_distribution",
    "plot_curve_library",
    "plot_ep_curve",
    "plot_land_decay",
    "plot_rmw_heuristic",
    "plot_vulnerability",
    "plot_wind_profile",
]

_KT_TO_MS = 0.514444
_C5_PLOT_CEILING = 200.0

#: (upper bound of vmax class in kt, RMW in nm) per the RMW heuristic in the spec.
_RMW_HEURISTIC_STEPS: tuple[tuple[float, float], ...] = (
    (35.0, 80.0),
    (64.0, 60.0),
    (96.0, 40.0),
    (137.0, 25.0),
    (_C5_PLOT_CEILING, 15.0),
)

#: Series colour roles, in the order categorical series are assigned.
_SERIES_ROLES: tuple[str, ...] = ("accent", "accent_orange", "purple", "green", "red")


# -- house-style helpers ---------------------------------------------------


def _resolve_theme(theme: str | None, ax=None) -> str:
    """Theme to draw in: the explicit one, the given axes' one, or the chart default."""
    if theme is not None:
        return theme
    if ax is not None:
        axes = np.atleast_1d(np.asarray(ax, dtype=object)).ravel()
        if axes.size:
            return figure_theme(axes[0].figure)
    return default_theme("chart")


def _series_colours(n: int) -> list[str]:
    """``n`` categorical series colours from the active palette."""
    return [PALETTE[_SERIES_ROLES[i % len(_SERIES_ROLES)]] for i in range(n)]


def _sequential_colours(n: int, role: str = "accent") -> list[str]:
    """``n`` steps of one hue, from low to high contrast against the ground.

    Blends the palette's ``role`` colour towards the figure ground at the low
    end and towards the ink colour at the high end, so the ramp keeps its
    direction (faint to prominent) on both a light and a dark ground.
    """
    from matplotlib.colors import to_hex, to_rgb

    base = np.asarray(to_rgb(PALETTE[role]))
    ground = np.asarray(to_rgb(PALETTE["surface"]))
    ink = np.asarray(to_rgb(PALETTE["ink"]))
    if n == 1:
        return [to_hex(base)]
    out = []
    for i in range(n):
        t = i / (n - 1)
        if t <= 0.5:
            mix = 2.0 * (0.5 - t) * 0.42  # 0.42 towards the ground at the low end
            rgb = base * (1.0 - mix) + ground * mix
        else:
            mix = 2.0 * (t - 0.5) * 0.52  # 0.52 towards the ink at the high end
            rgb = base * (1.0 - mix) + ink * mix
        out.append(to_hex(np.clip(rgb, 0.0, 1.0)))
    return out


def _coords(ax: Axes, kind: str):
    """Transform and ``xycoords`` string for ``"data"``, ``"axes"`` or ``"blend"``."""
    if kind == "data":
        return ax.transData, "data"
    if kind == "axes":
        return ax.transAxes, "axes fraction"
    if kind == "blend":  # x in data units, y in axes fraction
        return ax.get_xaxis_transform(), ax.get_xaxis_transform()
    raise ValueError(f"coords must be 'data', 'axes' or 'blend', got {kind!r}")


def _journal_frame(ax: Axes, *, grid: str = "y") -> None:
    """Journal axes (see :func:`natcat.plotting.style.journal_axes`)."""
    journal_axes(ax, grid=grid)


def _chip(ax: Axes, xy, colour: str, *, dx: float = 0.0, dy: float = 0.0,
          coords: str = "data", size: float = 5.0, marker: str = "s",
          zorder: float = 9.0) -> None:  # fmt: skip
    """Draw a small colour chip at ``xy``, offset by ``(dx, dy)`` points."""
    from matplotlib.transforms import offset_copy

    base, _ = _coords(ax, coords)
    transform = offset_copy(base, fig=ax.figure, x=dx, y=dy, units="points")
    ax.plot(
        [xy[0]],
        [xy[1]],
        marker=marker,
        markersize=size,
        markeredgecolor="none",
        color=colour,
        linestyle="none",
        transform=transform,
        clip_on=False,
        zorder=zorder,
    )


def _legend(ax: Axes, *, loc: str = "upper right", title: str | None = None,
            fontsize: float = 7.5, handles=None, labels=None,
            bbox=None):  # fmt: skip
    """An unboxed key: short colour handles, captions in the ink colour.

    Returns the :class:`matplotlib.legend.Legend`, so a second key can be hung
    below the first.
    """
    legend = ax.legend(
        handles=handles,
        labels=labels,
        loc=loc,
        bbox_to_anchor=bbox,
        frameon=False,
        fontsize=fontsize,
        labelcolor=PALETTE["ink"],
        handlelength=2.0,
        handletextpad=0.6,
        labelspacing=0.45,
        borderaxespad=0.3,
        title=title,
        alignment="left",
    )
    if title:
        legend.get_title().set_color(PALETTE["muted"])
        legend.get_title().set_fontsize(fontsize)
    return legend


def _category_rail(ax: Axes, x_max: float, *, y: float = 0.945, height: float = 0.022) -> None:
    """A quiet Saffir-Simpson colour rail along the top of the plot area.

    Replaces full-height category shading: the thresholds stay readable but the
    data keeps the plot area to itself, on either ground.
    """
    from matplotlib.patches import Rectangle

    transform = ax.get_xaxis_transform()
    for category in SAFFIR_SIMPSON_ORDER:
        low, high = SAFFIR_SIMPSON[category]
        high_plot = min(high, x_max)
        if low >= x_max:
            continue
        ax.add_patch(
            Rectangle(
                (low, y),
                high_plot - low,
                height,
                transform=transform,
                facecolor=SAFFIR_SIMPSON_COLORS[category],
                edgecolor=PALETTE["surface"],
                linewidth=0.9,
                alpha=0.9,
                zorder=5,
                clip_on=False,
            )
        )
        ax.annotate(
            category,
            xy=((low + high_plot) / 2, y - 0.012),
            xycoords=transform,
            ha="center",
            va="top",
            fontsize=7.0,
            color=PALETTE["muted"],
            annotation_clip=False,
            zorder=5,
        )


def _safe_reciprocal(x: np.ndarray) -> np.ndarray:
    """Reciprocal that maps 0 to inf without raising a divide-by-zero warning.

    Used for the probability <-> return-period secondary axis transform,
    which matplotlib probes at axis limits that may include 0.
    """
    with np.errstate(divide="ignore"):
        return np.divide(1.0, np.asarray(x, dtype=float))


def _rankine_profile(radius_nm: np.ndarray, vmax: float, rmw: float, exponent: float) -> np.ndarray:
    """Evaluate the (modified) Rankine vortex wind profile v(r)."""
    r = np.asarray(radius_nm, dtype=float)
    safe_r = np.where(r <= 0, np.nan, r)
    v = np.where(r < rmw, vmax * r / rmw, vmax * (rmw / safe_r) ** exponent)
    return np.where(r == 0, 0.0, v)


def _usd(value: float) -> str:
    """Compact dollar amount to three significant figures: 5.31e9 -> '$5.31B'."""
    for scale, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= scale:
            scaled = value / scale
            digits = 2 if abs(scaled) < 10 else 1 if abs(scaled) < 100 else 0
            return f"${scaled:.{digits}f}{suffix}"
    return f"${value:,.0f}"


# -- figures ---------------------------------------------------------------


def plot_wind_profile(
    vmax: float = 120.0,
    rmw: float = 20.0,
    exponents: tuple[float | None, ...] = (None, 0.5, 1.0, 2.0),
    *,
    translation_speed: float = 15.0,
    asymmetry_factor: float = 0.35,
    ax: Axes | None = None,
    title: str | None = "Modified Rankine wind profile and motion asymmetry",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Plot the Rankine wind profile and the motion-asymmetry effect.

    Panel **a** shows ``v(r)`` for ``r`` in 0-300 nm for each decay exponent,
    with a key naming each exponent. Panel **b** shows how translation speed
    skews the wind at the radius of maximum wind between the right and left
    side of the track (asymmetry).

    Parameters
    ----------
    vmax : float, default 120.0
        Maximum sustained wind speed (kt).
    rmw : float, default 20.0
        Radius of maximum wind (nm).
    exponents : tuple[float or None, ...], default (None, 0.5, 1.0, 2.0)
        Rankine decay exponents to compare. ``None`` is natcat's default, the
        intensity-dependent exponent fitted to observed wind radii; 0.5 was
        the loss-tuned default of natcat 0.1, 1.0 is the classical Rankine
        vortex and 2.0 the original behaviour.
    translation_speed : float, default 15.0
        Storm translation speed (kt) used in the asymmetry panel.
    asymmetry_factor : float, default 0.35
        Asymmetry scaling factor (see ``natcat.hazards.wind_field.motion_asymmetry``).
        The symmetric wind is ``vmax`` less this share of the translation
        speed, so the peak right of the track equals ``vmax``.
    ax : array-like of matplotlib.axes.Axes, optional
        Two existing axes ``[left, right]`` to draw on. A new 1x2 figure is
        created when omitted.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to the storm parameters of the panels.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and an array of the two axes.

    Examples
    --------
    >>> fig, axes = plot_wind_profile()
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.ticker import MaxNLocator

        from natcat.hazards.wind_field import intensity_decay_exponent, symmetric_vmax

        if ax is None:
            fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.3))
            fig.subplots_adjust(left=0.07, right=0.985, top=0.78, bottom=0.15, wspace=0.26)
        else:
            axes = np.atleast_1d(ax)
            fig = axes[0].figure
        for panel in axes:
            _journal_frame(panel)
        ink, muted = PALETTE["ink"], PALETTE["muted"]

        # -- a: radial profile -------------------------------------------------
        radius = np.linspace(0, 300, 600)
        colours = _series_colours(len(exponents))
        handles = []
        for exponent, colour in zip(exponents, colours, strict=False):
            if exponent is None:
                value = float(intensity_decay_exponent(vmax))
                caption = f"n = {value:.2f}, intensity-dependent (default)"
            else:
                value = float(exponent)
                note = {0.5: ", natcat 0.1", 1.0: ", classical Rankine"}.get(value, "")
                caption = f"n = {value:.1f}{note}"
            width = 2.0 if exponent is None else 1.5
            axes[0].plot(radius, _rankine_profile(radius, vmax, rmw, value), color=colour,
                         linewidth=width, zorder=4 if exponent is None else 3)  # fmt: skip
            handles.append(Line2D([], [], color=colour, linewidth=width, label=caption))

        top = float(np.nanmax(_rankine_profile(radius, vmax, rmw, 0.5)))
        axes[0].set_xlim(0, 300)
        axes[0].set_ylim(0, max(vmax, top) * 1.08)
        axes[0].axvline(rmw, color=muted, linestyle=(0, (3, 2.5)), linewidth=0.8, zorder=2)
        axes[0].annotate(
            f"RMW = {rmw:g} nm", xy=(rmw, 0.03), xycoords=axes[0].get_xaxis_transform(),
            xytext=(5, 0), textcoords="offset points", fontsize=7.5, color=muted, va="bottom",
        )  # fmt: skip
        _legend(axes[0], loc="upper right", title="Decay exponent outside the RMW", handles=handles)
        axes[0].set_xlabel("Radius from the storm centre, r (nm)")
        axes[0].set_ylabel("1-min sustained wind, v (kt)")
        add_panel_label(axes[0], "a", "Radial profile", x_offset=-30.0)

        # -- b: motion asymmetry at the RMW -------------------------------------
        bearing = np.linspace(-180, 180, 361)
        delta = ((bearing + 180) % 360) - 180
        asymmetry = asymmetry_factor * translation_speed * np.sin(np.deg2rad(delta))
        symmetric_wind = float(symmetric_vmax(vmax, translation_speed, asymmetry_factor))
        total_wind = symmetric_wind + asymmetry
        span = float(total_wind.max() - total_wind.min())
        axes[1].set_ylim(total_wind.min() - 0.35 * span, total_wind.max() + 0.35 * span)
        axes[1].axhline(symmetric_wind, color=muted, linestyle=(0, (3, 2.5)), linewidth=0.8)
        colour = PALETTE["accent"]
        axes[1].plot(bearing, total_wind, color=colour, linewidth=2.0, zorder=4)
        for side, sign in (("right of track", 1.0), ("left of track", -1.0)):
            axes[1].annotate(side, xy=(90.0 * sign, 0.03), xycoords=axes[1].get_xaxis_transform(),
                             ha="center", va="bottom", fontsize=7.5, color=muted)  # fmt: skip
        axes[1].annotate(
            f"Symmetric component, {symmetric_wind:.1f} kt", xy=(-180.0, symmetric_wind),
            xytext=(5, 4), textcoords="offset points", fontsize=7.5, color=muted,
            ha="left", va="bottom",
        )  # fmt: skip
        peak = float(total_wind.max())
        axes[1].plot([90.0], [peak], "o", ms=5.0, color=colour, mec=PALETTE["surface"], mew=0.9,
                     zorder=5)  # fmt: skip
        axes[1].annotate(
            f"{peak:.0f} kt = vmax", xy=(90.0, peak), xytext=(0, 7), textcoords="offset points",
            fontsize=8.0, color=ink, ha="center", va="bottom",
        )  # fmt: skip
        trough = float(total_wind.min())
        axes[1].annotate(
            f"{trough:.1f} kt", xy=(-90.0, trough), xytext=(0, -7), textcoords="offset points",
            fontsize=8.0, color=ink, ha="center", va="top",
        )  # fmt: skip
        axes[1].set_xlim(-180, 180)
        axes[1].set_xticks([-180, -90, 0, 90, 180])
        axes[1].yaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10], integer=True))
        axes[1].set_xlabel("Bearing relative to the storm heading (°)")
        axes[1].set_ylabel("1-min sustained wind at the RMW (kt)")
        add_panel_label(axes[1], "b", f"Motion asymmetry, translation {translation_speed:g} kt",
                        x_offset=-30.0)  # fmt: skip

        if title:
            if subtitle is None:
                subtitle = (
                    f"vmax {vmax:g} kt, RMW {rmw:g} nm, translation speed {translation_speed:g} "
                    f"kt, asymmetry factor {asymmetry_factor:g} · v = vmax (RMW / r)ⁿ outside "
                    "the RMW"
                )
            add_header(axes[0], title, subtitle, pad=26.0, x_offset=-30.0)
    return fig, axes


def plot_vulnerability(
    vulnerability=None,
    *,
    ax: Axes | None = None,
    construction_types: list[str] | None = None,
    wind_range: tuple[float, float] = (0.0, 180.0),
    title: str | None = "Wind damage ratio by construction type",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot damage ratio vs. wind speed per construction type.

    One curve per construction type with a key; the half-damage wind of each
    curve is marked. The Saffir-Simpson categories run along the top of the
    plot area and a secondary axis gives the same wind speed in m/s.

    Parameters
    ----------
    vulnerability : object, optional
        Object exposing ``damage_ratio(intensity, construction_types=None)``
        and (ideally) a ``CONSTRUCTION_PARAMS`` mapping of construction type
        name to parameters, e.g. ``natcat.vulnerability.WindVulnerability()``.
        Defaults to a fresh ``WindVulnerability`` instance when omitted.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on.
    construction_types : list[str], optional
        Construction types to plot; defaults to the keys of
        ``vulnerability.CONSTRUCTION_PARAMS``.
    wind_range : tuple[float, float], default (0.0, 180.0)
        Wind speed range (kt) to evaluate.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to naming the quantity and the scale.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_vulnerability()  # doctest: +SKIP
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D

        if vulnerability is None:
            from natcat.vulnerability import WindVulnerability

            vulnerability = WindVulnerability()

        params = getattr(vulnerability, "CONSTRUCTION_PARAMS", {})
        types = construction_types or list(params.keys()) or ["default"]

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.8, 4.4))
            fig.subplots_adjust(left=0.085, right=0.965, top=0.72, bottom=0.14)
        else:
            fig = ax.figure
        _journal_frame(ax)

        wind = np.linspace(wind_range[0], wind_range[1], 400)
        colours = _series_colours(len(types))
        handles = []
        for construction, colour in zip(types, colours, strict=False):
            damage_ratio = np.asarray(
                vulnerability.damage_ratio(wind, construction_types=[construction] * len(wind))
            )
            ax.plot(wind, damage_ratio, color=colour, linewidth=2.0, zorder=4)
            above = np.flatnonzero(damage_ratio >= 0.5)
            label = str(construction)
            if above.size and above[0] > 0:
                # Wind of half damage, interpolated between the two bracketing samples.
                i = above[0]
                half = float(np.interp(0.5, damage_ratio[i - 1 : i + 1], wind[i - 1 : i + 1]))
                ax.plot([half], [0.5], "o", ms=5.0, color=colour, mec=PALETTE["surface"],
                        mew=0.9, zorder=5)  # fmt: skip
                label = f"{construction}, half damage at {half:.0f} kt"
            handles.append(Line2D([], [], color=colour, linewidth=2.0, marker="o", ms=4.5,
                                  mec=PALETTE["surface"], mew=0.8, label=label))  # fmt: skip

        ax.axhline(0.5, color=PALETTE["muted"], linewidth=0.7, linestyle=(0, (3, 2.5)), zorder=2)
        ax.set_xlim(wind_range)
        ax.set_ylim(0, 1.14)
        ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
        _category_rail(ax, wind_range[1], y=0.94)
        ax.set_xlabel("1-min sustained wind speed (kt)")
        ax.set_ylabel("Damage ratio (loss / exposed value)")
        _legend(ax, loc="upper left", bbox=(0.0, 0.84), title="Construction type",
                handles=handles)  # fmt: skip

        secax = ax.secondary_xaxis(
            "top", functions=(lambda kt: kt * _KT_TO_MS, lambda ms: ms / _KT_TO_MS)
        )
        secax.spines["top"].set_visible(True)
        secax.spines["top"].set_color(PALETTE["spine"])
        secax.spines["top"].set_linewidth(0.7)
        secax.tick_params(
            axis="x",
            which="both",
            direction="out",
            colors=PALETTE["spine"],
            labelcolor=PALETTE["muted"],
            labelsize=8,
            length=3.5,
            width=0.7,
        )
        secax.set_xlabel("1-min sustained wind speed (m/s)", color=PALETTE["ink"], labelpad=5)

        if title:
            if subtitle is None:
                subtitle = (
                    "Mean damage ratio against 1-min sustained wind · Saffir-Simpson "
                    "categories along the top"
                )
            add_header(ax, title, subtitle, pad=42.0, x_offset=-30.0)
    return fig, ax


#: Default series of :func:`plot_curve_library`: (curve id, label, colour role, line style).
_LIBRARY_BUILDING_CURVES: tuple[tuple[str, str, str, str], ...] = (
    ("wtc.building.RES", "Residential, light frame", "accent", "-"),
    ("wtc.building.COM", "Commercial, engineered", "accent_orange", "-"),
    ("wtc.building.IND", "Industrial, metal building", "green", "-"),
    ("wtc.building.DC.envelope", "Data-centre envelope", "purple", "-"),
    ("wtc.me.DC.yard", "Data-centre M&E yard", "red", "--"),
)


def plot_curve_library(
    library=None,
    *,
    curves: Sequence[tuple[str, str, str, str]] | None = None,
    fallback: str | None = "wtc.fallback.UNK",
    wind_range: tuple[float, float] = (40.0, 170.0),
    ax: Axes | None = None,
    title: str | None = "Building damage curves in the curve library",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Mean damage ratio of curve-library wind curves against wind.

    One line per curve, with the Saffir-Simpson hurricane thresholds marked and
    the calibrated aggregate fallback drawn dotted for comparison.

    Parameters
    ----------
    library : natcat.vulnerability.CurveLibrary, optional
        The library; ``None`` loads the packaged one.
    curves : sequence of tuple, optional
        ``(curve id, label, colour role, line style)`` per line, the colour role
        a :data:`~natcat.plotting.style.PALETTE` key. Defaults to the building
        curves of the four model classes and the data-centre M&E yard.
    fallback : str or None, default "wtc.fallback.UNK"
        Id of an aggregate curve to add dotted, evaluated at a 10 M location
        value; ``None`` leaves it out.
    wind_range : tuple of float, default (40, 170)
        Wind range in knots.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line; defaults to the library version.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_curve_library()
    >>> len(ax.get_legend().get_texts())
    6
    """
    if library is None:
        from natcat.vulnerability import CurveLibrary

        library = CurveLibrary.load()
    series = list(curves) if curves is not None else list(_LIBRARY_BUILDING_CURVES)
    wind = np.linspace(wind_range[0], wind_range[1], 261)

    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.6, 4.4))
        else:
            fig = ax.figure
        for curve_id, label, role, style in series:
            damage_ratio = np.asarray(library.get_by_id(curve_id).mdr(wind))
            ax.plot(wind, damage_ratio, color=PALETTE[role], lw=2.0, ls=style, label=label)
        if fallback is not None:
            damage_ratio = np.asarray(
                library.get_by_id(fallback).mdr(wind, tiv=np.full(wind.size, 1e7))
            )
            ax.plot(wind, damage_ratio, color=PALETTE["muted"], lw=1.6, ls=":",
                    label="Fallback: calibrated Emanuel (2011)")  # fmt: skip
        _journal_frame(ax)
        ax.set_xlim(*wind_range)
        ax.set_ylim(0, 1)
        ax.set_xlabel("1-min sustained wind at 10 m (kt)")
        ax.set_ylabel("Mean damage ratio (–)")
        for category in ("C1", "C2", "C3", "C4", "C5"):
            kt = SAFFIR_SIMPSON[category][0]
            if wind_range[0] < kt < wind_range[1]:
                ax.axvline(kt, color=PALETTE["grid"], lw=0.8, zorder=0)
                ax.text(kt + 1, 0.975, category, color=PALETTE["muted"], fontsize=7.5, va="top")
        ax.legend(loc="upper left", bbox_to_anchor=(0.0, 0.93), frameon=False, fontsize=8)

        if title:
            if subtitle is None:
                subtitle = (
                    f"Mean damage ratio by occupancy, curve library {library.version} · "
                    "Hazus-derived logistic forms"
                )
            add_header(ax, title, subtitle)
    return fig, ax


def plot_rmw_heuristic(
    ax: Axes | None = None,
    *,
    title: str | None = "Radius of maximum wind against intensity",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot the RMW relations used for fixes without an observed radius.

    The Willoughby et al. (2006) relation (default) is drawn for three
    latitudes against the legacy intensity-class step table.

    Parameters
    ----------
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to naming the two relations.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_rmw_heuristic()
    """
    from natcat.tracks.processing import willoughby_rmw

    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.8, 4.3))
            fig.subplots_adjust(left=0.085, right=0.975, top=0.79, bottom=0.14)
        else:
            fig = ax.figure
        _journal_frame(ax)

        latitudes = (15.0, 25.0, 35.0)
        colours = _sequential_colours(len(latitudes))
        winds = np.linspace(20.0, _C5_PLOT_CEILING, 200)
        handles = []
        for latitude, colour in zip(latitudes, colours, strict=False):
            ax.plot(winds, willoughby_rmw(winds, latitude), color=colour, linewidth=1.8, zorder=4)
            handles.append(
                Line2D(
                    [],
                    [],
                    color=colour,
                    lw=1.8,
                    label=f"Willoughby et al. (2006), {latitude:.0f}° N",
                )
            )

        edges = [0.0, *[edge for edge, _ in _RMW_HEURISTIC_STEPS]]
        values = [rmw for _, rmw in _RMW_HEURISTIC_STEPS]
        ax.step(
            edges[:-1] + [edges[-1]], values + [values[-1]], where="post",
            color=PALETTE["muted"], linewidth=1.3, linestyle=(0, (4, 2.5)), zorder=3,
        )  # fmt: skip
        handles = handles[::-1] + [
            Line2D(
                [],
                [],
                color=PALETTE["muted"],
                lw=1.3,
                ls=(0, (4, 2.5)),
                label="Legacy intensity-class step table",
            )  # fmt: skip
        ]

        ax.set_xlim(0, _C5_PLOT_CEILING)
        ax.set_ylim(0, 104)
        ax.set_yticks([0, 20, 40, 60, 80])
        _category_rail(ax, _C5_PLOT_CEILING, y=0.955)
        ax.set_xlabel("Maximum sustained wind, vmax (kt)")
        ax.set_ylabel("Radius of maximum wind, RMW (nm)")
        _legend(ax, loc="upper right", bbox=(1.0, 0.88), handles=handles)

        if title:
            if subtitle is None:
                subtitle = (
                    "Used for track fixes without an observed RMW · Willoughby et al. (2006) "
                    "eq. 7a at three latitudes, and the legacy step table"
                )
            add_header(ax, title, subtitle, pad=10.0, x_offset=-30.0)
    return fig, ax


def plot_annual_loss_distribution(
    annual_losses,
    *,
    ax: Axes | None = None,
    bins: int = 50,
    log_y: bool = True,
    show_aal: bool = True,
    title: str | None = "Distribution of simulated annual aggregate loss",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Histogram of simulated annual aggregate losses.

    Log-spaced bins on a logarithmic loss axis; years without loss cannot be
    placed on it and are counted in the subtitle. The average annual loss
    (AAL) is marked with its 95 % sampling interval (normal approximation,
    ``1.96`` standard errors of the mean over the simulated years).

    Parameters
    ----------
    annual_losses : array-like
        One aggregate loss per simulated year.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on.
    bins : int, default 50
        Histogram bin count.
    log_y : bool, default True
        Use a log-scaled y axis (recommended: annual loss distributions are
        heavily right-skewed).
    show_aal : bool, default True
        Mark the mean (AAL) and its 95 % sampling interval.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to the quantity, unit and sample size.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_annual_loss_distribution([1e8, 5e8, 2e9])
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch
        from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter, NullLocator

        losses = np.asarray(annual_losses, dtype=float)
        if ax is None:
            fig, ax = plt.subplots(figsize=(8.2, 4.3))
            fig.subplots_adjust(left=0.085, right=0.975, top=0.79, bottom=0.14)
        else:
            fig = ax.figure
        _journal_frame(ax)

        # Annual losses are heavy-tailed: log-spaced bins on a log axis keep the body
        # and the tail legible at the same time. Zero-loss years are reported in text.
        positive = losses[losses > 0]
        n_zero = int(losses.size - positive.size)
        colour = PALETTE["accent"]
        handles: list = []
        if positive.size:
            low = max(float(positive.min()), 1e3)
            high = float(positive.max())
            edges = np.logspace(np.log10(low), np.log10(high * 1.0001), bins + 1)
            ax.hist(positive, bins=edges, color=colour, alpha=0.85, edgecolor=PALETTE["surface"],
                    linewidth=0.5, zorder=3)  # fmt: skip
            ax.set_xscale("log")
            log_ticks(ax, "x")
            format_currency_axis(ax, axis="x")
            handles.append(
                Patch(
                    facecolor=colour,
                    alpha=0.85,
                    edgecolor="none",
                    label=f"Simulated years per bin ({positive.size:,} with loss)",
                )
            )
        if log_y:
            ax.set_yscale("log")
            ax.yaxis.set_major_locator(LogLocator(base=10.0, subs=(1.0, 2.0, 5.0), numticks=12))
            ax.yaxis.set_minor_locator(NullLocator())
            ax.yaxis.set_minor_formatter(NullFormatter())
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:,.0f}"))
        # Headroom above the tallest bar for the key.
        counts = max((patch.get_height() for patch in ax.patches), default=0.0)
        if counts > 0:
            ax.set_ylim(0.7 if log_y else 0.0, counts * (3.2 if log_y else 1.45))

        if show_aal and losses.size:
            aal = float(losses.mean())
            mark = PALETTE["accent_orange"]
            if losses.size > 1:
                half = 1.96 * float(np.std(losses, ddof=1) / np.sqrt(losses.size))
                if aal - half > 0:
                    ax.axvspan(aal - half, aal + half, color=mark, alpha=0.2, linewidth=0,
                               zorder=2)  # fmt: skip
                    handles.append(Patch(facecolor=mark, alpha=0.2, edgecolor="none",
                                         label=f"AAL 95% interval, {_usd(aal - half)}–"
                                         f"{_usd(aal + half)}".replace("$", r"\$")))  # fmt: skip
            ax.axvline(aal, color=mark, linewidth=1.6, zorder=5)
            handles.insert(1, Line2D([], [], color=mark, linewidth=1.6,
                                     label=f"Average annual loss (AAL), {_usd(aal)}"))  # fmt: skip
        if handles:
            _legend(ax, loc="upper left", handles=handles)

        ax.set_xlabel("Annual aggregate loss (USD)")
        ax.set_ylabel("Number of simulated years")

        if title:
            if subtitle is None:
                zero = f" · {n_zero:,} years with zero loss not shown" if n_zero else ""
                subtitle = (
                    f"Ground-up loss per simulated year, USD · n = {losses.size:,} years{zero} · "
                    f"{bins} log-spaced bins"
                )
            add_header(ax, title, subtitle, pad=10.0, x_offset=-30.0)
    return fig, ax


def _sampling_band(sample: np.ndarray, level: float, *, n_grid: int = 240,
                   smooth_decades: float = 0.05):  # fmt: skip
    """Smoothed order-statistic sampling interval of an exceedance curve.

    Distribution-free: for an exceedance probability ``p`` the loss is the
    ``q = 1 - p`` quantile of the ``n`` simulated years, and its ``level``
    confidence interval runs between the order statistics at ranks
    ``n q -/+ z sqrt(n q (1 - q))`` (normal approximation to the binomial rank
    distribution). The interval is evaluated on a log-spaced probability grid
    from the smallest probability the sample constrains, ``p_min = z^2 / (n +
    z^2)`` (below it the upper rank falls beyond the largest simulated year),
    up to the largest probability with a positive lower bound. Ranks are
    interpolated in log loss and both bounds are lightly smoothed in log-log
    space (Gaussian, ``smooth_decades`` of probability), which removes the
    saw-tooth that the few, widely spaced tail years give a piecewise-linear
    interpolation without moving the interval.

    Returns
    -------
    tuple of numpy.ndarray and float
        ``(probability, low, high, p_min)``, the arrays empty when the sample
        is too small to constrain any probability.
    """
    from scipy.ndimage import gaussian_filter1d
    from scipy.stats import norm

    values = np.sort(np.asarray(sample, dtype=float))
    n = values.size
    z = float(norm.ppf(0.5 + level / 2.0))
    p_min = z * z / (n + z * z)
    empty = np.array([], dtype=float)
    positive = values > 0
    if n < 2 or positive.sum() < 2 or p_min >= 1.0:
        return empty, empty, empty, p_min
    grid = np.geomspace(p_min * 1.0005, 1.0 - 1.0 / n, n_grid)
    q = 1.0 - grid
    spread = z * np.sqrt(n * q * (1.0 - q))
    low_rank, high_rank = n * q - spread, n * q + spread
    ranks = np.arange(1, n + 1, dtype=float)
    first_positive = float(ranks[positive][0])
    ok = (low_rank >= first_positive) & (high_rank <= n)
    if ok.sum() < 3:
        return empty, empty, empty, p_min
    log_values = np.log10(values[positive])
    pos_ranks = ranks[positive]
    log_low = np.interp(low_rank[ok], pos_ranks, log_values)
    log_high = np.interp(high_rank[ok], pos_ranks, log_values)
    step = float(np.log10(grid[1] / grid[0]))
    sigma = smooth_decades / step
    log_low = gaussian_filter1d(log_low, sigma, mode="nearest")
    log_high = gaussian_filter1d(log_high, sigma, mode="nearest")
    return grid[ok], 10.0**log_low, 10.0**log_high, p_min


def _fill_band_fading(ax: Axes, probability: np.ndarray, low: np.ndarray, high: np.ndarray,
                      colour: str, alpha: float, *, fade_decades: float = 0.3,
                      zorder: float = 2.0) -> None:  # fmt: skip
    """Fill a band between ``low`` and ``high`` that fades out at its low-probability end.

    The band is drawn at ``alpha`` down to ``fade_decades`` above its smallest
    probability and fades to transparent over that last stretch, so it ends
    where the sample stops constraining it without a hard edge.
    """
    from matplotlib.colors import LinearSegmentedColormap, to_rgb
    from matplotlib.patches import PathPatch

    outline = ax.fill_betweenx(probability, low, high, facecolor="none", edgecolor="none")
    clip = PathPatch(outline.get_paths()[0], transform=ax.transData, facecolor="none",
                     edgecolor="none")  # fmt: skip
    outline.remove()
    p_lo, p_hi = float(probability.min()), float(probability.max())
    edges = np.geomspace(p_lo, p_hi, 400)
    centres = np.sqrt(edges[:-1] * edges[1:])
    t = np.clip(np.log10(centres / p_lo) / fade_decades, 0.0, 1.0)
    weight = t * t * (3.0 - 2.0 * t)
    rgb = to_rgb(colour)
    cmap = LinearSegmentedColormap.from_list("natcat_band", [(*rgb, 0.0), (*rgb, alpha)])
    x_edges = [float(np.min(low)) * 0.5, float(np.max(high)) * 2.0]
    mesh = ax.pcolormesh(x_edges, edges, weight[:, None], cmap=cmap, vmin=0.0, vmax=1.0,
                         shading="flat", antialiased=False, linewidth=0, zorder=zorder)  # fmt: skip
    mesh.set_clip_path(clip)


def _ep_table(
    ax: Axes,
    ep,
    kinds: Sequence[str],
    highlight_rps: Sequence[int],
    colours: dict,
    labels: dict,
    *,
    rect: Sequence[float] = (1.21, 0.18, 0.5, 0.82),
    notes: Sequence[str] = (),
) -> Axes:
    """A small booktabs-style table of return-period losses and the AAL, right of the axes.

    Set at tick-label size in the ink colours; a colour chip beside each column
    head ties the column to its curve. Returns the (axis-less) table axes.
    """
    from matplotlib.lines import Line2D

    table = ax.inset_axes(list(rect))
    table.set_axis_off()
    table.set_xlim(0.0, 1.0)
    table.set_ylim(0.0, 1.0)
    size = 8.0
    height_pts = table.get_window_extent().height * 72.0 / ax.figure.dpi or 200.0
    row = (size * 1.75) / max(height_pts, 1.0)
    columns = [0.64 + 0.36 * i for i in range(len(kinds))] if len(kinds) > 1 else [0.95]
    if len(kinds) == 2:
        columns = [0.63, 0.98]

    def rule(y, width):
        table.add_line(Line2D([0.0, 0.98], [y, y], color=PALETTE["spine"], linewidth=width,
                              transform=table.transAxes, clip_on=False))  # fmt: skip

    def cell(x, y, text, *, ha="left", colour=None, weight="normal"):
        table.text(x, y, text, transform=table.transAxes, fontsize=size, ha=ha, va="center",
                   color=colour or PALETTE["ink"], fontweight=weight, clip_on=False)  # fmt: skip

    y = 1.0
    cell(0.0, y - row * 0.5, "Modelled loss (USD)", weight="semibold")
    y -= row * 1.15
    rule(y, 0.8)
    y -= row * 0.6
    cell(0.0, y, "Return period", colour=PALETTE["muted"])
    for kind, x in zip(kinds, columns, strict=False):
        cell(x, y, labels.get(kind, kind.upper()), ha="right", colour=PALETTE["muted"])
        width = (
            len(labels.get(kind, kind))
            * size
            * 0.62
            / (table.get_window_extent().width * 72.0 / ax.figure.dpi)
        )
        _chip(table, (x - width - 0.045, y), colours.get(kind, PALETTE["ink"]), coords="axes",
              size=5.0)  # fmt: skip
    y -= row * 0.6
    rule(y, 0.5)
    y -= row * 0.6
    for rp in highlight_rps:
        cell(0.0, y, f"{rp:,} yr")
        for kind, x in zip(kinds, columns, strict=False):
            loss = float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kind))[0])
            cell(x, y, _usd(loss), ha="right")
        y -= row
    y += row * 0.4
    rule(y, 0.5)
    y -= row * 0.6
    cell(0.0, y, "AAL")
    cell(columns[0], y, _usd(ep.aal), ha="right")
    y -= row * 0.6
    rule(y, 0.8)
    losses = np.asarray(ep.annual_losses, dtype=float)
    lines = list(notes)
    if losses.size > 1:
        stderr = float(np.std(losses, ddof=1) / np.sqrt(losses.size))
        lines.insert(0, f"AAL standard error {_usd(stderr)} ({losses.size:,} years)")
    if lines:
        table.text(0.0, y - row * 0.45, "\n".join(lines), transform=table.transAxes,
                   fontsize=7.0, color=PALETTE["muted"], ha="left", va="top",
                   linespacing=1.5, clip_on=False)  # fmt: skip
    return table


def plot_ep_curve(
    ep,
    *,
    kinds: tuple[str, ...] = ("aep", "oep"),
    ax: Axes | None = None,
    show_empirical: bool = True,
    show_tail_threshold: bool = True,
    return_period_axis: bool = True,
    highlight_rps: tuple[int, ...] = (10, 50, 100, 250),
    title: str | None = "Loss exceedance probability",
    subtitle: str | None = None,
    theme: str | None = None,
    confidence: float | None = 0.9,
    table: bool = True,
) -> tuple[Figure, Axes]:
    """Plot AEP/OEP exceedance-probability curves with a return-period loss table.

    Log-log axes with minor ticks, a secondary return-period axis of the same
    quantity, the empirical exceedance of the simulated years as points, a
    distribution-free sampling interval around the first curve where the
    simulation constrains it, the threshold above which the generalised-Pareto
    tail replaces the empirical curve, and a small table of the loss at each
    highlighted return period and the average annual loss beside the plot.

    Parameters
    ----------
    ep : natcat.financial.ExceedanceProbability
        Fitted exceedance-probability object exposing ``curve(kind)``,
        ``aep_empirical``/``oep_empirical``, ``tail_fit(kind)``,
        ``loss_at_return_period(rp, kind)``, ``aal`` and ``annual_losses``.
    kinds : tuple[str, ...], default ("aep", "oep")
        Which curve(s) to draw. The first carries the sampling interval.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on. The table is drawn to the right of the
        axes, so leave room for it (or pass ``table=False``).
    show_empirical : bool, default True
        Overlay empirical exceedance points as small markers.
    show_tail_threshold : bool, default True
        Draw a vertical line at the GPD tail threshold of the first curve.
    return_period_axis : bool, default True
        Add a right-hand axis showing the same quantity as a return period.
    highlight_rps : tuple[int, ...], default (10, 50, 100, 250)
        Return periods (years) to mark on the curves and list in the table.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to naming the curves and the sample size.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.
    confidence : float, optional, default 0.9
        Level of the sampling interval around the first curve (order
        statistics of the simulated years, binomial ranks); ``None`` draws none.
    table : bool, default True
        Draw the return-period table right of the axes.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_ep_curve(ep)  # doctest: +SKIP
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch
        from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

        if ax is None:
            fig, ax = plt.subplots(figsize=(8.6, 4.2))
            fig.subplots_adjust(left=0.085, right=0.625 if table else 0.9, top=0.80, bottom=0.13)
        else:
            fig = ax.figure
        _journal_frame(ax, grid="y")

        colours = {"aep": PALETTE["accent"], "oep": PALETTE["accent_orange"]}
        labels = {"aep": "AEP (aggregate)", "oep": "OEP (occurrence)"}
        short = {"aep": "AEP", "oep": "OEP"}
        handles: list = []
        threshold = None
        band_floor = None

        for depth, kind in enumerate(kinds):
            colour = colours.get(kind, PALETTE["ink"])
            curve = ep.curve(kind=kind)
            losses = curve["loss"].to_numpy(dtype=float)
            probability = curve["probability"].to_numpy(dtype=float)

            if depth == 0 and confidence:
                band_p, low, high, p_min = _sampling_band(ep._sample(kind), confidence)
                if band_p.size:
                    band_floor = float(band_p.min())
                    _fill_band_fading(ax, band_p, low, high, colour, 0.18)
                    band_label = (
                        f"{short.get(kind, kind.upper())} {100 * confidence:.0f}% sampling interval"
                    )
                    handles.append(
                        Patch(facecolor=colour, alpha=0.18, edgecolor="none", label=band_label)
                    )

            if show_empirical:
                empirical_fn = getattr(ep, f"{kind}_empirical", None)
                sample = np.sort(ep._sample(kind))
                sample = sample[sample > 0]
                if empirical_fn is not None and sample.size:
                    # Every simulated year in the tail, a thinned sample of the body.
                    stride = max(1, sample.size // 60)
                    shown = np.unique(np.concatenate([sample[::stride], sample[-40:]]))
                    ax.scatter(shown, np.asarray(empirical_fn(shown)), s=7, color=colour,
                               alpha=0.55, linewidths=0, zorder=3 - 0.1 * depth)  # fmt: skip

            ax.plot(losses, probability, color=colour, linewidth=1.7,
                    zorder=5 - 0.1 * depth)  # fmt: skip
            handles.insert(depth, Line2D([], [], color=colour, linewidth=1.7,
                                         label=labels.get(kind, kind.upper())))  # fmt: skip

            for rp in highlight_rps:
                loss_rp = float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kind))[0])
                ax.scatter([loss_rp], [1.0 / rp], color=colour, edgecolor=PALETTE["surface"],
                           linewidth=0.9, s=26, zorder=7 - 0.1 * depth)  # fmt: skip

            if show_tail_threshold and depth == 0:
                try:
                    threshold = float(ep.tail_fit(kind=kind)[-1])
                except (RuntimeError, ValueError, TypeError):
                    threshold = None

        if show_empirical:
            handles.append(Line2D([], [], color=PALETTE["muted"], marker="o", markersize=3.2,
                                  linestyle="none", alpha=0.8,
                                  label="Empirical, simulated years"))  # fmt: skip
        if threshold is not None:
            ax.axvline(threshold, color=PALETTE["muted"], linestyle=(0, (1.5, 2.5)),
                       linewidth=0.9, zorder=2)  # fmt: skip
            quantile = getattr(ep, "tail_quantile", None)
            where = f"{100 * quantile:.0f}th percentile" if quantile else "threshold"
            handles.append(Line2D([], [], color=PALETTE["muted"], linestyle=(0, (1.5, 2.5)),
                                  linewidth=0.9, label=f"GPD tail above {where}"))  # fmt: skip

        ax.set_xscale("log")
        ax.set_yscale("log")
        positive = np.concatenate(
            [np.asarray(ep.curve(kind=k)["loss"], dtype=float) for k in kinds]
        )
        positive = positive[positive > 0]
        if positive.size:
            low_x = max(1e6, float(np.percentile(positive, 1)))
            low_x = 10.0 ** np.floor(np.log10(low_x))
            high_x = 10.0 ** np.ceil(np.log10(positive.max()))
            ax.set_xlim(low_x, high_x)
        ax.set_ylim(1.0 / max(1000.0, ep.n_years) * 0.8, 1.0)
        log_ticks(ax, "both")
        format_currency_axis(ax, axis="x")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: "" if v <= 0 else f"{v:g}"))
        ax.set_xlabel("Loss (USD)")
        ax.set_ylabel("Annual exceedance probability")

        if return_period_axis:
            secax = ax.secondary_yaxis("right", functions=(_safe_reciprocal, _safe_reciprocal))
            secax.spines["right"].set_visible(True)
            secax.spines["right"].set_color(PALETTE["spine"])
            secax.spines["right"].set_linewidth(0.7)
            secax.yaxis.set_major_locator(LogLocator(base=10.0, numticks=12))
            secax.yaxis.set_minor_locator(LogLocator(base=10.0, subs=np.arange(2, 10), numticks=12))
            secax.yaxis.set_minor_formatter(NullFormatter())
            secax.tick_params(axis="y", which="both", direction="out", colors=PALETTE["spine"],
                              labelcolor=PALETTE["muted"], labelsize=8)  # fmt: skip
            secax.tick_params(axis="y", which="major", length=3.5, width=0.7)
            secax.tick_params(axis="y", which="minor", length=2.0, width=0.5)
            secax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _p: "" if v <= 0 else f"{v:,.0f}")
            )
            secax.set_ylabel("Return period (years)", color=PALETTE["ink"], labelpad=6)

        ax.legend(handles=handles, loc="lower left", frameon=False, fontsize=7.5,
                  labelcolor=PALETTE["ink"], handlelength=1.8, handletextpad=0.6,
                  labelspacing=0.45, borderaxespad=0.6)  # fmt: skip

        if table:
            notes = []
            if band_floor is not None:
                notes.append(
                    f"{100 * confidence:.0f}% interval: order statistics of the simulated\n"
                    f"years, defined to 1-in-{1.0 / band_floor:,.0f} years"
                )
            _ep_table(ax, ep, kinds, highlight_rps, colours, short, notes=notes)

        if title:
            if subtitle is None:
                names = " and ".join(labels.get(k, k.upper()) for k in kinds)
                subtitle = f"{names} gross loss, USD · {ep.n_years:,} simulated years"
            add_header(ax, title, subtitle, pad=10.0)
    return fig, ax


def plot_land_decay(
    model,
    segments: pd.DataFrame,
    *,
    legacy_factor: float | None = 0.92,
    classes: Sequence[tuple[float, float]] = ((34.0, 63.0), (64.0, 95.0), (96.0, 200.0)),
    max_hours: float = 48.0,
    ax: Axes | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Observed inland decay versus the fitted :class:`LandDecayModel`.

    For each landfall-intensity class the median observed wind per 3-hour bin
    after landfall is drawn with its inter-quartile band, together with the
    model curve started from the class's mean landfall wind and, dashed, the
    legacy exponential rule without a background wind.

    Parameters
    ----------
    model : natcat.stochastic.LandDecayModel
        Fitted decay model.
    segments : pandas.DataFrame
        Output of :func:`natcat.stochastic.extract_landfall_segments`.
    legacy_factor : float, optional
        Per-hour factor of the legacy rule to draw for comparison; ``None``
        omits it.
    classes : sequence of (lo, hi)
        Landfall-wind classes in knots.
    max_hours : float, default 48.0
        Time axis limit.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to naming the bands and the sample.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch

        if ax is None:
            fig, ax = plt.subplots(figsize=(8.0, 4.6))
            fig.subplots_adjust(left=0.085, right=0.87, top=0.79, bottom=0.13)
        else:
            fig = ax.figure
        _journal_frame(ax)

        hours = np.linspace(0.0, max_hours, 200)
        colours = _series_colours(len(classes))
        handles: list = []
        for (low, high), colour in zip(classes, colours, strict=False):
            part = segments[
                (segments["wind_at_landfall_kt"] >= low)
                & (segments["wind_at_landfall_kt"] <= high)
                & (segments["hours"] <= max_hours)
            ]
            if part.empty:
                continue
            bins = (part["hours"] / 3.0).round() * 3.0
            grouped = part.groupby(bins)["max_wind_speed_kt"]
            centres = grouped.median().index.to_numpy()
            ax.fill_between(
                centres, grouped.quantile(0.25).to_numpy(), grouped.quantile(0.75).to_numpy(),
                color=colour, alpha=0.16, lw=0, zorder=2,
            )  # fmt: skip
            n_storms = part["storm"].nunique()
            wind_0 = float(part["wind_at_landfall_kt"].mean())
            if legacy_factor is not None:
                ax.plot(
                    hours, wind_0 * legacy_factor**hours, color=colour, lw=1.1,
                    ls=(0, (4, 2.5)), alpha=0.8, zorder=3,
                )  # fmt: skip
            ax.plot(hours, model.step(wind_0, hours), color=colour, lw=1.9, zorder=4)
            ax.plot(
                centres, grouped.median().to_numpy(), "o", color=colour, ms=4.6,
                markeredgecolor=PALETTE["surface"], markeredgewidth=0.8, zorder=5,
            )  # fmt: skip
            handles.append(
                Line2D([], [], color=colour, lw=1.9, label=f"{low:.0f}–{min(high, 150):.0f} kt, "
                       f"n = {n_storms} storms")
            )  # fmt: skip

        muted = PALETTE["muted"]
        style_handles = [
            Line2D([], [], color=muted, lw=0, marker="o", ms=4.6,
                   markeredgecolor=PALETTE["surface"], markeredgewidth=0.8,
                   label="Observed median per 3-h bin"),
            Patch(facecolor=muted, alpha=0.3, edgecolor="none",
                  label="Observed inter-quartile range"),
            Line2D([], [], color=muted, lw=1.9, label="Fitted decay towards a background wind"),
        ]  # fmt: skip
        if legacy_factor is not None:
            style_handles.append(
                Line2D(
                    [],
                    [],
                    color=muted,
                    lw=1.1,
                    ls=(0, (4, 2.5)),
                    label=f"Legacy rule, × {legacy_factor:g} per hour",
                )
            )

        # Reference wind thresholds, labelled outside the plot area on the right.
        for level, caption in ((64.0, "64 kt\nhurricane"), (34.0, "34 kt\ntropical storm")):
            ax.axhline(level, color=muted, lw=0.7, ls=(0, (1, 2.5)), zorder=1)
            ax.annotate(
                caption,
                xy=(1.0, level),
                xycoords=("axes fraction", "data"),
                xytext=(5, 0),
                textcoords="offset points",
                fontsize=7.5,
                color=muted,
                ha="left",
                va="center",
                linespacing=1.25,
                annotation_clip=False,
            )

        ax.set_xlim(0, max_hours)
        ax.set_xticks(np.arange(0, max_hours + 1, 6))
        ax.set_ylim(0, None)
        ax.set_xlabel("Time after landfall (h)")
        ax.set_ylabel("Maximum sustained wind (kt)")
        first = _legend(ax, loc="upper right", title="Wind at landfall", handles=handles)
        ax.add_artist(first)
        # Hang the line-style key off the measured bottom of the intensity key, so the
        # two blocks never collide at any figure size.
        fig.canvas.draw()
        extent = first.get_window_extent(fig.canvas.get_renderer())
        below = extent.transformed(ax.transAxes.inverted()).y0 - 0.03
        second = _legend(ax, loc="upper right", bbox=(1.0, below), handles=style_handles)
        # Keep the keys clear of the data: raise the upper y limit until the lower key
        # sits above the highest observed band in its horizontal span.
        fig.canvas.draw()
        foot = (
            second.get_window_extent(fig.canvas.get_renderer())
            .transformed(ax.transAxes.inverted())
            .y0
        )
        ceiling = 64.0 * 1.12
        top = ax.get_ylim()[1]
        if foot > 0.05 and foot * top < ceiling:
            ax.set_ylim(0, ceiling / foot)

        if title:
            if subtitle is None:
                subtitle = (
                    "Median observed wind per 3-hour bin with its inter-quartile range, "
                    "against the fitted decay model"
                )
            add_header(ax, title, subtitle, pad=10.0, x_offset=-30.0)
    return fig, ax
