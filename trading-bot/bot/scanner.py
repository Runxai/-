"""Which futures pairs are worth trading?

offline_scan: downloads archive data for several symbols, measures volatility/liquidity and runs the
             same backtest on each -> table of expectancy per symbol.
live_scan:    (needs Binance API reachable) ranks all USDT-M perpetuals by 24h volume, volatility,
             spread and funding right now."""
from __future__ import annotations

from copy import deepcopy

import numpy as np
import pandas as pd

from .backtest import run_backtest
from .data import download_klines
from .research import _apply

DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]


def offline_scan(cfg: dict, symbols=None, start="2026-01-01", strategy="breakout", combo=None,
                 cache_dir="data") -> pd.DataFrame:
    rows = []
    for sym in symbols or DEFAULT_SYMBOLS:
        df = download_klines(sym, "1m", start, cache_dir=cache_dir)
        d = df.resample("1D").agg({"high": "max", "low": "min", "close": "last", "volume": "sum"})
        c = _apply(cfg, strategy, combo or {})
        c["risk"]["min_notional"] = 5.0       # alts have smaller min notional
        st = run_backtest(df, c, verbose=False).stats
        rows.append({
            "symbol": sym,
            "avg_daily_range_%": ((d.high - d.low) / d.close).mean() * 100,
            "avg_1m_range_%": ((df.high - df.low) / df.close).mean() * 100,
            "avg_daily_quote_vol_$M": (d.volume * d.close).mean() / 1e6,
            "trades": st["trades"], "win_rate": st.get("win_rate", np.nan),
            "expectancy_R": st.get("expectancy_r", np.nan), "profit_factor": st.get("profit_factor", np.nan),
        })
    return pd.DataFrame(rows).sort_values("expectancy_R", ascending=False)


def live_scan(top: int = 20) -> pd.DataFrame:
    import ccxt
    ex = ccxt.binanceusdm({"enableRateLimit": True})
    ex.load_markets()
    tick = ex.fetch_tickers()
    fund = {}
    try:
        for r in ex.fetch_funding_rates().values():
            fund[r["symbol"]] = r.get("fundingRate")
    except Exception:
        pass
    rows = []
    for sym, t in tick.items():
        m = ex.markets.get(sym)
        if not m or not m.get("swap") or m.get("quote") != "USDT" or not t.get("quoteVolume"):
            continue
        bid, ask, last = t.get("bid"), t.get("ask"), t.get("last")
        rows.append({
            "symbol": sym, "quote_vol_24h_$M": t["quoteVolume"] / 1e6,
            "range_24h_%": (t["high"] - t["low"]) / last * 100 if last and t.get("high") else np.nan,
            "spread_bps": (ask - bid) / last * 1e4 if bid and ask and last else np.nan,
            "funding_%": (fund.get(sym) or 0) * 100,
            "max_leverage": (m.get("limits", {}).get("leverage", {}) or {}).get("max"),
        })
    df = pd.DataFrame(rows).sort_values("quote_vol_24h_$M", ascending=False).head(top)
    # "tradeability": liquid + volatile enough to beat fees + tight spread
    df["score"] = (np.log10(df["quote_vol_24h_$M"]) * 2 + df["range_24h_%"].clip(upper=15) / 3
                   - df["spread_bps"].fillna(10) / 2)
    return df.sort_values("score", ascending=False)
