"""Calibration figures: modelled-versus-observed scatter and calibrated curves.

Every figure here follows the house chart style: a two-level header
(:func:`natcat.plotting.style.add_header`), horizontal rules only, direct
labels at the end of a line instead of a boxed legend where there is room, and
the headline statistic in a small card rather than buried in a caption. All
colours are read from :data:`~natcat.plotting.style.PALETTE` at draw time, so
each function renders correctly in both the light and the dark theme.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
from matplotlib.colors import ListedColormap

from natcat.plotting.style import (
    PALETTE,
    add_header,
    format_currency_axis,
    style_context,
    wind_colormap,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

    from natcat.calibration.calibrator import CalibrationResult
    from natcat.calibration.hazard import HazardGridResult
    from natcat.calibration.wind_radii import WindFieldFit
    from natcat.vulnerability.base import VulnerabilityModel
    from natcat.vulnerability.value import ValueDependentVulnerability

__all__ = [
    "plot_calibration",
    "plot_damage_functions",
    "plot_hazard_grid",
    "plot_value_dependent_curves",
    "plot_wind_field_fit",
]


def _axes_size_points(ax: Axes) -> tuple[float, float]:
    """Width and height of an axes in typographic points, after a draw."""
    ax.figure.canvas.draw()
    bbox = ax.get_window_extent()
    scale = 72.0 / ax.figure.dpi
    return float(bbox.width) * scale, float(bbox.height) * scale


def _stat_card(
    ax: Axes,
    rows: Sequence[tuple[str, str]],
    *,
    loc: str = "upper left",
    width_points: float = 150.0,
    hero: bool = True,
) -> None:
    """A small inset card of ``(label, value)`` rows in a corner of a chart.

    The first row is the headline number when ``hero``. The card is laid out in
    points and converted to axes fractions, so its padding does not change with
    the figure size.
    """
    from matplotlib.patches import FancyBboxPatch

    label_size, value_size, hero_size = 6.8, 9.5, 15.0
    pad = 9.0
    width_pts, height_pts = _axes_size_points(ax)
    row_heights = [
        (hero_size if hero and i == 0 else value_size) * 1.05 + label_size * 1.35 + 4.0
        for i in range(len(rows))
    ]
    card_height = sum(row_heights) + 2 * pad - 4.0
    width = width_points / max(width_pts, 1.0)
    height = card_height / max(height_pts, 1.0)
    corners = {
        "upper left": (0.018, 0.982),
        "upper right": (0.982 - width, 0.982),
        "lower left": (0.018, 0.018 + height),
        "lower right": (0.982 - width, 0.018 + height),
    }
    if loc not in corners:
        raise ValueError(f"loc must be one of {sorted(corners)}, got {loc!r}")
    x, top = corners[loc]
    ax.add_patch(
        FancyBboxPatch(
            (x, top - height),
            width,
            height,
            boxstyle="round,pad=0,rounding_size=0.012",
            transform=ax.transAxes,
            facecolor=PALETTE["panel"],
            edgecolor=PALETTE["grid"],
            linewidth=0.8,
            alpha=0.94,
            zorder=20,
            clip_on=False,
        )
    )
    y = top - pad / max(height_pts, 1.0)
    for i, (label, value) in enumerate(rows):
        ax.text(
            x + pad / max(width_pts, 1.0),
            y,
            label.upper(),
            transform=ax.transAxes,
            fontsize=label_size,
            fontweight="medium",
            color=PALETTE["muted"],
            ha="left",
            va="top",
            zorder=21,
        )
        ax.text(
            x + pad / max(width_pts, 1.0),
            y - (label_size * 1.35) / max(height_pts, 1.0),
            value,
            transform=ax.transAxes,
            fontsize=hero_size if hero and i == 0 else value_size,
            fontweight="semibold",
            color=PALETTE["ink"],
            ha="left",
            va="top",
            zorder=21,
        )
        y -= row_heights[i] / max(height_pts, 1.0)


#: Candidate label offsets in points, tried in order: close first, then further
#: out where a leader line is drawn.
_LABEL_OFFSETS: tuple[tuple[float, float], ...] = (
    (6.0, 3.0),
    (-6.0, 3.0),
    (6.0, -9.0),
    (-6.0, -9.0),
    (0.0, 8.0),
    (0.0, -14.0),
    (16.0, 8.0),
    (-16.0, 8.0),
    (16.0, -12.0),
    (-16.0, -12.0),
    (24.0, 0.0),
    (-24.0, 0.0),
    (0.0, 20.0),
    (0.0, -24.0),
)


def _place_point_labels(
    ax: Axes,
    x: np.ndarray,
    y: np.ndarray,
    labels: Sequence[str],
    *,
    colors: Sequence[str],
    fontsize: float = 7.5,
    marker_radius: float = 4.5,
) -> None:
    """Annotate scattered points without letting the labels collide.

    For each point the first offset in :data:`_LABEL_OFFSETS` whose estimated
    text box overlaps neither an already-placed label nor any data point is
    used; when the chosen offset is far from the point, a hairline leader joins
    the two so the label is still unambiguous. Text extents are estimated from
    the font size rather than measured, which is accurate enough for short
    storm names and avoids a renderer round trip per candidate.
    """
    ax.figure.canvas.draw()
    points = ax.transData.transform(np.column_stack([x, y]))
    scale = 72.0 / ax.figure.dpi
    points = points * scale  # display pixels -> points
    order = np.argsort(-np.asarray(y, dtype=np.float64))
    taken: list[tuple[float, float, float, float]] = []

    def overlaps(box: tuple[float, float, float, float]) -> bool:
        for other in taken:
            if box[0] < other[2] and box[2] > other[0] and box[1] < other[3] and box[3] > other[1]:
                return True
        return False

    def hits_a_point(box: tuple[float, float, float, float]) -> bool:
        inside = (
            (points[:, 0] > box[0] - marker_radius)
            & (points[:, 0] < box[2] + marker_radius)
            & (points[:, 1] > box[1] - marker_radius)
            & (points[:, 1] < box[3] + marker_radius)
        )
        return bool(inside.any())

    for index in order:
        label = labels[index]
        width = len(label) * fontsize * 0.54
        height = fontsize * 1.1
        px, py = points[index]
        chosen = _LABEL_OFFSETS[0]
        for dx, dy in _LABEL_OFFSETS:
            left = px + dx if dx >= 0 else px + dx - width
            bottom = py + dy - height / 2 if abs(dy) < 6 else (py + dy if dy > 0 else py + dy)
            box = (left - 1.5, bottom - 1.0, left + width + 1.5, bottom + height + 1.0)
            if not overlaps(box) and not hits_a_point(box):
                chosen = (dx, dy)
                taken.append(box)
                break
        else:
            dx, dy = _LABEL_OFFSETS[-1]
            left = px + dx if dx >= 0 else px + dx - width
            taken.append((left, py + dy, left + width, py + dy + height))
        dx, dy = chosen
        far = (dx**2 + dy**2) ** 0.5 > 15.0
        ax.annotate(
            label,
            (x[index], y[index]),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=fontsize,
            color=colors[index],
            ha="left" if dx > 0 else "right" if dx < 0 else "center",
            va="bottom" if dy > 0 else "top" if dy < 0 else "center",
            zorder=8,
            annotation_clip=False,
            arrowprops=(
                {
                    "arrowstyle": "-",
                    "color": PALETTE["faint"],
                    "linewidth": 0.5,
                    "shrinkA": 1.0,
                    "shrinkB": 4.0,
                }
                if far
                else None
            ),
        )


def plot_calibration(
    result: CalibrationResult,
    *,
    ax: Axes | None = None,
    show_initial: bool = True,
    label_storms: bool = True,
    band_factor: float = 2.0,
    initial_label: str = "Before calibration",
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
    loo_factor_error: float | None = None,
) -> tuple[Figure, Axes]:
    """Modelled versus observed loss per storm, before and after calibration.

    One point per storm on a log-log plane with the 1:1 line and the
    factor-of-``band_factor`` band drawn quietly behind it. Storms that were
    part of the fit are filled, storms that were not are hollow, and a hairline
    joins each storm's starting loss to its calibrated one so the effect of the
    fit is visible per storm rather than only in the summary statistic. The
    headline errors sit in a small card.

    Parameters
    ----------
    result : CalibrationResult
        Output of :meth:`natcat.calibration.Calibrator.fit`. If its table
        carries a boolean ``in_fit`` column, storms that were not part of the
        fit are drawn as hollow markers.
    ax : matplotlib.axes.Axes, optional
        Axes to draw on; a new figure is created when omitted.
    show_initial : bool, default True
        Also draw the starting model's losses in grey.
    label_storms : bool, default True
        Annotate calibrated points with the storm name.
    band_factor : float, default 2.0
        Shade the band within this factor of the 1:1 line.
    initial_label : str, default "Before calibration"
        Legend label of the starting model's points.
    title : str, optional
        Headline of the two-level header.
    subtitle : str, optional
        Second header line; a default describing the axes is used when a
        ``title`` is given without one.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.
    loo_factor_error : float, optional
        Leave-one-out typical factor error, shown in the statistics card
        beside the in-sample one when given.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.6, 6.9))
        else:
            fig = ax.figure

        table = result.table
        observed = table["observed"].to_numpy(dtype=np.float64)
        modelled = table["modelled"].to_numpy(dtype=np.float64)
        initial = table["modelled_initial"].to_numpy(dtype=np.float64)
        everything = np.concatenate([observed, modelled, initial if show_initial else modelled])
        lo = float(everything.min()) / 2.6
        hi = float(everything.max()) * 2.6
        line = np.array([lo, hi])

        ax.fill_between(
            line, line / band_factor, line * band_factor, color=PALETTE["accent"],
            alpha=0.07, lw=0, zorder=0,
        )  # fmt: skip
        ax.plot(line, line, color=PALETTE["faint"], lw=1.0, zorder=1)
        in_fit = (
            table["in_fit"].to_numpy(dtype=bool)
            if "in_fit" in table.columns
            else np.ones(len(table), dtype=bool)
        )
        if show_initial:
            for x_, start, end in zip(observed, initial, modelled, strict=True):
                ax.plot(
                    [x_, x_], [start, end], color=PALETTE["faint"], lw=0.7, alpha=0.55, zorder=2
                )
            ax.scatter(
                observed, initial, s=20, color=PALETTE["faint"], alpha=0.85, linewidth=0,
                label=initial_label, zorder=3,
            )  # fmt: skip
        ax.scatter(
            observed[in_fit], modelled[in_fit], s=52, color=PALETTE["accent"],
            edgecolor=PALETTE["surface"], linewidth=0.9, zorder=5,
            label="Fitted: wind-driven damage",
        )  # fmt: skip
        if not in_fit.all():
            ax.scatter(
                observed[~in_fit], modelled[~in_fit], s=52, facecolor=PALETTE["surface"],
                edgecolor=PALETTE["accent"], linewidth=1.4, zorder=5,
                label="Not fitted: total includes surge and flood",
            )  # fmt: skip

        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
        ax.grid(axis="both", color=PALETTE["grid"], linewidth=0.7)
        ax.tick_params(axis="x", which="minor", length=0)
        format_currency_axis(ax, axis="x")
        format_currency_axis(ax, axis="y")
        ax.set_xlabel("Observed loss (reference-year USD)")
        ax.set_ylabel("Modelled ground-up loss (USD)")

        # Inline labels on the reference lines, instead of two legend entries
        # the reader has to map back onto the geometry.
        span = np.log10(hi) - np.log10(lo)
        anchor = 10 ** (np.log10(lo) + 0.28 * span)
        ax.text(
            anchor, anchor, "modelled = observed", rotation=45, rotation_mode="anchor",
            transform_rotates_text=True, ha="left", va="bottom", fontsize=7.5,
            color=PALETTE["muted"], zorder=2,
        )  # fmt: skip
        band_anchor = 10 ** (np.log10(lo) + 0.10 * span)
        ax.text(
            band_anchor, band_anchor / band_factor,
            f"within a factor of {band_factor:g}", rotation=45, rotation_mode="anchor",
            transform_rotates_text=True, ha="left", va="top", fontsize=7.5,
            color=PALETTE["faint"], zorder=2,
        )  # fmt: skip

        if label_storms:
            colours = [PALETTE["ink"] if fit else PALETTE["muted"] for fit in in_fit]
            _place_point_labels(ax, observed, modelled, list(table["name"]), colors=colours)

        rows = [("Typical factor error", f"{10**result.rmse_log10:.2f}×")]
        if loo_factor_error is not None:
            rows.append(("Leave-one-out", f"{loo_factor_error:.2f}×"))
        rows.append(("Before calibration", f"{10 ** np.sqrt(result.initial_objective):.2f}×"))
        rows.append(("Storms", f"{int(in_fit.sum())} fitted of {len(table)}"))
        _stat_card(ax, rows, loc="upper left", width_points=132.0)

        legend = ax.legend(
            loc="lower right", fontsize=8.5, frameon=False, handletextpad=0.6,
            labelspacing=0.7, borderpad=0.0, scatterpoints=1,
        )  # fmt: skip
        for text in legend.get_texts():
            text.set_color(PALETTE["ink"])

        if title:
            add_header(
                ax,
                title,
                subtitle or "One point per storm, log scale; the hairline is the move the fit made",
            )
    return fig, ax


