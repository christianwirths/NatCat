#!/usr/bin/env python
"""Regenerate every natcat documentation figure and animation.

Usage
-----
    conda run -n NatCat python scripts/make_figures.py [--years N] [--quick]
        [--skip-litpop] [--only NAME[,NAME...]] [--cache PKL]
        [--theme both|dark|light|default]

Every figure is written twice by default (``--theme both``): ``<name>.png`` in
the light theme and ``<name>_dark.png`` in the dark theme, with a transparent
ground so each sits on GitHub light/dark and MkDocs default/slate without a box
(GIFs: ``<name>.gif`` / ``<name>_dark.gif``).

Each figure is produced by its own function registered in ``FIGURES``.
Expensive objects (the fitted stochastic catalog, the loss simulation, the
portfolio) are computed once and cached in memory across figures via
``FigureCache``. A failure in one figure is logged with its traceback and
does not stop the others; the script exits non-zero if any figure failed.

Notes
-----
This script depends on the ``natcat`` core package (``natcat.tracks``,
``natcat.hazards``, ``natcat.exposure``, ``natcat.loss``, ``natcat.stochastic``,
``natcat.financial``) as specified in the v1 refactor spec. Until that core
lands, running this script end to end is expected to fail; it can still be
imported and its CLI/figure registry exercised.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
FIGURES_DIR = REPO_ROOT / "docs" / "assets" / "figures"
ANIMATIONS_DIR = REPO_ROOT / "docs" / "assets" / "animations"
DATA_DIR = REPO_ROOT / "docs" / "assets" / "data"

logger = logging.getLogger("make_figures")

# Hurricane Michael (2018), AL142018.
MICHAEL_YEAR = 2018
MICHAEL_BASIN = "al"
MICHAEL_STORM_NUMBER = "14"
MICHAEL_TRACK_EXTENT = (-92, -72, 16, 38)
MICHAEL_FOOTPRINT_EXTENT = (-89, -79, 24.3, 33.2)

# Land-surface figures. The site-coefficient grid is built once by
# scripts/build_site_coefficients.py (ESA WorldCover 10 m -> effective upwind
# roughness -> per-sector coefficients) and cached under data/processed; the
# land figures are skipped with an explanatory error when it is absent.
SITE_COEFFICIENTS_PATH = (
    Path("processed") / "site_coefficients" / "all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz"
)
# (lat_min, lat_max, lon_min, lon_max) around Michael's landfall swath.
MICHAEL_LAND_BOUNDS = (28.6, 33.2, -87.5, -82.5)
#: Extent ``(lon_min, lon_max, lat_min, lat_max)`` of the Michael damage comparison.
MICHAEL_LAND_DAMAGE_EXTENT = (-87.2, -83.0, 29.4, 32.6)
ESA_ATTRIBUTION_NOTE = (
    "Land cover: ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
    "processed by the ESA WorldCover consortium, CC-BY 4.0"
)

# LitPop USA bounds: (lat_min, lat_max, lon_min, lon_max).
LITPOP_USA_BOUNDS = (24.5, 32.0, -87.6, -80.0)
SYNTHETIC_PORTFOLIO_N = 3000

CATALOG_EXTENT = (-100, -10, 0, 50)
RETURN_PERIODS = (10, 50, 100, 250)

FIGURES: dict[str, Callable[[FigureCache], None]] = {}


def figure(name: str) -> Callable[[Callable[[FigureCache], None]], Callable[[FigureCache], None]]:
    """Register a function under ``name`` in the module-level figure registry."""

    def decorator(fn: Callable[[FigureCache], None]) -> Callable[[FigureCache], None]:
        FIGURES[name] = fn
        return fn

    return decorator


class FigureCache:
    """Lazily computes and caches objects shared across several figures.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI arguments (``years``, ``skip_litpop``, ...).
    """

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self._site_coefficients = None
        self._michael_coefficients = None
        self._michael_track = None
        self._portfolio = None
        self._catalog_model = None
        self._catalog = None
        self._simulation_results = None
        self._ep = None

    @property
    def michael_track(self) -> pd.DataFrame:
        """Processed best track for Hurricane Michael (2018)."""
        if self._michael_track is None:
            from natcat.tracks import load_best_track

            # Spline interpolation between the six-hourly fixes: a smooth path with a
            # continuously turning heading instead of a kink at every fix. The package
            # default (and everything calibrated) is linear; for Michael the modelled
            # loss differs by less than half a percent.
            self._michael_track = load_best_track(
                MICHAEL_YEAR, MICHAEL_BASIN, MICHAEL_STORM_NUMBER, method="spline"
            )
        return self._michael_track

    @property
    def site_coefficients(self):
        """Cached land-surface ``SiteCoefficients`` for the calibration region."""
        if self._site_coefficients is None:
            from natcat.config import get_data_dir
            from natcat.hazards import SiteCoefficients

            path = get_data_dir() / SITE_COEFFICIENTS_PATH
            if not path.exists():
                raise FileNotFoundError(
                    f"{path} is missing; build it once with "
                    "`python scripts/build_site_coefficients.py --storms all` "
                    "(needs the rasterio extra and about 500 MB of ESA WorldCover downloads)"
                )
            self._site_coefficients = SiteCoefficients.load(path)
        return self._site_coefficients

    @property
    def michael_coefficients(self):
        """``SiteCoefficients`` cropped to ``MICHAEL_LAND_BOUNDS``."""
        if self._michael_coefficients is None:
            from natcat.hazards import SiteCoefficients

            full = self.site_coefficients
            lat_min, lat_max, lon_min, lon_max = MICHAEL_LAND_BOUNDS
            rows = (full.lat >= lat_min) & (full.lat <= lat_max)
            cols = (full.lon >= lon_min) & (full.lon <= lon_max)
            self._michael_coefficients = SiteCoefficients(
                lat=full.lat[rows],
                lon=full.lon[cols],
                sustained=full.sustained[:, rows][:, :, cols],
                gust=full.gust[:, rows][:, :, cols],
                source=full.source,
            )
        return self._michael_coefficients

    @property
    def portfolio(self) -> pd.DataFrame:
        """Exposure portfolio: LitPop USA (default) or synthetic (``--skip-litpop``)."""
        if self._portfolio is None:
            if self.args.skip_litpop:
                from natcat.exposure import synthetic_portfolio

                lat_min, lat_max, lon_min, lon_max = LITPOP_USA_BOUNDS
                self._portfolio = synthetic_portfolio(
                    SYNTHETIC_PORTFOLIO_N,
                    bounds=(lat_min, lat_max, lon_min, lon_max),
                    seed=42,
                )
            else:
                from natcat.exposure import load_litpop_exposure

                self._portfolio = load_litpop_exposure("USA", bounds=LITPOP_USA_BOUNDS)
        return self._portfolio

    @property
    def catalog_model(self):
        """Fitted ``SyntheticTCCatalog`` (genesis + transitions + frequency)."""
        if self._catalog_model is None:
            from natcat.config import get_raw_data_dir
            from natcat.stochastic import SyntheticTCCatalog

            model = SyntheticTCCatalog(seed=42)
            model.fit(get_raw_data_dir())
            self._catalog_model = model
        return self._catalog_model

    @property
    def catalog(self) -> pd.DataFrame:
        """Generated synthetic catalog (long-format DataFrame) for ``self.args.years``."""
        if self._catalog is None:
            self._catalog = self.catalog_model.generate(n_years=self.args.years)
        return self._catalog

    @property
    def simulation_results(self):
        """Cached ``LossSimulator`` run over the requested number of years."""
        if self._simulation_results is None:
            import pickle

            from natcat.loss import LossSimulator
            from natcat.vulnerability import EmanuelVulnerability

            cache = Path(self.args.cache) if self.args.cache else None
            if cache is not None and cache.exists():
                with cache.open("rb") as fh:
                    cached = pickle.load(fh)
                if cached.n_years == self.args.years:
                    logger.info("Loaded cached simulation results from %s", cache)
                    self._simulation_results = cached
                    return cached
                logger.info(
                    "Cache at %s has %d years, expected %d; re-running.",
                    cache,
                    cached.n_years,
                    self.args.years,
                )

            simulator = LossSimulator(
                self.catalog_model,
                self.portfolio,
                EmanuelVulnerability.calibrated(),
                seed=42,
            )
            self._simulation_results = simulator.run(self.args.years, progress=True)
            if cache is not None:
                cache.parent.mkdir(parents=True, exist_ok=True)
                with cache.open("wb") as fh:
                    pickle.dump(self._simulation_results, fh)
                logger.info("Cached simulation results to %s", cache)
        return self._simulation_results

    @property
    def ep(self):
        """Cached ``ExceedanceProbability`` fitted on the simulation results."""
        if self._ep is None:
            from natcat.financial import ExceedanceProbability

            self._ep = ExceedanceProbability.from_simulation(self.simulation_results)
        return self._ep


def _save(fig, path: Path) -> None:
    """Save a figure as ``name.png`` (light) or ``name_dark.png`` (dark), transparent."""
    from natcat.plotting.style import figure_theme, save, themed_path

    save(fig, themed_path(path, figure_theme(fig)))


def _animation_path(path: Path) -> Path:
    """GIF path in the current map theme: ``name.gif`` light, ``name_dark.gif`` dark."""
    from natcat.plotting.style import default_theme, themed_path

    return themed_path(path, default_theme("map"))


@figure("michael_track")
def fig_michael_track(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_track

    fig, _ = plot_track(
        ctx.michael_track,
        extent=MICHAEL_TRACK_EXTENT,
        title="Hurricane Michael (AL142018): best track and intensity",
        subtitle=(
            "NHC best track, 7–12 Oct 2018 · colour: Saffir–Simpson category of the "
            "1-min sustained wind at each fix"
        ),
    )
    add_source_note(fig, "Source: NHC ATCF best track (AL142018)")
    _save(fig, FIGURES_DIR / "michael_track.png")


@figure("michael_footprint")
def fig_michael_footprint(ctx: FigureCache) -> None:
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossCalculator
    from natcat.plotting import add_source_note, plot_footprint
    from natcat.vulnerability import EmanuelVulnerability

    # Computed once and reused by the second theme of a --theme both run.
    results = getattr(ctx, "_michael_results", None)
    if results is None:
        hazard = TropicalCycloneHazard(ctx.michael_track)
        calculator = LossCalculator(hazard, EmanuelVulnerability.calibrated())
        results = calculator.compute(ctx.portfolio)
        ctx._michael_results = results

    exposure = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure"
    fig, _ = plot_footprint(
        results,
        extent=MICHAEL_FOOTPRINT_EXTENT,
        value="damage_ratio",
        portfolio=ctx.portfolio,
        track=ctx.michael_track,
        title="Hurricane Michael (AL142018): modelled damage ratio",
        subtitle=(
            "Peak 1-min sustained wind and calibrated Emanuel (2011) damage function on "
            f"{exposure} tiles · landfall 10 Oct 2018"
        ),
    )
    exposure_source = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure (CLIMADA)"
    add_source_note(fig, f"Source: NHC ATCF best track (AL142018); {exposure_source}")
    _save(fig, FIGURES_DIR / "michael_footprint.png")


def _michael_animation_times(track: pd.DataFrame) -> pd.DatetimeIndex:
    """Frame times of the Michael animations: hourly while the storm is on the map."""
    # The full track spends days outside the map before and after landfall. Show the
    # storm from six hours before its centre enters the plotted extent (its wind field
    # arrives first) until six hours after the centre leaves it.
    lon_min, lon_max, lat_min, lat_max = MICHAEL_FOOTPRINT_EXTENT
    on_map = track["longitude"].between(lon_min, lon_max) & track["latitude"].between(
        lat_min, lat_max
    )
    on_map_times = pd.to_datetime(track.loc[on_map, "time"])
    start = (on_map_times.min() - pd.Timedelta("6h")).floor("h")
    end = (on_map_times.max() + pd.Timedelta("6h")).ceil("h")
    # Hourly frames at four per second: the storm and its wind overlay move smoothly
    # and slowly enough to follow.
    return pd.date_range(start, end, freq="1h")


@figure("michael_animation")
def fig_michael_animation(ctx: FigureCache) -> None:
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossCalculator
    from natcat.plotting import animate_footprint
    from natcat.vulnerability import EmanuelVulnerability

    track = ctx.michael_track
    # Computed once and reused by the second theme of a --theme both run.
    cached = getattr(ctx, "_michael_history", None)
    if cached is None:
        hazard = TropicalCycloneHazard(track)
        calculator = LossCalculator(hazard, EmanuelVulnerability.calibrated())
        history = calculator.compute_history(ctx.portfolio, _michael_animation_times(track))
        ctx._michael_history = cached = (hazard, history)
    hazard, history = cached

    exposure = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure (CLIMADA)"
    animate_footprint(
        history,
        track=track,
        portfolio=ctx.portfolio,
        hazard=hazard,
        extent=MICHAEL_FOOTPRINT_EXTENT,
        value="damage_ratio",
        step="1h",
        fps=4,
        path=_animation_path(ANIMATIONS_DIR / "michael_damage_evolution.gif"),
        title="Hurricane Michael (AL142018): modelled damage ratio, hourly",
        subtitle=(
            f"Marine 1-min sustained wind, calibrated Emanuel (2011) curve, {exposure} · "
            "NHC best track"
        ),
    )


@figure("michael_land_surface")
def fig_michael_land_surface(ctx: FigureCache) -> None:
    from natcat.hazards import max_wind_footprint
    from natcat.plotting import add_source_note, plot_wind_field_panels

    coefficients = ctx.michael_coefficients
    lat, lon = coefficients.lat, coefficients.lon
    grid_lat, grid_lon = np.meshgrid(lat, lon, indexing="ij")
    coords = np.column_stack([grid_lat.ravel(), grid_lon.ravel()])
    track = ctx.michael_track

    fields = {
        "Marine 1-min sustained (package default)": max_wind_footprint(track, coords),
        "Over-land 1-min sustained": max_wind_footprint(track, coords, land_surface=coefficients),
        "Over-land 3-s gust": max_wind_footprint(
            track, coords, land_surface=coefficients, intensity_measure="gust_3s"
        ),
    }
    fig, _ = plot_wind_field_panels(
        {name: values.reshape(grid_lat.shape) for name, values in fields.items()},
        lat=lat,
        lon=lon,
        track=track,
        title="Hurricane Michael (AL142018): peak wind on three wind bases",
        subtitle=(
            "Lifetime peak wind (kt) at 10 m on the site-coefficient grid, one shared colour "
            "scale · over-land: 8 direction sectors, 3 km upwind fetch"
        ),
        label="Peak wind at 10 m (kt)",
    )
    add_source_note(fig, f"Source: NHC ATCF best track (AL142018). {ESA_ATTRIBUTION_NOTE}.")
    _save(fig, FIGURES_DIR / "michael_land_surface.png")


@figure("site_coefficient_map")
def fig_site_coefficient_map(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_site_coefficient_map

    coefficients = ctx.michael_coefficients
    fig, _ = plot_site_coefficient_map(
        coefficients,
        sector=0,
        title="Site coefficient for northerly wind, Florida Panhandle and south Georgia",
        subtitle=(
            "Over-land / over-water 1-min sustained wind at 10 m, sector 0 of 8 (wind from "
            "the north), 3 km upwind fetch"
        ),
    )
    add_source_note(
        fig,
        "8 wind-direction sectors, 3 km upwind fetch.\n"
        "Land cover: ESA WorldCover project 2021 / Contains modified Copernicus Sentinel "
        "data (2021)\nprocessed by the ESA WorldCover consortium, CC-BY 4.0.",
    )
    _save(fig, FIGURES_DIR / "site_coefficient_map.png")


@figure("michael_land_damage")
def fig_michael_land_damage(ctx: FigureCache) -> None:
    """Michael's damage ratio on the default and the over-land wind, and their ratio."""
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossCalculator
    from natcat.plotting import add_source_note, plot_damage_comparison
    from natcat.vulnerability import EmanuelVulnerability

    track = ctx.michael_track
    marine = TropicalCycloneHazard(track)
    land = TropicalCycloneHazard(
        track, land_surface=ctx.site_coefficients, intensity_measure="sustained_1min"
    )
    reference = LossCalculator(marine, EmanuelVulnerability.calibrated()).compute(ctx.portfolio)
    over_land = LossCalculator(land, EmanuelVulnerability.for_hazard(land)).compute(ctx.portfolio)

    fig, _ = plot_damage_comparison(
        reference,
        over_land,
        extent=MICHAEL_LAND_DAMAGE_EXTENT,
        track=track,
        title="Hurricane Michael (AL142018): damage ratio on marine and over-land wind",
        subtitle=(
            "Modelled damage ratio per exposure tile, each wind basis with its own calibrated "
            "Emanuel (2011) curve · c: tile-by-tile ratio, tiles below 0.5 % on both omitted"
        ),
    )
    exposure_source = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure (CLIMADA)"
    add_source_note(
        fig,
        f"Source: NHC ATCF best track (AL142018); {exposure_source}. {ESA_ATTRIBUTION_NOTE}.",
    )
    _save(fig, FIGURES_DIR / "michael_land_damage.png")


