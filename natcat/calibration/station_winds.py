"""Observed surface winds at US land stations, for validating the over-land wind field.

Why this module exists
----------------------
The land-surface part of the hazard (roughness, sector-dependent site coefficients, gust
factors) must be validated against *wind observations*, never against losses: a land model
tuned on losses is degenerate with the damage curve. The densest open, machine-readable
record of land-surface winds during US landfalls is the automated airport network
(ASOS/AWOS) distributed as METAR/SPECI reports.

Source
------
Iowa Environmental Mesonet (IEM) ASOS/AWOS archive, Iowa State University:
``https://mesonet.agron.iastate.edu/request/download.phtml``. It is open, needs no login or
API key, serves exactly the requested stations, time window and variables as CSV (a few kB
per station-day rather than the ~8 MB whole-year file NCEI Global Hourly returns per
station), and it decodes the ``PK WND`` remark into its own column, which NCEI does not.
Reports are the same METAR/SPECI messages NOAA archives; IEM parses them with ``pyIEM``.

What is actually measured (read the sources, do not assume)
-----------------------------------------------------------
* **Sustained wind** (``sknt``, column ``peak_sustained_kt`` here) is a **2-minute average**
  of 5-second averages of 1-second samples -- *not* a 1-minute mean.
  Federal Meteorological Handbook No. 1 (FMH-1, Dec 1995/2019) SS5.4.1 and SS5.4.3: "The wind
  speed shall be determined by averaging the speed over a 2-minute period." ASOS User's
  Guide (NWS, March 1998) SS3.2.2: "The ASOS algorithm uses a 2-minute period to obtain the
  current average wind direction and speed."
* **Gust** (``gust``, column ``peak_gust_kt``) is, in the ASOS implementation, the **greatest
  5-second average** wind speed in the 10 minutes preceding the report. FMH-1 SS5.4.4 words
  the standard as "the maximum instantaneous wind speed", but ASOS realises it as a 5-second
  running mean: ASOS User's Guide SS3.2.2.2a -- "Once every 5 seconds, the ASOS computes the
  greatest 5-second average wind speed ... during the past minute"; a gust is only *reported*
  when it exceeds the current 2-minute mean by 3 kt or more and exceeds the 10-minute minimum
  5-second speed by 10 kt or more, with a minimum reportable gust of 14 kt. (The censoring
  matters only for light winds, not in a hurricane.) It is a 5-second, not a 3-second, gust.
* **Peak wind remark** (``PK WND``, columns ``peak_wind_remark_kt`` / ``_time`` /
  ``_direction_deg``) is "the greatest 5-second average wind exceeding 25 knots which has
  been observed since the previously scheduled hourly METAR" (ASOS User's Guide SS3.2 "Peak
  Wind"; FMH-1 SS5.5.5 requires it whenever the peak since the last METAR exceeds 25 kt).
  **This is the most useful column for validation**: it is a *continuous* maximum over the
  whole hour, so unlike the ``gust`` field it does not depend on the report happening to fall
  at the right moment.
* **Reporting interval.** One routine METAR per hour, at a station-specific minute (usually
  :51-:56), plus unscheduled SPECI reports. SPECI criteria (FMH-1 SS2.5.2a) are wind shift,
  visibility, RVR, tornado, thunderstorm, hail/freezing precipitation/ice pellets, squalls,
  ceiling, low sky condition, volcanic eruption, aircraft mishap, "miscellaneous".
  **No SPECI criterion is triggered by wind speed or gust magnitude alone.** In a landfalling
  hurricane SPECIs are frequent (visibility and ceiling collapse), which is why this loader
  requests them, but the sampling is still opportunistic. Both routine and special reports
  are loaded and treated identically here.
* **Anemometer height.** Federal siting standard is 10 m (32.8 ft); the ASOS User's Guide
  SS3.2 states "Typical ASOS wind sensor heights are 33 feet or 27 feet, depending on local
  site-specific restrictions or requirements", i.e. 10.1 m or 8.2 m. IEM does not publish the
  per-station sensor height, so no height correction is applied or attempted; the residual is
  at most a few per cent of the mean wind by the log law.
* **Stations fail in the core of major hurricanes.** Power and communications are lost, or
  the sensor is destroyed, exactly where the wind is strongest, so an observed peak is a
  *lower bound* and the bias is worst at the sites that matter most. This loader therefore
  measures the gap in valid wind reports that brackets the time of closest approach and sets
  ``suspect_outage``; drop or right-censor those stations in any comparison.

Converting observations to the modelled quantities (do this downstream, explicitly)
-----------------------------------------------------------------------------------
Nothing in the returned table is converted. The raw observed quantities are exposed and the
appropriate conversions, following Harper, Kepert & Ginger (2010), *Guidelines for Converting
Between Various Wind Averaging Periods in Tropical Cyclone Conditions*, WMO/TD-No. 1555
(Table 1.1, +10 m), are:

* **One observed 2-min mean vs one modelled 1-min mean: factor 1.00**
  (:data:`SUSTAINED_2MIN_TO_1MIN`). Both are estimates of the *same* true mean wind. Harper
  et al. (2010) SS1.4: "All conversions between gusts must be referenced via the estimate of
  the applicable mean wind speed, which in stationary conditions does not depend upon the
  observation period." Their Table 1.1 gives factors only from a mean to a *gust* of given
  duration, never between two mean estimates. Do not apply the 1-min/10-min "0.88" style
  factors to a single report: the 2-minute METAR mean is a plain mean.
* **But the peak of a passage is not a plain mean: about 1.06**
  (:data:`PEAK_SUSTAINED_2MIN_TO_1MIN`). ``peak_sustained_kt`` is the largest 2-minute mean
  of the whole storm passage, which in Harper's terms is a gust of 120 s duration, just as
  the modelled "1-minute sustained" wind is a gust of 60 s duration. Two gusts of different
  duration differ by the ratio of their gust factors, ``G(60 | To) / G(120 | To)``: 1.035 at
  sea, 1.058 over the open terrain of an airport, 1.079 in-land. A validation that compares
  *peaks* should therefore carry about 1.06, not 1.00, and the two statements above are not
  in conflict - they answer different questions. Nothing here applies either.
* **Observed 5-s gust vs modelled 3-s gust: about 1.05.** Harper et al. Table 1.1 does not
  tabulate a 5-second duration; :data:`GUST_5S_TO_3S` is obtained by interpolating their
  in-land (roughly open terrain) gust factors linearly in ``ln(duration)`` between
  ``G(3 s | 600 s) = 1.66`` and ``G(60 s | 600 s) = 1.21``, giving ``G(5 s | 600 s) ~ 1.583``
  and hence ``V3 / V5 ~ 1.048``. This is an interpolation of a published table, not a
  published value; treat it as a ~5 % systematic, and prefer reporting both the unconverted
  comparison and the converted one.
* **Sampling bias in the peaks.** ``peak_sustained_kt`` and ``peak_gust_kt`` are maxima over
  a *discrete* set of reports (hourly plus specials), whereas the modelled footprint is a
  maximum over a continuous 5-minute track. Expect the observed peaks to sit below the
  modelled ones for that reason alone. ``peak_wind_remark_kt`` does not share this bias
  (continuous over each hour) and should be preferred where present.

Bad values in the archive
-------------------------
A handful of reports are mis-decoded and would dominate any peak comparison, so
:func:`quality_control_reports` blanks values above :data:`MAX_PLAUSIBLE_WIND_KT` and reports
whose gust is below their own sustained wind (see its docstring for the real examples it
catches and the ones it does not). Two further filters are left to the caller because they
are judgements, not definitions: compare an outlier against the best-track intensity, and
drop mountain-top sites such as KMWN (1910 m) using the ``elevation_m`` column.

Typical use::

    from natcat.tracks import load_best_track
    from natcat.calibration.station_winds import load_station_peaks

    track = load_best_track(2018, "al", "14")
    peaks = load_station_peaks(track, max_distance_km=200.0)
    peaks = peaks[~peaks["suspect_outage"]]

References
----------
NWS (1998), *Automated Surface Observing System (ASOS) User's Guide*,
https://www.weather.gov/media/asos/aum-toc.pdf (read: SS3.2, SS3.2.2, SS3.2.2.2a, SS5.1-5.3).
OFCM (1995/2019), *Federal Meteorological Handbook No. 1: Surface Weather Observations and
Reports*, SS2.5.2, SS5.4, SS5.5 (read).
Harper, B.A., Kepert, J.D. & Ginger, J.D. (2010), *Guidelines for Converting Between Various
Wind Averaging Periods in Tropical Cyclone Conditions*, WMO/TD-No. 1555, Table 1.1 (read).
Iowa Environmental Mesonet ASOS archive, Iowa State University (accessed 2026).
"""

