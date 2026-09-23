#!/usr/bin/env python
"""Validate the over-land wind field against observed station winds. No losses involved.

Usage::

    python scripts/validate_land_wind.py [--storms all|wind|AL142018,...] [--from-year 2004]
                                         [--max-distance-km 200] [--max-elevation-m 500]
                                         [--no-download] [--no-sensitivities]
                                         [--representativeness PATH]

For every US landfall with archived ASOS/AWOS observations the script models the
peak 1-minute sustained wind and the peak 3-second gust at each station three
ways -- marine winds as the vortex paints them, the land surface with the
primary (Hazus Table 4-13) roughness table, and the land surface with the
alternative (Davenport-Wieringa) table -- and compares them with what the
station measured. It also checks the modelled wind *direction* at the time of
the observed peak, which is the only independent test of the inflow-angle and
sector convention.

Nothing is fitted here and no constant is adjusted to improve the result. The
sensitivities at the end quantify how much the answer depends on the choices
made upstream; they are reported, never tuned.

Observations: Iowa Environmental Mesonet ASOS/AWOS archive (Iowa State
University), decoded METAR/SPECI. Observed 2-minute means compare 1:1 with the
modelled 1-minute sustained wind; observed 5-second gusts are multiplied by
1.048 to reach a 3-second gust (Harper, Kepert & Ginger 2010, WMO/TD-1555).

Besides the sensitivities, the script computes **controls**: what a flat
multiplier on the marine wind achieves (fitted and unfitted), what one uniform
roughness achieves through the same chain, and how much of the land surface's
skill survives when its per-sector coefficient is replaced by a per-station or
a global mean. Those answer the question the error metrics on their own do
not -- how much of the improvement is the *level* of the over-land reduction
and how much is its spatial and directional *pattern*.

Land cover: (c) ESA WorldCover project 2021 / Contains modified Copernicus
Sentinel data (2021), CC-BY 4.0.

Writes ``docs/assets/figures/land_wind_validation.png`` (light) and
``land_wind_validation_dark.png`` (dark; ``--theme both``, the default), and
``docs/assets/data/land_wind_validation.json``.

``--figures-only`` redraws the figure alone: it models the shipped land surface
and the marine baseline at the stations (no sensitivity variant, no control, no
statistic), caches that frame under ``--frame-cache`` so later redraws are
instant, and leaves the JSON untouched.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from natcat import plotting
from natcat.calibration.station_winds import (
    GUST_5S_TO_3S,
    PEAK_SUSTAINED_2MIN_TO_1MIN,
    load_station_peaks,
)
from natcat.hazards.land_surface import (
    DEFAULT_FETCH_KM,
    DEFAULT_N_SECTORS,
    MARINE_ROUGHNESS_M,
    OPEN_TERRAIN_ROUGHNESS_M,
    PointCoefficients,
    effective_roughness,
    gust_coefficient,
)
from natcat.hazards.roughness import (
    BUILT_UP_CLASSES,
    DEFAULT_DATASET,
    DEFAULT_RESOLUTION_DEG,
    DEFAULT_TILE_DEG,
    ESA_WORLDCOVER_ATTRIBUTION,
    FOREST_CLASSES,
    MARINE_CLASSES,
    RoughnessGrid,
    load_roughness,
    substitute_class_roughness,
)
from natcat.hazards.wind_field import (
    DEFAULT_INFLOW_ANGLE_DEG,
    max_wind_footprint,
    wind_direction,
)
from natcat.plotting.land_surface import plot_station_validation
from natcat.tracks.pipeline import load_best_track

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "docs" / "assets" / "figures"
DATA = ROOT / "docs" / "assets" / "data"

KT_TO_MS: float = 0.514444
#: Storms whose reported damage the loss table calls wind-driven.
WIND_STORMS: tuple[str, ...] = (
    "AL041992", "AL032004", "AL112004", "AL252005", "AL142018", "AL092020", "AL282020",
)  # fmt: skip

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("validate_land_wind")


# --------------------------------------------------------------------------
# Observations
# --------------------------------------------------------------------------
def quality_control(
    peaks: pd.DataFrame,
    track: pd.DataFrame,
    *,
    max_elevation_m: float,
    sustained_ceiling: float,
    gust_ceiling: float,
    window_h: float = 12.0,
) -> pd.DataFrame:
    """Drop stations that cannot be compared with a modelled wind.

    Three screens, all definitional rather than fitted:

    1. ``suspect_outage`` -- the station stopped reporting around the time of
       closest approach, so its peak is a lower bound of unknown depth
       (issue 03 measures this gap; it lands almost exclusively on the small
       AWOS sites inside the damage swath).
    2. Elevation above ``max_elevation_m`` -- a mountain-top anemometer is not
       a surface-layer wind at all.
    3. Physically impossible values, screened against the best track: the
       reported sustained wind cannot exceed the storm's own maximum sustained
       wind in the observing window by more than ``sustained_ceiling``, nor the
       gust by more than ``gust_ceiling``. This catches the archive's
       mis-decoded reports (e.g. a 166 kt peak wind at KTCL during Ivan)
       without any reference to the model.

    Returns
    -------
    pandas.DataFrame
        The surviving rows, with the added columns ``track_vmax_kt`` (the
        best-track maximum in the window) and ``dropped_reason`` on the rows
        that were removed is *not* kept -- counts are reported by the caller.
    """
    table = peaks.copy()
    times = pd.to_datetime(track["time"]).to_numpy()
    vmax = track["max_wind_speed_kt"].to_numpy(dtype=np.float64)
    closest = pd.to_datetime(table["closest_approach_time"]).to_numpy()
    span = np.timedelta64(int(window_h * 3600), "s")
    window_max = np.array(
        [float(vmax[(times >= t - span) & (times <= t + span)].max(initial=0.0)) for t in closest]
    )
    table["track_vmax_kt"] = window_max
    plausible_sustained = table["peak_sustained_kt"] <= sustained_ceiling * window_max
    observed_gust = table[["peak_gust_kt", "peak_wind_remark_kt"]].max(axis=1)
    plausible_gust = observed_gust <= gust_ceiling * window_max
    keep = (
        (~table["suspect_outage"].astype(bool))
        & (table["elevation_m"].fillna(0.0) <= max_elevation_m)
        & (plausible_sustained | table["peak_sustained_kt"].isna())
        & (plausible_gust | observed_gust.isna())
    )
    return table[keep].reset_index(drop=True)


def observed_columns(peaks: pd.DataFrame) -> pd.DataFrame:
    """Add the observed quantities in the units the model produces.

    ``observed_sustained_kt`` is the reported 2-minute mean, compared 1:1 with
    the modelled 1-minute sustained wind. Strictly the *peak* of those means
    over a passage is a 120-second gust against the model's 60-second one, a
    factor of about 1.058 at airport roughness
    (:data:`natcat.calibration.station_winds.PEAK_SUSTAINED_2MIN_TO_1MIN`);
    that conversion would scale the observations up towards the model, so it
    is reported as a control by :func:`peak_conversion_control` and not
    applied here. ``observed_gust_kt`` prefers the continuous ``PK WND``
    remark over the report-time gust and converts the ASOS 5-second gust to
    3 seconds with :data:`natcat.calibration.station_winds.GUST_5S_TO_3S`.
    """
    table = peaks.copy()
    table["observed_sustained_kt"] = table["peak_sustained_kt"]
    gust_5s = table["peak_wind_remark_kt"].where(
        table["peak_wind_remark_kt"].notna(), table["peak_gust_kt"]
    )
    table["gust_from_remark"] = table["peak_wind_remark_kt"].notna()
    table["observed_gust_kt"] = gust_5s * GUST_5S_TO_3S
    table["observed_gust_time"] = table["peak_wind_remark_time"].where(
        table["peak_wind_remark_kt"].notna(), table["peak_gust_time"]
    )
    table["observed_gust_direction_deg"] = table["peak_wind_remark_direction_deg"].where(
        table["peak_wind_remark_kt"].notna(), table["peak_gust_direction_deg"]
    )
    return table


# --------------------------------------------------------------------------
# Effective roughness at the stations
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Variant:
    """One land-surface configuration to be evaluated at the stations.

    ``control=True`` marks a configuration that is *not* a sensitivity of the
    shipped model but a control on it -- something deliberately cruder, run
    through the same chain to show how much of the improvement the shipped
    model can claim for itself. Controls are reported in their own block and
    never mixed into the sensitivity table.
    """

    name: str
    label: str
    dataset: str = DEFAULT_DATASET
    transform: Callable[[RoughnessGrid], RoughnessGrid] | None = None
    fetch_km: float = DEFAULT_FETCH_KM
    z0_ref: float = MARINE_ROUGHNESS_M
    fixed_z0: float | None = None
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG
    control: bool = False


#: Roughness lengths of the uniform-roughness controls, in metres. Round
#: numbers spanning open terrain to forest, chosen before any of them was run
#: and all of them reported, so that none of them is a fitted parameter: the
#: question they answer is "how much of the improvement survives if the map is
#: replaced by one constant", not "which constant is best".
UNIFORM_CONTROL_Z0_M: tuple[float, ...] = (0.03, 0.10, 0.30)

#: Round, unfitted flat multipliers on the marine wind. 0.70 is the
#: conventional "land wind is about 30 % below the over-water wind" rule of
#: thumb for the sustained wind; 1.00 is the equally conventional rule that the
#: over-land 3-second gust is about equal to the over-water 1-minute sustained
#: wind, and is applied to the marine *sustained* column, not to the marine
#: gust column.
FLAT_SUSTAINED_FACTOR: float = 0.70
FLAT_GUST_FACTOR_ON_SUSTAINED: float = 1.00


def default_variants(*, sensitivities: bool) -> list[Variant]:
    """The land-surface configurations the script reports.

    The first is the shipped one; the rest are sensitivities, each isolating
    one upstream choice, and the controls of
    :data:`UNIFORM_CONTROL_Z0_M`. None of them is tuned on the result.
    """
    forest = FOREST_CLASSES[DEFAULT_DATASET]
    water = MARINE_CLASSES[DEFAULT_DATASET]
    variants = [
        Variant("land", "Land surface (Hazus table, 3 km fetch)"),
        Variant(
            "land_davenport",
            "Alternative table (Davenport-Wieringa)",
            dataset="esa_worldcover_davenport",
        ),
    ]
    if not sensitivities:
        return variants
    variants += [
        Variant(
            "open_terrain",
            "Station assumed open terrain (z0 = 0.03 m)",
            fixed_z0=OPEN_TERRAIN_ROUGHNESS_M,
        ),
        Variant(
            "forest_050",
            "Forest z0 0.50 m instead of 0.90 m",
            transform=lambda grid: substitute_class_roughness(
                grid, dict.fromkeys(forest, 0.50), source_suffix="forest z0 = 0.50 m"
            ),
        ),
        Variant(
            "marine_0003",
            "Marine z0 0.003 m instead of 0.0005 m",
            transform=lambda grid: substitute_class_roughness(
                grid, dict.fromkeys(water, 0.003), source_suffix="marine z0 = 0.003 m"
            ),
            z0_ref=0.003,
        ),
        Variant("fetch_1km", "Fetch 1 km instead of 3 km", fetch_km=1.0),
        Variant("fetch_10km", "Fetch 10 km instead of 3 km", fetch_km=10.0),
        Variant("inflow_0", "Inflow angle 0 deg instead of 22.6 deg", inflow_angle_deg=0.0),
    ]
    variants += [
        Variant(
            f"uniform_z0_{z0:g}",
            f"CONTROL: uniform roughness z0 = {z0:g} m everywhere",
            fixed_z0=z0,
            control=True,
        )
        for z0 in UNIFORM_CONTROL_Z0_M
    ]
    return variants


def station_coefficients(
    coords: np.ndarray,
    variants: Sequence[Variant],
    *,
    n_sectors: int,
    resolution_deg: float,
    tile_deg: float,
    cache_dir: Path | None,
) -> dict[str, PointCoefficients]:
    """Effective upwind roughness and coefficients at scattered stations.

    The stations are grouped into aligned tiles of ``tile_deg`` degrees and one
    roughness raster is read per tile (from the same cache the pipeline fills),
    grown by a halo of the longest fetch so a station near a tile edge still
    sees its real upwind terrain. Every variant that shares a raster is derived
    from it in place -- :func:`substitute_class_roughness` is exact -- so a
    sensitivity run costs a convolution, not a download.
    """
    fractions = tuple(
        sorted(
            set(BUILT_UP_CLASSES[DEFAULT_DATASET])
            | set(FOREST_CLASSES[DEFAULT_DATASET])
            | set(MARINE_CLASSES[DEFAULT_DATASET])
        )
    )
    z0_eff = {variant.name: np.full((coords.shape[0], n_sectors), np.nan) for variant in variants}
    for variant in variants:
        if variant.fixed_z0 is not None:
            z0_eff[variant.name][:] = variant.fixed_z0

    gridded = [v for v in variants if v.fixed_z0 is None]
    max_fetch = max((v.fetch_km for v in gridded), default=DEFAULT_FETCH_KM)
    halo_deg = max_fetch / 111.0 + 4 * resolution_deg
    tile_index = np.stack(
        [np.floor(coords[:, 0] / tile_deg), np.floor(coords[:, 1] / tile_deg)], axis=1
    ).astype(int)
    for tile in np.unique(tile_index, axis=0):
        members = np.all(tile_index == tile, axis=1)
        points = coords[members]
        # The halo is in degrees on both axes, and a degree of longitude is
        # only cos(latitude) of a degree of latitude, so it is shorter
        # east-west. It is sized from the *longest* fetch of any variant (10 km)
        # plus four cells, i.e. 0.098 degrees, which is 7.3 km of longitude even
        # at 45 N: the shipped 3 km fetch is covered with margin at every
        # latitude in this sample, and only the 10 km sensitivity variant sees a
        # slightly clipped wedge north of about 40 N. Widening the box in
        # longitude would also shift the 222 m raster origin and so jitter every
        # station's roughness in the fourth digit, which is not worth it for a
        # sensitivity row. The pipeline that builds exposure-grid coefficients
        # does scale its halo (``build_site_coefficients.halo_box``), because
        # there the halo is sized to the fetch itself.
        lon_halo_deg = halo_deg
        box = (
            float(points[:, 0].min()) - halo_deg,
            float(points[:, 0].max()) + halo_deg,
            float(points[:, 1].min()) - lon_halo_deg,
            float(points[:, 1].max()) + lon_halo_deg,
        )
        rasters: dict[str, RoughnessGrid] = {}
        for variant in gridded:
            if variant.dataset not in rasters:
                rasters[variant.dataset] = load_roughness(
                    box,
                    resolution_deg=resolution_deg,
                    dataset=variant.dataset,
                    marine_z0=MARINE_ROUGHNESS_M,
                    cache_dir=cache_dir,
                    fractions=fractions,
                    tile_deg=tile_deg,
                )
            grid = rasters[variant.dataset]
            if variant.transform is not None:
                grid = variant.transform(grid)
            z0_eff[variant.name][members] = effective_roughness(
                grid, points, n_sectors=n_sectors, fetch_km=variant.fetch_km
            )
        del rasters

    return {
        variant.name: PointCoefficients.from_effective_roughness(
            coords, z0_eff[variant.name], z0_ref=variant.z0_ref, source=variant.label
        )
        for variant in variants
    }


# --------------------------------------------------------------------------
# Modelling and metrics
# --------------------------------------------------------------------------
def model_peaks(
    track: pd.DataFrame,
    coords: np.ndarray,
    coefficients: dict[str, PointCoefficients],
    variants: Sequence[Variant],
) -> dict[str, np.ndarray]:
    """Modelled peak winds in knots for the marine baseline and every variant.

    The marine gust baseline is the over-water sustained wind times the at-sea
    3-second gust factor -- the only honest way to put a model with no land
    surface next to an observed gust.
    """
    marine = max_wind_footprint(track, coords)
    out = {
        "marine__sustained": marine,
        "marine__gust": marine * gust_coefficient(MARINE_ROUGHNESS_M),
    }
    for variant in variants:
        lookup = coefficients[variant.name]
        for measure, key in (("sustained_1min", "sustained"), ("gust_3s", "gust")):
            out[f"{variant.name}__{key}"] = max_wind_footprint(
                track,
                coords,
                land_surface=lookup,
                intensity_measure=measure,
                inflow_angle_deg=variant.inflow_angle_deg,
            )
    return out


def metrics(modelled_kt: np.ndarray, observed_kt: np.ndarray) -> dict[str, float]:
    """Bias, MAE, RMSE in m/s and the share within +/- 10 m/s.

    The +/- 10 m/s share is the statistic Reask Metryc reports for its US
    validation (89 %, with RMSE 6.66 m/s and MAE 5.01 m/s), so it is carried
    here to make the two comparable.
    """
    valid = np.isfinite(modelled_kt) & np.isfinite(observed_kt)
    if not valid.any():
        return {"n": 0}
    error = (modelled_kt[valid] - observed_kt[valid]) * KT_TO_MS
    return {
        "n": int(valid.sum()),
        "bias_ms": float(error.mean()),
        "mae_ms": float(np.abs(error).mean()),
        "rmse_ms": float(np.sqrt((error**2).mean())),
        "within_10ms": float((np.abs(error) <= 10.0).mean()),
        "observed_mean_ms": float(observed_kt[valid].mean() * KT_TO_MS),
    }


def _circular_error(modelled_deg: np.ndarray, observed_deg: np.ndarray) -> np.ndarray:
    """Signed difference of two compass directions, in ``(-180, 180]`` degrees."""
    return (modelled_deg - observed_deg + 180.0) % 360.0 - 180.0


def direction_check(
    track: pd.DataFrame,
    coords: np.ndarray,
    observed_deg: np.ndarray,
    observed_time: np.ndarray,
    *,
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
) -> np.ndarray:
    """Modelled wind direction at each station at the time of its observed peak.

    The observed direction is rounded to 10 degrees in a METAR, so anything
    inside about +/- 20 degrees is agreement.
    """
    times = pd.to_datetime(track["time"]).to_numpy()
    lat = track["latitude"].to_numpy(dtype=np.float64)
    lon = track["longitude"].to_numpy(dtype=np.float64)
    wanted = pd.to_datetime(observed_time).to_numpy()
    out = np.full(coords.shape[0], np.nan)
    for i, (point, moment) in enumerate(zip(coords, wanted, strict=True)):
        if not np.isfinite(observed_deg[i]) or moment is pd.NaT or pd.isna(moment):
            continue
        fix = int(np.argmin(np.abs(times - moment)))
        out[i] = wind_direction(
            lat[fix], lon[fix], point[None, :], inflow_angle_deg=inflow_angle_deg
        )[0]
    return out


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------
def storm_rows(which: str, from_year: int) -> pd.DataFrame:
    """Storms to validate, from the observed-loss table.

    ``included_only=False``: the storms the loss calibration excludes because
    their damage was surge or rainfall are perfectly good *wind* observations,
    and Katrina, Rita, Ike and Harvey carry some of the strongest land winds in
    the archive. Validation is against winds, never against losses, so nothing
    about the loss table should decide which storms are used here.
    """
    from natcat.calibration import load_observed_losses

    table = load_observed_losses(included_only=False)
    table = table[table["year"] >= from_year]
    if which == "wind":
        table = table[table["storm_id"].isin(WIND_STORMS)]
    elif which != "all":
        wanted = [s.strip().upper() for s in which.split(",") if s.strip()]
        table = table[table["storm_id"].isin(wanted)]
    return table.reset_index(drop=True)


def observed_frame(args: argparse.Namespace) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Quality-controlled station peaks for every storm, and the tracks that made them."""
    frames = []
    tracks: dict[str, pd.DataFrame] = {}
    for row in storm_rows(args.storms, args.from_year).itertuples(index=False):
        track = load_best_track(int(row.year), str(row.basin), str(row.storm_number))
        peaks = load_station_peaks(
            track, max_distance_km=args.max_distance_km, download=not args.no_download
        )
        if peaks.empty:
            log.warning("%s: no stations", row.name)
            continue
        n_raw = len(peaks)
        peaks = quality_control(
            peaks,
            track,
            max_elevation_m=args.max_elevation_m,
            sustained_ceiling=args.sustained_ceiling,
            gust_ceiling=args.gust_ceiling,
        )
        peaks = observed_columns(peaks)
        peaks = peaks[
            peaks["observed_sustained_kt"].notna() | peaks["observed_gust_kt"].notna()
        ].reset_index(drop=True)
        if peaks.empty:
            log.warning("%s: no usable stations after quality control", row.name)
            continue
        peaks["storm_id"] = row.storm_id
        peaks["storm_name"] = row.name
        peaks["year"] = int(row.year)
        tracks[str(row.storm_id)] = track
        frames.append(peaks)
        log.info(
            "%s (%s): %d stations, %d usable after quality control",
            row.name, row.storm_id, n_raw, len(peaks),
        )  # fmt: skip
    if not frames:
        raise SystemExit("No storm produced usable stations.")
    return pd.concat(frames, ignore_index=True), tracks


