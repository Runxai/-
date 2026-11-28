"""Support / resistance levels and trendlines, computed WITHOUT look-ahead.

Horizontal levels
  Confirmed swing highs/lows from several timeframes (1h, 4h, 1D, 1W) are clustered by price.
  strength = sum of timeframe weights of the swings in the cluster (a weekly swing counts more
  than an hourly one). Round numbers (e.g. every $5,000 on BTC) are added as weak levels.
  A swing becomes usable only after it is confirmed (n bars after the pivot).

Trendlines (sloped)
  Lines through confirmed swing lows (support) / swing highs (resistance) in log-price, on a
  "small" timeframe (4h) and a "big" one (1D). A line is valid only if >= min_touches swings lie
  on it (within tol) and no bar CLOSED through it between its first anchor and the moment it was
  formed. After that it is tracked until a close breaks it -> break event.

All per-bar outputs are indexed by the HTF bar label and must be aligned to 1m with
bot.indicators.align_htf (value known when the HTF bar closes)."""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from .. import indicators as ta
from .structure import swing_points

TF_SPEC = {  # timeframe: (fractal n, weight, max age of a swing in days)
    "1h": (5, 1.0, 30),
    "4h": (3, 2.0, 120),
    "1D": (3, 4.0, 730),
    "1W": (2, 8.0, 2000),
}


# --------------------------------------------------------------------------- horizontal levels
def _swing_events(df1m: pd.DataFrame, tfs=TF_SPEC) -> pd.DataFrame:
    """All confirmed swings: confirm_time (when usable), pivot_time, price, weight, kind."""
    rows = []
    for tf, (n, w, age) in tfs.items():
        hb = ta.resample(df1m, tf)
        sh, sl = swing_points(hb, n)
        step = pd.Timedelta(tf)
        for kind, s in (("high", sh), ("low", sl)):
            s = s.dropna()
            # value at index t is known at the CLOSE of bar t  -> confirm_time = t + step
            for t, px in s.items():
                rows.append((t + step, t - n * step, float(px), w, pd.Timedelta(days=age), kind, tf))
    ev = pd.DataFrame(rows, columns=["confirm", "pivot", "price", "weight", "max_age", "kind", "tf"])
    return ev.sort_values("confirm").reset_index(drop=True)


def _cluster(prices: np.ndarray, weights: np.ndarray, tol: float):
    order = np.argsort(prices)
    p, w = prices[order], weights[order]
    out, cp, cw = [], [p[0]], [w[0]]
    for x, y in zip(p[1:], w[1:]):
        if x > np.average(cp, weights=cw) * (1 + tol):
            out.append((float(np.average(cp, weights=cw)), float(sum(cw)), len(cp)))
            cp, cw = [], []
        cp.append(x)
        cw.append(y)
    out.append((float(np.average(cp, weights=cw)), float(sum(cw)), len(cp)))
    return out


def round_levels(price: float) -> tuple[float, list[float]]:
    step = 5 * 10 ** (int(np.floor(np.log10(price))) - 1)   # BTC 90k -> 5000, ETH 3k -> 500
    base = np.floor(price / step) * step
    return step, [base - step, base, base + step, base + 2 * step]


def horizontal_levels(df1m: pd.DataFrame, eval_tf: str = "4h", tol: float = 0.004,
                      round_weight: float = 2.0, tfs=TF_SPEC) -> pd.DataFrame:
    """For every eval_tf bar: nearest resistance above / support below the close and their
    strength. Columns: res_px, res_str, sup_px, sup_str, (strong_*: strength >= 6)."""
    ev = _swing_events(df1m, tfs)
    hb = ta.resample(df1m, eval_tf)
    step = pd.Timedelta(eval_tf)
    conf = ev["confirm"].to_numpy()
    piv, price, wt, age = ev["pivot"].to_numpy(), ev["price"].to_numpy(), ev["weight"].to_numpy(), ev["max_age"].to_numpy()
    out = np.full((len(hb), 6), np.nan)
    closes = hb["close"].to_numpy()
    ends = (hb.index + step).to_numpy()
    k = 0
    for i, (end, c) in enumerate(zip(ends, closes)):
        while k < len(conf) and conf[k] <= end:
            k += 1
        if k == 0:
            continue
        m = (end - piv[:k]) <= age[:k]
        if not m.any():
            continue
        lv = _cluster(price[:k][m], wt[:k][m], tol)
        _, rnd = round_levels(c)
        lv += [(r, round_weight, 0) for r in rnd]
        above = [(p, s) for p, s, _ in lv if p > c * (1 + tol / 2)]
        below = [(p, s) for p, s, _ in lv if p < c * (1 - tol / 2)]
        if above:
            p, s = min(above)
            out[i, 0:2] = p, s
            sa = [x for x in above if x[1] >= 6]
            out[i, 4] = min(sa)[0] if sa else np.nan
        if below:
            p, s = max(below)
            out[i, 2:4] = p, s
            sb = [x for x in below if x[1] >= 6]
            out[i, 5] = max(sb)[0] if sb else np.nan
    return pd.DataFrame(out, index=hb.index,
                        columns=["res_px", "res_str", "sup_px", "sup_str", "strong_res_px", "strong_sup_px"])