from __future__ import annotations

import logging
import math
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import get_data_dir
from ..utils.geo import haversine_distance

__all__ = [
    "ASOS_ANEMOMETER_HEIGHT_M",
    "ASOS_GUST_DURATION_S",
    "ASOS_PEAK_WIND_DURATION_S",
    "ASOS_SUSTAINED_AVERAGING_S",
    "GUST_5S_TO_3S",
    "HARPER_GUST_FACTORS_600S",
    "IEM_ASOS_URL",
    "IEM_STATION_URL",
    "MAX_PLAUSIBLE_WIND_KT",
    "MODEL_GUST_DURATION_S",
    "MODEL_SUSTAINED_AVERAGING_S",
    "PEAK_COLUMNS",
    "PEAK_SUSTAINED_2MIN_TO_1MIN",
    "SUSTAINED_2MIN_TO_1MIN",
    "closest_approach",
    "gust_duration_ratio",
    "load_station_metadata",
    "load_station_peaks",
    "load_station_reports",
    "quality_control_reports",
    "station_peaks",
]

logger = logging.getLogger(__name__)

#: IEM station-metadata service (CSV listing of every IEM station).
IEM_STATION_URL = "https://mesonet.agron.iastate.edu/sites/networks.php"
#: IEM ASOS/AWOS METAR archive service.
IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"

#: IEM network ids of the US state ASOS networks (``FL_ASOS``, ``TX_ASOS``, ...). Country
#: networks use two underscores (``AL__ASOS`` is Albania, ``AL_ASOS`` is Alabama), so the
#: single-underscore pattern selects the US (and PR/VI) networks exactly.
US_ASOS_NETWORK = re.compile(r"^[A-Z]{2}_ASOS$")

