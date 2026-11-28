"""Is the edge real? Statistical robustness checks for a backtested strategy.

1. Bootstrap confidence intervals: trade-level expectancy (R) and annual return (monthly block
   bootstrap of portfolio returns).
2. Sharpe ratio and Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014): corrects the Sharpe for
   the number of variants tried, skewness and fat tails -> probability the TRUE Sharpe > 0.
3. Probability of Backtest Overfitting (PBO) via Combinatorially Symmetric Cross-Validation
   (Bailey, Borwein, Lopez de Prado, Zhu 2015) on a matrix of variants' monthly results.
4. Random-entry benchmark: same exits and sizing, entries at random 4h closes.
5. Losing streak probabilities and time-to-recover from drawdowns.

Only numpy/pandas + stdlib (statistics.NormalDist), no scipy needed."""
from __future__ import annotations

import itertools
import math
from statistics import NormalDist

import numpy as np
import pandas as pd

N01 = NormalDist()


# --------------------------------------------------------------------------------------------
# 1. bootstrap
# --------------------------------------------------------------------------------------------
def bootstrap_mean_ci(x: np.ndarray, n: int = 10_000, alpha: float = 0.05, seed: int = 0) -> tuple:
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    means = x[rng.integers(0, len(x), (n, len(x)))].mean(axis=1)
    return float(x.mean()), float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2)), \
        float((means <= 0).mean())


