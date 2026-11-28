import numpy as np

from bot.analysis.robustness import (bootstrap_mean_ci, deflated_sharpe, p_losing_streak, pbo_cscv,
                                     probabilistic_sharpe)


def test_bootstrap_ci_contains_mean():
    x = np.random.default_rng(0).normal(0.2, 1, 500)
    m, lo, hi, p0 = bootstrap_mean_ci(x, n=2000)
    assert lo < m < hi and p0 < 0.05


def test_psr_and_dsr():
    rng = np.random.default_rng(1)
    good = rng.normal(0.05, 0.1, 120)
    noise = rng.normal(0.0, 0.1, 120)
    assert probabilistic_sharpe(good) > 0.95
    assert probabilistic_sharpe(noise) < 0.95
    d = deflated_sharpe(good, 150)
    assert d["DSR"] <= d["PSR(SR>0)"]


def test_losing_streak_exact_small_case():
    # P(at least one run of 2 losses in 3 trades) with p=0.5: LLx, xLL -> {LLL, LLW, WLL} = 3/8
    assert abs(p_losing_streak(0.5, 2, 3) - 3 / 8) < 1e-12


def test_pbo_noise_vs_signal():
    rng = np.random.default_rng(2)
    noise = rng.normal(0, 1, (96, 20))
    assert 0.2 < pbo_cscv(noise, S=8)["PBO"] < 0.8
    sig = noise.copy()
    sig[:, 0] += 1.0                      # one truly better variant
    assert pbo_cscv(sig, S=8)["PBO"] < 0.1
