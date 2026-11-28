"""Historical data from Binance public archive (data.binance.vision) + local cache."""
from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = "https://data.binance.vision/data"
BASE = ROOT + "/futures/um"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
        "trades", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def _read_zip(content: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        raw = z.read(z.namelist()[0])
    first = raw.split(b"\n", 1)[0]
    header = 0 if first[:1].isalpha() else None
    df = pd.read_csv(io.BytesIO(raw), header=header)
    df.columns = COLS[: len(df.columns)]
    return df


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def download_klines(symbol: str = "BTCUSDT", interval: str = "1m", start: str = "2025-11-01",
                    end: str | None = None, cache_dir: str = "data", market: str = "futures") -> pd.DataFrame:
    """Download monthly (and current-month daily) kline archives, cached locally.
    market='futures' (USDT-M, from 2020-01) or 'spot' (BTCUSDT from 2017-08)."""
    base = BASE if market == "futures" else ROOT + "/spot"
    if market != "futures":
        cache_dir = str(Path(cache_dir) / "spot")
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    s = pd.Timestamp(start).date()
    e = pd.Timestamp(end).date() if end else date.today()
    frames = []
    sess = requests.Session()
    for y, m in _months(s, e):
        tag = f"{symbol}-{interval}-{y}-{m:02d}"
        f = cache / f"{tag}.pkl"
        if f.exists():
            frames.append(pd.read_pickle(f))
            continue
        url = f"{base}/monthly/klines/{symbol}/{interval}/{tag}.zip"
        r = sess.get(url, timeout=60)
        if r.status_code == 404 and (y, m) < (e.year, e.month - 1 if e.month > 1 else 12):
            continue  # month before the listing date
        if r.status_code == 200:
            df = _read_zip(r.content)
            df.to_pickle(f)
            frames.append(df)
            print(f"  downloaded {tag}: {len(df)} rows")
            continue
        # current month not archived yet -> daily files
        days = pd.date_range(date(y, m, 1), min(e, (pd.Timestamp(date(y, m, 1)) + pd.offsets.MonthEnd(0)).date()))
        for d in days:
            dtag = f"{symbol}-{interval}-{d:%Y-%m-%d}"
            df_ = cache / f"{dtag}.pkl"
            if df_.exists():
                frames.append(pd.read_pickle(df_))
                continue
            r = sess.get(f"{base}/daily/klines/{symbol}/{interval}/{dtag}.zip", timeout=60)
            if r.status_code == 200:
                ddf = _read_zip(r.content)
                ddf.to_pickle(df_)
                frames.append(ddf)
        print(f"  {tag}: used daily archives")
    if not frames:
        raise RuntimeError(f"No data for {symbol} {interval}")
    return to_ohlcv(pd.concat(frames, ignore_index=True), s, e)


def to_ohlcv(df: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    df = df.copy()
    t = df["open_time"].astype("int64")
    t = t.where(t < 10**14, t // 1000)          # spot archives switched to microseconds in 2025
    df["ts"] = pd.to_datetime(t, unit="ms", utc=True)
    out = df.set_index("ts")[["open", "high", "low", "close", "volume"]].astype(float)
    out = out[~out.index.duplicated()].sort_index()
    if start is not None:
        out = out[out.index >= pd.Timestamp(start, tz="UTC")]
    if end is not None:
        out = out[out.index < pd.Timestamp(end, tz="UTC") + pd.Timedelta("1D")]
    return out


def ohlcv_from_ccxt(rows: list) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df.set_index("ts").astype(float)


def download_metrics(symbol="BTCUSDT", start="2021-12-01", end=None, cache_dir="data") -> pd.DataFrame:
    """5-minute futures metrics: open interest, top-trader & global long/short ratio, taker buy/sell
    volume ratio. One file per day, cached as one pickle per month."""
    cache = Path(cache_dir) / "metrics"
    cache.mkdir(parents=True, exist_ok=True)
    s, e = pd.Timestamp(start).date(), (pd.Timestamp(end).date() if end else date.today())
    sess, frames = requests.Session(), []
    for y, m in _months(s, e):
        f = cache / f"{symbol}-metrics-{y}-{m:02d}.pkl"
        month_done = (y, m) < (date.today().year, date.today().month)
        if f.exists():
            frames.append(pd.read_pickle(f))
            continue
        parts = []
        for d in pd.date_range(date(y, m, 1), (pd.Timestamp(date(y, m, 1)) + pd.offsets.MonthEnd(0)).date()):
            if d.date() > e:
                break
            r = sess.get(f"{BASE}/daily/metrics/{symbol}/{symbol}-metrics-{d:%Y-%m-%d}.zip", timeout=60)
            if r.status_code == 200:
                with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                    parts.append(pd.read_csv(io.BytesIO(z.read(z.namelist()[0]))))
        if parts:
            mdf = pd.concat(parts, ignore_index=True)
            if month_done:
                mdf.to_pickle(f)
            frames.append(mdf)
            print(f"  metrics {y}-{m:02d}: {len(mdf)} rows")
    df = pd.concat(frames, ignore_index=True)
    df["ts"] = pd.to_datetime(df["create_time"], utc=True)
    df = df.drop(columns=["create_time", "symbol"]).set_index("ts").sort_index()
    return df[~df.index.duplicated()].astype(float)


def download_funding(symbol="BTCUSDT", start="2020-01-01", end=None, cache_dir="data") -> pd.Series:
    cache = Path(cache_dir) / "funding"
    cache.mkdir(parents=True, exist_ok=True)
    s, e = pd.Timestamp(start).date(), (pd.Timestamp(end).date() if end else date.today())
    sess, frames = requests.Session(), []
    for y, m in _months(s, e):
        f = cache / f"{symbol}-funding-{y}-{m:02d}.pkl"
        if f.exists():
            frames.append(pd.read_pickle(f))
            continue
        r = sess.get(f"{BASE}/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{y}-{m:02d}.zip", timeout=60)
        if r.status_code == 200:
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                fdf = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
            fdf.to_pickle(f)
            frames.append(fdf)
    df = pd.concat(frames, ignore_index=True)
    df["ts"] = pd.to_datetime(df["calc_time"], unit="ms", utc=True)
    return df.set_index("ts")["last_funding_rate"].astype(float).sort_index()
