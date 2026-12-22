#!/usr/bin/env python
"""Fit the wind field to observed NHC wind radii. No loss data is involved.

Usage::

    python scripts/calibrate_wind_field.py [--data-dir data/raw] [--years 2004 2020]
                                           [--folds 4] [--seed 0] [--theme both|dark|light]
    python scripts/calibrate_wind_field.py --figures-only   # redraw, no fit, no JSON

Reads the 34/50/64 kt quadrant wind radii of every Atlantic hurricane fix in
the best-track files, fits the intensity-dependent decay exponent and the
motion-asymmetry factor of the natcat wind field to them, and cross-validates
the fit with whole storms held out. This is step 1 of the calibration; step 2,
``scripts/calibrate.py``, fits the vulnerability on the resulting wind field.

Writes ``docs/assets/figures/wind_field_fit.png`` (light) and ``wind_field_fit_dark.png``
(dark), and
``docs/assets/data/wind_field_calibration.json``. The fitted numbers are
shipped as ``DECAY_EXPONENT_INTERCEPT``, ``DECAY_EXPONENT_SLOPE`` and
``DEFAULT_ASYMMETRY_FACTOR`` in ``natcat/hazards/wind_field.py``.

``--figures-only`` redraws the figure from the wind radii and the fit already
in ``wind_field_calibration.json``: no optimiser runs, no cross-validation, and
the JSON is left untouched. Use it when only the figure's design changes.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from natcat import plotting
from natcat.calibration import fit_wind_field, load_wind_radii, model_wind_radii, wind_radii_error
from natcat.calibration.wind_radii import WindFieldFit
from natcat.config import get_raw_data_dir
from natcat.hazards.wind_field import (
    DECAY_EXPONENT_INTERCEPT,
    DECAY_EXPONENT_SLOPE,
    DEFAULT_ASYMMETRY_FACTOR,
)

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "docs" / "assets" / "figures"
DATA = ROOT / "docs" / "assets" / "data"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("calibrate_wind_field")


def render_figure(
    radii, fit: WindFieldFit, *, years: tuple[int, int], path: Path, theme: str = "both"
) -> None:
    """Draw and save the two-panel wind-field figure. No fitting happens here.

    ``theme="both"`` writes ``<name>.png`` (light) and ``<name>_dark.png`` (dark),
    transparent; a single theme writes only its own variant.
    """

    def draw():
        fig, _ = plotting.plot_wind_field_fit(
            radii,
            fit,
            model_label="natcat 0.2, shipped (fit rounded to 2 d.p.)",
            title="Wind-field decay exponent and wind-radius bias by intensity",
            subtitle=(
                f"NHC ATCF 34/50/64-kt quadrant wind radii, North Atlantic hurricanes "
                f"{years[0]}\u2013{years[1]} \u00b7 {fit.n_observations:,} fix-thresholds "
                f"of {fit.n_storms} storms \u00b7 fitted to radii only, no loss data"
            ),
        )
        plotting.add_source_note(
            fig,
            f"Source: NHC ATCF best tracks {years[0]}\u2013{years[1]}, "
            f"{len(radii):,} fix-thresholds of {radii['storm_id'].nunique()} hurricanes",
        )
        return fig

    themes = ("light", "dark") if theme == "both" else (theme,)
    if theme == "default":
        fig = draw()
        from natcat.plotting.style import figure_theme

        written = [plotting.save(fig, plotting.themed_path(path, figure_theme(fig)))]
    else:
        written = plotting.save_themes(draw, path, themes)
    for out in written:
        log.info("Wrote %s", out)


def shipped_fit(fit: WindFieldFit, error: dict | None = None) -> WindFieldFit:
    """The shipped (rounded) wind field, carrying the fit's counts and CV folds.

    The published figure draws this, not the unrounded fit, so its line and its
    per-category bias are those of the wind field the package uses and match
    ``error_shipped`` in ``wind_field_calibration.json`` and the docs table.
    """
    return WindFieldFit(
        intercept=DECAY_EXPONENT_INTERCEPT,
        slope=DECAY_EXPONENT_SLOPE,
        asymmetry_factor=DEFAULT_ASYMMETRY_FACTOR,
        error=error if error is not None else fit.error,
        cv_factor_error=fit.cv_factor_error,
        n_observations=fit.n_observations,
        n_storms=fit.n_storms,
        fold_params=fit.fold_params,
    )


def fit_from_json(path: Path) -> tuple[WindFieldFit, tuple[int, int]]:
    """Rebuild the fitted wind field from a previous run's JSON, without refitting."""
    payload = json.loads(path.read_text())
    fit = WindFieldFit(
        intercept=payload["fitted"]["intercept"],
        slope=payload["fitted"]["slope"],
        asymmetry_factor=payload["fitted"]["asymmetry_factor"],
        error=payload["error_fitted"],
        cv_factor_error=payload["cv_factor_error"],
        n_observations=payload["n_observations"],
        n_storms=payload["n_storms"],
        fold_params=payload.get("fold_params", []),
    )
    return fit, tuple(payload["years"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data-dir", type=Path, default=None, help="Directory of b*.dat files")
    parser.add_argument("--years", type=int, nargs=2, default=(2004, 2020))
    parser.add_argument("--folds", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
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
        help="Redraw the figure from the wind radii and the existing JSON fit; do not fit "
        "and do not rewrite the JSON",
    )
    parser.add_argument("--out-figure", type=Path, default=FIGURES / "wind_field_fit.png")
    args = parser.parse_args()

    source = args.data_dir or get_raw_data_dir()
    radii = load_wind_radii(source, years=tuple(args.years))
    log.info("%d observed radii rows from %d storms", len(radii), radii["storm_id"].nunique())

    if args.figures_only:
        payload = json.loads((DATA / "wind_field_calibration.json").read_text())
        fit, years = fit_from_json(DATA / "wind_field_calibration.json")
        log.info("Reusing the fit in wind_field_calibration.json; nothing is refitted")
        render_figure(
            radii,
            shipped_fit(fit, payload.get("error_shipped")),
            years=years,
            path=args.out_figure,
            theme=args.theme,
        )
        return

    fit = fit_wind_field(radii, folds=args.folds, seed=args.seed)
    print(fit.summary())

    shipped = wind_radii_error(radii, model_wind_radii(radii))
    legacy = wind_radii_error(
        radii,
        model_wind_radii(radii, exponent=0.5, asymmetry_factor=0.3, vmax_includes_motion=False),
    )
    print(f"Shipped defaults: factor error {shipped['factor_error']:.3f}x, bias by category "
          f"{ {k: round(v, 2) for k, v in shipped['by_category'].items()} }")  # fmt: skip
    print(f"loss-tuned draft: factor error {legacy['factor_error']:.3f}x, bias by category "
          f"{ {k: round(v, 2) for k, v in legacy['by_category'].items()} }")  # fmt: skip

    render_figure(
        radii,
        shipped_fit(fit, shipped),
        years=tuple(args.years),
        path=args.out_figure,
        theme=args.theme,
    )

    DATA.mkdir(parents=True, exist_ok=True)
    payload = {
        "years": list(args.years),
        "n_observations": fit.n_observations,
        "n_storms": fit.n_storms,
        "fitted": {
            "intercept": fit.intercept,
            "slope": fit.slope,
            "asymmetry_factor": fit.asymmetry_factor,
        },
        "shipped": {
            "intercept": DECAY_EXPONENT_INTERCEPT,
            "slope": DECAY_EXPONENT_SLOPE,
            "asymmetry_factor": DEFAULT_ASYMMETRY_FACTOR,
        },
        "cv_factor_error": fit.cv_factor_error,
        "fold_params": fit.fold_params,
        "error_fitted": fit.error,
        "error_shipped": shipped,
        "error_natcat_0_1": legacy,
    }
    (DATA / "wind_field_calibration.json").write_text(json.dumps(payload, indent=2))
    log.info("Wrote %s", DATA / "wind_field_calibration.json")


if __name__ == "__main__":
    main()