def block_bootstrap_paths(monthly_ret: np.ndarray, n_paths: int = 5000, block: int = 3,
                          length: int | None = None, seed: int = 0) -> np.ndarray:
    """Moving-block bootstrap of monthly returns (fractions). Returns array (n_paths, length)."""
    rng = np.random.default_rng(seed)
    r = np.asarray(monthly_ret, float)
    T = len(r)
    length = length or T
    nb = int(math.ceil(length / block))
    starts = rng.integers(0, T - block + 1, (n_paths, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_paths, -1)[:, :length]
    return r[idx]


def annual_return_ci(monthly_ret: np.ndarray, **kw) -> dict:
    paths = block_bootstrap_paths(monthly_ret, length=12, **kw)
    ann = np.prod(1 + paths, axis=1) - 1
    return {"median_%": np.median(ann) * 100, "ci_low_%": np.quantile(ann, 0.025) * 100,
            "ci_high_%": np.quantile(ann, 0.975) * 100, "P(year<0)": float((ann < 0).mean())}


# --------------------------------------------------------------------------------------------
# 2. Sharpe & Deflated Sharpe
# --------------------------------------------------------------------------------------------
def _moments(r):
    r = np.asarray(r, float)
    m, s = r.mean(), r.std(ddof=1)
    z = (r - m) / s
    return m, s, float((z ** 3).mean()), float((z ** 4).mean())   # skew, (non-excess) kurtosis


def probabilistic_sharpe(r: np.ndarray, sr_benchmark: float = 0.0) -> float:
    """PSR: P(true per-period SR > sr_benchmark) given sample SR, length, skew, kurtosis."""
    m, s, sk, ku = _moments(r)
    sr = m / s
    T = len(r)
    denom = math.sqrt(max(1e-12, 1 - sk * sr + (ku - 1) / 4 * sr ** 2))
    return N01.cdf((sr - sr_benchmark) * math.sqrt(T - 1) / denom)


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """Expected maximum of n_trials Sharpe estimates under the null (true SR = 0)."""
    g = 0.5772156649
    return math.sqrt(var_sr) * ((1 - g) * N01.inv_cdf(1 - 1 / n_trials) + g * N01.inv_cdf(1 - 1 / (n_trials * math.e)))


def deflated_sharpe(r: np.ndarray, n_trials: int, var_sr: float | None = None) -> dict:
    """DSR = PSR with benchmark = expected max SR of n_trials unskilled strategies.
    var_sr: variance of the per-period SR across trials; if None uses the SR estimator variance
    under the null, (1 + 0.5*SR^2 ...) ~ 1/(T-1)."""
    m, s, sk, ku = _moments(r)
    sr = m / s
    T = len(r)
    if var_sr is None:
        var_sr = 1.0 / (T - 1)
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return {"SR_period": sr, "SR_annual": sr * math.sqrt(12), "skew": sk, "kurtosis": ku, "T": T,
            "SR0_period(max of trials)": sr0, "SR0_annual": sr0 * math.sqrt(12),
            "PSR(SR>0)": probabilistic_sharpe(r, 0.0), "DSR": probabilistic_sharpe(r, sr0)}


# --------------------------------------------------------------------------------------------
# 3. PBO via CSCV
# --------------------------------------------------------------------------------------------
def pbo_cscv(M: np.ndarray, S: int = 12, metric=None) -> dict:
    """M: (T periods x K variants) performance matrix. Split rows into S blocks; for every
    combination of S/2 blocks as in-sample, pick the best IS variant and record its relative rank
    out-of-sample. PBO = share of combinations where the IS winner is below the OOS median."""
    if metric is None:
        def metric(x):
            sd = x.std(axis=0, ddof=1)
            sd[sd == 0] = np.nan
            return x.mean(axis=0) / sd
    T, K = M.shape
    blocks = np.array_split(np.arange(T), S)
    logits, oos_of_best, degr = [], [], []
    for comb in itertools.combinations(range(S), S // 2):
        is_idx = np.concatenate([blocks[i] for i in comb])
        oos_idx = np.concatenate([blocks[i] for i in range(S) if i not in comb])
        is_perf, oos_perf = metric(M[is_idx]), metric(M[oos_idx])
        best = int(np.nanargmax(is_perf))
        rank = (pd.Series(oos_perf).rank().iloc[best]) / (K + 1)        # in (0,1)
        logits.append(math.log(rank / (1 - rank)))
        oos_of_best.append(oos_perf[best])
        degr.append((is_perf[best], oos_perf[best]))
    logits = np.array(logits)
    d = np.array(degr)
    return {"combinations": len(logits), "PBO": float((logits <= 0).mean()),
            "median_logit": float(np.median(logits)),
            "P(OOS perf of IS-best <= 0)": float((np.array(oos_of_best) <= 0).mean()),
            "IS->OOS slope": float(np.polyfit(d[:, 0], d[:, 1], 1)[0]) if len(d) > 2 else np.nan}


# --------------------------------------------------------------------------------------------
# 4. fast trade simulator (same exit model as bot.backtest) + random entries
# --------------------------------------------------------------------------------------------
class FastSim:
    """Simulates fixed SL/TP/time-stop trades on 1m arrays, pessimistic like bot.backtest:
    entry at next bar open + slippage; stop first if both levels inside a bar; costs in R."""

    def __init__(self, df1m: pd.DataFrame, fee: float = 0.0005, slip: float = 0.0002):
        self.idx = df1m.index
        self.o, self.h, self.l, self.c = (df1m[k].to_numpy() for k in ("open", "high", "low", "close"))
        self.fee, self.slip = fee, slip

    def trade(self, i: int, s: int, sl: float, tp: float, max_bars: int):
        """Returns (R, exit_index) or None if invalid."""
        n = len(self.o)
        if i + 1 >= n:
            return None
        e = self.o[i + 1] * (1 + self.slip * s)
        if not ((s == 1 and sl < e < tp) or (s == -1 and tp < e < sl)):
            return None
        last = min(n - 1, i + 1 + max_bars)
        hs, ls = self.h[i + 1:last + 1], self.l[i + 1:last + 1]
        if s == 1:
            st, tg = ls <= sl, hs >= tp
        else:
            st, tg = hs >= sl, ls <= tp
        js = np.argmax(st) if st.any() else 10 ** 9
        jt = np.argmax(tg) if tg.any() else 10 ** 9
        if js == 10 ** 9 and jt == 10 ** 9:
            j = last
            x = self.c[last] * (1 - self.slip * s)
        elif js <= jt:
            j = i + 1 + js
            x = (min(sl, self.o[j]) if s == 1 else max(sl, self.o[j])) * (1 - self.slip * s)
        else:
            j = i + 1 + jt
            x = tp * (1 - self.slip * s)
        stop_pct = abs(e - sl) / e
        costs = 2 * self.fee + 2 * self.slip
        gross_pct = s * (x - e) / e
        fee_pct = self.fee * (e + x) / e
        return (gross_pct - fee_pct) / (stop_pct + costs), j


def random_entry_benchmark(sim: FastSim, candidates: np.ndarray, sl_dist: np.ndarray, n_trades: int,
                           long_share: float, tp_r: float, max_bars: int, n_sims: int = 200,
                           seed: int = 0) -> np.ndarray:
    """Random entries at candidate bars (e.g. 4h closes), one position at a time, same stop
    distance model (sl_dist[i] = 2*ATR4h at bar i), same R target and time stop.
    Returns array of mean R per simulation."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n_sims):
        order = np.sort(rng.choice(candidates, size=min(len(candidates), n_trades * 6), replace=False))
        rs, busy_until = [], -1
        for i in order:
            if i <= busy_until or not np.isfinite(sl_dist[i]) or sl_dist[i] <= 0:
                continue
            s = 1 if rng.random() < long_share else -1
            c = sim.c[i]
            res = sim.trade(i, s, c - s * sl_dist[i], c + s * tp_r * sl_dist[i], max_bars)
            if res is None:
                continue
            rs.append(res[0])
            busy_until = res[1]
            if len(rs) >= n_trades:
                break
        out.append(np.mean(rs) if rs else np.nan)
    return np.array(out)


# --------------------------------------------------------------------------------------------
# 5. streaks and recovery
# --------------------------------------------------------------------------------------------
def p_losing_streak(p_loss: float, k: int, n: int) -> float:
    """Exact probability of at least one run of >= k losses in n independent trades (DP)."""
    # state = current run length (0..k-1); absorbing when reaching k
    v = np.zeros(k)
    v[0] = 1.0
    absorbed = 0.0
    for _ in range(n):
        nv = np.zeros(k)
        nv[0] = v.sum() * (1 - p_loss)
        nv[1:] = v[:-1] * p_loss
        absorbed += v[-1] * p_loss
        v = nv
    return absorbed


def max_streak_dist(p_loss: float, n: int, sims: int = 20000, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    losses = rng.random((sims, n)) < p_loss
    best = np.zeros(sims, int)
    cur = np.zeros(sims, int)
    for j in range(n):
        cur = np.where(losses[:, j], cur + 1, 0)
        best = np.maximum(best, cur)
    return {"mean": float(best.mean()), "median": float(np.median(best)), "p95": float(np.quantile(best, 0.95))}


def recovery_stats(paths: np.ndarray) -> dict:
    """paths: (n, T) monthly returns. Longest time under water (months) and max drawdown per path."""
    eq = np.cumprod(1 + paths, axis=1)
    peak = np.maximum.accumulate(eq, axis=1)
    under = eq < peak - 1e-12
    longest = np.zeros(len(paths), int)
    cur = np.zeros(len(paths), int)
    for j in range(paths.shape[1]):
        cur = np.where(under[:, j], cur + 1, 0)
        longest = np.maximum(longest, cur)
    mdd = (eq / peak - 1).min(axis=1)
    return {"longest_underwater_months_median": float(np.median(longest)),
            "longest_underwater_months_p95": float(np.quantile(longest, 0.95)),
            "max_dd_median_%": float(np.median(mdd) * 100), "max_dd_p95_%": float(np.quantile(mdd, 0.05) * 100)}
