"""Figures for the data-centre model: component damage, availability, downtime, tiers, events.

The data-centre model (:mod:`natcat.vulnerability.datacentre`) splits a site into
an envelope, an M&E yard and IT contents, and prices business interruption with
an explicit availability timeline rather than a damage curve. These figures show
each step on a single, fully specified site -- the worked example of the
methodology page: ``BuildingTIV`` 40 M, ``ContentsTIV`` 60 M, ``BITIV`` 15 M a
year, Tier III, diesel, with the tier defaults for everything else -- and one
figure shows an event over a whole portfolio.

Every function draws in the natcat journal chart style (see
:mod:`natcat.plotting.style`), takes ``theme=`` (``None`` uses
:func:`~natcat.plotting.style.default_theme`) and keyword-only ``title=`` /
``subtitle=`` (a ``title`` of ``None`` draws no header), never saves, and returns
``(fig, axes)``. Wind is the 1-minute sustained wind at 10 m in knots, times are
in days.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from natcat.plotting.curves import _resolve_theme
from natcat.plotting.style import (
    PALETTE,
    add_header,
    add_panel_label,
    journal_axes,
    mark_saffir_simpson,
    style_context,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

    from natcat.exposure import Portfolio
    from natcat.vulnerability import DataCentreModel

__all__ = [
    "WORKED_EXAMPLE_SITE",
    "plot_datacentre_components",
    "plot_datacentre_event",
    "plot_datacentre_tiers",
    "plot_datacentre_timeline",
    "plot_datacentre_wind_response",
    "worked_example_portfolio",
]

#: The methodology page's worked-example site: OED columns of one Tier III data centre.
WORKED_EXAMPLE_SITE: dict[str, Any] = {
    "Latitude": 30.0,
    "Longitude": -85.0,
    "OccupancyCode": 2306,
    "BuildingTIV": 40e6,
    "OtherTIV": 0.0,
    "ContentsTIV": 60e6,
    "BITIV": 15e6,
    "NatCatTier": 3,
}

_WIND_LABEL = "1-min sustained wind at 10 m, over water (kt)"
_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV"}
#: Colour role of each component, shared by every figure in this module.
_COMPONENT_ROLES = {"envelope": "purple", "me": "red", "it": "accent", "bi": "accent_orange"}
#: Colour role of each Uptime tier.
#: One clearly distinct hue per Uptime tier (purple, orange, blue, green), the
#: same in every data-centre figure; a Tier III variant keeps Tier III's hue.
_TIER_ROLES = {1: "purple", 2: "accent_orange", 3: "accent", 4: "green"}
#: Marker per tier on scatter plots, a second cue beside the colour.
_TIER_MARKERS = {1: "s", 2: "D", 3: "o", 4: "^"}


def worked_example_portfolio(n: int = 1, **columns: Any) -> Portfolio:
    """``n`` copies of :data:`WORKED_EXAMPLE_SITE`, with columns overridden or added.

    Parameters
    ----------
    n : int, default 1
        Number of identical locations, e.g. one per wind speed of a sweep.
    **columns
        OED or natcat extension columns as scalars, e.g. ``NatCatTier=1`` or
        ``NatCatOnsitePowerType="gas_turbine"``.

    Returns
    -------
    natcat.exposure.Portfolio

    Examples
    --------
    >>> portfolio = worked_example_portfolio(3, NatCatTier=4)
    >>> len(portfolio), bool(portfolio.is_datacentre.all())
    (3, True)
    """
    from natcat.exposure import Portfolio

    site = {**WORKED_EXAMPLE_SITE, **columns}
    records = {"LocNumber": list(range(n))}
    records.update({name: [value] * n for name, value in site.items()})
    return Portfolio.from_records(**records)


def _model(model: DataCentreModel | None) -> DataCentreModel:
    """The given model, or one on the packaged library."""
    if model is not None:
        return model
    from natcat.vulnerability import DataCentreModel

    return DataCentreModel()


def _category_lines(ax: Axes, top: float | None = None) -> None:
    """Saffir-Simpson hurricane thresholds on the house convention.

    ``top`` is kept for backward compatibility and ignored: the labels sit at
    the top of the plot area, as in every other figure with a wind axis.
    """
    mark_saffir_simpson(ax)


def _steps(edges: np.ndarray, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vertices of a piecewise-constant function given its edges and interval values."""
    return np.repeat(edges, 2)[1:-1], np.repeat(values, 2)


