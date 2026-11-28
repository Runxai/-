#!/usr/bin/env python3
"""Command line entry point.

  python main.py download   --symbol BTCUSDT --start 2025-06-01
  python main.py backtest   --symbol BTCUSDT --start 2025-06-01 --strategies breakout
  python main.py research   --strategy breakout --split 2026-05-01
  python main.py compare    --start 2020-01-01  # all strategies side by side, per year
  python main.py scan       [--live]
  python main.py montecarlo --strategies breakout
  python main.py status                       # current multi-timeframe regime (needs Binance API)
  python main.py run        --mode paper      # 24/7 loop: paper | testnet | live
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from bot.config import load_config

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)


def _setup_logging(cfg):
    Path(cfg["log_dir"]).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(Path(cfg["log_dir"]) / "bot.log", encoding="utf-8")])


def main():
    ap = argparse.ArgumentParser(description="Binance USDT-M futures bot")
    ap.add_argument("command", choices=["download", "backtest", "research", "compare", "scan", "montecarlo", "status", "run"])
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--start", default="2025-06-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--equity", type=float, default=300.0)
    ap.add_argument("--strategies", default=None, help="comma separated, overrides config")
    ap.add_argument("--strategy", default="breakout")
    ap.add_argument("--split", default="2026-05-01")
    ap.add_argument("--mode", default=None, choices=["paper", "testnet", "live"])
    ap.add_argument("--live", action="store_true", help="scan: use live Binance API instead of archive")
    ap.add_argument("--target", type=float, default=30_000.0)
    a = ap.parse_args()

    cfg = load_config(a.config)
    if a.strategies:
        cfg["strategies"] = a.strategies.split(",")
    if a.mode:
        cfg["mode"] = a.mode

    if a.command == "download":
        from bot.data import download_klines
        df = download_klines(a.symbol, "1m", a.start, a.end)
        print(df.shape, df.index[0], "->", df.index[-1])

    elif a.command == "backtest":
        from bot.backtest import run_backtest
        from bot.data import download_klines
        df = download_klines(a.symbol, "1m", a.start, a.end)
        r = run_backtest(df, cfg, a.equity)
        Path("reports").mkdir(exist_ok=True)
        r.trades.to_csv(f"reports/trades_{a.symbol}.csv", index=False)
        print(f"\ntrades saved to reports/trades_{a.symbol}.csv")

    elif a.command == "research":
        from bot.data import download_klines
        from bot.research import sweep
        df = download_klines(a.symbol, "1m", a.start, a.end)
        print(sweep(df, cfg, a.strategy, a.split).round(3).to_string())

    elif a.command == "compare":
        from bot.compare import compare
        from bot.data import download_klines
        df = download_klines(a.symbol, "1m", a.start, a.end)
        print(compare(df, cfg).round(3).to_string(index=False))

    elif a.command == "scan":
        from bot.scanner import live_scan, offline_scan
        print((live_scan() if a.live else offline_scan(cfg, strategy=a.strategy)).round(3).to_string())

    elif a.command == "montecarlo":
        from bot.backtest import run_backtest
        from bot.data import download_klines
        from bot.montecarlo import table
        df = download_klines(a.symbol, "1m", a.start, a.end)
        cfg["risk"].update({"max_drawdown": 1.0, "daily_loss_limit": 1.0})
        t = run_backtest(df, cfg, a.equity, verbose=False).trades
        if t.empty:
            sys.exit("no trades in backtest")
        R = t.r_multiple.to_numpy()
        print(f"bootstrap from {len(R)} backtest trades, mean {R.mean():+.3f}R")
        print(table(R, start=a.equity, target=a.target).round(3).to_string())

    elif a.command == "status":
        from bot.data import ohlcv_from_ccxt
        from bot.exchange import fetch_history, make_public_exchange
        from bot.strategies.engine import build_signals
        from bot.strategies.regime import describe
        ex = make_public_exchange()
        df = ohlcv_from_ccxt(fetch_history(ex, cfg["symbol"], cfg["history_minutes"]))
        reg, sig = build_signals(df, cfg)
        last = sig.iloc[-1]
        print(f"{cfg['symbol']} {df.index[-1]} close={df.close.iloc[-1]:.2f}")
        print(f"regime: {describe(reg.score.iloc[-1])} (score {reg.score.iloc[-1]:+.2f}), "
              f"1m ATR% {reg.atr_pct.iloc[-1]*100:.3f}  vol_ok={bool(reg.vol_ok.iloc[-1])}")
        print("signal now:", "none" if last.side == 0 else f"{last.strategy} side={int(last.side)} sl={last.sl:.2f} tp={last.tp:.2f}")

    elif a.command == "run":
        _setup_logging(cfg)
        if cfg["mode"] == "live":
            print("!!! LIVE MODE: real money. Ctrl+C within 10s to abort.")
            import time
            time.sleep(10)
        from bot.live import Trader
        Trader(cfg, paper_equity=a.equity).run()


if __name__ == "__main__":
    main()
