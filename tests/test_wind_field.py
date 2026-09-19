"""Tests for natcat.hazards.wind_field."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.hazards.wind_field import (
    DEFAULT_ASYMMETRY_FACTOR,
    DEFAULT_DECAY_EXPONENT,
    DEFAULT_INFLOW_ANGLE_DEG,
    _wind_sector_block,
    intensity_decay_exponent,
    max_wind_footprint,
    max_wind_history,
    motion_asymmetry,
    rankine_vortex,
    symmetric_vmax,
    wind_direction,
    wind_snapshots,
)
from natcat.utils.geo import bearing, haversine_distance


def brute_force_footprint(
    track, coords, *, asymmetry_factor=DEFAULT_ASYMMETRY_FACTOR, exponent=DEFAULT_DECAY_EXPONENT
):
    """Reference implementation: one Python loop over track points."""
    lat = np.asarray(coords)[:, 0]
    lon = np.asarray(coords)[:, 1]
    out = np.zeros(len(lat))
    for _, row in track.iterrows():
        distances = haversine_distance(row["latitude"], row["longitude"], lat, lon, unit="nm")
        peak = symmetric_vmax(
            row["max_wind_speed_kt"], row["translation_speed_kt"], asymmetry_factor
        )
        v_sym = rankine_vortex(distances, peak, row["radius_max_wind_nm"], exponent=exponent)
        angles = bearing(row["latitude"], row["longitude"], lat, lon)
        v_asym = motion_asymmetry(
            angles, row["heading_deg"], row["translation_speed_kt"], factor=asymmetry_factor
        )
        out = np.maximum(out, v_sym + v_asym)
    return out


# -- rankine_vortex ---------------------------------------------------------
def test_rankine_vortex_zero_at_centre():
    assert float(rankine_vortex(0.0, 100.0, 20.0)) == 0.0


def test_rankine_vortex_peaks_at_rmw():
    assert float(rankine_vortex(20.0, 100.0, 20.0)) == pytest.approx(100.0)


def test_rankine_vortex_linear_inside_eye():
    assert float(rankine_vortex(10.0, 100.0, 20.0)) == pytest.approx(50.0)


@pytest.mark.parametrize(
    ("exponent", "expected"),
    [(2.0, 25.0), (1.0, 50.0), (0.5, 100.0 / np.sqrt(2.0))],
)
def test_rankine_vortex_decay_exponent(exponent, expected):
    assert float(rankine_vortex(40.0, 100.0, 20.0, exponent=exponent)) == pytest.approx(expected)


def test_rankine_vortex_is_monotone_outside_eye():
    r = np.linspace(20.0, 400.0, 100)
    values = rankine_vortex(r, 120.0, 20.0)
    assert np.all(np.diff(values) < 0)


def test_rankine_vortex_broadcasts():
    r = np.array([[10.0, 40.0], [10.0, 40.0]])
    vmax = np.array([[100.0], [50.0]])
    out = rankine_vortex(r, vmax, 20.0)
    assert out.shape == (2, 2)
    assert out[1, 0] == pytest.approx(25.0)


# -- motion_asymmetry -------------------------------------------------------
def test_motion_asymmetry_right_of_track_is_positive():
    # Storm heading due north; a point due east lies to its right.
    assert float(motion_asymmetry(90.0, 0.0, 20.0)) == pytest.approx(10.0)


def test_motion_asymmetry_left_of_track_is_negative():
    assert float(motion_asymmetry(270.0, 0.0, 20.0)) == pytest.approx(-10.0)


def test_motion_asymmetry_zero_along_track():
    assert float(motion_asymmetry(0.0, 0.0, 20.0)) == pytest.approx(0.0, abs=1e-12)
    assert float(motion_asymmetry(180.0, 0.0, 20.0)) == pytest.approx(0.0, abs=1e-12)


def test_motion_asymmetry_wraps_around_north():
    # 350 deg relative to a heading of 10 deg is -20 deg, i.e. left of track.
    assert float(motion_asymmetry(350.0, 10.0, 10.0)) < 0


def test_motion_asymmetry_scales_with_factor():
    a = float(motion_asymmetry(90.0, 0.0, 20.0, factor=1.0))
    b = float(motion_asymmetry(90.0, 0.0, 20.0, factor=0.5))
    assert a == pytest.approx(2.0 * b)


# -- footprint --------------------------------------------------------------
def test_footprint_matches_brute_force(tiny_processed, random_coords):
    fast = max_wind_footprint(tiny_processed, random_coords)
    slow = brute_force_footprint(tiny_processed, random_coords)
    assert np.max(np.abs(fast - slow)) < 1e-9


def test_footprint_matches_brute_force_on_michael(michael_track, random_coords):
    fast = max_wind_footprint(michael_track, random_coords)
    slow = brute_force_footprint(michael_track, random_coords)
    assert np.max(np.abs(fast - slow)) < 1e-8


def test_footprint_is_chunk_size_invariant(tiny_processed, random_coords):
    a = max_wind_footprint(tiny_processed, random_coords, chunk_size=101)
    b = max_wind_footprint(tiny_processed, random_coords, chunk_size=10_000_000)
    assert np.allclose(a, b)


def test_footprint_is_non_negative(tiny_processed, random_coords):
    assert np.all(max_wind_footprint(tiny_processed, random_coords) >= 0.0)


def test_footprint_asymmetry_right_exceeds_left(tiny_processed):
    # The track runs due north along -80 deg; sample symmetric points either side.
    coords = np.array([[26.5, -78.5], [26.5, -81.5]])
    right, left = max_wind_footprint(tiny_processed, coords, asymmetry_factor=0.5)
    symmetric = max_wind_footprint(tiny_processed, coords, asymmetry_factor=0.0)
    assert right > left
    assert symmetric[0] == pytest.approx(symmetric[1], rel=1e-6)


def test_footprint_empty_inputs(tiny_processed):
    assert max_wind_footprint(tiny_processed, np.empty((0, 2))).shape == (0,)
    assert np.all(max_wind_footprint(tiny_processed.head(0), np.zeros((3, 2))) == 0.0)


def test_footprint_rejects_bad_coords(tiny_processed):
    with pytest.raises(ValueError, match=r"\(N, 2\)"):
        max_wind_footprint(tiny_processed, np.zeros((3, 3)))


def test_footprint_rejects_unknown_vortex(tiny_processed, random_coords):
    with pytest.raises(ValueError, match="Unknown vortex"):
        max_wind_footprint(tiny_processed, random_coords, vortex="mystery")


def test_footprint_rejects_unprepared_track(tiny_track, random_coords):
    with pytest.raises(KeyError, match="missing column"):
        max_wind_footprint(tiny_track, random_coords)


# -- history ----------------------------------------------------------------
def test_history_is_monotone_non_decreasing(tiny_processed, random_coords):
    times = tiny_processed["time"].to_numpy()[::3]
    history = max_wind_history(tiny_processed, random_coords, times)
    assert history.shape == (len(times), len(random_coords))
    assert np.all(np.diff(history, axis=0) >= -1e-12)


def test_history_last_row_equals_footprint(tiny_processed, random_coords):
    times = tiny_processed["time"].to_numpy()[::3]
    history = max_wind_history(tiny_processed, random_coords, times)
    footprint = max_wind_footprint(tiny_processed, random_coords)
    assert np.allclose(history[-1], footprint)


def test_history_on_michael_matches_footprint(michael_track, random_coords):
    times = pd.date_range(
        michael_track["time"].min(), michael_track["time"].max(), freq="6h"
    ).to_numpy()
    history = max_wind_history(michael_track, random_coords, times)
    assert np.all(np.diff(history, axis=0) >= -1e-12)
    assert np.allclose(history[-1], max_wind_footprint(michael_track, random_coords))


def test_history_before_track_start_is_zero(tiny_processed, random_coords):
    early = np.array([np.datetime64("2019-01-01T00:00:00")])
    assert np.all(max_wind_history(tiny_processed, random_coords, early) == 0.0)


def test_history_matches_brute_force_per_timestep(tiny_processed, random_coords):
    times = tiny_processed["time"].to_numpy()[::4]
    history = max_wind_history(tiny_processed, random_coords, times)
    for i, stamp in enumerate(times):
        subset = tiny_processed[tiny_processed["time"] <= stamp]
        expected = np.maximum(brute_force_footprint(subset, random_coords), 0.0)
        assert np.max(np.abs(history[i] - expected)) < 1e-9


def test_history_requires_time_column(tiny_processed, random_coords):
    with pytest.raises(KeyError, match="time"):
        max_wind_history(tiny_processed.drop(columns=["time"]), random_coords, [0])


# -- instantaneous snapshots --------------------------------------------------
def test_snapshots_match_single_fix_footprint(tiny_processed, random_coords):
    times = tiny_processed["time"].to_numpy()[::4]
    snapshots = wind_snapshots(tiny_processed, random_coords, times)
    assert snapshots.shape == (len(times), len(random_coords))
    for i, stamp in enumerate(times):
        fix = tiny_processed[tiny_processed["time"] == stamp]
        expected = np.maximum(brute_force_footprint(fix, random_coords), 0.0)
        assert np.max(np.abs(snapshots[i] - expected)) < 1e-9


def test_snapshots_hold_the_last_fix_between_track_times(tiny_processed, random_coords):
    stamps = pd.to_datetime(tiny_processed["time"]).to_numpy()
    between = stamps[2] + (stamps[3] - stamps[2]) / 2
    held = wind_snapshots(tiny_processed, random_coords, [between])
    assert np.array_equal(held, wind_snapshots(tiny_processed, random_coords, [stamps[2]]))


def test_snapshots_never_exceed_the_running_maximum(michael_track, random_coords):
    times = pd.date_range(
        michael_track["time"].min(), michael_track["time"].max(), freq="6h"
    ).to_numpy()
    snapshots = wind_snapshots(michael_track, random_coords, times)
    history = max_wind_history(michael_track, random_coords, times)
    assert np.all(snapshots <= history + 1e-9)
    assert np.all(snapshots >= 0.0)
    # Unlike the running maximum, the instantaneous field falls once the storm has passed.
    assert np.any(np.diff(snapshots, axis=0) < 0.0)


def test_snapshots_before_track_start_are_zero(tiny_processed, random_coords):
    early = np.array([np.datetime64("2019-01-01T00:00:00")])
    assert np.all(wind_snapshots(tiny_processed, random_coords, early) == 0.0)


def test_snapshots_chunking_does_not_change_the_result(tiny_processed, random_coords):
    times = tiny_processed["time"].to_numpy()[::2]
    whole = wind_snapshots(tiny_processed, random_coords, times)
    chunked = wind_snapshots(tiny_processed, random_coords, times, chunk_size=7)
    assert np.array_equal(whole, chunked)


def test_snapshots_require_time_column(tiny_processed, random_coords):
    with pytest.raises(KeyError, match="time"):
        wind_snapshots(tiny_processed.drop(columns=["time"]), random_coords, [0])


# -- intensity-dependent exponent and motion-consistent vmax ------------------------
def test_decay_exponent_grows_with_intensity_and_is_clipped():
    exponents = intensity_decay_exponent([20.0, 70.0, 100.0, 150.0, 400.0])
    assert np.all(np.diff(exponents) >= 0)
    assert exponents[2] == pytest.approx(0.55) and exponents[3] == pytest.approx(0.685)
    assert exponents[0] >= 0.3 and exponents[-1] == 1.0


def test_default_vortex_uses_the_intensity_dependent_exponent():
    explicit = rankine_vortex(60.0, 150.0, 20.0, exponent=intensity_decay_exponent(150.0))
    assert float(rankine_vortex(60.0, 150.0, 20.0)) == pytest.approx(float(explicit))
    assert DEFAULT_DECAY_EXPONENT is None


def test_symmetric_vmax_removes_the_motion_share_but_keeps_half():
    assert float(symmetric_vmax(100.0, 20.0, 0.35)) == pytest.approx(93.0)
    assert float(symmetric_vmax(40.0, 80.0, 0.35)) == pytest.approx(20.0)


def test_footprint_peak_equals_best_track_vmax(tiny_processed):
    track = tiny_processed.iloc[[len(tiny_processed) // 2]]
    row = track.iloc[0]
    grid = np.linspace(-1.5, 1.5, 121)
    coords = np.array([[row["latitude"] + dy, row["longitude"] + dx] for dy in grid for dx in grid])
    peak = max_wind_footprint(track, coords).max()
    assert peak == pytest.approx(row["max_wind_speed_kt"], rel=0.02)
    additive = max_wind_footprint(track, coords, vmax_includes_motion=False).max()
    assert additive > row["max_wind_speed_kt"]


# -- land surface: wind direction, sectors and site coefficients ---------------
class StubSurface:
    """Minimal stand-in for :class:`natcat.hazards.land_surface.SiteCoefficients`.

    Holds a fixed ``(N, S)`` coefficient table and records how it was asked for,
    so the tests do not depend on the real land-surface module landing first.
    """

    def __init__(self, table, n_sectors=None):
        self.table = np.asarray(table, dtype=float)
        self.n_sectors = self.table.shape[1] if n_sectors is None else n_sectors
        self.calls = []

    def at(self, coords, measure="sustained_1min"):
        self.calls.append(measure)
        assert np.asarray(coords).shape == (self.table.shape[0], 2)
        return self.table


def reference_sectors(track, times, coords, n_sectors=8):
    """Sector index per (sampled fix, location), straight from ``wind_direction``."""
    stamps = pd.to_datetime(pd.Series(np.asarray(times).ravel())).to_numpy(dtype="datetime64[ns]")
    track_times = pd.to_datetime(track["time"]).to_numpy(dtype="datetime64[ns]")
    rows = np.searchsorted(track_times, stamps, side="right") - 1
    direction = wind_direction(
        track["latitude"].to_numpy()[rows], track["longitude"].to_numpy()[rows], coords
    )
    width = 360.0 / n_sectors
    return (((direction + 0.5 * width) % 360.0) // width).astype(int)


def test_wind_direction_east_of_a_northern_hemisphere_storm():
    # Flow heads towards beta - 90 - alpha = -22.6 deg, so it blows FROM 157.4 deg.
    got = float(wind_direction(25.0, -80.0, [[25.0, -79.0]])[0])
    assert got == pytest.approx(157.4, abs=0.3)


def test_wind_direction_mirrors_in_the_southern_hemisphere():
    north = float(wind_direction(25.0, -80.0, [[25.0, -79.0]])[0])
    south = float(wind_direction(-25.0, -80.0, [[-25.0, -79.0]])[0])
    assert south == pytest.approx(180.0 - north, abs=0.1)
    assert south == pytest.approx(22.6, abs=0.3)


def test_wind_direction_turns_with_the_bearing_and_the_inflow_angle():
    coords = np.array([[26.0, -80.0], [25.0, -79.0], [24.0, -80.0], [25.0, -81.0]])
    got = wind_direction(25.0, -80.0, coords, inflow_angle_deg=0.0)
    # Without inflow the wind is purely tangential: 90 deg clockwise of the bearing.
    assert np.allclose(got, [90.0, 180.0, 270.0, 0.0], atol=0.3)
    turned = wind_direction(25.0, -80.0, coords, inflow_angle_deg=30.0)
    assert np.allclose((got - turned) % 360.0, 30.0, atol=1e-9)


def test_wind_direction_broadcasts_track_fixes(tiny_processed, random_coords):
    lat = tiny_processed["latitude"].to_numpy()
    lon = tiny_processed["longitude"].to_numpy()
    grid = wind_direction(lat, lon, random_coords)
    assert grid.shape == (len(tiny_processed), len(random_coords))
    assert np.array_equal(grid[3], wind_direction(lat[3], lon[3], random_coords))
    assert np.all((grid >= 0.0) & (grid < 360.0))


def test_wind_direction_rejects_bad_coords():
    with pytest.raises(ValueError, match=r"\(N, 2\)"):
        wind_direction(25.0, -80.0, np.zeros((3, 3)))


@pytest.mark.parametrize("n_sectors", [4, 8, 12])
def test_sector_lookup_equals_the_arctan2_reference(n_sectors):
    rng = np.random.default_rng(5)
    beta = rng.uniform(0.0, 360.0, size=(200, 60))
    lat_t = rng.uniform(-40.0, 40.0, size=(200, 1))
    # The sector depends only on the direction of (x, y), not on its length.
    scale = rng.uniform(0.1, 10.0, size=beta.shape)
    x = scale * np.sin(np.radians(beta))
    y = scale * np.cos(np.radians(beta))

    got = _wind_sector_block(x, y, lat_t, DEFAULT_INFLOW_ANGLE_DEG, n_sectors)

    turn = np.where(lat_t >= 0.0, 90.0 - DEFAULT_INFLOW_ANGLE_DEG, DEFAULT_INFLOW_ANGLE_DEG - 90.0)
    direction = (beta + turn) % 360.0
    width = 360.0 / n_sectors
    want = (((direction + 0.5 * width) % 360.0) // width).astype(int)
    assert np.array_equal(got, want)
    assert got.min() >= 0 and got.max() < n_sectors


def test_sector_fast_path_boundary_behaviour_is_the_documented_one():
    """The S = 8 octant branch differs from the arctan2 reference only on exact rays.

    Pins the deviation documented in ``_wind_sector_block``: five of the eight
    boundary rays agree, three (plus the degenerate origin) go to the
    neighbouring sector. Nothing off the rays is affected, which the random
    test above covers; this one exists so that the exception is a recorded
    fact rather than a surprise.
    """
    rays = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [1.0, -1.0], [0.0, -1.0],
                     [-1.0, -1.0], [-1.0, 0.0], [-1.0, 1.0], [0.0, 0.0]])  # fmt: skip
    # phi = turn + 180/S with turn = 90 - alpha, so alpha = 112.5 deg gives
    # phi = 0: the frame is not rotated at all and these really are the rays.
    lat_t = np.zeros((rays.shape[0], 1))
    got = _wind_sector_block(rays[:, :1], rays[:, 1:], lat_t, 112.5, 8)
    reference = ((np.degrees(np.arctan2(rays[:, :1], rays[:, 1:])) % 360.0) // 45.0).astype(int)
    assert got.ravel().tolist() == [0, 1, 1, 2, 3, 5, 6, 6, 1]
    assert reference.ravel().tolist() == [0, 1, 2, 3, 4, 5, 6, 7, 0]
    # A thousandth of a degree off any ray, both branches agree again.
    for nudge_deg in (-1e-3, 1e-3):
        angle = np.radians(nudge_deg)
        rotated = np.column_stack([
            rays[:-1, 0] * np.cos(angle) + rays[:-1, 1] * np.sin(angle),
            rays[:-1, 1] * np.cos(angle) - rays[:-1, 0] * np.sin(angle),
        ])  # fmt: skip
        got = _wind_sector_block(rotated[:, :1], rotated[:, 1:], lat_t[:-1], 112.5, 8)
        want = ((np.degrees(np.arctan2(rotated[:, :1], rotated[:, 1:])) % 360.0) // 45.0).astype(
            int
        )
        assert np.array_equal(got, want), nudge_deg


def test_land_surface_of_ones_reproduces_the_over_water_footprint(michael_track, random_coords):
    surface = StubSurface(np.ones((len(random_coords), 8)))
    assert np.array_equal(
        max_wind_footprint(michael_track, random_coords, land_surface=surface),
        max_wind_footprint(michael_track, random_coords),
    )


def test_land_surface_is_looked_up_once_per_call(michael_track, random_coords):
    surface = StubSurface(np.ones((len(random_coords), 8)))
    max_wind_footprint(michael_track, random_coords, land_surface=surface, chunk_size=101)
    assert surface.calls == ["sustained_1min"]


def test_intensity_measure_is_forwarded_to_the_land_surface(tiny_processed, random_coords):
    surface = StubSurface(np.full((len(random_coords), 8), 1.2))
    gusts = max_wind_footprint(
        tiny_processed, random_coords, land_surface=surface, intensity_measure="gust_3s"
    )
    assert surface.calls == ["gust_3s"]
    assert np.allclose(gusts, 1.2 * max_wind_footprint(tiny_processed, random_coords))


def test_gust_measure_without_a_land_surface_is_refused(tiny_processed, random_coords):
    with pytest.raises(ValueError, match="needs a land_surface"):
        max_wind_footprint(tiny_processed, random_coords, intensity_measure="gust_3s")


def test_unknown_intensity_measure_is_refused(tiny_processed, random_coords):
    with pytest.raises(ValueError, match="Unknown intensity_measure"):
        max_wind_footprint(tiny_processed, random_coords, intensity_measure="peak_gust")


def test_land_surface_with_a_wrong_shape_is_refused(tiny_processed, random_coords):
    surface = StubSurface(np.ones((len(random_coords), 8)), n_sectors=6)
    with pytest.raises(ValueError, match="expected"):
        max_wind_footprint(tiny_processed, random_coords, land_surface=surface)


def test_land_surface_footprint_is_the_max_over_time_of_the_product(tiny_processed, random_coords):
    rng = np.random.default_rng(19)
    table = rng.uniform(0.4, 1.0, size=(len(random_coords), 8))
    surface = StubSurface(table)
    times = tiny_processed["time"].to_numpy()

    footprint = max_wind_footprint(tiny_processed, random_coords, land_surface=surface)

    # Independent reference: wind of each fix times the coefficient of that fix's
    # sector, maximised over time afterwards.
    water = wind_snapshots(tiny_processed, random_coords, times)
    sectors = reference_sectors(tiny_processed, times, random_coords)
    coefficients = np.take_along_axis(table[None, :, :], sectors[:, :, None], axis=2)[:, :, 0]
    assert np.allclose(footprint, np.max(water * coefficients, axis=0))

    # A product of maxima is not the same thing, and is biased high.
    product_of_maxima = max_wind_footprint(tiny_processed, random_coords) * table.max(axis=1)
    assert np.all(footprint <= product_of_maxima + 1e-9)
    assert np.any(footprint < product_of_maxima - 1e-6)


def test_a_dead_sector_removes_only_the_winds_that_blow_from_it(michael_track, random_coords):
    """Coefficient 0 in one sector: the max must come from the other fixes, not zero."""
    table = np.ones((len(random_coords), 8))
    table[:, 2] = 0.0
    surface = StubSurface(table)

    footprint = max_wind_footprint(michael_track, random_coords, land_surface=surface)
    water = max_wind_footprint(michael_track, random_coords)

    times = michael_track["time"].to_numpy()
    snapshots = wind_snapshots(michael_track, random_coords, times)
    sectors = reference_sectors(michael_track, times, random_coords)
    expected = np.max(np.where(sectors == 2, 0.0, snapshots), axis=0)

    assert np.allclose(footprint, expected)
    assert np.all(footprint <= water + 1e-9)
    # Somewhere the peak wind did blow from sector 2 and has been knocked out.
    assert np.any(footprint < water - 1.0)
    # But nowhere is the whole footprint zeroed: other fixes still count.
    assert np.all(footprint > 0.0)


def test_land_surface_footprint_is_chunk_size_invariant(michael_track, random_coords):
    rng = np.random.default_rng(23)
    surface = StubSurface(rng.uniform(0.4, 1.0, size=(len(random_coords), 8)))
    a = max_wind_footprint(michael_track, random_coords, land_surface=surface, chunk_size=97)
    b = max_wind_footprint(
        michael_track, random_coords, land_surface=surface, chunk_size=10_000_000
    )
    assert np.array_equal(a, b)


def test_land_surface_history_ends_at_the_footprint_and_bounds_the_snapshots(
    michael_track, random_coords
):
    rng = np.random.default_rng(29)
    surface = StubSurface(rng.uniform(0.4, 1.0, size=(len(random_coords), 8)))
    times = pd.date_range(
        michael_track["time"].min(), michael_track["time"].max(), freq="6h"
    ).to_numpy()

    history = max_wind_history(michael_track, random_coords, times, land_surface=surface)
    snapshots = wind_snapshots(michael_track, random_coords, times, land_surface=surface)
    footprint = max_wind_footprint(michael_track, random_coords, land_surface=surface)

    assert np.all(np.diff(history, axis=0) >= -1e-12)
    assert np.allclose(history[-1], footprint)
    assert np.all(snapshots <= history + 1e-9)
    assert np.all(snapshots >= 0.0)


def test_land_surface_never_leaves_a_negative_wind(tiny_processed):
    """Far from the storm the raw field is negative; the product must still floor at zero."""
    coords = np.array([[45.0, -60.0], [10.0, -95.0]])
    surface = StubSurface(np.full((2, 8), 0.8))
    times = tiny_processed["time"].to_numpy()[::3]
    assert np.all(max_wind_footprint(tiny_processed, coords, land_surface=surface) >= 0.0)
    assert np.all(max_wind_history(tiny_processed, coords, times, land_surface=surface) >= 0.0)
    assert np.all(wind_snapshots(tiny_processed, coords, times, land_surface=surface) >= 0.0)


@pytest.mark.parametrize("hemisphere", [1.0, -1.0])
def test_the_sectors_the_field_uses_are_the_ones_wind_direction_predicts(
    tiny_processed, random_coords, hemisphere
):
    """End-to-end check of the fast in-block sector lookup, in both hemispheres."""
    track = tiny_processed.copy()
    coords = np.asarray(random_coords, dtype=float).copy()
    if hemisphere < 0:
        track["latitude"] = -track["latitude"]
        track["heading_deg"] = (180.0 - track["heading_deg"]) % 360.0
        coords[:, 0] = -coords[:, 0]

    # Coefficient of sector s is s + 1, so the product reveals the sector used.
    table = np.tile(np.arange(1.0, 9.0), (len(coords), 1))
    surface = StubSurface(table)
    times = track["time"].to_numpy()

    water = wind_snapshots(track, coords, times)
    with_land = wind_snapshots(track, coords, times, land_surface=surface)
    sectors = reference_sectors(track, times, coords)

    assert np.allclose(with_land, water * (sectors + 1.0))


def test_the_southern_hemisphere_mirrors_the_northern(tiny_processed, random_coords):
    lat = tiny_processed["latitude"].to_numpy()
    lon = tiny_processed["longitude"].to_numpy()
    coords = np.asarray(random_coords, dtype=float)
    north = wind_direction(lat, lon, coords)
    south = wind_direction(-lat, lon, np.column_stack([-coords[:, 0], coords[:, 1]]))
    assert np.allclose(south, (180.0 - north) % 360.0, atol=1e-9)


def test_the_real_site_coefficients_object_satisfies_the_contract(michael_track, random_coords):
    """Cross-check against :mod:`natcat.hazards.land_surface`, if it is available."""
    land_surface = pytest.importorskip("natcat.hazards.land_surface")
    site = land_surface.SiteCoefficients.uniform(0.4)  # one rough land cover everywhere
    assert site.n_sectors == 8

    marine = max_wind_footprint(michael_track, random_coords)
    sustained = max_wind_footprint(michael_track, random_coords, land_surface=site)
    gust = max_wind_footprint(
        michael_track, random_coords, land_surface=site, intensity_measure="gust_3s"
    )

    ratio = float(site.at(random_coords, "sustained_1min")[0, 0])
    assert 0.0 < ratio < 1.0
    assert np.allclose(sustained, ratio * marine)
    assert np.all(sustained <= marine + 1e-12) and np.any(sustained < marine)
    assert np.all(gust >= sustained - 1e-12) and np.any(gust > sustained)
