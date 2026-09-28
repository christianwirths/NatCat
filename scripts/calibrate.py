#!/usr/bin/env python
"""Calibrate the damage function against observed US losses (calibration step 2).

Usage::

    python scripts/calibrate.py [--inputs .cache/calibration_inputs_v2.pkl] [--seed 0]
                                [--maxiter 100] [--reference-year 2018]
                                [--normalisation gdp|cpi|none] [--observed path.csv]
                                [--bootstrap 200] [--no-download]
                                [--bases marine,land_sustained,land_gust]
                                [--land-surface PATH] [--cases-cache DIR] [--refresh-cases]
                                [--theme both|dark|light|default]
    python scripts/calibrate.py --figures-only   # redraw from the JSON, no fit

The wind field is *not* touched here: it is fitted to observed wind radii by
``scripts/calibrate_wind_field.py`` (step 1) and used as shipped. This script

1. loads full track and regional LitPop exposure for every storm in the
   observed-loss table (cached to ``--inputs``; delete the file to rebuild),
2. fits one parameter, ``v_half_kt`` of :class:`natcat.EmanuelVulnerability`,
   to the storms whose reported damage is wind-driven, because a wind-only
   model has no business reproducing a total that is half surge and flood,
3. validates out of sample (leave-one-out) and bootstraps ``v_half_kt``,
4. compares the result with the published values for the USA, and
5. reports, as sensitivities only, what freeing more parameters or fitting all
   storms would give.

Steps 2-4 are repeated on each **wind basis** in ``--bases``: the over-water
1-minute sustained wind the hazard has always painted (``marine``), and, when
a land-surface coefficient file is available, the over-land 1-minute sustained
wind (``land_sustained``) and the over-land 3-second gust (``land_gust``). One
parameter is fitted per basis; ``v_thresh`` is fixed a priori per basis from
the literature (:data:`natcat.vulnerability.emanuel.EMANUEL_V_THRESH_KT_BY_BASIS`)
and never fitted, and its influence is reported as a sensitivity sweep.

Writes ``docs/assets/figures/calibration_{scatter,curves}.png`` (marine basis,
unchanged), ``docs/assets/figures/calibration_land.png`` when more than one
basis runs, each also as a ``_dark.png`` variant (``--theme both``, the
default), and ``docs/assets/data/calibration_result.json``.
``--figures-only`` redraws the figures from that JSON without fitting.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from natcat import plotting
from natcat.calibration import (
    Calibrator,
    bootstrap_params,
    cached_cases,
    file_fingerprint,
    leave_one_out,
    load_inputs,
    load_observed_losses,
    normalise_losses,
    prepare_inputs,
    save_inputs,
)
from natcat.hazards import ESA_WORLDCOVER_ATTRIBUTION
from natcat.hazards.tropical_cyclone import TropicalCycloneHazard
from natcat.hazards.wind_field import (
    DECAY_EXPONENT_INTERCEPT,
    DECAY_EXPONENT_SLOPE,
    DEFAULT_ASYMMETRY_FACTOR,
)
from natcat.plotting.style import PALETTE, add_header
from natcat.vulnerability import (
    CALIBRATED_PARAMS,
    LITERATURE_V_HALF_KT,
    EmanuelVulnerability,
    ValueDependentVulnerability,
)
from natcat.vulnerability.emanuel import (
    EMANUEL_V_THRESH_CANDIDATES_KT,
    EMANUEL_V_THRESH_KT_BY_BASIS,
    HAZUS_RESIDENTIAL_MDR_BY_GUST_KT,
)

if TYPE_CHECKING:
    from natcat.calibration.calibrator import CalibrationResult

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "docs" / "assets" / "figures"
DATA = ROOT / "docs" / "assets" / "data"
FITTED = ("v_half_kt",)

#: Land-surface coefficients used for the two over-land bases, relative to the
#: data directory. Built by ``scripts/build_site_coefficients.py --storms all``.
DEFAULT_LAND_SURFACE = (
    Path("processed") / "site_coefficients" / "all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz"
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("calibrate")


@dataclass
class Basis:
    """One wind basis the damage curve can be fitted on.

    Attributes
    ----------
    key : str
        Short name used on the command line and as a JSON key.
    param_basis : str
        The matching :data:`natcat.vulnerability.emanuel.INTENSITY_BASES` value.
    label : str
        Human-readable description of the wind speed.
    v_thresh_kt : float
        A-priori damage-onset wind for this basis. Never fitted.
    v_half_bounds : tuple of float
        Search box for ``v_half_kt`` on this basis.
    """

    key: str
    param_basis: str
    label: str
    v_thresh_kt: float
    v_half_bounds: tuple[float, float]


def factor_error(objective: float) -> float:
    return float(10 ** np.sqrt(objective))


def build_bases(keys: list[str], land_surface_path: Path | None) -> list[Basis]:
    """One :class:`Basis` per requested key, with its hazard factory resolved."""
    bases: list[Basis] = []
    for key in keys:
        param_basis = {
            "marine": "marine_1min",
            "land_sustained": "land_sustained_1min",
            "land_gust": "land_gust_3s",
        }[key]
        v_thresh = EMANUEL_V_THRESH_KT_BY_BASIS[param_basis]
        if key == "marine":
            label = "over-water 1-minute sustained wind (10 m)"
            bounds = (100.0, 250.0)  # the shipped marine search box
        elif key == "land_sustained":
            label = "over-land 1-minute sustained wind (10 m)"
            bounds = (60.0, 250.0)
        else:
            label = "over-land 3-second gust (10 m)"
            bounds = (70.0, 260.0)
        if key != "marine" and land_surface_path is None:
            raise SystemExit(f"basis {key!r} needs --land-surface")
        bases.append(
            Basis(
                key=key,
                param_basis=param_basis,
                label=label,
                v_thresh_kt=v_thresh,
                v_half_bounds=bounds,
            )
        )
    return bases


def hazard_factory_for(key: str, land_surface_path: Path | None):
    """Hazard constructor for a basis; the land surface is loaded once per call."""
    if key == "marine":
        return TropicalCycloneHazard
    from natcat.hazards import SiteCoefficients

    land = SiteCoefficients.load(land_surface_path)
    measure = "sustained_1min" if key == "land_sustained" else "gust_3s"
    return partial(TropicalCycloneHazard, land_surface=land, intensity_measure=measure)


def cases_fingerprint(key: str, land_surface_path: Path | None) -> str:
    """What the cached footprints of a basis were built from.

    The file *name* of a coefficient grid says nothing about its contents: the
    same name is rewritten whenever the pipeline is re-run with another
    roughness table, fetch length or aggregation, or after a bug fix. The
    fingerprint therefore carries the hash of the grid itself, so a rebuilt
    grid invalidates the footprint cache instead of silently reusing it.
    """
    if key == "marine":
        return "marine_1min|no land surface"
    measure = "sustained_1min" if key == "land_sustained" else "gust_3s"
    return f"{measure}|{land_surface_path.name}|{file_fingerprint(land_surface_path)}"


def starting_model(basis: Basis) -> EmanuelVulnerability:
    """Optimiser starting point: Emanuel's ``v_half`` with the basis's ``v_thresh``."""
    return EmanuelVulnerability(
        v_thresh_kt=basis.v_thresh_kt,
        v_half_kt=float(np.clip(145.2, *basis.v_half_bounds)),
        v_half_bounds=(basis.v_half_bounds[0] - 10.0, 300.0),
        intensity_basis=basis.param_basis,
    )


def fit_basis(
    basis: Basis,
    cases: list,
    *,
    maxiter: int,
    seed: int,
    bootstrap: int,
    v_thresh_sweep: bool = True,
) -> dict:
    """Fit ``v_half_kt`` on one basis and validate it out of sample.

    Returns a JSON-serialisable payload; also stores the fitted
    :class:`~natcat.calibration.CalibrationResult` under ``"_result"`` and the
    all-storm table under ``"_table"`` for the figures.
    """
    wind_cases = [c for c in cases if c.meta.get("damage_driver") == "wind"]
    start = starting_model(basis)
    bounds = {"v_half_kt": basis.v_half_bounds}
    fit_kwargs = {"method": "global", "maxiter": maxiter, "seed": seed}

    result = Calibrator(wind_cases, start, param_names=FITTED, bounds=bounds).fit(**fit_kwargs)
    print(f"\n=== {basis.key}: {basis.label} | v_thresh {basis.v_thresh_kt:g} kt (a priori) ===")
    print(result.summary())

    loo = leave_one_out(wind_cases, start, param_names=FITTED, bounds=bounds, maxiter=maxiter,
                        seed=seed)  # fmt: skip
    boot = bootstrap_params(wind_cases, start, n_resamples=bootstrap, param_names=FITTED,
                            bounds=bounds, seed=seed)  # fmt: skip
    low, high = (float(v) for v in boot["v_half_kt"].quantile([0.05, 0.95]))
    print(f"Leave-one-out factor error {loo.attrs['factor_error']:.2f}x; v_half jackknife range "
          f"{loo['v_half_kt'].min():.0f}-{loo['v_half_kt'].max():.0f} kt; bootstrap 90 % interval "
          f"{low:.0f}-{high:.0f} kt")  # fmt: skip

    table = Calibrator(cases, start).table(result.model)
    table["damage_driver"] = [c.meta.get("damage_driver", "") for c in cases]
    table["in_fit"] = table["damage_driver"] == "wind"
    table["ratio"] = 10 ** table["log_ratio"]
    table["modelled_initial"] = Calibrator(cases, start).modelled_losses()
    print(table[["name", "damage_driver", "observed", "modelled", "ratio"]]
          .to_string(index=False, float_format=lambda v: f"{v:,.3g}"))  # fmt: skip
    mixed_share = float(table.loc[~table["in_fit"], "ratio"].median())
    print(f"Mixed storms: the wind model explains a median {mixed_share:.0%} of the reported total")

    sweep: list[dict] = []
    if v_thresh_sweep:
        for candidate in EMANUEL_V_THRESH_CANDIDATES_KT[basis.param_basis]:
            alt_start = start.with_params(v_thresh_kt=candidate)
            alt = Calibrator(wind_cases, alt_start, param_names=FITTED, bounds=bounds).fit(
                **fit_kwargs
            )
            alt_loo = leave_one_out(wind_cases, alt_start, param_names=FITTED, bounds=bounds,
                                    maxiter=maxiter, seed=seed)  # fmt: skip
            sweep.append({
                "v_thresh_kt": float(candidate),
                "v_half_kt": float(alt.params["v_half_kt"]),
                "factor_error": factor_error(alt.objective),
                "loo_factor_error": float(alt_loo.attrs["factor_error"]),
            })  # fmt: skip
            print(f"  v_thresh {candidate:5.1f} kt -> v_half {alt.params['v_half_kt']:6.1f} kt, "
                  f"in-sample {factor_error(alt.objective):.2f}x, "
                  f"leave-one-out {alt_loo.attrs['factor_error']:.2f}x")  # fmt: skip

    return {
        "basis": basis.param_basis,
        "label": basis.label,
        "v_thresh_kt": basis.v_thresh_kt,
        "v_half_search_bounds_kt": list(basis.v_half_bounds),
        "fitted_params": list(FITTED),
        "initial_params": result.initial_params,
        "params": result.params,
        "typical_factor_error_initial": factor_error(result.initial_objective),
        "typical_factor_error": factor_error(result.objective),
        "leave_one_out_factor_error": float(loo.attrs["factor_error"]),
        "v_half_jackknife_kt": [float(v) for v in loo["v_half_kt"]],
        "v_half_bootstrap_90_kt": [low, high],
        "mixed_storms_median_share_explained": mixed_share,
        "v_thresh_sensitivity": sweep,
        "storms": table.to_dict(orient="records"),
        "_result": result,
        "_table": table,
    }


def basis_comparison(
    payloads: dict[str, dict],
    *,
    reference: str = "marine",
    seed: int = 0,
    n_bootstrap: int = 20000,
) -> dict:
    """Is one wind basis actually better than another at seven storms?

    The headline of each fit is a factor error, the root mean square of
    ``log10(modelled / observed)`` over the fitted storms, and comparing two of
    those numbers directly says nothing about whether the difference could be
    noise: the same seven storms are scored twice, so the comparison has to be
    *paired*. This computes, for every non-reference basis:

    * the per-storm difference in ``|log10 ratio|`` and how many storms improve;
    * the one-sided sign test on that count, which at n = 7 cannot go below
      p = 0.008 however clean the result;
    * a paired bootstrap over the seven storms (residuals held fixed, nothing
      refitted): the probability that the basis has the lower factor error and
      a 90 % interval for the difference;
    * how much of the mean improvement comes from the single largest storm,
      through its share of the difference in the *objective* (mean squared log
      ratio), which is what the optimiser actually minimises.

    It also reports each basis's best candidate threshold from its own
    ``v_thresh`` sweep. That is not a recommendation - none of those thresholds
    is fitted and none of them is shipped - but a fair comparison has to say
    whether the ordering of the bases survives a different a-priori choice.

    Parameters
    ----------
    payloads : dict
        ``{basis key: payload}`` as returned by :func:`fit_basis`, or the
        ``bases`` block of ``docs/assets/data/calibration_result.json``.
    reference : str, default "marine"
        The basis everything is compared against.
    seed : int, default 0
        Bootstrap seed, so the interval is reproducible.
    n_bootstrap : int, default 20000
        Paired bootstrap resamples.

    Returns
    -------
    dict
        JSON-serialisable comparison.
    """
    fitted = {
        key: [row for row in payload["storms"] if row["in_fit"]]
        for key, payload in payloads.items()
    }
    names = [str(row["name"]) for row in fitted[reference]]
    ratios = {
        key: np.array([float(row["log_ratio"]) for row in rows]) for key, rows in fitted.items()
    }
    n = len(names)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n, size=(n_bootstrap, n))

    def factor_error_of(values: np.ndarray) -> float:
        return float(10 ** np.sqrt(np.mean(values**2)))

    out: dict[str, object] = {
        "reference": reference,
        "n_storms": n,
        "storms": names,
        "n_bootstrap": n_bootstrap,
        "seed": seed,
        "note": (
            "Paired comparison of the same seven storms, computed from the per-storm log "
            "ratios at each basis's own fitted v_half. Nothing is refitted inside the "
            "bootstrap, so the intervals are on the scoring, not on the fit."
        ),
    }
    reference_ratio = ratios[reference]
    for key, values in ratios.items():
        if key == reference:
            continue
        difference = np.abs(values) - np.abs(reference_ratio)
        better = int((difference < 0.0).sum())
        # One-sided sign test: P(at least `better` of n improve | coin flip).
        p_sign = float(sum(math.comb(n, i) for i in range(better, n + 1)) / 2**n)
        squared = reference_ratio**2 - values**2  # positive where the basis helps
        total = float(squared.sum())
        shares = squared / total if total else np.zeros_like(squared)
        leader = int(np.argmax(squared))
        resampled = np.array([
            factor_error_of(values[draws[i]]) - factor_error_of(reference_ratio[draws[i]])
            for i in range(n_bootstrap)
        ])  # fmt: skip
        out[key] = {
            "factor_error": factor_error_of(values),
            "factor_error_reference": factor_error_of(reference_ratio),
            "per_storm_abs_log_ratio_difference": dict(
                zip(names, (float(v) for v in difference), strict=True)
            ),
            "n_storms_better": better,
            "sign_test_p_one_sided": p_sign,
            "mean_abs_log_ratio_difference": float(difference.mean()),
            "bootstrap_p_basis_better": float((resampled < 0.0).mean()),
            "bootstrap_factor_error_difference_mean": float(resampled.mean()),
            "bootstrap_factor_error_difference_90_ci": [
                float(np.quantile(resampled, 0.05)),
                float(np.quantile(resampled, 0.95)),
            ],
            "largest_contributor": names[leader],
            "largest_contributor_share_of_objective_gain": float(shares[leader]),
            "largest_contributor_share_of_mean_abs_difference": (
                float(difference[leader] / difference.sum()) if difference.sum() else float("nan")
            ),
            "factor_error_excluding_largest_contributor": factor_error_of(
                np.delete(values, leader)
            ),
            "factor_error_reference_excluding_largest_contributor": factor_error_of(
                np.delete(reference_ratio, leader)
            ),
        }

    sweeps: dict[str, dict] = {}
    for key, payload in payloads.items():
        rows = payload.get("v_thresh_sensitivity") or []
        if not rows:
            continue
        best = min(rows, key=lambda row: row["factor_error"])
        best_loo = min(rows, key=lambda row: row["loo_factor_error"])
        sweeps[key] = {
            "shipped_v_thresh_kt": payload["v_thresh_kt"],
            "best_in_sample": best,
            "best_leave_one_out": best_loo,
        }
    out["best_candidate_threshold"] = sweeps
    return out


def marine_sensitivities(cases: list, wind_cases: list, *, maxiter: int, seed: int) -> list[dict]:
    """The free-parameter sensitivities reported for the marine basis only."""
    start = EmanuelVulnerability()
    fit_kwargs = {"method": "global", "maxiter": maxiter, "seed": seed}
    sensitivities = []
    for label, subset, names in (
        ("all storms, v_half", cases, ("v_half_kt",)),
        ("wind storms, v_half + v_thresh", wind_cases, ("v_half_kt", "v_thresh_kt")),
        ("wind storms, v_half + value slope", wind_cases, ("v_half_kt", "v_half_slope")),
    ):
        alt = Calibrator(subset, start, param_names=names).fit(**fit_kwargs)
        alt_loo = leave_one_out(subset, start, param_names=names, maxiter=maxiter,
                                seed=seed)  # fmt: skip
        sensitivities.append({"label": label, "params": alt.params,
                              "factor_error": factor_error(alt.objective),
                              "loo_factor_error": alt_loo.attrs["factor_error"]})  # fmt: skip
    legacy = ValueDependentVulnerability(**CALIBRATED_PARAMS)
    legacy_objective = Calibrator(wind_cases, legacy).objective(
        np.array(list(legacy.params.values()))
    )
    sensitivities.append({"label": "natcat 0.1 logistic on the new wind field (not refitted)",
                          "params": legacy.params, "factor_error": factor_error(legacy_objective),
                          "loo_factor_error": None})  # fmt: skip
    for row in sensitivities:
        loo_text = f"{row['loo_factor_error']:.2f}x" if row["loo_factor_error"] else "n/a"
        rounded = {k: round(v, 2) for k, v in row["params"].items()}
        print(f"  sensitivity | {row['label']:<52} in-sample {row['factor_error']:.2f}x, "
              f"leave-one-out {loo_text}, {rounded}")  # fmt: skip
    return sensitivities


def coastal_split(
    losses: np.ndarray, distance_km: np.ndarray, edges: tuple[float, ...]
) -> dict[str, float]:
    """Share of a storm's loss inside each distance-to-coast band."""
    total = float(losses.sum())
    shares: dict[str, float] = {}
    previous = 0.0
    for edge in edges:
        inside = (distance_km >= previous) & (distance_km < edge)
        shares[f"{previous:g}-{edge:g} km"] = float(losses[inside].sum() / total) if total else 0.0
        previous = edge
    shares[f">{previous:g} km"] = (
        float(losses[distance_km >= previous].sum() / total) if total else 0.0
    )
    shares["mean_distance_km"] = (
        float(np.average(distance_km, weights=losses)) if total else float("nan")
    )
    return shares


