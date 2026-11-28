"""Pre-flight check: run on YOUR machine/VPS before paper/testnet/live (`python main.py preflight`).
Read-only: it never places orders. Prints PASS / WARN / FAIL for everything the bot depends on."""
from __future__ import annotations

import time

import ccxt

OK, WARN, FAIL = "PASS", "WARN", "FAIL"


def _line(status: str, what: str, detail: str = ""):
    print(f"[{status}] {what}" + (f" - {detail}" if detail else ""))
    return status


def run(cfg: dict) -> bool:
    results = []
    symbols = cfg.get("symbols") or [cfg["symbol"]]
    pub = ccxt.binanceusdm({"enableRateLimit": True})
    # 1. public market data (geo-block check)
    try:
        pub.load_markets()
        results.append(_line(OK, "Binance futures public API reachable"))
    except Exception as e:
        _line(FAIL, "Binance futures public API", f"{type(e).__name__}: {e} (geo-blocked region? use a VPS in EU/UA)")
        return False
    for s in symbols:
        if s not in pub.markets:
            results.append(_line(FAIL, f"symbol {s}", "not listed on Binance USDT-M futures"))
            continue
        m = pub.market(s)
        mn = (m.get("limits", {}).get("cost", {}) or {}).get("min")
        try:
            last = pub.fetch_ohlcv(s, "1m", limit=2)[-1][4]
            results.append(_line(OK, f"symbol {s}", f"last {last}, min order ${mn}"))
        except Exception as e:
            results.append(_line(FAIL, f"symbol {s} candles", str(e)))
    # 2. clock
    try:
        drift = abs(pub.fetch_time() - pub.milliseconds())
        results.append(_line(OK if drift < 1000 else WARN, "clock drift", f"{drift} ms"))
    except Exception as e:
        results.append(_line(WARN, "clock drift", str(e)))

    if cfg["mode"] == "paper":
        print("\nmode=paper: no API key needed. Public checks done.")
        return FAIL not in results
    # 3. private checks
    if not cfg.get("api_key"):
        _line(FAIL, "API key", "BINANCE_API_KEY / BINANCE_API_SECRET not set in .env")
        return False
    ex = ccxt.binanceusdm({"apiKey": cfg["api_key"], "secret": cfg["api_secret"], "enableRateLimit": True,
                           "options": {"adjustForTimeDifference": True}})
    if cfg["mode"] == "testnet":
        try:
            ex.enable_demo_trading(True)
        except Exception:
            ex.set_sandbox_mode(True)
    try:
        bal = ex.fetch_balance()
        info = bal.get("info", {})
        usdt = (bal.get("USDT") or {}).get("total")
        usdc = (bal.get("USDC") or {}).get("total")
        eq = info.get("totalMarginBalance")
        results.append(_line(OK, "futures balance", f"equity {eq} | USDT {usdt} | USDC {usdc}"))
        if eq is not None and float(eq) < 100:
            results.append(_line(WARN, "equity < $100", "BTC min order is $100: most trades will be rejected"))
    except Exception as e:
        _line(FAIL, "futures balance", f"{type(e).__name__}: {e} (wrong key, futures not enabled, or IP not whitelisted)")
        return False
    if cfg["mode"] == "live":
        try:
            r = ex.sapiGetAccountApiRestrictions()
            wd = str(r.get("enableWithdrawals")).lower() == "true"
            fut = str(r.get("enableFutures")).lower() == "true"
            ipr = str(r.get("ipRestrict")).lower() == "true"
            results.append(_line(FAIL if wd else OK, "withdrawals disabled on this key", "" if not wd else "DISABLE withdrawals for this API key!"))
            results.append(_line(OK if fut else FAIL, "futures trading enabled on this key"))
            results.append(_line(OK if ipr else WARN, "key restricted to your IP", "" if ipr else "recommended: restrict key to the VPS IP"))
        except Exception as e:
            results.append(_line(WARN, "API key restrictions", str(e)))
    try:
        dual = ex.fapiPrivateGetPositionSideDual().get("dualSidePosition")
        hedge = str(dual).lower() == "true"
        results.append(_line(WARN if hedge else OK, "position mode one-way",
                             "hedge mode is on; the bot switches it to one-way at start (only possible with no open positions)" if hedge else ""))
    except Exception as e:
        results.append(_line(WARN, "position mode", str(e)))
    if any(s.endswith(":USDC") for s in symbols):
        try:
            mam = str(ex.fapiPrivateGetMultiAssetsMargin().get("multiAssetsMargin")).lower() == "true"
            usdc_ok = mam or (usdc or 0) > 0
            results.append(_line(OK if usdc_ok else FAIL, "USDC contract margin",
                                 "Multi-Assets Mode on" if mam else ("USDC balance present" if usdc_ok else
                                 "turn on Multi-Assets Mode (Futures > Preferences) or transfer USDC")))
        except Exception as e:
            results.append(_line(WARN, "Multi-Assets Mode", str(e)))
    try:
        pos = [p for p in ex.fetch_positions() if float(p.get("contracts") or 0)]
        results.append(_line(OK if not pos else WARN, "open positions",
                             ", ".join(f"{p['symbol']} {p['side']} {p['contracts']}" for p in pos) or "none"))
    except Exception as e:
        results.append(_line(WARN, "open positions", str(e)))
    print("\nSummary:", {k: results.count(k) for k in (OK, WARN, FAIL)})
    return FAIL not in results
