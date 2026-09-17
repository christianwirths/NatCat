"""Tests for natcat.vulnerability.uncertainty."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy.stats import beta as beta_dist

from natcat.exposure import Coverage, Portfolio
from natcat.vulnerability import CurveLibrary, LibraryVulnerability, UncertaintyConfig, beta_draw
from natcat.vulnerability.uncertainty import _SD_SAFETY, draw_uniform


@pytest.fixture(scope="module")
def library() -> CurveLibrary:
    """The packaged WTC library."""
    return CurveLibrary.load()


def res_portfolio(n: int = 200) -> Portfolio:
    """A RES portfolio with building and contents value."""
    return Portfolio(
        pd.DataFrame(
            {
                "LocNumber": np.arange(1, n + 1),
                "Latitude": np.full(n, 30.0),
                "Longitude": np.full(n, -85.0),
                "BuildingTIV": np.full(n, 1e6),
                "ContentsTIV": np.full(n, 5e5),
                "OccupancyCode": np.full(n, 1050),
            }
        )
    )


# -- the configuration -----------------------------------------------------
def test_config_defaults():
    config = UncertaintyConfig()
    assert config.enabled is True
    assert config.seed is None
    assert config.cv_override is None


def test_config_is_frozen():
    with pytest.raises(AttributeError):
        UncertaintyConfig().enabled = False  # type: ignore[misc]


def test_draw_uniform_is_reproducible():
    first = draw_uniform(np.random.default_rng(5), 100)
    second = draw_uniform(np.random.default_rng(5), 100)
    np.testing.assert_array_equal(first, second)
    assert first.shape == (100,)
    assert np.all((first >= 0.0) & (first < 1.0))


# -- beta_draw -------------------------------------------------------------
@pytest.mark.parametrize("mdr", [0.05, 0.3, 0.75])
def test_beta_draw_preserves_the_mean(mdr: float):
    uniforms = (np.arange(1_000_000) + 0.5) / 1_000_000
    draws = beta_draw(np.full(uniforms.size, mdr), 0.5, uniforms)
    assert float(draws.mean()) == pytest.approx(mdr, rel=1e-2)


def test_beta_draw_is_monotone_in_u():
    uniforms = np.linspace(0.001, 0.999, 500)
    draws = beta_draw(np.full(500, 0.25), 0.6, uniforms)
    assert np.all(np.diff(draws) > 0.0)
    assert np.all((draws >= 0.0) & (draws <= 1.0))


def test_beta_draw_spread_grows_with_cv():
    uniforms = np.linspace(0.001, 0.999, 2000)
    tight = beta_draw(np.full(2000, 0.3), 0.2, uniforms)
    wide = beta_draw(np.full(2000, 0.3), 0.8, uniforms)
    assert float(wide.std()) > float(tight.std())


def test_beta_draw_standard_deviation_follows_cv():
    uniforms = (np.arange(200_000) + 0.5) / 200_000
    draws = beta_draw(np.full(uniforms.size, 0.2), 0.4, uniforms)
    assert float(draws.std()) == pytest.approx(0.4 * 0.2, rel=5e-2)


@pytest.mark.parametrize("mdr", [0.0, 1.0])
def test_beta_draw_returns_degenerate_means_unchanged(mdr: float):
    draws = beta_draw(np.full(5, mdr), 0.5, np.linspace(0.0, 1.0, 5))
    assert draws.tolist() == [mdr] * 5


@pytest.mark.parametrize("cv", [None, 0.0, -0.3, np.nan])
def test_beta_draw_without_a_usable_cv_is_a_no_op(cv):
    mdr = np.array([0.1, 0.4, 0.9])
    np.testing.assert_array_equal(beta_draw(mdr, cv, np.array([0.2, 0.5, 0.8])), mdr)


def test_beta_draw_caps_the_standard_deviation():
    # cv = 10 asks for sd far above the Bernoulli limit; the draw must stay finite.
    draws = beta_draw(np.full(5, 0.5), 10.0, np.linspace(0.01, 0.99, 5))
    assert np.all(np.isfinite(draws))
    assert np.all((draws >= 0.0) & (draws <= 1.0))


def test_the_sd_clamp_keeps_an_ordinary_beta_near_total_damage():
    """Clamping at the Bernoulli limit itself collapses the beta to a coin flip.

    At ``sd = (1 - 1e-6) * sqrt(m (1 - m))`` the concentration ``nu`` is about
    2e-6, both shape parameters with it, and every draw lands on 0 or 1. The
    0.8 clamp keeps ``nu`` at 0.5625 or above, so the sample still looks like a
    damage distribution: the interior is populated and the mean is preserved.
    """
    uniforms = (np.arange(20_000) + 0.5) / 20_000
    mean = 0.9
    draws = beta_draw(np.full(uniforms.size, mean), 2.0, uniforms)
    assert float(draws.mean()) == pytest.approx(mean, rel=1e-2)

    # The requested cv cannot be honoured this close to 1: the effective spread
    # is the clamp, which is exactly what the module docstring promises.
    clamped = _SD_SAFETY * np.sqrt(mean * (1.0 - mean))
    assert 2.0 * mean > clamped, "the test only bites where the clamp binds"
    assert float(draws.std()) == pytest.approx(clamped, rel=5e-2)

    # nu stays O(1), so a fifth of the mass is still in the interior. With the
    # old 1 - 1e-6 clamp nu is ~2e-6 and every draw lands on an end point.
    assert float(np.mean((draws > 0.02) & (draws < 0.98))) > 0.15
    degenerate = beta_dist.ppf(uniforms, mean * 2e-6, (1.0 - mean) * 2e-6)
    assert float(np.mean((degenerate > 0.02) & (degenerate < 0.98))) < 0.01


def test_beta_draw_respects_an_upper_asymptote():
    """A curve that saturates at `scale` must not be pushed past it by sampling."""
    uniforms = (np.arange(50_000) + 0.5) / 50_000
    mean = 0.4
    draws = beta_draw(np.full(uniforms.size, mean), 0.6, uniforms, upper=0.75)
    assert np.all(draws <= 0.75)
    assert float(draws.max()) > 0.6, "the upper tail must still be reachable"
    assert float(draws.mean()) == pytest.approx(mean, rel=1e-2)
    assert float(draws.std()) == pytest.approx(0.6 * mean, rel=5e-2)


def test_an_upper_of_one_is_the_old_behaviour():
    uniforms = np.linspace(0.01, 0.99, 100)
    np.testing.assert_array_equal(
        beta_draw(np.full(100, 0.3), 0.5, uniforms),
        beta_draw(np.full(100, 0.3), 0.5, uniforms, upper=1.0),
    )


def test_beta_draw_leaves_a_mean_at_its_asymptote_alone():
    draws = beta_draw(np.full(3, 0.75), 0.5, np.array([0.1, 0.5, 0.9]), upper=0.75)
    assert draws.tolist() == [0.75, 0.75, 0.75]


def test_beta_draw_accepts_a_per_location_upper():
    uniforms = np.full(2, 0.99)
    draws = beta_draw(np.full(2, 0.3), 0.7, uniforms, upper=np.array([0.5, 1.0]))
    assert draws[0] <= 0.5
    assert draws[1] > draws[0]


def test_beta_draw_broadcasts_a_scalar_mean():
    draws = beta_draw(0.3, 0.5, np.array([0.1, 0.9]))
    assert draws.shape == (2,)
    assert draws[0] < 0.3 < draws[1]


def test_beta_draw_leaves_non_finite_uniforms_at_the_mean():
    draws = beta_draw(np.array([0.4, 0.4]), 0.5, np.array([np.nan, 0.5]))
    assert draws[0] == pytest.approx(0.4)
    assert draws[1] != pytest.approx(0.4)


# -- inside LibraryVulnerability -------------------------------------------
def test_uniform_is_ignored_without_a_config(library: CurveLibrary):
    model = LibraryVulnerability(library)
    portfolio = res_portfolio(10)
    winds = np.full(10, 110.0)
    uniforms = np.linspace(0.05, 0.95, 10)
    np.testing.assert_array_equal(
        model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING, uniform=uniforms),
        model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING),
    )


def test_disabled_config_is_deterministic(library: CurveLibrary):
    model = LibraryVulnerability(library, uncertainty=UncertaintyConfig(enabled=False))
    portfolio = res_portfolio(10)
    winds = np.full(10, 110.0)
    np.testing.assert_array_equal(
        model.coverage_damage_ratio(
            winds, portfolio, Coverage.BUILDING, uniform=np.linspace(0.05, 0.95, 10)
        ),
        model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING),
    )


def test_sampling_preserves_the_portfolio_mean(library: CurveLibrary):
    model = LibraryVulnerability(library, uncertainty=UncertaintyConfig())
    n = 200_000
    portfolio = res_portfolio(1)
    winds = np.full(1, 110.0)
    mean = float(model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING)[0])

    big = res_portfolio(n)
    uniforms = (np.arange(n) + 0.5) / n
    draws = model.coverage_damage_ratio(np.full(n, 110.0), big, Coverage.BUILDING, uniform=uniforms)
    assert float(draws.mean()) == pytest.approx(mean, rel=1e-2)


def test_shared_uniform_moves_coverages_together(library: CurveLibrary):
    model = LibraryVulnerability(library, uncertainty=UncertaintyConfig())
    portfolio = res_portfolio(500)
    winds = np.full(500, 110.0)
    uniforms = draw_uniform(np.random.default_rng(4), 500)

    building = model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING, uniform=uniforms)
    contents = model.coverage_damage_ratio(winds, portfolio, Coverage.CONTENTS, uniform=uniforms)

    # Both coverages are monotone transforms of the same uniform, so sorting the
    # locations by u sorts both damage ratios: a bad draw hits building and
    # contents together, which is what makes a site-level deductible bite.
    order = np.argsort(uniforms)
    assert np.all(np.diff(building[order]) >= 0.0)
    assert np.all(np.diff(contents[order]) >= 0.0)
    assert float(np.corrcoef(building, contents)[0, 1]) > 0.95


def test_independent_uniforms_decorrelate_locations(library: CurveLibrary):
    model = LibraryVulnerability(library, uncertainty=UncertaintyConfig())
    portfolio = res_portfolio(1000)
    winds = np.full(1000, 110.0)
    first = model.coverage_damage_ratio(
        winds, portfolio, Coverage.BUILDING, uniform=draw_uniform(np.random.default_rng(1), 1000)
    )
    second = model.coverage_damage_ratio(
        winds, portfolio, Coverage.BUILDING, uniform=draw_uniform(np.random.default_rng(2), 1000)
    )
    assert abs(float(np.corrcoef(first, second)[0, 1])) < 0.2


def test_cv_override_widens_the_spread(library: CurveLibrary):
    portfolio = res_portfolio(2000)
    # 90 kt keeps the MDR well below the RES asymptote, so the requested cv, not
    # the Bernoulli clamp, is what sets the spread. See the test below.
    winds = np.full(2000, 90.0)
    uniforms = (np.arange(2000) + 0.5) / 2000
    default = LibraryVulnerability(library, uncertainty=UncertaintyConfig())
    wide = LibraryVulnerability(library, uncertainty=UncertaintyConfig(cv_override=0.9))
    spread_default = default.coverage_damage_ratio(
        winds, portfolio, Coverage.BUILDING, uniform=uniforms
    ).std()
    spread_wide = wide.coverage_damage_ratio(
        winds, portfolio, Coverage.BUILDING, uniform=uniforms
    ).std()
    assert float(spread_wide) > float(spread_default)


def test_sampling_never_exceeds_the_curve_asymptote(library: CurveLibrary):
    """A wtc.building.RES draw must stay under `scale`, however extreme the uniform."""
    model = LibraryVulnerability(library, uncertainty=UncertaintyConfig())
    scale = library.get_by_id("wtc.building.RES").params["scale"]
    assert scale < 1.0
    n = 5000
    portfolio = res_portfolio(n)
    uniforms = (np.arange(n) + 0.5) / n
    for wind in (90.0, 110.0, 140.0):
        draws = model.coverage_damage_ratio(
            np.full(n, wind), portfolio, Coverage.BUILDING, uniform=uniforms
        )
        assert np.all(draws <= scale + 1e-12), wind
        mean = float(
            model.coverage_damage_ratio(np.full(1, wind), res_portfolio(1), Coverage.BUILDING)[0]
        )
        assert float(draws.mean()) == pytest.approx(mean, rel=2e-2), wind
