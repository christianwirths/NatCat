"""Tests for natcat.hazards.land_surface.

Three kinds of assertion live here. The first kind pins the physics to the
literature: Harper, Kepert & Ginger (2010, WMO/TD-1555) Tables 1.1, 2.1 and
4.1, the Hazus 5.1 Hurricane Model Technical Manual section 4.4.7 roughness
example, Vickery et al. (2009) Figure 12, and the Durst/ASCE 7 open-terrain
gust factor. Those numbers are not ours to change; if a refactor moves them,
the refactor is wrong. The second kind pins the *shape* of the answer -
monotonicity, the marine identity, the sector convention, the coastal
asymmetry - which is what survives if the constants are ever revised. The
third kind is plumbing: round trips, caching, validation.

Everything runs on synthetic rasters built in-process. Nothing touches the
network or the disk except the tmp_path round trip.
"""

from __future__ import annotations

import pickle
import warnings
from types import SimpleNamespace

import numpy as np
import pytest

from natcat.hazards.land_surface import (
    DEFAULT_FETCH_KM,
    FETCH_DECAY_KM,
    MARINE_ROUGHNESS_M,
    MAX_ROUGHNESS_M,
    OPEN_TERRAIN_ROUGHNESS_M,
    SiteCoefficients,
    effective_roughness,
    gust_coefficient,
    gust_factor,
    mean_wind_ratio,
    peak_factor,
    site_coefficient,
    turbulence_intensity,
    wind_sector,
)

#: Harper et al. (2010) Table 4.1: exposure class -> (z0 in m, turbulence
#: intensity Iu). Their Table 1.1 lists the gust factors of the same classes.
HARPER_CLASSES: dict[str, tuple[float, float]] = {
    "in-land": (0.18, 0.250),
    "off-land": (0.07, 0.200),
    "off-sea": (0.013, 0.150),
    "at-sea": (0.0005, 0.100),
}

#: Harper et al. (2010) Table 1.1, hourly reference period (To = 3600 s):
#: exposure class -> {gust duration in s: gust factor relative to the mean}.
HARPER_TABLE_1_1: dict[str, dict[float, float]] = {
    "in-land": {3.0: 1.75, 60.0: 1.28, 120.0: 1.19, 180.0: 1.15, 600.0: 1.08},
    "off-land": {3.0: 1.60, 60.0: 1.22, 120.0: 1.15, 180.0: 1.12, 600.0: 1.06},
    "off-sea": {3.0: 1.45, 60.0: 1.17, 120.0: 1.11, 180.0: 1.09, 600.0: 1.05},
    "at-sea": {3.0: 1.30, 60.0: 1.11, 120.0: 1.07, 180.0: 1.06, 600.0: 1.03},
}


# -- helpers ----------------------------------------------------------------
def roughness_grid(z0: np.ndarray, *, lat0: float = 26.8, lon0: float = -82.2, step: float = 0.002):
    """A duck-typed stand-in for natcat.hazards.roughness.RoughnessGrid.

    ``step`` of 0.002 degrees is about 222 m, the order of the land-cover
    rasters the real grid is built from. Only ``lat``, ``lon`` and ``z0`` are
    ever read, which is the whole contract between this module and issue 02.
    """
    ny, nx = z0.shape
    return SimpleNamespace(
        lat=lat0 + step * np.arange(ny),
        lon=lon0 + step * np.arange(nx),
        z0=np.asarray(z0, dtype=np.float64),
    )


