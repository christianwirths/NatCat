"""Out-of-sample checks on a vulnerability calibration.

With a dozen storms and a handful of parameters, an in-sample error says
little: a flexible curve can always be bent through the points. The two
functions here ask the questions that matter instead. :func:`leave_one_out`
refits with each storm withheld and scores the withheld storm, which is the
error to expect on a storm the calibration never saw. :func:`bootstrap_params`
refits on resampled storm sets, which shows how far the fitted parameters
move when the sample changes.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from ..vulnerability.base import VulnerabilityModel
from .calibrator import _LOSS_FLOOR, Calibrator
from .cases import StormCase

__all__ = ["bootstrap_params", "leave_one_out"]


def leave_one_out(
    cases: Sequence[StormCase],
    model: VulnerabilityModel,
    *,
    param_names: Sequence[str] | None = None,
    bounds: dict[str, tuple[float, float]] | None = None,
    method: str = "global",
    maxiter: int = 100,
    seed: int | None = 0,
) -> pd.DataFrame:
    """Refit with each storm withheld and score it with the refitted model.

    Parameters
    ----------
    cases : sequence of StormCase
        Calibration cases; at least two.
    model : VulnerabilityModel
        Starting model, as for :class:`Calibrator`.
    param_names, bounds, method, maxiter, seed
        Passed to :class:`Calibrator` / :meth:`Calibrator.fit`.

    Returns
    -------
    pandas.DataFrame
        One row per withheld storm: ``storm_id``, ``name``, ``observed``,
        ``modelled`` (by the model fitted without it), ``log_ratio`` and the
        parameters of that fit. ``DataFrame.attrs["factor_error"]`` holds
        ``10**rms(log_ratio)``, comparable to the in-sample typical factor
        error of :class:`~natcat.calibration.CalibrationResult`.

    Raises
    ------
    ValueError
        With fewer than two cases.
    """
    cases = list(cases)
    if len(cases) < 2:
        raise ValueError("leave_one_out needs at least two cases")
    rows = []
    for index, held in enumerate(cases):
        training = cases[:index] + cases[index + 1 :]
        result = Calibrator(training, model, param_names=param_names, bounds=bounds).fit(
            method=method, maxiter=maxiter, seed=seed
        )
        modelled = max(held.loss(result.model), _LOSS_FLOOR)
        rows.append(
            {
                "storm_id": held.storm_id,
                "name": held.name,
                "observed": held.observed_loss,
                "modelled": modelled,
                "log_ratio": float(np.log10(modelled / held.observed_loss)),
                **result.params,
            }
        )
    table = pd.DataFrame(rows)
    table.attrs["factor_error"] = float(10 ** np.sqrt(np.mean(table["log_ratio"] ** 2)))
    return table


def bootstrap_params(
    cases: Sequence[StormCase],
    model: VulnerabilityModel,
    *,
    n_resamples: int = 200,
    param_names: Sequence[str] | None = None,
    bounds: dict[str, tuple[float, float]] | None = None,
    method: str = "global",
    maxiter: int = 60,
    seed: int = 0,
) -> pd.DataFrame:
    """Refit on storm sets resampled with replacement.

    Parameters
    ----------
    cases : sequence of StormCase
        Calibration cases.
    model : VulnerabilityModel
        Starting model, as for :class:`Calibrator`.
    n_resamples : int, default 200
        Number of bootstrap samples.
    param_names, bounds, method, maxiter
        Passed to :class:`Calibrator` / :meth:`Calibrator.fit`.
    seed : int, default 0
        Seed of the resampling and of every fit.

    Returns
    -------
    pandas.DataFrame
        One row per resample, one column per model parameter. Use
        ``table.quantile([0.05, 0.5, 0.95])`` for an interval.
    """
    cases = list(cases)
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n_resamples):
        sample = [cases[i] for i in rng.integers(0, len(cases), len(cases))]
        result = Calibrator(sample, model, param_names=param_names, bounds=bounds).fit(
            method=method, maxiter=maxiter, seed=seed
        )
        rows.append(result.params)
    return pd.DataFrame(rows)
