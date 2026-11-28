"""Channel ("tunnel") pullback: in a rising regression channel with up-structure, buy near the lower
band; target the mid/upper line; stop below the channel. Mirror for falling channels."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta
from ..analysis.structure import regression_channel, structure_state

NAME = "channel"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    tf = p.get("tf", "4h")
    hb = ta.resample(df, tf)
    ch = regression_channel(hb["close"], p["length"], p["k"])
    st = structure_state(hb, p.get("swing_n", 3), p.get("swings", 2))
    up = (ch["slope_pct"] > p["min_slope"]) & (st >= 0) & (ch["pos"] < -p["entry_pos"])
    dn = (ch["slope_pct"] < -p["min_slope"]) & (st <= 0) & (ch["pos"] > p["entry_pos"])
    raw = pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index)
    band = (ch["upper"] - ch["lower"]) / 2          # = k*sigma in price terms (approx.)
    sl_dist = band * p["sl_band"]
    tp_px = ch["mid"] + (ch["upper"] - ch["mid"]) * p["tp_to"] * np.sign(raw)
    side = ta.align_htf(raw, tf, df.index).fillna(0)
    # fire only on the 1m bar where the HTF bar closes
    closes = pd.Series(False, index=df.index)
    closes.loc[closes.index.isin(hb.index + pd.Timedelta(tf) - pd.Timedelta("1min"))] = True
    side = side.where(closes, 0).astype(int)
    sl_d = ta.align_htf(sl_dist, tf, df.index)
    tp = ta.align_htf(tp_px, tf, df.index)
    c = df["close"]
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = np.where(side == 1, c - sl_d, c + sl_d)
    out["tp"] = tp
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    return out
