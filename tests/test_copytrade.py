import sys

import numpy as np
import pandas as pd
import pytest

from tradingbot import copytrade as ct
from tradingbot.analysis.context import MarketContext
from tradingbot.journal import Journal


@pytest.mark.parametrize("text,want", [
    ("XAUUSD BUY 2650 SL 2640 TP 2680", ("XAUUSD", "buy", 2650, 2640, 2680)),
    ("Gold sell now @ 2655.5\nSL: 2665\nTP1: 2640 TP2: 2620", ("XAUUSD", "sell", 2655.5, 2665, 2640)),
    ("NAS100 long entry 21000 stop loss 20900 target 21300", ("USTECH", "buy", 21000, 20900, 21300)),
    ("BTC SHORT 97,500 SL 99,000", ("BTCUSD", "sell", 97500, 99000, None)),
    ("$NVDA buy @ 180 sl 176 tp 190", ("NVDA", "buy", 180, 176, 190)),
])
def test_parse_common_formats(text, want):
    p = ct.parse(text)
    assert (p["symbol"], p["side"], p["entry"], p["stop"], p["target"]) == want


@pytest.mark.parametrize("text", ["EURUSD buy 1.08 sl 1.07", "XAUUSD buy 2650", "gold looks good today", "XAUUSD buy 2650 sl 2660"])
def test_parse_rejects(text):
    with pytest.raises(ValueError):
        ct.parse(text)


def _ctx(price, start="2026-12-02 14:00"):
    idx = pd.date_range(start, periods=80, freq="15min", tz="UTC")
    c = np.full(80, float(price))
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1.0}, index=idx)
    return MarketContext("XAUUSD", df)


def test_copy_source_takes_fresh_signal_once_and_drops_late_ones(tmp_path):
    j = Journal(tmp_path / "j.db", mode="demo")
    ctx = _ctx(2651)
    ct.add(j, "XAUUSD BUY 2650 SL 2640 TP 2680", "Gold Guy", now=ctx.time - pd.Timedelta(minutes=30))
    strats = ct.strategies(j)
    assert [s.name for s in strats] == ["copy_gold_guy"]
    sig = strats[0].generate(ctx)
    assert sig and sig.side == "buy" and sig.stop == 2640 and sig.reward_multiple == pytest.approx(29 / 11, abs=0.01)
    assert strats[0].generate(ctx) is None and not ct.pending(j)       # used once
    # posted entry already run away from: dropped, not chased
    ct.add(j, "XAUUSD BUY 2600 SL 2590 TP 2700", "Gold Guy", now=ctx.time)
    assert ct.strategies(j)[0].generate(ctx) is None
    assert "too late" in ct.everything(j)[-1]["outcome"]


def test_signal_commands(tmp_path, monkeypatch, capsys):
    from tradingbot import __main__ as m
    db = str(tmp_path / "t.db")
    monkeypatch.setattr(sys, "argv", ["x", "signal", "XAUUSD SELL 2650 SL 2660 TP 2620", "--source", "abc", "--db", db])
    m.main()
    monkeypatch.setattr(sys, "argv", ["x", "signals", "--db", db])
    m.main()
    out = capsys.readouterr().out
    assert "queued copy_abc" in out and "only 0/30 results" in out


def test_pasted_trade_runs_through_the_agent_virtually(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVEN_ONLY", "1")
    from tradingbot.backtest import run_backtest, synthetic
    from tradingbot.config import Settings

    df = synthetic(500, 2650, seed=4)
    s = Settings()
    s.history_bars = 300
    t, px = df.index[350], float(df["close"].iloc[350])
    ct.add(Journal(tmp_path / "bt.db", mode="backtest"),
           f"XAUUSD BUY {px:.2f} SL {px * 0.99:.2f} TP {px * 1.03:.2f}", "tester", now=t)
    j = run_backtest({"XAUUSD": df}, s, db_path=tmp_path / "bt.db", seed=1)
    copied = j.trades("strategy = 'copy_tester'")
    assert len(copied) == 1 and copied[0]["shadow"] == 1
    assert "not proven" in copied[0]["decision"]["why"][0]
