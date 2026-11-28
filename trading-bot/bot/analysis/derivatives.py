"""Do futures positioning metrics predict BTC returns? (open interest, long/short ratios, taker flow,
funding). Information coefficient (Spearman) of each feature vs forward returns, per year, plus
extreme-quintile spread. Features use only data available at time t."""
from __future__ import annotations

import numpy as np
import pandas as pd


def build_features(df1m: pd.DataFrame, metrics: pd.DataFrame, funding: pd.Series) -> pd.DataFrame:
    px = df1m["close"].resample("1h").last()
    metrics = metrics.replace(0, np.nan)
    m = metrics.resample("1h").last()
    f = pd.DataFrame(index=px.index)
    f["px"] = px
    oi = m["sum_open_interest"]
    f["oi_chg_4h"] = np.log(oi).diff(4)
    f["oi_chg_24h"] = np.log(oi).diff(24)
    f["ret_24h"] = np.log(px).diff(24)
    # OI up while price down = new shorts; OI up & price up = new longs
    f["oi_x_price_24h"] = f["oi_chg_24h"] * np.sign(f["ret_24h"])
    for col, name in (("sum_toptrader_long_short_ratio", "top_ls"), ("count_long_short_ratio", "crowd_ls")):
        x = np.log(m[col])
        f[f"{name}_z"] = (x - x.rolling(24 * 14).mean()) / x.rolling(24 * 14).std()
    tk = np.log(metrics["sum_taker_long_short_vol_ratio"].replace(0, np.nan)).resample("1h").mean()
    f["taker_flow_4h"] = tk.rolling(4).mean()
    fr = funding.resample("1h").last().ffill()
    f["funding"] = fr
    f["funding_z"] = (fr - fr.rolling(24 * 30).mean()) / fr.rolling(24 * 30).std()
    for h in (4, 24, 72):
        f[f"fwd_{h}h"] = np.log(px.shift(-h) / px)
    return f.replace([np.inf, -np.inf], np.nan).dropna(subset=["oi_chg_4h"])


FEATURES = ["oi_chg_4h", "oi_chg_24h", "oi_x_price_24h", "top_ls_z", "crowd_ls_z", "taker_flow_4h",
            "funding", "funding_z", "ret_24h"]


def _spearman(a: pd.Series, b: pd.Series) -> float:
    return a.rank().corr(b.rank())


def ic_table(f: pd.DataFrame, target="fwd_24h") -> pd.DataFrame:
    rows = []
    for feat in FEATURES:
        d = f[[feat, target]].dropna()
        row = {"feature": feat}
        for y, g in d.groupby(d.index.year):
            row[y] = _spearman(g[feat], g[target])
        row["ALL"] = _spearman(d[feat], d[target])
        q = pd.qcut(d[feat], 5, labels=False, duplicates="drop")
        row["Q5-Q1_bps"] = (d[target][q == q.max()].mean() - d[target][q == 0].mean()) * 1e4
        rows.append(row)
    return pd.DataFrame(rows).set_index("feature")