def distance_to_coast_km(coords: np.ndarray, land_surface_path: Path) -> np.ndarray:
    """Great-circle distance from each site to the nearest open-water grid cell.

    Water cells are the cells the site-coefficient grid left at marine exposure
    (sustained coefficient exactly 1 in every sector), so this needs no extra
    coastline dataset. Inland water counts as coast, which is the known
    limitation of doing it this way.
    """
    from scipy.spatial import cKDTree

    from natcat.hazards import SiteCoefficients

    land = SiteCoefficients.load(land_surface_path)
    water = np.all(land.sustained >= 1.0, axis=0)
    lat_grid, lon_grid = np.meshgrid(land.lat, land.lon, indexing="ij")
    box = (
        (lat_grid >= coords[:, 0].min() - 3.0)
        & (lat_grid <= coords[:, 0].max() + 3.0)
        & (lon_grid >= coords[:, 1].min() - 3.0)
        & (lon_grid <= coords[:, 1].max() + 3.0)
    )
    points = np.column_stack([lat_grid[water & box], lon_grid[water & box]])
    if len(points) == 0:
        return np.full(len(coords), np.nan)
    mean_lat = float(np.deg2rad(coords[:, 0].mean()))
    scale = np.array([111.195, 111.195 * np.cos(mean_lat)])
    tree = cKDTree(points * scale)
    distance, _ = tree.query(coords * scale, k=1)
    return np.asarray(distance, dtype=np.float64)


