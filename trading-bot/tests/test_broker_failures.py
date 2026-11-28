"""BinanceBroker failure paths with a fake ccxt exchange (no network): a position must never be
left open without a stop unnoticed."""
import pytest

from bot.config import load_config
from bot.exchange import BinanceBroker, Position


class FakeCcxt:
    def __init__(self, fail_stop=0, fail_close=False, entry_timeout=False):
        self.positions = {}
        self.orders = []
        self.fail_stop, self.fail_close, self.entry_timeout = fail_stop, fail_close, entry_timeout
        self.t = 1_700_000_000_000

    def milliseconds(self):
        self.t += 1000
        return self.t

    def set_margin_mode(self, *a): pass
    def set_leverage(self, *a): pass
    def amount_to_precision(self, s, q): return f"{q:.3f}"
    def price_to_precision(self, s, p): return f"{p:.2f}"

    def create_order(self, s, typ, side, qty, price=None, params=None):
        params = params or {}
        if "stopLossPrice" in params:
            if self.fail_stop > 0:
                self.fail_stop -= 1
                raise Exception("-2021 Order would immediately trigger")
            self.orders.append(("SL", params["stopLossPrice"]))
            return {"id": "sl"}
        if "takeProfitPrice" in params:
            self.orders.append(("TP", params["takeProfitPrice"]))
            return {"id": "tp"}
        if params.get("reduceOnly"):
            if self.fail_close:
                raise Exception("network down")
            self.positions.pop(s, None)
            return {"id": "close1", "average": 100.0}
        self.positions[s] = {"symbol": s, "contracts": qty, "side": "long" if side == "buy" else "short",
                             "entryPrice": 100.0}
        if self.entry_timeout:
            raise Exception("RequestTimeout")
        return {"id": "e1", "average": 100.0}

    def fetch_positions(self, *a):
        return list(self.positions.values())

    def fetch_order(self, *a, **k):
        raise Exception("not found")

    def cancel_all_orders(self, s, params=None):
        self.orders = []

    def fetch_open_orders(self, *a, **k):
        return []

    def fetch_my_trades(self, s, since=None, params=None):
        return [{"order": "close1", "info": {"realizedPnl": "-1.0"}, "fee": {"cost": 0.1, "currency": "USDT"}}]


def _broker(fake):
    b = BinanceBroker.__new__(BinanceBroker)
    b.cfg = load_config()
    b.ex, b.pos, b.failed_open, b.dirty = fake, {}, {}, set()
    b._positions_cache = (0.0, {})
    return b


def _pos(sym="BTC/USDT:USDT"):
    return Position(1, 0.01, 100.0, 95.0, 115.0, "2026-01-01 00:00:00+00:00", "breakout", 1000, 5, 5.0, sym)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    import bot.exchange as e
    monkeypatch.setattr(e.time, "sleep", lambda *_: None)


def test_normal_open_places_stop_and_target():
    f = FakeCcxt()
    b = _broker(f)
    b.open(_pos(), 100.0)
    assert ("SL", 95.0) in f.orders and ("TP", 115.0) in f.orders


def test_signal_exit_strategy_has_no_take_profit():
    f = FakeCcxt()
    b = _broker(f)
    p = _pos()
    p.use_tp = False
    b.open(p, 100.0)
    assert [o[0] for o in f.orders] == ["SL"]


def test_stop_failure_closes_position():
    f = FakeCcxt(fail_stop=3)
    b = _broker(f)
    with pytest.raises(RuntimeError, match="closed at market"):
        b.open(_pos(), 100.0)
    assert not f.positions and not b.pos


def test_stop_and_close_failure_is_flagged_and_retried():
    f = FakeCcxt(fail_stop=3, fail_close=True)
    b = _broker(f)
    with pytest.raises(RuntimeError, match="WITHOUT STOP"):
        b.open(_pos(), 100.0)
    s = "BTC/USDT:USDT"
    assert f.positions and b.pos[s].sl_ok is False
    f.fail_close = False                       # exchange recovers: next step places the stop
    msg = b.ensure_protection(s, 100.0)
    assert "stop placed" in msg and b.pos[s].sl_ok and ("SL", 95.0) in f.orders


def test_entry_timeout_that_filled_still_gets_a_stop():
    f = FakeCcxt(entry_timeout=True)
    b = _broker(f)
    p = b.open(_pos(), 100.0)
    assert p.qty > 0 and ("SL", 95.0) in f.orders


def test_close_uses_realized_pnl_of_the_closing_fill():
    f = FakeCcxt()
    b = _broker(f)
    b.open(_pos(), 100.0)
    assert b.close("BTC/USDT:USDT", 100.0, "time stop") == pytest.approx(-1.1)
