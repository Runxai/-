#!/usr/bin/env python3
"""Command line entry point.

  python main.py download   --symbol BTCUSDT --start 2025-06-01
  python main.py backtest   --symbol BTCUSDT --start 2025-06-01 --strategies breakout
  python main.py research   --strategy breakout --split 2026-05-01
  python main.py compare    --start 2020-01-01  # all strategies side by side, per year
  python main.py scan       [--live]
  python main.py montecarlo --strategies breakout
  python main.py portfolio  --symbols BTCUSDT,ETHUSDT,SOLUSDT --start 2022-01-01
  python main.py news                         # event study: CPI/FOMC/NFP + crypto events
  python main.py levels     --symbol BTCUSDT  # chart with S/R levels and trendlines -> reports/
  python main.py events                       # write upcoming macro events to events.yaml
  python main.py forecasters --file calls.csv  # is a signal channel / guru better than a coin flip?
  python main.py calc --equity 300 --notional 1500 --leverage 75 --margin-mode cross --stop 0.03 --tp 0.09
  python main.py preflight  --mode testnet    # read-only check of keys, balance, account modes, symbols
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
    ap.add_argument("command", choices=["download", "backtest", "research", "compare", "scan", "montecarlo",
                                       "portfolio", "news", "levels", "events", "forecasters", "calc", "preflight", "reset-kill", "status", "run"])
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
    ap.add_argument("--notional", type=float, default=None, help="calc: position size in $")
    ap.add_argument("--leverage", type=float, default=20)
    ap.add_argument("--margin-mode", default="cross", choices=["cross", "isolated"])
    ap.add_argument("--stop", type=float, default=None, help="calc: stop distance, e.g. 0.03 = 3%%")
    ap.add_argument("--tp", type=float, default=None, help="calc: target distance")
    ap.add_argument("--file", default="events_data/forecasts_example.csv")
    ap.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT", help="portfolio: comma separated")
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

    elif a.command == "portfolio":
        from bot.portfolio import collect_trades, simulate
        syms = a.symbols.split(",")
        strat = cfg["strategies"][0]
        t = collect_trades(cfg, syms, strat, {}, a.start)
        tk, curve, st = simulate(t, cfg["risk"], a.equity)
        print(f"portfolio {syms} strategy={strat} risk/trade={cfg['risk']['risk_per_trade']:.1%}")
        for k, v in st.items():
            print(f"  {k:16s} {v:,.2f}")
        print(tk.groupby("symbol").r_multiple.agg(["size", "mean", "sum"]).round(3).to_string())

    elif a.command == "news":
        from bot.analysis.news import cpi_surprise, crypto_daily, event_reactions, load_events, summary
        from bot.data import download_klines
        df = download_klines(a.symbol, "1m", "2020-01-01")
        m, c = load_events()
        r = event_reactions(df, m)
        print(summary(r).round(2).T.to_string())
        print("\nCPI: actual vs previous (-1 lower inflation, +1 higher):")
        print(cpi_surprise(r).round(1).to_string())
        k = crypto_daily(df, c)
        k2 = k[k.expected != 0]
        print(f"\ncrypto events: {len(k2)}, direction matched a priori expectation: "
              f"1d {k2.matched_expected_1d.mean():.0%}, 7d {k2.matched_expected_7d.mean():.0%} (hindsight-selected list!)")

    elif a.command == "levels":
        from bot.analysis.levels import plot_levels
        from bot.data import download_klines
        df = download_klines(a.symbol, "1m", (pd.Timestamp.now() - pd.Timedelta(days=500)).strftime("%Y-%m-%d"))
        Path("reports").mkdir(exist_ok=True)
        out = f"reports/levels_{a.symbol}.png"
        plot_levels(df, out, title=a.symbol)
        print("chart saved to", out)

    elif a.command == "events":
        import yaml
        m = pd.read_csv("events_data/macro_events.csv", parse_dates=["datetime_utc"])
        fut = m[m.datetime_utc >= pd.Timestamp.now(tz="UTC")]
        old = []
        if Path("events.yaml").exists():
            old = yaml.safe_load(Path("events.yaml").read_text()) or []
        allev = sorted(set(old) | {t.strftime("%Y-%m-%d %H:%M") for t in fut.datetime_utc})
        Path("events.yaml").write_text(yaml.safe_dump(allev))
        print(f"events.yaml: {len(allev)} events ({len(fut)} upcoming from events_data). "
              "Add new CPI/FOMC/NFP dates monthly from bls.gov / federalreserve.gov.")

    elif a.command == "forecasters":
        from bot.analysis.forecaster import score_calls
        from bot.data import download_klines
        calls = pd.read_csv(a.file)
        start = (pd.Timestamp(calls.time_utc.min()) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        prices = {s: download_klines(s, "1m", start) for s in calls.symbol.unique()}
        summary, _ = score_calls(calls, prices)
        print(summary.round(3).to_string(index=False))

    elif a.command == "calc":
        from bot.risk import leverage_calc
        notional = a.notional or a.equity * a.leverage
        r = leverage_calc(a.equity, notional, a.leverage, a.margin_mode, a.stop, a.tp)
        for k, v in r.items():
            print(f"  {k:26s} {v:,.2f}" if isinstance(v, float) else f"  {k:26s} {v}")

    elif a.command == "reset-kill":
        import json
        f = Path(cfg["state_dir"]) / f"state_{cfg['mode']}.json"
        if not f.exists():
            sys.exit(f"no state file {f}")
        print("Make sure the bot is STOPPED first (otherwise it overwrites this change).")
        st = json.loads(f.read_text())
        st["risk"].update(killed=False, peak_equity=0.0, consecutive_losses=0, cooldown_until=None,
                          day_start_equity=0.0)
        f.write_text(json.dumps(st, indent=2))
        print(f"kill switch reset in {f}; positions and history kept. Peak equity restarts from now.")

    elif a.command == "preflight":
        from bot.preflight import run
        sys.exit(0 if run(cfg) else 1)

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