def levels_snapshot(df1m: pd.DataFrame, at: pd.Timestamp | None = None, tol: float = 0.004,
                    tfs=TF_SPEC) -> pd.DataFrame:
    """All levels known at time `at` (for charts / reports)."""
    ev = _swing_events(df1m, tfs)
    at = at or df1m.index[-1]
    e = ev[(ev["confirm"] <= at) & ((at - ev["pivot"]) <= ev["max_age"])]
    lv = _cluster(e.price.to_numpy(), e.weight.to_numpy(), tol)
    return pd.DataFrame(lv, columns=["price", "strength", "touches"]).sort_values("price")


# --------------------------------------------------------------------------- trendlines
def trendlines(hb: pd.DataFrame, n: int = 3, lookback_swings: int = 8, min_touches: int = 3,
               tol: float = 0.004, min_span: int = 10) -> pd.DataFrame:
    """Track the most recent valid support and resistance line on hb (HTF bars).

    Returns per bar: sup_line, res_line (line value at that bar, NaN if no active line),
    sup_slope/res_slope (log-price per bar), brk_up (close broke ABOVE active resistance),
    brk_dn (close broke BELOW active support), plus age/touches of active lines."""
    sh, sl = swing_points(hb, n)
    idx = {t: i for i, t in enumerate(hb.index)}
    lc = np.log(hb["close"].to_numpy())
    N = len(hb)
    cols = {k: np.full(N, np.nan) for k in ("sup_line", "res_line", "sup_slope", "res_slope",
                                              "sup_touches", "res_touches")}
    cols["brk_up"] = np.zeros(N)
    cols["brk_dn"] = np.zeros(N)
    # confirmed swings: confirm bar i (value known at close of i), pivot bar i-n
    lows = [(idx[t], idx[t] - n, np.log(v)) for t, v in sl.dropna().items()]
    highs = [(idx[t], idx[t] - n, np.log(v)) for t, v in sh.dropna().items()]
    lows_by_conf = {c: (p, v) for c, p, v in lows}
    highs_by_conf = {c: (p, v) for c, p, v in highs}
    seen_lo, seen_hi = [], []
    sup = res = None  # (a, b, first_pivot, touches) with line(x) = a + b*x

    def fit(points, closes_upto, side):
        """side=+1 support (no close below), -1 resistance (no close above)."""
        best = None
        pts = points[-lookback_swings:]
        for (p1, v1), (p2, v2) in itertools.combinations(pts, 2):
            if p2 - p1 < min_span:
                continue
            b = (v2 - v1) / (p2 - p1)
            a = v1 - b * p1
            touches = sum(abs(v - (a + b * p)) <= tol for p, v in pts if p >= p1)
            if touches < min_touches:
                continue
            xs = np.arange(p1, closes_upto + 1)
            line = a + b * xs
            dev = (lc[p1:closes_upto + 1] - line) * side
            if (dev < -tol).any():
                continue
            key = (p2, touches)  # prefer the most recent second anchor, then more touches
            if best is None or key > best[0]:
                best = (key, (a, b, p1, touches))
        return best[1] if best else None

    for i in range(N):
        if i in lows_by_conf:
            seen_lo.append(lows_by_conf[i])
            new = fit(seen_lo, i, +1)
            if new:
                sup = new
        if i in highs_by_conf:
            seen_hi.append(highs_by_conf[i])
            new = fit(seen_hi, i, -1)
            if new:
                res = new
        if sup:
            a, b, _, t = sup
            v = a + b * i
            if lc[i] < v - tol:
                cols["brk_dn"][i] = 1
                sup = None
            else:
                cols["sup_line"][i], cols["sup_slope"][i], cols["sup_touches"][i] = np.exp(v), b, t
        if res:
            a, b, _, t = res
            v = a + b * i
            if lc[i] > v + tol:
                cols["brk_up"][i] = 1
                res = None
            else:
                cols["res_line"][i], cols["res_slope"][i], cols["res_touches"][i] = np.exp(v), b, t
    return pd.DataFrame(cols, index=hb.index)