def michael_spatial(
    payloads: dict[str, dict],
    cases_by_basis: dict[str, list],
    coords: np.ndarray,
    land_surface_path: Path,
) -> dict:
    """Where Hurricane Michael's modelled loss sits, per basis."""
    edges = (25.0, 50.0, 100.0)
    distance = distance_to_coast_km(coords, land_surface_path)
    out: dict[str, dict] = {"distance_bands_km": list(edges)}
    for key, payload in payloads.items():
        case = next(c for c in cases_by_basis[key] if c.storm_id == "AL142018")
        model = EmanuelVulnerability(
            v_thresh_kt=payload["v_thresh_kt"],
            v_half_kt=payload["params"]["v_half_kt"],
            v_half_bounds=(payload["params"]["v_half_kt"] - 1.0, 300.0),
            intensity_basis=payload["basis"],
        )
        losses = np.asarray(model.damage_ratio(case.intensity), dtype=np.float64) * case.tiv
        entry = coastal_split(losses, distance, edges)
        entry["modelled_loss_usd"] = float(losses.sum())
        entry["observed_loss_usd"] = float(case.observed_loss)
        entry["max_intensity_kt"] = float(case.intensity.max())
        entry["exposure_weighted_intensity_kt"] = float(
            np.average(case.intensity, weights=case.tiv)
        )
        out[key] = entry
        print(f"  Michael {key:<15} ${entry['modelled_loss_usd'] / 1e9:5.2f} B, "
              f"loss-weighted distance to coast {entry['mean_distance_km']:5.1f} km, "
              f"share within 25 km {entry['0-25 km']:.0%}")  # fmt: skip
    return out


