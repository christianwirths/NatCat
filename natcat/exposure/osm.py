"""Data-centre locations from OpenStreetMap via the Overpass API.

OSM tags data centres as ``telecommunication=data_center``. This module fetches
those features for a bounding box, caches the raw Overpass JSON on disk, and
turns them into a :class:`~natcat.exposure.portfolio.Portfolio` whose *values*
are the documented placeholders from
:mod:`natcat.exposure.datacentre` -- OSM gives geometry and names, never
insured values.

Attribution
-----------
Location data is © OpenStreetMap contributors, available under the Open
Database Licence (ODbL). Any published map, figure or derived dataset built
from :func:`load_osm_datacentres` must carry that attribution and stay
ODbL-compatible. See https://www.openstreetmap.org/copyright.

``requests`` is imported lazily so that ``import natcat`` never touches the
network stack, and results are cached under
``<data dir>/raw/osm/<hash of bounds>.json`` so repeated runs are offline.

Examples
--------
>>> frame = load_osm_datacentres((38.7, 39.2, -77.6, -77.2))   # doctest: +SKIP
>>> portfolio = osm_datacentre_portfolio((38.7, 39.2, -77.6, -77.2))  # doctest: +SKIP
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import get_data_dir
from .datacentre import datacentre_attribute_columns
from .portfolio import Portfolio

__all__ = [
    "OSM_ATTRIBUTION",
    "OVERPASS_URL",
    "load_osm_datacentres",
    "osm_datacentre_portfolio",
    "overpass_query",
    "parse_overpass",
]

logger = logging.getLogger(__name__)

#: Overpass API endpoint.
OVERPASS_URL: str = "https://overpass-api.de/api/interpreter"

#: Attribution string required by the ODbL.
OSM_ATTRIBUTION: str = "© OpenStreetMap contributors, ODbL (openstreetmap.org/copyright)"

#: The OSM tag natcat treats as a data centre.
OSM_TAG: tuple[str, str] = ("telecommunication", "data_center")

#: Columns returned by :func:`parse_overpass`.
OSM_COLUMNS: tuple[str, ...] = (
    "osm_type",
    "osm_id",
    "latitude",
    "longitude",
    "name",
    "operator",
)


def overpass_query(bounds: tuple[float, float, float, float], *, timeout: int = 90) -> str:
    """Build the Overpass QL query for one bounding box.

    Ways are returned with ``out center``, so every element carries a single
    representative coordinate.

    Parameters
    ----------
    bounds : tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.
    timeout : int, default 90
        Server-side timeout, seconds.

    Returns
    -------
    str
        Overpass QL source.

    Examples
    --------
    >>> "data_center" in overpass_query((0.0, 1.0, 0.0, 1.0))
    True
    """
    lat_min, lat_max, lon_min, lon_max = bounds
    bbox = f"{lat_min},{lon_min},{lat_max},{lon_max}"
    key, value = OSM_TAG
    return (
        f"[out:json][timeout:{int(timeout)}];\n"
        f"(\n"
        f'  node["{key}"="{value}"]({bbox});\n'
        f'  way["{key}"="{value}"]({bbox});\n'
        f");\n"
        f"out center;"
    )


def _cache_path(
    bounds: tuple[float, float, float, float], cache_dir: str | Path | None = None
) -> Path:
    """Cache file for one bounding box, named by a hash of the rounded bounds."""
    directory = Path(cache_dir) if cache_dir is not None else get_data_dir() / "raw" / "osm"
    key = ",".join(f"{float(value):.5f}" for value in bounds)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return directory / f"datacentres_{digest}.json"


def parse_overpass(payload: dict[str, Any]) -> pd.DataFrame:
    """Turn an Overpass JSON payload into a flat DataFrame.

    Pure function: no network, no disk. Nodes use their own coordinates, ways
    use the ``center`` block produced by ``out center``; elements without
    usable coordinates, and elements without an ``id``, are dropped rather
    than given a placeholder. Repeats of the same ``(type, id)`` -- Overpass
    can return one when a feature matches more than one part of the query --
    are kept once, first occurrence wins.

    Parameters
    ----------
    payload : dict
        Decoded Overpass JSON with an ``elements`` list.

    Returns
    -------
    pandas.DataFrame
        Columns ``osm_type``, ``osm_id``, ``latitude``, ``longitude``,
        ``name``, ``operator``. Empty (but correctly typed) if nothing matched.

    Examples
    --------
    >>> payload = {"elements": [
    ...     {"type": "node", "id": 1, "lat": 39.0, "lon": -77.4,
    ...      "tags": {"name": "DC One"}}]}
    >>> parse_overpass(payload)["name"].tolist()
    ['DC One']
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for element in payload.get("elements", ()):
        identifier = element.get("id")
        if identifier is None:
            logger.debug("Dropping Overpass element without an id: %s", element.get("type"))
            continue
        latitude = element.get("lat")
        longitude = element.get("lon")
        if latitude is None or longitude is None:
            centre = element.get("center") or {}
            latitude = centre.get("lat")
            longitude = centre.get("lon")
        if latitude is None or longitude is None:
            continue
        key = (str(element.get("type", "node")), int(identifier))
        if key in seen:
            continue
        seen.add(key)
        tags = element.get("tags") or {}
        rows.append(
            {
                "osm_type": key[0],
                "osm_id": key[1],
                "latitude": float(latitude),
                "longitude": float(longitude),
                "name": tags.get("name"),
                "operator": tags.get("operator"),
            }
        )

    if not rows:
        return pd.DataFrame({column: pd.Series(dtype="object") for column in OSM_COLUMNS})
    return pd.DataFrame(rows, columns=list(OSM_COLUMNS))


