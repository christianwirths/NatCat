"""Calibration figures: modelled-versus-observed scatter and calibrated curves.

Every figure here follows the house journal style: a two-level header
(:func:`natcat.plotting.style.add_header`) whose title describes what is
plotted and whose subtitle carries the data basis, thin left/bottom spines with
outward ticks, a light horizontal grid, frameless keys, panel letters on
multi-panel figures, and statistics as small-type tables rather than cards.
Uncertainty is drawn where the fit carries it (bootstrap intervals,
inter-quartile ranges, cross-validation spread). All colours are read from
:data:`~natcat.plotting.style.PALETTE` at draw time, and every text element
uses the ``ink`` or ``muted`` colour, so each function reads on white, on
GitHub dark and on MkDocs slate alike.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
from matplotlib.colors import ListedColormap

from natcat.plotting.style import (
    PALETTE,
    add_header,
    add_panel_label,
    format_currency_axis,
    journal_axes,
    mark_saffir_simpson,
    style_context,
    wind_colormap,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from matplotlib.offsetbox import AnchoredOffsetbox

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


#: Unit directions of the eight candidate label positions around a marker, tried
#: in order (right, left, the four diagonals, above, below), with the text
#: alignment that keeps the label's near corner or edge on the marker's side.
_LABEL_DIRECTIONS: tuple[tuple[float, float, str, str], ...] = (
    (1.0, 0.0, "left", "center"),
    (-1.0, 0.0, "right", "center"),
    (0.72, 0.72, "left", "bottom"),
    (-0.72, 0.72, "right", "bottom"),
    (0.72, -0.72, "left", "top"),
    (-0.72, -0.72, "right", "top"),
    (0.0, 1.0, "center", "bottom"),
    (0.0, -1.0, "center", "top"),
)


def _aligned_box(
    px: float, py: float, width: float, height: float, ha: str, va: str, pad: float
) -> tuple[float, float, float, float]:
    """Extent ``(x0, y0, x1, y1)`` of a text anchored at ``(px, py)``, grown by ``pad``."""
    left = px if ha == "left" else px - width if ha == "right" else px - width / 2
    bottom = py if va == "bottom" else py - height if va == "top" else py - height / 2
    return (left - pad, bottom - pad, left + width + pad, bottom + height + pad)


def _boxes_overlap(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _circles_hit_box(centres: np.ndarray, radii: np.ndarray, box: tuple[float, ...]) -> bool:
    """Whether any circle (display coordinates) intersects an axis-aligned box."""
    if not len(centres):
        return False
    nearest_x = np.clip(centres[:, 0], box[0], box[2])
    nearest_y = np.clip(centres[:, 1], box[1], box[3])
    gap2 = (centres[:, 0] - nearest_x) ** 2 + (centres[:, 1] - nearest_y) ** 2
    return bool((gap2 < radii**2).any())


def _sample_polyline(ax: Axes, xy: np.ndarray, step_px: float) -> np.ndarray:
    """Points every ``step_px`` pixels along a polyline given in data coordinates."""
    display = ax.transData.transform(np.asarray(xy, dtype=np.float64))
    samples = [display[:1]]
    for start, end in zip(display[:-1], display[1:], strict=True):
        length = float(np.hypot(*(end - start)))
        count = max(int(length / step_px), 1)
        t = np.linspace(0.0, 1.0, count + 1)[1:, None]
        samples.append(start + t * (end - start))
    return np.vstack(samples)


def _place_point_labels(
    ax: Axes,
    x: np.ndarray,
    y: np.ndarray,
    labels: Sequence[str],
    *,
    colors: Sequence[str],
    fontsize: float = 7.5,
    marker_radius: float = 4.5,
    obstacles: np.ndarray | None = None,
    required: Sequence[bool] | np.ndarray | None = None,
    avoid: Sequence = (),
    lines: Sequence[np.ndarray] = (),
    soft_lines: Sequence[np.ndarray] = (),
    last_resort: bool = True,
    clearance_points: float = 3.0,
    created: list | None = None,
    fontweight: str = "normal",
    skip: Sequence[bool] | np.ndarray | None = None,
    groups: Sequence[int] | np.ndarray | None = None,
) -> list[int]:
    """Label scattered points directly beside their marker, without collisions.

    Each label is tried at the eight positions of :data:`_LABEL_DIRECTIONS`
    around its marker, just clear of it; the first whose text box, measured in
    display coordinates after a draw, stays inside the axes and touches no
    placed label, no marker, no ``obstacles`` point (an ``(n, 2)`` array in
    data coordinates, e.g. the starting losses), no artist in ``avoid`` (a
    legend, a table) and no polyline in ``lines`` is used. There are no leader
    lines. Every label first keeps a margin of ``clearance_points`` from every
    other marker, so none can be read as a neighbour's; labels that are not
    ``required`` are left out when no such position is free. A ``required``
    label may, failing that, cross the ``soft_lines`` (e.g. the 1:1 line),
    still keeping the margin, and then, only if ``last_resort``, drop the margin
    and finally take the least-crowded position. Labels need no halo, since
    nothing lies under them. The annotations drawn are appended to ``created``
    when a list is given. Points flagged in ``skip`` are markers to keep clear
    of but get no label. Points sharing a ``groups`` id (overlapping markers
    that take one label) need no margin from each other's markers.

    Returns
    -------
    list of int
        Indices of the points that received a label.
    """
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    px_per_pt = fig.dpi / 72.0
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    must = np.zeros(len(x), dtype=bool) if required is None else np.asarray(required, dtype=bool)
    points = ax.transData.transform(np.column_stack([x, y]))
    radius = marker_radius * px_per_pt

    circles = [points]
    radii = [np.full(len(points), radius)]
    if obstacles is not None and len(obstacles):
        circles.append(ax.transData.transform(np.asarray(obstacles, dtype=np.float64)))
        radii.append(np.full(len(obstacles), 0.6 * radius))
    for line in lines:
        sampled = _sample_polyline(ax, line, 1.5 * px_per_pt)
        circles.append(sampled)
        radii.append(np.full(len(sampled), 0.8 * px_per_pt))
    hard_centres, hard_radii = np.vstack(circles), np.concatenate(radii)
    # Optional labels also keep a clear margin from every other marker, so a
    # name can never be read as belonging to a neighbour.
    clearance = np.zeros(len(hard_centres))
    clearance[: len(points)] = clearance_points * px_per_pt
    soft = [_sample_polyline(ax, line, 1.5 * px_per_pt) for line in soft_lines]
    soft_centres = np.vstack(soft) if soft else np.empty((0, 2))
    soft_radii = np.full(len(soft_centres), 0.8 * px_per_pt)

    frame = ax.get_window_extent(renderer)
    taken = [tuple(artist.get_window_extent(renderer).extents) for artist in avoid]
    gap = radius + 1.8 * px_per_pt
    pad = 1.0 * px_per_pt

    def candidates(index: int, width: float, height: float):
        px, py = points[index]
        for ux, uy, ha, va in _LABEL_DIRECTIONS:
            box = _aligned_box(px + ux * gap, py + uy * gap, width, height, ha, va, pad)
            yield (ux, uy, ha, va), box

    def clashes(box: tuple[float, ...], index: int, strict: bool, margin_on: bool = True) -> int:
        inside = (
            box[0] >= frame.x0 and box[2] <= frame.x1 and box[1] >= frame.y0
            and box[3] <= frame.y1
        )  # fmt: skip
        count = 0 if inside else 1
        count += sum(_boxes_overlap(box, other) for other in taken)
        # The label's own marker lies outside every candidate box by construction.
        keep = np.ones(len(hard_centres), dtype=bool)
        keep[index] = False
        margin = clearance.copy() if margin_on else np.zeros(len(hard_centres))
        if group_ids is not None:
            margin[: len(points)][group_ids == group_ids[index]] = 0.0
        margin = margin[keep]
        count += _circles_hit_box(hard_centres[keep], hard_radii[keep] + margin, box)
        if strict:
            count += _circles_hit_box(soft_centres, soft_radii, box)
        return count

    placed: list[int] = []
    skipped = np.zeros(len(x), dtype=bool) if skip is None else np.asarray(skip, dtype=bool)
    group_ids = None if groups is None else np.asarray(groups)
    order = sorted(np.flatnonzero(~skipped), key=lambda i: (not must[i], -y[i]))
    for index in order:
        probe = ax.text(0, 0, labels[index], fontsize=fontsize, transform=None)
        extent = probe.get_window_extent(renderer)
        probe.remove()
        options = list(candidates(index, extent.width, extent.height))
        chosen = next((opt for opt, box in options if not clashes(box, index, True)), None)
        if chosen is None and must[index]:
            chosen = next((opt for opt, box in options if not clashes(box, index, False)), None)
            if chosen is None and last_resort:
                chosen = next(
                    (opt for opt, box in options if not clashes(box, index, False, False)), None
                )
                if chosen is None:
                    chosen = min(options, key=lambda item: clashes(item[1], index, True))[0]
        if chosen is None:
            continue
        box = dict(options)[chosen]
        taken.append(box)
        placed.append(index)
        ux, uy, ha, va = chosen
        artist = ax.annotate(
            labels[index],
            (x[index], y[index]),
            xytext=(ux * gap / px_per_pt, uy * gap / px_per_pt),
            textcoords="offset points",
            fontsize=fontsize,
            color=colors[index],
            ha=ha,
            va=va,
            zorder=8,
            annotation_clip=False,
            fontweight=fontweight,
        )
        if created is not None:
            created.append(artist)
    return placed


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
    reference_year: int | None = None,
) -> tuple[Figure, Axes]:
    """Modelled versus observed loss per storm, before and after calibration.

    One point per storm on a log-log plane with the 1:1 line and the
    factor-of-``band_factor`` band drawn quietly behind it. Storms that were
    part of the fit are filled, storms that were not are hollow, and a hairline
    joins each storm's starting loss to its calibrated one so the effect of the
    fit is visible per storm rather than only in the summary statistic. The
    error statistics sit in a small table in the empty upper-left corner, in
    the type size of the tick labels.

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
        Name storms directly beside their calibrated marker, without leader
        lines, wherever the name fits clear of every other label, marker,
        hairline and the key. A storm whose name does not fit cleanly gets a
        small number beside its marker instead, and the numbers are listed
        under the statistics table, so every storm shown is identified.
    band_factor : float, default 2.0
        Shade the band within this factor of the 1:1 line.
    initial_label : str, default "Before calibration"
        Legend label of the starting model's points.
    title : str, optional
        Title of the two-level header.
    subtitle : str, optional
        Second header line (data basis); a default describing the axes is used
        when a ``title`` is given without one.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.
    loo_factor_error : float, optional
        Leave-one-out typical factor error, shown in the statistics table
        beside the in-sample one when given.
    reference_year : int, optional
        Price year of both losses; the axes then read "(<year> USD)" rather
        than "(reference-year USD)" and "(USD)".

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    from natcat.plotting.style import log_ticks

    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.0, 6.9))
        else:
            fig = ax.figure
        _journal_axes(ax)
        ink, muted, accent = PALETTE["ink"], PALETTE["muted"], PALETTE["accent"]

        table = result.table
        observed = table["observed"].to_numpy(dtype=np.float64)
        modelled = table["modelled"].to_numpy(dtype=np.float64)
        initial = table["modelled_initial"].to_numpy(dtype=np.float64)
        everything = np.concatenate([observed, modelled, initial if show_initial else modelled])
        lo = float(everything.min()) / 2.6
        hi = float(everything.max()) * 2.6
        line = np.array([lo, hi])

        ax.fill_between(
            line, line / band_factor, line * band_factor, color=accent, alpha=0.08, lw=0, zorder=0,
        )  # fmt: skip
        ax.plot(line, line, color=muted, lw=0.9, zorder=1)
        in_fit = (
            table["in_fit"].to_numpy(dtype=bool)
            if "in_fit" in table.columns
            else np.ones(len(table), dtype=bool)
        )
        if show_initial:
            for x_, start, end in zip(observed, initial, modelled, strict=True):
                ax.plot([x_, x_], [start, end], color=PALETTE["spine"], lw=0.6, zorder=2)
            ax.scatter(
                observed, initial, s=16, color=PALETTE["spine"], linewidth=0,
                label=initial_label, zorder=3,
            )  # fmt: skip
        ax.scatter(
            observed[in_fit], modelled[in_fit], s=40, color=accent,
            edgecolor=PALETTE["surface"], linewidth=0.8, zorder=5,
            label="Calibrated, fitted storm (wind-driven damage)",
        )  # fmt: skip
        if not in_fit.all():
            ax.scatter(
                observed[~in_fit], modelled[~in_fit], s=40, facecolor=PALETTE["surface"],
                edgecolor=accent, linewidth=1.3, zorder=5,
                label="Calibrated, not fitted (reported total includes surge and flood)",
            )  # fmt: skip

        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
        log_ticks(ax, "both")
        format_currency_axis(ax, axis="x")
        format_currency_axis(ax, axis="y")
        unit = f"{reference_year} USD" if reference_year else "reference-year USD"
        ax.set_xlabel(f"Observed loss ({unit})")
        ax.set_ylabel(f"Modelled ground-up loss ({unit})")

        # The 1:1 line is named horizontally where it leaves the plot; the
        # band gets a key entry rather than text rotated along the diagonal.
        span = np.log10(hi) - np.log10(lo)
        end = 10 ** (np.log10(lo) + 0.965 * span)
        one_to_one = ax.annotate(
            "1:1", (end, end), xytext=(-5, 0), textcoords="offset points", ha="right",
            va="center", fontsize=7.5, color=muted, zorder=6,
        )  # fmt: skip

        rows = [("Typical factor error, in sample", f"{10**result.rmse_log10:.2f}×")]
        if loo_factor_error is not None:
            rows.append(("Leave-one-out", f"{loo_factor_error:.2f}×"))
        rows.append(("Before calibration", f"{10 ** np.sqrt(result.initial_objective):.2f}×"))
        rows.append(("Storms fitted / shown", f"{int(in_fit.sum())} / {len(table)}"))
        stats = _stat_table(ax, rows)

        handles, _ = ax.get_legend_handles_labels()
        if show_initial:
            handles.insert(
                1,
                Line2D([], [], color=PALETTE["spine"], lw=0, marker="|", ms=10, mew=0.8,
                       label="Hairline: change made by the calibration"),
            )  # fmt: skip
        handles.append(
            Patch(facecolor=accent, alpha=0.16, edgecolor="none",
                  label=f"Shaded: within a factor of {band_factor:g} of 1:1")
        )  # fmt: skip
        legend = ax.legend(
            handles=handles, loc="lower right", fontsize=7.5, labelcolor=ink,
            handletextpad=0.5, labelspacing=0.5, borderaxespad=0.4, scatterpoints=1,
        )  # fmt: skip

        if label_storms:
            # A name goes beside its marker only where it fits clear of every
            # other label, marker and hairline. A storm that cannot be named
            # cleanly (the crowded middle) gets a small number instead, and the
            # numbers are listed under the statistics table. No leader lines.
            colours = [ink if fit else muted for fit in in_fit]
            hairlines = (
                [np.array([[o, s], [o, e]]) for o, s, e in zip(observed, initial, modelled,
                                                             strict=True)]
                if show_initial
                else []
            )  # fmt: skip
            names = list(table["name"])
            obstacles = np.column_stack([observed, initial]) if show_initial else None
            drawn: list = []
            named = _place_point_labels(
                ax, observed, modelled, names, colors=colours, fontsize=7.2,
                obstacles=obstacles, required=in_fit, avoid=[legend, stats, one_to_one],
                lines=hairlines, soft_lines=[np.column_stack([line, line])],
                last_resort=False, clearance_points=4.0, created=drawn,
            )  # fmt: skip
            missing = sorted(set(range(len(names))) - set(named), key=lambda i: observed[i])
            if missing:
                # Unnamed storms whose markers overlap share one number: no
                # label could sit beside only one of them unambiguously.
                display = ax.transData.transform(np.column_stack([observed, modelled]))
                touch = 2.4 * 4.5 * fig.dpi / 72.0
                cluster = {i: i for i in missing}
                for a_ in missing:
                    for b_ in missing:
                        if b_ > a_ and np.hypot(*(display[a_] - display[b_])) < touch:
                            old, new_ = cluster[b_], cluster[a_]
                            cluster = {k: new_ if v == old else v for k, v in cluster.items()}
                members: dict[int, list[int]] = {}
                for i in missing:
                    members.setdefault(cluster[i], []).append(i)
                # Each cluster is labelled at its highest marker.
                heads = sorted(
                    (max(group, key=lambda i: modelled[i]) for group in members.values()),
                    key=lambda i: observed[i],
                )
                numbers = {head: str(k) for k, head in enumerate(heads, start=1)}
                entries = []
                for head in heads:
                    group = sorted(members[cluster[head]], key=lambda i: names[i])
                    entries.append(f"{numbers[head]} " + ", ".join(names[i] for i in group))
                fig.canvas.draw()
                corner = ax.transAxes.inverted().transform(
                    stats.get_window_extent(fig.canvas.get_renderer()).extents.reshape(2, 2)
                )
                key = ax.annotate(
                    "Numbered: " + " \u00b7 ".join(entries), (0.03, corner[0, 1]),
                    xycoords="axes fraction", xytext=(0, -5), textcoords="offset points",
                    ha="left", va="top", fontsize=7.5, color=muted, path_effects=_halo(),
                    zorder=20,
                )  # fmt: skip
                group_of = np.array([cluster.get(i, -1 - i) for i in range(len(names))])
                # Every marker stays an obstacle with its clearance (except the
                # overlapping members of the same cluster), and the names are
                # obstacles too. A cluster's number goes beside whichever member
                # has a clean slot; only if none has one is the head forced.
                for head in heads:
                    group = sorted(members[cluster[head]], key=lambda i: -modelled[i])
                    for attempt, anchor in enumerate([*group, head]):
                        forced = attempt == len(group)
                        mask = np.zeros(len(names), dtype=bool)
                        mask[anchor] = True
                        text = ["" for _ in names]
                        text[anchor] = numbers[head]
                        done = _place_point_labels(
                            ax, observed, modelled, text, colors=colours, fontsize=7.2,
                            obstacles=obstacles, required=mask if forced else None,
                            avoid=[legend, stats, one_to_one, key, *drawn], lines=hairlines,
                            soft_lines=[np.column_stack([line, line])], clearance_points=3.0,
                            fontweight="semibold", skip=~mask, groups=group_of, created=drawn,
                        )  # fmt: skip
                        if done:
                            break

        if title:
            add_header(
                ax,
                title,
                subtitle or "One point per storm, log scale; the hairline is the move the fit made",
                x_offset=-46.0,
            )
    return fig, ax


