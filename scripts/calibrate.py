#!/usr/bin/env python
"""Calibrate the damage function against observed US losses (calibration step 2).

Usage::

    python scripts/calibrate.py [--inputs .cache/calibration_inputs_v2.pkl] [--seed 0]
                                [--maxiter 100] [--reference-year 2018]
                                [--normalisation gdp|cpi|none] [--observed path.csv]
                                [--bootstrap 200] [--no-download]
                                [--cases-cache DIR] [--refresh-cases]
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

``v_thresh`` is fixed a priori at the literature value and never fitted; its
influence is reported as a sensitivity sweep.

Writes ``docs/assets/figures/calibration_{scatter,curves}.png``, each also as a
``_dark.png`` variant (``--theme both``, the default), and
``docs/assets/data/calibration_result.json``.
``--figures-only`` redraws the figures from that JSON without fitting.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from natcat import plotting
from natcat.calibration import (
    Calibrator,
    bootstrap_params,
    cached_cases,
    leave_one_out,
    load_inputs,
    load_observed_losses,
    normalise_losses,
    prepare_inputs,
    save_inputs,
)
from natcat.hazards.tropical_cyclone import TropicalCycloneHazard
from natcat.hazards.wind_field import (
    DECAY_EXPONENT_INTERCEPT,
    DECAY_EXPONENT_SLOPE,
    DEFAULT_ASYMMETRY_FACTOR,
)
from natcat.vulnerability import (
    CALIBRATED_PARAMS,
    LITERATURE_V_HALF_KT,
    EmanuelVulnerability,
    ValueDependentVulnerability,
)
from natcat.vulnerability.emanuel import (
    EMANUEL_V_THRESH_CANDIDATES_KT,
    EMANUEL_V_THRESH_KT,
)

if TYPE_CHECKING:
    from natcat.calibration.calibrator import CalibrationResult

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "docs" / "assets" / "figures"
DATA = ROOT / "docs" / "assets" / "data"
FITTED = ("v_half_kt",)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("calibrate")


@dataclass
class Basis:
    """The wind basis the damage curve is fitted on.

    Attributes
    ----------
    key : str
        Short name used on the command line and as a JSON key.
    param_basis : str
        Name of the wind basis written to the JSON.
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


#: The over-water 1-minute sustained wind the hazard produces.
MARINE = Basis(
    key="marine",
    param_basis="marine_1min",
    label="over-water 1-minute sustained wind (10 m)",
    v_thresh_kt=EMANUEL_V_THRESH_KT,
    v_half_bounds=(100.0, 250.0),
)


def starting_model(basis: Basis) -> EmanuelVulnerability:
    """Optimiser starting point: Emanuel's ``v_half`` with the basis's ``v_thresh``."""
    return EmanuelVulnerability(
        v_thresh_kt=basis.v_thresh_kt,
        v_half_kt=float(np.clip(145.2, *basis.v_half_bounds)),
        v_half_bounds=(basis.v_half_bounds[0] - 10.0, 300.0),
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
        for candidate in EMANUEL_V_THRESH_CANDIDATES_KT:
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


def marine_sensitivities(cases: list, wind_cases: list, *, maxiter: int, seed: int) -> list[dict]:
    """The free-parameter sensitivities."""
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
    sensitivities.append({"label": "loss-tuned logistic on the new wind field (not refitted)",
                          "params": legacy.params, "factor_error": factor_error(legacy_objective),
                          "loo_factor_error": None})  # fmt: skip
    for row in sensitivities:
        loo_text = f"{row['loo_factor_error']:.2f}x" if row["loo_factor_error"] else "n/a"
        rounded = {k: round(v, 2) for k, v in row["params"].items()}
        print(f"  sensitivity | {row['label']:<52} in-sample {row['factor_error']:.2f}x, "
              f"leave-one-out {loo_text}, {rounded}")  # fmt: skip
    return sensitivities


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


def render_figures(
    payloads: dict[str, dict],
    *,
    normalisation: str,
    reference_year: int,
    theme: str = "both",
) -> None:
    """Draw and save the calibration figures. Nothing here fits anything.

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


def payloads_from_json(path: Path) -> dict[str, dict]:
    """Per-basis payloads of a previous run, ready for :func:`render_figures`."""
    stored = json.loads(path.read_text())
    return {key: dict(value) for key, value in stored["bases"].items()}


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
        help="Redraw the figures from docs/assets/data/calibration_result.json; no "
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

    t0 = time.time()
    cases = cached_cases(
        inputs,
        TropicalCycloneHazard,
        path=args.cases_cache / "cases_marine.pkl",
        refresh=args.refresh_cases,
        fingerprint="marine_1min|no land surface",  # as in existing caches
    )
    log.info("Footprints ready in %.0f s", time.time() - t0)
    marine = fit_basis(
        MARINE,
        cases,
        maxiter=args.maxiter,
        seed=args.seed,
        bootstrap=args.bootstrap,
        v_thresh_sweep=not args.no_v_thresh_sweep,
    )
    payloads = {MARINE.key: marine}
    print("Published v_half for the USA:",
          ", ".join(f"{k} {v:.0f} kt" for k, v in LITERATURE_V_HALF_KT.items()))  # fmt: skip

    wind_cases = [c for c in cases if c.meta.get("damage_driver") == "wind"]
    sensitivities = marine_sensitivities(
        cases, wind_cases, maxiter=args.maxiter, seed=args.seed
    )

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
        "bases": clean,
    }
    if marine is not None:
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


def _to_json(value: object) -> object:
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, pd.DataFrame):
        return value.to_dict(orient="records")
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


if __name__ == "__main__":
    main()