#: Averaging period (s) of the sustained wind in a METAR/SPECI (FMH-1 SS5.4.3).
ASOS_SUSTAINED_AVERAGING_S: float = 120.0
#: Duration (s) of the ASOS gust: greatest 5-second average in the preceding 10 minutes
#: (ASOS User's Guide SS3.2.2.2a).
ASOS_GUST_DURATION_S: float = 5.0
#: Duration (s) of the ``PK WND`` remark, likewise a 5-second average (ASOS User's Guide SS3.2).
ASOS_PEAK_WIND_DURATION_S: float = 5.0
#: Federal siting standard for the anemometer (m). Real ASOS masts are 10.1 m or 8.2 m.
ASOS_ANEMOMETER_HEIGHT_M: float = 10.0
#: Averaging period (s) of the modelled sustained wind in natcat.
MODEL_SUSTAINED_AVERAGING_S: float = 60.0
#: Ceiling (kt) above which a reported surface wind is treated as a decoding error. The
#: highest surface gust ever measured is 220 kt (Barrow Island, TC Olivia 1996, WMO archive
#: of weather and climate extremes), so a US airport report above this is corrupt, not
#: record-breaking.
MAX_PLAUSIBLE_WIND_KT: float = 200.0
#: Gust duration (s) the land-surface model targets.
MODEL_GUST_DURATION_S: float = 3.0

#: Harper, Kepert & Ginger (2010) WMO/TD-1555 Table 1.1, +10 m, reference period
#: ``To = 600 s``: gust factor ``G(tau | 600 s)`` by exposure class and gust duration ``tau``
#: in seconds. Exposure classes as defined there: ``in_land`` roughly open terrain,
#: ``off_land`` offshore winds at a coastline, ``off_sea`` onshore winds at a coastline,
#: ``at_sea`` more than 20 km offshore.
HARPER_GUST_FACTORS_600S: dict[str, dict[float, float]] = {
    "in_land": {3.0: 1.66, 60.0: 1.21, 120.0: 1.12, 180.0: 1.09, 600.0: 1.00},
    "off_land": {3.0: 1.52, 60.0: 1.16, 120.0: 1.09, 180.0: 1.06, 600.0: 1.00},
    "off_sea": {3.0: 1.38, 60.0: 1.11, 120.0: 1.05, 180.0: 1.03, 600.0: 1.00},
    "at_sea": {3.0: 1.23, 60.0: 1.05, 120.0: 1.02, 180.0: 1.00, 600.0: 1.00},
}


def gust_duration_ratio(
    from_duration_s: float,
    to_duration_s: float,
    *,
    exposure: str = "in_land",
) -> float:
    """Ratio of two gust wind speeds of different durations at the same site.

    Harper, Kepert & Ginger (2010) Table 1.1 gives gust factors ``G(tau | To)`` relative to
    the true mean wind; the ratio of two gusts is the ratio of their gust factors. Durations
    that are not tabulated (5 s in particular, the ASOS gust duration) are interpolated
    linearly in ``ln(tau)``, which is how gust-factor curves are conventionally plotted
    (Durst 1960; Harper et al. 2010 Figure 1.1). The interpolation is *ours*, not theirs.

    Parameters
    ----------
    from_duration_s, to_duration_s : float
        Gust durations in seconds, within the tabulated range 3-600 s.
    exposure : str, default "in_land"
        Key of :data:`HARPER_GUST_FACTORS_600S`. Airport ASOS sites are "roughly open
        terrain", i.e. ``'in_land'``; a station on an exposed coast with onshore winds is
        closer to ``'off_sea'``.

    Returns
    -------
    float
        ``V(to_duration_s) / V(from_duration_s)``.

    Raises
    ------
    KeyError
        If ``exposure`` is not a tabulated class.
    ValueError
        If a duration lies outside the tabulated range.

    Examples
    --------
    >>> round(gust_duration_ratio(5.0, 3.0), 4)
    1.0485
    >>> gust_duration_ratio(3.0, 3.0)
    1.0
    """
    table = HARPER_GUST_FACTORS_600S[exposure]
    durations = np.array(sorted(table), dtype=np.float64)
    factors = np.array([table[float(d)] for d in durations], dtype=np.float64)
    lo, hi = float(durations[0]), float(durations[-1])
    for duration in (from_duration_s, to_duration_s):
        if not lo <= duration <= hi:
            raise ValueError(f"duration {duration} s outside the tabulated range {lo}-{hi} s")
    log_durations = np.log(durations)
    numerator = float(np.interp(math.log(to_duration_s), log_durations, factors))
    denominator = float(np.interp(math.log(from_duration_s), log_durations, factors))
    return numerator / denominator


#: Observed ASOS 5-s gust -> modelled 3-s gust, ~1.048 (see :func:`gust_duration_ratio`).
#: **Not applied** to any column returned by this module.
GUST_5S_TO_3S: float = gust_duration_ratio(ASOS_GUST_DURATION_S, MODEL_GUST_DURATION_S)

#: Observed 2-min mean -> modelled 1-min mean, for *one* report. Exactly 1: both estimate
#: the same true mean wind (Harper et al. 2010 SS1.4). **Not applied**, and stated only so
#: the choice is explicit. See :data:`PEAK_SUSTAINED_2MIN_TO_1MIN` for the different - and,
#: for a validation against ``peak_sustained_kt``, more appropriate - question of what the
#: *maximum* 2-minute mean of a storm passage compares with.
SUSTAINED_2MIN_TO_1MIN: float = 1.0