def build_frame(args: argparse.Namespace, variants: list[Variant]) -> pd.DataFrame:
    """One row per station-storm with observed and modelled peaks.

    The effective roughness is computed once for the *pooled* set of distinct
    station positions: the same airport appears in several storms, and the
    upwind terrain does not change between them, so anything else would repeat
    the same convolution a dozen times.
    """
    frame, tracks = observed_frame(args)
    coords = frame[["latitude", "longitude"]].to_numpy(dtype=np.float64)
    unique, inverse = np.unique(np.round(coords, 6), axis=0, return_inverse=True)
    inverse = np.asarray(inverse).ravel()  # numpy 2.0 returned a column here
    t0 = time.time()
    pooled = station_coefficients(
        unique,
        variants,
        n_sectors=args.n_sectors,
        resolution_deg=args.resolution_deg,
        tile_deg=args.tile_deg,
        cache_dir=args.cache_dir,
    )
    log.info(
        "Effective roughness at %d distinct stations, %d variants, %.0f s",
        len(unique), len(variants), time.time() - t0,
    )  # fmt: skip

    for column in [f"model_{k}__{m}" for k in ("marine", *(v.name for v in variants))
                   for m in ("sustained", "gust")]:  # fmt: skip
        frame[column] = np.nan
    frame["model_direction_deg"] = np.nan
    frame["model_direction_no_inflow_deg"] = np.nan

    for storm_id, group in frame.groupby("storm_id", sort=False):
        track = tracks[str(storm_id)]
        rows = group.index.to_numpy()
        points = coords[rows]
        picked = inverse[rows]
        coefficients = {
            name: PointCoefficients(
                coords=points,
                sustained=lookup.sustained[picked],
                gust=lookup.gust[picked],
                source=lookup.source,
            )
            for name, lookup in pooled.items()
        }
        for key, values in model_peaks(track, points, coefficients, variants).items():
            frame.loc[rows, f"model_{key}"] = values
        for column, inflow in (
            ("model_direction_deg", DEFAULT_INFLOW_ANGLE_DEG),
            ("model_direction_no_inflow_deg", 0.0),
        ):
            frame.loc[rows, column] = direction_check(
                track,
                points,
                group["observed_gust_direction_deg"].to_numpy(dtype=np.float64),
                group["observed_gust_time"].to_numpy(),
                inflow_angle_deg=inflow,
            )
    return frame