@figure("michael_animation_land")
def fig_michael_animation_land(ctx: FigureCache) -> None:
    """The marine animation's twin, on the opt-in over-land sustained wind."""
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossCalculator
    from natcat.plotting import animate_footprint
    from natcat.vulnerability import EmanuelVulnerability

    track = ctx.michael_track
    # Computed once and reused by the second theme of a --theme both run.
    cached = getattr(ctx, "_michael_history_land", None)
    if cached is None:
        hazard = TropicalCycloneHazard(
            track, land_surface=ctx.site_coefficients, intensity_measure="sustained_1min"
        )
        # The curve has to be the one fitted on this wind basis, or the losses are
        # wrong by a large factor; for_hazard reads the basis off the hazard.
        calculator = LossCalculator(hazard, EmanuelVulnerability.for_hazard(hazard))
        history = calculator.compute_history(ctx.portfolio, _michael_animation_times(track))
        ctx._michael_history_land = cached = (hazard, history)
    hazard, history = cached

    exposure = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure"
    animate_footprint(
        history,
        track=track,
        portfolio=ctx.portfolio,
        hazard=hazard,
        extent=MICHAEL_FOOTPRINT_EXTENT,
        value="damage_ratio",
        step="1h",
        fps=4,
        path=_animation_path(ANIMATIONS_DIR / "michael_damage_evolution_land.gif"),
        title="Hurricane Michael (AL142018): modelled damage ratio, over-land wind, hourly",
        subtitle=(
            f"Over-land 1-min sustained wind, refitted curve, {exposure} "
            "· ESA WorldCover 2021, CC-BY 4.0"
        ),
    )