#: Peak observed 2-min mean -> peak modelled 1-min sustained wind, about 1.06.
#:
#: ``peak_sustained_kt`` is not one 2-minute mean: it is the largest 2-minute mean of the
#: whole passage, i.e. a *gust of 120 s duration* in Harper et al.'s (2010) sense, exactly
#: as the modelled "1-minute sustained" wind is a gust of 60 s duration. Two gusts of
#: different duration at the same site differ by the ratio of their gust factors, so the
#: honest comparison carries ``G(60 | To) / G(120 | To)`` - not the 1.00 of
#: :data:`SUSTAINED_2MIN_TO_1MIN`, which answers the question "how do two *mean* estimates
#: compare".
#:
#: The value depends on the roughness at the station: with the hourly reference block of
#: Table 1.1 it is 1.035 at sea, 1.058 over the open terrain of an airport (z0 = 0.03 m)
#: and 1.079 at in-land exposure, so 1.058 is the airport number and 1.035-1.09 the range
#: across the exposures a coastal ASOS can sit in.
#: It is **not applied** anywhere: ``scripts/validate_land_wind.py`` reports it as a
#: sensitivity beside the headline numbers, because applying it would improve the
#: model-observation agreement (it scales the observations *up*, towards the model) and
#: nothing that flatters the model should be applied on the strength of a 3 % interpolation.
PEAK_SUSTAINED_2MIN_TO_1MIN: float = 1.058

#: Columns of the table returned by :func:`load_station_peaks`.
PEAK_COLUMNS: tuple[str, ...] = (
    "station",
    "name",
    "latitude",
    "longitude",
    "elevation_m",
    "distance_km",
    "closest_approach_time",
    "peak_sustained_kt",
    "peak_sustained_time",
    "peak_sustained_direction_deg",
    "peak_gust_kt",
    "peak_gust_time",
    "peak_gust_direction_deg",
    "peak_wind_remark_kt",
    "peak_wind_remark_time",
    "peak_wind_remark_direction_deg",
    "n_reports",
    "n_valid_wind",
    "n_valid_gust",
    "hourly_coverage",
    "gap_at_closest_h",
    "suspect_outage",
    "window_start",
    "window_end",
)

_REPORT_FIELDS: tuple[str, ...] = (
    "sknt",
    "drct",
    "gust",
    "peak_wind_gust",
    "peak_wind_drct",
    "peak_wind_time",
)
_REPORT_COLUMNS: tuple[str, ...] = ("station", "valid", "lon", "lat", "elevation", *_REPORT_FIELDS)
_STATION_COLUMNS: tuple[str, ...] = (
    "stid",
    "station_name",
    "lat",
    "lon",
    "elev",
    "begints",
    "endts",
    "iem_network",
)


# -- caching and HTTP ----------------------------------------------------------------------
def _cache_root(cache_dir: str | Path | None) -> Path:
    """Directory holding the station metadata and the per-station report files."""
    root = Path(cache_dir) if cache_dir is not None else get_data_dir() / "raw" / "station_winds"
    return root


#: HTTP status codes that mean "come back later" rather than "this will never work".
_RETRY_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def _get(
    url: str,
    params: list[tuple[str, str]],
    *,
    timeout: float,
    retries: int = 5,
    backoff_s: float = 5.0,
) -> str:
    """GET ``url`` and return the body as text.

    IEM is a free public service and throttles heavy users with 429/503 responses. Those are
    retried with an exponential backoff (honouring ``Retry-After`` when present) rather than
    hammered; any other error is raised immediately with the URL in the message.
    """
    import requests

    delay = backoff_s
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:  # pragma: no cover - network
            if attempt == retries:
                raise RuntimeError(f"Request to {url} failed: {exc}") from exc
            wait = delay
        else:
            if response.status_code not in _RETRY_STATUS:
                response.raise_for_status()
                return response.text
            if attempt == retries:  # pragma: no cover - network
                response.raise_for_status()
            wait = float(response.headers.get("Retry-After", delay) or delay)
        logger.info("IEM returned a retryable error; waiting %.0f s", wait)  # pragma: no cover
        time.sleep(wait)  # pragma: no cover - network
        delay *= 2.0  # pragma: no cover - network
    raise RuntimeError(f"Request to {url} failed after {retries} retries")  # pragma: no cover