def least_squares_scale(modelled_kt: np.ndarray, observed_kt: np.ndarray) -> float:
    """The single multiplier on ``modelled`` that minimises the squared error.

    One fitted parameter, fitted on the *validation* observations. It exists
    only as a control: it is the best a flat land factor could possibly do on
    this data set, so it is the bar the zero-parameter physical model has to be
    measured against. Nothing in natcat uses it.
    """
    valid = np.isfinite(modelled_kt) & np.isfinite(observed_kt)
    return float((modelled_kt[valid] * observed_kt[valid]).sum() / (modelled_kt[valid] ** 2).sum())


def flat_factor_controls(frame: pd.DataFrame) -> dict[str, dict]:
    """Is the land surface worth more than one number times the marine wind?

    All the exposure is on land, so a flat multiplier is degenerate with the
    damage curve and cannot be *fitted* on losses -- but it can be fitted on
    these observations, and then it is the honest baseline for the land
    surface. Three rows per measure: the marine wind as it is, the marine wind
    times the least-squares scalar (one fitted parameter, fitted here on the
    validation set itself), and the marine wind times a round unfitted number
    (:data:`FLAT_SUSTAINED_FACTOR`, :data:`FLAT_GUST_FACTOR_ON_SUSTAINED`).
    """
    out: dict[str, dict] = {}
    marine_sustained = frame["model_marine__sustained"].to_numpy(dtype=np.float64)
    observed_sustained = frame["observed_sustained_kt"].to_numpy(dtype=np.float64)
    observed_gust = frame["observed_gust_kt"].to_numpy(dtype=np.float64)
    marine_gust = frame["model_marine__gust"].to_numpy(dtype=np.float64)

    scale_sustained = least_squares_scale(marine_sustained, observed_sustained)
    out["sustained_1min"] = {
        "least_squares_scalar": scale_sustained,
        "marine": metrics(marine_sustained, observed_sustained),
        "marine_x_least_squares_scalar": metrics(
            marine_sustained * scale_sustained, observed_sustained
        ),
        "marine_x_round_factor": metrics(
            marine_sustained * FLAT_SUSTAINED_FACTOR, observed_sustained
        ),
        "round_factor": FLAT_SUSTAINED_FACTOR,
        "land_surface": metrics(
            frame["model_land__sustained"].to_numpy(dtype=np.float64), observed_sustained
        ),
    }
    scale_gust = least_squares_scale(marine_gust, observed_gust)
    out["gust_3s"] = {
        "least_squares_scalar": scale_gust,
        "marine": metrics(marine_gust, observed_gust),
        "marine_x_least_squares_scalar": metrics(marine_gust * scale_gust, observed_gust),
        "marine_x_round_factor": metrics(
            marine_sustained * FLAT_GUST_FACTOR_ON_SUSTAINED, observed_gust
        ),
        "round_factor": FLAT_GUST_FACTOR_ON_SUSTAINED,
        "round_factor_note": (
            "applied to the marine 1-minute sustained wind, not to the marine gust column: "
            "the rule of thumb is that the over-land 3-second gust is about equal to the "
            "over-water 1-minute sustained wind"
        ),
        "land_surface": metrics(
            frame["model_land__gust"].to_numpy(dtype=np.float64), observed_gust
        ),
    }
    return out