def plot_value_dependent_curves(
    model: ValueDependentVulnerability,
    *,
    tivs: Sequence[float] = (1e5, 1e6, 1e7, 1e8, 1e9),
    reference: object | None = None,
    ax: Axes | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Damage-ratio curves of a value-dependent model for several tile values.

    Parameters
    ----------
    model : ValueDependentVulnerability
        Model to draw.
    tivs : sequence of float, default (1e5, ..., 1e9)
        Tile values (USD) to draw one curve for each.
    reference : VulnerabilityModel, optional
        A model to draw as a dashed reference (e.g. the uncalibrated
        ``WindVulnerability("Frame")``).
    ax : matplotlib.axes.Axes, optional
    title : str, optional
        Headline of the two-level header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.6, 4.6))
        else:
            fig = ax.figure

        winds = np.linspace(20.0, 180.0, 321)
        # One hue in as many steps as there are curves: the tile value is an
        # ordered quantity, so the series colours are a ramp, not a category set.
        ramp = wind_colormap(max(len(tivs), 2))
        for i, tiv in enumerate(tivs):
            colour = ramp(0.12 + 0.76 * i / max(len(tivs) - 1, 1))
            values = model.damage_ratio(winds, tiv=np.full(winds.shape, tiv))
            ax.plot(winds, values, color=colour, lw=1.9, label=f"${tiv:,.0f} tile", zorder=4)
        if reference is not None:
            ax.plot(
                winds, reference.damage_ratio(winds), color=PALETTE["muted"], lw=1.4, ls="--",
                label="Reference curve", zorder=3,
            )  # fmt: skip
        ax.axvline(model.threshold_kt, color=PALETTE["grid"], lw=1.0, zorder=1)
        ax.annotate(
            f"no damage below {model.threshold_kt:.0f} kt",
            (model.threshold_kt, 0.10), xytext=(5, 0), textcoords="offset points",
            fontsize=7.5, color=PALETTE["muted"], ha="left", va="center",
        )  # fmt: skip
        ax.set_xlim(20, 180)
        ax.set_ylim(0, 1.02)
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        ax.set_xlabel("Maximum sustained wind (kt)")
        ax.set_ylabel("Mean damage ratio")
        legend = ax.legend(
            loc="upper left", fontsize=8.5, frameon=False, handlelength=1.6, labelspacing=0.55
        )
        for text in legend.get_texts():
            text.set_color(PALETTE["ink"])
        if title:
            add_header(ax, title, subtitle or "Mean damage ratio by tile value")
    return fig, ax


