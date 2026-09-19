"""Tests for the site-coefficient pipeline and the station-wind validation.

Everything here is offline: the network parts (ESA WorldCover reads, the IEM
station archive) are exercised by the scripts themselves, and only the pure
logic they rest on is tested.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from natcat.hazards.land_surface import (
    MARINE_ROUGHNESS_M,
    OPEN_TERRAIN_ROUGHNESS_M,
    PointCoefficients,
    SiteCoefficients,
    gust_coefficient,
    site_coefficient,
)
from natcat.hazards.roughness import (
    BUILT_UP_CLASSES,
    FOREST_CLASSES,
    LAND_COVER_ROUGHNESS,
    MARINE_CLASSES,
    RoughnessGrid,
    aggregate_roughness,
    class_fractions,
    substitute_class_roughness,
)
from natcat.hazards.roughness import _block_class_fraction as block_class_fraction

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load_script(name: str):
    """Import a file in ``scripts/`` as a module (they are not a package)."""
    spec = importlib.util.spec_from_file_location(f"_natcat_script_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


validate = _load_script("validate_land_wind")
build = _load_script("build_site_coefficients")


@pytest.fixture
def classes() -> np.ndarray:
    """A 12x12 land-cover raster of forest, built-up, grass and water."""
    rng = np.random.default_rng(7)
    return rng.choice(np.array([10, 30, 50, 80]), size=(12, 12))


@pytest.fixture
def mixed_grid(classes: np.ndarray) -> RoughnessGrid:
    """A 3x3-cell roughness grid with the class fractions kept."""
    block = 4
    z0 = aggregate_roughness(classes, block, marine_z0=MARINE_ROUGHNESS_M)
    codes, fractions = class_fractions(classes, block)
    stored = {code: np.zeros(z0.shape, dtype=np.float32) for code in (0, 10, 50, 80, 95)}
    stored.update({int(code): fractions[i] for i, code in enumerate(codes)})
    return RoughnessGrid(
        lat=np.array([30.0, 30.002, 30.004]),
        lon=np.array([-85.0, -84.998, -84.996]),
        z0=z0.astype(np.float32),
        source="synthetic",
        metadata={"dataset": "esa_worldcover", "marine_z0": MARINE_ROUGHNESS_M},
        fractions=stored,
    )


# -- roughness: class fractions -------------------------------------------------------------
def test_block_class_fraction_matches_class_fractions(classes: np.ndarray) -> None:
    codes, fractions = class_fractions(classes, 4)
    for index, code in enumerate(codes):
        assert np.allclose(block_class_fraction(classes, 4, int(code)), fractions[index])


def test_fractions_sum_to_one(mixed_grid: RoughnessGrid) -> None:
    total = sum(mixed_grid.fractions.values())
    assert np.allclose(total, 1.0)


def test_fraction_of_groups_and_complains(mixed_grid: RoughnessGrid) -> None:
    built_up = mixed_grid.fraction_of(BUILT_UP_CLASSES["esa_worldcover"])
    assert built_up.shape == mixed_grid.z0.shape
    assert np.allclose(built_up, mixed_grid.fractions[50])
    with pytest.raises(KeyError, match="were not stored"):
        mixed_grid.fraction_of((20,))


def test_fractions_round_trip_through_save(mixed_grid: RoughnessGrid, tmp_path: Path) -> None:
    path = mixed_grid.save(tmp_path / "grid.npz")
    reloaded = RoughnessGrid.load(path)
    assert sorted(reloaded.fractions) == sorted(mixed_grid.fractions)
    for code, values in mixed_grid.fractions.items():
        assert np.allclose(reloaded.fractions[code], values)


def test_fraction_shape_is_validated(mixed_grid: RoughnessGrid) -> None:
    with pytest.raises(ValueError, match="has shape"):
        RoughnessGrid(
            lat=mixed_grid.lat,
            lon=mixed_grid.lon,
            z0=mixed_grid.z0,
            source="s",
            fractions={10: np.zeros((2, 2), dtype=np.float32)},
        )


# -- roughness: exact class substitution ----------------------------------------------------
def test_substitute_class_roughness_is_exact(
    classes: np.ndarray, mixed_grid: RoughnessGrid
) -> None:
    """The substituted grid equals a rebuild from the classes with the new table."""
    table = dict(LAND_COVER_ROUGHNESS["esa_worldcover"])
    for code in MARINE_CLASSES["esa_worldcover"]:
        table[code] = MARINE_ROUGHNESS_M
    for code in FOREST_CLASSES["esa_worldcover"]:
        table[code] = 0.50
    codes, fractions = class_fractions(classes, 4)
    expected = np.exp(
        np.tensordot(np.log([table[int(code)] for code in codes]), fractions, axes=(0, 0))
    )
    changed = substitute_class_roughness(
        mixed_grid, dict.fromkeys(FOREST_CLASSES["esa_worldcover"], 0.50)
    )
    assert np.allclose(changed.z0, expected, rtol=1e-5)
    assert changed.metadata["class_roughness_overrides"] == {"10": 0.5, "95": 0.5}


def test_substitute_class_roughness_marine(mixed_grid: RoughnessGrid) -> None:
    changed = substitute_class_roughness(mixed_grid, {80: 0.003, 0: 0.003})
    water = mixed_grid.fractions[80]
    ratio = np.log(changed.z0) - np.log(mixed_grid.z0)
    assert np.allclose(ratio, water * (np.log(0.003) - np.log(MARINE_ROUGHNESS_M)), atol=1e-5)


def test_substitute_class_roughness_needs_the_fraction(mixed_grid: RoughnessGrid) -> None:
    with pytest.raises(KeyError, match="no stored area fraction"):
        substitute_class_roughness(mixed_grid, {20: 0.1})


def test_substitute_class_roughness_rejects_non_positive(mixed_grid: RoughnessGrid) -> None:
    with pytest.raises(ValueError, match="must be positive"):
        substitute_class_roughness(mixed_grid, {10: 0.0})


# -- land surface: tile aggregation ---------------------------------------------------------
@pytest.fixture
def chequerboard() -> tuple[RoughnessGrid, np.ndarray]:
    """A fine grid alternating forest and open terrain, with a built-up mask."""
    ny = nx = 40
    lat = 30.0 + np.arange(ny) * 0.002
    lon = -85.0 + np.arange(nx) * 0.002
    rough = (np.add.outer(np.arange(ny), np.arange(nx)) % 2).astype(bool)
    z0 = np.where(rough, 0.9, OPEN_TERRAIN_ROUGHNESS_M).astype(np.float32)
    built = np.where(rough, 0.0, 1.0).astype(np.float64)
    return RoughnessGrid(lat=lat, lon=lon, z0=z0, source="synthetic"), built


def test_mean_aggregation_is_smoother_than_centre(chequerboard) -> None:
    grid, _ = chequerboard
    target_lat = grid.lat[0] + 0.005 + np.arange(4) * 0.01
    target_lon = grid.lon[0] + 0.005 + np.arange(4) * 0.01
    common = {"lat": target_lat, "lon": target_lon, "fetch_km": 0.3}
    centre = SiteCoefficients.from_roughness(grid, **common)
    mean = SiteCoefficients.from_roughness(grid, aggregate="mean", **common)
    assert mean.sustained.std() < centre.sustained.std()
    assert abs(float(mean.sustained.mean()) - float(centre.sustained.mean())) < 0.05


def test_built_up_weighting_follows_the_open_cells(chequerboard) -> None:
    """Weighting by the built-up mask pulls the coefficient towards the open cells."""
    grid, built = chequerboard
    target_lat = grid.lat[0] + 0.005 + np.arange(4) * 0.01
    target_lon = grid.lon[0] + 0.005 + np.arange(4) * 0.01
    common = {"lat": target_lat, "lon": target_lon, "fetch_km": 0.3}
    mean = SiteCoefficients.from_roughness(grid, aggregate="mean", **common)
    weighted = SiteCoefficients.from_roughness(grid, aggregate="built_up", weights=built, **common)
    assert float(weighted.sustained.mean()) > float(mean.sustained.mean())


def test_built_up_weighting_falls_back_to_the_plain_mean(chequerboard) -> None:
    grid, _ = chequerboard
    target_lat = grid.lat[0] + 0.005 + np.arange(4) * 0.01
    target_lon = grid.lon[0] + 0.005 + np.arange(4) * 0.01
    common = {"lat": target_lat, "lon": target_lon, "fetch_km": 0.3}
    mean = SiteCoefficients.from_roughness(grid, aggregate="mean", **common)
    zero = SiteCoefficients.from_roughness(
        grid, aggregate="built_up", weights=np.zeros(grid.z0.shape), **common
    )
    assert np.allclose(zero.sustained, mean.sustained)


def test_aggregation_arguments_are_validated(chequerboard) -> None:
    grid, built = chequerboard
    with pytest.raises(ValueError, match="aggregate must be one of"):
        SiteCoefficients.from_roughness(grid, aggregate="median")
    with pytest.raises(ValueError, match="needs weights"):
        SiteCoefficients.from_roughness(grid, aggregate="built_up")
    with pytest.raises(ValueError, match="only used with"):
        SiteCoefficients.from_roughness(grid, aggregate="mean", weights=built)
    with pytest.raises(ValueError, match="raster shape"):
        SiteCoefficients.from_roughness(grid, aggregate="built_up", weights=built[:2])
    with pytest.raises(ValueError, match="non-negative"):
        SiteCoefficients.from_roughness(grid, aggregate="built_up", weights=-built)


def test_finer_target_than_raster_falls_back_to_centre(chequerboard) -> None:
    """A target grid finer than the raster has empty cells; they keep the centre sample."""
    grid, _ = chequerboard
    target_lat = grid.lat[0] + np.arange(8) * 0.0005
    target_lon = grid.lon[0] + np.arange(8) * 0.0005
    common = {"lat": target_lat, "lon": target_lon, "fetch_km": 0.3}
    centre = SiteCoefficients.from_roughness(grid, **common)
    mean = SiteCoefficients.from_roughness(grid, aggregate="mean", **common)
    assert np.allclose(centre.sustained, mean.sustained, atol=0.02)


# -- land surface: mosaic -------------------------------------------------------------------
def test_mosaic_reassembles_a_split_grid(chequerboard) -> None:
    grid, _ = chequerboard
    target_lat = grid.lat[0] + 0.005 + np.arange(6) * 0.01
    target_lon = grid.lon[0] + 0.005 + np.arange(4) * 0.01
    whole = SiteCoefficients.from_roughness(grid, lat=target_lat, lon=target_lon, fetch_km=0.3)
    parts = [
        SiteCoefficients.from_roughness(
            grid, lat=target_lat[start:stop], lon=target_lon, fetch_km=0.3
        )
        for start, stop in ((0, 2), (2, 6))
    ]
    mosaic = SiteCoefficients.mosaic(parts, source="glued")
    assert np.allclose(mosaic.lat, target_lat)
    assert np.allclose(mosaic.lon, target_lon)
    assert np.array_equal(mosaic.sustained, whole.sustained)
    assert mosaic.source == "glued"


def test_mosaic_leaves_gaps_at_marine_exposure(chequerboard) -> None:
    grid, _ = chequerboard
    target_lat = grid.lat[0] + 0.005 + np.arange(6) * 0.01
    target_lon = grid.lon[0] + 0.005 + np.arange(4) * 0.01
    parts = [
        SiteCoefficients.from_roughness(
            grid, lat=target_lat[start:stop], lon=target_lon, fetch_km=0.3
        )
        for start, stop in ((0, 2), (4, 6))
    ]
    mosaic = SiteCoefficients.mosaic(parts)
    assert np.allclose(mosaic.sustained[:, 2:4, :], 1.0)
    assert np.allclose(mosaic.gust[:, 2:4, :], float(gust_coefficient(MARINE_ROUGHNESS_M)))


def test_mosaic_rejects_inconsistent_parts(chequerboard) -> None:
    grid, _ = chequerboard
    a = SiteCoefficients.uniform(0.1, lat=[10.0, 10.02], lon=[20.0, 20.02])
    b = SiteCoefficients.uniform(0.1, lat=[10.0, 10.03], lon=[20.0, 20.02])
    c = SiteCoefficients.uniform(0.1, lat=[10.005, 10.025], lon=[20.0, 20.02])
    with pytest.raises(ValueError, match="at least one part"):
        SiteCoefficients.mosaic([])
    with pytest.raises(ValueError, match="one cell size"):
        SiteCoefficients.mosaic([a, b])
    with pytest.raises(ValueError, match="common latitude grid"):
        SiteCoefficients.mosaic([a, c])
    with pytest.raises(ValueError, match="same number of sectors"):
        SiteCoefficients.mosaic([a, SiteCoefficients.uniform(0.1, n_sectors=4)])


# -- land surface: point coefficients -------------------------------------------------------
def test_point_coefficients_reproduce_the_physics() -> None:
    coords = np.array([[30.0, -85.0], [31.0, -84.0]])
    z0 = np.full((2, 8), OPEN_TERRAIN_ROUGHNESS_M)
    points = PointCoefficients.from_effective_roughness(coords, z0)
    assert points.n_sectors == 8
    assert np.allclose(points.at(coords), float(site_coefficient(OPEN_TERRAIN_ROUGHNESS_M)))
    assert np.allclose(
        points.at(coords, "gust_3s"), float(gust_coefficient(OPEN_TERRAIN_ROUGHNESS_M))
    )


def test_point_coefficients_refuse_other_coords() -> None:
    coords = np.array([[30.0, -85.0]])
    points = PointCoefficients.from_effective_roughness(coords, np.full((1, 8), 0.1))
    with pytest.raises(ValueError, match="only knows the sites"):
        points.at([[31.0, -85.0]])
    with pytest.raises(ValueError, match="measure must be one of"):
        points.at(coords, "gust_1s")


def test_point_coefficients_validate_shapes() -> None:
    with pytest.raises(ValueError, match="rows"):
        PointCoefficients.from_effective_roughness([[30.0, -85.0]], np.full((2, 8), 0.1))
    with pytest.raises(ValueError, match=r"\(N, n_sectors\)"):
        PointCoefficients.from_effective_roughness([[30.0, -85.0]], np.full(8, 0.1))


def test_point_coefficients_drive_the_wind_field(michael_track) -> None:
    """The wind field consumes PointCoefficients through the documented protocol."""
    from natcat.hazards.wind_field import max_wind_footprint

    coords = np.array([[30.0, -85.5], [29.5, -84.5]])
    points = PointCoefficients.from_effective_roughness(
        coords, np.full((2, 8), OPEN_TERRAIN_ROUGHNESS_M)
    )
    marine = max_wind_footprint(michael_track, coords)
    land = max_wind_footprint(michael_track, coords, land_surface=points)
    assert np.allclose(land, marine * float(site_coefficient(OPEN_TERRAIN_ROUGHNESS_M)))


# -- the build script -----------------------------------------------------------------------
def test_exposure_axes_match_the_litpop_convention() -> None:
    lat, lon = build.exposure_axes((30.0, 30.2, -85.2, -85.0), 150.0 / 3600.0)
    assert np.allclose((lat + 90.0) * 24.0 % 1.0, 0.5)
    assert np.allclose((lon + 180.0) * 24.0 % 1.0, 0.5)
    half = 0.5 * 150.0 / 3600.0
    assert lat[0] - half <= 30.0 and lat[-1] + half >= 30.2


def test_halo_box_is_a_distance_not_a_number_of_degrees() -> None:
    """The east-west halo must cover the same kilometres as the north-south one."""
    halo = 3.0 / 111.0
    lat_min, lat_max = 48.0, 51.0
    box = build.halo_box(lat_min, lat_max, -75.0, -72.0, halo)
    assert box[0] == pytest.approx(lat_min - halo)
    assert box[1] == pytest.approx(lat_max + halo)

    # The longitude halo, converted to kilometres at the worst latitude of the
    # box, is the fetch it was asked for. The naive version -- the same number
    # of degrees on both axes -- would give 1.9 km of a 3 km fetch there.
    km_per_deg_lat = 111.0
    scale = float(np.cos(np.radians(lat_max)))
    assert (box[3] - (-72.0)) * km_per_deg_lat * scale == pytest.approx(3.0, rel=0.02)
    assert halo * km_per_deg_lat * scale == pytest.approx(1.89, rel=0.02)

    # Symmetric, and at the equator the two axes agree.
    assert box[3] - (-72.0) == pytest.approx(-75.0 - box[2])
    equator = build.halo_box(0.0, 0.0, 0.0, 1.0, halo)
    assert equator[3] - 1.0 == pytest.approx(halo, rel=1e-9)

    # The cosine is floored, so a polar box stays finite.
    polar = build.halo_box(88.0, 89.0, 0.0, 1.0, halo)
    assert polar[3] - 1.0 == pytest.approx(halo / 0.2)


def test_tile_boxes_cover_the_bounds() -> None:
    boxes = build.tile_boxes((24.5, 30.5, -86.5, -80.5), 3.0)
    assert (8, -29) in boxes
    assert min(i for i, _ in boxes) == 8
    assert max(i for i, _ in boxes) == 10
    assert min(j for _, j in boxes) == -29
    assert max(j for _, j in boxes) == -27


# -- the validation script ------------------------------------------------------------------
@pytest.fixture
def fake_track() -> pd.DataFrame:
    times = pd.date_range("2018-10-10 12:00", periods=5, freq="1h")
    return pd.DataFrame(
        {
            "time": times,
            "latitude": np.linspace(29.0, 31.0, 5),
            "longitude": np.full(5, -85.0),
            "max_wind_speed_kt": [80.0, 100.0, 120.0, 90.0, 60.0],
        }
    )


@pytest.fixture
def fake_peaks() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "station": ["GOOD", "OUT", "HIGH", "BAD"],
            "latitude": [30.0, 30.1, 30.2, 30.3],
            "longitude": [-85.1, -85.2, -85.3, -85.4],
            "elevation_m": [10.0, 12.0, 1900.0, 8.0],
            "distance_km": [10.0, 20.0, 30.0, 40.0],
            "closest_approach_time": pd.to_datetime(["2018-10-10 14:00"] * 4),
            "peak_sustained_kt": [60.0, 55.0, 70.0, 50.0],
            "peak_sustained_direction_deg": [90.0, 100.0, 110.0, 120.0],
            "peak_gust_kt": [80.0, 70.0, 90.0, 250.0],
            "peak_gust_time": pd.to_datetime(["2018-10-10 14:10"] * 4),
            "peak_gust_direction_deg": [95.0, 105.0, 115.0, 125.0],
            "peak_wind_remark_kt": [85.0, np.nan, np.nan, np.nan],
            "peak_wind_remark_time": pd.to_datetime(["2018-10-10 14:05", None, None, None]),
            "peak_wind_remark_direction_deg": [97.0, np.nan, np.nan, np.nan],
            "suspect_outage": [False, True, False, False],
        }
    )


def test_quality_control_drops_outage_altitude_and_nonsense(fake_peaks, fake_track) -> None:
    kept = validate.quality_control(
        fake_peaks, fake_track, max_elevation_m=500.0, sustained_ceiling=1.15, gust_ceiling=1.5
    )
    assert kept["station"].tolist() == ["GOOD"]
    assert kept["track_vmax_kt"].iloc[0] == 120.0


def test_quality_control_keeps_plausible_extremes(fake_peaks, fake_track) -> None:
    """A 150 kt gust under a 120 kt storm is inside the definitional ceiling."""
    peaks = fake_peaks.copy()
    peaks.loc[3, ["suspect_outage", "elevation_m"]] = [False, 5.0]
    peaks.loc[3, "peak_gust_kt"] = 150.0
    kept = validate.quality_control(
        peaks, fake_track, max_elevation_m=500.0, sustained_ceiling=1.15, gust_ceiling=1.5
    )
    assert set(kept["station"]) == {"GOOD", "BAD"}


def test_observed_columns_prefer_the_peak_wind_remark(fake_peaks) -> None:
    table = validate.observed_columns(fake_peaks)
    from natcat.calibration.station_winds import GUST_5S_TO_3S

    assert table["gust_from_remark"].tolist() == [True, False, False, False]
    assert table["observed_gust_kt"].iloc[0] == pytest.approx(85.0 * GUST_5S_TO_3S)
    assert table["observed_gust_kt"].iloc[1] == pytest.approx(70.0 * GUST_5S_TO_3S)
    assert table["observed_gust_direction_deg"].iloc[0] == 97.0
    assert table["observed_gust_direction_deg"].iloc[1] == 105.0
    assert table["observed_sustained_kt"].iloc[0] == 60.0  # 2-min mean, unconverted


def test_metrics_are_in_metres_per_second() -> None:
    modelled = np.array([100.0, 100.0, np.nan])
    observed = np.array([90.0, 110.0, 100.0])
    result = validate.metrics(modelled, observed)
    assert result["n"] == 2
    assert result["bias_ms"] == pytest.approx(0.0, abs=1e-9)
    assert result["mae_ms"] == pytest.approx(10.0 * validate.KT_TO_MS)
    assert result["rmse_ms"] == pytest.approx(10.0 * validate.KT_TO_MS)
    assert result["within_10ms"] == 1.0


def test_metrics_within_10ms_counts_the_threshold() -> None:
    observed = np.zeros(2)
    modelled = np.array([9.9, 10.1]) / validate.KT_TO_MS
    assert validate.metrics(modelled, observed)["within_10ms"] == 0.5
    assert validate.metrics(np.array([np.nan]), np.array([1.0])) == {"n": 0}


def test_circular_error_wraps() -> None:
    error = validate._circular_error(np.array([10.0, 350.0, 180.0]), np.array([350.0, 10.0, 0.0]))
    assert error.tolist() == [20.0, -20.0, -180.0]


def test_direction_check_uses_the_fix_nearest_the_peak(fake_track) -> None:
    """A site due east of a northern-hemisphere storm sees wind from 157 degrees."""
    coords = np.array([[30.0, -84.0]])
    when = np.array([np.datetime64("2018-10-10 14:02")])
    modelled = validate.direction_check(fake_track, coords, np.array([160.0]), when)
    assert modelled[0] == pytest.approx(157.4, abs=1.0)
    no_inflow = validate.direction_check(
        fake_track, coords, np.array([160.0]), when, inflow_angle_deg=0.0
    )
    assert no_inflow[0] == pytest.approx(180.0, abs=1.0)


def test_direction_check_skips_missing_observations(fake_track) -> None:
    coords = np.array([[30.0, -84.0], [30.0, -84.0]])
    when = np.array([np.datetime64("2018-10-10 14:02"), np.datetime64("NaT")])
    modelled = validate.direction_check(fake_track, coords, np.array([160.0, np.nan]), when)
    assert np.isfinite(modelled[0]) and np.isnan(modelled[1])


def test_default_variants_are_sensitivities_only_on_request() -> None:
    names = [v.name for v in validate.default_variants(sensitivities=False)]
    assert names == ["land", "land_davenport"]
    full = validate.default_variants(sensitivities=True)
    assert {v.name for v in full} >= {"open_terrain", "forest_050", "marine_0003", "fetch_10km"}
    assert all(v.z0_ref == MARINE_ROUGHNESS_M for v in full if v.name != "marine_0003")