# -- station metadata ----------------------------------------------------------------------
def load_station_metadata(
    *,
    bounds: tuple[float, float, float, float] | None = None,
    cache_dir: str | Path | None = None,
    download: bool = True,
    timeout: float = 120.0,
) -> pd.DataFrame:
    """Metadata of every US ASOS/AWOS station in the IEM archive.

    One request fetches the whole IEM station table (~5 MB) and caches it as
    ``<cache_dir>/iem_stations.csv``; every later call reads the cached copy. Only the
    US state networks (``??_ASOS``, which includes ``PR_ASOS`` and ``VI_ASOS``) are kept.

    Parameters
    ----------
    bounds : tuple of float, optional
        ``(lat_min, lat_max, lon_min, lon_max)`` filter.
    cache_dir : str or pathlib.Path, optional
        Cache directory, default ``<data_dir>/raw/station_winds``.
    download : bool, default True
        Fetch the table when it is not cached.
    timeout : float, default 120
        Request timeout in seconds.

    Returns
    -------
    pandas.DataFrame
        Columns ``station``, ``name``, ``latitude``, ``longitude``, ``elevation_m``,
        ``network``, ``archive_begin``, ``archive_end`` (NaT when still reporting).

    Raises
    ------
    FileNotFoundError
        If the table is not cached and ``download`` is False.
    """
    path = _cache_root(cache_dir) / "iem_stations.csv"
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"{path} not cached and download=False")
        path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading IEM station metadata to %s", path)
        text = _get(
            IEM_STATION_URL,
            [("network", "_ALL_"), ("format", "csv"), ("nohtml", "on")],
            timeout=timeout,
        )
        path.write_text(text)

    raw = pd.read_csv(path, usecols=list(_STATION_COLUMNS))
    raw = raw[raw["iem_network"].astype(str).str.match(US_ASOS_NETWORK)]
    table = pd.DataFrame(
        {
            "station": raw["stid"].astype(str),
            "name": raw["station_name"].astype(str),
            "latitude": pd.to_numeric(raw["lat"], errors="coerce"),
            "longitude": pd.to_numeric(raw["lon"], errors="coerce"),
            "elevation_m": pd.to_numeric(raw["elev"], errors="coerce"),
            "network": raw["iem_network"].astype(str),
            "archive_begin": pd.to_datetime(raw["begints"], errors="coerce"),
            "archive_end": pd.to_datetime(raw["endts"], errors="coerce"),
        }
    ).dropna(subset=["latitude", "longitude"])
    if bounds is not None:
        lat_min, lat_max, lon_min, lon_max = bounds
        table = table[
            table["latitude"].between(lat_min, lat_max)
            & table["longitude"].between(lon_min, lon_max)
        ]
    return table.drop_duplicates("station").sort_values("station").reset_index(drop=True)


# -- reports -------------------------------------------------------------------------------
def _report_path(root: Path, station: str, start: pd.Timestamp, end: pd.Timestamp) -> Path:
    return root / "reports" / f"{station}_{start:%Y%m%d}_{end:%Y%m%d}.csv"


def _asos_params(
    stations: list[str], start: pd.Timestamp, end: pd.Timestamp
) -> list[tuple[str, str]]:
    """Query parameters for the IEM ASOS service (report types 3 = routine, 4 = special)."""
    params: list[tuple[str, str]] = [("station", station) for station in stations]
    params += [("data", field) for field in _REPORT_FIELDS]
    params += [
        ("year1", str(start.year)),
        ("month1", str(start.month)),
        ("day1", str(start.day)),
        ("year2", str(end.year)),
        ("month2", str(end.month)),
        ("day2", str(end.day)),
        ("tz", "UTC"),
        ("format", "onlycomma"),
        ("latlon", "yes"),
        ("elev", "yes"),
        ("missing", "M"),
        ("trace", "T"),
        ("direct", "no"),
        ("report_type", "3"),
        ("report_type", "4"),
    ]
    return params


def quality_control_reports(reports: pd.DataFrame, *, max_wind_kt: float = MAX_PLAUSIBLE_WIND_KT):
    """Blank out physically impossible wind values in raw METAR reports.

    The archive contains a small number of mis-decoded reports. During Katrina, KBTR reports
    a 269 kt gust alongside a 16 kt sustained wind; during Ivan, KLZU reports a 143 kt
    sustained wind with a 28 kt gust in the same report. Left in, a handful of such values
    dominates any peak-wind comparison. Only two rules are applied, both definitional rather
    than statistical, so nothing plausible is thrown away:

    1. A speed above ``max_wind_kt`` is impossible at a surface station (the highest surface
       wind ever measured, at Barrow Island in TC Olivia 1996, was 113 m/s = 220 kt, and that
       was an extreme gust; :data:`MAX_PLAUSIBLE_WIND_KT` sits below it deliberately).
    2. A gust is the maximum of a running mean over a sub-interval of the averaging period of
       the mean, so ``gust >= sknt`` always holds (ASOS User's Guide SS3.2.2.2a). A report that
       violates it has a corrupt wind group, so both its values are dropped.

    Parameters
    ----------
    reports : pandas.DataFrame
        Raw reports with ``sknt``, ``gust`` and ``peak_wind_gust`` columns; modified in place
        and returned.
    max_wind_kt : float, default MAX_PLAUSIBLE_WIND_KT
        Absolute ceiling in knots.

    Returns
    -------
    pandas.DataFrame
        The same frame, with rejected values set to NaN.

    Notes
    -----
    This deliberately does *not* catch everything, and the rest is left to the caller because
    the remaining judgements are statistical, not definitional. Known survivors in the storms
    run so far:

    * A corrupt value in a report that carries no gust to contradict it: KITH reports 123 kt
      sustained once during Frances (2004), 96 km from a track whose best-track intensity was
      about 25 kt at the time. Screen observed peaks against the best-track intensity.
    * A corrupt ``PK WND`` remark: 166 kt at KTCL during Ivan, 142 kt at KLIT during Gustav,
      at stations whose own gusts peaked at 43 and 26 kt.
    * Reports IEM decoded in m/s rather than knots, recognisable because the knot value is not
      a whole number (US METAR wind groups are whole knots, FMH-1 SS5.5.1): 87.47 kt
      (= 45 m/s) at KNQX during Rita, 105.92 kt at KHOU during Ike.
    * Real but unrepresentative exposures: KMWN sits on the 1910 m summit of Mount Washington
      and legitimately measures 96-104 kt. Filter on ``elevation_m``.
    """
    for column in ("sknt", "gust", "peak_wind_gust"):
        reports.loc[reports[column] > max_wind_kt, column] = np.nan
        reports.loc[reports[column] < 0.0, column] = np.nan
    contradictory = reports["gust"].notna() & reports["sknt"].notna()
    contradictory &= reports["gust"] < reports["sknt"]
    reports.loc[contradictory, ["sknt", "gust"]] = np.nan
    return reports