def decomposition_controls(frame: pd.DataFrame) -> dict[str, object]:
    """How much of the land surface's skill is its pattern rather than its level?

    The realised coefficient of a row is the modelled land wind divided by the
    modelled marine wind: the sector coefficient the footprint actually used.
    Replacing it by the mean over the storms that hit that station removes the
    *directional* variation but keeps the site-to-site pattern; replacing it by
    one global mean removes both and leaves only the level. The difference
    between the three is what the spatial and directional structure is worth on
    this data set.
    """
    observed = frame["observed_sustained_kt"].to_numpy(dtype=np.float64)
    marine = frame["model_marine__sustained"].to_numpy(dtype=np.float64)
    coefficient = frame["model_land__sustained"] / frame["model_marine__sustained"]
    station_mean = coefficient.groupby(frame["station"]).transform("mean")
    global_mean = float(coefficient.mean())
    return {
        "full": metrics(frame["model_land__sustained"].to_numpy(dtype=np.float64), observed),
        "station_mean_coefficient": metrics(
            marine * station_mean.to_numpy(dtype=np.float64), observed
        ),
        "global_mean_coefficient": metrics(marine * global_mean, observed),
        "realised_coefficient": {
            "mean": global_mean,
            "sd": float(coefficient.std()),
            "sd_within_station": float((coefficient - station_mean).std()),
            "p10": float(coefficient.quantile(0.10)),
            "p90": float(coefficient.quantile(0.90)),
        },
    }