def trendline_segments(hb: pd.DataFrame, **kw) -> list[dict]:
    """Line segments (for plotting) of every line that was active at some point."""
    tl = trendlines(hb, **kw)
    segs = []
    for kind in ("sup", "res"):
        s = tl[f"{kind}_line"]
        grp = (s.isna() != s.shift().isna()).cumsum()
        for _, g in s.dropna().groupby(grp[s.notna()]):
            if len(g) >= 2:
                segs.append({"kind": kind, "t0": g.index[0], "p0": g.iloc[0], "t1": g.index[-1], "p1": g.iloc[-1]})
    return segs


# --------------------------------------------------------------------------- chart
def plot_levels(df1m: pd.DataFrame, path: str, days: int = 120, tf: str = "4h", top_levels: int = 14,
                title: str = "BTCUSDT"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    hist = df1m[df1m.index >= df1m.index[-1] - pd.Timedelta(days=days + 400)]
    hb_all = ta.resample(hist, tf)
    hb = hb_all[hb_all.index >= df1m.index[-1] - pd.Timedelta(days=days)]
    lv = levels_snapshot(hist)
    lo, hi = hb["low"].min() * 0.97, hb["high"].max() * 1.03
    lv = lv[(lv.price > lo) & (lv.price < hi)].nlargest(top_levels, "strength")

    fig, ax = plt.subplots(figsize=(16, 8), dpi=110)
    x = np.arange(len(hb))
    w = 0.6
    for xi, (o, h, l, c) in zip(x, hb[["open", "high", "low", "close"]].to_numpy()):
        col = "#26a69a" if c >= o else "#ef5350"
        ax.plot([xi, xi], [l, h], color=col, lw=0.7)
        ax.add_patch(Rectangle((xi - w / 2, min(o, c)), w, max(abs(c - o), 1e-9), color=col))
    smax = lv.strength.max() if len(lv) else 1
    last = hb["close"].iloc[-1]
    for _, r in lv.iterrows():
        col = "#1565c0" if r.price < last else "#c62828"
        ax.axhline(r.price, color=col, lw=0.6 + 2.4 * r.strength / smax, alpha=0.55)
        ax.text(len(hb) + 1, r.price, f"{r.price:,.0f}  s={r.strength:.0f}", va="center", fontsize=8, color=col)
    step, rnd = round_levels(last)
    for r in np.arange(np.floor(lo / step) * step, hi, step):
        ax.axhline(r, color="grey", lw=0.5, ls=":", alpha=0.6)
    for big, (ltf, n) in (("small (4h)", ("4h", 3)), ("big (1D)", ("1D", 3))):
        h2 = ta.resample(hist, ltf)
        for sgm in trendline_segments(h2, n=n):
            if sgm["t1"] < hb.index[0]:
                continue
            # map to the plot's 4h x-axis (extend line to its last active time)
            t0 = max(sgm["t0"], hb.index[0])
            frac = (t0 - sgm["t0"]) / (sgm["t1"] - sgm["t0"]) if sgm["t1"] > sgm["t0"] else 0
            p0 = np.exp(np.log(sgm["p0"]) + frac * (np.log(sgm["p1"]) - np.log(sgm["p0"])))
            x0 = min(hb.index.searchsorted(t0), len(hb) - 1)
            i1 = min(hb.index.searchsorted(sgm["t1"]), len(hb) - 1)
            col = "#1e88e5" if sgm["kind"] == "sup" else "#e53935"
            ax.plot([x0, i1], [p0, sgm["p1"]], color=col, lw=2.2 if "big" in big else 1.2,
                    ls="-" if "big" in big else "--", alpha=0.9)
    ticks = np.linspace(0, len(hb) - 1, 10).astype(int)
    ax.set_xticks(ticks)
    ax.set_xticklabels([hb.index[t].strftime("%Y-%m-%d") for t in ticks], rotation=30, fontsize=8)
    ax.set_xlim(-2, len(hb) + 14)
    ax.set_ylim(lo, hi)
    ax.set_title(f"{title} {tf} — S/R levels (line width = strength: swings 1h/4h/1D/1W weighted 1/2/4/8), "
                 f"trendlines: dashed = 4h, solid = 1D; dotted = round numbers", fontsize=10)
    ax.grid(alpha=0.15)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
