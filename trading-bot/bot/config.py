"""Configuration loading. YAML file + environment variables for secrets."""
from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path

import yaml

DEFAULTS: dict = {
    "mode": "paper",            # paper | testnet | live
    "symbol": "BTC/USDT:USDT",
    "symbols": [],              # several symbols in parallel, e.g. ["BTC/USDT:USDT", "ETH/USDT:USDT"]
    "symbol_overrides": {},     # per-symbol parameter overrides, e.g. {"ETH/USDT:USDT": {"breakout": {...}}}
    "symbols_scan": [],         # empty = top by volume
    "loop_seconds": 5,          # how often the live loop wakes up
    "history_minutes": 20000,   # minimum; the live loop raises it to what the strategies need (~55 days)
    "strategies": ["breakout"],  # only approach with positive (small!) edge in tests, see docs/RESEARCH.md

    "risk": {
        "risk_per_trade": 0.02,      # 2% of equity lost if stop is hit
        "max_leverage": 20,          # hard cap
        "margin_mode": "isolated",
        "daily_loss_limit": 0.06,    # stop trading for the day after -6%
        "max_drawdown": 0.35,        # kill switch from equity peak
        "max_trades_per_day": 4,
        "max_consecutive_losses": 3, # then cooldown
        "max_open_positions": 4,     # across all symbols
        "max_same_direction": 3,     # e.g. max 3 longs at once (alts move together)
        "max_total_risk": 0.08,      # sum of open risk <= 8% of equity
        "cooldown_minutes": 120,
        "min_rr": 1.2,               # minimum reward:risk after fees
        "liq_buffer": 2.0,           # liquidation must be >= 2x farther than stop
        "taker_fee": 0.0005,         # Binance USDT-M default taker 0.05%
        "slippage": 0.0002,
        "min_notional": 100.0,       # BTCUSDT perp min notional
        "stop_mode": "touch",        # touch = classic stop; close = exit only on 1m CLOSE beyond
                                     # stop, with a hard exchange stop `hard_stop_mult` farther away
        "hard_stop_mult": 1.5,
    },

    "regime": {
        "htf": ["5min", "15min", "1h", "4h"],
        "weights": [1, 1, 1.5, 2],
        "ema_fast": 20,
        "ema_slow": 50,
        "min_trend_score": 0.5,      # |score| in [0,1]; below => no trend trades
        "atr_pct_min": 0.0006,       # 1m ATR% too small => fees eat everything
        "atr_pct_max": 0.012,        # chaos filter
    },

    "trend_pullback": {
        "rsi_len": 7,
        "rsi_low": 30,
        "rsi_high": 70,
        "atr_len": 14,
        "sl_atr": 1.5,
        "tp_r": 2.0,
        "max_bars": 60,
    },

    "flush_reversal": {
        "atr_len": 30,
        "move_atr": 3.0,             # candle range >= 3x ATR
        "min_move_pct": 0.004,       # and >= 0.4% of price
        "vol_z": 3.0,                # volume z-score
        "retrace": 0.35,             # target: 35% retracement of the flush
        "sl_atr": 0.8,               # stop beyond flush extreme
        "max_bars": 20,
        "block_against_trend": 0.8,  # do not fade if |htf score| >= this in flush dir
        "mode": "fade",              # fade | follow
        "follow_tp": 1.0,
    },

    "breakout": {
        "tf": "4h",
        "lookback": 20,
        "min_score": 0.0,
        "sl_atr": 2.0,
        "tp_r": 3.0,
        "max_bars": 20000,           # ~14 days in 1m bars
        # optional confirmation filters (see strategies/breakout.py::apply_filters)
        "structure_filter": None,    # None | "strict" | "not_against"
        "structure_tf": "1D",
        "swings": 2,
        "channel_filter": True,      # only in the direction of the 1D regression channel (+ every year 2020-26)
        "positioning_z": 1.0,        # funding filter: no longs if funding z>=1, no shorts if z<=-1
                                     # (active only where a funding_z column exists: BTC, see bot/funding.py)
        "hours": None,               # e.g. [7,8,...,20] UTC
    },

    "sweep": {
        "tf": "15min",
        "swing_n": 5,
        "max_depth_atr": 1.0,        # sweep must be shallow (a stop run, not a breakdown)
        "vol_z": 1.5,
        "sl_atr": 0.3,
        "tp_r": 2.0,
        "max_bars": 720,
        "with_trend": False,
    },

    "ensemble": {                    # Donchian ensemble (Zarattini et al. 2025), exit on signal
        "tf": "4h", "lookbacks": [10, 20, 40, 80, 160], "thr": 0.6,
        "exit_mode": "signal", "exit_level": 0.0, "sl_atr": 2.0, "max_bars": 10**7,
        "funding_filter_z": 1.0,     # same funding filter as breakout (needs funding_z column)
    },

    # symbols whose funding history is attached as `funding_z` (live: fetched from Binance)
    "funding_filter": {"enabled": True, "symbols": ["BTC/USDT:USDT", "BTC/USDC:USDC"]},

    "rsi2": {                        # second strategy: buy dips / sell rips in the 4h trend
        "tf": "4h", "sl_atr": 2.0, "tp_r": 3.0, "max_bars": 20000,
    },

    "zoo": {"kind": "ichimoku", "tf": "4h"},  # research: popular indicators, see strategies/zoo.py

    "levels": {                      # horizontal S/R + trendlines (see bot/analysis/levels.py)
        "mode": "tl_break",          # bounce | tl_break | breakout_filter
        "tf": "4h", "tol": 0.004, "min_str": 12.0,
        "source": "horizontal", "with_trend": True,
        "sl_atr": 0.5, "tp_r": 3.0, "tl_tf": "4h", "max_bars": 20000,
        "breakout": {"tf": "4h", "lookback": 20, "sl_atr": 2.0, "tp_r": 3.0, "min_score": 0.0,
                     "max_bars": 20000, "channel_filter": True},
        "room_r": 1.5, "level_stop": False,
    },

    "channel": {
        "tf": "4h",
        "length": 100,
        "k": 2.0,
        "min_slope": 0.02,           # % per HTF bar
        "entry_pos": 0.7,            # enter when price is in the outer 30% of the channel
        "sl_band": 0.8,
        "tp_to": 0.0,                # 0 = target channel mid line, 1 = opposite band
        "max_bars": 10080,
    },

    # optional exit modes (bot/exits.py): {"trail_atr_k": 3, "use_target": False} | {"breakeven_r": 1.0}
    # | {"partial_r": 2.0, "partial_frac": 0.5, "trail_atr_k": 3}. Tested 2020-26: none beat the fixed
    # 3R target in every period -> keep empty. Backtest only (live uses fixed SL/TP).
    "exits": {},

    # aggressive sleeve (bot/sleeve.py): extra size on the same tested signals, house-money banking
    "sleeve": {"enabled": False, "base": 100.0, "risk": 0.05, "bank_at": 2.0, "bank_share": 0.5,
               "refill_below": 0.3, "max_refills": 2, "strategies": [],
               "only": False,       # True = the whole account trades as the turbo sleeve (small test)
               # market traffic light (bot/regime_gate.py): sleeve adds size only when GREEN (calm)
               "gate": {"enabled": True, "max_vol_rank": 0.33, "max_move30": 0.15, "window": 1500}},

    "events_file": "events.yaml",    # macro events (UTC) -> no new entries around them
    "event_blackout_min": [30, 60],  # minutes before / after

    "telegram": {"enabled": False},
    "state_dir": "state",
    "log_dir": "logs",
}


def _merge(base: dict, override: dict) -> dict:
    out = deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | None = None) -> dict:
    cfg = deepcopy(DEFAULTS)
    if path and Path(path).exists():
        with open(path, "r", encoding="utf-8") as f:
            cfg = _merge(cfg, yaml.safe_load(f) or {})
    cfg["api_key"] = os.getenv("BINANCE_API_KEY", "")
    cfg["api_secret"] = os.getenv("BINANCE_API_SECRET", "")
    cfg["telegram"]["token"] = os.getenv("TELEGRAM_TOKEN", "")
    cfg["telegram"]["chat_id"] = os.getenv("TELEGRAM_CHAT_ID", "")
    return cfg