def _parse_reports(path: Path, *, quality_control: bool = True) -> pd.DataFrame:
    """Read one cached IEM CSV into a typed frame (empty frame when the file has no rows)."""
    table = pd.read_csv(path, na_values=["M", "T", ""], keep_default_na=True)
    if table.empty:
        table = pd.DataFrame(columns=list(_REPORT_COLUMNS))
    table["valid"] = pd.to_datetime(table["valid"], errors="coerce")
    table["peak_wind_time"] = pd.to_datetime(table["peak_wind_time"], errors="coerce")
    for column in ("lon", "lat", "elevation", "sknt", "drct", "gust", "peak_wind_gust",
                   "peak_wind_drct"):  # fmt: skip
        table[column] = pd.to_numeric(table[column], errors="coerce")
    table["station"] = table["station"].astype(str)
    return quality_control_reports(table) if quality_control else table


def load_station_reports(
    stations: list[str] | pd.Series,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    cache_dir: str | Path | None = None,
    download: bool = True,
    throttle_s: float = 2.0,
    batch_size: int = 10,
    timeout: float = 300.0,
    quality_control: bool = True,
    progress: bool = False,
) -> pd.DataFrame:
    """Raw METAR/SPECI wind reports for a set of stations over one time window.

    Each station's rows are cached as ``<cache_dir>/reports/<id>_<start>_<end>.csv``, so a
    re-run touches the network only for stations whose file is missing: the loader is
    resumable and an interrupted run loses at most one batch. Stations are requested in
    batches of ``batch_size`` with a ``throttle_s`` pause between requests, to be polite to a
    free public service.

    Parameters
    ----------
    stations : list of str or pandas.Series
        IEM station ids (usually the ICAO identifier without the leading ``K``).
    start, end : pandas.Timestamp
        UTC window; whole days are requested so that the cache key is stable.
    cache_dir : str or pathlib.Path, optional
        Cache directory, default ``<data_dir>/raw/station_winds``.
    download : bool, default True
        Fetch missing stations. With False, only cached files are read.
    throttle_s : float, default 2.0
        Seconds to wait between HTTP requests.
    batch_size : int, default 10
        Stations per request.
    timeout : float, default 300
        Request timeout in seconds.
    quality_control : bool, default True
        Apply :func:`quality_control_reports` to the parsed values.
    progress : bool, default False
        Show a progress bar over the batches.

    Returns
    -------
    pandas.DataFrame
        Columns ``station``, ``valid`` (UTC), ``lat``, ``lon``, ``elevation``, ``sknt``
        (2-min mean, kt), ``drct`` (deg), ``gust`` (5-s gust, kt), ``peak_wind_gust`` (kt),
        ``peak_wind_drct`` (deg), ``peak_wind_time``. Values are exactly as reported; no
        averaging-period conversion is applied.
    """
    ids = [str(item) for item in (stations.tolist() if hasattr(stations, "tolist") else stations)]
    start = pd.Timestamp(start).floor("D")
    end = pd.Timestamp(end).ceil("D")
    root = _cache_root(cache_dir)

    missing = [item for item in ids if not _report_path(root, item, start, end).exists()]
    if missing and download:
        (root / "reports").mkdir(parents=True, exist_ok=True)
        batches = [missing[i : i + batch_size] for i in range(0, len(missing), batch_size)]
        if progress:
            from tqdm.auto import tqdm

            batches = tqdm(batches, desc="IEM ASOS")
        for index, batch in enumerate(batches):
            if index:
                time.sleep(throttle_s)
            logger.info("Fetching %d station(s) from IEM for %s..%s", len(batch), start, end)
            text = _get(IEM_ASOS_URL, _asos_params(batch, start, end), timeout=timeout)
            header, _, body = text.partition("\n")
            rows: dict[str, list[str]] = {station: [] for station in batch}
            for line in body.splitlines():
                station = line.split(",", 1)[0]
                if station in rows:
                    rows[station].append(line)
            for station, lines in rows.items():
                _report_path(root, station, start, end).write_text(
                    "\n".join([header, *lines]) + "\n"
                )
    elif missing:
        logger.warning("%d station(s) not cached and download=False; skipped", len(missing))

    frames = [
        _parse_reports(path, quality_control=quality_control)
        for path in (_report_path(root, item, start, end) for item in ids)
        if path.exists()
    ]
    if not frames:
        return _parse_reports_empty()
    return pd.concat(frames, ignore_index=True).sort_values(["station", "valid"])