def _site_label(model: DataCentreModel, portfolio: Portfolio) -> str:
    """Short description of the first site's backup power, from its resolved attributes."""
    attributes = model.resolve_attributes(portfolio)
    tier = attributes["tier"][0]
    power = str(attributes["power_type"][0]).replace("_", " ")
    capacity = float(attributes["capacity_frac"][0])
    fuel = float(attributes["fuel_hours"][0])
    tier_text = f"Tier {_ROMAN[int(tier)]}" if np.isfinite(tier) else "Tier not stated"
    capacity_text = (
        "full on-site capacity" if capacity >= 1.0 else f"{capacity * 100:.0f} % on-site capacity"
    )
    return f"{tier_text}, {power}, {fuel:g} h fuel, {capacity_text}"


def plot_datacentre_components(
    model: DataCentreModel | None = None,
    *,
    site: Mapping[str, Any] | None = None,
    wind_range: tuple[float, float] = (30.0, 160.0),
    generic_contents: str = "wtc.contents.COM",
    title: str | None = "Physical damage of a data-centre site",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Damage ratio of the three data-centre components against wind.

    Panel **a**: envelope, M&E yard and IT contents damage ratio of one site
    against wind, with the Saffir-Simpson thresholds marked. Panel **b**: the IT
    contents damage ratio as a function of the envelope damage ratio, against a
    generic contents curve and the 1:1 line.

    Parameters
    ----------
    model : DataCentreModel, optional
        The model; ``None`` builds one on the packaged library.
    site : mapping, optional
        OED or natcat extension columns that override
        :data:`WORKED_EXAMPLE_SITE`, e.g. ``{"NatCatTier": 1}``.
    wind_range : tuple of float, default (30, 160)
        Wind range of panel **a** in knots.
    generic_contents : str, default "wtc.contents.COM"
        Library id of the ``derived`` contents curve drawn for comparison.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line; defaults to the curve ids and the IT relation.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.

    Examples
    --------
    >>> fig, axes = plot_datacentre_components()
    >>> axes.shape
    (2,)
    """
    model = _model(model)
    columns = dict(site or {})
    wind = np.linspace(wind_range[0], wind_range[1], 261)
    damage = model.components(wind, worked_example_portfolio(wind.size, **columns))
    it_link = model.params.it_contents
    tier = model.resolve_attributes(worked_example_portfolio(1, **columns))["tier"][0]
    tier_text = f"Tier {_ROMAN[int(tier)]}" if np.isfinite(tier) else "tier not stated"

    with style_context(_resolve_theme(theme)):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.3), gridspec_kw={"wspace": 0.28})
        a, b = axes
        a.plot(wind, damage.dr_me, color=PALETTE[_COMPONENT_ROLES["me"]], lw=2, ls="--",
               label=f"M&E yard ({tier_text})")  # fmt: skip
        a.plot(wind, damage.dr_it, color=PALETTE[_COMPONENT_ROLES["it"]], lw=2,
               label="IT contents")  # fmt: skip
        a.plot(wind, damage.dr_env, color=PALETTE[_COMPONENT_ROLES["envelope"]], lw=2,
               label="Envelope")  # fmt: skip
        journal_axes(a, grid="y")
        a.set_xlim(*wind_range)
        a.set_ylim(0, 1)
        _category_lines(a, 0.99)
        a.set_xlabel(_WIND_LABEL)
        a.set_ylabel("Mean damage ratio (–)")
        a.legend(loc="upper left", bbox_to_anchor=(0, 0.93), frameon=False, fontsize=8)
        add_panel_label(a, "a", "Mean damage ratio per component")

        envelope = np.linspace(0.0, 0.7, 200)
        it_dc = np.minimum(it_link.cap, it_link.a * envelope**it_link.b)
        generic = np.asarray(
            model.library.get_by_id(generic_contents).mdr(
                np.full(envelope.size, 100.0), parent_mdr=envelope
            )
        )
        b.plot(envelope, it_dc, color=PALETTE[_COMPONENT_ROLES["it"]], lw=2,
               label="Data-centre IT contents")  # fmt: skip
        b.plot(envelope, generic, color=PALETTE["muted"], lw=1.6, ls=":",
               label="Generic commercial contents")  # fmt: skip
        b.plot([0, 0.7], [0, 0.7], color=PALETTE["grid"], lw=1, zorder=0)
        b.text(0.69, 0.67, "1:1", color=PALETTE["muted"], fontsize=7.5, ha="right", va="top")
        journal_axes(b, grid="y")
        b.set_xlim(0, 0.7)
        b.set_ylim(0, 0.9)
        b.set_xlabel("Envelope mean damage ratio (–)")
        b.set_ylabel("IT contents mean damage ratio (–)")
        b.legend(loc="upper left", frameon=False, fontsize=8)
        add_panel_label(b, "b", "IT damage follows the envelope")

        if title:
            if subtitle is None:
                subtitle = (
                    "Curves wtc.building.DC.envelope, wtc.me.DC.yard and wtc.contents.DC.it; "
                    rf"$\mathrm{{DR}}_{{\mathrm{{IT}}}}$ = min({it_link.cap:.2f}, "
                    rf"{it_link.a:.2f} $\mathrm{{DR}}_{{\mathrm{{env}}}}^{{\,{it_link.b:.2f}}}$)"
                )
            add_header(a, title, subtitle, pad=26.0)
    return fig, axes


def plot_datacentre_timeline(
    model: DataCentreModel | None = None,
    *,
    winds: Sequence[float] = (100.0, 120.0),
    site: Mapping[str, Any] | None = None,
    max_days: float = 180.0,
    title: str | None = "Availability timeline of one data-centre site",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Power, envelope and IT in service, and site availability, after a storm.

    One panel per wind speed. Each draws the piecewise-constant power available
    ``P(t)``, envelope and IT in service ``Q_env(t)`` and ``Q_it(t)``, and the
    site availability ``A(t) = min(P, Q_env, Q_it)`` from
    :meth:`DataCentreModel.availability_timeline
    <natcat.vulnerability.datacentre.DataCentreModel.availability_timeline>`, and
    shades the area above ``A(t)``: the business-interruption days.

    Parameters
    ----------
    model : DataCentreModel, optional
        The model; ``None`` builds one on the packaged library.
    winds : sequence of float, default (100, 120)
        Site wind of each panel, in knots.
    site : mapping, optional
        OED or natcat extension columns that override
        :data:`WORKED_EXAMPLE_SITE`, e.g. ``{"NatCatOnsitePowerType": "gas_turbine"}``.
    max_days : float, default 180
        Right end of the time axis, in days after the storm.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line; defaults to the site's backup-power attributes.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and one axes per wind speed.

    Examples
    --------
    >>> fig, axes = plot_datacentre_timeline(winds=(100.0,))
    >>> axes.shape
    (1,)
    """
    model = _model(model)
    site = worked_example_portfolio(1, **dict(site or {}))
    panels = []
    for wind in winds:
        speed = np.array([float(wind)])
        damage = model.components(speed, site)
        downtime = model.downtime(damage, speed, site)
        timeline = model.availability_timeline(damage, speed, site)
        panels.append((float(wind), downtime, timeline))

    with style_context(_resolve_theme(theme)):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(
            len(panels),
            1,
            figsize=(9.6, 1.0 + 3.0 * len(panels)),
            sharex=True,
            gridspec_kw={"hspace": 0.42},
            squeeze=False,
        )
        axes = axes[:, 0]
        for ax, (wind, downtime, timeline), letter in zip(axes, panels, "abcdefgh", strict=False):
            edges = timeline.breakpoints[0]
            x, available = _steps(edges, timeline.availability[0])
            # A neutral fill: it reads on either ground and takes no hue from the
            # component lines drawn over it.
            ax.fill_between(x, available, 1, color=PALETTE["muted"], alpha=0.28, lw=0,
                            label="Lost availability = BI days")  # fmt: skip
            ax.plot(x, _steps(edges, timeline.power[0])[1], color=PALETTE["red"], lw=1.4,
                    ls="--", label=r"Power available, $P(t)$")  # fmt: skip
            ax.plot(x, _steps(edges, timeline.q_env[0])[1], color=PALETTE["purple"], lw=1.4,
                    ls="-.", label=r"Envelope in service, $Q_{\mathrm{env}}(t)$")  # fmt: skip
            ax.plot(x, _steps(edges, timeline.q_it[0])[1], color=PALETTE["accent"], lw=1.4,
                    ls=":", label=r"IT in service, $Q_{\mathrm{IT}}(t)$")  # fmt: skip
            ax.plot(x, available, color=PALETTE["ink"], lw=2.0,
                    label=r"Site availability, $A(t)$ = min($P$, $Q_{\mathrm{env}}$, "
                          r"$Q_{\mathrm{IT}}$)")  # fmt: skip
            journal_axes(ax, grid="y")
            ax.set_xlim(0, max_days)
            ax.set_ylim(-0.03, 1.08)
            ax.set_yticks([0, 0.5, 1])
            ax.set_ylabel("Share of IT load (–)")
            bi_days = float(downtime.bi_days[0])
            add_panel_label(ax, letter, f"Wind {wind:g} kt: {bi_days:.1f} BI days")
            fuel = float(downtime.t_fuel[0])
            fuel_text = f"fuel out {fuel:.1f} d" if np.isfinite(fuel) else "fuel unlimited"
            ax.text(
                max_days - 1, 0.08,
                f"grid back {downtime.t_grid[0]:.1f} d · {fuel_text} · "
                f"envelope {downtime.t_env[0]:.0f} d · IT {downtime.t_it[0]:.0f} d · "
                f"M&E {downtime.t_me[0]:.0f} d",
                ha="right", fontsize=7.5, color=PALETTE["muted"],
            )  # fmt: skip
        axes[-1].set_xlabel("Days after the storm")
        handles, labels = axes[0].get_legend_handles_labels()
        axes[-1].legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, -0.24),
                        frameon=False, fontsize=8, ncol=3)  # fmt: skip
        if title:
            if subtitle is None:
                subtitle = (
                    f"{_site_label(model, site)}; the shaded area above $A(t)$ is the business "
                    "interruption"
                )
            add_header(axes[0], title, subtitle, pad=26.0)
    return fig, axes


