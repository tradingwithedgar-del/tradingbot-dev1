import numpy as np
import pandas as pd

from tradingbot.analysis.context import MarketContext
from tradingbot.analysis.htf import Frame
from tradingbot.strategies.published import StocksInPlayORB, TrendMomentum


def _df(n=300, start="2026-01-02 14:30", freq="15min"):
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    c = 100 + np.cumsum(np.full(n, 0.02))
    return pd.DataFrame({"open": c, "high": c + 0.2, "low": c - 0.2, "close": c, "volume": 1000.0}, index=idx)


def test_trend_momentum_needs_all_three_trends_and_a_break():
    df = _df()
    df.iloc[-1, df.columns.get_loc("close")] = df["high"].iloc[-17:-1].max() + 0.5
    df.iloc[-1, df.columns.get_loc("high")] = df["close"].iloc[-1] + 0.1
    up = lambda tf: Frame(tf, trend="up", atr=1.0, close=100, stretch_atr=0.5, ema_side="above")
    full = {k: up(k) for k in ("1M", "1W", "1D", "4H")}
    sig = TrendMomentum().generate(MarketContext("US500", df, htf=full))
    assert sig and sig.side == "buy" and sig.reward_multiple == 2.5
    mixed = dict(full, **{"1W": Frame("1W", trend="down", atr=1.0)})
    assert TrendMomentum().generate(MarketContext("US500", df, htf=mixed)) is None


def test_orb_enters_after_heavy_volume_open_breakout():
    # 12 sessions of 26 fifteen-minute bars, 9:30 ET open = 14:30 UTC in January
    idx = pd.date_range("2026-01-05 14:30", periods=26, freq="15min", tz="UTC")
    parts = []
    for d in range(12):
        i = idx + pd.Timedelta(days=d)
        c = np.full(26, 100.0)
        parts.append(pd.DataFrame({"open": c, "high": c + 0.1, "low": c - 0.1, "close": c, "volume": 1000.0}, index=i))
    df = pd.concat(parts)
    last = df.index[-26]
    df.loc[last, ["open", "high", "low", "close", "volume"]] = [100, 101, 99.9, 100.9, 5000]
    k = list(df.index).index(last)
    df = df.iloc[: k + 3]
    df.iloc[-1, df.columns.get_loc("close")] = 101.4
    df.iloc[-1, df.columns.get_loc("high")] = 101.5
    sig = StocksInPlayORB().generate(MarketContext("AAPL", df))
    assert sig and sig.side == "buy" and sig.stop == 99.9
