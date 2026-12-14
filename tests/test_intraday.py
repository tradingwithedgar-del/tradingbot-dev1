import numpy as np
import pandas as pd

from tradingbot.analysis.context import MarketContext
from tradingbot.strategies.intraday import (CryptoEveningSeasonality, EiaOilMomentum, LateDayMomentum,
                                            NoiseAreaMomentum)
from tradingbot.strategies.registry import discover


def frame(last_close_utc: str, days: int = 30, trend: float = 0.0) -> pd.DataFrame:
    """15m candles (index = candle open, UTC) whose last candle closes at `last_close_utc`."""
    n = 96 * days
    idx = pd.date_range(end=pd.Timestamp(last_close_utc, tz="UTC") - pd.Timedelta(minutes=15), periods=n, freq="15min")
    i = np.arange(n)
    close = 100 + 0.03 * np.sin(i * 0.7) + trend * i
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) + 0.01, "low": np.minimum(open_, close) - 0.01,
                         "close": close, "volume": np.ones(n)}, index=idx)


def set_close(df: pd.DataFrame, close_utc: str, value: float) -> None:
    k = df.index.get_loc(pd.Timestamp(close_utc, tz="UTC") - pd.Timedelta(minutes=15))
    df.iloc[k, df.columns.get_loc("close")] = value
    df.iloc[k, df.columns.get_loc("high")] = max(df["open"].iloc[k], value) + 0.01
    df.iloc[k, df.columns.get_loc("low")] = min(df["open"].iloc[k], value) - 0.01
    if k + 1 < len(df):
        df.iloc[k + 1, df.columns.get_loc("open")] = value


def test_noise_breakout_trades_a_break_of_the_usual_range_and_is_flat_by_the_close():
    df = frame("2026-12-14T16:00:00Z")                 # Monday 11:00 ET, a half-hour check
    set_close(df, "2026-12-14T16:00:00Z", 102.0)
    sig = NoiseAreaMomentum().generate(MarketContext("US500", df))
    assert sig and sig.side == "buy" and sig.stop < sig.entry and sig.max_bars == 20        # 11:00 -> 16:00
    assert "noise area" in sig.reason
    off = frame("2026-12-14T15:45:00Z")                 # 10:45 ET: not a check time
    set_close(off, "2026-12-14T15:45:00Z", 102.0)
    assert NoiseAreaMomentum().generate(MarketContext("US500", off)) is None
    quiet = frame("2026-12-14T16:00:00Z")
    assert NoiseAreaMomentum().generate(MarketContext("US500", quiet)) is None
    dn = frame("2026-12-14T16:00:00Z")
    set_close(dn, "2026-12-14T15:45:00Z", 100.02)      # inside the range one candle earlier: a fresh break
    set_close(dn, "2026-12-14T16:00:00Z", 98.0)
    s2 = NoiseAreaMomentum().generate(MarketContext("US500", dn))
    assert s2 and s2.side == "sell" and s2.stop > s2.entry


def test_late_day_momentum_rides_a_big_day_into_the_close():
    df = frame("2026-12-14T20:30:00Z")                 # 15:30 ET, 30 minutes before the index close
    set_close(df, "2026-12-14T20:30:00Z", 102.0)
    sig = LateDayMomentum().generate(MarketContext("US30", df))
    assert sig and sig.side == "buy" and sig.max_bars == 2 and "30 minutes" in sig.reason
    small = frame("2026-12-14T20:30:00Z")
    yday = small.loc[pd.Timestamp("2026-12-11T20:45:00Z"), "close"]          # Friday's 16:00 ET close
    set_close(small, "2026-12-14T20:30:00Z", float(yday))                     # no move since then
    assert LateDayMomentum().generate(MarketContext("US30", small)) is None
    gold = frame("2026-12-14T18:00:00Z")               # 13:00 ET: 30 minutes before COMEX gold settles
    set_close(gold, "2026-12-14T18:00:00Z", 98.0)
    g = LateDayMomentum().generate(MarketContext("XAUUSD", gold))
    assert g and g.side == "sell"
    assert LateDayMomentum().generate(MarketContext("XAUUSD", df)) is None                # wrong time for gold
    assert not LateDayMomentum().applies(MarketContext("EURUSD", df))                     # forex is left out


