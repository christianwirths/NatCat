#!/usr/bin/env python
"""Build land-surface site coefficients for the calibration region.

Usage::

    python scripts/build_site_coefficients.py [--storms wind|all|AL142018,AL032004]
                                              [--bounds LAT_MIN LAT_MAX LON_MIN LON_MAX]
                                              [--dataset esa_worldcover] [--n-sectors 8]
                                              [--fetch-km 3.0] [--aggregate built_up|mean|centre]
                                              [--resolution-deg 0.002] [--target-arcsec 150]
                                              [--tile-deg 3.0] [--out PATH] [--limit N]
                                              [--report-representativeness]

The chain is

    bounds -> load_roughness (ESA WorldCover 10 m, logarithmic-mean z0 at ~222 m)
           -> SiteCoefficients.from_roughness (upwind wedge average, 8 sectors)
           -> one cached .npz on the LitPop exposure grid (150 arcsec = 1/24 degree).

The region spans the Gulf and East coasts, so the 222 m roughness raster is far
too large to hold whole. It is therefore processed in aligned tiles of
``--tile-deg`` degrees, each grown by a halo of the fetch length so that the
upwind wedge of a cell at a tile edge still sees real terrain. Every tile is
written to its own file, so the script is resumable: re-running it skips the
tiles already on disk and only the missing ones cost anything. The ESA
WorldCover reads are cached per 3-degree source tile as well, so two regions
that overlap never download the same pixels twice.

Nothing here is fitted. The output is consumed by ``scripts/validate_land_wind.py``
(validation against station winds) and by the recalibration of the damage
function on the over-land wind basis.

Data: (c) ESA WorldCover project 2021 / Contains modified Copernicus Sentinel
data (2021), CC-BY 4.0.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import numpy as np

from natcat.calibration.cases import CONUS_BOUNDS, storm_region
from natcat.config import get_data_dir
from natcat.hazards.land_surface import (
    DEFAULT_FETCH_KM,
    DEFAULT_N_SECTORS,
    MARINE_ROUGHNESS_M,
    SiteCoefficients,
)
from natcat.hazards.roughness import (
    BUILT_UP_CLASSES,
    DEFAULT_DATASET,
    DEFAULT_RESOLUTION_DEG,
    DEFAULT_TILE_DEG,
    ESA_WORLDCOVER_ATTRIBUTION,
    FOREST_CLASSES,
    MARINE_CLASSES,
    load_roughness,
)
from natcat.tracks.pipeline import load_best_track

ROOT = Path(__file__).resolve().parents[1]

#: The seven storms whose reported damage the loss table calls wind-driven.
WIND_STORMS: tuple[str, ...] = (
    "AL041992",  # Andrew
    "AL032004",  # Charley
    "AL112004",  # Jeanne
    "AL252005",  # Wilma
    "AL142018",  # Michael
    "AL092020",  # Isaias
    "AL282020",  # Zeta
)

#: LitPop ships at 150 arcsec, i.e. 1/24 degree, with cell centres at
#: ``-90 + (k + 0.5) / 24`` in latitude and ``-180 + (k + 0.5) / 24`` in
#: longitude. The coefficient grid is built on exactly those centres so that
#: every exposure location sits in the middle of its own coefficient cell.
LITPOP_ARCSEC: float = 150.0

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("build_site_coefficients")


def exposure_axes(
    bounds: tuple[float, float, float, float], resolution_deg: float
) -> tuple[np.ndarray, np.ndarray]:
    """Cell centres of the global exposure grid that cover ``bounds``.

    Parameters
    ----------
    bounds : tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.
    resolution_deg : float
        Cell size of the exposure grid, degrees.

    Returns
    -------
    lat, lon : numpy.ndarray
        Ascending cell-centre axes, degrees.
    """
    lat_min, lat_max, lon_min, lon_max = bounds
    row0 = int(np.floor((lat_min + 90.0) / resolution_deg))
    row1 = int(np.ceil((lat_max + 90.0) / resolution_deg))
    col0 = int(np.floor((lon_min + 180.0) / resolution_deg))
    col1 = int(np.ceil((lon_max + 180.0) / resolution_deg))
    lat = -90.0 + (np.arange(row0, row1) + 0.5) * resolution_deg
    lon = -180.0 + (np.arange(col0, col1) + 0.5) * resolution_deg
    return lat, lon


def storm_bounds(storm_ids: list[str], *, margin_deg: float = 2.0) -> tuple[float, ...]:
    """Union of the exposure boxes of the given storms.

    The box of a storm is the same one ``natcat.calibration.prepare_inputs``
    uses for its LitPop exposure, so the coefficient grid covers every location
    the calibration ever evaluates.
    """
    boxes = []
    for storm_id in storm_ids:
        year = int(storm_id[4:])
        track = load_best_track(year, storm_id[:2].lower(), storm_id[2:4])
        boxes.append(storm_region(track, margin_deg=margin_deg))
    return (
        min(box[0] for box in boxes),
        max(box[1] for box in boxes),
        min(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def halo_box(
    lat_min: float, lat_max: float, lon_min: float, lon_max: float, halo_deg: float
) -> tuple[float, float, float, float]:
    """Grow a box by ``halo_deg`` of *distance*, not by ``halo_deg`` of longitude.

    A degree of longitude is ``cos(latitude)`` of a degree of latitude, so the
    same number of degrees on both axes is a shorter halo east-west, and
    increasingly so with latitude: a 3 km fetch turned into 3/111 degrees is
    only 2.0 km wide at 48 N. The longitude halo is therefore divided by the
    cosine of the *worst* (highest absolute) latitude of the box, so every cell
    in it sees at least ``halo_deg`` (in latitude-degree units) of real terrain
    upwind in every direction. The cosine is floored at 0.2 (about 78 degrees)
    so the box stays finite near the poles.

    Parameters
    ----------
    lat_min, lat_max, lon_min, lon_max : float
        The box to grow, in degrees.
    halo_deg : float
        Halo width in degrees of latitude.

    Returns
    -------
    tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` grown by the halo.

    Examples
    --------
    >>> [round(v, 4) for v in halo_box(48.0, 51.0, -75.0, -72.0, 0.03)]
    [47.97, 51.03, -75.0477, -71.9523]
    """
    worst_lat = max(abs(lat_min), abs(lat_max))
    scale = max(float(np.cos(np.radians(worst_lat))), 0.2)
    lon_halo = halo_deg / scale
    return (lat_min - halo_deg, lat_max + halo_deg, lon_min - lon_halo, lon_max + lon_halo)


def tile_boxes(bounds: tuple[float, float, float, float], tile_deg: float) -> list[tuple[int, int]]:
    """Indices ``(i, j)`` of the aligned tiles of size ``tile_deg`` covering ``bounds``."""
    lat_min, lat_max, lon_min, lon_max = bounds
    return [
        (i, j)
        for i in range(int(np.floor(lat_min / tile_deg)), int(np.ceil(lat_max / tile_deg)))
        for j in range(int(np.floor(lon_min / tile_deg)), int(np.ceil(lon_max / tile_deg)))
    ]


def build_tile(
    index: tuple[int, int],
    *,
    tile_deg: float,
    halo_deg: float,
    target_resolution_deg: float,
    dataset: str,
    resolution_deg: float,
    n_sectors: int,
    fetch_km: float,
    aggregate: str,
    cache_dir: Path | None,
) -> tuple[SiteCoefficients | None, dict]:
    """Build the coefficients of one whole aligned tile.

    The tile always covers its full ``tile_deg`` box, never a box clipped to the
    region being built. That is what makes the tile files reusable: a later,
    larger region finds them on disk and gets the whole tile rather than the
    sliver the first region happened to need.

    Returns ``(None, info)`` when the tile holds no exposure-grid cell.
    """
    i, j = index
    box = (i * tile_deg, (i + 1) * tile_deg, j * tile_deg, (j + 1) * tile_deg)
    lat, lon = exposure_axes(box, target_resolution_deg)
    # The exposure grid snaps outward to whole cells; drop the row and column
    # that belong to the next tile so tiles abut exactly once.
    lat = lat[lat < box[1]]
    lon = lon[lon < box[3]]
    if lat.size < 2 or lon.size < 2:
        return None, {"skipped": "no exposure cells"}

    fractions = tuple(
        sorted(
            set(BUILT_UP_CLASSES[dataset])
            | set(FOREST_CLASSES[dataset])
            | set(MARINE_CLASSES[dataset])
        )
    )
    halo = halo_box(float(lat[0]), float(lat[-1]), float(lon[0]), float(lon[-1]), halo_deg)
    t0 = time.time()
    grid = load_roughness(
        halo,
        resolution_deg=resolution_deg,
        dataset=dataset,
        marine_z0=MARINE_ROUGHNESS_M,
        cache_dir=cache_dir,
        fractions=fractions,
        tile_deg=DEFAULT_TILE_DEG,
    )
    t_roughness = time.time() - t0

    t0 = time.time()
    weights = (
        grid.fraction_of(BUILT_UP_CLASSES[dataset]).astype(np.float64)
        if aggregate == "built_up"
        else None
    )
    coefficients = SiteCoefficients.from_roughness(
        grid,
        lat=lat,
        lon=lon,
        n_sectors=n_sectors,
        fetch_km=fetch_km,
        aggregate=aggregate,
        weights=weights,
        source=(
            f"natcat land-surface site coefficients; {dataset}; fetch {fetch_km} km; "
            f"{n_sectors} sectors; {aggregate} aggregation; {ESA_WORLDCOVER_ATTRIBUTION}"
        ),
    )
    info = {
        "tile": [i, j],
        "bounds": [round(v, 5) for v in box],
        "shape": list(coefficients.sustained.shape),
        "raster_cells": int(grid.z0.size),
        "seconds_roughness": round(t_roughness, 2),
        "seconds_coefficients": round(time.time() - t0, 2),
        "built_up_fraction_mean": float(grid.fraction_of(BUILT_UP_CLASSES[dataset]).mean()),
    }
    return coefficients, info


def representativeness(
    index: tuple[int, int],
    *,
    aggregations: tuple[str, ...] = ("centre", "mean", "built_up"),
    **kwargs,
) -> dict:
    """Compare the three tile aggregations on one tile.

    Reports, per pair, the median and the 90th percentile of the absolute
    difference in the sustained coefficient over the tile's cells.
    """
    built: dict[str, SiteCoefficients] = {}
    for how in aggregations:
        coefficients, _ = build_tile(index, aggregate=how, **kwargs)
        if coefficients is None:
            return {}
        built[how] = coefficients
    out: dict[str, float] = {}
    for how, coefficients in built.items():
        out[f"{how}_mean"] = float(coefficients.sustained.mean())
        out[f"{how}_sd_over_cells"] = float(coefficients.sustained.mean(axis=0).std())
    names = list(built)
    for a_index, first in enumerate(names):
        for second in names[a_index + 1 :]:
            delta = np.abs(built[first].sustained - built[second].sustained)
            out[f"{first}_vs_{second}_median_abs_diff"] = float(np.median(delta))
            out[f"{first}_vs_{second}_p90_abs_diff"] = float(np.percentile(delta, 90))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--storms",
        default="wind",
        help="'wind' (the 7 wind-driven storms), 'all' (every calibration storm), "
        "or a comma-separated list of ATCF ids",
    )
    parser.add_argument("--bounds", type=float, nargs=4, default=None,
                        metavar=("LAT_MIN", "LAT_MAX", "LON_MIN", "LON_MAX"))  # fmt: skip
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--n-sectors", type=int, default=DEFAULT_N_SECTORS)
    parser.add_argument("--fetch-km", type=float, default=DEFAULT_FETCH_KM)
    parser.add_argument("--aggregate", default="built_up", choices=("centre", "mean", "built_up"))
    parser.add_argument("--resolution-deg", type=float, default=DEFAULT_RESOLUTION_DEG)
    parser.add_argument("--target-arcsec", type=float, default=LITPOP_ARCSEC)
    parser.add_argument("--tile-deg", type=float, default=DEFAULT_TILE_DEG)
    parser.add_argument("--margin-deg", type=float, default=2.0)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=None, help="Stop after N tiles (for testing)")
    parser.add_argument("--refresh", action="store_true", help="Rebuild tiles already on disk")
    parser.add_argument(
        "--report-representativeness",
        default=None,
        metavar="LAT,LON",
        help="Compare centre/mean/built-up aggregation on the tile holding this point",
    )
    args = parser.parse_args()

    target_resolution = args.target_arcsec / 3600.0
    if args.bounds is not None:
        bounds = tuple(float(v) for v in args.bounds)
        label = "custom"
    else:
        if args.storms == "wind":
            storm_ids = list(WIND_STORMS)
        elif args.storms == "all":
            from natcat.calibration import load_observed_losses

            storm_ids = list(load_observed_losses()["storm_id"])
        else:
            storm_ids = [s.strip().upper() for s in args.storms.split(",") if s.strip()]
        label = args.storms
        bounds = storm_bounds(storm_ids, margin_deg=args.margin_deg)
        log.info("%d storms -> union bounds %s", len(storm_ids), tuple(round(v, 2) for v in bounds))
    bounds = (
        max(bounds[0], CONUS_BOUNDS[0]),
        min(bounds[1], CONUS_BOUNDS[1]),
        max(bounds[2], CONUS_BOUNDS[2]),
        min(bounds[3], CONUS_BOUNDS[3]),
    )

    halo_deg = args.fetch_km / 111.0 + args.resolution_deg
    tile_kwargs = {
        "tile_deg": args.tile_deg,
        "halo_deg": halo_deg,
        "target_resolution_deg": target_resolution,
        "dataset": args.dataset,
        "resolution_deg": args.resolution_deg,
        "n_sectors": args.n_sectors,
        "fetch_km": args.fetch_km,
        "cache_dir": args.cache_dir,
    }

    if args.report_representativeness:
        lat, lon = (float(v) for v in args.report_representativeness.split(","))
        index = (int(np.floor(lat / args.tile_deg)), int(np.floor(lon / args.tile_deg)))
        stats = representativeness(index, **tile_kwargs)
        print(json.dumps(stats, indent=2))
        return

    root = Path(args.cache_dir) if args.cache_dir else get_data_dir() / "processed"
    key = (
        f"{args.dataset}_s{args.n_sectors}_f{args.fetch_km:g}_{args.aggregate}"
        f"_r{args.resolution_deg:g}_t{args.target_arcsec:g}"
    )
    tile_dir = root / "site_coefficients" / key
    tile_dir.mkdir(parents=True, exist_ok=True)
    out = args.out or root / "site_coefficients" / f"{label}_{key}.npz"

    indices = tile_boxes(bounds, args.tile_deg)
    log.info(
        "%d tiles of %g deg cover %s",
        len(indices),
        args.tile_deg,
        tuple(round(v, 2) for v in bounds),
    )
    parts: list[SiteCoefficients] = []
    infos: list[dict] = []
    started = time.time()
    for count, index in enumerate(indices, start=1):
        if args.limit is not None and count > args.limit:
            log.info("Stopping after %d tiles (--limit)", args.limit)
            break
        path = tile_dir / f"tile_{index[0]:+03d}_{index[1]:+04d}.npz"
        if path.exists() and not args.refresh:
            parts.append(SiteCoefficients.load(path))
            log.info("[%d/%d] %s cached", count, len(indices), path.name)
            continue
        coefficients, info = build_tile(index, aggregate=args.aggregate, **tile_kwargs)
        if coefficients is None:
            log.info("[%d/%d] tile %s skipped: %s", count, len(indices), index, info)
            continue
        coefficients.save(path)
        parts.append(coefficients)
        infos.append(info)
        log.info(
            "[%d/%d] %s %s roughness %.1fs coefficients %.1fs",
            count, len(indices), path.name, info["shape"],
            info["seconds_roughness"], info["seconds_coefficients"],
        )  # fmt: skip

    mosaic = SiteCoefficients.mosaic(
        parts,
        source=(
            f"natcat site coefficients, {label} storms, {args.dataset}, fetch {args.fetch_km} km, "
            f"{args.n_sectors} sectors, {args.aggregate} aggregation; {ESA_WORLDCOVER_ATTRIBUTION}"
        ),
    )
    mosaic.save(out)
    tile_bytes = sum(p.stat().st_size for p in tile_dir.glob("*.npz"))
    log.info(
        "Wrote %s: %d x %d cells, %d sectors, %.1f MB (tiles %.1f MB) in %.0f s",
        out, mosaic.lat.size, mosaic.lon.size, mosaic.n_sectors,
        out.stat().st_size / 1e6, tile_bytes / 1e6, time.time() - started,
    )  # fmt: skip
    if infos:
        print(json.dumps({"tiles_built": len(infos), "detail": infos}, indent=2))


if __name__ == "__main__":
    main()