def peak_conversion_control(frame: pd.DataFrame) -> dict[str, object]:
    """What the peak-2-minute-mean conversion would do, if it were applied.

    ``peak_sustained_kt`` is the largest 2-minute mean of the passage, i.e. a
    120-second gust, while the model produces a 60-second one, so the two
    differ by ``G(60|3600) / G(120|3600)``, about 1.058 at airport roughness
    (:data:`natcat.calibration.station_winds.PEAK_SUSTAINED_2MIN_TO_1MIN`).
    Applying it scales the observations *up*, towards the model, and so
    improves every headline number; it is therefore reported and not applied.
    """
    factor = PEAK_SUSTAINED_2MIN_TO_1MIN
    observed = frame["observed_sustained_kt"].to_numpy(dtype=np.float64) * factor
    return {
        "factor": factor,
        "factor_range": [1.035, 1.079],
        "applied": False,
        "marine": metrics(frame["model_marine__sustained"].to_numpy(dtype=np.float64), observed),
        "land": metrics(frame["model_land__sustained"].to_numpy(dtype=np.float64), observed),
    }


def quality_control_sensitivity(frame: pd.DataFrame, ceilings: Sequence[float]) -> list[dict]:
    """Metrics under tighter versions of the plausibility ceiling.

    The shipped screen drops an observed sustained wind above 1.15 times the
    best-track maximum in the window. Tightening it towards 0.85 throws away
    real strong-wind observations, so if the comparison depended on where the
    line is drawn, the line would be a tuning knob. It does not.
    """
    rows = []
    for ceiling in ceilings:
        kept = frame[frame["observed_sustained_kt"] <= ceiling * frame["track_vmax_kt"]]
        observed = kept["observed_sustained_kt"].to_numpy(dtype=np.float64)
        rows.append({
            "sustained_ceiling": float(ceiling),
            "n": int(len(kept)),
            "marine": metrics(kept["model_marine__sustained"].to_numpy(dtype=np.float64), observed),
            "land": metrics(kept["model_land__sustained"].to_numpy(dtype=np.float64), observed),
        })  # fmt: skip
    return rows