def test_eia_momentum_only_on_wednesdays_when_the_reaction_holds():
    df = frame("2026-12-16T19:00:00Z", days=10)        # Wednesday 14:00 ET
    set_close(df, "2026-12-16T15:30:00Z", 100.0)       # 10:30 ET
    set_close(df, "2026-12-16T16:00:00Z", 101.5)       # 11:00 ET
    set_close(df, "2026-12-16T19:00:00Z", 101.2)       # still above the 10:30 price
    sig = EiaOilMomentum().generate(MarketContext("XTIUSD", df))
    assert sig and sig.side == "buy" and sig.max_bars == 2
    set_close(df, "2026-12-16T19:00:00Z", 99.8)        # gave it all back
    assert EiaOilMomentum().generate(MarketContext("XTIUSD", df)) is None
    tue = frame("2026-12-15T19:00:00Z", days=10)
    set_close(tue, "2026-12-15T15:30:00Z", 100.0)
    set_close(tue, "2026-12-15T16:00:00Z", 101.5)
    set_close(tue, "2026-12-15T19:00:00Z", 101.2)
    assert EiaOilMomentum().generate(MarketContext("XTIUSD", tue)) is None


def test_crypto_evening_buys_uptrends_only():
    up = frame("2026-12-14T21:00:00Z", trend=0.002)
    sig = CryptoEveningSeasonality().generate(MarketContext("BTCUSD", up))
    assert sig and sig.side == "buy" and sig.max_bars == 8
    down = frame("2026-12-14T21:00:00Z", trend=-0.002)
    assert CryptoEveningSeasonality().generate(MarketContext("BTCUSD", down)) is None
    assert CryptoEveningSeasonality().generate(MarketContext("BTCUSD", frame("2026-12-14T20:00:00Z", trend=0.002))) is None


def test_new_strategies_are_in_the_library():
    names = {c.name for c in discover()[0]}
    assert {"noise_breakout", "late_day_momentum", "eia_oil_momentum", "crypto_evening_seasonality"} <= names


def test_three_real_losses_in_a_row_end_the_day(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tradingbot.agent import Agent
    from tradingbot.config import Settings
    from tradingbot.journal import Journal

    j = Journal(tmp_path / "s.db", mode="demo")
    me = SimpleNamespace(j=j, now=lambda: "2026-12-14T18:00:00+00:00")
    for k, r in enumerate([1.5, -1, -1, -1]):
        tid = j.open_trade(shadow=0, symbol="US30", strategy="x", side="buy", opened_at=f"2026-12-14T1{k}:00:00+00:00",
                           entry=1, stop=0.9, take_profit=1.3, qty=1, risk_amount=1, risk_pct=0.01, reason="", decision={})
        j.conn.execute("UPDATE trades SET status='closed', closed_at=?, r_multiple=? WHERE id=?",
                       (f"2026-12-14T1{k}:30:00+00:00", r, tid))
    j.conn.commit()
    assert Agent._loss_streak_today(me) == 3
    me.now = lambda: "2026-12-15T14:00:00+00:00"                    # a new day starts clean
    assert Agent._loss_streak_today(me) == 0
    s = Settings()
    assert s.risk.daily_loss_limit == 0.03 and s.risk.loss_streak_pause == 3
    monkeypatch.setenv("DAILY_LOSS_LIMIT", "5")
    assert Settings().risk.daily_loss_limit == 0.05


def test_pages_stamp_scripts_so_a_cdn_cannot_serve_old_ones(tmp_path):
    from fastapi.testclient import TestClient

    from tradingbot.dashboard.app import create_app
    from tradingbot.journal import Journal

    Journal(tmp_path / "x.db", mode="demo").conn.close()
    html = TestClient(create_app(tmp_path / "x.db")).get("/office").text
    assert 'src="/officesim.js?v=' in html and 'src="/tiimchart.js?v=' in html and 'href="/apple.css?v=' in html
