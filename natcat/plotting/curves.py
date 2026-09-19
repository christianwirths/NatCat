"""Non-map figures: wind profiles, vulnerability, RMW heuristic, loss curves.

These functions only depend on numpy/pandas/matplotlib/scipy (no cartopy),
so they are safe to import and call eagerly.

Every function here draws in the natcat house chart style (see
:mod:`natcat.plotting.style`): a two-level header, horizontal rules only, no
tick marks, direct labels or an unboxed key instead of a boxed legend, and
headline numbers called out rather than left for the reader to decode. Each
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
    default_theme,
    figure_theme,
    format_currency_axis,
    style_context,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

__all__ = [
    "plot_annual_loss_distribution",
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


def _frame(ax: Axes) -> None:
    """Apply the house chart frame: horizontal rules, one baseline, no tick marks."""
    ax.set_axisbelow(True)
    ax.grid(True, axis="y", color=PALETTE["grid"], linewidth=0.7)
    ax.grid(False, axis="x")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_visible(True)
    ax.spines["bottom"].set_color(PALETTE["grid"])
    ax.spines["bottom"].set_linewidth(0.9)
    ax.tick_params(axis="both", which="both", length=0)
    ax.tick_params(axis="y", labelcolor=PALETTE["muted"], labelsize=9, pad=4)
    ax.tick_params(axis="x", labelcolor=PALETTE["muted"], labelsize=9, pad=6)
    ax.xaxis.label.set_color(PALETTE["muted"])
    ax.yaxis.label.set_color(PALETTE["muted"])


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


def _series_label(ax: Axes, xy, text: str, colour: str | None, *, dx: float = 9.0,
                  dy: float = 0.0, coords: str = "data", fontsize: float = 8.5,
                  colour_text: str | None = None, weight: str = "normal",
                  ha: str = "left", va: str = "center") -> None:  # fmt: skip
    """A colour chip plus an ink caption anchored to a point (offsets in points).

    Captions are always set in the ink colours; the series colour appears only
    in the chip, so the text keeps its contrast on either ground.
    """
    _, xycoords = _coords(ax, coords)
    gap = 0.0
    if colour is not None:
        _chip(ax, xy, colour, dx=dx, dy=dy, coords=coords)
        gap = 8.0
    ax.annotate(
        text,
        xy=xy,
        xycoords=xycoords,
        xytext=(dx + gap, dy),
        textcoords="offset points",
        fontsize=fontsize,
        color=colour_text or PALETTE["ink"],
        fontweight=weight,
        ha=ha,
        va=va,
        annotation_clip=False,
        zorder=9,
    )


def _spread(values: Sequence[float], gap: float, limits: tuple[float, float] | None = None):
    """Nudge label positions apart by at least ``gap``, keeping their order."""
    out = np.asarray(values, dtype=float).copy()
    if out.size == 0:
        return out
    order = np.argsort(out)
    for i in range(1, order.size):
        previous, current = order[i - 1], order[i]
        out[current] = max(out[current], out[previous] + gap)
    if limits is not None:
        low, high = limits
        overflow = out[order[-1]] - high
        if overflow > 0:
            out -= overflow
        for i in range(order.size - 2, -1, -1):
            current, above = order[i], order[i + 1]
            out[current] = min(out[current], out[above] - gap)
        out = np.clip(out, low, high)
    return out


def _legend(ax: Axes, *, loc: str = "upper right", title: str | None = None,
            fontsize: float = 8.5, handles=None, labels=None,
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
        handlelength=1.7,
        handletextpad=0.7,
        labelspacing=0.55,
        borderaxespad=0.3,
        title=title,
        alignment="left",
    )
    if title:
        legend.get_title().set_color(PALETTE["muted"])
        legend.get_title().set_fontsize(7.0)
        legend.get_title().set_fontweight("medium")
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


def _decade_ticks(ax: Axes, axis: str = "x", subs: tuple[float, ...] = (1.0,)) -> None:
    """Keep only the decade ticks of a log axis (no minor comb).

    ``subs`` adds intermediate steps within each decade, e.g. ``(1, 2, 5)``
    for a short axis that would otherwise carry two rules.
    """
    from matplotlib.ticker import LogLocator, NullLocator

    target = ax.xaxis if axis == "x" else ax.yaxis
    target.set_major_locator(LogLocator(base=10.0, subs=subs, numticks=16))
    target.set_minor_locator(NullLocator())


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


def _panel_label(ax: Axes, text: str, *, pad: float = 8.0) -> None:
    """A small semibold label above a panel of a multi-panel figure."""
    ax.annotate(
        text,
        xy=(0.0, 1.0),
        xycoords="axes fraction",
        xytext=(0.0, pad),
        textcoords="offset points",
        fontsize=10.0,
        fontweight="semibold",
        color=PALETTE["ink"],
        ha="left",
        va="bottom",
        annotation_clip=False,
    )


# -- figures ---------------------------------------------------------------


def plot_wind_profile(
    vmax: float = 120.0,
    rmw: float = 20.0,
    exponents: tuple[float | None, ...] = (None, 0.5, 1.0, 2.0),
    *,
    translation_speed: float = 15.0,
    asymmetry_factor: float = 0.35,
    ax: Axes | None = None,
    title: str | None = "Wind field: radial decay and motion asymmetry",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Plot the Rankine wind profile and the motion-asymmetry effect.

    Left panel shows ``v(r)`` for ``r`` in 0-300 nm for each decay exponent,
    each line labelled at its right-hand end. Right panel shows how translation
    speed skews the wind at the radius of maximum wind between the right and
    left side of the track (asymmetry).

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
        Second header line. Defaults to the storm the panels describe.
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
        from matplotlib.ticker import MaxNLocator

        if ax is None:
            fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.1))
            fig.subplots_adjust(left=0.055, right=0.985, top=0.76, bottom=0.145, wspace=0.42)
        else:
            axes = np.atleast_1d(ax)
            fig = axes[0].figure
        for panel in axes:
            _frame(panel)

        radius = np.linspace(0, 300, 400)
        colours = _series_colours(len(exponents))
        from natcat.hazards.wind_field import intensity_decay_exponent, symmetric_vmax

        ends: list[float] = []
        captions: list[str] = []
        for exponent, colour in zip(exponents, colours, strict=False):
            if exponent is None:
                value = float(intensity_decay_exponent(vmax))
                caption = f"{value:.2f} default"
            else:
                value, caption = float(exponent), f"{exponent:.1f}"
            wind = _rankine_profile(radius, vmax, rmw, value)
            axes[0].plot(
                radius,
                wind,
                color=colour,
                linewidth=2.2 if exponent is None else 1.5,
                zorder=4 if exponent is None else 3,
            )
            ends.append(float(wind[-1]))
            captions.append(caption)

        top = float(np.nanmax(_rankine_profile(radius, vmax, rmw, 0.5)))
        axes[0].set_xlim(0, 300)
        axes[0].set_ylim(0, max(vmax, top) * 1.06)
        label_gap = 0.055 * axes[0].get_ylim()[1]
        placed = _spread(ends, label_gap, limits=(0.0, axes[0].get_ylim()[1] * 0.97))
        for y_label, caption, colour in zip(placed, captions, colours, strict=False):
            _series_label(axes[0], (300.0, y_label), caption, colour, dx=10.0)
        axes[0].annotate(
            "DECAY EXPONENT",
            xy=(300.0, float(np.max(placed)) + label_gap * 1.9),
            xytext=(10.0, 0.0),
            textcoords="offset points",
            fontsize=7.0,
            fontweight="medium",
            color=PALETTE["muted"],
            ha="left",
            va="center",
            annotation_clip=False,
        )

        axes[0].axvline(rmw, color=PALETTE["faint"], linestyle=(0, (3, 3)), linewidth=0.8, zorder=2)
        axes[0].annotate(
            f"RMW {rmw:g} nm",
            xy=(rmw, 0.035),
            xycoords=axes[0].get_xaxis_transform(),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=7.5,
            color=PALETTE["muted"],
            va="bottom",
        )
        axes[0].set_xlabel("Radius from the storm centre (nm)")
        axes[0].set_ylabel("1-minute sustained wind (kt)")
        _panel_label(axes[0], "Radial profile")

        bearing = np.linspace(-180, 180, 361)
        delta = ((bearing + 180) % 360) - 180
        asymmetry = asymmetry_factor * translation_speed * np.sin(np.deg2rad(delta))
        symmetric_wind = float(symmetric_vmax(vmax, translation_speed, asymmetry_factor))
        total_wind = symmetric_wind + asymmetry
        span = float(total_wind.max() - total_wind.min())
        axes[1].set_ylim(total_wind.min() - 0.35 * span, total_wind.max() + 0.42 * span)
        axes[1].axhline(
            symmetric_wind, color=PALETTE["faint"], linestyle=(0, (3, 3)), linewidth=0.8
        )
        axes[1].plot(bearing, total_wind, color=PALETTE["purple"], linewidth=2.0, zorder=4)
        for side, sign in (("right of track", 1.0), ("left of track", -1.0)):
            axes[1].annotate(
                side,
                xy=(90.0 * sign, 0.035),
                xycoords=axes[1].get_xaxis_transform(),
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=PALETTE["muted"],
            )
        _series_label(
            axes[1],
            (-180.0, symmetric_wind),
            f"symmetric wind, {symmetric_wind:.1f} kt",
            None,
            dx=6.0,
            dy=7.0,
            fontsize=7.5,
            colour_text=PALETTE["muted"],
            va="bottom",
        )
        peak = float(total_wind.max())
        _series_label(
            axes[1],
            (90.0, peak),
            f"{peak:.0f} kt",
            PALETTE["purple"],
            dx=8.0,
            dy=9.0,
            va="bottom",
        )
        axes[1].set_xlim(-180, 180)
        axes[1].set_xticks([-180, -90, 0, 90, 180])
        axes[1].yaxis.set_major_locator(MaxNLocator(nbins=4, steps=[1, 2, 5, 10], integer=True))
        axes[1].set_xlabel("Bearing relative to the storm's heading (deg)")
        axes[1].set_ylabel("Wind at RMW (kt)")
        _panel_label(axes[1], f"Motion asymmetry at {translation_speed:g} kt")

        if title:
            if subtitle is None:
                subtitle = (
                    f"A {vmax:g} kt storm with a {rmw:g} nm radius of maximum wind, "
                    f"translating at {translation_speed:g} kt"
                )
            add_header(axes[0], title, subtitle, pad=26.0)
    return fig, axes


def plot_vulnerability(
    vulnerability=None,
    *,
    ax: Axes | None = None,
    construction_types: list[str] | None = None,
    wind_range: tuple[float, float] = (0.0, 180.0),
    title: str | None = "Damage rises steeply through the major-hurricane range",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Plot damage ratio vs. wind speed per construction type.

    Each curve is labelled where it passes half damage, so there is no legend
    to decode; the Saffir-Simpson categories run along the top of the plot area
    and a quiet second scale gives the wind speed in m/s.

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

        if vulnerability is None:
            from natcat.vulnerability import WindVulnerability

            vulnerability = WindVulnerability()

        params = getattr(vulnerability, "CONSTRUCTION_PARAMS", {})
        types = construction_types or list(params.keys()) or ["default"]

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.8, 4.3))
            fig.subplots_adjust(left=0.078, right=0.975, top=0.745, bottom=0.145)
        else:
            fig = ax.figure
        _frame(ax)

        wind = np.linspace(wind_range[0], wind_range[1], 400)
        colours = _series_colours(len(types))
        crossings: list[float] = []
        for construction, colour in zip(types, colours, strict=False):
            damage_ratio = np.asarray(
                vulnerability.damage_ratio(wind, construction_types=[construction] * len(wind))
            )
            ax.plot(wind, damage_ratio, color=colour, linewidth=2.0, zorder=4)
            above = np.flatnonzero(damage_ratio >= 0.5)
            crossings.append(float(wind[above[0]]) if above.size else float(wind[-1]))

        ax.set_xlim(wind_range)
        ax.set_ylim(0, 1.16)
        ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
        # Each curve is labelled where it passes half damage. Curves whose half-damage
        # winds are close get their captions staggered so they never overlap.
        order = np.argsort(crossings)
        gap = 0.085 if np.any(np.diff(np.sort(crossings)) < 0.09 * np.ptp(wind_range)) else 0.0
        label_y = np.empty(len(types))
        label_y[order] = _spread([0.5] * len(types), gap, limits=(0.06, 0.86))
        for construction, colour, crossing, y_label in zip(
            types, colours, crossings, label_y, strict=False
        ):
            _series_label(ax, (crossing, y_label), str(construction), colour, dx=10.0, dy=-1.0)

        _category_rail(ax, wind_range[1])
        ax.set_xlabel("1-minute sustained wind speed (kt)")
        ax.set_ylabel("Damage ratio (share of value lost)")

        secax = ax.secondary_xaxis(
            "top", functions=(lambda kt: kt * _KT_TO_MS, lambda ms: ms / _KT_TO_MS)
        )
        secax.set_xlabel("")
        secax.spines["top"].set_visible(False)
        secax.tick_params(length=0, labelsize=7.5, labelcolor=PALETTE["faint"], pad=2)
        ax.annotate(
            "m/s",
            xy=(1.0, 1.0),
            xycoords="axes fraction",
            xytext=(6, 3),
            textcoords="offset points",
            fontsize=7.5,
            color=PALETTE["faint"],
            ha="left",
            va="bottom",
            annotation_clip=False,
        )

        if title:
            if subtitle is None:
                subtitle = (
                    "Share of exposed value lost against 1-minute sustained wind · "
                    "Saffir-Simpson categories along the top"
                )
            add_header(ax, title, subtitle, pad=26.0)
    return fig, ax


def plot_rmw_heuristic(
    ax: Axes | None = None,
    *,
    title: str | None = "Radius of maximum wind when the record has none",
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
            fig.subplots_adjust(left=0.078, right=0.975, top=0.775, bottom=0.145)
        else:
            fig = ax.figure
        _frame(ax)

        latitudes = (15.0, 25.0, 35.0)
        colours = _sequential_colours(len(latitudes))
        winds = np.linspace(20.0, _C5_PLOT_CEILING, 200)
        handles = []
        for latitude, colour in zip(latitudes, colours, strict=False):
            ax.plot(winds, willoughby_rmw(winds, latitude), color=colour, linewidth=2.0, zorder=4)
            handles.append(Line2D([], [], color=colour, lw=2.4, label=f"{latitude:.0f}°N"))

        edges = [0.0, *[edge for edge, _ in _RMW_HEURISTIC_STEPS]]
        values = [rmw for _, rmw in _RMW_HEURISTIC_STEPS]
        ax.step(
            edges[:-1] + [edges[-1]], values + [values[-1]], where="post",
            color=PALETTE["muted"], linewidth=1.4, linestyle=(0, (4, 3)), zorder=3,
        )  # fmt: skip
        _series_label(
            ax,
            (6.0, 80.0),
            "Legacy step table",
            None,
            dx=0.0,
            dy=8.0,
            fontsize=8.5,
            colour_text=PALETTE["muted"],
            va="bottom",
        )

        ax.set_xlim(0, _C5_PLOT_CEILING)
        ax.set_ylim(0, 104)
        ax.set_yticks([0, 20, 40, 60, 80])
        _category_rail(ax, _C5_PLOT_CEILING)
        ax.set_xlabel("Maximum sustained wind speed (kt)")
        ax.set_ylabel("Radius of maximum wind (nm)")
        _legend(
            ax,
            loc="upper right",
            bbox=(1.0, 0.90),
            title="WILLOUGHBY ET AL. (2006)",
            handles=handles[::-1],
        )

        if title:
            if subtitle is None:
                subtitle = (
                    "Willoughby et al. (2006) at three latitudes, against the legacy "
                    "intensity-class step table"
                )
            add_header(ax, title, subtitle, pad=10.0)
    return fig, ax


def plot_annual_loss_distribution(
    annual_losses,
    *,
    ax: Axes | None = None,
    bins: int = 50,
    log_y: bool = True,
    show_aal: bool = True,
    title: str | None = "Most years cost little; a few cost almost everything",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Histogram of simulated annual aggregate losses.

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
        Draw a vertical line at the mean (AAL) with a currency-formatted
        callout.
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
        from matplotlib.ticker import FuncFormatter

        losses = np.asarray(annual_losses, dtype=float)
        if ax is None:
            fig, ax = plt.subplots(figsize=(8.2, 4.3))
            fig.subplots_adjust(left=0.078, right=0.975, top=0.775, bottom=0.145)
        else:
            fig = ax.figure
        _frame(ax)

        # Annual losses are heavy-tailed: log-spaced bins on a log axis keep the body
        # and the tail legible at the same time. Zero-loss years are reported in text.
        positive = losses[losses > 0]
        n_zero = int(losses.size - positive.size)
        if positive.size:
            low = max(float(positive.min()), 1e3)
            high = float(positive.max())
            edges = np.logspace(np.log10(low), np.log10(high * 1.0001), bins + 1)
            ax.hist(
                positive,
                bins=edges,
                color=PALETTE["accent"],
                alpha=0.9,
                edgecolor=PALETTE["surface"],
                linewidth=0.5,
                zorder=3,
            )
            ax.set_xscale("log")
            _decade_ticks(ax, "x")
            format_currency_axis(ax, axis="x")
        if log_y:
            ax.set_yscale("log")
            _decade_ticks(ax, "y", subs=(1.0, 2.0, 5.0))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:,.0f}"))
        # Headroom above the tallest bar, so the callout has clear air inside the plot.
        counts = max((patch.get_height() for patch in ax.patches), default=0.0)
        if counts > 0:
            ax.set_ylim(0.8 if log_y else 0.0, counts * (2.6 if log_y else 1.3))

        if show_aal and losses.size:
            aal = float(losses.mean())
            ax.axvline(aal, color=PALETTE["accent_orange"], linewidth=1.6, zorder=5)
            left, right = ax.get_xlim()
            on_right = np.log10(max(aal, 1e-9)) > 0.5 * (np.log10(left) + np.log10(right))
            caption = f"Average annual loss  {_usd(aal)}"
            # Left of the rule the caption must end before it: chip, gap and text width in points.
            reach = 22.0 + 0.56 * 9.0 * len(caption)
            _series_label(
                ax,
                (aal, 0.995),
                caption,
                PALETTE["accent_orange"],
                coords="blend",
                dx=-reach if on_right else 9.0,
                dy=-6.0,
                fontsize=9.0,
                weight="semibold",
                va="top",
            )
        if n_zero:
            ax.annotate(
                f"{n_zero:,} of {losses.size:,} years with no modelled loss",
                xy=(0.0, 1.0),
                xycoords="axes fraction",
                xytext=(6, -8),
                textcoords="offset points",
                fontsize=8.5,
                color=PALETTE["muted"],
                ha="left",
                va="top",
            )

        ax.set_xlabel("Annual aggregate loss")
        ax.set_ylabel("Simulated years" + (" (log scale)" if log_y else ""))

        if title:
            if subtitle is None:
                subtitle = (
                    f"Gross loss per simulated year, USD · {losses.size:,} years · log-spaced bins"
                )
            add_header(ax, title, subtitle, pad=10.0)
    return fig, ax


def _ep_callout(
    ax: Axes,
    ep,
    kinds: Sequence[str],
    highlight_rps: Sequence[int],
    colours: dict,
    labels: dict,
    *,
    anchor: float = 1.16,
) -> None:
    """Aligned callout of the AAL and the return-period losses, right of the axes.

    Laid out in points from the axes' top-right, so the columns stay aligned at
    any figure size, and set entirely in the ink colours with a colour chip per
    curve instead of coloured text.
    """
    columns = [104.0 + 62.0 * i for i in range(len(kinds))]

    def text(dx, dy, string, *, size, colour, weight="normal", ha="left"):
        ax.annotate(
            string,
            xy=(anchor, 1.0),
            xycoords="axes fraction",
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=size,
            color=colour,
            fontweight=weight,
            ha=ha,
            va="top",
            annotation_clip=False,
            zorder=9,
        )

    text(0, -1, "AVERAGE ANNUAL LOSS", size=6.8, colour=PALETTE["muted"], weight="medium")
    text(0, -12, _usd(ep.aal), size=17.0, colour=PALETTE["ink"], weight="semibold")

    y = -48.0
    text(0, y, "MODELLED LOSS BY RETURN PERIOD", size=6.8, colour=PALETTE["muted"], weight="medium")
    y -= 13.0
    for kind, column in zip(kinds, columns, strict=False):
        _chip(
            ax,
            (anchor, 1.0),
            colours.get(kind, PALETTE["ink"]),
            dx=column - 40.0,
            dy=y - 3.0,
            coords="axes",
            size=5.5,
        )
        text(
            column - 31.0,
            y,
            labels.get(kind, kind).upper(),
            size=7.2,
            colour=PALETTE["muted"],
            weight="medium",
        )
    y -= 14.0
    for rp in highlight_rps:
        text(0, y, f"1 in {rp:,}", size=9.0, colour=PALETTE["muted"])
        for kind, column in zip(kinds, columns, strict=False):
            loss = float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kind))[0])
            text(
                column, y, _usd(loss), size=9.5, colour=PALETTE["ink"], weight="medium", ha="right"
            )
        y -= 15.0

    # One sentence reading the table back, so the rail carries a finding and not
    # only a grid of numbers.
    if kinds and highlight_rps and ep.aal > 0:
        rp = max(highlight_rps)
        worst = float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kinds[0]))[0])
        text(
            0,
            y - 12.0,
            f"A 1-in-{rp:,} year costs about\n{worst / ep.aal:,.0f} times the average year.",
            size=8.5,
            colour=PALETTE["muted"],
        )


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
) -> tuple[Figure, Axes]:
    """Plot AEP/OEP exceedance-probability curves with return-period markers.

    The headline numbers (the average annual loss and the loss at each
    highlighted return period) are set as an aligned callout table beside the
    plot rather than as labels on the curve, so nothing collides and the
    figure can be read from its numbers alone.

    Parameters
    ----------
    ep : natcat.financial.ExceedanceProbability
        Fitted exceedance-probability object exposing ``curve(kind)``,
        ``aep_empirical``/``oep_empirical``, ``tail_fit(kind)``,
        ``loss_at_return_period(rp, kind)`` and ``aal``.
    kinds : tuple[str, ...], default ("aep", "oep")
        Which curve(s) to draw.
    ax : matplotlib.axes.Axes, optional
        Existing axes to draw on. The callout table is drawn to the right of
        the axes, so leave room for it.
    show_empirical : bool, default True
        Overlay empirical exceedance points as small markers.
    show_tail_threshold : bool, default True
        Draw a vertical line at each curve's GPD tail threshold.
    return_period_axis : bool, default True
        Add a quiet secondary right-hand axis showing the same quantity as a
        return period in years.
    highlight_rps : tuple[int, ...], default (10, 50, 100, 250)
        Return periods (years) to mark on the curves and list in the callout.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line. Defaults to naming the curves and the sample size.
    theme : {"light", "dark"}, optional
        Theme to draw in. Defaults to the theme of ``ax``'s figure, or to
        ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]

    Examples
    --------
    >>> fig, ax = plot_ep_curve(ep)  # doctest: +SKIP
    """
    with style_context(_resolve_theme(theme, ax)):
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter

        if ax is None:
            fig, ax = plt.subplots(figsize=(8.8, 4.3))
            fig.subplots_adjust(left=0.072, right=0.60, top=0.775, bottom=0.155)
        else:
            fig = ax.figure
        _frame(ax)

        colours = {"aep": PALETTE["accent"], "oep": PALETTE["accent_orange"]}
        labels = {"aep": "AEP (annual)", "oep": "OEP (occurrence)"}
        short = {"aep": "AEP", "oep": "OEP"}
        thresholds: list[float] = []
        # The first kind is the primary curve: drawn last in z so it stays readable
        # where the two curves run together.

        for depth, kind in enumerate(kinds):
            colour = colours.get(kind, PALETTE["ink"])
            curve = ep.curve(kind=kind)

            if show_empirical:
                empirical_fn = getattr(ep, f"{kind}_empirical", None)
                if empirical_fn is not None:
                    losses = curve["loss"].to_numpy()
                    stride = max(1, len(losses) // 40)
                    sampled = losses[::stride]
                    ax.scatter(
                        sampled,
                        np.asarray(empirical_fn(sampled)),
                        s=11,
                        color=colour,
                        alpha=0.45,
                        linewidths=0,
                        zorder=3 - 0.1 * depth,
                    )

            ax.plot(
                curve["loss"],
                curve["probability"],
                color=colour,
                linewidth=2.0,
                label=labels.get(kind, kind.upper()),
                zorder=5 - 0.1 * depth,
            )

            if show_tail_threshold:
                try:
                    threshold = ep.tail_fit(kind=kind)[-1]
                except (RuntimeError, ValueError, TypeError):
                    threshold = None
                if threshold is not None:
                    thresholds.append(float(threshold))
                    # One neutral rule per curve: the two thresholds sit within a few
                    # per cent of each other, and series-coloured rules would mix.
                    ax.axvline(
                        threshold,
                        color=PALETTE["faint"],
                        linestyle=(0, (2, 3)),
                        linewidth=0.9,
                        alpha=0.6,
                        zorder=2,
                    )

            for rp in highlight_rps:
                loss_rp = float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kind))[0])
                ax.scatter(
                    [loss_rp],
                    [1.0 / rp],
                    color=colour,
                    edgecolor=PALETTE["surface"],
                    linewidth=1.1,
                    s=34,
                    zorder=7 - 0.1 * depth,
                )

        ax.set_xscale("log")
        ax.set_yscale("log")
        positive = np.concatenate(
            [np.asarray(ep.curve(kind=k)["loss"], dtype=float) for k in kinds]
        )
        positive = positive[positive > 0]
        if positive.size:
            ax.set_xlim(left=max(1e6, float(np.percentile(positive, 1))))
        _decade_ticks(ax, "x")
        format_currency_axis(ax, axis="x")
        _decade_ticks(ax, "y")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: "" if v <= 0 else f"{100 * v:g}%"))
        ax.set_xlabel("Loss (USD, log scale)")
        ax.set_ylabel("Annual exceedance probability")

        if show_tail_threshold and thresholds:
            ax.annotate(
                "generalised-Pareto tail\nfitted beyond here →",
                xy=(min(thresholds), 1.0),
                xycoords=ax.get_xaxis_transform(),
                xytext=(-7, -5),
                textcoords="offset points",
                fontsize=7.5,
                color=PALETTE["faint"],
                ha="right",
                va="top",
                linespacing=1.4,
            )

        if return_period_axis:
            secax = ax.secondary_yaxis("right", functions=(_safe_reciprocal, _safe_reciprocal))
            secax.set_ylabel("")
            secax.spines["right"].set_visible(False)
            secax.tick_params(length=0, labelsize=8, labelcolor=PALETTE["faint"], pad=3)
            secax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _p: "" if v <= 0 else f"{v:,.0f} yr")
            )

        _ep_callout(ax, ep, kinds, highlight_rps, colours, short)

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

        if ax is None:
            fig, ax = plt.subplots(figsize=(8.0, 4.5))
            fig.subplots_adjust(left=0.078, right=0.975, top=0.775, bottom=0.145)
        else:
            fig = ax.figure
        _frame(ax)

        hours = np.linspace(0.0, max_hours, 200)
        colours = _series_colours(len(classes))
        handles: list[Line2D] = []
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
                color=colour, alpha=0.18, lw=0, zorder=2,
            )  # fmt: skip
            n_storms = part["storm"].nunique()
            wind_0 = float(part["wind_at_landfall_kt"].mean())
            if legacy_factor is not None:
                ax.plot(
                    hours, wind_0 * legacy_factor**hours, color=colour, lw=1.1,
                    ls=(0, (4, 3)), alpha=0.75, zorder=3,
                )  # fmt: skip
            ax.plot(hours, model.step(wind_0, hours), color=colour, lw=2.0, zorder=4)
            ax.plot(
                centres, grouped.median().to_numpy(), "o", color=colour, ms=5.0,
                markeredgecolor=PALETTE["surface"], markeredgewidth=0.9, zorder=5,
            )  # fmt: skip
            handles.append(
                Line2D([], [], color=colour, lw=2.4, label=f"{low:.0f}-{min(high, 150):.0f} kt"
                       f"  (n={n_storms})")
            )  # fmt: skip

        style_handles = [
            Line2D(
                [], [], color=PALETTE["muted"], lw=2.0, label="fitted decay, with background wind"
            ),
            Line2D(
                [],
                [],
                color=PALETTE["muted"],
                lw=1.1,
                ls=(0, (4, 3)),
                label=f"legacy {legacy_factor:g}/h, no floor" if legacy_factor else "",
            ),  # fmt: skip
            Line2D(
                [],
                [],
                color=PALETTE["muted"],
                lw=0,
                marker="o",
                ms=5.0,
                markeredgecolor=PALETTE["surface"],
                markeredgewidth=0.9,
                label="observed median per 3 h",
            ),  # fmt: skip
        ]
        if legacy_factor is None:
            style_handles.pop(1)

        levels = ((64.0, "hurricane force"), (34.0, "tropical-storm force"))
        for level, caption in levels:
            ax.axhline(level, color=PALETTE["faint"], lw=0.8, ls=(0, (1, 3)), zorder=1)
            ax.annotate(
                f"{level:.0f} kt · {caption}",
                xy=(max_hours, level),
                xytext=(-2, 4),
                textcoords="offset points",
                fontsize=7.5,
                color=PALETTE["faint"],
                ha="right",
                va="bottom",
                zorder=1,
            )

        ax.set_xlim(0, max_hours)
        ax.set_ylim(0, None)
        ax.set_xlabel("Hours after landfall")
        ax.set_ylabel("Maximum sustained wind (kt)")
        first = _legend(ax, loc="upper right", title="WIND AT LANDFALL", handles=handles)
        ax.add_artist(first)
        # Hang the line-style key off the measured bottom of the intensity key, so the
        # two blocks never collide at any figure size.
        fig.canvas.draw()
        extent = first.get_window_extent(fig.canvas.get_renderer())
        below = extent.transformed(ax.transAxes.inverted()).y0 - 0.035
        second = _legend(
            ax, loc="upper right", bbox=(1.0, below), fontsize=8.0, handles=style_handles
        )
        # Give the key enough air above the highest reference line that it reads as a key
        # and not as another caption on that line.
        fig.canvas.draw()
        foot = (
            second.get_window_extent(fig.canvas.get_renderer())
            .transformed(ax.transAxes.inverted())
            .y0
        )
        ceiling = max(level for level, _ in levels) * 1.14
        top = ax.get_ylim()[1]
        if foot > 0.05 and foot * top < ceiling:
            ax.set_ylim(0, ceiling / foot)

        if title:
            if subtitle is None:
                subtitle = (
                    "Median observed wind per 3-hour bin with its inter-quartile band, "
                    "against the fitted model"
                )
            add_header(ax, title, subtitle, pad=10.0)
    return fig, ax