def _parse_reports_empty() -> pd.DataFrame:
    """Empty report frame with the documented dtypes."""
    table = pd.DataFrame({column: pd.Series(dtype="float64") for column in _REPORT_COLUMNS})
    table["station"] = pd.Series(dtype="object")
    table["valid"] = pd.Series(dtype="datetime64[ns]")
    table["peak_wind_time"] = pd.Series(dtype="datetime64[ns]")
    return table


# -- geometry ------------------------------------------------------------------------------
def closest_approach(
    track: pd.DataFrame,
    latitude: np.ndarray,
    longitude: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Distance and time of the storm's closest approach to each site.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track with ``time``, ``latitude``, ``longitude`` (see
        :func:`natcat.tracks.load_best_track`).
    latitude, longitude : numpy.ndarray
        Site coordinates, shape ``(N,)``, degrees.

    Returns
    -------
    distance_km : numpy.ndarray
        Minimum great-circle distance over the track, shape ``(N,)``.
    time : numpy.ndarray
        ``datetime64[ns]`` of the closest track point, shape ``(N,)``.
    """
    track_lat = track["latitude"].to_numpy(dtype=np.float64)[:, None]
    track_lon = track["longitude"].to_numpy(dtype=np.float64)[:, None]
    times = pd.to_datetime(track["time"]).to_numpy()
    site_lat = np.asarray(latitude, dtype=np.float64)[None, :]
    site_lon = np.asarray(longitude, dtype=np.float64)[None, :]
    distance = haversine_distance(track_lat, track_lon, site_lat, site_lon, unit="km")
    index = np.argmin(distance, axis=0)
    return distance[index, np.arange(distance.shape[1])], times[index]


# -- peaks ---------------------------------------------------------------------------------
def _window_peak(
    series: pd.Series, times: pd.Series, directions: pd.Series
) -> tuple[float, pd.Timestamp, float]:
    """Maximum of ``series`` with the time and direction of the maximum."""
    valid = series.notna()
    if not valid.any():
        return float("nan"), pd.NaT, float("nan")
    position = series[valid].idxmax()
    return (
        float(series.loc[position]),
        pd.Timestamp(times.loc[position]),
        float(directions.loc[position]) if pd.notna(directions.loc[position]) else float("nan"),
    )


def _gap_at(times: pd.Series, closest: pd.Timestamp, start: pd.Timestamp, end: pd.Timestamp):
    """Length in hours of the reporting gap that brackets ``closest``."""
    if times.empty:
        return (end - start).total_seconds() / 3600.0
    before = times[times <= closest]
    after = times[times >= closest]
    left = before.max() if not before.empty else start
    right = after.min() if not after.empty else end
    return float((right - left).total_seconds() / 3600.0)


def station_peaks(
    reports: pd.DataFrame,
    stations: pd.DataFrame,
    *,
    window: tuple[float, float] = (12.0, 12.0),
    max_gap_h: float = 2.0,
) -> pd.DataFrame:
    """Reduce raw reports to one peak-wind row per station.

    Split out from :func:`load_station_peaks` so that the reduction can be tested without
    any network or cache.

    Parameters
    ----------
    reports : pandas.DataFrame
        Output of :func:`load_station_reports`.
    stations : pandas.DataFrame
        One row per station with ``station``, ``name``, ``latitude``, ``longitude``,
        ``elevation_m``, ``distance_km`` and ``closest_approach_time``.
    window : tuple of float, default (12.0, 12.0)
        Hours before and after the closest approach that define each station's window.
    max_gap_h : float, default 2.0
        A reporting gap longer than this around the closest approach flags
        ``suspect_outage``. Routine METARs are hourly, so a gap above ~2 h means the station
        stopped reporting, which in a major hurricane usually means it lost power or its
        sensor failed -- exactly when the wind was strongest.

    Returns
    -------
    pandas.DataFrame
        Columns :data:`PEAK_COLUMNS`, sorted by ``distance_km``.
    """
    before, after = float(window[0]), float(window[1])
    grouped = {key: frame for key, frame in reports.groupby("station", sort=False)}
    rows = []
    for record in stations.itertuples(index=False):
        closest = pd.Timestamp(record.closest_approach_time)
        start = closest - pd.Timedelta(hours=before)
        end = closest + pd.Timedelta(hours=after)
        frame = grouped.get(record.station, _parse_reports_empty())
        frame = frame[frame["valid"].between(start, end)].reset_index(drop=True)

        wind = frame[frame["sknt"].notna()]
        sustained, sustained_time, sustained_dir = _window_peak(
            frame["sknt"], frame["valid"], frame["drct"]
        )
        gust, gust_time, gust_dir = _window_peak(frame["gust"], frame["valid"], frame["drct"])
        remark, _, remark_dir = _window_peak(
            frame["peak_wind_gust"], frame["valid"], frame["peak_wind_drct"]
        )
        remark_time = pd.NaT
        if frame["peak_wind_gust"].notna().any():
            position = frame["peak_wind_gust"].idxmax()
            remark_time = pd.Timestamp(frame["peak_wind_time"].loc[position])

        hours = max((end - start).total_seconds() / 3600.0, 1.0)
        covered = wind["valid"].dt.floor("h").nunique() if not wind.empty else 0
        gap = _gap_at(wind["valid"], closest, start, end)
        rows.append(
            {
                "station": record.station,
                "name": record.name,
                "latitude": float(record.latitude),
                "longitude": float(record.longitude),
                "elevation_m": float(record.elevation_m),
                "distance_km": float(record.distance_km),
                "closest_approach_time": closest,
                "peak_sustained_kt": sustained,
                "peak_sustained_time": sustained_time,
                "peak_sustained_direction_deg": sustained_dir,
                "peak_gust_kt": gust,
                "peak_gust_time": gust_time,
                "peak_gust_direction_deg": gust_dir,
                "peak_wind_remark_kt": remark,
                "peak_wind_remark_time": remark_time,
                "peak_wind_remark_direction_deg": remark_dir,
                "n_reports": int(len(frame)),
                "n_valid_wind": int(len(wind)),
                "n_valid_gust": int(frame["gust"].notna().sum()),
                "hourly_coverage": float(min(covered / hours, 1.0)),
                "gap_at_closest_h": gap,
                "suspect_outage": bool(gap > max_gap_h),
                "window_start": start,
                "window_end": end,
            }
        )
    table = pd.DataFrame(rows, columns=list(PEAK_COLUMNS))
    return table.sort_values("distance_km").reset_index(drop=True)


def load_station_peaks(
    track: pd.DataFrame,
    *,
    max_distance_km: float = 200.0,
    window: tuple[float, float] = (12.0, 12.0),
    max_gap_h: float = 2.0,
    cache_dir: str | Path | None = None,
    download: bool = True,
    throttle_s: float = 2.0,
    batch_size: int = 10,
    progress: bool = False,
) -> pd.DataFrame:
    """Observed peak winds at every US ASOS/AWOS station the storm passed near.

    For each station within ``max_distance_km`` of the track, the window runs from
    ``window[0]`` hours before to ``window[1]`` hours after that station's own time of
    closest approach, and the peaks are maxima of the *reported* values inside it. Nothing
    is converted: ``peak_sustained_kt`` is a 2-minute mean, ``peak_gust_kt`` and
    ``peak_wind_remark_kt`` are 5-second gusts (see the module docstring for the conversions
    to the modelled 1-minute sustained wind and 3-second gust, and why they are not applied
    here).

    Parameters
    ----------
    track : pandas.DataFrame
        Processed best track from :func:`natcat.tracks.load_best_track` (``time``,
        ``latitude``, ``longitude``).
    max_distance_km : float, default 200.0
        Keep stations whose closest approach to the track is within this distance.
    window : tuple of float, default (12.0, 12.0)
        Hours before and after the closest approach.
    max_gap_h : float, default 2.0
        Gap in valid wind reports around the closest approach above which the station is
        flagged ``suspect_outage``.
    cache_dir : str or pathlib.Path, optional
        Cache directory, default ``<data_dir>/raw/station_winds``.
    download : bool, default True
        Touch the network for anything not already cached.
    throttle_s : float, default 2.0
        Pause between HTTP requests.
    batch_size : int, default 10
        Stations per request.
    progress : bool, default False
        Show a progress bar.

    Returns
    -------
    pandas.DataFrame
        One row per station, columns :data:`PEAK_COLUMNS`, sorted by ``distance_km``.
        Stations with no usable report in their window keep NaN peaks and
        ``suspect_outage = True``.

    Raises
    ------
    KeyError
        If ``track`` lacks ``time``, ``latitude`` or ``longitude``.

    Examples
    --------
    >>> peaks = load_station_peaks(track)                       # doctest: +SKIP
    >>> peaks.loc[~peaks["suspect_outage"], "peak_gust_kt"].max()  # doctest: +SKIP
    """
    for column in ("time", "latitude", "longitude"):
        if column not in track.columns:
            raise KeyError(f"track has no {column!r} column")

    margin_deg = max_distance_km / 111.0 + 0.5
    bounds = (
        float(track["latitude"].min()) - margin_deg,
        float(track["latitude"].max()) + margin_deg,
        float(track["longitude"].min()) - margin_deg,
        float(track["longitude"].max()) + margin_deg,
    )
    stations = load_station_metadata(bounds=bounds, cache_dir=cache_dir, download=download)
    if stations.empty:
        return pd.DataFrame(columns=list(PEAK_COLUMNS))

    distance, closest = closest_approach(
        track, stations["latitude"].to_numpy(), stations["longitude"].to_numpy()
    )
    stations = stations.assign(distance_km=distance, closest_approach_time=closest)
    stations = stations[stations["distance_km"] <= max_distance_km]

    # Drop stations whose archive does not cover the window (mostly stations installed later).
    starts = stations["closest_approach_time"] - pd.Timedelta(hours=float(window[0]))
    ends = stations["closest_approach_time"] + pd.Timedelta(hours=float(window[1]))
    covered = (stations["archive_begin"].isna() | (stations["archive_begin"] <= starts)) & (
        stations["archive_end"].isna() | (stations["archive_end"] >= ends)
    )
    stations = stations[covered].reset_index(drop=True)
    if stations.empty:
        return pd.DataFrame(columns=list(PEAK_COLUMNS))

    reports = load_station_reports(
        stations["station"],
        stations["closest_approach_time"].min() - pd.Timedelta(hours=float(window[0])),
        stations["closest_approach_time"].max() + pd.Timedelta(hours=float(window[1])),
        cache_dir=cache_dir,
        download=download,
        throttle_s=throttle_s,
        batch_size=batch_size,
        progress=progress,
    )
    return station_peaks(reports, stations, window=window, max_gap_h=max_gap_h)
