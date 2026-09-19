"""Tests for the station wind observations used to validate the over-land wind field.

Every test is offline: the IEM station table and the per-station report files are written
into ``tmp_path`` in exactly the cache layout the loader uses, and ``download=False`` makes
any attempt to reach the network an error instead of a silent download.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.calibration.station_winds import (
    ASOS_GUST_DURATION_S,
    ASOS_SUSTAINED_AVERAGING_S,
    GUST_5S_TO_3S,
    HARPER_GUST_FACTORS_600S,
    MAX_PLAUSIBLE_WIND_KT,
    MODEL_GUST_DURATION_S,
    PEAK_COLUMNS,
    SUSTAINED_2MIN_TO_1MIN,
    _asos_params,
    closest_approach,
    gust_duration_ratio,
    load_station_metadata,
    load_station_peaks,
    load_station_reports,
    quality_control_reports,
    station_peaks,
)

_STATION_HEADER = "stid,station_name,lat,lon,elev,begints,endts,iem_network"
_REPORT_HEADER = (
    "station,valid,lon,lat,elevation,sknt,drct,gust,peak_wind_gust,peak_wind_drct,peak_wind_time"
)

# Three fictitious stations near a due-north synthetic track at longitude -85.
_STATIONS = [
    "AAA,Alpha Field,30.0,-85.0,10,2000-01-01 00:00,,FL_ASOS",
    "BBB,Bravo Field,30.0,-86.0,20,2000-01-01 00:00,,FL_ASOS",
    "CCC,Charlie Field,30.0,-89.0,30,2000-01-01 00:00,,FL_ASOS",
    "DDD,Delta Field,30.0,-85.2,40,2019-01-01 00:00,,FL_ASOS",
    "TIR,Tirana,41.0,19.0,50,2000-01-01 00:00,,AL__ASOS",
]


def _track(hours=(0, 1, 2, 3, 4, 5, 6)):
    """Synthetic track running due north along longitude -85, closest to AAA at 18 UTC."""
    times = [pd.Timestamp("2018-10-10 15:00") + pd.Timedelta(hours=h) for h in hours]
    return pd.DataFrame(
        {
            "time": times,
            "latitude": np.linspace(27.0, 33.0, len(times)),
            "longitude": np.full(len(times), -85.0),
        }
    )


def _write_stations(root):
    path = root / "iem_stations.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([_STATION_HEADER, *_STATIONS]) + "\n")
    return path


def _report(station, time, sknt, drct=90.0, gust=None, peak=None, peak_time=None, peak_drct=None):
    def cell(value):
        return "M" if value is None else f"{value}"

    return (
        f"{station},{time},-85.0,30.0,10.00,{cell(sknt)},{cell(drct)},{cell(gust)},"
        f"{cell(peak)},{cell(peak_drct)},{cell(peak_time)}"
    )


def _write_reports(root, station, lines, start="20181009", end="20181012"):
    path = root / "reports" / f"{station}_{start}_{end}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([_REPORT_HEADER, *lines]) + "\n")
    return path


def _hourly(station, first_hour, last_hour, speeds, gusts):
    lines = []
    for offset, hour in enumerate(range(first_hour, last_hour + 1)):
        lines.append(
            _report(
                station,
                f"2018-10-10 {hour:02d}:53",
                speeds[offset],
                gust=gusts[offset],
                peak=gusts[offset],
                peak_time=f"2018-10-10 {hour:02d}:40",
                peak_drct=90.0,
            )
        )
    return lines


# -- documented conventions ------------------------------------------------------------------
def test_convention_constants_match_the_cited_sources():
    # FMH-1 5.4.3: sustained wind is a 2-minute average.
    assert ASOS_SUSTAINED_AVERAGING_S == 120.0
    # ASOS User's Guide 3.2.2.2a: the gust is the greatest 5-second average.
    assert ASOS_GUST_DURATION_S == 5.0
    assert MODEL_GUST_DURATION_S == 3.0
    # Harper et al. 2010 1.4: mean estimates do not depend on the averaging period.
    assert SUSTAINED_2MIN_TO_1MIN == 1.0


def test_harper_table_values_are_the_published_ones():
    assert HARPER_GUST_FACTORS_600S["in_land"][3.0] == 1.66
    assert HARPER_GUST_FACTORS_600S["in_land"][60.0] == 1.21
    assert HARPER_GUST_FACTORS_600S["at_sea"][3.0] == 1.23
    for table in HARPER_GUST_FACTORS_600S.values():
        assert table[600.0] == 1.0
        durations = sorted(table)
        factors = [table[d] for d in durations]
        assert factors == sorted(factors, reverse=True)


def test_gust_duration_ratio_interpolates_between_tabulated_durations():
    assert gust_duration_ratio(3.0, 3.0) == 1.0
    # 5 s sits between the tabulated 3 s and 60 s, so the 3 s gust must be the larger.
    assert 1.03 < GUST_5S_TO_3S < 1.07
    assert gust_duration_ratio(5.0, 3.0) == pytest.approx(GUST_5S_TO_3S)
    assert gust_duration_ratio(3.0, 5.0) == pytest.approx(1.0 / GUST_5S_TO_3S)
    # Tabulated end points are reproduced exactly.
    assert gust_duration_ratio(600.0, 3.0) == pytest.approx(1.66)
    # Smoother terrain gives a smaller gust factor, hence a smaller duration correction.
    assert gust_duration_ratio(5.0, 3.0, exposure="at_sea") < GUST_5S_TO_3S


def test_gust_duration_ratio_rejects_untabulated_input():
    with pytest.raises(ValueError):
        gust_duration_ratio(1.0, 3.0)
    with pytest.raises(ValueError):
        gust_duration_ratio(3.0, 3600.0)
    with pytest.raises(KeyError):
        gust_duration_ratio(5.0, 3.0, exposure="forest")


# -- station metadata ------------------------------------------------------------------------
def test_load_station_metadata_keeps_us_networks_only(tmp_path):
    _write_stations(tmp_path)
    table = load_station_metadata(cache_dir=tmp_path, download=False)
    # AL__ASOS (Albania) must not be mistaken for a US state network.
    assert set(table["station"]) == {"AAA", "BBB", "CCC", "DDD"}
    assert table["archive_end"].isna().all()
    assert table.loc[table["station"] == "AAA", "elevation_m"].item() == 10.0


def test_load_station_metadata_filters_by_bounds(tmp_path):
    _write_stations(tmp_path)
    table = load_station_metadata(
        bounds=(29.0, 31.0, -85.5, -84.0), cache_dir=tmp_path, download=False
    )
    assert table["station"].tolist() == ["AAA", "DDD"]


def test_load_station_metadata_without_cache_and_without_download(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_station_metadata(cache_dir=tmp_path, download=False)


# -- request construction --------------------------------------------------------------------
def test_asos_params_request_routine_and_special_reports_in_utc():
    params = _asos_params(["AAA", "BBB"], pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"))
    assert params.count(("report_type", "3")) == 1  # routine METAR
    assert params.count(("report_type", "4")) == 1  # SPECI
    assert ("tz", "UTC") in params
    assert [value for key, value in params if key == "station"] == ["AAA", "BBB"]
    assert ("data", "gust") in params and ("data", "peak_wind_gust") in params
    assert ("year1", "2018") in params and ("day2", "12") in params


# -- raw reports -----------------------------------------------------------------------------
def test_load_station_reports_reads_cache_and_types_columns(tmp_path):
    _write_reports(
        tmp_path,
        "AAA",
        [
            _report("AAA", "2018-10-10 12:53", 20.0, gust=30.0),
            _report(
                "AAA",
                "2018-10-10 13:53",
                25.0,
                gust=None,
                peak=41.0,
                peak_time="2018-10-10 13:20",
                peak_drct=100.0,
            ),  # fmt: skip
        ],
    )
    reports = load_station_reports(
        ["AAA"], pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"), cache_dir=tmp_path,
        download=False,
    )  # fmt: skip
    assert len(reports) == 2
    assert reports["valid"].dtype.kind == "M"
    assert reports["sknt"].tolist() == [20.0, 25.0]
    assert np.isnan(reports["gust"].iloc[1])
    assert reports["peak_wind_gust"].iloc[1] == 41.0
    assert reports["peak_wind_time"].iloc[1] == pd.Timestamp("2018-10-10 13:20")


def test_load_station_reports_skips_uncached_stations_when_offline(tmp_path):
    _write_reports(tmp_path, "AAA", [_report("AAA", "2018-10-10 12:53", 20.0, gust=30.0)])
    reports = load_station_reports(
        ["AAA", "BBB"], pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"),
        cache_dir=tmp_path, download=False,
    )  # fmt: skip
    assert set(reports["station"]) == {"AAA"}


def test_load_station_reports_returns_empty_frame_without_any_cache(tmp_path):
    reports = load_station_reports(
        ["AAA"], pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"), cache_dir=tmp_path,
        download=False,
    )  # fmt: skip
    assert reports.empty
    assert "peak_wind_gust" in reports.columns


# -- geometry --------------------------------------------------------------------------------
def test_closest_approach_finds_the_nearest_track_point():
    track = _track()
    distance, time = closest_approach(track, np.array([30.0, 30.0]), np.array([-85.0, -86.0]))
    assert distance[0] == pytest.approx(0.0, abs=1.0)
    assert distance[1] == pytest.approx(96.0, abs=3.0)  # one degree of longitude at 30N
    assert pd.Timestamp(time[0]) == pd.Timestamp("2018-10-10 18:00")
    assert distance[1] > distance[0]


# -- reduction to peaks ----------------------------------------------------------------------
def _stations_frame(names=("AAA",), distances=(10.0,)):
    return pd.DataFrame(
        {
            "station": list(names),
            "name": [f"{item} Field" for item in names],
            "latitude": [30.0] * len(names),
            "longitude": [-85.0] * len(names),
            "elevation_m": [10.0] * len(names),
            "distance_km": list(distances),
            "closest_approach_time": [pd.Timestamp("2018-10-10 18:00")] * len(names),
        }
    )


def _reports_frame(lines, tmp_path, station="AAA"):
    _write_reports(tmp_path, station, lines)
    return load_station_reports(
        [station], pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"), cache_dir=tmp_path,
        download=False,
    )  # fmt: skip


def test_station_peaks_takes_the_maximum_inside_the_window(tmp_path):
    speeds = [20.0, 30.0, 45.0, 55.0, 40.0, 25.0, 15.0]
    gusts = [28.0, 41.0, 60.0, 78.0, 55.0, 33.0, 20.0]
    reports = _reports_frame(_hourly("AAA", 15, 21, speeds, gusts), tmp_path)
    peaks = station_peaks(reports, _stations_frame(), window=(3.0, 3.0))

    assert list(peaks.columns) == list(PEAK_COLUMNS)
    row = peaks.iloc[0]
    assert row["peak_sustained_kt"] == 55.0
    assert row["peak_gust_kt"] == 78.0
    assert row["peak_wind_remark_kt"] == 78.0
    assert row["peak_gust_time"] == pd.Timestamp("2018-10-10 18:53")
    assert row["peak_wind_remark_time"] == pd.Timestamp("2018-10-10 18:40")
    assert row["peak_gust_direction_deg"] == 90.0
    # The window is 15:00-21:00, so the 21:53 report falls outside it.
    assert row["n_reports"] == 6 and row["n_valid_wind"] == 6 and row["n_valid_gust"] == 6
    assert not row["suspect_outage"]
    assert row["gap_at_closest_h"] == pytest.approx(1.0, abs=1e-6)  # 17:53 -> 18:53


def test_station_peaks_ignores_reports_outside_the_window(tmp_path):
    # A 100 kt gust a day before the storm must not become the storm peak.
    lines = [
        _report("AAA", "2018-10-09 18:53", 70.0, gust=100.0),
        *_hourly("AAA", 17, 19, [20.0, 30.0, 25.0], [30.0, 44.0, 35.0]),
    ]
    reports = _reports_frame(lines, tmp_path)
    peaks = station_peaks(reports, _stations_frame(), window=(3.0, 3.0))
    assert peaks.loc[0, "peak_gust_kt"] == 44.0
    assert peaks.loc[0, "n_reports"] == 3


def test_station_peaks_flags_an_outage_at_the_closest_approach(tmp_path):
    # Reports stop at 16:53, three hours before the storm is closest: a classic power loss.
    reports = _reports_frame(_hourly("AAA", 15, 16, [30.0, 45.0], [44.0, 65.0]), tmp_path)
    peaks = station_peaks(reports, _stations_frame(), window=(6.0, 6.0))
    row = peaks.iloc[0]
    assert row["suspect_outage"]
    assert row["gap_at_closest_h"] > 2.0
    assert row["peak_gust_kt"] == 65.0  # a lower bound only
    assert row["hourly_coverage"] < 0.5


def test_station_peaks_flags_a_missing_wind_sensor(tmp_path):
    # The station keeps reporting but the anemometer returns nothing through the core.
    lines = [
        _report(
            "AAA",
            "2018-10-10 15:53",
            30.0,
            gust=44.0,
            peak=44.0,
            peak_time="2018-10-10 15:40",
            peak_drct=90.0,
        ),  # fmt: skip
        _report("AAA", "2018-10-10 17:53", None, drct=None),
        _report("AAA", "2018-10-10 18:53", None, drct=None),
        _report("AAA", "2018-10-10 19:53", None, drct=None),
        _report("AAA", "2018-10-10 20:53", 25.0, gust=35.0),
    ]
    reports = _reports_frame(lines, tmp_path)
    peaks = station_peaks(reports, _stations_frame(), window=(6.0, 6.0))
    row = peaks.iloc[0]
    assert row["n_reports"] == 5 and row["n_valid_wind"] == 2
    assert row["suspect_outage"]
    assert row["gap_at_closest_h"] == pytest.approx(5.0, abs=1e-6)


def test_station_peaks_handles_a_station_with_no_reports_at_all(tmp_path):
    reports = _reports_frame([], tmp_path)
    peaks = station_peaks(reports, _stations_frame(names=("ZZZ",)), window=(6.0, 6.0))
    row = peaks.iloc[0]
    assert np.isnan(row["peak_gust_kt"]) and np.isnan(row["peak_sustained_kt"])
    assert row["n_reports"] == 0
    assert row["suspect_outage"]
    assert row["gap_at_closest_h"] == pytest.approx(12.0)


def test_station_peaks_sorts_by_distance(tmp_path):
    reports = _reports_frame(_hourly("AAA", 17, 19, [20.0] * 3, [30.0] * 3), tmp_path)
    peaks = station_peaks(
        reports, _stations_frame(names=("BBB", "AAA"), distances=(90.0, 5.0)), window=(3.0, 3.0)
    )
    assert peaks["station"].tolist() == ["AAA", "BBB"]


# -- end to end, offline ---------------------------------------------------------------------
def test_load_station_peaks_end_to_end_from_cache(tmp_path):
    _write_stations(tmp_path)
    speeds = [20.0, 35.0, 50.0, 40.0, 25.0]
    gusts = [30.0, 50.0, 72.0, 58.0, 35.0]
    # The fetch window is 16:00-20:00, which the loader rounds out to whole UTC days.
    _write_reports(tmp_path, "AAA", _hourly("AAA", 16, 20, speeds, gusts), "20181010", "20181011")
    _write_reports(
        tmp_path, "BBB", _hourly("BBB", 16, 20, [15.0] * 5, [22.0] * 5), "20181010", "20181011"
    )

    peaks = load_station_peaks(
        _track(), max_distance_km=120.0, window=(2.0, 2.0), cache_dir=tmp_path, download=False
    )
    assert peaks["station"].tolist() == ["AAA", "BBB"]  # CCC too far, DDD archive starts in 2019
    assert peaks.loc[0, "peak_gust_kt"] == 72.0
    assert peaks.loc[0, "distance_km"] == pytest.approx(0.0, abs=1.0)
    assert peaks.loc[1, "peak_gust_kt"] == 22.0
    assert not peaks["suspect_outage"].any()
    assert peaks["closest_approach_time"].iloc[0] == pd.Timestamp("2018-10-10 18:00")


def test_load_station_peaks_returns_empty_when_nothing_is_near(tmp_path):
    _write_stations(tmp_path)
    far = _track().assign(longitude=-60.0)
    peaks = load_station_peaks(
        far, max_distance_km=200.0, window=(2.0, 2.0), cache_dir=tmp_path, download=False
    )
    assert peaks.empty
    assert list(peaks.columns) == list(PEAK_COLUMNS)


def test_load_station_peaks_requires_track_columns(tmp_path):
    with pytest.raises(KeyError):
        load_station_peaks(_track().drop(columns="latitude"), cache_dir=tmp_path, download=False)


# -- quality control -------------------------------------------------------------------------
def test_quality_control_drops_impossible_speeds():
    reports = pd.DataFrame(
        {
            "sknt": [30.0, 30.0, 269.0, 40.0, np.nan],
            "gust": [45.0, 45.0, 50.0, 300.0, 60.0],
            "peak_wind_gust": [50.0, 400.0, 55.0, np.nan, 65.0],
        }
    )
    out = quality_control_reports(reports.copy())
    # Untouched rows stay exactly as they were.
    assert out.loc[0].tolist() == [30.0, 45.0, 50.0]
    # Values above the ceiling go, one column at a time.
    assert np.isnan(out.loc[1, "peak_wind_gust"]) and out.loc[1, "sknt"] == 30.0
    assert np.isnan(out.loc[2, "sknt"]) and out.loc[2, "gust"] == 50.0
    assert np.isnan(out.loc[3, "gust"]) and out.loc[3, "sknt"] == 40.0
    # A missing sustained wind never invalidates a valid gust.
    assert out.loc[4, "gust"] == 60.0


def test_quality_control_drops_a_gust_below_its_own_sustained_wind():
    # KLZU during Ivan: 143 kt sustained reported with a 40 kt gust; the report is corrupt.
    reports = pd.DataFrame(
        {"sknt": [143.0, 30.0], "gust": [40.0, 30.0], "peak_wind_gust": [np.nan, np.nan]}
    )
    out = quality_control_reports(reports.copy())
    assert out["sknt"].isna().iloc[0] and out["gust"].isna().iloc[0]
    # gust == sknt is legal (a steady wind), so the second row survives.
    assert out.loc[1, "sknt"] == 30.0 and out.loc[1, "gust"] == 30.0


def test_quality_control_ceiling_is_below_the_world_record():
    assert 100.0 < MAX_PLAUSIBLE_WIND_KT < 220.0


def test_load_station_reports_applies_quality_control_unless_disabled(tmp_path):
    _write_reports(
        tmp_path,
        "AAA",
        [
            _report("AAA", "2018-10-10 12:53", 30.0, gust=269.0),
            _report("AAA", "2018-10-10 13:53", 40.0, gust=55.0),
        ],
    )
    window = (pd.Timestamp("2018-10-09"), pd.Timestamp("2018-10-12"))
    clean = load_station_reports(["AAA"], *window, cache_dir=tmp_path, download=False)
    assert np.isnan(clean["gust"].iloc[0]) and clean["gust"].iloc[1] == 55.0
    raw = load_station_reports(
        ["AAA"], *window, cache_dir=tmp_path, download=False, quality_control=False
    )
    assert raw["gust"].iloc[0] == 269.0