#: Colour of each wind basis, resolved from the active palette at draw time.
BASIS_COLOUR_KEYS: dict[str, str] = {
    "marine": "muted",
    "land_sustained": "accent",
    "land_gust": "accent_orange",
}
#: Short name of each basis, used as a series label.
BASIS_SHORT: dict[str, str] = {
    "marine": "Marine 1-min",
    "land_sustained": "Land 1-min",
    "land_gust": "Land 3-s gust",
}


def model_from_payload(payload: dict) -> EmanuelVulnerability:
    """Rebuild the fitted damage curve of one basis from its payload."""
    v_half = float(payload["params"]["v_half_kt"])
    return EmanuelVulnerability(
        v_thresh_kt=float(payload["v_thresh_kt"]),
        v_half_kt=v_half,
        v_half_slope=float(payload["params"].get("v_half_slope", 0.0)),
        # The lower clip bound must sit well below the fitted value: the figures
        # draw the bootstrap and published bands with ``with_params``, which keeps
        # these bounds, and a bound just under ``v_half`` would clip every lower
        # ``v_half`` up to it (the band's upper edge would collapse onto the curve).
        v_half_bounds=(min(100.0, v_half - 1.0), 300.0),
        intensity_basis=payload["basis"],
    )


def result_from_payload(payload: dict) -> CalibrationResult:
    """Rebuild a :class:`CalibrationResult` from a payload, without refitting."""
    from natcat.calibration.calibrator import CalibrationResult

    model = model_from_payload(payload)
    initial = model.with_params(**payload["initial_params"])
    return CalibrationResult(
        model=model,
        initial_model=initial,
        params=dict(payload["params"]),
        initial_params=dict(payload["initial_params"]),
        objective=math.log10(payload["typical_factor_error"]) ** 2,
        initial_objective=math.log10(payload["typical_factor_error_initial"]) ** 2,
        table=pd.DataFrame(payload["storms"]),
        n_evaluations=0,
        method="reloaded",
        message="rebuilt from docs/assets/data/calibration_result.json",
    )