def plot_hazard_grid(
    result: HazardGridResult,
    *,
    ax: Axes | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """Heat map of the calibrated factor error over the hazard-parameter grid.

    Parameters
    ----------
    result : HazardGridResult
        Output of :func:`natcat.calibration.calibrate_hazard_grid`.
    ax : matplotlib.axes.Axes, optional
    title : str, optional
        Headline of the two-level header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    with style_context(theme):
        import matplotlib as mpl
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.2, 4.6))
        else:
            fig = ax.figure

        table = result.table
        exponents = sorted(table["decay_exponent"].unique())
        asymmetries = sorted(table["asymmetry_factor"].unique())
        grid = table.pivot(
            index="asymmetry_factor", columns="decay_exponent", values="factor_error"
        ).reindex(index=asymmetries, columns=exponents)
        values = grid.to_numpy()
        # Reversed sequential ramp: the smallest factor error, the one the reader
        # is looking for, gets the brightest cell on either ground.
        cmap = ListedColormap(
            mpl.colormaps["cividis_r"](np.linspace(0.0, 0.86, 256)), name="natcat_grid"
        )
        image = ax.imshow(values, origin="lower", cmap=cmap, aspect="auto", interpolation="nearest")
        ax.set_xticks(range(len(exponents)), [f"{e:g}" for e in exponents])
        ax.set_yticks(range(len(asymmetries)), [f"{a:g}" for a in asymmetries])
        ax.set_xlabel("Rankine decay exponent")
        ax.set_ylabel("Motion asymmetry factor")
        norm = image.norm
        for i in range(len(asymmetries)):
            for j in range(len(exponents)):
                value = values[i, j]
                if not np.isfinite(value):
                    continue
                red, green, blue, _ = cmap(norm(value))
                luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
                ax.text(
                    j, i, f"{value:.2f}×", ha="center", va="center", fontsize=8,
                    color="#10161F" if luminance > 0.55 else "#F4F7FC",
                )  # fmt: skip
        best_e, best_a = (
            result.best_hazard["decay_exponent"],
            result.best_hazard["asymmetry_factor"],
        )
        ax.scatter(
            [exponents.index(best_e)], [asymmetries.index(best_a)], s=620, marker="s",
            facecolor="none", edgecolor=PALETTE["accent_orange"], linewidth=2.0, zorder=5,
        )  # fmt: skip
        ax.annotate(
            "best", (exponents.index(best_e), asymmetries.index(best_a)),
            xytext=(0, 17), textcoords="offset points", ha="center", va="bottom",
            fontsize=7.5, fontweight="medium", color=PALETTE["accent_orange"],
        )  # fmt: skip
        bar = fig.colorbar(image, ax=ax, fraction=0.040, pad=0.03)
        bar.outline.set_visible(False)
        bar.ax.tick_params(labelsize=7.5, length=0, colors=PALETTE["muted"])
        bar.ax.set_title(
            "Factor error", loc="left", fontsize=8, color=PALETTE["ink"], fontweight="medium",
            pad=6,
        )  # fmt: skip
        ax.grid(False)
        ax.tick_params(length=0)
        if title:
            add_header(
                ax,
                title,
                subtitle or "Typical factor error after recalibrating the damage curve",
            )
    return fig, ax


def plot_damage_functions(
    model: VulnerabilityModel,
    *,
    literature: dict[str, float] | None = None,
    legacy: VulnerabilityModel | None = None,
    interval: tuple[float, float] | None = None,
    ax: Axes | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, Axes]:
    """The calibrated damage function against the published range.

    The two curves are labelled where they end instead of in a legend box, and
    the two uncertainty bands get a small colour-chip key in the empty upper
    left, so nothing overlaps the curves.

    Parameters
    ----------
    model : EmanuelVulnerability
        Calibrated model (needs ``v_thresh_kt`` and ``with_params``).
    literature : dict, optional
        ``label -> v_half (kt)`` of published curves; the band between the
        lowest and the highest is shaded. Defaults to
        :data:`natcat.vulnerability.LITERATURE_V_HALF_KT`.
    legacy : VulnerabilityModel, optional
        An earlier model to draw dashed for comparison.
    interval : tuple of float, optional
        ``(low, high)`` uncertainty interval of the fitted ``v_half`` (kt),
        drawn as a lighter band around the calibrated curve.
    ax : matplotlib.axes.Axes, optional
    title : str, optional
        Headline of the two-level header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    from natcat.vulnerability.emanuel import LITERATURE_V_HALF_KT

    literature = dict(LITERATURE_V_HALF_KT if literature is None else literature)
    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.8, 4.8))
        else:
            fig = ax.figure

        top_wind = 200.0
        winds = np.linspace(20.0, top_wind, 361)
        keys: list[tuple[str, str]] = []
        if literature:
            low = model.with_params(v_half_kt=max(literature.values())).damage_ratio(winds)
            high = model.with_params(v_half_kt=min(literature.values())).damage_ratio(winds)
            # Outlined rather than only filled: the two bands overlap, and two
            # translucent fills on top of each other read as a third colour.
            ax.fill_between(
                winds, low, high, color=PALETTE["accent_orange"], alpha=0.07, lw=0, zorder=3
            )
            for edge in (low, high):
                ax.plot(winds, edge, color=PALETTE["accent_orange"], lw=1.0, alpha=0.85, zorder=3)
            keys.append(
                (
                    PALETTE["accent_orange"],
                    f"Published USA curves (v_half {min(literature.values()):.0f}"
                    f"–{max(literature.values()):.0f} kt)",
                )
            )
        if interval is not None:
            ax.fill_between(
                winds,
                model.with_params(v_half_kt=interval[1]).damage_ratio(winds),
                model.with_params(v_half_kt=interval[0]).damage_ratio(winds),
                color=PALETTE["accent"], alpha=0.17, lw=0, zorder=2,
            )  # fmt: skip
            keys.append(
                (
                    PALETTE["accent"],
                    f"Bootstrap 90 % interval ({interval[0]:.0f}–{interval[1]:.0f} kt)",
                )
            )
        if legacy is not None:
            legacy_values = legacy.damage_ratio(winds)
            ax.plot(winds, legacy_values, color=PALETTE["muted"], lw=1.5, ls=(0, (5, 3)), zorder=4)
            ax.annotate(
                "natcat 0.1 logistic\n$10M tile, loss-tuned",
                (top_wind, float(np.asarray(legacy_values)[-1])),
                xytext=(-6, -6), textcoords="offset points", ha="right", va="top",
                fontsize=8.5, color=PALETTE["muted"], linespacing=1.4,
            )  # fmt: skip
        calibrated = np.asarray(model.damage_ratio(winds))
        ax.plot(winds, calibrated, color=PALETTE["accent"], lw=2.2, zorder=5)
        ax.annotate(
            f"Calibrated\nv_half {model.v_half_kt:.0f} kt",
            (top_wind, float(calibrated[-1])), xytext=(-6, 6), textcoords="offset points",
            ha="right", va="bottom", fontsize=8.5, fontweight="medium", color=PALETTE["ink"],
            linespacing=1.4,
        )  # fmt: skip
        ax.axvline(model.v_thresh_kt, color=PALETTE["grid"], lw=1.0, zorder=1)
        ax.annotate(
            f"no damage\nbelow {model.v_thresh_kt:.0f} kt", (model.v_thresh_kt, 0.30),
            xytext=(-6, 0), textcoords="offset points", ha="right", va="center",
            fontsize=8, color=PALETTE["muted"], linespacing=1.4,
        )  # fmt: skip

        _chip_key(ax, keys, x=0.012, y=0.985)

        ax.set_xlim(20, top_wind)
        ax.set_ylim(0, 1.02)
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        ax.set_xlabel("Maximum 1-minute sustained wind (kt)")
        ax.set_ylabel("Mean damage ratio")
        if title:
            add_header(
                ax,
                title,
                subtitle or "Share of a tile's value lost, against the published range",
            )
    return fig, ax


