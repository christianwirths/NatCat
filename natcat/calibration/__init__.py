"""Calibrate the model in two independent steps.

1. **Wind field, against wind observations.** Decay exponent and motion
   asymmetry are fitted to observed NHC wind radii; no loss is involved::

       fit = fit_wind_field(load_wind_radii("data/raw"))

2. **Vulnerability, against observed losses**, on the wind field from step 1::

       observed = normalise_losses(load_observed_losses(), reference_year=2018)
       cases = build_cases(observed)                  # footprint per storm, once
       result = Calibrator(cases, EmanuelVulnerability(), param_names=["v_half_kt"]).fit(seed=0)
       print(result.summary())
       print(leave_one_out(cases, EmanuelVulnerability(), param_names=["v_half_kt"]))

Keeping the steps apart stops the vulnerability from compensating for a
mis-shaped wind field, which storm totals alone cannot detect.
"""

from .calibrator import CalibrationResult, Calibrator
from .cases import (
    CONUS_BOUNDS,
    CaseInput,
    StormCase,
    build_cases,
    cached_cases,
    cases_from_inputs,
    file_fingerprint,
    load_cases,
    load_inputs,
    prepare_inputs,
    save_cases,
    save_inputs,
    storm_region,
)
from .hazard import HazardGridResult, calibrate_hazard_grid, implied_decay_exponents
from .observed import (
    REQUIRED_COLUMNS,
    US_CPI,
    US_GDP_NOMINAL_TN,
    load_observed_losses,
    normalise_losses,
)
from .station_winds import load_station_peaks, load_station_reports, station_peaks
from .validation import bootstrap_params, leave_one_out
from .wind_radii import (
    WindFieldFit,
    fit_wind_field,
    load_wind_radii,
    model_wind_radii,
    wind_radii_error,
)

__all__ = [
    "CONUS_BOUNDS",
    "REQUIRED_COLUMNS",
    "US_CPI",
    "US_GDP_NOMINAL_TN",
    "CalibrationResult",
    "Calibrator",
    "CaseInput",
    "HazardGridResult",
    "StormCase",
    "WindFieldFit",
    "bootstrap_params",
    "build_cases",
    "cached_cases",
    "calibrate_hazard_grid",
    "cases_from_inputs",
    "file_fingerprint",
    "fit_wind_field",
    "implied_decay_exponents",
    "leave_one_out",
    "load_cases",
    "load_inputs",
    "load_observed_losses",
    "load_station_peaks",
    "load_station_reports",
    "load_wind_radii",
    "model_wind_radii",
    "normalise_losses",
    "prepare_inputs",
    "save_cases",
    "save_inputs",
    "station_peaks",
    "storm_region",
    "wind_radii_error",
]