def save_figure(draw, path: Path, theme: str = "both") -> None:
    """Draw a figure in each requested theme and save it; nothing is fitted here.

    ``theme="both"`` writes ``<name>.png`` (light) and ``<name>_dark.png``
    (dark), transparent; ``"light"``/``"dark"`` write only that variant and
    ``"default"`` draws in the package default theme.
    """
    if theme == "default":
        from natcat.plotting.style import figure_theme

        fig = draw()
        written = [plotting.save(fig, plotting.themed_path(path, figure_theme(fig)))]
    else:
        themes = ("light", "dark") if theme == "both" else (theme,)
        written = plotting.save_themes(draw, path, themes)
    for out in written:
        log.info("Wrote %s", out)


def plot_land_figure(
    payloads: dict[str, dict],
    path: Path,
    *,
    theme: str = "both",
    normalisation: str | None = None,
    reference_year: int | None = None,
) -> None:
    """Four-panel comparison of the bases: curves, per-storm ratios, sweep, Michael.

    Panel letters **a**-**d**, one header over the figure, and one colour per
    wind basis in every panel (the key is in panel **a**).
    """
    from matplotlib.lines import Line2D
    from matplotlib.ticker import MultipleLocator, NullLocator

    from natcat.plotting.calibration import _journal_axes, _stat_table

    def draw():
        import matplotlib.pyplot as plt

        ink, muted = PALETTE["ink"], PALETTE["muted"]
        # No layout engine: the header and the panel labels overhang their axes,
        # and a layout engine would shrink the panels to fit them.
        fig, axes = plt.subplots(2, 2, figsize=(10.6, 8.2))
        fig.subplots_adjust(
            left=0.072, right=0.985, top=0.865, bottom=0.075, wspace=0.24, hspace=0.40
        )
        colours = {k: PALETTE[v] for k, v in BASIS_COLOUR_KEYS.items()}
        short = BASIS_SHORT
        for ax in axes.ravel():
            _journal_axes(ax)

        # -- a: the fitted damage curve per basis -----------------------------
        ax = axes[0, 0]
        winds = np.linspace(20.0, 220.0, 401)
        handles = []
        for key, payload in payloads.items():
            model = model_from_payload(payload)
            ax.plot(winds, model.damage_ratio(winds), color=colours[key], lw=1.8, zorder=4)
            # The onset rule stops below the key, so it never runs through its text.
            ax.axvline(payload["v_thresh_kt"], ymax=0.9 / 1.42, color=colours[key], lw=0.8,
                       ls=(0, (1.5, 2)), zorder=2)  # fmt: skip
            low, high = payload.get("v_half_bootstrap_90_kt") or (np.nan, np.nan)
            interval = f" ({low:.0f}\u2013{high:.0f})" if np.isfinite(low) else ""
            handles.append(
                Line2D([], [], color=colours[key], lw=1.8,
                       label=rf"{short[key]}: $v_{{\mathrm{{thresh}}}}$ "
                             f"{payload['v_thresh_kt']:.0f} kt, "
                             rf"$v_{{\mathrm{{half}}}}$ {payload['params']['v_half_kt']:.0f} kt"
                             f"{interval}")
            )  # fmt: skip
        if "land_gust" in payloads:  # only the gust curve is on the same wind as Hazus
            gusts = np.array(sorted(HAZUS_RESIDENTIAL_MDR_BY_GUST_KT))
            ax.scatter(gusts, [HAZUS_RESIDENTIAL_MDR_BY_GUST_KT[g] for g in gusts], s=26,
                       marker="D", facecolor="none", edgecolor=colours["land_gust"],
                       linewidth=1.1, zorder=5)  # fmt: skip
            handles.append(
                Line2D([], [], color=colours["land_gust"], lw=0, marker="D", ms=5,
                       markerfacecolor="none", markeredgewidth=1.1,
                       label="Hazus WSF1, open terrain, on the gust axis (comparison only)")
            )  # fmt: skip
        handles.append(
            Line2D([], [], color=muted, lw=0.8, ls=(0, (1.5, 2)),
                   label=r"$v_{\mathrm{thresh}}$ of each basis (fixed a priori)")
        )  # fmt: skip
        ax.set_xlim(20, 220)
        ax.set_ylim(0, 1.42)  # headroom for the key, above the saturation of every curve
        ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
        ax.yaxis.set_minor_locator(NullLocator())
        ax.xaxis.set_minor_locator(MultipleLocator(10))
        ax.set_xlabel("Wind speed on each curve's own basis (kt)")
        ax.set_ylabel("Mean damage ratio (–)")
        ax.legend(
            handles=handles, loc="upper left", fontsize=7.2, labelcolor=ink, handlelength=1.8,
            labelspacing=0.42, borderaxespad=0.2,
            title=r"$v_{\mathrm{half}}$: fit (bootstrap 90 %)",
            title_fontsize=7.2, alignment="left",
        )  # fmt: skip
        ax.get_legend().get_title().set_color(muted)
        plotting.add_panel_label(ax, "a", "Calibrated damage curve per wind basis",
                                 x_offset=-34.0)  # fmt: skip

        # -- b: modelled / observed loss of the fitted storms ---------------
        ax = axes[0, 1]
        reference = next(iter(payloads.values()))["storms"]
        names = [row["name"] for row in reference if row["in_fit"]]
        x = np.arange(len(names))
        width = 0.8 / max(len(payloads), 1)
        for i, (key_, payload) in enumerate(payloads.items()):
            ratios = [row["ratio"] for row in payload["storms"] if row["in_fit"]]
            ax.bar(x + (i - (len(payloads) - 1) / 2) * width, ratios, width * 0.88,
                   color=colours[key_], zorder=3)  # fmt: skip
        ax.axhline(1.0, color=ink, lw=0.8, zorder=4)
        ax.set_yscale("log")
        ticks = [0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
        ax.set_yticks(ticks, [f"{t:g}" for t in ticks], minor=False)
        ax.set_yticks([], [], minor=True)
        ax.set_ylim(0.08, 12.0)
        ax.set_xticks(x, names)
        ax.set_xlim(-0.55, len(names) - 0.45)
        ax.tick_params(axis="x", length=0)
        ax.set_xlabel("Fitted storm (wind-driven reported damage)")
        ax.set_ylabel("Modelled / observed loss (–)")
        rows = [("Typical factor error", "in sample \u00b7 LOO")]
        for key_, payload in payloads.items():
            loo = payload.get("leave_one_out_factor_error")
            rows.append(
                (short[key_], f"{payload['typical_factor_error']:.2f}\u00d7 \u00b7 "
                              f"{loo:.2f}\u00d7" if loo else
                              f"{payload['typical_factor_error']:.2f}\u00d7")
            )  # fmt: skip
        _stat_table(ax, rows, x=0.01, y=0.985, fontsize=7.2)
        plotting.add_panel_label(ax, "b", "Loss ratio of the fitted storms", x_offset=-34.0)

        # -- c: sensitivity to the damage onset ------------------------------
        ax = axes[1, 0]
        if not any(payload["v_thresh_sensitivity"] for payload in payloads.values()):
            ax.set_axis_off()
        for key_, payload in payloads.items():
            sweep = payload["v_thresh_sensitivity"]
            if not sweep:
                continue
            thresholds = [row["v_thresh_kt"] for row in sweep]
            ax.plot(thresholds, [row["loo_factor_error"] for row in sweep], color=colours[key_],
                    lw=1.8, marker="o", ms=4.5, markeredgecolor=PALETTE["surface"],
                    markeredgewidth=0.8, zorder=4)  # fmt: skip
            ax.plot(thresholds, [row["factor_error"] for row in sweep], color=colours[key_],
                    lw=1.1, ls=(0, (4, 2.5)), zorder=3)  # fmt: skip
            ax.scatter([payload["v_thresh_kt"]], [payload["leave_one_out_factor_error"]],
                       s=130, facecolor="none", edgecolor=colours[key_], linewidth=1.5,
                       zorder=6)  # fmt: skip
        ax.legend(
            handles=[
                Line2D([], [], color=muted, lw=1.8, marker="o", ms=4.5,
                       markeredgecolor=PALETTE["surface"], label="Leave-one-out"),
                Line2D([], [], color=muted, lw=1.1, ls=(0, (4, 2.5)), label="In sample"),
                Line2D([], [], color=muted, lw=0, marker="o", ms=10, markerfacecolor="none",
                       markeredgewidth=1.5, label=r"Shipped $v_{\mathrm{thresh}}$"),
            ],
            loc="upper left", fontsize=7.2, labelcolor=ink, handlelength=2.0, ncols=3,
            columnspacing=1.4, borderaxespad=0.2,
        )  # fmt: skip
        ax.set_xlabel(r"Damage onset $v_{\mathrm{thresh}}$, fixed a priori (kt)")
        ax.set_ylabel("Typical factor error (×)")
        ax.set_ylim(top=ax.get_ylim()[1] + 0.6)
        ax.xaxis.set_minor_locator(MultipleLocator(1))
        plotting.add_panel_label(ax, "c", "Factor error against the damage onset",
                                 x_offset=-34.0)  # fmt: skip

        # -- d: Michael, loss by distance to open water ----------------------
        ax = axes[1, 1]
        spatial = payloads[next(iter(payloads))].get("_michael")
        if spatial:
            bands = ["0-25 km", "25-50 km", "50-100 km", ">100 km"]
            x = np.arange(len(bands))
            for i, key_ in enumerate(payloads):
                shares = [payloads[key_]["_michael"][b] for b in bands]
                ax.bar(x + (i - (len(payloads) - 1) / 2) * width, shares, width * 0.88,
                       color=colours[key_], zorder=3)  # fmt: skip
            ax.set_xticks(x, [b.replace("-", "\u2013") for b in bands])
            ax.set_ylim(0, 1.0)
            ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                          ["0", "20", "40", "60", "80", "100"])  # fmt: skip
            ax.tick_params(axis="x", length=0)
            ax.set_ylabel("Share of Michael's modelled loss (%)")
            ax.set_xlabel("Distance to open water (km)")
            plotting.add_panel_label(ax, "d", "Michael (2018): loss by distance to open water",
                                     x_offset=-34.0)  # fmt: skip
        else:
            ax.set_axis_off()

        basis = (
            f", {normalisation.upper()}-normalised to {reference_year}"
            if normalisation and normalisation != "none" and reference_year
            else ""
        )
        n_fit = len(names)
        add_header(
            axes[0, 0],
            "Calibrated Emanuel damage curve on three wind bases",
            rf"$v_{{\mathrm{{half}}}}$ fitted per basis to {n_fit} wind-driven US landfalls "
            f"(NHC reported damage{basis}); "
            r"$v_{\mathrm{thresh}}$ fixed a priori; LitPop exposure",
            pad=26.0,
            x_offset=-34.0,
        )
        plotting.add_source_note(
            fig,
            "Observed: NHC Tropical Cyclone Reports \u00b7 Exposure: LitPop (CLIMADA) \u00b7 "
            "Hazus 5.1 hurricane model (FEMA)\n"
            f"Land cover: {ESA_WORLDCOVER_ATTRIBUTION}",
        )
        return fig

    save_figure(draw, path, theme)