def load_osm_datacentres(
    bounds: tuple[float, float, float, float],
    *,
    cache_dir: str | Path | None = None,
    timeout: int = 90,
    refresh: bool = False,
) -> pd.DataFrame:
    """Fetch data-centre locations from the Overpass API.

    The raw JSON is cached on disk, so the second call for the same bounding
    box needs no network.

    Parameters
    ----------
    bounds : tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.
    cache_dir : str or pathlib.Path, optional
        Cache directory. Defaults to ``<data dir>/raw/osm``.
    timeout : int, default 90
        Request and server-side timeout, seconds.
    refresh : bool, default False
        Ignore any cached payload and re-query.

    Returns
    -------
    pandas.DataFrame
        As :func:`parse_overpass`. Location data © OpenStreetMap contributors,
        ODbL.

    Raises
    ------
    ImportError
        If ``requests`` is not installed.
    RuntimeError
        If the Overpass API returns an error status, or answers with a
        ``remark`` (its way of reporting a server-side timeout or overload).
        Neither response is cached.

    Examples
    --------
    >>> load_osm_datacentres((38.7, 39.2, -77.6, -77.2))   # doctest: +SKIP
    """
    path = _cache_path(bounds, cache_dir)
    if path.exists() and not refresh:
        logger.info("Reading cached Overpass payload from %s", path)
        with path.open("r", encoding="utf-8") as handle:
            return parse_overpass(json.load(handle))

    try:
        import requests
    except ImportError as exc:  # pragma: no cover - requests is a hard dependency
        raise ImportError(
            "requests is required to query the Overpass API. Install it with: pip install requests"
        ) from exc

    query = overpass_query(bounds, timeout=timeout)
    logger.info("Querying Overpass for data centres in %s", bounds)
    response = requests.post(OVERPASS_URL, data={"data": query}, timeout=timeout)
    if response.status_code != 200:
        raise RuntimeError(
            f"Overpass API returned HTTP {response.status_code} for bounds {bounds}."
        )
    payload = response.json()

    # Overpass answers a timed-out or throttled query with HTTP 200, an empty
    # (or partial) element list and a "remark". Caching that would pin the
    # failure to disk and make every later call return nothing.
    remark = payload.get("remark")
    if remark:
        raise RuntimeError(
            f"Overpass API returned a remark instead of a complete result for bounds "
            f"{bounds}: {remark}. Nothing was cached; retry later, raise the timeout, "
            f"or query a smaller bounding box."
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    logger.info("Cached Overpass payload at %s (%s)", path, OSM_ATTRIBUTION)
    return parse_overpass(payload)


def osm_datacentre_portfolio(
    bounds: tuple[float, float, float, float],
    *,
    seed: int | None = 42,
    **kwargs: Any,
) -> Portfolio:
    """Build a data-centre portfolio from OSM geometry and synthetic values.

    Locations come from OpenStreetMap; capacities, TIVs, tiers and backup
    attributes are drawn with the same placeholder model as
    :func:`~natcat.exposure.datacentre.synthetic_datacentre_portfolio`, because
    OSM carries no insured values.

    Parameters
    ----------
    bounds : tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.
    seed : int, optional
        Seed for :func:`numpy.random.default_rng`.
    **kwargs
        Passed to :func:`load_osm_datacentres` (``cache_dir``, ``timeout``,
        ``refresh``).

    Returns
    -------
    Portfolio
        One location per OSM feature, with ``OSMName`` and ``OSMOperator``
        carried through.

    Raises
    ------
    ValueError
        If the query returns no data centres.

    Examples
    --------
    >>> osm_datacentre_portfolio((38.7, 39.2, -77.6, -77.2))   # doctest: +SKIP
    """
    features = load_osm_datacentres(bounds, **kwargs)
    if features.empty:
        raise ValueError(f"OpenStreetMap has no tagged data centres inside {bounds}.")

    rng = np.random.default_rng(seed)
    count = len(features)
    frame = pd.DataFrame(
        {
            "PortNumber": "1",
            "AccNumber": "1",
            "LocNumber": (
                features["osm_type"].astype(str) + "/" + features["osm_id"].astype(str)
            ).to_numpy(),
            "Latitude": features["latitude"].to_numpy(dtype=np.float64),
            "Longitude": features["longitude"].to_numpy(dtype=np.float64),
            **datacentre_attribute_columns(count, rng=rng),
            "OSMName": features["name"].to_numpy(),
            "OSMOperator": features["operator"].to_numpy(),
        },
        index=pd.RangeIndex(count),
    )
    return Portfolio(frame)
