"""Tests for the loss-free wind-field calibration and the out-of-sample validators."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.calibration import (
    StormCase,
    bootstrap_params,
    fit_wind_field,
    leave_one_out,
    load_wind_radii,
    model_wind_radii,
    wind_radii_error,
)
from natcat.vulnerability import EmanuelVulnerability

_LINE = (
    "AL, 14, {time},   , BEST,   0, {lat}N,  850W, {vmax},  950, {ty},  {thr}, NEQ, "
    "{ne:>4}, {se:>4}, {sw:>4}, {nw:>4}, 1010,  200,  20,\n"
)


def _bdeck(tmp_path, fixes):
    text = "".join(_LINE.format(**fix) for fix in fixes)
    path = tmp_path / "bal142018.dat"
    path.write_text(text)
    return path


def _fix(hour, lat, vmax=100, ty="HU", thr=50, radii=(80, 80, 60, 60)):
    ne, se, sw, nw = radii
    return {"time": f"20181010{hour:02d}", "lat": lat, "vmax": vmax, "ty": ty, "thr": thr,
            "ne": ne, "se": se, "sw": sw, "nw": nw}  # fmt: skip


def _synthetic_radii(n=300, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "storm_id": [f"S{i % 30}" for i in range(n)],
            "vmax": rng.uniform(70.0, 150.0, n),
            "rmw": rng.uniform(10.0, 30.0, n),
            "threshold": rng.choice([34.0, 50.0, 64.0], n),
            "translation_speed_kt": rng.uniform(2.0, 25.0, n),
            "heading_deg": rng.uniform(0.0, 360.0, n),
        }
    )


# -- load_wind_radii -----------------------------------------------------------------
def test_load_wind_radii_parses_quadrants_and_motion(tmp_path):
    path = _bdeck(tmp_path, [_fix(0, 280), _fix(6, 290), _fix(12, 300), _fix(18, 310)])
    out = load_wind_radii(path)
    assert len(out) == 4
    assert out[["ne", "se", "sw", "nw"]].iloc[0].tolist() == [80.0, 80.0, 60.0, 60.0]
    assert out["rmw"].eq(20.0).all() and out["longitude"].eq(-85.0).all()
    # one degree of latitude in six hours, due north
    assert out["translation_speed_kt"].to_numpy() == pytest.approx(10.0)
    assert out["heading_deg"].to_numpy() == pytest.approx(0.0)


def test_load_wind_radii_keeps_hurricane_fixes_in_the_year_range(tmp_path):
    fixes = [_fix(0, 280), _fix(6, 290, vmax=50, ty="TS", thr=34), _fix(12, 300), _fix(18, 310)]
    path = _bdeck(tmp_path, fixes)
    assert len(load_wind_radii(path)) == 3
    assert len(load_wind_radii(path, years=(2019, 2020))) == 0
    assert len(load_wind_radii(path, max_latitude=29.5)) == 1  # 28N; the 29N fix is a TS


# -- model_wind_radii ------------------------------------------------------------------
def test_modelled_radius_of_a_stationary_classical_rankine_vortex():
    radii = pd.DataFrame(
        {"vmax": [100.0], "rmw": [20.0], "threshold": [50.0],
         "translation_speed_kt": [0.0], "heading_deg": [0.0]}
    )  # fmt: skip
    out = model_wind_radii(radii, exponent=1.0)
    assert out.shape == (1, 4)
    assert out == pytest.approx(40.0, abs=2.0)  # 20 nm * 100 / 50, on a 2 nm search grid


def test_modelled_radii_are_wider_right_of_track_and_narrower_for_intense_storms():
    base = {"rmw": 20.0, "threshold": 34.0, "translation_speed_kt": 20.0, "heading_deg": 0.0}
    radii = pd.DataFrame([{"vmax": 80.0, **base}, {"vmax": 150.0, **base}])
    out = model_wind_radii(radii)
    ne, se, sw, nw = out[0]
    assert min(ne, se) > max(sw, nw)  # northbound: east is right of track
    flat = model_wind_radii(radii, exponent=0.5)
    assert out[1, 0] < flat[1, 0]  # the intensity-dependent exponent tightens a Category 5


def test_peak_wind_is_not_double_counted():
    radii = pd.DataFrame(
        {"vmax": [70.0], "rmw": [20.0], "threshold": [64.0],
         "translation_speed_kt": [30.0], "heading_deg": [0.0]}
    )  # fmt: skip
    corrected = model_wind_radii(radii, asymmetry_factor=0.4)
    additive = model_wind_radii(radii, asymmetry_factor=0.4, vmax_includes_motion=False)
    assert (corrected <= additive).all() and corrected.max() < additive.max()
    assert corrected[0, 3] == 0.0  # left of track never reaches 64 kt: 58 - 12 sin(...)


# -- fit_wind_field --------------------------------------------------------------------
def test_fit_recovers_the_parameters_that_generated_the_radii():
    radii = _synthetic_radii()
    truth = {"intercept": 0.62, "slope": 0.35, "asymmetry_factor": 0.45}
    observed = model_wind_radii(radii, **truth)
    radii[["ne", "se", "sw", "nw"]] = observed
    fit = fit_wind_field(radii, folds=3)
    assert fit.intercept == pytest.approx(truth["intercept"], abs=0.03)
    assert fit.slope == pytest.approx(truth["slope"], abs=0.06)
    assert fit.asymmetry_factor == pytest.approx(truth["asymmetry_factor"], abs=0.05)
    assert fit.error["factor_error"] < 1.05 and fit.cv_factor_error < 1.08
    assert len(fit.fold_params) == 3 and "cross-validated" in fit.summary()


def test_wind_radii_error_reports_bias_direction():
    radii = _synthetic_radii(n=120)
    radii[["ne", "se", "sw", "nw"]] = model_wind_radii(radii)
    unbiased = wind_radii_error(radii, model_wind_radii(radii))
    wide = wind_radii_error(radii, model_wind_radii(radii, exponent=0.4))
    assert unbiased["bias"] == pytest.approx(1.0) and unbiased["factor_error"] == pytest.approx(1.0)
    assert wide["bias"] > 1.2 and wide["by_category"]["C4"] > wide["by_category"]["C1"]
    assert set(unbiased["by_threshold"]) == {"34", "50", "64"}


def test_fit_wind_field_rejects_empty_input():
    with pytest.raises(ValueError, match="at least one"):
        fit_wind_field(_synthetic_radii(n=0))


def test_shipped_wind_field_is_unbiased_on_michael(michael_path):
    radii = load_wind_radii(michael_path)
    assert len(radii) > 30
    shipped = wind_radii_error(radii, model_wind_radii(radii))
    legacy = wind_radii_error(
        radii,
        model_wind_radii(radii, exponent=0.5, asymmetry_factor=0.3, vmax_includes_motion=False),
    )
    assert shipped["objective"] < legacy["objective"]
    assert 0.8 < shipped["bias"] < legacy["bias"]


# -- leave_one_out / bootstrap_params -----------------------------------------------------
def _cases(v_half=160.0, n=6, noise=0.0, seed=1):
    rng = np.random.default_rng(seed)
    truth = EmanuelVulnerability(v_half_kt=v_half)
    cases = []
    for i in range(n):
        case = StormCase(f"S{i}", f"storm{i}", 1.0, rng.uniform(40.0, 150.0, 300),
                         10 ** rng.uniform(5.0, 8.0, 300))  # fmt: skip
        case.observed_loss = case.loss(truth) * 10 ** rng.normal(0.0, noise)
        cases.append(case)
    return cases


def test_leave_one_out_scores_every_storm_with_a_model_that_never_saw_it():
    cases = _cases()
    table = leave_one_out(cases, EmanuelVulnerability(), param_names=["v_half_kt"], maxiter=30)
    assert table["storm_id"].tolist() == [c.storm_id for c in cases]
    assert table["v_half_kt"].to_numpy() == pytest.approx(160.0, abs=0.5)
    assert table.attrs["factor_error"] == pytest.approx(1.0, abs=0.01)
    with pytest.raises(ValueError, match="at least two"):
        leave_one_out(cases[:1], EmanuelVulnerability())


def test_bootstrap_brackets_the_true_parameter():
    cases = _cases(noise=0.15)
    boot = bootstrap_params(cases, EmanuelVulnerability(), n_resamples=20,
                            param_names=["v_half_kt"], maxiter=20)  # fmt: skip
    assert len(boot) == 20 and list(boot.columns) == list(EmanuelVulnerability().params)
    low, high = boot["v_half_kt"].quantile([0.05, 0.95])
    assert low < 160.0 < high and boot["v_thresh_kt"].eq(50.0).all()