def summarise(frame: pd.DataFrame, keys: Sequence[str]) -> dict[str, dict]:
    """Metrics for every model column, for sustained wind and gust."""
    out: dict[str, dict] = {}
    for key in keys:
        out[key] = {
            "sustained_1min": metrics(
                frame[f"model_{key}__sustained"].to_numpy(dtype=np.float64),
                frame["observed_sustained_kt"].to_numpy(dtype=np.float64),
            ),
            "gust_3s": metrics(
                frame[f"model_{key}__gust"].to_numpy(dtype=np.float64),
                frame["observed_gust_kt"].to_numpy(dtype=np.float64),
            ),
        }
    return out


def render_figure(frame: pd.DataFrame, path: Path, *, theme: str = "both") -> None:
    """Draw and save the four-panel station-validation figure. Nothing is fitted here.

    ``theme="both"`` writes ``<name>.png`` (light) and ``<name>_dark.png`` (dark),
    transparent; a single theme writes only its own variant.
    """
    years = pd.to_numeric(frame.get("year", pd.Series(dtype=float)), errors="coerce")
    period = f", {int(years.min())}\u2013{int(years.max())}" if years.notna().any() else ""

    def draw():
        fig, _ = plot_station_validation(
            frame,
            title="Modelled over-land peak winds against airport observations",
            subtitle=(
                f"{len(frame):,} station-storm pairs, {frame['storm_name'].nunique()} US "
                f"landfalls{period}; ASOS/AWOS stations; no parameter is fitted to them"
            ),
        )
        plotting.add_source_note(
            fig,
            "Observations: Iowa Environmental Mesonet ASOS/AWOS archive (decoded METAR/SPECI)\n"
            f"Land cover: {ESA_WORLDCOVER_ATTRIBUTION}",
        )
        return fig

    path.parent.mkdir(parents=True, exist_ok=True)
    if theme == "default":
        from natcat.plotting.style import figure_theme

        fig = draw()
        written = [plotting.save(fig, plotting.themed_path(path, figure_theme(fig)))]
    else:
        themes = ("light", "dark") if theme == "both" else (theme,)
        written = plotting.save_themes(draw, path, themes)
    for out in written:
        log.info("Wrote %s", out)