@figure("wind_profile")
def fig_wind_profile(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_wind_profile

    fig, _ = plot_wind_profile()
    add_source_note(fig, "Source: natcat parametric wind field (modified Rankine vortex)")
    _save(fig, FIGURES_DIR / "wind_profile.png")


@figure("vulnerability_curves")
def fig_vulnerability_curves(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_vulnerability

    fig, _ = plot_vulnerability()
    add_source_note(fig, "Source: natcat logistic wind vulnerability curves")
    _save(fig, FIGURES_DIR / "vulnerability_curves.png")


@figure("rmw_heuristic")
def fig_rmw_heuristic(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_rmw_heuristic

    fig, _ = plot_rmw_heuristic()
    add_source_note(
        fig, "Source: Willoughby, Darling & Rahn (2006), eq. 7a; natcat legacy step table"
    )
    _save(fig, FIGURES_DIR / "rmw_heuristic.png")


@figure("genesis_points")
def fig_genesis_points(ctx: FigureCache) -> None:
    # ASSUMPTION (verify once natcat.stochastic lands): GenesisModel exposes a
    # `.sample(n, rng=None) -> pd.DataFrame` method returning latitude/longitude
    # columns, and a `.kde` attribute holding the fitted scipy.stats.gaussian_kde
    # (fit on stacked [latitude, longitude], matching plot_genesis's expectation).
    from natcat.plotting import add_source_note, plot_genesis
    from natcat.stochastic.genesis import extract_genesis_points

    model = ctx.catalog_model
    historical = extract_genesis_points(model.tracks)
    rng = np.random.default_rng(42)
    synthetic = model.genesis.sample(300, rng=rng)
    fig, _ = plot_genesis(
        historical,
        synthetic,
        kde=getattr(model.genesis, "kde", None),
        title="Tropical cyclone genesis: observed and sampled from the fitted density",
        subtitle="North Atlantic · first best-track fix of each storm, and "
        f"{len(synthetic):,} points drawn from the Gaussian kernel density fitted to them",
    )
    add_source_note(fig, "Source: NHC ATCF best tracks 1900\u20132020; natcat genesis model")
    _save(fig, FIGURES_DIR / "genesis_points.png")


@figure("land_decay")
def fig_land_decay(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_land_decay
    from natcat.stochastic import extract_landfall_segments

    model = ctx.catalog_model
    segments = extract_landfall_segments(model.tracks)
    # The fitted sample: landfalls at tropical-storm strength or more, the first
    # 48 h over land. A landfall segment is one over-land run after a landfall,
    # so a storm with several landfalls contributes several.
    shown = segments[(segments["wind_at_landfall_kt"] >= 34.0) & (segments["hours"] <= 48.0)]
    starts = (
        (shown["storm"].diff() != 0)
        | (shown["hours"].diff() <= 0)
        | (shown["wind_at_landfall_kt"].diff() != 0)
    )
    fig, _ = plot_land_decay(
        model.land_decay,
        segments,
        title="Maximum sustained wind after landfall, observed and modelled",
        subtitle=f"NHC best tracks, North Atlantic · {int(starts.sum()):,} landfall segments "
        f"(landfall \u2265 34 kt) of {shown['storm'].nunique():,} storms, {len(shown):,} "
        "over-land fixes · median and IQR per 3-h bin",
    )
    add_source_note(fig, "Source: NHC ATCF best tracks, landfalling North Atlantic storms")
    _save(fig, FIGURES_DIR / "land_decay.png")


@figure("synthetic_tracks")
def fig_synthetic_tracks(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_catalog_comparison

    historical = ctx.catalog_model.tracks
    rng = np.random.default_rng(42)
    sample_size = min(150, len(historical))
    indices = rng.choice(len(historical), size=sample_size, replace=False)
    historical_sample = [historical[i] for i in indices]

    fig, _ = plot_catalog_comparison(
        historical_sample,
        ctx.catalog,
        extent=CATALOG_EXTENT,
        max_storms=150,
        title="North Atlantic tropical cyclone tracks: historical and synthetic",
        subtitle=f"Random samples of {sample_size} storms each · synthetic event set of "
        f"{ctx.args.years:,} simulated years · colour: Saffir–Simpson category along the track",
    )
    add_source_note(
        fig, "Source: NHC ATCF best tracks 1900\u20132020; natcat stochastic track generator"
    )
    _save(fig, FIGURES_DIR / "synthetic_tracks.png")


# Data-centre explainer figures. All but the last two need no data files: they
# evaluate the model on the methodology page's worked-example site.
DATACENTRE_SOURCE = (
    "Source: natcat DataCentreModel, curve library {library}, data-centre parameter set {params}"
)
#: The user guide's 40-site synthetic portfolio: (n, seed, (lat_min, lat_max, lon_min, lon_max)).
DATACENTRE_PORTFOLIO = (40, 7, (29.3, 31.2, -87.0, -84.0))


def _datacentre_model(ctx: FigureCache):
    """The data-centre model on the packaged library, built once per run."""
    model = getattr(ctx, "_datacentre_model", None)
    if model is None:
        from natcat.vulnerability import DataCentreModel

        model = ctx._datacentre_model = DataCentreModel()
    return model


def _datacentre_source(ctx: FigureCache) -> str:
    model = _datacentre_model(ctx)
    return DATACENTRE_SOURCE.format(library=model.library.version, params=model.params.version)


def _datacentre_michael(ctx: FigureCache):
    """Michael on the user guide's synthetic data-centre portfolio.

    The default (linear) track interpolation, not the spline of the map figures, so
    the numbers match the user guide's ``by_coverage()`` output.
    """
    cached = getattr(ctx, "_datacentre_michael_cache", None)
    if cached is None:
        from natcat.exposure import synthetic_datacentre_portfolio
        from natcat.tracks import load_best_track

        n, seed, bounds = DATACENTRE_PORTFOLIO
        track = load_best_track(MICHAEL_YEAR, MICHAEL_BASIN, MICHAEL_STORM_NUMBER)
        portfolio = synthetic_datacentre_portfolio(n, seed=seed, bounds=bounds)
        cached = ctx._datacentre_michael_cache = (track, portfolio)
    return cached


@figure("dc_components")
def fig_dc_components(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_datacentre_components

    fig, _ = plot_datacentre_components(_datacentre_model(ctx))
    add_source_note(fig, _datacentre_source(ctx))
    _save(fig, FIGURES_DIR / "dc_components.png")


@figure("dc_timeline")
def fig_dc_timeline(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_datacentre_timeline

    fig, _ = plot_datacentre_timeline(_datacentre_model(ctx), winds=(100.0, 120.0))
    add_source_note(fig, _datacentre_source(ctx))
    _save(fig, FIGURES_DIR / "dc_timeline.png")


@figure("dc_wind_response")
def fig_dc_wind_response(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_datacentre_wind_response

    fig, _ = plot_datacentre_wind_response(_datacentre_model(ctx))
    add_source_note(fig, _datacentre_source(ctx))
    _save(fig, FIGURES_DIR / "dc_wind_response.png")


@figure("dc_tier")
def fig_dc_tier(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_datacentre_tiers

    fig, _ = plot_datacentre_tiers(_datacentre_model(ctx), reference_wind=100.0)
    add_source_note(fig, _datacentre_source(ctx))
    _save(fig, FIGURES_DIR / "dc_tier.png")


@figure("dc_michael")
def fig_dc_michael(ctx: FigureCache) -> None:
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossEngine
    from natcat.plotting import add_source_note, plot_datacentre_event
    from natcat.vulnerability import LibraryVulnerability

    model = _datacentre_model(ctx)
    track, portfolio = _datacentre_michael(ctx)
    engine = LossEngine(LibraryVulnerability(model.library), datacentre=model)
    result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")
    n, seed, _ = DATACENTRE_PORTFOLIO
    fig, _ = plot_datacentre_event(
        result,
        portfolio,
        title="Hurricane Michael (2018) on a synthetic data-centre portfolio",
        subtitle=(
            f"{n} sites, Florida Panhandle and south Georgia; marine wind field; library curves "
            "and downtime model"
        ),
    )
    add_source_note(
        fig,
        f"Source: NHC ATCF best track AL142018; synthetic_datacentre_portfolio({n}, seed={seed}); "
        "natcat LossEngine",
    )
    _save(fig, FIGURES_DIR / "dc_michael.png")


@figure("dc_land")
def fig_dc_land(ctx: FigureCache) -> None:
    from natcat.hazards import TropicalCycloneHazard
    from natcat.plotting import add_source_note, plot_site_wind_reduction

    track, portfolio = _datacentre_michael(ctx)
    coords = np.column_stack([portfolio.column("Latitude"), portfolio.column("Longitude")])
    coords = coords.astype(float)
    land = ctx.site_coefficients

    def peak(**kwargs) -> np.ndarray:
        return np.asarray(TropicalCycloneHazard(track, **kwargs).compute_intensity(coords), float)

    marine = peak()
    fig, _ = plot_site_wind_reduction(
        marine,
        peak(land_surface=land),
        peak(land_surface=land, intensity_measure="gust_3s"),
        title="Land surface at the data-centre sites, Hurricane Michael",
        subtitle=(
            f"{marine.size} synthetic sites; site coefficients from ESA WorldCover, 8 wind "
            "sectors, 3 km upwind fetch"
        ),
    )
    add_source_note(
        fig,
        "Land cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data "
        "(2021), CC-BY 4.0 · NHC ATCF best track AL142018",
    )
    _save(fig, FIGURES_DIR / "dc_land.png")


@figure("curve_library")
def fig_curve_library(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_curve_library

    fig, _ = plot_curve_library(_datacentre_model(ctx).library)
    add_source_note(
        fig,
        "Source: natcat curve library (Hazus 5.1 analogues); fallback fitted to 7 US landfall "
        "losses",
    )
    _save(fig, FIGURES_DIR / "curve_library.png")


def _simulation_source(ctx: FigureCache) -> str:
    """Source line shared by the figures drawn from the loss simulation."""
    exposure = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure (CLIMADA)"
    years = ctx.simulation_results.n_years
    return (
        f"Source: natcat stochastic event set fitted to NHC ATCF best tracks, "
        f"{years:,} simulated years on {exposure}"
    )


@figure("annual_loss_distribution")
def fig_annual_loss_distribution(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_annual_loss_distribution

    fig, _ = plot_annual_loss_distribution(ctx.simulation_results.annual_losses)
    add_source_note(fig, _simulation_source(ctx))
    _save(fig, FIGURES_DIR / "annual_loss_distribution.png")


@figure("ep_curves")
def fig_ep_curves(ctx: FigureCache) -> None:
    from natcat.plotting import add_source_note, plot_ep_curve

    exposure = "synthetic exposure" if ctx.args.skip_litpop else "LitPop exposure"
    fig, _ = plot_ep_curve(
        ctx.ep,
        highlight_rps=RETURN_PERIODS,
        title="Annual loss exceedance probability",
        subtitle=(
            f"Ground-up loss (USD) on {exposure}, 24.5\u201332\u00b0 N, "
            f"80\u201387.6\u00b0 W \u00b7 {ctx.ep.n_years:,} simulated years of the natcat "
            "stochastic event set"
        ),
    )
    add_source_note(fig, _simulation_source(ctx))
    _save(fig, FIGURES_DIR / "ep_curves.png")


def write_simulation_summary(ctx: FigureCache) -> None:
    """Write AAL and return-period losses to docs/assets/data/simulation_summary.json."""
    results = ctx.simulation_results
    ep = ctx.ep

    def _loss_at(rp: int, kind: str) -> float:
        return float(np.atleast_1d(ep.loss_at_return_period(rp, kind=kind))[0])

    summary = {
        "n_years": int(results.n_years),
        "n_events": len(results.events),
        "aal": float(results.aal),
        "return_periods": {
            str(rp): {"aep": _loss_at(rp, "aep"), "oep": _loss_at(rp, "oep")}
            for rp in RETURN_PERIODS
        },
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(DATA_DIR / "simulation_summary.json", "w") as handle:
        json.dump(summary, handle, indent=2)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for make_figures.py."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--years", type=int, default=1000, help="Simulation years (default: 1000)")
    parser.add_argument(
        "--cache",
        default=None,
        help="Pickle path for the simulation results; reused on later runs with the same --years",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Fast smoke run: caps --years at 200 for quick iteration",
    )
    parser.add_argument(
        "--skip-litpop",
        action="store_true",
        help="Use natcat.exposure.synthetic_portfolio instead of LitPop",
    )
    parser.add_argument(
        "--only",
        type=str,
        default=None,
        help=f"Comma-separated figure names to generate. Known: {', '.join(sorted(FIGURES))}",
    )
    parser.add_argument(
        "--theme",
        choices=("both", "dark", "light", "default"),
        default="both",
        help="Theme of every figure: 'both' (published: <name>.png light and <name>_dark.png "
        "dark, transparent), 'dark', 'light', or 'default' (the package defaults: light "
        "charts, dark maps)",
    )
    args = parser.parse_args(argv)
    if args.quick:
        args.years = min(args.years, 200)
    return args


def main(argv: list[str] | None = None) -> int:
    """Entry point: generate the requested figures, isolating failures."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    ANIMATIONS_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if args.only is None:
        names = list(FIGURES)
    else:
        names = [n.strip() for n in args.only.split(",") if n.strip()]
    unknown = sorted(set(names) - set(FIGURES))
    if unknown:
        logger.error("Unknown figure name(s): %s. Known: %s", unknown, sorted(FIGURES))
        return 1

    import matplotlib.pyplot as plt

    from natcat.plotting.style import set_theme

    themes = ("light", "dark") if args.theme == "both" else (args.theme,)
    ctx = FigureCache(args)
    failures: list[str] = []

    for theme in themes:
        set_theme(None if theme == "default" else theme)
        for name in names:
            logger.info("Generating %s (%s theme) ...", name, theme)
            start = time.perf_counter()
            try:
                FIGURES[name](ctx)
            except Exception:  # noqa: BLE001 - isolate failures so other figures still run
                logger.error("Figure %r failed:\n%s", name, traceback.format_exc())
                failures.append(f"{name} ({theme})")
            else:
                logger.info("  %s done in %.1fs", name, time.perf_counter() - start)
            finally:
                plt.close("all")
    set_theme(None)

    if {"ep_curves", "annual_loss_distribution"} & set(names):
        logger.info("Writing simulation_summary.json ...")
        try:
            write_simulation_summary(ctx)
        except Exception:  # noqa: BLE001 - isolate failures so other figures still run
            logger.error("Writing simulation_summary.json failed:\n%s", traceback.format_exc())
            failures.append("simulation_summary.json")

    if failures:
        logger.error("Failed: %s", failures)
        return 1
    logger.info("All figures generated successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