def plot_datacentre_wind_response(
    model: DataCentreModel | None = None,
    *,
    site: Mapping[str, Any] | None = None,
    wind_range: tuple[float, float] = (30.0, 160.0),
    title: str | None = "How downtime and loss grow with wind",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Outage and repair durations, BI days and loss by coverage against wind.

    Panel **a**: grid outage, the three component repair times and the
    resulting BI days of one site. Panel **b**: its ground-up loss per OED
    coverage, stacked, as a percentage of the site's total insured value.

    Parameters
    ----------
    model : DataCentreModel, optional
        The model; ``None`` builds one on the packaged library.
    site : mapping, optional
        OED or natcat extension columns that override
        :data:`WORKED_EXAMPLE_SITE`, e.g. ``{"NatCatOnsitePowerType": "gas_turbine"}``.
    wind_range : tuple of float, default (30, 160)
        Wind range in knots.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line; defaults to the site's values and backup power.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.

    Examples
    --------
    >>> fig, axes = plot_datacentre_wind_response()
    >>> axes.shape
    (2,)
    """
    from natcat.exposure import Coverage

    model = _model(model)
    columns = dict(site or {})
    site = worked_example_portfolio(1, **columns)
    wind = np.linspace(wind_range[0], wind_range[1], 261)
    losses, _, downtime = model.coverage_losses_detailed(
        wind, worked_example_portfolio(wind.size, **columns)
    )
    tivs = {int(c): float(site.tiv(c)[0]) for c in Coverage if c is not Coverage.ALL}
    total_tiv = sum(tivs.values())
    layers = [
        (1, "Building: envelope and M&E (cov. 1)" if tivs[2] == 0 else "Building (cov. 1)",
         "envelope"),
        (2, "Other: M&E yard (cov. 2)", "me"),
        (3, "Contents: IT (cov. 3)", "it"),
        (4, "Business interruption (cov. 4)", "bi"),
    ]  # fmt: skip
    layers = [layer for layer in layers if layer[0] != 2 or tivs[2] > 0]

    with style_context(_resolve_theme(theme)):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.3), gridspec_kw={"wspace": 0.28})
        a, b = axes
        a.plot(wind, downtime.t_grid, color=PALETTE["muted"], lw=1.6, ls=":",
               label="Grid outage")  # fmt: skip
        a.plot(wind, downtime.t_env, color=PALETTE[_COMPONENT_ROLES["envelope"]], lw=1.6,
               ls="-.", label="Envelope repair")  # fmt: skip
        a.plot(wind, downtime.t_it, color=PALETTE[_COMPONENT_ROLES["it"]], lw=1.6, ls="--",
               label="IT repair")  # fmt: skip
        a.plot(wind, downtime.t_me, color=PALETTE[_COMPONENT_ROLES["me"]], lw=1.6,
               ls=(0, (5, 1.5)), label="M&E yard repair")  # fmt: skip
        a.plot(wind, downtime.bi_days, color=PALETTE[_COMPONENT_ROLES["bi"]], lw=2.4,
               label="BI days (lost availability)")  # fmt: skip
        journal_axes(a, grid="y")
        a.set_xlim(*wind_range)
        a.set_ylim(0, 260)
        _category_lines(a, 257)
        a.set_xlabel(_WIND_LABEL)
        a.set_ylabel("Duration (days)")
        a.legend(loc="upper left", bbox_to_anchor=(0, 0.93), frameon=False, fontsize=8)
        add_panel_label(a, "a", "Outage and repair durations")

        b.stackplot(
            wind,
            *[losses[coverage] / total_tiv * 100 for coverage, _, _ in layers],
            colors=[PALETTE[_COMPONENT_ROLES[role]] for _, _, role in layers],
            alpha=0.85,
            labels=[label for _, label, _ in layers],
        )
        journal_axes(b, grid="y")
        b.set_xlim(*wind_range)
        b.set_ylim(0, 80)
        b.set_xlabel(_WIND_LABEL)
        b.set_ylabel("Ground-up loss (% of total insured value)")
        handles, labels = b.get_legend_handles_labels()
        b.legend(handles[::-1], labels[::-1], loc="upper left", frameon=False, fontsize=8)
        add_panel_label(b, "b", "Loss by coverage")

        if title:
            if subtitle is None:
                attributes = model.resolve_attributes(site)
                tier = attributes["tier"][0]
                tier_text = f"Tier {_ROMAN[int(tier)]}" if np.isfinite(tier) else "tier not stated"
                subtitle = (
                    f"Worked-example site: building {tivs[1] / 1e6:g} M, contents "
                    f"{tivs[3] / 1e6:g} M, BI {tivs[4] / 1e6:g} M per year "
                    f"(TIV {total_tiv / 1e6:g} M); {tier_text}, "
                    f"{attributes['fuel_hours'][0]:g} h {attributes['power_type'][0]}"
                ).replace("_", " ")
            add_header(a, title, subtitle, pad=26.0)
    return fig, axes


def _default_tier_variants(
    model: DataCentreModel,
) -> list[tuple[str, str, dict[str, Any], str, str]]:
    """Tiers I-IV with their default fuel and capacity, and Tier III on a gas turbine."""
    variants = []
    for tier in (1, 2, 3, 4):
        defaults = model.params.tier_defaults.for_tier(tier)
        capacity = (
            f", {defaults.capacity_frac * 100:.0f} % capacity"
            if defaults.capacity_frac < 1.0
            else ""
        )
        label = f"Tier {_ROMAN[tier]} ({defaults.fuel_hours:g} h fuel{capacity})"
        variants.append((label, f"Tier {_ROMAN[tier]}", {"NatCatTier": tier}, _TIER_ROLES[tier],
                         "-"))  # fmt: skip
    variants.append(
        (
            "Tier III, gas turbine on pipeline",
            "Tier III, gas turbine",
            {"NatCatTier": 3, "NatCatOnsitePowerType": "gas_turbine"},
            "accent",
            "--",
        )
    )
    return variants


def plot_datacentre_tiers(
    model: DataCentreModel | None = None,
    *,
    variants: Sequence[tuple[str, str, dict[str, Any], str, str]] | None = None,
    reference_wind: float = 100.0,
    wind_range: tuple[float, float] = (60.0, 125.0),
    title: str | None = "Business interruption by Uptime tier and power type",
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """BI days of the worked-example site by Uptime tier and on-site power type.

    Panel **a**: BI days against wind for each variant. Panel **b**: BI days of
    each variant at ``reference_wind``, as labelled bars.

    Parameters
    ----------
    model : DataCentreModel, optional
        The model; ``None`` builds one on the packaged library.
    variants : sequence of tuple, optional
        ``(legend label, bar label, columns, colour role, line style)`` per
        variant, where ``columns`` override :data:`WORKED_EXAMPLE_SITE` and the
        colour role is a :data:`~natcat.plotting.style.PALETTE` key. Defaults to
        Tiers I-IV with only ``NatCatTier`` stated, and Tier III on a gas turbine.
    reference_wind : float, default 100
        Wind of panel **b**, in knots.
    wind_range : tuple of float, default (60, 125)
        Wind range of panel **a** in knots.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.

    Examples
    --------
    >>> fig, axes = plot_datacentre_tiers()
    >>> [round(bar.get_width(), 1) for bar in axes[1].patches][::-1]
    [23.0, 22.7, 22.1, 21.4, 16.0]
    """
    model = _model(model)
    variants = list(variants) if variants is not None else _default_tier_variants(model)
    wind = np.linspace(30.0, 160.0, 261)
    curves, at_reference = [], []
    for _, _, columns, _, _ in variants:
        sweep = worked_example_portfolio(wind.size, **columns)
        curves.append(model.coverage_losses_detailed(wind, sweep)[2].bi_days)
        single = worked_example_portfolio(1, **columns)
        speed = np.array([float(reference_wind)])
        at_reference.append(
            float(model.downtime(model.components(speed, single), speed, single).bi_days[0])
        )

    with style_context(_resolve_theme(theme)):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(
            1, 2, figsize=(10.2, 4.4), gridspec_kw={"wspace": 0.55, "width_ratios": [1.45, 1]}
        )
        ax, bx = axes
        for (label, _, _, role, style), bi_days in zip(variants, curves, strict=True):
            ax.plot(wind, bi_days, color=PALETTE[role], lw=2, ls=style, label=label)
        journal_axes(ax, grid="y")
        ax.set_xlim(*wind_range)
        ax.set_ylim(0, 130)
        _category_lines(ax, 128)
        ax.set_xlabel(_WIND_LABEL)
        ax.set_ylabel("Business-interruption days")
        ax.legend(loc="upper left", bbox_to_anchor=(0, 0.93), frameon=False, fontsize=8)
        add_panel_label(ax, "a", "BI days against wind")

        names = [variant[1] for variant in variants][::-1]
        colours = [PALETTE[variant[3]] for variant in variants][::-1]
        bars = bx.barh(names, at_reference[::-1], color=colours, height=0.6)
        # A dashed variant (same hue as its tier) gets an outlined, hatched bar.
        for rect, variant in zip(bars, variants[::-1], strict=True):
            if variant[4] != "-":
                rect.set_facecolor("none")
                rect.set_edgecolor(PALETTE[variant[3]])
                rect.set_hatch("//////")
                rect.set_linewidth(1.0)
        for rect, value in zip(bars, at_reference[::-1], strict=True):
            bx.text(rect.get_width() + 0.4, rect.get_y() + rect.get_height() / 2,
                    f"{value:.1f} d", va="center", fontsize=8, color=PALETTE["ink"])  # fmt: skip
        journal_axes(bx, grid="none")
        bx.set_xlim(0, max(at_reference) * 1.22)
        bx.set_xlabel(f"BI days at {reference_wind:g} kt")
        add_panel_label(bx, "b", f"At {reference_wind:g} kt")

        if title:
            if subtitle is None:
                subtitle = (
                    "Worked-example site; only the tier (and power type) stated, fuel hours and "
                    "capacity from the tier defaults"
                )
            add_header(ax, title, subtitle, pad=26.0)
    return fig, axes


def plot_datacentre_event(
    result,
    portfolio: Portfolio,
    *,
    title: str | None = None,
    subtitle: str | None = None,
    theme: str | None = None,
) -> tuple[Figure, np.ndarray]:
    """Downtime per site and loss per OED coverage of one event over a data-centre portfolio.

    Panel **a**: BI days against the site wind, one marker per data-centre
    location, coloured by Uptime tier (hollow where no tier is stated). Panel
    **b**: the portfolio's ground-up loss per OED coverage, in millions of the
    portfolio currency; coverages without insured value are left out.

    Parameters
    ----------
    result : natcat.loss.LossResult
        Output of :meth:`LossEngine.compute <natcat.loss.LossEngine.compute>`
        run with a ``datacentre=`` model, so that ``result.locations`` carries
        ``bi_days``.
    portfolio : natcat.exposure.Portfolio
        The portfolio the event was run over, in the same row order.
    title : str, optional
        Header of the figure; ``None`` draws no header.
    subtitle : str, optional
        Second header line.
    theme : {"light", "dark"}, optional
        Theme to draw in; defaults to ``default_theme("chart")``.

    Returns
    -------
    tuple[matplotlib.figure.Figure, numpy.ndarray]
        The figure and its two axes.
    """
    locations = result.locations
    wind = locations["intensity_WTC"].to_numpy(dtype=np.float64)
    bi_days = locations["bi_days"].to_numpy(dtype=np.float64)
    tier = pd.to_numeric(
        pd.Series(np.asarray(portfolio.ext("NatCatTier", np.nan), dtype=object).ravel()),
        errors="coerce",
    ).to_numpy(dtype=np.float64)
    shown = np.asarray(portfolio.is_datacentre, dtype=bool)
    coverage = result.by_coverage()
    coverage = coverage[coverage["tiv"] > 0]
    names = [str(name) for name in coverage["name"]]
    values = (coverage["ground_up"].to_numpy(dtype=np.float64) / 1e6).tolist()
    roles = {"Building": "purple", "Other": "red", "Contents": "accent", "BI": "accent_orange"}

    with style_context(_resolve_theme(theme)):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(
            1, 2, figsize=(10.2, 4.3), gridspec_kw={"wspace": 0.3, "width_ratios": [1.35, 1]}
        )
        a, b = axes
        for level in (1, 2, 3, 4):
            mask = shown & (tier == level)
            if mask.any():
                a.scatter(wind[mask], bi_days[mask], s=34, color=PALETTE[_TIER_ROLES[level]],
                          marker=_TIER_MARKERS[level], edgecolor=PALETTE["surface"], lw=0.6,
                          label=f"Tier {_ROMAN[level]}", zorder=3)  # fmt: skip
        mask = shown & ~np.isin(tier, [1, 2, 3, 4])
        if mask.any():
            a.scatter(wind[mask], bi_days[mask], s=34, facecolor="none",
                      edgecolor=PALETTE["muted"], lw=1.0, label="Tier not stated",
                      zorder=3)  # fmt: skip
        journal_axes(a, grid="y")
        a.set_xlabel("Peak 1-min sustained wind at the site, over water (kt)")
        a.set_ylabel("Business-interruption days")
        a.legend(loc="upper left", frameon=False, fontsize=8)
        add_panel_label(a, "a", "Downtime per site")

        bars = b.barh(names[::-1], values[::-1],
                      color=[PALETTE[roles.get(name, "muted")] for name in names][::-1],
                      height=0.6)  # fmt: skip
        top = max(values) if values else 1.0
        for rect, value in zip(bars, values[::-1], strict=True):
            b.text(rect.get_width() + top * 0.02, rect.get_y() + rect.get_height() / 2,
                   f"{value:,.0f} M", va="center", fontsize=8, color=PALETTE["ink"])  # fmt: skip
        journal_axes(b, grid="none")
        b.set_xlim(0, top * 1.25)
        b.set_xlabel("Ground-up loss (million USD)")
        add_panel_label(b, "b", "Loss by OED coverage")

        if title:
            if subtitle is None:
                subtitle = (
                    f"{int(shown.sum())} data-centre sites; library curves and downtime model"
                )
            add_header(a, title, subtitle, pad=26.0)
    return fig, axes