def _chip_key(
    ax: Axes,
    entries: Sequence[tuple[str, str]],
    *,
    x: float = 0.012,
    y: float = 0.985,
    fontsize: float = 8.5,
) -> None:
    """A frameless key of colour chips with ink-coloured text, in axes fractions."""
    from matplotlib.patches import Rectangle

    width_pts, height_pts = _axes_size_points(ax)
    chip_w, chip_h = 9.0 / width_pts, 8.0 / height_pts
    step = (fontsize * 1.75) / height_pts
    for i, (colour, label) in enumerate(entries):
        top = y - i * step
        ax.add_patch(
            Rectangle(
                (x, top - chip_h),
                chip_w,
                chip_h,
                transform=ax.transAxes,
                facecolor=colour,
                edgecolor="none",
                alpha=0.55,
                clip_on=False,
                zorder=6,
            )
        )
        ax.text(
            x + chip_w + 6.0 / width_pts,
            top - chip_h / 2,
            label,
            transform=ax.transAxes,
            fontsize=fontsize,
            color=PALETTE["ink"],
            ha="left",
            va="center",
            zorder=6,
        )


def plot_wind_field_fit(
    radii,
    fit: WindFieldFit,
    *,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Decay-exponent relation and wind-radius bias, before and after the fit.

    Left: the exponent implied by every observed wind radius, as medians per
    Saffir-Simpson category, against the fitted relation and the single
    exponent of natcat 0.1. Right: median ratio of modelled to observed wind
    radius per category for both wind fields; one is unbiased, above one is
    too wide. One header heads the figure; each panel keeps a quiet title.

    Parameters
    ----------
    radii : pandas.DataFrame
        Output of :func:`natcat.calibration.load_wind_radii`.
    fit : WindFieldFit
        Output of :func:`natcat.calibration.fit_wind_field`.
    title : str, optional
        Headline of the figure header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.
    """
    import pandas as pd

    from natcat.calibration.wind_radii import QUADRANTS, model_wind_radii, wind_radii_error

    fitted = wind_radii_error(
        radii,
        model_wind_radii(
            radii, intercept=fit.intercept, slope=fit.slope,
            asymmetry_factor=fit.asymmetry_factor,
        ),
    )  # fmt: skip
    legacy = wind_radii_error(
        radii,
        model_wind_radii(radii, exponent=0.5, asymmetry_factor=0.3, vmax_includes_motion=False),
    )
    observed = radii[list(QUADRANTS)].where(radii[list(QUADRANTS)] > 0).mean(axis=1)
    usable = observed > radii["rmw"]
    implied = np.log(radii["vmax"] / radii["threshold"])[usable] / np.log(
        observed[usable] / radii["rmw"][usable]
    )
    bins = np.arange(60.0, 170.0, 10.0)
    centres = 0.5 * (bins[:-1] + bins[1:])
    grouped = implied.groupby(pd.cut(radii["vmax"][usable], bins), observed=False)
    medians, counts = grouped.median().to_numpy(), grouped.size().to_numpy()

    with style_context(theme):
        import matplotlib.pyplot as plt

        # No layout engine: the header and the panel titles are annotations that
        # overhang their axes, and both tight and constrained layout would shrink
        # the panels to fit them, opening a gutter between the two.
        fig, axes = plt.subplots(1, 2, figsize=(10.6, 4.6))
        fig.subplots_adjust(left=0.065, right=0.99, top=0.80, bottom=0.135, wspace=0.24)
        ax = axes[0]
        shown = counts >= 20
        ax.axhline(0.5, color=PALETTE["muted"], lw=1.4, ls=(0, (5, 3)), zorder=3)
        ax.annotate(
            "natcat 0.1: one exponent 0.5,\ntuned on losses", (170.0, 0.5),
            xytext=(0, -8), textcoords="offset points", ha="right", va="top",
            fontsize=8.5, color=PALETTE["muted"], linespacing=1.4,
        )  # fmt: skip
        winds = np.linspace(60.0, 165.0, 50)
        fitted_line = fit.intercept + fit.slope * (winds - 100.0) / 100.0
        ax.plot(winds, fitted_line, color=PALETTE["accent"], lw=2.2, zorder=4)
        ax.annotate(
            "natcat 0.2: fitted\nto wind radii", (winds[-1], float(fitted_line[-1])),
            xytext=(-4, 6), textcoords="offset points", ha="right", va="bottom",
            fontsize=8.5, fontweight="medium", color=PALETTE["ink"], linespacing=1.4,
        )  # fmt: skip
        ax.scatter(
            centres[shown], medians[shown], s=44, color=PALETTE["ink"],
            edgecolor=PALETTE["surface"], linewidth=0.8, zorder=5,
        )  # fmt: skip
        ax.annotate(
            "Implied by observed\nwind radii (median per 10 kt)",
            (centres[shown][0], medians[shown][0]), xytext=(8, -4), textcoords="offset points",
            ha="left", va="top", fontsize=8.5, color=PALETTE["ink"], linespacing=1.4,
        )  # fmt: skip
        ax.set_xlabel("Maximum sustained wind (kt)")
        ax.set_ylabel("Decay exponent outside the eyewall")
        ax.set_xlim(58.0, 172.0)
        ax.set_ylim(0.3, 0.9)
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        _panel_title(ax, "Intense storms decay faster")

        ax = axes[1]
        labels = list(fitted["by_category"])
        x = np.arange(len(labels))
        old = [legacy["by_category"][k] for k in labels]
        new = [fitted["by_category"][k] for k in labels]
        ax.axhline(1.0, color=PALETTE["faint"], lw=1.0, zorder=2)
        ax.plot(
            x, old, color=PALETTE["muted"], lw=1.5, ls=(0, (5, 3)), marker="s", ms=6,
            markeredgecolor=PALETTE["surface"], markeredgewidth=0.8, zorder=3,
        )  # fmt: skip
        ax.plot(
            x, new, color=PALETTE["accent"], lw=2.2, marker="o", ms=7,
            markeredgecolor=PALETTE["surface"], markeredgewidth=0.9, zorder=4,
        )  # fmt: skip
        for xi, value in zip(x, old, strict=True):
            ax.annotate(f"{value:.2f}", (xi, value), xytext=(0, 8), textcoords="offset points",
                        ha="center", fontsize=8, color=PALETTE["muted"])  # fmt: skip
        for xi, value in zip(x, new, strict=True):
            ax.annotate(
                f"{value:.2f}",
                (xi, value),
                xytext=(0, -9),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=8,
                color=PALETTE["ink"],
                # The label can sit on the 1.0 rule; mask the rule behind it.
                bbox={"facecolor": PALETTE["surface"], "edgecolor": "none", "pad": 1.0},
            )
        ax.annotate(
            "natcat 0.1", (x[-1], old[-1]), xytext=(0, 23), textcoords="offset points",
            ha="center", va="bottom", fontsize=8.5, color=PALETTE["muted"],
        )  # fmt: skip
        ax.annotate(
            "natcat 0.2", (x[-1], new[-1]), xytext=(-6, 12), textcoords="offset points",
            ha="right", va="bottom", fontsize=8.5, fontweight="medium", color=PALETTE["ink"],
        )  # fmt: skip
        ax.set_xticks(x, labels)
        ax.set_xlim(-0.4, len(labels) - 0.6)
        ax.set_xlabel("Saffir-Simpson category")
        ax.set_ylabel("Modelled / observed wind radius")
        ax.set_ylim(0.8, 2.26)
        ax.grid(axis="y", color=PALETTE["grid"], linewidth=0.7)
        ax.grid(axis="x", visible=False)
        _panel_title(ax, "Wind-field width against NHC wind radii")

        if title:
            add_header(
                axes[0],
                title,
                subtitle or "Fitted to observed wind radii only; no loss data enters",
                pad=24.0,
            )
    return fig, axes


def _panel_title(ax: Axes, text: str, *, pad: float = 7.0) -> None:
    """A quiet per-panel title above the axes, for multi-panel figures."""
    ax.set_title("")
    ax.annotate(
        text,
        xy=(0.0, 1.0),
        xycoords="axes fraction",
        xytext=(0.0, pad),
        textcoords="offset points",
        fontsize=9.5,
        fontweight="medium",
        color=PALETTE["ink"],
        ha="left",
        va="bottom",
        annotation_clip=False,
    )