def figure_frame(args: argparse.Namespace) -> pd.DataFrame:
    """The station frame the figure needs, from the cache when one is there.

    Only the shipped land surface and the marine baseline are modelled: the
    sensitivity variants and the controls are statistics, and none of them is
    drawn. Nothing here is fitted, so a cached frame and a fresh one agree.
    """
    cache = args.frame_cache
    if cache is not None and cache.exists():
        log.info("Reusing the station frame cached at %s", cache)
        return pd.read_csv(cache)
    shipped = [v for v in default_variants(sensitivities=False) if v.name == "land"]
    frame = build_frame(args, shipped)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(cache, index=False)
        log.info("Cached the station frame to %s", cache)
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--storms", default="all")
    parser.add_argument("--from-year", type=int, default=2004)
    parser.add_argument("--max-distance-km", type=float, default=200.0)
    parser.add_argument("--max-elevation-m", type=float, default=500.0)
    parser.add_argument("--sustained-ceiling", type=float, default=1.15,
                        help="Observed sustained wind may exceed the best-track maximum in the "
                             "window by at most this factor")  # fmt: skip
    parser.add_argument("--gust-ceiling", type=float, default=1.5)
    parser.add_argument("--n-sectors", type=int, default=DEFAULT_N_SECTORS)
    parser.add_argument("--resolution-deg", type=float, default=DEFAULT_RESOLUTION_DEG)
    parser.add_argument("--tile-deg", type=float, default=DEFAULT_TILE_DEG)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--no-download", action="store_true")
    parser.add_argument("--no-sensitivities", action="store_true")
    parser.add_argument("--representativeness", type=Path, default=None,
                        help="JSON written by build_site_coefficients.py "
                             "--report-representativeness, embedded in the output")  # fmt: skip
    parser.add_argument("--out-json", type=Path, default=DATA / "land_wind_validation.json")
    parser.add_argument("--out-figure", type=Path, default=FIGURES / "land_wind_validation.png")
    parser.add_argument("--out-csv", type=Path, default=None)
    parser.add_argument(
        "--theme",
        choices=("both", "dark", "light", "default"),
        default="both",
        help="Figure theme: 'both' (published: <name>.png light and <name>_dark.png dark), "
        "'dark', 'light', or the package defaults",
    )
    parser.add_argument(
        "--figures-only",
        action="store_true",
        help="Redraw the figure from the cached station frame (built once if absent); no "
        "sensitivities, no controls, and the JSON is left untouched",
    )
    parser.add_argument(
        "--frame-cache",
        type=Path,
        default=ROOT / ".cache" / "land_wind_station_frame.csv",
        help="Where --figures-only caches the modelled station frame",
    )
    args = parser.parse_args()

    if args.figures_only:
        render_figure(figure_frame(args), args.out_figure, theme=args.theme)
        return

    variants = default_variants(sensitivities=not args.no_sensitivities)
    frame = build_frame(args, variants)
    if args.out_csv:
        frame.to_csv(args.out_csv, index=False)

    reported = [v for v in variants if not v.control]
    controls = [v for v in variants if v.control]
    keys = ["marine", *(v.name for v in reported)]
    overall = summarise(frame, keys)
    strong = frame[frame["observed_sustained_kt"] >= 30.0]
    by_storm = {
        storm: summarise(group, ["marine", "land"])
        for storm, group in frame.groupby("storm_name", sort=False)
    }
    bands = pd.cut(frame["distance_km"], [0, 50, 100, 200, np.inf])
    by_distance = {
        str(band): summarise(group, ["marine", "land"])
        for band, group in frame.groupby(bands, observed=True)
    }

    error = _circular_error(
        frame["model_direction_deg"].to_numpy(dtype=np.float64),
        frame["observed_gust_direction_deg"].to_numpy(dtype=np.float64),
    )
    error_no_inflow = _circular_error(
        frame["model_direction_no_inflow_deg"].to_numpy(dtype=np.float64),
        frame["observed_gust_direction_deg"].to_numpy(dtype=np.float64),
    )
    finite = np.isfinite(error)
    strong_dir = finite & (frame["observed_gust_kt"].to_numpy(dtype=np.float64) >= 40.0)
    direction = {
        "n": int(finite.sum()),
        "median_signed_error_deg": float(np.median(error[finite])),
        "median_abs_error_deg": float(np.median(np.abs(error[finite]))),
        "within_45deg": float((np.abs(error[finite]) <= 45.0).mean()),
        "n_strong": int(strong_dir.sum()),
        "median_signed_error_strong_deg": float(np.median(error[strong_dir])),
        "median_abs_error_strong_deg": float(np.median(np.abs(error[strong_dir]))),
        "within_45deg_strong": float((np.abs(error[strong_dir]) <= 45.0).mean()),
        "median_abs_error_no_inflow_deg": float(np.median(np.abs(error_no_inflow[finite]))),
        "median_signed_error_no_inflow_deg": float(np.median(error_no_inflow[finite])),
        "note": (
            "Positive means the modelled wind-from direction is clockwise of the observed one. "
            "METAR directions are rounded to 10 degrees."
        ),
    }

    control_block = {
        "note": (
            "Controls, not sensitivities: deliberately cruder models run through the same "
            "chain, to show how much of the improvement over the marine wind the "
            "land-surface model can claim for its spatial and directional pattern rather "
            "than for the level of the reduction. Nothing here is shipped, and the one "
            "fitted quantity (the least-squares scalar) is fitted on these observations "
            "only as a bar for the unfitted model to be measured against."
        ),
        "flat_factor": flat_factor_controls(frame),
        "uniform_roughness": {
            variant.name: {
                "label": variant.label,
                "z0_m": variant.fixed_z0,
                **summarise(frame, [variant.name])[variant.name],
            }
            for variant in controls
        },
        "decomposition_sustained": decomposition_controls(frame),
        "peak_sustained_conversion": peak_conversion_control(frame),
        "quality_control_ceiling_sensitivity": quality_control_sensitivity(
            frame, (args.sustained_ceiling, 1.05, 0.95, 0.85)
        ),
    }

    print("\nAll stations, all storms")
    print(_format_table(overall, reported))
    print(f"\nStations with an observed 2-min mean >= 30 kt ({len(strong)} of {len(frame)})")
    print(_format_table(summarise(strong, keys), reported))
    print("\nControls (all stations, sustained wind unless noted)")
    print(_format_controls(control_block))
    print(
        "\nWind direction at the observed peak: median |error| "
        f"{direction['median_abs_error_deg']:.0f} deg ({direction['n']} stations), "
        f"{direction['within_45deg']:.0%} within 45 deg; with no inflow angle "
        f"{direction['median_abs_error_no_inflow_deg']:.0f} deg"
    )

    render_figure(frame, args.out_figure, theme=args.theme)

    payload = {
        "n_station_storm_pairs": int(len(frame)),
        "n_stations": int(frame["station"].nunique()),
        "n_storms": int(frame["storm_id"].nunique()),
        "storms": sorted(frame["storm_name"].unique().tolist()),
        "settings": {
            "max_distance_km": args.max_distance_km,
            "max_elevation_m": args.max_elevation_m,
            "sustained_ceiling": args.sustained_ceiling,
            "gust_ceiling": args.gust_ceiling,
            "n_sectors": args.n_sectors,
            "roughness_resolution_deg": args.resolution_deg,
            "gust_5s_to_3s": GUST_5S_TO_3S,
            "sustained_2min_to_1min": 1.0,
            "peak_sustained_2min_to_1min_reported_not_applied": PEAK_SUSTAINED_2MIN_TO_1MIN,
        },
        "variants": {v.name: v.label for v in reported},
        "overall": overall,
        "controls": control_block,
        "strong_wind_stations": summarise(strong, keys),
        "by_storm": by_storm,
        "by_distance_km": by_distance,
        "direction": direction,
        "reask_metryc_us_reference": {"rmse_ms": 6.66, "mae_ms": 5.01, "within_10ms": 0.89},
        "sources": {
            "observations": "Iowa Environmental Mesonet ASOS/AWOS archive, Iowa State University",
            "land_cover": ESA_WORLDCOVER_ATTRIBUTION,
        },
    }
    if args.representativeness and args.representativeness.exists():
        payload["exposure_tile_representativeness"] = json.loads(
            args.representativeness.read_text()
        )
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2))
    log.info("Wrote %s and %s", args.out_json, args.out_figure)