def _stat_table(
    ax: Axes,
    rows: Sequence[tuple[str, str]],
    *,
    x: float = 0.03,
    y: float = 0.97,
    fontsize: float = 7.5,
    col_gap_points: float = 8.0,
) -> AnchoredOffsetbox:
    """A compact two-column table of ``(label, value)`` rows in axes fractions.

    Returns the anchored box, so callers can keep other text clear of it.

    Labels in the muted ink, values right-aligned in the full ink, both at the
    tick-label size, without a frame (a plate would show as a box on a
    transparent figure) but with a thin halo in the ground colour, so a grid
    rule or a stray data point behind it cannot cut through the text.
    """
    from matplotlib.offsetbox import AnchoredOffsetbox, HPacker, TextArea, VPacker

    halo = _halo()
    labels = VPacker(
        children=[TextArea(label, textprops={"fontsize": fontsize, "color": PALETTE["muted"],
                                             "path_effects": halo})
                  for label, _ in rows],
        align="left", pad=0, sep=3.2,
    )  # fmt: skip
    values = VPacker(
        children=[TextArea(value, textprops={"fontsize": fontsize, "color": PALETTE["ink"],
                                             "fontweight": "medium", "path_effects": halo})
                  for _, value in rows],
        align="right", pad=0, sep=3.2,
    )  # fmt: skip
    box = AnchoredOffsetbox(
        loc="upper left", child=HPacker(children=[labels, values], align="top", pad=0,
                                        sep=col_gap_points),
        pad=0.0, borderpad=0.0, frameon=False, bbox_to_anchor=(x, y),
        bbox_transform=ax.transAxes,
    )  # fmt: skip
    box.set_zorder(20)
    ax.add_artist(box)
    return box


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
        ax.set_ylabel("Mean damage ratio (–)")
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
            fontsize=7.5, fontweight="medium", color=PALETTE["ink"],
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

    The calibrated curve, its bootstrap interval on ``v_half``, the envelope
    of the published curves and an optional earlier model share one frameless
    key in the empty upper left; the damage onset ``v_thresh`` is marked on
    the wind axis.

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
        Title of the two-level header.
    subtitle : str, optional
        Second header line (data basis).
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.

    Returns
    -------
    tuple[matplotlib.figure.Figure, matplotlib.axes.Axes]
    """
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.ticker import MultipleLocator

    from natcat.vulnerability.emanuel import LITERATURE_V_HALF_KT

    literature = dict(LITERATURE_V_HALF_KT if literature is None else literature)
    with style_context(theme):
        import matplotlib.pyplot as plt

        if ax is None:
            fig, ax = plt.subplots(figsize=(7.6, 4.6))
        else:
            fig = ax.figure
        _journal_axes(ax)
        ink, muted, accent, orange = (
            PALETTE["ink"], PALETTE["muted"], PALETTE["accent"], PALETTE["accent_orange"],
        )  # fmt: skip

        top_wind = 200.0
        winds = np.linspace(20.0, top_wind, 361)
        handles: list = []
        calibrated = np.asarray(model.damage_ratio(winds))
        ax.plot(winds, calibrated, color=accent, lw=2.0, zorder=5)
        handles.append(
            Line2D([], [], color=accent, lw=2.0,
                   label=rf"Calibrated Emanuel (2011) curve, $v_{{\mathrm{{half}}}}$ = "
                         f"{model.v_half_kt:.0f} kt")
        )  # fmt: skip
        if interval is not None:
            ax.fill_between(
                winds,
                model.with_params(v_half_kt=interval[1]).damage_ratio(winds),
                model.with_params(v_half_kt=interval[0]).damage_ratio(winds),
                color=accent, alpha=0.20, lw=0, zorder=2,
            )  # fmt: skip
            handles.append(
                Patch(facecolor=accent, alpha=0.35, edgecolor="none",
                      label=r"Bootstrap 90 % interval of $v_{\mathrm{half}}$, "
                            f"{interval[0]:.0f}–{interval[1]:.0f} kt")
            )  # fmt: skip
        if literature:
            low = model.with_params(v_half_kt=max(literature.values())).damage_ratio(winds)
            high = model.with_params(v_half_kt=min(literature.values())).damage_ratio(winds)
            # Outlined rather than only filled: the two bands overlap, and two
            # translucent fills on top of each other read as a third colour.
            ax.fill_between(winds, low, high, color=orange, alpha=0.08, lw=0, zorder=3)
            for edge in (low, high):
                ax.plot(winds, edge, color=orange, lw=0.9, zorder=3)
            handles.append(
                Patch(facecolor=(*_rgb(orange), 0.15), edgecolor=orange, linewidth=0.9,
                      label=r"Published values (CLIMADA default, Sealy & Strobl 2017; "
                            r"Eberenz 2021 NA2), $v_{\mathrm{half}}$ "
                            f"{min(literature.values()):.0f}–{max(literature.values()):.0f} kt")
            )  # fmt: skip
        if legacy is not None:
            ax.plot(winds, legacy.damage_ratio(winds), color=muted, lw=1.3, ls=(0, (4, 2.5)),
                    zorder=4)  # fmt: skip
            handles.append(
                Line2D([], [], color=muted, lw=1.3, ls=(0, (4, 2.5)),
                       label="Loss-tuned draft logistic, $10M tile")
            )  # fmt: skip
        # The onset rule stops below the key, so it never runs through its text.
        ax.axvline(model.v_thresh_kt, ymax=0.6, color=PALETTE["spine"], lw=0.8,
                   ls=(0, (1.5, 2)), zorder=1)  # fmt: skip
        ax.annotate(
            rf"$v_{{\mathrm{{thresh}}}}$ = {model.v_thresh_kt:.0f} kt:" "\nno damage below",
            (model.v_thresh_kt, 0.36), xytext=(-5, 0), textcoords="offset points",
            ha="right", va="center", fontsize=7.5, color=muted, linespacing=1.35,
        )  # fmt: skip

        ax.set_xlim(20, top_wind)
        # Categories on the house convention; the rules stop below the key.
        mark_saffir_simpson(ax, label_y=0.585, ymax=0.6)
        ax.set_ylim(0, 1.0)
        ax.xaxis.set_minor_locator(MultipleLocator(10))
        ax.yaxis.set_minor_locator(MultipleLocator(0.1))
        ax.set_xlabel("Maximum 1-minute sustained wind, over water (kt)")
        ax.set_ylabel("Mean damage ratio (–)")
        ax.legend(
            handles=handles, loc="upper left", fontsize=7.5, labelcolor=ink, handlelength=2.0,
            labelspacing=0.5, borderaxespad=0.3,
        )  # fmt: skip
        if title:
            add_header(
                ax,
                title,
                subtitle or "Share of a tile's value lost, against the published range",
                x_offset=-40.0,
            )
    return fig, ax


def _halo(width: float = 2.4) -> list:
    """Path effect that outlines text in the ground colour, for text over data."""
    import matplotlib.patheffects as path_effects

    return [path_effects.withStroke(linewidth=width, foreground=PALETTE["surface"])]


def _rgb(colour: str) -> tuple[float, float, float]:
    """RGB triple of a colour, for building a colour with its own alpha."""
    from matplotlib.colors import to_rgb

    return to_rgb(colour)


def _journal_axes(ax: Axes) -> None:
    """Journal axes with horizontal rules; see :func:`natcat.plotting.style.journal_axes`."""
    journal_axes(ax, grid="y")


def plot_wind_field_fit(
    radii,
    fit: WindFieldFit,
    *,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
    model_label: str = "natcat 0.2, fitted to wind radii",
) -> tuple[Figure, np.ndarray]:
    """Decay exponent against intensity, and wind-radius bias by category.

    Panel **a**: the decay exponent implied by each observed wind radius
    (median and inter-quartile range per 10-kt bin of maximum wind, bins with
    at least 20 radii, ``n`` per bin along the bottom) against the fitted
    linear relation and the single exponent 0.5 of the loss-tuned draft; the spread of
    the relation over the cross-validation folds is quoted in the panel.
    Panel **b**: ratio of modelled to observed wind radius per
    Saffir-Simpson category (median and inter-quartile range over all
    reported quadrant radii, log scale, ``n`` under each category) for the
    fitted wind field and for the loss-tuned draft. One is unbiased; above one the
    modelled wind field is too wide.

    Parameters
    ----------
    radii : pandas.DataFrame
        Output of :func:`natcat.calibration.load_wind_radii`.
    fit : WindFieldFit
        Output of :func:`natcat.calibration.fit_wind_field`.
    title : str, optional
        Title of the figure header.
    subtitle : str, optional
        Second header line (data basis).
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to the active chart theme.
    model_label : str, default "natcat 0.2, fitted to wind radii"
        Key label of the relation drawn from ``fit``. Pass a ``fit`` holding
        the shipped (rounded) coefficients and a label saying so to show the
        wind field the package actually uses; both panels then describe it.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.
    """
    import pandas as pd
    from matplotlib.lines import Line2D
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter, NullLocator

    from natcat.calibration.wind_radii import (
        _CATEGORY_EDGES,
        _CATEGORY_LABELS,
        QUADRANTS,
        _log_ratios,
        model_wind_radii,
    )

    fitted_ratios = _log_ratios(
        radii,
        model_wind_radii(
            radii, intercept=fit.intercept, slope=fit.slope,
            asymmetry_factor=fit.asymmetry_factor,
        ),
    )  # fmt: skip
    legacy_ratios = _log_ratios(
        radii,
        model_wind_radii(radii, exponent=0.5, asymmetry_factor=0.3, vmax_includes_motion=False),
    )
    category = pd.cut(radii["vmax"], _CATEGORY_EDGES, labels=_CATEGORY_LABELS).to_numpy()

    def by_category(log_ratios):
        # Same median as :func:`natcat.calibration.wind_radii_error`, so the
        # printed values match the ``by_category`` bias it reports.
        stats = {}
        for label in _CATEGORY_LABELS:
            values = log_ratios[category == label].ravel()
            values = values[np.isfinite(values)]
            if values.size:
                q25, q75 = 10 ** np.percentile(values, [25.0, 75.0])
                q50 = 10 ** np.median(values)
                stats[label] = (float(q50), float(q25), float(q75), int(values.size))
        return stats

    new_stats, old_stats = by_category(fitted_ratios), by_category(legacy_ratios)

    observed = radii[list(QUADRANTS)].where(radii[list(QUADRANTS)] > 0).mean(axis=1)
    usable = observed > radii["rmw"]
    implied = np.log(radii["vmax"] / radii["threshold"])[usable] / np.log(
        observed[usable] / radii["rmw"][usable]
    )
    bins = np.arange(60.0, 170.0, 10.0)
    centres = 0.5 * (bins[:-1] + bins[1:])
    grouped = implied.groupby(pd.cut(radii["vmax"][usable], bins), observed=False)
    medians = grouped.median().to_numpy()
    q25 = grouped.quantile(0.25).to_numpy()
    q75 = grouped.quantile(0.75).to_numpy()
    counts = grouped.size().to_numpy()

    with style_context(theme):
        import matplotlib.pyplot as plt

        # No layout engine: the header and panel labels are annotations that
        # overhang their axes, and a layout engine would shrink the panels.
        fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.4))
        fig.subplots_adjust(left=0.07, right=0.985, top=0.80, bottom=0.17, wspace=0.26)
        ink, accent, muted = PALETTE["ink"], PALETTE["accent"], PALETTE["muted"]

        # -- a: decay exponent against intensity ---------------------------
        ax = axes[0]
        _journal_axes(ax)
        shown = counts >= 20
        ax.axhline(0.5, color=muted, lw=1.2, ls=(0, (4, 2.5)), zorder=3)
        winds = np.linspace(60.0, 165.0, 50)
        ax.plot(winds, fit.intercept + fit.slope * (winds - 100.0) / 100.0, color=accent,
                lw=1.8, zorder=4)  # fmt: skip
        ax.errorbar(
            centres[shown], medians[shown],
            yerr=[medians[shown] - q25[shown], q75[shown] - medians[shown]],
            fmt="o", ms=5.0, color=ink, mfc=ink, mec=PALETTE["surface"], mew=0.8,
            elinewidth=0.9, capsize=0, zorder=5,
        )  # fmt: skip
        for x, n in zip(centres[shown], counts[shown], strict=True):
            ax.annotate(f"{n:,}", (x, 0.0), xycoords=("data", "axes fraction"), xytext=(0, 4),
                        textcoords="offset points", ha="center", va="bottom", fontsize=6.8,
                        color=muted)  # fmt: skip
        ax.annotate("n", (58.0, 0.0), xycoords=("data", "axes fraction"), xytext=(3, 4),
                    textcoords="offset points", ha="left", va="bottom", fontsize=6.8,
                    style="italic", color=muted)  # fmt: skip
        if fit.fold_params:
            intercepts = [p["intercept"] for p in fit.fold_params]
            slopes = [p["slope"] for p in fit.fold_params]
            ax.annotate(
                f"n = {fit.intercept:.3g} + {fit.slope:.3g} (v − 100) / 100\n"
                f"{len(fit.fold_params)}-fold CV: intercept {min(intercepts):.3f}–"
                f"{max(intercepts):.3f}, slope {min(slopes):.3f}–{max(slopes):.3f}",
                (1.0, 0.0), xycoords="axes fraction", xytext=(-4, 22), textcoords="offset points",
                ha="right", va="bottom", fontsize=7.2, color=muted, linespacing=1.45,
            )  # fmt: skip
        ax.set_xlabel("Maximum sustained wind, v (kt)")
        ax.set_ylabel("Decay exponent outside the eyewall, n (–)")
        ax.set_xlim(58.0, 170.0)
        low = np.nanmin(q25[shown]) if shown.any() else 0.3
        high = np.nanmax(q75[shown]) if shown.any() else 0.9
        ax.set_ylim(min(0.2, np.floor(low * 10) / 10 - 0.05), max(0.9, np.ceil(high * 10) / 10))
        ax.legend(
            handles=[
                Line2D([], [], color=ink, marker="o", ms=5, mec=PALETTE["surface"], mew=0.8,
                       lw=0.9, label="Implied by observed radii, median and IQR per 10 kt"),
                Line2D([], [], color=accent, lw=1.8, label=model_label),
                Line2D([], [], color=muted, lw=1.2, ls=(0, (4, 2.5)),
                       label="Loss-tuned draft, constant n = 0.5"),
            ],
            loc="upper left", fontsize=7.5, labelcolor=ink, handlelength=2.0,
            borderaxespad=0.3, labelspacing=0.45,
        )  # fmt: skip
        add_panel_label(ax, "a", "Decay exponent by intensity", x_offset=-30.0)

        # -- b: wind-radius bias by category -------------------------------
        ax = axes[1]
        _journal_axes(ax)
        labels = [k for k in _CATEGORY_LABELS if k in new_stats]
        x = np.arange(len(labels))
        ax.axhline(1.0, color=ink, lw=0.8, zorder=2)
        dodge = 0.13
        for stats, offset, colour, marker, face in (
            (old_stats, dodge, muted, "s", PALETTE["surface"]),
            (new_stats, -dodge, accent, "o", accent),
        ):
            med = np.array([stats[k][0] for k in labels])
            lo = np.array([stats[k][1] for k in labels])
            hi = np.array([stats[k][2] for k in labels])
            ax.errorbar(
                x + offset, med, yerr=[med - lo, hi - med], fmt=marker, ms=5.2, color=colour,
                mfc=face, mec=colour, mew=1.1, elinewidth=0.9, capsize=0, zorder=4,
            )  # fmt: skip
            # Median value above the upper quartile, clear of the reference rule.
            for xi, value, top in zip(x + offset, med, hi, strict=True):
                ax.annotate(
                    f"{value:.2f}", (xi, top), xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", fontsize=7.0, color=ink if offset < 0 else muted,
                )  # fmt: skip
        ax.set_yscale("log")
        ticks = [0.5, 0.7, 1.0, 1.5, 2.0, 3.0]
        ax.yaxis.set_major_locator(FixedLocator(ticks))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:g}"))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_minor_formatter(NullFormatter())
        all_lo = min(min(s[1] for s in new_stats.values()), min(s[1] for s in old_stats.values()))
        all_hi = max(max(s[2] for s in new_stats.values()), max(s[2] for s in old_stats.values()))
        ax.set_ylim(min(0.5, all_lo * 0.9), max(3.0, all_hi * 1.1))
        ax.set_xticks(x, [f"{k}\nn = {new_stats[k][3]:,}" for k in labels])
        ax.tick_params(axis="x", labelsize=8)
        for tick in ax.get_xticklabels():
            tick.set_linespacing(1.5)
        ax.set_xlim(-0.5, len(labels) - 0.5)
        ax.set_xlabel("Saffir–Simpson category (n = quadrant radii)")
        ax.set_ylabel("Modelled / observed wind radius (–)")
        ax.legend(
            handles=[
                Line2D([], [], color=accent, marker="o", ms=5.2, mfc=accent, mec=accent, lw=0.9,
                       label=model_label),
                Line2D([], [], color=muted, marker="s", ms=5.2, mfc=PALETTE["surface"], mec=muted,
                       mew=1.1, lw=0.9, label="Loss-tuned draft"),
            ],
            loc="upper left", fontsize=7.5, labelcolor=ink, handlelength=2.0,
            borderaxespad=0.3, labelspacing=0.45, title="Median and IQR", title_fontsize=7.5,
            alignment="left",
        )  # fmt: skip
        ax.get_legend().get_title().set_color(muted)
        add_panel_label(ax, "b", "Wind-radius bias by category", x_offset=-30.0)

        if title:
            add_header(
                axes[0],
                title,
                subtitle or "Fitted to observed wind radii only; no loss data enters",
                pad=26.0,
                x_offset=-30.0,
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
