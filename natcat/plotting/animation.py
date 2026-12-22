"""Animated footprint evolution (requires cartopy + Pillow, imported lazily).

Notes
-----
``matplotlib.animation`` itself is lightweight, but this module draws on a
cartopy base map, so cartopy is imported lazily inside ``animate_footprint``
(via ``natcat.plotting.maps``) to keep module import cheap and optional.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from natcat.plotting.maps import (
    DAMAGE_RATIO_FLOOR,
    _category_from_kt,
    _category_key,
    _category_segments,
    _draw_exposure,
    _format_usd,
    _free_corner_scale_bar,
    _inset_table,
    _require_cartopy,
    _slim_colorbar,
    base_map,
    damage_ratio_ceiling,
    tiling_marker_size,
)
from natcat.plotting.style import (
    PALETTE,
    SAFFIR_SIMPSON_COLORS,
    add_header,
    damage_colormap,
    default_theme,
    style_context,
    wind_colormap,
)

__all__ = ["animate_footprint"]

_VALUE_FLOORS = {"damage_ratio": DAMAGE_RATIO_FLOOR, "loss": 0.0, "intensity": 0.0}
_VALUE_LABELS = {
    "damage_ratio": "Damage ratio so far",
    "loss": "Loss so far (USD)",
    "intensity": "Peak 1-min wind so far (kt)",
}
_CATEGORY_NAMES = {
    "TD": "Tropical depression",
    "TS": "Tropical storm",
    "C1": "Category 1",
    "C2": "Category 2",
    "C3": "Category 3",
    "C4": "Category 4",
    "C5": "Category 5",
}

#: Band edges (kt) of the wind overlay: the 34/50/64 kt wind radii the wind field
#: is fitted to, then the Saffir-Simpson category 2-5 thresholds.
WIND_OVERLAY_LEVELS: tuple[float, ...] = (34.0, 50.0, 64.0, 83.0, 96.0, 113.0, 137.0)
#: Height (map-axes fraction) of the progress timeline strip under the map, below
#: the longitude labels, and of the legends under it.
_TIMELINE_Y: float = -0.072
_LEGEND_Y: float = -0.172
#: Opacity of the filled wind bands: the damage layer still reads through, the bands
#: stay distinct from one another.
WIND_OVERLAY_ALPHA: float = 0.5
#: Spacing (degrees) of the regular grid the overlay is evaluated on. The overlay is
#: drawn as one banded raster rather than filled contours, whose translucent polygons
#: overlap by a pixel and leave a darker ring at every band edge; the grid is
#: therefore about as fine as a rendered pixel.
WIND_OVERLAY_RESOLUTION: float = 0.01


def _value_colormap(value: str, theme: str):
    """Colormap of the animated layer in the given theme."""
    if value == "damage_ratio":
        return damage_colormap(theme)
    if value == "loss":
        return "magma" if theme == "dark" else "magma_r"
    return "YlOrRd_r" if theme == "dark" else "YlOrRd"


def _landfall_time(track: pd.DataFrame) -> pd.Timestamp | None:
    """Time of the first water-to-land crossing of the storm centre, if any."""
    try:
        from natcat.stochastic.genesis import is_land

        land = is_land(track["latitude"].to_numpy(), track["longitude"].to_numpy())
    except Exception:  # noqa: BLE001 - the land mask is an optional nicety
        return None
    crossing = np.flatnonzero(land[1:] & ~land[:-1])
    return pd.Timestamp(track["time"].iloc[crossing[0] + 1]) if crossing.size else None


def _subsample_times(times: list[pd.Timestamp], step: str) -> list[pd.Timestamp]:
    """Keep the first timestamp and subsequent ones at least ``step`` apart."""
    if not times:
        return []
    step_td = pd.Timedelta(step)
    kept = [times[0]]
    for t in times[1:]:
        if t - kept[-1] >= step_td:
            kept.append(t)
    return kept


def animate_footprint(
    history: pd.DataFrame,
    *,
    track: pd.DataFrame | None = None,
    portfolio: pd.DataFrame | None = None,
    extent,
    value: Literal["damage_ratio", "loss", "intensity"] = "damage_ratio",
    step: str = "6h",
    fps: int = 2,
    path: str | Path = "footprint.gif",
    title: str | None = None,
    subtitle: str | None = None,
    dpi: int = 120,
    hazard=None,
    wind_levels: tuple[float, ...] = WIND_OVERLAY_LEVELS,
    max_value: float | None = None,
    theme: str | None = None,
) -> Path:
    """Animate the growth of a hazard/loss footprint alongside the storm track.

    Each frame is a map in the house style: a two-level header, a small live
    table with the time, the storm's intensity and the cumulative modelled
    loss, the track growing in Saffir-Simpson colours behind the storm marker,
    a progress timeline with the landfall marked, a kilometre scale bar and
    slim legends under the map. The GIF has an opaque ground in the theme's
    surface colour (``#FFFFFF`` light, ``#0D1117`` dark), because a GIF cannot
    hold partial transparency.

    Parameters
    ----------
    history : pandas.DataFrame
        Long-format loss-history DataFrame with a ``time`` column plus
        portfolio columns and ``intensity``/``damage_ratio``/``loss``
        (as produced by ``LossCalculator.compute_history``).
    track : pandas.DataFrame, optional
        Storm track, drawn incrementally up to the current frame time and
        coloured by Saffir-Simpson category, with a storm marker at the current
        position.
    portfolio : pandas.DataFrame, optional
        Full exposure drawn once as a static background layer of faint dots.
    extent : sequence of float
        Map extent ``(lon_min, lon_max, lat_min, lat_max)``.
    value : {"damage_ratio", "loss", "intensity"}, default "damage_ratio"
        Which column to animate.
    step : str, default "6h"
        Minimum spacing between animation frames (pandas frequency string).
    fps : int, default 2
        Frames per second of the saved GIF.
    path : str or pathlib.Path, default "footprint.gif"
        Output path; parent directories are created as needed.
    title, subtitle : str, optional
        Header above the map (see :func:`~natcat.plotting.style.add_header`).
    dpi : int, default 120
        Render resolution; kept modest to bound file size (~8 MB target).
    hazard : TropicalCycloneHazard, optional
        When given, the storm's *instantaneous* wind field at each frame time
        (``hazard.compute_intensity_snapshots``) is drawn as a see-through
        overlay of filled wind-speed bands that moves with the storm, on top of
        the accumulating ``value`` layer. Any object with that method works.
    wind_levels : tuple of float, default WIND_OVERLAY_LEVELS
        Ascending band edges (kt) of the wind overlay. Wind below the first
        level is not drawn; the last band is open-ended.
    max_value : float, optional
        Upper end of the colour scale. Defaults to the largest value in
        ``history``, for ``"damage_ratio"`` rounded up to the next 0.1
        (:func:`~natcat.plotting.maps.damage_ratio_ceiling`), so the spatial
        pattern uses the whole colour range. Pass ``1.0`` for a damage scale
        that is comparable across storms.
    theme : {"dark", "light"}, optional
        Map theme; :data:`~natcat.plotting.style.MAP_THEME` (dark) by default.

    Returns
    -------
    pathlib.Path
        The path the GIF was saved to.

    Examples
    --------
    >>> animate_footprint(history, track=track, extent=(-90, -78, 24, 34))  # doctest: +SKIP
    >>> animate_footprint(history, track=track, hazard=hazard, extent=extent)  # doctest: +SKIP
    """
    ccrs, _ = _require_cartopy()
    from matplotlib.animation import FuncAnimation, PillowWriter
    from matplotlib.collections import LineCollection
    from matplotlib.colors import to_rgb

    if value not in _VALUE_LABELS:
        raise ValueError(f"value must be one of {sorted(_VALUE_LABELS)}, got {value!r}")
    wind_levels = tuple(float(level) for level in wind_levels)
    if hazard is not None and (len(wind_levels) < 2 or np.any(np.diff(wind_levels) <= 0)):
        raise ValueError("wind_levels must hold at least two strictly ascending values")
    theme = theme or default_theme("map")
    dark = theme == "dark"

    with style_context(theme):
        import matplotlib.pyplot as plt

        history = history.copy()
        history["time"] = pd.to_datetime(history["time"])
        times = [pd.Timestamp(t) for t in _subsample_times(sorted(history["time"].unique()), step)]
        has_intensity = False
        if track is not None:
            track = track.copy()
            track["time"] = pd.to_datetime(track["time"])
            has_intensity = "max_wind_speed_kt" in track.columns

        # Sized to the map: a GIF has an opaque ground, so empty margins would show.
        # Taller than the map needs by one strip: the progress timeline sits in
        # its own band under the longitude labels, above the legends.
        fig, ax = base_map(extent, figsize=(7.4, 8.1), states=True, theme=theme)
        fig.subplots_adjust(left=0.085, right=0.975, top=0.892, bottom=0.175)

        if portfolio is not None and len(portfolio):
            _draw_exposure(ax, portfolio, ccrs, zorder=2)

        if max_value is not None:
            vmax = float(max_value)
        elif value == "damage_ratio":
            vmax = damage_ratio_ceiling(history[value])
        else:
            vmax = float(np.nanmax(history[value].to_numpy()) or 1.0)
        cmap = _value_colormap(value, theme)
        locations = history[["longitude", "latitude"]].drop_duplicates()
        marker_size = tiling_marker_size(ax, locations["longitude"], locations["latitude"])
        damage_scatter = ax.scatter(
            [],
            [],
            s=marker_size,
            marker="s",
            cmap=cmap,
            vmin=0.0,
            vmax=vmax,
            linewidth=0,
            alpha=0.95,
            transform=ccrs.PlateCarree(),
            zorder=4,
        )
        # An empty scatter ignores the cmap keyword (no colour data yet), so pin it here.
        damage_scatter.set_cmap(cmap)
        damage_scatter.set_clim(0.0, vmax)

        # -- storm track: a soft halo under a line coloured by category, grown frame by frame
        # The same thin casing as the static maps: dark on both grounds, so the pale
        # category colours stay visible over light land and over the damage layer.
        (track_halo,) = ax.plot(
            [],
            [],
            color=PALETTE["surface"] if dark else PALETTE["ink"],
            linewidth=3.8 if dark else 3.5,
            alpha=0.85 if dark else 0.55,
            solid_capstyle="round",
            transform=ccrs.PlateCarree(),
            zorder=5,
        )
        track_line = LineCollection(
            [], linewidths=2.0, capstyle="round", transform=ccrs.PlateCarree(), zorder=5.1
        )
        ax.add_collection(track_line)
        segments = colors = None
        if track is not None and len(track) > 1:
            if has_intensity:
                segments, colors = _category_segments(track)
            else:
                points = track[["longitude", "latitude"]].to_numpy(dtype=float)
                segments = np.stack([points[:-1], points[1:]], axis=1)
                colors = [PALETTE["track"]] * len(segments)
        track_times = track["time"].to_numpy() if track is not None else None

        marker_kw = {"transform": ccrs.PlateCarree(), "linewidth": 0}
        storm_halo = ax.scatter(
            [], [], s=520, color=PALETTE["ink"], alpha=0.14 if dark else 0.10, zorder=6, **marker_kw
        )
        storm_marker = ax.scatter(
            [],
            [],
            s=64,
            color=PALETTE["red"],
            edgecolor=PALETTE["ink"],
            linewidths=1.3,
            zorder=6.1,
            transform=ccrs.PlateCarree(),
        )

        # -- live table: small type, sized once for the widest value each row takes
        rows = [("Time (UTC)", ""), ("Cumulative modelled loss", "")]
        widest = ["00 Oct 0000 · 00:00", "$000.0M"]
        if has_intensity:
            rows.append(("Storm intensity (1-min)", ""))
            widest.append("Tropical depression · 000 kt")
        avoid = [history.loc[history[value] > _VALUE_FLOORS[value], ["longitude", "latitude"]]]
        if track is not None:
            avoid.append(track[["longitude", "latitude"]])
        card: list = []
        corner = _inset_table(
            ax,
            rows,
            loc="best",
            avoid=pd.concat(avoid).to_numpy(dtype=float),
            widest=widest,
            artists=card,
            bottom_margin=30.0,
        )
        has_loss = "loss" in history.columns
        if not has_loss:
            card[1].set_text("n/a")
        # Scale bar in the free bottom corner.
        _free_corner_scale_bar(ax, corner, y=0.06)

        # -- legends under the map
        saturates = value == "damage_ratio" and vmax < 1.0
        wide = hazard is None
        _slim_colorbar(
            fig,
            ax,
            damage_scatter,
            _VALUE_LABELS[value],
            rect=(0.0, _LEGEND_Y, 0.46 if wide else 0.29, 0.018),
            extend="max" if saturates else "neither",
        )
        if has_intensity:
            _category_key(ax, anchor=(1.0, _LEGEND_Y))

        wind_image = None
        if hazard is not None:
            from matplotlib.cm import ScalarMappable
            from matplotlib.colors import BoundaryNorm

            lon_min, lon_max, lat_min, lat_max = extent
            spacing = WIND_OVERLAY_RESOLUTION
            grid_lon = np.arange(lon_min, lon_max + spacing, spacing)
            grid_lat = np.arange(lat_min, lat_max + spacing, spacing)
            mesh_lon, mesh_lat = np.meshgrid(grid_lon, grid_lat)
            grid_coords = np.c_[mesh_lat.ravel(), mesh_lon.ravel()]

            # The last band is open-ended; give it an upper edge no wind speed reaches.
            band_edges = [*wind_levels, 1.0e4]
            wind_cmap = wind_colormap(len(wind_levels), theme)
            wind_norm = BoundaryNorm(band_edges, wind_cmap.N)

            half = 0.5 * spacing
            wind_image = ax.imshow(
                np.zeros((*mesh_lon.shape, 4)),
                extent=(
                    grid_lon[0] - half,
                    grid_lon[-1] + half,
                    grid_lat[0] - half,
                    grid_lat[-1] + half,
                ),
                origin="lower",
                interpolation="nearest",
                transform=ccrs.PlateCarree(),
                zorder=4.5,
            )
            ax.set_extent(extent, crs=ccrs.PlateCarree())

            wind_cbar = _slim_colorbar(
                fig,
                ax,
                ScalarMappable(norm=wind_norm, cmap=wind_cmap),
                "1-min wind now (kt)",
                rect=(0.345, _LEGEND_Y, 0.29, 0.018),
                extend="max",
                spacing="uniform",
                ticks=list(wind_levels),
            )
            wind_cbar.solids.set_alpha(min(1.0, WIND_OVERLAY_ALPHA + 0.35))
            wind_cbar.ax.set_xticklabels([f"{level:g}" for level in wind_levels])

        # -- progress timeline in its own strip under the map (not on the map's
        # edge, where a time would read as a longitude), landfall marked on it
        strip = dict(transform=ax.transAxes, clip_on=False, solid_capstyle="butt")
        ax.plot([0, 1], [_TIMELINE_Y, _TIMELINE_Y], color=PALETTE["grid"], lw=5, zorder=15,
                **strip)  # fmt: skip
        (progress,) = ax.plot([0, 0], [_TIMELINE_Y, _TIMELINE_Y], color=PALETTE["accent"],
                              lw=5, zorder=16, **strip)  # fmt: skip
        span = max((times[-1] - times[0]) / pd.Timedelta("1s"), 1.0)
        below = _TIMELINE_Y - 0.013
        edge_text = dict(transform=ax.transAxes, fontsize=7.5, color=PALETTE["muted"],
                         va="top", clip_on=False)  # fmt: skip
        ax.text(0.0, below, f"{times[0]:%d %b %H:%M} UTC", ha="left", **edge_text)
        ax.text(1.0, below, f"{times[-1]:%d %b %H:%M} UTC", ha="right", **edge_text)
        landfall = _landfall_time(track) if track is not None else None
        if landfall is not None and times[0] < landfall < times[-1]:
            where = ((landfall - times[0]) / pd.Timedelta("1s")) / span
            ax.plot([where, where], [_TIMELINE_Y - 0.010, _TIMELINE_Y + 0.010],
                    transform=ax.transAxes, color=PALETTE["ink"], lw=1.3, zorder=17,
                    clip_on=False)  # fmt: skip
            ax.text(
                # No clock time: the crossing is found on the land mask, whose
                # coast is coarser than the best-track landfall time.
                where, below, "Landfall", transform=ax.transAxes,
                fontsize=7.5, fontweight="medium", color=PALETTE["ink"], ha="center", va="top",
                zorder=17, clip_on=False,
            )  # fmt: skip

        if title:
            add_header(ax, title, subtitle)

        def _update(frame_index: int):
            current_time = times[frame_index]
            snapshot = history[history["time"] <= current_time]
            latest = snapshot.groupby(["latitude", "longitude"], as_index=False)[value].max()
            damaged = latest[latest[value] > _VALUE_FLOORS[value]].sort_values(value, kind="stable")
            if len(damaged):
                damage_scatter.set_offsets(np.c_[damaged["longitude"], damaged["latitude"]])
                damage_scatter.set_array(damaged[value].to_numpy())

            if has_loss:
                total = snapshot.groupby(["latitude", "longitude"])["loss"].max().sum()
                card[1].set_text(_format_usd(float(total)) if total >= 1e3 else "$0")
            card[0].set_text(f"{pd.Timestamp(current_time):%d %b %Y · %H:%M}")

            if track is not None and segments is not None:
                n_fixes = int(np.searchsorted(track_times, np.datetime64(current_time), "right"))
                if n_fixes >= 1:
                    last = track.iloc[n_fixes - 1]
                    shown = max(n_fixes - 1, 0)
                    track_line.set_segments(segments[:shown])
                    track_line.set_color(colors[:shown])
                    track_halo.set_data(
                        track["longitude"].to_numpy()[:n_fixes],
                        track["latitude"].to_numpy()[:n_fixes],
                    )
                    position = [[last["longitude"], last["latitude"]]]
                    storm_halo.set_offsets(position)
                    storm_marker.set_offsets(position)
                    if has_intensity:
                        category = _category_from_kt([last["max_wind_speed_kt"]])[0]
                        storm_marker.set_facecolor(SAFFIR_SIMPSON_COLORS[category])
                        card[2].set_text(
                            f"{_CATEGORY_NAMES[category]} · {last['max_wind_speed_kt']:.0f} kt"
                        )

            if wind_image is not None:
                # One snapshot per frame: the fine grid is too large to hold for all frames.
                winds = hazard.compute_intensity_snapshots(grid_coords, [current_time])
                winds = winds.reshape(mesh_lon.shape)
                rgba = wind_cmap(wind_norm(winds))
                rgba[..., 3] = np.where(winds >= wind_levels[0], WIND_OVERLAY_ALPHA, 0.0)
                wind_image.set_data(rgba)

            elapsed = ((pd.Timestamp(current_time) - times[0]) / pd.Timedelta("1s")) / span
            progress.set_data([0.0, float(elapsed)], [_TIMELINE_Y, _TIMELINE_Y])
            return damage_scatter, track_line, storm_marker

        ground = [round(255 * c) for c in to_rgb(PALETTE["surface"])]

        class _SharedPaletteWriter(PillowWriter):
            """GIF writer that quantises every frame to one palette, without dithering.

            Pillow otherwise picks an adaptive palette per frame, which bands the
            colour bars and shifts the legend colours from frame to frame.
            """

            def finish(self):
                from PIL import Image

                frames = [frame.convert("RGB") for frame in self._frames]
                # Palette from frames spread over the whole animation, so the blends of
                # wind overlay and damage at landfall are represented as well.
                picks = sorted({*np.linspace(0, len(frames) - 1, 12).astype(int).tolist()})
                width, height = frames[0].size
                sample = Image.new("RGB", (width * len(picks), height))
                for slot, index in enumerate(picks):
                    sample.paste(frames[index], (slot * width, 0))
                # Octree keeps small but distinct colour patches (legend, colour bars)
                # that median cut spends on the large grey and blue map areas.
                palette = sample.quantize(
                    colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE
                )
                # Snap the palette entry nearest the ground to the exact host colour
                # (#FFFFFF or #0D1117), so the GIF blends into the page around it.
                entries = np.asarray(palette.getpalette()[: 3 * 256], dtype=float).reshape(-1, 3)
                nearest = int(np.argmin(((entries - np.asarray(ground)) ** 2).sum(axis=1)))
                entries[nearest] = ground
                palette.putpalette(entries.astype(np.uint8).ravel().tolist())
                indexed = [
                    frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames
                ]
                indexed[0].save(
                    self.outfile,
                    save_all=True,
                    append_images=indexed[1:],
                    duration=int(1000 / self.fps),
                    loop=0,
                    optimize=False,
                )

        anim = FuncAnimation(fig, _update, frames=len(times), blit=False)
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        anim.save(
            out_path,
            writer=_SharedPaletteWriter(fps=fps),
            dpi=dpi,
            savefig_kwargs={"facecolor": fig.get_facecolor()},
        )
        plt.close(fig)

    return out_path