def _format_controls(controls: dict) -> str:
    """One fixed-width line per control, in the same columns as the main table."""
    header = f"{'control':<50}{'measure':<16}{'n':>5}{'bias':>8}"
    lines = [header + f"{'MAE':>7}{'RMSE':>7}{'<10 m/s':>9}"]

    def row(label: str, measure: str, values: dict) -> None:
        if not values.get("n"):
            return
        lines.append(
            f"{label:<50}{measure:<16}{values['n']:>5}{values['bias_ms']:>8.2f}"
            f"{values['mae_ms']:>7.2f}{values['rmse_ms']:>7.2f}{values['within_10ms']:>9.1%}"
        )

    for measure, block in controls["flat_factor"].items():
        scalar = block["least_squares_scalar"]
        row("marine wind, unscaled", measure, block["marine"])
        row(f"marine x {scalar:.3f} (least squares, 1 fitted)", measure,
            block["marine_x_least_squares_scalar"])  # fmt: skip
        row(f"marine x {block['round_factor']:.2f} (round, unfitted)", measure,
            block["marine_x_round_factor"])  # fmt: skip
        row("land surface (0 fitted parameters)", measure, block["land_surface"])
    for entry in controls["uniform_roughness"].values():
        row(entry["label"], "sustained_1min", entry["sustained_1min"])
        row(entry["label"], "gust_3s", entry["gust_3s"])
    decomposition = controls["decomposition_sustained"]
    row("land surface, full per-sector coefficient", "sustained_1min", decomposition["full"])
    row("coefficient -> station mean (no direction)", "sustained_1min",
        decomposition["station_mean_coefficient"])  # fmt: skip
    row("coefficient -> one global mean (level only)", "sustained_1min",
        decomposition["global_mean_coefficient"])  # fmt: skip
    conversion = controls["peak_sustained_conversion"]
    row(f"observed x {conversion['factor']:.3f} (peak 2-min, marine)", "sustained_1min",
        conversion["marine"])  # fmt: skip
    row(f"observed x {conversion['factor']:.3f} (peak 2-min, land)", "sustained_1min",
        conversion["land"])  # fmt: skip
    for entry in controls["quality_control_ceiling_sensitivity"]:
        row(f"QC ceiling {entry['sustained_ceiling']:.2f} x track vmax, land", "sustained_1min",
            entry["land"])  # fmt: skip
    return "\n".join(lines)


def _format_table(summary: dict[str, dict], variants: Sequence[Variant]) -> str:
    """Compact fixed-width metric table, marine baseline first."""
    labels = {"marine": "Marine winds (no land surface)"}
    labels.update({v.name: v.label for v in variants})
    lines = [f"{'model':<42}{'measure':<16}{'n':>5}{'bias':>8}{'MAE':>7}{'RMSE':>7}{'<10 m/s':>9}"]
    for key, entry in summary.items():
        for measure, values in entry.items():
            if not values.get("n"):
                continue
            lines.append(
                f"{labels.get(key, key):<42}{measure:<16}{values['n']:>5}"
                f"{values['bias_ms']:>8.2f}{values['mae_ms']:>7.2f}"
                f"{values['rmse_ms']:>7.2f}{values['within_10ms']:>9.1%}"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
