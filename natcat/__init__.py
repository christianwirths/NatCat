"""natcat: an open tropical-cyclone catastrophe model.

From storm track to portfolio loss and exceedance-probability curves.

The package covers the full modelling chain -- ATCF best-track ingestion,
parametric wind hazard, vulnerability curves, exposure portfolios, ground-up
loss, a stochastic event set, and the financial risk metrics built on top of it.

Examples
--------
>>> import natcat
>>> track = natcat.load_best_track(2018, "al", "14")             # doctest: +SKIP
>>> hazard = natcat.TropicalCycloneHazard(track)                 # doctest: +SKIP
>>> portfolio = natcat.synthetic_portfolio(2000, seed=1)         # doctest: +SKIP
>>> vulnerability = natcat.EmanuelVulnerability.calibrated()     # doctest: +SKIP
>>> calculator = natcat.LossCalculator(hazard, vulnerability)    # doctest: +SKIP
>>> calculator.compute(portfolio)["loss"].sum()                  # doctest: +SKIP
"""

from __future__ import annotations

from .calibration import Calibrator, build_cases, load_observed_losses
from .exposure import (
    Coverage,
    Portfolio,
    load_litpop_exposure,
    synthetic_datacentre_portfolio,
    synthetic_portfolio,
)
from .financial import EPCurve, ExceedanceProbability
from .hazards import SiteCoefficients, TropicalCycloneHazard
from .loss import LossCalculator, LossEngine, LossResult, LossSimulator, SimulationResults
from .stochastic import SyntheticTCCatalog
from .tracks import load_best_track
from .vulnerability import (
    CurveLibrary,
    DataCentreModel,
    EmanuelVulnerability,
    LibraryVulnerability,
    UncertaintyConfig,
    ValueDependentVulnerability,
    WindVulnerability,
)

__version__ = "0.2.0.dev0"

__all__ = [
    "Coverage",
    "CurveLibrary",
    "DataCentreModel",
    "EPCurve",
    "EmanuelVulnerability",
    "ExceedanceProbability",
    "LibraryVulnerability",
    "Portfolio",
    "UncertaintyConfig",
    "LossCalculator",
    "LossEngine",
    "LossResult",
    "LossSimulator",
    "SimulationResults",
    "SiteCoefficients",
    "SyntheticTCCatalog",
    "TropicalCycloneHazard",
    "WindVulnerability",
    "ValueDependentVulnerability",
    "Calibrator",
    "build_cases",
    "load_observed_losses",
    "__version__",
    "load_best_track",
    "load_litpop_exposure",
    "synthetic_datacentre_portfolio",
    "synthetic_portfolio",
]
