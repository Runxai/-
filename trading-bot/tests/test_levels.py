import numpy as np
import pandas as pd

from bot import indicators as ta
from bot.analysis.levels import horizontal_levels, trendlines
from bot.config import load_config
from bot.strategies import engine, levels
from tests.test_core import _bars


def test_levels_and_trendlines_have_no_lookahead():
    df = _bars(30000, seed=5)
    cut = 20000
    hl_full = horizontal_levels(df, "4h")
    hl_part = horizontal_levels(df.iloc[:cut], "4h")
    n = len(hl_part) - 1                      # last 4h bar of the part may be incomplete
    pd.testing.assert_frame_equal(hl_full.iloc[:n], hl_part.iloc[:n])
    tf_full = trendlines(ta.resample(df, "4h"))
    tf_part = trendlines(ta.resample(df.iloc[:cut], "4h"))
    m = len(tf_part) - 1
    pd.testing.assert_frame_equal(tf_full.iloc[:m], tf_part.iloc[:m])


def test_levels_strategy_signals_stable_when_future_appended():
    engine.REGISTRY.setdefault(levels.NAME, levels)
    cfg = load_config()
    cfg["levels"] = dict(levels.DEFAULTS)
    df = _bars(30000, seed=7)
    for mode, extra in (("bounce", {"source": "horizontal", "min_str": 2}), ("bounce", {"source": "trendline"}),
                        ("tl_break", {}), ("breakout_filter", {"level_stop": True})):
        cfg["levels"] = {**levels.DEFAULTS, "mode": mode, **extra}
        cfg["strategies"] = ["levels"]
        levels._CACHE.clear()
        _, full = engine.build_signals(df, cfg)
        levels._CACHE.clear()
        _, part = engine.build_signals(df.iloc[:24000], cfg)
        assert (full["side"].iloc[:23000].to_numpy() == part["side"].iloc[:23000].to_numpy()).all(), mode