def render_figures(
    payloads: dict[str, dict],
    *,
    normalisation: str,
    reference_year: int,
    theme: str = "both",
) -> None:
    """Draw and save the three calibration figures. Nothing here fits anything.

    Every input is taken from the per-basis payloads, which are the same
    whether they come from a fresh fit or from ``--figures-only``, so the
    published figures can be redrawn without rerunning the optimiser.
    ``theme="both"`` writes ``<name>.png`` (light) and ``<name>_dark.png`` (dark).
    """
    marine = payloads.get("marine")
    if marine is not None:
        result = result_from_payload(marine)
        n_fit = int(result.table["in_fit"].sum()) if "in_fit" in result.table else len(result.table)
        norm = (
            f"{normalisation.upper()}-normalised to {reference_year}"
            if normalisation != "none"
            else "nominal USD"
        )

        def draw_scatter():
            fig, _ = plotting.plot_calibration(
                result,
                initial_label="Before calibration: CLIMADA default curve",
                title="Modelled against observed loss per US hurricane landfall",
                subtitle=(
                    f"{len(result.table)} landfalls, {n_fit} with wind-driven damage fitted; "
                    f"observed losses {norm}; log scales"
                ),
                loo_factor_error=marine.get("leave_one_out_factor_error"),
                reference_year=reference_year if normalisation != "none" else None,
            )
            plotting.add_source_note(
                fig,
                f"Observed: NHC Tropical Cyclone Reports, {norm} \u00b7 "
                "Exposure: LitPop (CLIMADA)\n"
                "Starting curve: CLIMADA default after Sealy & Strobl (2017)",
            )
            return fig

        save_figure(draw_scatter, FIGURES / "calibration_scatter.png", theme)

        legacy = ValueDependentVulnerability(**CALIBRATED_PARAMS)
        low, high = marine["v_half_bootstrap_90_kt"]

        def draw_curves():
            fig, _ = plotting.plot_damage_functions(
                result.model,
                legacy=legacy,
                interval=(low, high),
                title="Calibrated damage function against published curves",
                subtitle=(
                    rf"Emanuel (2011) form, $v_{{\mathrm{{half}}}}$ fitted to {n_fit} wind-driven "
                    "US landfalls; "
                    "over-water 1-minute sustained wind"
                ),
            )
            plotting.add_source_note(
                fig,
                "Published range: Sealy & Strobl (2017, CLIMADA default), Eberenz et al. (2021) "
                "\u00b7 "
                f"Observed: NHC Tropical Cyclone Reports, {norm}",
            )
            return fig

        save_figure(draw_curves, FIGURES / "calibration_curves.png", theme)
    if len(payloads) > 1:
        plot_land_figure(
            payloads,
            FIGURES / "calibration_land.png",
            theme=theme,
            normalisation=normalisation,
            reference_year=reference_year,
        )


