"""Tests for :mod:`natcat.hazards.roughness`.

Everything here runs offline: the roughness tables, the class-fraction and
logarithmic-mean aggregation, the grid container and its cache round trip are
pure python/numpy. The only network path, :func:`load_roughness`, is exercised
through a monkeypatched fake raster reader and through its disk cache.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from natcat.hazards import roughness as rg
from natcat.hazards.land_surface import MARINE_ROUGHNESS_M

# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def test_heavy_dependencies_are_imported_lazily():
    """``import natcat.hazards.roughness`` must not need rasterio or requests."""
    import ast

    tree = ast.parse(Path(rg.__file__).read_text(encoding="utf-8"))
    top_level = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level += [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level.append(node.module.split(".")[0])
    assert "rasterio" not in top_level
    assert "requests" not in top_level


def test_available_datasets_match_tables():
    assert rg.available_datasets() == tuple(sorted(rg.LAND_COVER_ROUGHNESS))
    assert "esa_worldcover" in rg.available_datasets()
    assert "esa_worldcover_davenport" in rg.available_datasets()


def test_every_table_has_names_and_marine_classes():
    for dataset, table in rg.LAND_COVER_ROUGHNESS.items():
        names = rg.LAND_COVER_CLASS_NAMES[dataset]
        assert set(table) == set(names), dataset
        assert all(value > 0.0 for value in table.values()), dataset
        # every marine class is in the table and starts at the marine default
        for code in rg.MARINE_CLASSES[dataset]:
            assert table[code] == pytest.approx(rg.DEFAULT_MARINE_ROUGHNESS_M)


def test_worldcover_tables_cover_the_published_legend():
    legend = {0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100}
    assert set(rg.LAND_COVER_ROUGHNESS["esa_worldcover"]) == legend
    assert set(rg.LAND_COVER_ROUGHNESS["esa_worldcover_davenport"]) == legend


def test_hazus_table_values_are_verbatim():
    """Spot-check against Hazus 5.1 Table 4-13, Florida Panhandle column."""
    table = rg.LAND_COVER_ROUGHNESS["nlcd_hazus"]
    assert table[11] == pytest.approx(0.003)  # Open Water
    assert table[22] == pytest.approx(0.330)  # Developed, Low Intensity
    assert table[23] == pytest.approx(0.530)  # Developed, Medium Intensity
    assert table[24] == pytest.approx(0.350)  # Developed, High Intensity
    assert table[41] == pytest.approx(0.900)  # Deciduous Forest
    assert table[71] == pytest.approx(0.040)  # Grassland/Herbaceous
    assert table[90] == pytest.approx(0.900)  # Woody Wetlands


def test_worldcover_built_up_is_the_log_mean_of_the_hazus_developed_classes():
    expected = math.exp(np.mean(np.log([0.330, 0.530, 0.350])))
    assert rg.LAND_COVER_ROUGHNESS["esa_worldcover"][50] == pytest.approx(expected, abs=5e-4)


def test_davenport_values_are_class_values_of_harper_table_2_1():
    davenport = set(rg.LAND_COVER_ROUGHNESS["esa_worldcover_davenport"].values())
    allowed = {0.0002, 0.005, 0.03, 0.10, 0.25, 0.50, 1.0, 2.0, rg.DEFAULT_MARINE_ROUGHNESS_M}
    assert davenport <= allowed


def test_the_two_worldcover_tables_disagree_on_forest():
    """The documented sensitivity: forest 0.9 m (Hazus) vs 0.5 m (Davenport)."""
    assert rg.LAND_COVER_ROUGHNESS["esa_worldcover"][10] == pytest.approx(0.90)
    assert rg.LAND_COVER_ROUGHNESS["esa_worldcover_davenport"][10] == pytest.approx(0.50)


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------


def test_roughness_from_land_cover_keeps_shape_and_values():
    classes = np.array([[10, 30], [50, 80]])
    z0 = rg.roughness_from_land_cover(classes)
    assert z0.shape == classes.shape
    assert z0[0, 0] == pytest.approx(0.90)
    assert z0[0, 1] == pytest.approx(0.04)
    assert z0[1, 1] == pytest.approx(rg.DEFAULT_MARINE_ROUGHNESS_M)


def test_roughness_from_land_cover_marine_override():
    z0 = rg.roughness_from_land_cover([0, 80, 10], marine_z0=0.0015)
    assert z0[0] == pytest.approx(0.0015)
    assert z0[1] == pytest.approx(0.0015)
    assert z0[2] == pytest.approx(0.90)


def test_roughness_from_land_cover_alternative_table():
    assert rg.roughness_from_land_cover([10], "esa_worldcover_davenport")[0] == pytest.approx(0.5)
    assert rg.roughness_from_land_cover([90], "esa_worldcover_davenport")[0] == pytest.approx(0.03)


def test_roughness_from_land_cover_nlcd_table():
    z0 = rg.roughness_from_land_cover([11, 42, 23], "nlcd_hazus")
    np.testing.assert_allclose(z0, [0.003, 0.900, 0.530])


def test_roughness_from_land_cover_rejects_unknown_code():
    with pytest.raises(ValueError, match="not in the"):
        rg.roughness_from_land_cover([10, 11])


def test_roughness_from_land_cover_rejects_unknown_dataset():
    with pytest.raises(ValueError, match="Unknown land-cover dataset"):
        rg.roughness_from_land_cover([10], "no_such_dataset")


def test_roughness_from_land_cover_rejects_non_positive_marine_z0():
    with pytest.raises(ValueError, match="marine_z0 must be positive"):
        rg.roughness_from_land_cover([10], marine_z0=0.0)


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def test_class_fractions_counts_codes():
    arr = np.array([[10, 10], [10, 80]])
    codes, fractions = rg.class_fractions(arr, 2)
    np.testing.assert_array_equal(codes, [10, 80])
    np.testing.assert_allclose(fractions[:, 0, 0], [0.75, 0.25])
    np.testing.assert_allclose(fractions.sum(axis=0), 1.0)


def test_class_fractions_on_several_cells():
    arr = np.array(
        [
            [10, 10, 30, 30],
            [10, 10, 30, 80],
        ]
    )
    codes, fractions = rg.class_fractions(arr, 2)
    assert fractions.shape == (codes.size, 1, 2)
    np.testing.assert_allclose(fractions[:, 0, 0], [1.0, 0.0, 0.0])  # all tree cover
    np.testing.assert_allclose(fractions[:, 0, 1], [0.0, 0.75, 0.25])


def test_class_fractions_rejects_bad_shape():
    with pytest.raises(ValueError, match="not a multiple of block"):
        rg.class_fractions(np.zeros((3, 4), dtype=int), 2)
    with pytest.raises(ValueError, match="must be 2-D"):
        rg.class_fractions(np.zeros(4, dtype=int), 2)


def test_aggregate_roughness_is_the_log_mean_not_the_arithmetic_mean():
    """Half forest, half water: geometric mean, well below the arithmetic one."""
    arr = np.array([[10, 10], [80, 80]])
    z0 = rg.aggregate_roughness(arr, 2)
    expected = math.exp(0.5 * math.log(0.90) + 0.5 * math.log(rg.DEFAULT_MARINE_ROUGHNESS_M))
    assert z0.shape == (1, 1)
    assert z0[0, 0] == pytest.approx(expected)
    assert z0[0, 0] < 0.5 * (0.90 + rg.DEFAULT_MARINE_ROUGHNESS_M)
    assert z0[0, 0] == pytest.approx(math.sqrt(0.90 * rg.DEFAULT_MARINE_ROUGHNESS_M))


def test_aggregate_roughness_uniform_cell_returns_the_table_value():
    arr = np.full((6, 6), 40, dtype=np.uint8)
    np.testing.assert_allclose(rg.aggregate_roughness(arr, 3), 0.050)


def test_aggregate_roughness_never_averages_class_codes():
    """Codes 10 and 30 must not average to code 20 (shrub, 0.12 m)."""
    arr = np.array([[10, 30], [10, 30]], dtype=np.uint8)
    per_pixel = rg.aggregate_roughness(arr, 1)
    assert per_pixel[0, 0] == pytest.approx(0.90)
    assert per_pixel[0, 1] == pytest.approx(0.04)
    mixed = float(rg.aggregate_roughness(arr, 2)[0, 0])
    assert mixed == pytest.approx(math.sqrt(0.90 * 0.04))
    assert mixed != pytest.approx(0.12)  # the z0 of class code 20, the code mean


def test_block_log_mean_matches_the_class_fraction_path():
    """The memory-lean raster path and the documented rule must agree exactly."""
    rng = np.random.default_rng(7)
    codes = rng.choice(
        np.array([0, 10, 20, 30, 40, 50, 60, 80, 90, 95], dtype=np.uint8),
        size=(48, 36),
    )
    lookup = rg._log_z0_lookup("esa_worldcover", 0.0015)
    fast = rg._block_log_mean(codes, 6, lookup)
    slow = rg.aggregate_roughness(codes, 6, marine_z0=0.0015)
    np.testing.assert_allclose(fast, slow, rtol=1e-6)


def test_aggregate_roughness_alternative_table_is_smoother_over_forest():
    arr = np.full((4, 4), 10, dtype=np.uint8)
    primary = rg.aggregate_roughness(arr, 4)
    alternative = rg.aggregate_roughness(arr, 4, "esa_worldcover_davenport")
    assert alternative < primary


# ---------------------------------------------------------------------------
# RoughnessGrid
# ---------------------------------------------------------------------------


def _demo_grid() -> rg.RoughnessGrid:
    lat = np.array([29.0, 29.5, 30.0])
    lon = np.array([-86.0, -85.5])
    z0 = np.array([[0.003, 0.9], [0.04, 0.12], [0.394, 0.05]], dtype=np.float32)
    return rg.RoughnessGrid(lat=lat, lon=lon, z0=z0, source="test", metadata={"dataset": "x"})


def test_grid_properties():
    grid = _demo_grid()
    assert grid.shape == (3, 2)
    assert grid.resolution_deg == pytest.approx(0.5)
    assert grid.bounds == pytest.approx((29.0, 30.0, -86.0, -85.5))


def test_grid_rejects_inconsistent_shape():
    with pytest.raises(ValueError, match="expected"):
        rg.RoughnessGrid(
            lat=np.array([0.0, 1.0]),
            lon=np.array([0.0]),
            z0=np.ones((3, 3), dtype=np.float32),
            source="bad",
        )


def test_grid_rejects_descending_axes():
    with pytest.raises(ValueError, match="strictly ascending"):
        rg.RoughnessGrid(
            lat=np.array([1.0, 0.0]),
            lon=np.array([0.0, 1.0]),
            z0=np.ones((2, 2), dtype=np.float32),
            source="bad",
        )


def test_grid_rejects_non_positive_z0():
    with pytest.raises(ValueError, match="strictly positive"):
        rg.RoughnessGrid(
            lat=np.array([0.0, 1.0]),
            lon=np.array([0.0, 1.0]),
            z0=np.zeros((2, 2), dtype=np.float32),
            source="bad",
        )


def test_grid_at_picks_the_nearest_cell():
    grid = _demo_grid()
    values = grid.at([[29.0, -86.0], [30.0, -85.5], [29.6, -85.9], [29.9, -85.6]])
    np.testing.assert_allclose(values, [0.003, 0.05, 0.04, 0.05], rtol=1e-6)


def test_grid_at_clips_outside_points_and_honours_fill():
    grid = _demo_grid()
    np.testing.assert_allclose(grid.at([[40.0, 0.0]]), [0.05], rtol=1e-6)
    np.testing.assert_allclose(grid.at([[40.0, 0.0]], fill=0.0015), [0.0015])


def test_grid_at_rejects_wrong_shape():
    with pytest.raises(ValueError, match=r"\(N, 2\)"):
        _demo_grid().at(np.zeros((3, 3)))


def test_grid_save_load_round_trip(tmp_path: Path):
    grid = _demo_grid()
    path = grid.save(tmp_path / "nested" / "grid.npz")
    assert path.exists()
    restored = rg.RoughnessGrid.load(path)
    np.testing.assert_allclose(restored.lat, grid.lat)
    np.testing.assert_allclose(restored.lon, grid.lon)
    np.testing.assert_allclose(restored.z0, grid.z0)
    assert restored.source == grid.source
    assert restored.metadata == grid.metadata


# ---------------------------------------------------------------------------
# Tile naming and grid snapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lat", "lon", "expected"),
    [
        (30, -87, "N30W087"),
        (0, 0, "N00E000"),
        (-18, 174, "S18E174"),
        (33, -81, "N33W081"),
    ],
)
def test_worldcover_tile_name(lat, lon, expected):
    assert rg.worldcover_tile_name(lat, lon) == expected


def test_worldcover_tile_url():
    url = rg.worldcover_tile_url(30, -87)
    assert url.endswith("v200/2021/map/ESA_WorldCover_10m_2021_v200_N30W087_Map.tif")
    assert url.startswith("https://")
    assert "2020_v100_N30W087" in rg.worldcover_tile_url(30, -87, "v100")


def test_worldcover_tile_url_rejects_unknown_version():
    with pytest.raises(ValueError, match="Unknown WorldCover version"):
        rg.worldcover_tile_url(30, -87, "v999")


def test_snap_resolution_lands_on_a_divisor_of_the_tile():
    resolution, pixels = rg._snap_resolution(0.002)
    assert pixels == 24
    assert 36000 % pixels == 0
    assert resolution == pytest.approx(0.002)
    for requested in (0.0005, 0.001, 0.0025, 0.005, 0.01):
        _, k = rg._snap_resolution(requested)
        assert 36000 % k == 0


def test_snap_resolution_rejects_non_positive():
    with pytest.raises(ValueError, match="must be positive"):
        rg._snap_resolution(0.0)


def test_decimation_divides_the_cell_and_keeps_enough_samples():
    assert rg._decimation(24, 4) == 4  # 6 samples per cell edge
    assert rg._decimation(24, 8) == 2
    assert rg._decimation(2, 4) == 1
    for k in (6, 12, 24, 48, 120):
        d = rg._decimation(k, 4)
        assert d in rg.WORLDCOVER_OVERVIEWS
        assert k % d == 0
        assert d == 1 or k // d >= 4


# ---------------------------------------------------------------------------
# load_roughness through a fake raster
# ---------------------------------------------------------------------------


class _FakeDataset:
    """Stand-in for a WorldCover COG: one class per quadrant, no network."""

    def __init__(self, tile_lat: int, tile_lon: int) -> None:
        self.tile_lat = tile_lat
        self.tile_lon = tile_lon

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, band, window=None, out_shape=None):
        height, width = out_shape
        codes = np.full((height, width), 10, dtype=np.uint8)  # tree cover
        codes[: height // 2] = 80  # northern half is water
        codes[:, : width // 2] = np.where(
            codes[:, : width // 2] == 80, 80, 30
        )  # south-west is grass
        return codes


@pytest.fixture
def fake_worldcover(monkeypatch, tmp_path):
    """Patch the rasterio reader and the tile-existence probe."""
    import sys
    import types

    calls: list[str] = []

    def fake_open(path):
        calls.append(path)
        return _FakeDataset(0, 0)

    class _Env:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_rasterio = types.SimpleNamespace(open=fake_open, Env=_Env)
    fake_windows = types.SimpleNamespace(Window=lambda *args: tuple(args))
    monkeypatch.setitem(sys.modules, "rasterio", fake_rasterio)
    monkeypatch.setitem(sys.modules, "rasterio.windows", fake_windows)
    monkeypatch.setattr(rg, "_tile_exists", lambda url, timeout: "W087" in url)
    return calls


def test_load_roughness_builds_grid_without_network(fake_worldcover, tmp_path):
    bounds = (30.0, 30.1, -86.1, -86.0)
    grid = rg.load_roughness(bounds, resolution_deg=0.01, cache_dir=tmp_path)
    assert grid.shape == (10, 10)
    assert grid.resolution_deg == pytest.approx(0.01)
    # covers the requested box (cell edges, allowing for float round-off)
    assert grid.lat[0] - 0.005 <= 30.0 + 1e-9
    assert grid.lat[-1] + 0.005 >= 30.1 - 1e-9
    assert grid.lon[0] - 0.005 <= -86.1 + 1e-9
    assert grid.lon[-1] + 0.005 >= -86.0 - 1e-9
    assert set(np.unique(grid.z0.round(6))) <= {
        np.float32(x).round(6) for x in (0.9, 0.04, MARINE_ROUGHNESS_M)
    }
    assert "ESA WorldCover" in grid.source
    assert "CC-BY 4.0" in grid.source
    assert grid.metadata["tiles_read"] == 1
    assert len(fake_worldcover) == 1


def test_load_roughness_orientation_is_lat_ascending(fake_worldcover, tmp_path):
    """The fake tile is water in the north; the grid must be too."""
    grid = rg.load_roughness((30.0, 30.2, -86.2, -86.0), resolution_deg=0.01, cache_dir=tmp_path)
    assert grid.z0[-1, -1] == pytest.approx(MARINE_ROUGHNESS_M, rel=1e-5)
    assert grid.z0[0, -1] == pytest.approx(0.9, rel=1e-5)
    assert grid.z0[0, 0] == pytest.approx(0.04, rel=1e-5)


def test_load_roughness_missing_tile_is_open_water(fake_worldcover, tmp_path):
    """No published tile (open ocean) means marine roughness everywhere."""
    grid = rg.load_roughness((30.0, 30.1, -89.1, -89.0), resolution_deg=0.01, cache_dir=tmp_path)
    np.testing.assert_allclose(grid.z0, MARINE_ROUGHNESS_M, rtol=1e-5)
    assert grid.metadata["tiles_read"] == 0
    assert fake_worldcover == []


def test_load_roughness_marine_override(fake_worldcover, tmp_path):
    grid = rg.load_roughness(
        (30.0, 30.1, -89.1, -89.0), resolution_deg=0.01, cache_dir=tmp_path, marine_z0=0.0015
    )
    np.testing.assert_allclose(grid.z0, 0.0015, rtol=1e-5)


def test_load_roughness_uses_the_disk_cache(fake_worldcover, tmp_path):
    bounds = (30.0, 30.1, -86.1, -86.0)
    first = rg.load_roughness(bounds, resolution_deg=0.01, cache_dir=tmp_path)
    cached = list(tmp_path.glob("roughness_esa_worldcover_*.npz"))
    assert len(cached) == 1
    second = rg.load_roughness(bounds, resolution_deg=0.01, cache_dir=tmp_path)
    assert len(fake_worldcover) == 1  # the raster was read once
    np.testing.assert_allclose(second.z0, first.z0)
    assert second.metadata == first.metadata
    rg.load_roughness(bounds, resolution_deg=0.01, cache_dir=tmp_path, refresh=True)
    assert len(fake_worldcover) == 2


def test_load_roughness_cache_key_separates_tables(fake_worldcover, tmp_path):
    bounds = (30.0, 30.1, -86.1, -86.0)
    rg.load_roughness(bounds, resolution_deg=0.01, cache_dir=tmp_path)
    rg.load_roughness(
        bounds, resolution_deg=0.01, cache_dir=tmp_path, dataset="esa_worldcover_davenport"
    )
    names = sorted(path.name for path in tmp_path.glob("*.npz"))
    assert len(names) == 2
    assert sum(name.startswith("roughness_esa_worldcover_davenport_") for name in names) == 1


def test_load_roughness_metadata_carries_attribution(fake_worldcover, tmp_path):
    grid = rg.load_roughness((30.0, 30.1, -86.1, -86.0), resolution_deg=0.01, cache_dir=tmp_path)
    assert grid.metadata["attribution"] == rg.ESA_WORLDCOVER_ATTRIBUTION
    assert "zenodo" in grid.metadata["citation"]
    assert grid.metadata["aggregation"].startswith("class fractions")
    json.dumps(grid.metadata)  # must stay JSON-serialisable for the cache


def test_load_roughness_rejects_bad_bounds(fake_worldcover, tmp_path):
    with pytest.raises(ValueError, match="lat_min, lat_max, lon_min, lon_max"):
        rg.load_roughness((30.1, 30.0, -86.1, -86.0), cache_dir=tmp_path)


def test_load_roughness_rejects_dataset_without_a_reader(tmp_path):
    with pytest.raises(ValueError, match="no reader"):
        rg.load_roughness((30.0, 30.1, -86.1, -86.0), dataset="nlcd_hazus", cache_dir=tmp_path)


def test_cache_path_defaults_to_the_natcat_data_dir():
    from natcat.config import get_data_dir

    path = rg._cache_path({"dataset": "esa_worldcover"}, None)
    assert path.parent == get_data_dir() / "raw" / "worldcover"
    assert path.name.startswith("roughness_esa_worldcover_")
    assert path.suffix == ".npz"
