"""Tropical cyclone wind hazard model."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from .base import Coordinates, HazardModel, IntensityValues
from .wind_field import (
    DEFAULT_ASYMMETRY_FACTOR,
    DEFAULT_DECAY_EXPONENT,
    DEFAULT_INFLOW_ANGLE_DEG,
    SiteCoefficientLookup,
    max_wind_footprint,
    max_wind_history,
    wind_snapshots,
)

__all__ = ["TropicalCycloneHazard"]

logger = logging.getLogger(__name__)


class TropicalCycloneHazard(HazardModel):
    """Wind hazard from a single tropical cyclone track.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track (see :func:`natcat.tracks.prepare_track`) carrying
        ``time``, ``latitude``, ``longitude``, ``max_wind_speed_kt``,
        ``radius_max_wind_nm``, ``translation_speed_kt`` and ``heading_deg``.
        Stored by reference; it is never modified.
    vortex : {'rankine'}, default 'rankine'
        Symmetric wind profile.
    asymmetry_factor : float, default DEFAULT_ASYMMETRY_FACTOR (0.35)
        Fraction of the storm translation speed added to the right of the
        track and removed from the left.
    decay_exponent : float or None, default None
        Radial decay exponent outside the eyewall. ``None`` uses the
        intensity-dependent exponent fitted to observed wind radii
        (:func:`~natcat.hazards.wind_field.intensity_decay_exponent`); a float
        forces one exponent for every storm (``1`` is the classical Rankine
        vortex).
    vmax_includes_motion : bool, default True
        Treat the track's maximum wind as including the motion contribution,
        so the peak of the modelled field equals it. ``False`` restores the
        natcat 0.1 behaviour of adding the motion term on top.
    land_surface : SiteCoefficientLookup or None, default None
        Land-surface site coefficients, e.g. a
        :class:`natcat.hazards.land_surface.SiteCoefficients`. ``None`` (the
        default) keeps the pure over-water wind field. With a land surface every
        track fix is multiplied by the coefficient of the wind-direction sector
        the site sees at that fix, and the footprint is the maximum over those
        products.
    intensity_measure : {'sustained_1min', 'gust_3s'}, default 'sustained_1min'
        Reported measure: over-land 1-minute sustained wind or 3-second gust.
        ``'gust_3s'`` requires a land surface to supply the gust factor.
    inflow_angle_deg : float, default DEFAULT_INFLOW_ANGLE_DEG (22.6)
        Inflow angle used to derive the wind direction
        (:func:`~natcat.hazards.wind_field.wind_direction`); only used when
        ``land_surface`` is given.
    chunk_size : int, default 200_000
        Maximum number of (track point x location) elements per chunk.

    Attributes
    ----------
    track : pandas.DataFrame
        The track this hazard was built from.

    Examples
    --------
    >>> from natcat.tracks import load_best_track      # doctest: +SKIP
    >>> hazard = TropicalCycloneHazard(load_best_track(2018, "al", "14"))  # doctest: +SKIP
    >>> hazard.peril_type                                             # doctest: +SKIP
    'TC'
    """

    def __init__(
        self,
        track: pd.DataFrame,
        *,
        vortex: str = "rankine",
        asymmetry_factor: float = DEFAULT_ASYMMETRY_FACTOR,
        decay_exponent: float | None = DEFAULT_DECAY_EXPONENT,
        vmax_includes_motion: bool = True,
        land_surface: SiteCoefficientLookup | None = None,
        intensity_measure: str = "sustained_1min",
        inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
        chunk_size: int = 200_000,
    ) -> None:
        self.track = track
        self.vortex = vortex
        self.asymmetry_factor = asymmetry_factor
        self.decay_exponent = decay_exponent
        self.vmax_includes_motion = vmax_includes_motion
        self.land_surface = land_surface
        self.intensity_measure = intensity_measure
        self.inflow_angle_deg = inflow_angle_deg
        self.chunk_size = chunk_size

    @property
    def peril_type(self) -> str:
        """Peril identifier for tropical cyclone: ``'TC'``."""
        return "TC"

    @property
    def times(self) -> NDArray[np.datetime64]:
        """Timestamps of the underlying track."""
        return pd.to_datetime(self.track["time"]).to_numpy(dtype="datetime64[ns]")

    def compute_intensity(self, coordinates: Coordinates) -> IntensityValues:
        """Maximum wind speed reached at each location over the whole track.

        Parameters
        ----------
        coordinates : numpy.ndarray
            Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs.

        Returns
        -------
        numpy.ndarray
            Shape ``(N,)`` array of wind speeds in knots: over-water 1-minute
            sustained wind, or the over-land measure selected by
            ``intensity_measure`` when a land surface is set.
        """
        return max_wind_footprint(
            self.track,
            coordinates,
            vortex=self.vortex,
            asymmetry_factor=self.asymmetry_factor,
            exponent=self.decay_exponent,
            vmax_includes_motion=self.vmax_includes_motion,
            land_surface=self.land_surface,
            intensity_measure=self.intensity_measure,
            inflow_angle_deg=self.inflow_angle_deg,
            chunk_size=self.chunk_size,
        )

    def compute_intensity_history(
        self,
        coordinates: Coordinates,
        times: ArrayLike,
    ) -> NDArray[np.float64]:
        """Running-maximum wind speed at each location, sampled at ``times``.

        Parameters
        ----------
        coordinates : numpy.ndarray
            Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs.
        times : array_like
            Shape ``(T,)`` sequence of timestamps.

        Returns
        -------
        numpy.ndarray
            Shape ``(T, N)`` array of wind speeds in knots, non-decreasing
            down each column.
        """
        return max_wind_history(
            self.track,
            coordinates,
            times,
            vortex=self.vortex,
            asymmetry_factor=self.asymmetry_factor,
            exponent=self.decay_exponent,
            vmax_includes_motion=self.vmax_includes_motion,
            land_surface=self.land_surface,
            intensity_measure=self.intensity_measure,
            inflow_angle_deg=self.inflow_angle_deg,
            chunk_size=self.chunk_size,
        )

    def compute_intensity_snapshots(
        self,
        coordinates: Coordinates,
        times: ArrayLike,
    ) -> NDArray[np.float64]:
        """Instantaneous wind speed at each location, sampled at ``times``.

        Unlike :meth:`compute_intensity_history` this is not a running maximum:
        each row is the wind field of the storm as it stands at that time, so
        it rises and falls as the storm passes.

        Parameters
        ----------
        coordinates : numpy.ndarray
            Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs.
        times : array_like
            Shape ``(T,)`` sequence of timestamps.

        Returns
        -------
        numpy.ndarray
            Shape ``(T, N)`` array of wind speeds in knots.
        """
        return wind_snapshots(
            self.track,
            coordinates,
            times,
            vortex=self.vortex,
            asymmetry_factor=self.asymmetry_factor,
            exponent=self.decay_exponent,
            vmax_includes_motion=self.vmax_includes_motion,
            land_surface=self.land_surface,
            intensity_measure=self.intensity_measure,
            inflow_angle_deg=self.inflow_angle_deg,
            chunk_size=self.chunk_size,
        )

    def __repr__(self) -> str:
        parts = [
            f"n_points={len(self.track)}",
            f"vortex={self.vortex!r}",
            f"asymmetry_factor={self.asymmetry_factor}",
            f"decay_exponent={self.decay_exponent}",
        ]
        if self.land_surface is not None:
            parts.append(f"land_surface={type(self.land_surface).__name__}")
        # Always shown: with no land surface the measure is what the hazard
        # would produce if one were attached, and hiding it made a hazard
        # configured for gusts look identical to one configured for sustained
        # wind.
        parts.append(f"intensity_measure={self.intensity_measure!r}")
        return f"TropicalCycloneHazard({', '.join(parts)})"