def half_sea_half_land(land_z0: float = 0.4, ny: int = 201, nx: int = 201):
    """Raster with marine roughness south of the middle row and land north."""
    z0 = np.full((ny, nx), land_z0)
    z0[: ny // 2] = MARINE_ROUGHNESS_M
    return roughness_grid(z0)


# -- literature: turbulence intensity and peak factors ----------------------
def test_turbulence_intensity_reproduces_harper_table_4_1():
    """Harper Eq. 11, Iu = 1 / ln(z / z0), must land on their tabulated Iu."""
    for name, (z0, expected) in HARPER_CLASSES.items():
        assert turbulence_intensity(z0) == pytest.approx(expected, abs=0.002), name


def test_turbulence_intensity_increases_with_roughness():
    z0 = np.array([1e-4, 1e-3, 1e-2, 0.1, 1.0])
    assert np.all(np.diff(turbulence_intensity(z0)) > 0.0)


def test_gust_factor_reproduces_harper_table_1_1():
    """1 + g * Iu must give back the whole hourly block of Table 1.1.

    This is the single most important test in the file: it is what justifies
    reading the peak factors off the published table instead of re-deriving
    them spectrally.
    """
    errors = []
    for name, (z0, _) in HARPER_CLASSES.items():
        for duration, expected in HARPER_TABLE_1_1[name].items():
            got = float(gust_factor(z0, gust_s=duration, base_s=None))
            errors.append(got - expected)
            assert got == pytest.approx(expected, abs=0.01), (name, duration)
    assert np.abs(errors).max() < 0.01
    assert np.sqrt(np.mean(np.square(errors))) < 0.005


def test_peak_factor_is_duration_decreasing_and_interpolates():
    durations = np.array([3.0, 10.0, 60.0, 120.0, 180.0, 600.0])
    assert np.all(np.diff(peak_factor(durations)) < 0.0)
    # Held constant outside the tabulated range rather than extrapolated.
    assert peak_factor(1.0) == pytest.approx(peak_factor(3.0))
    assert peak_factor(3600.0) == pytest.approx(peak_factor(600.0))


def test_open_terrain_three_second_gust_matches_durst():
    """Durst (1960) / ASCE 7 put G(3 s | hourly) at open terrain at 1.52."""
    got = float(gust_factor(OPEN_TERRAIN_ROUGHNESS_M, base_s=None))
    assert got == pytest.approx(1.52, abs=0.01)


def test_gust_factor_relative_to_sustained_is_smaller_than_relative_to_mean():
    z0 = 0.1
    assert gust_factor(z0) < gust_factor(z0, base_s=None)
    assert gust_factor(z0, gust_s=60.0) == pytest.approx(1.0)


# -- literature: roughness change ------------------------------------------
def test_mean_wind_ratio_matches_vickery_figure_12():
    """Vickery et al. (2009) Fig. 12: land(0.03) / water(0.0013) is about 0.81."""
    assert float(mean_wind_ratio(0.03, 0.0013)) == pytest.approx(0.81, abs=0.02)


def test_hazus_open_to_suburban_reductions():
    """Hazus 5.1 section 4.4.7, z0 0.03 -> 0.35 m at 10 m above ground.

    Hazus quotes about 32 % for the hourly mean, 25 % for the 1-minute wind
    and 18 % for the 3-s gust. The first two are reproduced closely. The gust
    reduction comes out near 14 % because Harper's tropical-cyclone turbulence
    intensities are higher than the extra-tropical ESDU values Hazus uses, so
    the gust factor grows faster with roughness and offsets more of the
    mean-wind loss. The ordering - gust reduced least, mean most - is the part
    that must hold.
    """
    mean = float(mean_wind_ratio(0.35, 0.03))
    sustained = mean * float(
        gust_factor(0.35, gust_s=60.0, base_s=None) / gust_factor(0.03, gust_s=60.0, base_s=None)
    )
    gust = mean * float(gust_factor(0.35, base_s=None) / gust_factor(0.03, base_s=None))

    assert 1.0 - mean == pytest.approx(0.32, abs=0.02)
    assert 1.0 - sustained == pytest.approx(0.25, abs=0.03)
    assert 1.0 - gust == pytest.approx(0.18, abs=0.05)
    assert (1.0 - gust) < (1.0 - sustained) < (1.0 - mean)


def test_mean_wind_ratio_is_one_at_the_reference():
    assert float(mean_wind_ratio(MARINE_ROUGHNESS_M)) == pytest.approx(1.0)
    assert float(mean_wind_ratio(0.3, 0.3)) == pytest.approx(1.0)


# -- coefficients -----------------------------------------------------------
def test_marine_identity():
    """Marine roughness in means marine wind out: the coefficient is exactly 1."""
    assert float(site_coefficient(MARINE_ROUGHNESS_M)) == 1.0
    marine_gust = float(gust_coefficient(MARINE_ROUGHNESS_M))
    harper_at_sea = HARPER_TABLE_1_1["at-sea"][3.0] / HARPER_TABLE_1_1["at-sea"][60.0]
    assert marine_gust == pytest.approx(harper_at_sea, abs=0.01)


def test_open_terrain_sustained_reduction_is_fifteen_to_twenty_percent():
    """Hazus treats open terrain as losing roughly 15-20 % of the marine wind."""
    coefficient = float(site_coefficient(OPEN_TERRAIN_ROUGHNESS_M))
    assert 0.80 < coefficient < 0.85


def test_coefficients_decrease_monotonically_with_roughness():
    z0 = np.array([MARINE_ROUGHNESS_M, 0.003, 0.03, 0.1, 0.3, 0.5, 1.0])
    assert np.all(np.diff(site_coefficient(z0)) < 0.0)
    assert np.all(np.diff(gust_coefficient(z0)) < 0.0)
    # The gust always exceeds the sustained wind at the same site.
    assert np.all(gust_coefficient(z0) > site_coefficient(z0))


def test_reported_coefficient_table():
    """The table this issue reports: z0 -> sustained and gust coefficient."""
    z0 = np.array([0.0005, 0.003, 0.03, 0.1, 0.3, 0.5, 1.0])
    expected_sustained = [1.0000, 0.9503, 0.8389, 0.7545, 0.6587, 0.6074, 0.5302]
    expected_gust = [1.1713, 1.1447, 1.0676, 1.0035, 0.9278, 0.8863, 0.8232]
    assert site_coefficient(z0) == pytest.approx(expected_sustained, abs=1e-4)
    assert gust_coefficient(z0) == pytest.approx(expected_gust, abs=1e-4)


def test_roughness_is_clipped_not_extrapolated():
    """Beyond Harper Table 2.1's roughest class the log law stops meaning much."""
    assert site_coefficient(MAX_ROUGHNESS_M) == pytest.approx(
        site_coefficient(10.0 * MAX_ROUGHNESS_M)
    )


@pytest.mark.parametrize("bad", [0.0, -0.1, np.nan])
def test_invalid_roughness_raises(bad):
    with pytest.raises(ValueError):
        site_coefficient(bad)


# -- sectors ----------------------------------------------------------------
def test_wind_sector_convention():
    """Sector s is centred on 360 * s / S, the direction the wind blows from."""
    assert wind_sector([0.0, 22.4, 22.6, 90.0, 180.0, 350.0]).tolist() == [
        0,
        0,
        1,
        2,
        4,
        0,
    ]
    assert wind_sector(720.0 + 45.0).tolist() == 1
    assert wind_sector(-45.0).tolist() == 7


def test_wind_sector_other_resolutions():
    assert wind_sector([0.0, 91.0, 181.0, 271.0], n_sectors=4).tolist() == [0, 1, 2, 3]
    assert np.all(wind_sector(np.linspace(0.0, 359.0, 37), n_sectors=16) < 16)


def test_wind_sector_rejects_zero_sectors():
    with pytest.raises(ValueError):
        wind_sector(0.0, n_sectors=0)


# -- effective upwind roughness --------------------------------------------
def test_effective_roughness_of_uniform_terrain_is_that_terrain():
    grid = roughness_grid(np.full((81, 81), 0.1))
    got = effective_roughness(grid, [[26.88, -82.12]])
    assert got.shape == (1, 8)
    assert got == pytest.approx(0.1, rel=1e-5)


def test_effective_roughness_sees_only_the_upwind_wedge():
    """Rough land only to the north: only the northerly sectors are rough."""
    ny = nx = 201
    z0 = np.full((ny, nx), MARINE_ROUGHNESS_M)
    z0[ny // 2 + 1 :] = 0.5  # rough band north of the middle
    grid = roughness_grid(z0)
    site = [[float(grid.lat[ny // 2] - 0.0025), -82.0]]

    eff = effective_roughness(grid, site)[0]
    assert eff[0] == eff.max()  # wind from the north crosses the rough band
    assert eff[4] == pytest.approx(MARINE_ROUGHNESS_M, rel=1e-4)  # from the south
    assert eff[3] == pytest.approx(eff[5], rel=1e-4)  # symmetric about north-south
    assert eff[1] == pytest.approx(eff[7], rel=1e-4)
    assert site_coefficient(eff[0]) < 0.8 < site_coefficient(eff[4])


def test_coastal_onshore_offshore_asymmetry():
    """A site just inland is near-marine in onshore flow and rough offshore.

    Sea to the south, land to the north, site 0.5 km inland. Sector 4 is wind
    from the south, i.e. onshore, and its fetch is almost all water; sector 0
    is wind from the north and its fetch is all land. This asymmetry is the
    whole point of doing the calculation per sector.
    """
    grid = half_sea_half_land(land_z0=0.4)
    coast_lat = float(grid.lat[100])
    site = [[coast_lat + 0.005, -82.0]]

    eff = effective_roughness(grid, site)[0]
    onshore = float(site_coefficient(eff[4]))
    offshore = float(site_coefficient(eff[0]))
    assert onshore > 0.9
    assert offshore < 0.7
    assert onshore - offshore > 0.2


def test_effective_roughness_is_a_logarithmic_mean():
    """A wedge split evenly between two roughnesses averages ln z0, not z0.

    A one-cell checkerboard puts equal area of 0.01 m and 1 m terrain in every
    wedge, whatever the direction. The logarithmic mean of those is their
    geometric mean, 0.1 m, five times below their arithmetic mean.
    """
    ny = nx = 201
    rows, cols = np.indices((ny, nx))
    z0 = np.where((rows + cols) % 2 == 0, 0.01, 1.0)
    grid = roughness_grid(z0)
    site = [[float(grid.lat[100]), float(grid.lon[100])]]

    eff = effective_roughness(grid, site, fetch_km=2.0)[0]
    geometric = np.sqrt(0.01 * 1.0)
    arithmetic = 0.5 * (0.01 + 1.0)
    # The residual spread is the discreteness of the wedge: a small kernel does
    # not split exactly half and half, and a 100-fold roughness contrast turns a
    # few per cent of imbalance into a few tens of per cent in z0.
    assert eff == pytest.approx(geometric, rel=0.3)
    assert np.all(eff < 0.25 * arithmetic)


def test_near_terrain_counts_more_than_far_terrain():
    """The exponential distance weight must make the nearest fetch dominate.

    Two rasters, each all sea except a rough half-plane to the north: 0.4 km
    upwind in one, 3.1 km upwind in the other. Both sit inside the 5 km fetch,
    but the near one carries an order of magnitude more weight.
    """
    ny = nx = 401
    site_row = 40
    near = np.full((ny, nx), MARINE_ROUGHNESS_M)
    far = near.copy()
    near[site_row + 2 :] = 1.0  # rough from ~0.4 km upwind
    far[site_row + 14 :] = 1.0  # rough from ~3.1 km upwind

    site = [[float(roughness_grid(near).lat[site_row]), -82.0]]
    eff_near = effective_roughness(roughness_grid(near), site, fetch_km=5.0)[0, 0]
    eff_far = effective_roughness(roughness_grid(far), site, fetch_km=5.0)[0, 0]
    assert eff_near > 10.0 * eff_far


def test_effective_roughness_outside_the_grid_is_marine():
    grid = roughness_grid(np.full((41, 41), 0.5))
    eff = effective_roughness(grid, [[0.0, 0.0], [26.85, -82.15]])
    assert eff[0] == pytest.approx(MARINE_ROUGHNESS_M)
    assert eff[1, 0] > 0.1


def test_effective_roughness_respects_n_sectors():
    grid = roughness_grid(np.full((41, 41), 0.2))
    assert effective_roughness(grid, [[26.84, -82.16]], n_sectors=4).shape == (1, 4)
    assert effective_roughness(grid, [[26.84, -82.16]], n_sectors=12).shape == (1, 12)


def test_effective_roughness_validates_inputs():
    grid = roughness_grid(np.full((11, 11), 0.2))
    with pytest.raises(ValueError, match="coords"):
        effective_roughness(grid, [1.0, 2.0])
    with pytest.raises(ValueError, match="positive"):
        effective_roughness(grid, [[26.8, -82.2]], fetch_km=0.0)
    with pytest.raises(ValueError, match="n_sectors"):
        effective_roughness(grid, [[26.8, -82.2]], n_sectors=0)
    descending = SimpleNamespace(lat=grid.lat[::-1], lon=grid.lon, z0=grid.z0)
    with pytest.raises(ValueError, match="ascending"):
        effective_roughness(descending, [[26.8, -82.2]])
    mismatched = SimpleNamespace(lat=grid.lat, lon=grid.lon[:-1], z0=grid.z0)
    with pytest.raises(ValueError, match="shape"):
        effective_roughness(mismatched, [[26.8, -82.2]])


def test_fetch_kernel_size_is_bounded():
    """An absurdly long fetch on a fine raster must fail loudly, not swap."""
    grid = roughness_grid(np.full((11, 11), 0.2), step=0.0001)
    with pytest.raises(ValueError, match="coarsen the grid"):
        effective_roughness(grid, [[26.8, -82.2]], fetch_km=1000.0)


def test_defaults_are_the_published_ones():
    assert DEFAULT_FETCH_KM == 3.0  # Powell et al. (2005)
    # 60 % of the transition within the first kilometre (Vickery et al. 2009).
    assert 1.0 - np.exp(-1.0 / FETCH_DECAY_KM) == pytest.approx(0.60)


# -- SiteCoefficients -------------------------------------------------------
def test_uniform_is_a_flat_factor_everywhere():
    coefficients = SiteCoefficients.uniform(0.1)
    table = coefficients.at([[27.0, -82.0], [-33.0, 151.0]])
    assert table.shape == (2, 8)
    assert table == pytest.approx(float(site_coefficient(0.1)))
    gusts = coefficients.at([[27.0, -82.0]], measure="gust_3s")
    assert gusts == pytest.approx(float(gust_coefficient(0.1)))
    assert coefficients.n_sectors == 8
    assert "uniform" in repr(coefficients)


def test_uniform_marine_is_the_identity():
    coefficients = SiteCoefficients.uniform(MARINE_ROUGHNESS_M)
    assert coefficients.at([[27.0, -82.0]]) == pytest.approx(1.0)


def test_from_roughness_shapes_and_dtypes():
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid, source="unit test")
    assert coefficients.sustained.shape == (8, grid.lat.size, grid.lon.size)
    assert coefficients.gust.shape == coefficients.sustained.shape
    assert coefficients.sustained.dtype == np.float32
    assert coefficients.gust.dtype == np.float32
    assert coefficients.source == "unit test"


def test_from_roughness_onto_a_coarser_target_grid():
    grid = half_sea_half_land()
    target_lat = grid.lat[::10]
    target_lon = grid.lon[::10]
    coefficients = SiteCoefficients.from_roughness(grid, lat=target_lat, lon=target_lon)
    assert coefficients.sustained.shape == (8, target_lat.size, target_lon.size)
    np.testing.assert_allclose(coefficients.lat, target_lat)


def test_from_roughness_keeps_water_marine():
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid)
    water = [[float(grid.lat[10]), -82.0]]
    land = [[float(grid.lat[-10]), -82.0]]
    assert coefficients.at(water) == pytest.approx(1.0)
    assert coefficients.at(water, measure="gust_3s") == pytest.approx(
        coefficients.marine_gust_factor, rel=1e-5
    )
    assert np.all(coefficients.at(land) < 0.75)


def test_from_roughness_without_water_override_slows_the_sea():
    """Switching the override off lets land upwind slow an over-water site."""
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid, water_as_marine=False)
    just_offshore = [[float(grid.lat[99]), -82.0]]
    table = coefficients.at(just_offshore)[0]
    assert table[0] < 0.95  # wind from the north has crossed the land
    assert table[4] == pytest.approx(1.0, abs=1e-5)  # from the south, all sea


def test_from_roughness_matches_effective_roughness_pointwise():
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid, water_as_marine=False)
    site = np.array([[float(grid.lat[120]), float(grid.lon[100])]])
    direct = site_coefficient(effective_roughness(grid, site)[0])
    np.testing.assert_allclose(coefficients.at(site)[0], direct, rtol=1e-4)


def test_at_outside_the_grid_falls_back_to_marine():
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid)
    far = [[0.0, 0.0], [float(grid.lat[-1]), float(grid.lon[-1])]]
    with pytest.warns(UserWarning, match="outside the site-coefficient grid"):
        sustained = coefficients.at(far)
    gust = coefficients.at(far, measure="gust_3s")
    assert sustained[0] == pytest.approx(1.0)
    assert gust[0] == pytest.approx(coefficients.marine_gust_factor)
    assert np.all(sustained[1] < 1.0)


def test_at_is_cached_per_coords_and_still_correct():
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    coords = np.array([[26.85, -82.1], [27.15, -81.9]])
    first = coefficients.at(coords)
    second = coefficients.at(coords.copy())  # equal contents, different object
    np.testing.assert_array_equal(first, second)
    assert len(coefficients._index_cache) == 1


def test_at_is_quiet_about_a_few_points_off_the_grid():
    """A handful of off-grid points is normal; only a material share warns."""
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    inside = np.repeat(np.array([[27.0, -82.0]]), 99, axis=0)
    coords = np.vstack([inside, [[0.0, 0.0]]])  # 1 %
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        coefficients.at(coords)


def test_at_warns_once_per_coords_array_when_many_points_are_off_the_grid():
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    coords = np.repeat(np.array([[0.0, 0.0]]), 10, axis=0)
    with pytest.warns(UserWarning, match="10 of 10 locations") as caught:
        coefficients.at(coords)
        coefficients.at(coords)  # cache hit: no second warning
        coefficients.at(coords, measure="gust_3s")
    assert len(caught) == 1


def test_at_names_the_0_360_longitude_convention():
    """The commonest way to land off the grid is a 0-360 longitude array."""
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    coords = np.array([[27.0, 278.0], [27.1, 278.1]])  # -82 and -81.9, unwrapped
    with pytest.warns(UserWarning, match="0-360 convention"):
        table = coefficients.at(coords)
    np.testing.assert_allclose(table, 1.0)


def test_at_reuses_the_index_cache_for_the_same_array_object():
    """The identity fast path must not change what comes back."""
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    coords = np.array([[26.85, -82.1], [27.15, -81.9]])
    other = np.array([[27.15, -81.9], [26.85, -82.1]])
    first = coefficients.at(coords)
    assert coefficients._identity is not None
    assert coefficients._identity[0]() is coords
    swapped = coefficients.at(other)  # a different object with different contents
    np.testing.assert_array_equal(swapped, first[::-1])
    np.testing.assert_array_equal(coefficients.at(coords), first)
    assert len(coefficients._index_cache) == 2


def test_pickling_drops_the_lookup_caches():
    coefficients = SiteCoefficients.from_roughness(half_sea_half_land())
    coords = np.array([[26.85, -82.1], [27.15, -81.9]])
    expected = coefficients.at(coords)
    assert coefficients._index_cache

    restored = pickle.loads(pickle.dumps(coefficients))
    assert restored._index_cache == {}
    assert restored._identity is None
    np.testing.assert_array_equal(restored.at(coords), expected)


def test_marine_cells_are_not_pushed_above_one_by_float_error():
    """The wedge mean cannot leave the range of the raster it averages."""
    grid = half_sea_half_land()
    coefficients = SiteCoefficients.from_roughness(grid)
    assert coefficients.sustained.max() <= 1.0
    assert float(coefficients.sustained.max()) == pytest.approx(1.0)


def test_at_rejects_unknown_measures_and_bad_coords():
    coefficients = SiteCoefficients.uniform(0.1)
    with pytest.raises(ValueError, match="measure"):
        coefficients.at([[27.0, -82.0]], measure="peak_gust")
    with pytest.raises(ValueError, match="coords"):
        coefficients.at([27.0, -82.0])


def test_save_load_round_trip(tmp_path):
    original = SiteCoefficients.from_roughness(half_sea_half_land(), source="round trip")
    path = original.save(tmp_path / "coefficients")
    assert path.suffix == ".npz"
    restored = SiteCoefficients.load(path)

    np.testing.assert_allclose(restored.lat, original.lat)
    np.testing.assert_allclose(restored.lon, original.lon)
    np.testing.assert_array_equal(restored.sustained, original.sustained)
    np.testing.assert_array_equal(restored.gust, original.gust)
    assert restored.n_sectors == original.n_sectors
    assert restored.source == "round trip"

    coords = np.array([[26.85, -82.1], [27.15, -81.9]])
    np.testing.assert_array_equal(restored.at(coords), original.at(coords))


def test_construction_validates_shapes():
    lat = np.linspace(0.0, 1.0, 5)
    lon = np.linspace(0.0, 1.0, 4)
    table = np.ones((8, 5, 4), dtype=np.float32)
    SiteCoefficients(lat=lat, lon=lon, sustained=table, gust=table)
    with pytest.raises(ValueError, match="shape"):
        SiteCoefficients(lat=lat, lon=lon, sustained=table, gust=table[:, :-1])
    with pytest.raises(ValueError, match="ascending"):
        SiteCoefficients(lat=lat[::-1], lon=lon, sustained=table, gust=table)


def test_satisfies_the_wind_field_lookup_protocol():
    """natcat.hazards.wind_field consumes the land surface through this shape."""
    coefficients = SiteCoefficients.uniform(0.1, n_sectors=8)
    assert isinstance(coefficients.n_sectors, int)
    table = coefficients.at(np.array([[27.0, -82.0]]), "sustained_1min")
    assert table.dtype == np.float64
    assert table.shape == (1, coefficients.n_sectors)