def payloads_from_json(path: Path) -> dict[str, dict]:
    """Per-basis payloads of a previous run, ready for :func:`render_figures`."""
    stored = json.loads(path.read_text())
    payloads = {key: dict(value) for key, value in stored["bases"].items()}
    for key, payload in payloads.items():
        spatial = stored.get("michael_spatial", {}).get(key)
        if spatial is not None:
            payload["_michael"] = spatial
    return payloads


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--inputs", type=Path, default=ROOT / ".cache" / "calibration_inputs_v2.pkl"
    )
    parser.add_argument("--observed", type=Path, default=None, help="Custom observed-loss CSV")
    parser.add_argument("--reference-year", type=int, default=2018)
    parser.add_argument("--normalisation", default="gdp", choices=("gdp", "cpi", "none"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--maxiter", type=int, default=100)
    parser.add_argument("--bootstrap", type=int, default=200, help="Bootstrap resamples")
    parser.add_argument("--no-download", action="store_true")
    parser.add_argument(
        "--bases",
        default="marine,land_sustained,land_gust",
        help="Comma-separated wind bases to fit (marine, land_sustained, land_gust)",
    )
    parser.add_argument("--land-surface", type=Path, default=None, help="SiteCoefficients npz")
    parser.add_argument("--cases-cache", type=Path, default=ROOT / ".cache" / "calibration_cases")
    parser.add_argument("--refresh-cases", action="store_true")
    parser.add_argument("--no-v-thresh-sweep", action="store_true")
    parser.add_argument(
        "--theme",
        choices=("both", "dark", "light", "default"),
        default="both",
        help="Figure theme: 'both' (published: <name>.png light and <name>_dark.png dark), "
        "'dark', 'light', or the package defaults",
    )
    parser.add_argument(
        "--figures-only",
        action="store_true",
        help="Redraw the three figures from docs/assets/data/calibration_result.json; no "
        "footprint, no fit, and the JSON is left untouched",
    )
    parser.add_argument("--result-json", type=Path, default=DATA / "calibration_result.json")
    args = parser.parse_args()

    if args.figures_only:
        log.info("Redrawing figures from %s; nothing is refitted", args.result_json)
        stored = json.loads(args.result_json.read_text())
        render_figures(
            payloads_from_json(args.result_json),
            normalisation=stored["normalisation"],
            reference_year=stored["reference_year"],
            theme=args.theme,
        )
        return

    from natcat.config import get_data_dir

    land_surface_path = args.land_surface or (get_data_dir() / DEFAULT_LAND_SURFACE)
    if not land_surface_path.exists():
        land_surface_path = None
    keys = [key.strip() for key in args.bases.split(",") if key.strip()]
    if land_surface_path is None and keys != ["marine"]:
        log.warning("No land-surface coefficients found; fitting the marine basis only")
        keys = ["marine"]

    observed = normalise_losses(
        load_observed_losses(args.observed),
        reference_year=args.reference_year,
        method=args.normalisation,
    )
    log.info("%d storms in the observed-loss table", len(observed))

    if args.inputs.exists():
        inputs = load_inputs(args.inputs)
        log.info("Loaded %d cached inputs from %s", len(inputs), args.inputs)
    else:
        t0 = time.time()
        inputs = prepare_inputs(observed, download=not args.no_download)
        save_inputs(inputs, args.inputs)
        log.info("Prepared %d inputs in %.0f s (cached to %s)", len(inputs), time.time() - t0,
                 args.inputs)  # fmt: skip
    # targets and drivers may have changed since the cache was written
    targets = dict(zip(observed["storm_id"], observed["observed_loss_ref_usd"], strict=True))
    drivers = dict(zip(observed["storm_id"], observed["damage_driver"], strict=True))
    for item in inputs:
        item.observed_loss = float(targets[item.storm_id])
        item.meta["damage_driver"] = str(drivers[item.storm_id])

    bases = build_bases(keys, land_surface_path)
    cases_by_basis: dict[str, list] = {}
    for basis in bases:
        t0 = time.time()
        cases_by_basis[basis.key] = cached_cases(
            inputs,
            hazard_factory_for(basis.key, land_surface_path),
            path=args.cases_cache / f"cases_{basis.key}.pkl",
            refresh=args.refresh_cases,
            fingerprint=cases_fingerprint(basis.key, land_surface_path),
        )
        log.info("%s footprints ready in %.0f s", basis.key, time.time() - t0)

    payloads: dict[str, dict] = {}
    for basis in bases:
        payloads[basis.key] = fit_basis(
            basis,
            cases_by_basis[basis.key],
            maxiter=args.maxiter,
            seed=args.seed,
            bootstrap=args.bootstrap,
            v_thresh_sweep=not args.no_v_thresh_sweep,
        )
    print("Published v_half for the USA (marine basis):",
          ", ".join(f"{k} {v:.0f} kt" for k, v in LITERATURE_V_HALF_KT.items()))  # fmt: skip

    marine = payloads.get("marine")
    cases = cases_by_basis.get("marine", next(iter(cases_by_basis.values())))
    wind_cases = [c for c in cases if c.meta.get("damage_driver") == "wind"]
    sensitivities = (
        marine_sensitivities(cases, wind_cases, maxiter=args.maxiter, seed=args.seed)
        if marine is not None
        else []
    )

    michael = {}
    if land_surface_path is not None:
        item = next((i for i in inputs if i.storm_id == "AL142018"), None)
        if item is not None:
            coords = item.portfolio[["latitude", "longitude"]].to_numpy(dtype=np.float64)
            michael = michael_spatial(payloads, cases_by_basis, coords, land_surface_path)
            for key in payloads:
                payloads[key]["_michael"] = michael[key]

    render_figures(
        payloads,
        normalisation=args.normalisation,
        reference_year=args.reference_year,
        theme=args.theme,
    )

    DATA.mkdir(parents=True, exist_ok=True)
    clean = {
        key: {k: v for k, v in payload.items() if not k.startswith("_")}
        for key, payload in payloads.items()
    }
    comparison = (
        basis_comparison({k: v for k, v in payloads.items()}, seed=args.seed)
        if len(payloads) > 1
        else {}
    )
    if comparison:
        print("\nIs a land basis distinguishable from the marine basis at n = 7?")
        for key in payloads:
            if key == comparison["reference"]:
                continue
            entry = comparison[key]
            low, high = entry["bootstrap_factor_error_difference_90_ci"]
            print(
                f"  {key:<15} {entry['n_storms_better']}/{comparison['n_storms']} storms better, "
                f"sign test p = {entry['sign_test_p_one_sided']:.2f}; bootstrap "
                f"P(better) = {entry['bootstrap_p_basis_better']:.2f}, factor-error difference "
                f"90 % CI [{low:+.2f}, {high:+.2f}]; "
                f"{entry['largest_contributor_share_of_objective_gain']:.0%} of the objective "
                f"gain is {entry['largest_contributor']}, without which "
                f"{entry['factor_error_excluding_largest_contributor']:.2f}x against "
                f"{entry['factor_error_reference_excluding_largest_contributor']:.2f}x"
            )
        for key, entry in comparison["best_candidate_threshold"].items():
            best = entry["best_in_sample"]
            print(
                f"  {key:<15} best candidate threshold {best['v_thresh_kt']:5.1f} kt -> "
                f"{best['factor_error']:.3f}x in sample, {best['loo_factor_error']:.3f}x "
                f"leave-one-out (shipped {entry['shipped_v_thresh_kt']:g} kt)"
            )

    payload = {
        "reference_year": args.reference_year,
        "normalisation": args.normalisation,
        "n_storms": len(cases),
        "n_storms_fitted": len(wind_cases),
        "hazard": {
            "decay_exponent_intercept": DECAY_EXPONENT_INTERCEPT,
            "decay_exponent_slope": DECAY_EXPONENT_SLOPE,
            "asymmetry_factor": DEFAULT_ASYMMETRY_FACTOR,
            "fitted_to": "NHC wind radii (scripts/calibrate_wind_field.py), not to losses",
            "tracks": "full (truncate_after_hurricane=False)",
        },
        "model": "EmanuelVulnerability",
        "literature_v_half_kt": LITERATURE_V_HALF_KT,
        "sensitivities": sensitivities,
        "land_surface": _relative_to_root(land_surface_path),
        "bases": clean,
        "basis_comparison": comparison,
        "michael_spatial": michael,
    }
    if marine is not None:  # the keys shipped before the land bases existed
        payload.update(
            {
                "fitted_params": marine["fitted_params"],
                "initial_params": marine["initial_params"],
                "params": marine["params"],
                "typical_factor_error_initial": marine["typical_factor_error_initial"],
                "typical_factor_error": marine["typical_factor_error"],
                "leave_one_out_factor_error": marine["leave_one_out_factor_error"],
                "v_half_jackknife_kt": marine["v_half_jackknife_kt"],
                "v_half_bootstrap_90_kt": marine["v_half_bootstrap_90_kt"],
                "mixed_storms_median_share_explained": marine[
                    "mixed_storms_median_share_explained"
                ],
                "storms": marine["storms"],
            }
        )
    (DATA / "calibration_result.json").write_text(json.dumps(payload, indent=2, default=_to_json))
    log.info("Wrote %s", DATA / "calibration_result.json")


def _relative_to_root(path: Path | None) -> str | None:
    """Path relative to the repo root where possible, so the JSON is portable."""
    if path is None:
        return None
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def _to_json(value: object) -> object:
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, pd.DataFrame):
        return value.to_dict(orient="records")
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


if __name__ == "__main__":
    main()
